"""HTTP layer for channels and subscriptions."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.errors import responses
from app.core.pagination import Cursor, Limit, Page
from app.core.security import CurrentUser, OptionalUser
from app.modules.auth.schemas import ChannelBrief
from app.modules.channels import service
from app.modules.channels.service import ChannelOut, ChannelUpdateIn, SubscriptionOut
from app.modules.playlists import service as playlists
from app.modules.playlists.service import PlaylistCard
from app.modules.users.models import HANDLE_PATTERN_ANY_CASE
from app.modules.videos.presenters import VideoCard

router = APIRouter(prefix="/api/v1", tags=["channels"])
Db = Annotated[AsyncSession, Depends(get_db)]
Handle = Annotated[str, Path(pattern=HANDLE_PATTERN_ANY_CASE, description="Channel @handle")]


@router.get(
    "/channels/{handle}",
    summary="Channel page header",
    description="`videos_count` counts only videos listed for everyone.",
    response_model=ChannelOut,
    responses=responses(404),
)
async def get_channel(handle: Handle, user: OptionalUser, db: Db) -> ChannelOut:
    return await service.get_channel(db, user, handle)


@router.get(
    "/channels/{handle}/videos",
    summary="The channel's «Видео» tab (public, ready videos), newest first",
    response_model=Page[VideoCard],
    responses=responses(404, 422),
)
async def channel_videos(
    handle: Handle, db: Db, cursor: Cursor = None, limit: Limit = 24
) -> Page[VideoCard]:
    return await service.channel_videos(db, handle, cursor, limit)


@router.get(
    "/channels/{handle}/playlists",
    summary="The channel's «Плейлисты» tab (public ones; all for the owner)",
    response_model=list[PlaylistCard],
    responses=responses(404),
)
async def channel_playlists(handle: Handle, user: OptionalUser, db: Db) -> list[PlaylistCard]:
    return await playlists.channel_playlists(db, user, handle)


@router.put(
    "/channels/{handle}/subscription",
    summary="Subscribe (idempotent)",
    response_model=SubscriptionOut,
    responses=responses(401, 403, 404, 422),
)
async def subscribe(handle: Handle, user: CurrentUser, db: Db) -> SubscriptionOut:
    return await service.subscribe(db, user, handle)


@router.delete(
    "/channels/{handle}/subscription",
    summary="Unsubscribe (idempotent)",
    response_model=SubscriptionOut,
    responses=responses(401, 403, 404, 422),
)
async def unsubscribe(handle: Handle, user: CurrentUser, db: Db) -> SubscriptionOut:
    return await service.unsubscribe(db, user, handle)


@router.get(
    "/me/subscriptions",
    summary="Channels I am subscribed to (sidebar)",
    response_model=list[ChannelBrief],
    responses=responses(401),
)
async def my_subscriptions(user: CurrentUser, db: Db) -> list[ChannelBrief]:
    return await service.my_subscriptions(db, user)


@router.patch(
    "/me/channel",
    summary="Edit my channel's title and description",
    description="The handle cannot be changed (CH-02). Avatar and banner: see `/images`.",
    response_model=ChannelOut,
    responses=responses(401, 403, 422),
)
async def update_my_channel(data: ChannelUpdateIn, user: CurrentUser, db: Db) -> ChannelOut:
    return await service.update_my_channel(db, user, data)
