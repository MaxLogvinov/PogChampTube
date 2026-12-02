"""«Мои видео»: the owner's own videos in every state, with private stats (VID-10, SOC-10)."""

import uuid
from datetime import datetime

from pydantic import BaseModel
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import pagination, policies
from app.core.storage import media_url
from app.modules.users.models import User
from app.modules.videos.models import ModerationState, Video, VideoStatus, VideoVisibility


class StudioVideo(BaseModel):
    id: uuid.UUID
    title: str
    visibility: VideoVisibility
    status: VideoStatus
    failure_reason: str | None
    moderation_state: ModerationState
    duration_s: int | None
    thumbnail_url: str | None
    views_count: int
    likes_count: int
    dislikes_count: int
    comments_count: int
    created_at: datetime
    published_at: datetime | None


async def my_videos(
    db: AsyncSession, actor: User, cursor: str | None, limit: int
) -> pagination.Page[StudioVideo]:
    after = pagination.decode(cursor)
    async with db.begin():
        q = (
            select(Video)
            .where(Video.channel_id == actor.id)
            .order_by(Video.created_at.desc(), Video.id.desc())
        )
        if after:
            q = q.where(
                or_(
                    Video.created_at < after[0],
                    and_(Video.created_at == after[0], Video.id < after[1]),
                )
            )
        rows = (await db.scalars(q.limit(limit + 1))).all()
        items = [
            StudioVideo(
                id=v.id,
                title=v.title,
                visibility=v.visibility,
                status=v.status,
                failure_reason=v.failure_reason,
                moderation_state=v.moderation_state,
                duration_s=v.duration_s,
                # A hidden video's media is not served even to its owner (MED-03).
                thumbnail_url=media_url(v.thumbnail_key)
                if policies.can_play_video(actor, v, is_allowed=False, has_open_report=False)
                else None,
                views_count=v.views_count,
                likes_count=v.likes_count,
                dislikes_count=v.dislikes_count,
                comments_count=v.comments_count,
                created_at=v.created_at,
                published_at=v.published_at,
            )
            for v in rows[:limit]
        ]
        last = rows[limit - 1] if len(rows) > limit else None
        return pagination.Page(
            items=items,
            next_cursor=pagination.encode(last.created_at, last.id) if last else None,
        )
