"""Image uploads (avatar, banner, custom thumbnail) awaiting processing (docs/database.md).
The row proves the server issued this raw key to this user for this purpose (IMG-04)."""

import enum
import uuid

from sqlalchemy import CheckConstraint, Enum, ForeignKey, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, CreatedAtMixin


class ImagePurpose(enum.StrEnum):
    avatar = "avatar"
    banner = "banner"
    thumbnail = "thumbnail"


class ImageUploadStatus(enum.StrEnum):
    pending = "pending"
    processing = "processing"
    done = "done"
    failed = "failed"


class ImageUpload(CreatedAtMixin, Base):
    __tablename__ = "image_uploads"
    __table_args__ = (
        CheckConstraint(
            "(purpose = 'thumbnail') = (video_id IS NOT NULL)", name="thumbnail_has_video"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    purpose: Mapped[ImagePurpose] = mapped_column(
        Enum(ImagePurpose, name="image_purpose"), nullable=False
    )
    video_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("videos.id", ondelete="CASCADE"), index=True
    )
    raw_key: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[ImageUploadStatus] = mapped_column(
        Enum(ImageUploadStatus, name="image_upload_status"),
        nullable=False,
        default=ImageUploadStatus.pending,
        server_default=ImageUploadStatus.pending.value,
    )
    failure_reason: Mapped[str | None] = mapped_column(Text)
