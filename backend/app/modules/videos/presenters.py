"""Shared response shapes for videos and channels in lists (cards)."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel

from app.core.storage import media_url
from app.modules.auth.schemas import ChannelBrief
from app.modules.users.models import Channel
from app.modules.videos.models import Video, VideoStatus, VideoVisibility, is_short

SNIPPET_LEN = 160


def channel_brief(channel: Channel) -> ChannelBrief:
    return ChannelBrief(
        id=channel.id,
        handle=channel.handle,
        title=channel.title,
        avatar_url=media_url(channel.avatar_key),
    )


class VideoCard(BaseModel):
    id: uuid.UUID
    title: str
    duration_s: int | None
    views_count: int
    published_at: datetime | None
    thumbnail_url: str | None
    visibility: VideoVisibility
    status: VideoStatus
    channel: ChannelBrief
    is_short: bool  # vertical and at most 3 minutes
    description_snippet: str  # first lines of the description, for search results


def video_card(video: Video, *, can_play: bool = True) -> VideoCard:
    return VideoCard(
        id=video.id,
        title=video.title,
        duration_s=video.duration_s,
        views_count=video.views_count,
        published_at=video.published_at,
        thumbnail_url=media_url(video.thumbnail_key) if can_play else None,
        visibility=video.visibility,
        status=video.status,
        channel=channel_brief(video.channel),
        is_short=is_short(video),
        description_snippet=video.description[:SNIPPET_LEN],
    )
