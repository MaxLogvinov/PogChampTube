"""HTTP layer for «История»."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.errors import responses
from app.core.pagination import Cursor, Limit, Page
from app.core.security import CurrentUser
from app.modules.history import service
from app.modules.history.service import HistoryItem

router = APIRouter(prefix="/api/v1/me/history", tags=["history"])
Db = Annotated[AsyncSession, Depends(get_db)]


@router.get(
    "",
    summary="My watch history, latest first",
    description="Videos I started playing (one entry per video). Videos I can no longer see "
    "are left out.",
    response_model=Page[HistoryItem],
    responses=responses(401, 422),
)
async def list_history(
    user: CurrentUser, db: Db, cursor: Cursor = None, limit: Limit = 30
) -> Page[HistoryItem]:
    return await service.list_history(db, user, cursor, limit)


@router.delete(
    "/{video_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove one video from my history (idempotent)",
    responses=responses(401, 422),
)
async def remove(video_id: Annotated[uuid.UUID, Path()], user: CurrentUser, db: Db) -> Response:
    await service.remove(db, user, video_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete(
    "",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Clear my whole watch history",
    responses=responses(401),
)
async def clear(user: CurrentUser, db: Db) -> Response:
    await service.clear(db, user)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
