"""HTTP layer for likes/dislikes."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Path
from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.errors import responses
from app.core.security import CurrentUser
from app.modules.reactions import service
from app.modules.reactions.service import ReactionName, ReactionOut

router = APIRouter(prefix="/api/v1/videos", tags=["reactions"])
Db = Annotated[AsyncSession, Depends(get_db)]
VideoId = Annotated[uuid.UUID, Path()]


class ReactionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: ReactionName


@router.put(
    "/{video_id}/reaction",
    summary="Like or dislike a video",
    description="Idempotent: repeating the same reaction changes nothing; switching moves the "
    "count atomically. 404 if the caller cannot see the video.",
    response_model=ReactionOut,
    responses=responses(401, 403, 404, 422),
)
async def set_reaction(
    video_id: VideoId, data: ReactionIn, user: CurrentUser, db: Db
) -> ReactionOut:
    return await service.set_reaction(db, user, video_id, data.value)


@router.delete(
    "/{video_id}/reaction",
    summary="Remove my like / dislike",
    response_model=ReactionOut,
    responses=responses(401, 403, 404),
)
async def clear_reaction(video_id: VideoId, user: CurrentUser, db: Db) -> ReactionOut:
    return await service.clear_reaction(db, user, video_id)
