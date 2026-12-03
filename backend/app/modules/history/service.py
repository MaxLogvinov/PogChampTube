"""«История» (HIST-*): videos the signed-in user started playing, latest first.

Only videos the user may still see are listed (viewable_videos_clause): a video made private
or hidden after it was watched disappears from the history instead of leaking its title.
"""

import uuid
from datetime import datetime

from pydantic import BaseModel
from sqlalchemy import and_, delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import pagination, policies
from app.modules.users.models import User
from app.modules.videos.models import Video, WatchHistory
from app.modules.videos.presenters import VideoCard, video_card


class HistoryItem(BaseModel):
    video: VideoCard
    watched_at: datetime


async def list_history(
    db: AsyncSession, actor: User, cursor: str | None, limit: int
) -> pagination.Page[HistoryItem]:
    after = pagination.decode(cursor)
    async with db.begin():
        q = (
            # Viewable rows only; on top of that, a thumbnail only where media may be shown.
            select(WatchHistory.watched_at, Video, policies.playable_clause())
            .join(Video, Video.id == WatchHistory.video_id)
            .where(WatchHistory.user_id == actor.id, policies.viewable_videos_clause(actor))
            .order_by(WatchHistory.watched_at.desc(), WatchHistory.video_id.desc())
        )
        if after:
            q = q.where(
                or_(
                    WatchHistory.watched_at < after[0],
                    and_(WatchHistory.watched_at == after[0], WatchHistory.video_id < after[1]),
                )
            )
        rows = (await db.execute(q.limit(limit + 1))).all()
        items = [
            HistoryItem(video=video_card(v, can_play=playable), watched_at=at)
            for at, v, playable in rows[:limit]
        ]
        last = rows[limit - 1] if len(rows) > limit else None
        return pagination.Page(
            items=items,
            next_cursor=pagination.encode(last[0], last[1].id) if last else None,
        )


async def remove(db: AsyncSession, actor: User, video_id: uuid.UUID) -> None:
    """Idempotent: removing what is not there is fine (only the actor's own rows match)."""
    async with db.begin():
        await db.execute(
            delete(WatchHistory).where(
                WatchHistory.user_id == actor.id, WatchHistory.video_id == video_id
            )
        )


async def clear(db: AsyncSession, actor: User) -> None:
    async with db.begin():
        await db.execute(delete(WatchHistory).where(WatchHistory.user_id == actor.id))
