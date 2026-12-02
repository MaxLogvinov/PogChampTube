"""Playlists and their ordered items (docs/database.md)."""

import enum
import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Enum, ForeignKey, Index, Integer, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TimestampMixin


class PlaylistVisibility(enum.StrEnum):
    public = "public"
    unlisted = "unlisted"
    private = "private"


class Playlist(TimestampMixin, Base):
    __tablename__ = "playlists"
    __table_args__ = (
        CheckConstraint("length(title) BETWEEN 1 AND 150", name="title_length"),
        CheckConstraint("length(description) <= 1000", name="description_length"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    channel_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("channels.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    visibility: Mapped[PlaylistVisibility] = mapped_column(
        Enum(PlaylistVisibility, name="playlist_visibility"),
        nullable=False,
        default=PlaylistVisibility.public,
        server_default=PlaylistVisibility.public.value,
    )


class PlaylistItem(Base):
    __tablename__ = "playlist_items"
    __table_args__ = (Index("ix_playlist_items_order", "playlist_id", "position"),)

    playlist_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("playlists.id", ondelete="CASCADE"), primary_key=True
    )
    video_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("videos.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    added_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
