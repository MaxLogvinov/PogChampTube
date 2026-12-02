"""User → channel subscriptions. channels.id == users.id, so self-subscription is a CHECK."""

import uuid

from sqlalchemy import CheckConstraint, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, CreatedAtMixin


class Subscription(CreatedAtMixin, Base):
    __tablename__ = "subscriptions"
    __table_args__ = (CheckConstraint("subscriber_id <> channel_id", name="not_self"),)

    subscriber_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    channel_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("channels.id", ondelete="CASCADE"), primary_key=True, index=True
    )
