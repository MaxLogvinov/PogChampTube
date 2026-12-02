"""Users and their channels (1:1, shared primary key — docs/database.md)."""

import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    Text,
    false,
    text,
)
from sqlalchemy.dialects.postgresql import CITEXT
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, CreatedAtMixin, TimestampMixin

HANDLE_PATTERN = r"^[a-z0-9_]{3,30}$"
# For path parameters: handles are case-insensitive on input and lowercased by the service.
HANDLE_PATTERN_ANY_CASE = r"^[A-Za-z0-9_]{3,30}$"


class UserRole(enum.StrEnum):
    user = "user"
    moderator = "moderator"
    admin = "admin"


class User(TimestampMixin, Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("length(email) <= 254", name="email_length"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(CITEXT, unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    role: Mapped[UserRole] = mapped_column(
        Enum(UserRole, name="user_role"),
        nullable=False,
        default=UserRole.user,
        server_default=UserRole.user.value,
    )
    is_banned: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    failed_login_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    login_locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    channel: Mapped["Channel"] = relationship(back_populates="user", lazy="joined")


class Channel(CreatedAtMixin, Base):
    __tablename__ = "channels"
    __table_args__ = (
        CheckConstraint(f"handle ~ '{HANDLE_PATTERN}'", name="handle_format"),
        CheckConstraint("length(title) BETWEEN 1 AND 50", name="title_length"),
        CheckConstraint("length(description) <= 1000", name="description_length"),
        CheckConstraint("subscribers_count >= 0", name="subscribers_count_non_negative"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    handle: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    avatar_key: Mapped[str | None] = mapped_column(Text)
    banner_key: Mapped[str | None] = mapped_column(Text)
    subscribers_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )

    user: Mapped[User] = relationship(back_populates="channel")
