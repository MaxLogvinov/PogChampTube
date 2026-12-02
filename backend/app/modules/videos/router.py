"""HTTP layer for videos: parse → call service → respond (invariant 3)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Body, Depends, Path, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.errors import responses
from app.core.security import CurrentUser, OptionalUser
from app.modules.users.models import HANDLE_PATTERN_ANY_CASE
from app.modules.videos import service, views
from app.modules.videos.schemas import (
    AccessEntryOut,
    NoBody,
    VideoCreatedOut,
    VideoCreateIn,
    VideoOut,
    VideoUpdateIn,
)

router = APIRouter(prefix="/api/v1/videos", tags=["videos"])
Db = Annotated[AsyncSession, Depends(get_db)]
VideoId = Annotated[uuid.UUID, Path(description="Video id")]
Handle = Annotated[str, Path(pattern=HANDLE_PATTERN_ANY_CASE)]


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Create a video and get an upload ticket",
    description=(
        "Creates the video in `uploading` state and returns a presigned POST. The browser "
        "uploads the file directly to object storage (multipart form: every field from "
        "`upload.fields`, then `Content-Type` starting with `video/`, then `file`), then calls "
        "`POST /videos/{id}/complete`. The ticket pins the object key, the size limit and the "
        "content type. At most 10 unfinished uploads per user (429)."
    ),
    response_model=VideoCreatedOut,
    responses=responses(401, 403, 422, 429),
)
async def create_video(data: VideoCreateIn, user: CurrentUser, db: Db) -> VideoCreatedOut:
    return await service.create_video(db, user, data)


@router.post(
    "/{video_id}/complete",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Finish the upload and queue processing",
    description=(
        "Checks that the file exists in storage and fits the limit, then moves the video "
        "`uploading → queued` and creates the processing job in the same transaction. "
        "409 `upload_missing` if the file is not there, 409 `invalid_state` if already done."
    ),
    response_model=VideoOut,
    responses=responses(401, 403, 404, 409, 413),
)
async def complete_upload(
    video_id: VideoId,
    user: CurrentUser,
    db: Db,
    _body: Annotated[NoBody | None, Body()] = None,
) -> VideoOut:
    return await service.complete_upload(db, user, video_id)


@router.get(
    "/{video_id}",
    summary="Video metadata",
    description=(
        "404 for videos the caller may not see (private without access, hidden by moderation, "
        "not processed yet) — indistinguishable from a missing video. `hls_url` and "
        "`thumbnail_url` are set only when the caller may play the media. Processing status "
        "details and moderation state are shown to the owner and staff only."
    ),
    response_model=VideoOut,
    responses=responses(404),
)
async def get_video(video_id: VideoId, user: OptionalUser, db: Db) -> VideoOut:
    return await service.get_video(db, user, video_id)


@router.post(
    "/{video_id}/view",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Count a view (call when playback starts)",
    description="At most one counted view per viewer per day (signed-in user, or anonymous "
    "viewer identified by an HMAC of IP and user agent). 404 for invisible videos.",
    responses=responses(403, 404),
)
async def record_view(video_id: VideoId, request: Request, user: OptionalUser, db: Db) -> Response:
    await views.record_view(
        db,
        user,
        video_id,
        request.client.host if request.client else None,
        request.headers.get("user-agent"),
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.patch(
    "/{video_id}",
    summary="Edit title, description or visibility (owner)",
    response_model=VideoOut,
    responses=responses(401, 403, 404, 422),
)
async def update_video(
    video_id: VideoId, data: VideoUpdateIn, user: CurrentUser, db: Db
) -> VideoOut:
    return await service.update_video(db, user, video_id, data)


@router.delete(
    "/{video_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a video and its media (owner)",
    responses=responses(401, 403, 404),
)
async def delete_video(video_id: VideoId, user: CurrentUser, db: Db) -> Response:
    await service.delete_video(db, user, video_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/{video_id}/access",
    summary="Channels allowed to watch this private video (owner)",
    response_model=list[AccessEntryOut],
    responses=responses(401, 404),
)
async def list_access(video_id: VideoId, user: CurrentUser, db: Db) -> list[AccessEntryOut]:
    return await service.list_access(db, user, video_id)


@router.put(
    "/{video_id}/access/{handle}",
    summary="Allow a channel to watch this video (owner)",
    description="Idempotent. Applies while the video is private. Up to 50 channels.",
    response_model=AccessEntryOut,
    responses=responses(401, 403, 404, 409, 422),
)
async def grant_access(
    video_id: VideoId, handle: Handle, user: CurrentUser, db: Db
) -> AccessEntryOut:
    return await service.grant_access(db, user, video_id, handle)


@router.delete(
    "/{video_id}/access/{handle}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Revoke a channel's access (owner)",
    description="Takes effect immediately, including for HLS segments (MED-05). Idempotent.",
    responses=responses(401, 403, 404),
)
async def revoke_access(video_id: VideoId, handle: Handle, user: CurrentUser, db: Db) -> Response:
    await service.revoke_access(db, user, video_id, handle)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
