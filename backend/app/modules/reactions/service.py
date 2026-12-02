"""Likes / dislikes with atomic counters (invariant 8, docs/database.md → video_reactions)."""

import uuid
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import Row, delete, literal_column, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.reactions.models import VideoReaction
from app.modules.users.models import User
from app.modules.videos import service as videos
from app.modules.videos.models import Video

ReactionName = Literal["like", "dislike"]
VALUE = {"like": 1, "dislike": -1}
COUNTER = {1: Video.likes_count, -1: Video.dislikes_count}


class ReactionOut(BaseModel):
    likes_count: int
    viewer_reaction: ReactionName | None


async def _bump(db: AsyncSession, video_id: uuid.UUID, changes: dict[int, int]) -> None:
    values = {COUNTER[v].key: COUNTER[v] + delta for v, delta in changes.items() if delta}
    if values:
        await db.execute(
            update(Video)
            .where(Video.id == video_id)
            .values(**values)
            .execution_options(synchronize_session=False)
        )


async def _result(db: AsyncSession, video_id: uuid.UUID, value: int | None) -> ReactionOut:
    likes = await db.scalar(select(Video.likes_count).where(Video.id == video_id))
    name: ReactionName | None = "like" if value == 1 else "dislike" if value == -1 else None
    return ReactionOut(likes_count=likes or 0, viewer_reaction=name)


async def set_reaction(
    db: AsyncSession, actor: User, video_id: uuid.UUID, reaction: ReactionName
) -> ReactionOut:
    value = VALUE[reaction]
    async with db.begin():
        await videos.require_visible(db, actor, video_id)  # VIS-04: 404 on invisible videos
        # One statement decides insert / switch / no-op; repeats change nothing (SOC-01, SOC-03).
        row: Row[tuple[bool]] | None = (
            await db.execute(
                insert(VideoReaction)
                .values(user_id=actor.id, video_id=video_id, value=value)
                .on_conflict_do_update(
                    index_elements=[VideoReaction.user_id, VideoReaction.video_id],
                    set_={"value": value},
                    where=VideoReaction.value != value,
                )
                # xmax = 0 only for a freshly inserted row (PostgreSQL system column).
                .returning(literal_column("xmax = 0").label("inserted"))
            )
        ).first()
        if row is not None:
            inserted = bool(row[0])
            await _bump(db, video_id, {value: 1} if inserted else {value: 1, -value: -1})
        return await _result(db, video_id, value)


async def clear_reaction(db: AsyncSession, actor: User, video_id: uuid.UUID) -> ReactionOut:
    async with db.begin():
        await videos.require_visible(db, actor, video_id)
        old = await db.scalar(
            delete(VideoReaction)
            .where(VideoReaction.user_id == actor.id, VideoReaction.video_id == video_id)
            .returning(VideoReaction.value)
        )
        if old is not None:
            await _bump(db, video_id, {old: -1})
        return await _result(db, video_id, None)
