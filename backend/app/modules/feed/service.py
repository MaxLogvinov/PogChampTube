"""Home feed, search and recommendations — always `listed_videos_clause` (VIS-05, ADR-0010)."""

import re
import uuid
from typing import Literal

from sqlalchemy import and_, func, literal, not_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import pagination, policies
from app.modules.users.models import User
from app.modules.videos import service as videos
from app.modules.videos.models import Video, shorts_clause
from app.modules.videos.presenters import VideoCard, video_card

MAX_SEARCH_OFFSET = 500
SIMILARITY = 0.3


FeedKind = Literal["all", "videos", "shorts"]


async def home(
    db: AsyncSession, cursor: str | None, limit: int, kind: FeedKind = "all"
) -> pagination.Page[VideoCard]:
    """Newest listed videos first, keyset pagination (FEED-01); optionally only or no Shorts."""
    after = pagination.decode(cursor)
    async with db.begin():
        q = (
            select(Video)
            .where(policies.listed_videos_clause())
            .order_by(Video.published_at.desc(), Video.id.desc())
        )
        if kind == "shorts":
            q = q.where(shorts_clause())
        elif kind == "videos":
            q = q.where(not_(shorts_clause()))
        if after:
            q = q.where(
                or_(
                    Video.published_at < after[0],
                    and_(Video.published_at == after[0], Video.id < after[1]),
                )
            )
        rows = (await db.scalars(q.limit(limit + 1))).all()
        last = rows[limit - 1] if len(rows) > limit else None
        return pagination.Page(
            items=[video_card(v) for v in rows[:limit]],
            next_cursor=pagination.encode(last.published_at, last.id)
            if last and last.published_at
            else None,
        )


def _escape_like(q: str) -> str:
    return q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


async def search(
    db: AsyncSession, query: str, offset: int, limit: int
) -> pagination.Page[VideoCard]:
    """Substring or fuzzy (trigram word similarity) match on titles (SRCH-01…04).
    The query is a bound parameter; LIKE wildcards in it are escaped (SRCH-04)."""
    q = query.strip().lower()
    offset = min(offset, MAX_SEARCH_OFFSET)
    async with db.begin():
        await db.execute(
            select(func.set_config("pg_trgm.word_similarity_threshold", str(SIMILARITY), True))
        )
        title = func.lower(Video.title)
        rank = func.word_similarity(literal(q), title)
        rows = (
            await db.scalars(
                select(Video)
                .where(
                    policies.listed_videos_clause(),
                    or_(
                        title.like(f"%{_escape_like(q)}%", escape="\\"),
                        literal(q).op("<%")(title),  # indexable word-similarity operator
                    ),
                )
                .order_by(rank.desc(), Video.views_count.desc(), Video.id)
                .offset(offset)
                .limit(limit + 1)
            )
        ).all()
        has_more = len(rows) > limit and offset + limit < MAX_SEARCH_OFFSET
        return pagination.Page(
            items=[video_card(v) for v in rows[:limit]],
            next_cursor=str(offset + limit) if has_more else None,
        )


async def recommendations(
    db: AsyncSession, actor: User | None, video_id: uuid.UUID, limit: int
) -> list[VideoCard]:
    """Next to the player (FEED-03): more from the same channel, then newest listed videos."""
    async with db.begin():
        current = await videos.require_visible(db, actor, video_id)
        same_channel = (
            await db.scalars(
                select(Video)
                .where(
                    policies.listed_videos_clause(),
                    Video.channel_id == current.channel_id,
                    Video.id != current.id,
                )
                .order_by(Video.published_at.desc())
                .limit(limit // 2)
            )
        ).all()
        taken = {current.id, *(v.id for v in same_channel)}
        others = (
            await db.scalars(
                select(Video)
                .where(policies.listed_videos_clause(), Video.id.not_in(taken))
                .order_by(Video.published_at.desc())
                .limit(limit - len(same_channel))
            )
        ).all()
        return [video_card(v) for v in [*same_channel, *others]]


def parse_search_cursor(cursor: str | None) -> int:
    if not cursor:
        return 0
    # ASCII digits only: "²".isdigit() is True but int("²") fails.
    if not re.fullmatch(r"[0-9]{1,3}", cursor) or int(cursor) > MAX_SEARCH_OFFSET:
        raise pagination.BadCursor()
    return int(cursor)
