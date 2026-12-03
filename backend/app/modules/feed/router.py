"""HTTP layer for the home feed, search, recommendations and the studio list."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.errors import responses
from app.core.pagination import Cursor, Limit, Page
from app.core.security import CurrentUser, OptionalUser
from app.modules.feed import service
from app.modules.studio import service as studio
from app.modules.studio.service import StudioVideo
from app.modules.videos.presenters import VideoCard

router = APIRouter(prefix="/api/v1", tags=["feed"])
Db = Annotated[AsyncSession, Depends(get_db)]


@router.get(
    "/feed",
    summary="Home feed: newest public videos",
    description="`kind=videos` leaves Shorts out (the home grid), `kind=shorts` lists only "
    "Shorts (vertical, at most 3 minutes), `all` (default) — both.",
    response_model=Page[VideoCard],
    responses=responses(422),
)
async def home(
    db: Db, cursor: Cursor = None, limit: Limit = 24, kind: service.FeedKind = "all"
) -> Page[VideoCard]:
    return await service.home(db, cursor, limit, kind)


@router.get(
    "/search",
    summary="Search videos by title",
    description="Substring and typo-tolerant (trigram) match, ranked by similarity. Only "
    "public, ready videos. `cursor` is an offset (max 500).",
    response_model=Page[VideoCard],
    responses=responses(422),
)
async def search(
    db: Db,
    q: Annotated[str, Query(min_length=1, max_length=100, pattern=r".*\S.*")],
    cursor: Cursor = None,
    limit: Limit = 20,
) -> Page[VideoCard]:
    return await service.search(db, q, service.parse_search_cursor(cursor), limit)


@router.get(
    "/videos/{video_id}/recommendations",
    summary="Videos to show next to the player",
    response_model=list[VideoCard],
    responses=responses(404),
)
async def recommendations(
    video_id: Annotated[uuid.UUID, Path()], user: OptionalUser, db: Db, limit: Limit = 20
) -> list[VideoCard]:
    return await service.recommendations(db, user, video_id, limit)


@router.get(
    "/me/videos",
    summary="«Мои видео»: all my videos in every state, with private stats",
    response_model=Page[StudioVideo],
    responses=responses(401, 422),
)
async def my_videos(
    user: CurrentUser, db: Db, cursor: Cursor = None, limit: Limit = 30
) -> Page[StudioVideo]:
    return await studio.my_videos(db, user, cursor, limit)
