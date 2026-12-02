"""Likes/dislikes: one row per (user, video), value ±1 (docs/database.md)."""

import uuid

from sqlalchemy import CheckConstraint, ForeignKey, SmallInteger
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, CreatedAtMixin


class VideoReaction(CreatedAtMixin, Base):
    __tablename__ = "video_reactions"
    __table_args__ = (CheckConstraint("value IN (-1, 1)", name="value_is_like_or_dislike"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    video_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("videos.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    value: Mapped[int] = mapped_column(SmallInteger, nullable=False)
