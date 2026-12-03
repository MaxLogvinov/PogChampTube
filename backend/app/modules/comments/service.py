"""Comments: roots newest first, one level of replies oldest first, soft delete (CMT-*)."""

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import ScalarSelect, and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core import pagination, policies
from app.core.errors import AppError, NotFound
from app.modules.auth.schemas import ChannelBrief
from app.modules.comments.models import Comment
from app.modules.moderation import audit
from app.modules.moderation.models import ModerationAction
from app.modules.users.models import Channel, User
from app.modules.videos import service as videos
from app.modules.videos.models import Video
from app.modules.videos.presenters import channel_brief

Body = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
DELETED_TEXT = "Комментарий удалён"


class CommentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    body: Body
    parent_id: uuid.UUID | None = None


class CommentOut(BaseModel):
    id: uuid.UUID
    parent_id: uuid.UUID | None
    body: str
    deleted: bool
    author: ChannelBrief | None  # None for a deleted comment
    created_at: datetime
    replies_count: int
    can_delete: bool


class BadParent(AppError):
    status_code = 422
    code = "bad_parent"
    message = "You can only reply to a top-level comment of the same video"


def _out(
    comment: Comment, author: Channel, replies: int, actor: User | None, video: Video
) -> CommentOut:
    deleted = comment.deleted_at is not None
    return CommentOut(
        id=comment.id,
        parent_id=comment.parent_id,
        body=DELETED_TEXT if deleted else comment.body,
        deleted=deleted,
        author=None if deleted else channel_brief(author),
        created_at=comment.created_at,
        replies_count=replies,
        can_delete=not deleted and policies.can_delete_comment(actor, comment, video),
    )


def _live_replies() -> ScalarSelect[int]:
    reply = aliased(Comment)
    return (
        select(func.count())
        .where(reply.parent_id == Comment.id, reply.deleted_at.is_(None))
        .correlate(Comment)
        .scalar_subquery()
    )


async def list_comments(
    db: AsyncSession,
    actor: User | None,
    video_id: uuid.UUID,
    cursor: str | None,
    limit: int,
    parent_id: uuid.UUID | None = None,
) -> pagination.Page[CommentOut]:
    after = pagination.decode(cursor)
    async with db.begin():
        video = await videos.require_visible(db, actor, video_id)  # VIS-06
        replies = _live_replies()
        q = (
            select(Comment, Channel, replies)
            .join(Channel, Channel.id == Comment.user_id)
            .where(Comment.video_id == video_id)
        )
        if parent_id is None:
            # Roots, newest first. A deleted root stays only while it has live replies (CMT-04).
            q = q.where(
                Comment.parent_id.is_(None),
                or_(Comment.deleted_at.is_(None), replies > 0),
            ).order_by(Comment.created_at.desc(), Comment.id.desc())
            if after:
                q = q.where(
                    or_(
                        Comment.created_at < after[0],
                        and_(Comment.created_at == after[0], Comment.id < after[1]),
                    )
                )
        else:
            # Replies of one root, oldest first; deleted replies disappear.
            q = q.where(Comment.parent_id == parent_id, Comment.deleted_at.is_(None)).order_by(
                Comment.created_at, Comment.id
            )
            if after:
                q = q.where(
                    or_(
                        Comment.created_at > after[0],
                        and_(Comment.created_at == after[0], Comment.id > after[1]),
                    )
                )
        rows = (await db.execute(q.limit(limit + 1))).all()
        items = [_out(c, ch, n, actor, video) for c, ch, n in rows[:limit]]
        next_cursor = (
            pagination.encode(rows[limit - 1][0].created_at, rows[limit - 1][0].id)
            if len(rows) > limit
            else None
        )
        return pagination.Page(items=items, next_cursor=next_cursor)


async def list_replies(
    db: AsyncSession, actor: User | None, comment_id: uuid.UUID, cursor: str | None, limit: int
) -> pagination.Page[CommentOut]:
    async with db.begin():
        video_id = await db.scalar(
            select(Comment.video_id).where(Comment.id == comment_id, Comment.parent_id.is_(None))
        )
    if video_id is None:
        raise NotFound()
    return await list_comments(db, actor, video_id, cursor, limit, parent_id=comment_id)


async def add_comment(
    db: AsyncSession, actor: User, video_id: uuid.UUID, data: CommentIn
) -> CommentOut:
    async with db.begin():
        video = await videos.require_visible(db, actor, video_id)
        if not policies.can_comment(actor, can_view=True):
            raise NotFound()
        if data.parent_id is not None:
            parent = await db.get(Comment, data.parent_id)
            # Only a live root comment of this video (CMT-02).
            if (
                parent is None
                or parent.video_id != video_id
                or parent.parent_id is not None
                or parent.deleted_at is not None
            ):
                raise BadParent()
        comment = Comment(
            video_id=video_id, user_id=actor.id, parent_id=data.parent_id, body=data.body
        )
        db.add(comment)
        await db.execute(  # same transaction, atomic (invariant 8)
            update(Video)
            .where(Video.id == video_id)
            .values(comments_count=Video.comments_count + 1)
            .execution_options(synchronize_session=False)
        )
        await db.flush()
        await db.refresh(comment, ["created_at"])
        return _out(comment, actor.channel, 0, actor, video)


async def delete_comment(db: AsyncSession, actor: User, comment_id: uuid.UUID) -> None:
    async with db.begin():
        comment = await db.get(Comment, comment_id)
        if comment is None or comment.deleted_at is not None:
            raise NotFound()
        video = await videos.require_visible(db, actor, comment.video_id)
        if not policies.can_delete_comment(actor, comment, video):
            raise NotFound()  # CMT-06: indistinguishable from a missing comment
        deleted = await db.scalar(
            update(Comment)
            .where(Comment.id == comment_id, Comment.deleted_at.is_(None))
            .values(deleted_at=func.now())
            .returning(Comment.id)
            .execution_options(synchronize_session=False)
        )
        if deleted is not None and policies.comment_deletion_is_moderation(actor, comment, video):
            audit.record(
                db, actor, ModerationAction.delete_comment, "comment", comment.id
            )  # CMT-07
        if deleted is not None:
            await db.execute(
                update(Video)
                .where(Video.id == comment.video_id)
                .values(comments_count=Video.comments_count - 1)
                .execution_options(synchronize_session=False)
            )
