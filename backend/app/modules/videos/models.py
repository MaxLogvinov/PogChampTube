"""Videos, private-access allowlist (docs/database.md)."""

import enum
import uuid
from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    Text,
    and_,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql.elements import ColumnElement

from app.core.db import Base, CreatedAtMixin, TimestampMixin
from app.modules.users.models import Channel


class VideoVisibility(enum.StrEnum):
    public = "public"
    unlisted = "unlisted"
    private = "private"


class VideoStatus(enum.StrEnum):
    uploading = "uploading"
    queued = "queued"
    processing = "processing"
    ready = "ready"
    failed = "failed"


class ModerationState(enum.StrEnum):
    ok = "ok"
    hidden = "hidden"


def _counter() -> Mapped[int]:
    return mapped_column(Integer, nullable=False, default=0, server_default=text("0"))


class Video(TimestampMixin, Base):
    __tablename__ = "videos"
    __table_args__ = (
        CheckConstraint("length(title) BETWEEN 1 AND 100", name="title_length"),
        CheckConstraint("length(description) <= 5000", name="description_length"),
        CheckConstraint(
            "status <> 'ready' OR (hls_prefix IS NOT NULL AND published_at IS NOT NULL)",
            name="ready_has_media",
        ),
        CheckConstraint(
            "views_count >= 0 AND likes_count >= 0 AND dislikes_count >= 0 AND comments_count >= 0",
            name="counters_non_negative",
        ),
        # Home feed / recommendations: only listed videos, newest first.
        Index(
            "ix_videos_feed",
            text("published_at DESC"),
            text("id DESC"),
            postgresql_where=text(
                "status = 'ready' AND visibility = 'public' AND moderation_state = 'ok'"
            ),
        ),
        Index("ix_videos_channel", "channel_id", text("created_at DESC"), text("id DESC")),
        # Channel tab and same-channel recommendations: listed videos by publication date.
        Index(
            "ix_videos_channel_listed",
            "channel_id",
            text("published_at DESC"),
            text("id DESC"),
            postgresql_where=text(
                "status = 'ready' AND visibility = 'public' AND moderation_state = 'ok'"
            ),
        ),
        Index(
            "ix_videos_title_trgm",
            text("lower(title) gin_trgm_ops"),
            postgresql_using="gin",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    channel_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("channels.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    visibility: Mapped[VideoVisibility] = mapped_column(
        Enum(VideoVisibility, name="video_visibility"),
        nullable=False,
        default=VideoVisibility.public,
        server_default=VideoVisibility.public.value,
    )
    status: Mapped[VideoStatus] = mapped_column(
        Enum(VideoStatus, name="video_status"),
        nullable=False,
        default=VideoStatus.uploading,
        server_default=VideoStatus.uploading.value,
    )
    failure_reason: Mapped[str | None] = mapped_column(Text)
    moderation_state: Mapped[ModerationState] = mapped_column(
        Enum(ModerationState, name="moderation_state"),
        nullable=False,
        default=ModerationState.ok,
        server_default=ModerationState.ok.value,
    )
    raw_key: Mapped[str | None] = mapped_column(Text)
    hls_prefix: Mapped[str | None] = mapped_column(Text)
    thumbnail_key: Mapped[str | None] = mapped_column(Text)
    duration_s: Mapped[int | None] = mapped_column(Integer)
    width: Mapped[int | None] = mapped_column(Integer)
    height: Mapped[int | None] = mapped_column(Integer)
    views_count: Mapped[int] = _counter()
    likes_count: Mapped[int] = _counter()
    dislikes_count: Mapped[int] = _counter()
    comments_count: Mapped[int] = _counter()
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    channel: Mapped[Channel] = relationship(lazy="joined")


class VideoAccess(CreatedAtMixin, Base):
    """Who may watch a private video besides its owner (allowlist)."""

    __tablename__ = "video_access"

    video_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("videos.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True
    )


class VideoView(Base):
    """One counted view per viewer per day (SOC-09). The viewer key is an HMAC, never an IP."""

    __tablename__ = "video_views"

    video_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("videos.id", ondelete="CASCADE"), primary_key=True
    )
    viewer_key: Mapped[bytes] = mapped_column(LargeBinary(32), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True, index=True)


# --- Shorts: decided by the media itself, after processing (no flag to set or fake) ---

SHORT_MAX_DURATION_S = 180


def is_short_media(width: int | None, height: int | None, duration_s: int | None) -> bool:
    """The one rule: vertical and at most 3 minutes, like YouTube Shorts. Unknown sizes or
    duration (not processed yet) mean "not a Short"."""
    return (
        width is not None
        and height is not None
        and duration_s is not None
        and height > width
        and duration_s <= SHORT_MAX_DURATION_S
    )


def is_short(video: Video) -> bool:
    return is_short_media(video.width, video.height, video.duration_s)


def shorts_clause() -> ColumnElement[bool]:
    """SQL form of is_short (the two must agree, NULLs included; tested). NULL-safe, so
    NOT shorts_clause() keeps rows with unknown sizes, as is_short does."""
    return and_(
        Video.width.is_not(None),
        Video.height.is_not(None),
        Video.duration_s.is_not(None),
        Video.height > Video.width,
        Video.duration_s <= SHORT_MAX_DURATION_S,
    )


class WatchHistory(Base):
    """«История»: the last time a signed-in user started playing a video (one row per pair).
    Written together with the view counter; listed through viewable_videos_clause."""

    __tablename__ = "watch_history"
    __table_args__ = (Index("ix_watch_history_user_recent", "user_id", text("watched_at DESC")),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    video_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("videos.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    watched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
