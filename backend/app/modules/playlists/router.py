"""HTTP layer for playlists."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.errors import responses
from app.core.security import CurrentUser, OptionalUser
from app.modules.playlists import service
from app.modules.playlists.service import (
    OrderIn,
    PlaylistCard,
    PlaylistIn,
    PlaylistOut,
    PlaylistUpdateIn,
)

router = APIRouter(prefix="/api/v1", tags=["playlists"])
Db = Annotated[AsyncSession, Depends(get_db)]
PlaylistId = Annotated[uuid.UUID, Path()]
VideoId = Annotated[uuid.UUID, Path()]


@router.post(
    "/playlists",
    status_code=status.HTTP_201_CREATED,
    summary="Create a playlist",
    response_model=PlaylistCard,
    responses=responses(401, 403, 409, 422),
)
async def create(data: PlaylistIn, user: CurrentUser, db: Db) -> PlaylistCard:
    return await service.create(db, user, data)


@router.get(
    "/me/playlists",
    summary="My playlists",
    description="With `video_id`, each card says whether it already contains that video.",
    response_model=list[PlaylistCard],
    responses=responses(401),
)
async def my_playlists(
    user: CurrentUser, db: Db, video_id: Annotated[uuid.UUID | None, Query()] = None
) -> list[PlaylistCard]:
    return await service.my_playlists(db, user, video_id)


@router.get(
    "/playlists/{playlist_id}",
    summary="A playlist with the videos the caller may see",
    description="Private playlists: owner only (404 otherwise). Items the caller cannot see "
    "are left out, and counts do not include them (VIS-07, VIS-08).",
    response_model=PlaylistOut,
    responses=responses(404),
)
async def get(playlist_id: PlaylistId, user: OptionalUser, db: Db) -> PlaylistOut:
    return await service.get(db, user, playlist_id)


@router.patch(
    "/playlists/{playlist_id}",
    summary="Edit a playlist (owner)",
    response_model=PlaylistOut,
    responses=responses(401, 403, 404, 422),
)
async def update(
    playlist_id: PlaylistId, data: PlaylistUpdateIn, user: CurrentUser, db: Db
) -> PlaylistOut:
    return await service.update_playlist(db, user, playlist_id, data)


@router.delete(
    "/playlists/{playlist_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a playlist (owner)",
    responses=responses(401, 403, 404),
)
async def delete(playlist_id: PlaylistId, user: CurrentUser, db: Db) -> Response:
    await service.delete_playlist(db, user, playlist_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put(
    "/playlists/{playlist_id}/videos/{video_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Add a video (owner; idempotent)",
    description="Public videos of any channel, and your own unlisted/private ones (PL-02).",
    responses=responses(401, 403, 404, 409),
)
async def add_video(
    playlist_id: PlaylistId, video_id: VideoId, user: CurrentUser, db: Db
) -> Response:
    await service.add_video(db, user, playlist_id, video_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete(
    "/playlists/{playlist_id}/videos/{video_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove a video (owner; idempotent)",
    responses=responses(401, 403, 404),
)
async def remove_video(
    playlist_id: PlaylistId, video_id: VideoId, user: CurrentUser, db: Db
) -> Response:
    await service.remove_video(db, user, playlist_id, video_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put(
    "/playlists/{playlist_id}/order",
    summary="Reorder videos (owner)",
    description="`video_ids` in the new order; ids not in the playlist are ignored.",
    response_model=PlaylistOut,
    responses=responses(401, 403, 404, 422),
)
async def reorder(playlist_id: PlaylistId, data: OrderIn, user: CurrentUser, db: Db) -> PlaylistOut:
    return await service.reorder(db, user, playlist_id, data)
