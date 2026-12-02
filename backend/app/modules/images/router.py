"""HTTP layer for image uploads (avatar, banner, custom thumbnail)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Path, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.errors import responses
from app.core.security import CurrentUser
from app.modules.images import service
from app.modules.images.service import ImageTicketOut, ImageUploadIn, ImageUploadOut

router = APIRouter(prefix="/api/v1/images", tags=["images"])
Db = Annotated[AsyncSession, Depends(get_db)]
ImageId = Annotated[uuid.UUID, Path()]


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Get an upload ticket for an avatar, banner or custom thumbnail",
    description="Presigned POST like for videos, but `image/*` and at most 5 MB. A thumbnail "
    "needs `video_id` of your own ready video. Then call `/images/{id}/complete`.",
    response_model=ImageTicketOut,
    responses=responses(401, 403, 404, 409, 422, 429),
)
async def start_upload(data: ImageUploadIn, user: CurrentUser, db: Db) -> ImageTicketOut:
    return await service.start_upload(db, user, data)


@router.post(
    "/{image_id}/complete",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Finish the upload and queue processing",
    response_model=ImageUploadOut,
    responses=responses(401, 403, 404, 409, 413),
)
async def complete(image_id: ImageId, user: CurrentUser, db: Db) -> ImageUploadOut:
    return await service.complete(db, user, image_id)


@router.get(
    "/{image_id}",
    summary="Processing status of my image upload",
    response_model=ImageUploadOut,
    responses=responses(401, 404),
)
async def get(image_id: ImageId, user: CurrentUser, db: Db) -> ImageUploadOut:
    return await service.get(db, user, image_id)
