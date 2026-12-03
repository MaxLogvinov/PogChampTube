"""Authorise one media request for nginx `auth_request` (ADR-0008).

Every playlist, segment and thumbnail request is checked: revoking access (visibility change,
allowlist removal, logout, ban, moderation) takes effect from the very next request.
"""

import re
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import raiseload

from app.core import policies, storage
from app.core.config import get_settings
from app.modules.moderation.models import Report, ReportStatus
from app.modules.users.models import User
from app.modules.videos.models import Video, VideoAccess

# Strict whitelist of servable paths. Anything else — traversal, encoded dots, extra
# segments, query strings, other prefixes — is denied without touching storage (MED-06).
VIDEO_PATH = re.compile(
    r"^/media/v/(?P<id>[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})/"
    r"(?P<rest>master\.m3u8|(?:360p|720p)/(?:index\.m3u8|seg_\d{5}\.ts)"
    r"|thumb\.jpg|thumb_[0-9a-f]{32}\.webp)$"
)
IMAGE_PATH = re.compile(r"^/media/(?P<key>i/[0-9a-f]{32}\.webp)$")


async def authorize(db: AsyncSession, actor: User | None, original_uri: str) -> str | None:
    """Return the presigned upstream path for nginx, or None to deny."""
    ttl = get_settings().media_url_ttl_s

    image = IMAGE_PATH.fullmatch(original_uri)
    if image:  # channel avatars and banners are public by definition
        return storage.presign_media_path(image["key"], ttl)

    match = VIDEO_PATH.fullmatch(original_uri)
    if not match:
        return None
    video_id = uuid.UUID(match["id"])
    rest = match["rest"]

    async with db.begin():
        # No channel join: this runs for every HLS segment.
        video = await db.scalar(
            select(Video).options(raiseload(Video.channel)).where(Video.id == video_id)
        )
        if video is None:
            return None
        is_allowed = actor is not None and (
            await db.scalar(
                select(VideoAccess.user_id).where(
                    VideoAccess.video_id == video_id, VideoAccess.user_id == actor.id
                )
            )
            is not None
        )
        # Only staff need the report lookup (private videos under review): keep the hot path
        # (every HLS segment of every viewer) at the queries it already had.
        has_report = policies.is_staff(actor) and (
            await db.scalar(
                select(Report.id)
                .where(Report.video_id == video_id, Report.status == ReportStatus.open)
                .limit(1)
            )
            is not None
        )
        if not policies.can_play_video(
            actor, video, is_allowed=is_allowed, has_open_report=has_report
        ):
            return None
        key = f"v/{video_id}/{rest}"
        # A custom thumbnail is servable only while it is the current one.
        if rest.startswith("thumb_") and key != video.thumbnail_key:
            return None
    return storage.presign_media_path(key, ttl)
