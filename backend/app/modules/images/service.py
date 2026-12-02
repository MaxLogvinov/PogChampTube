"""Avatar, banner and custom thumbnail uploads (ADR-0007, IMG-*).

Same flow as videos: presigned POST straight to storage (≤ 5 MB, image/*), then `complete`
queues a `process_image` job in the same transaction; the worker re-encodes with Pillow.
"""

import uuid

from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, model_validator
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import policies, storage
from app.core.config import get_settings
from app.core.errors import AppError, NotFound
from app.modules.images.models import ImagePurpose, ImageUpload, ImageUploadStatus
from app.modules.users.models import Channel, User
from app.modules.videos.models import Video, VideoStatus
from app.modules.videos.schemas import UploadTicket
from app.modules.videos.service import InvalidState, UploadMissing
from app.worker.jobs import enqueue
from app.worker.models import JobType

MAX_IMAGE_BYTES = 5 * 1024**2
MAX_PENDING_IMAGES = 5


class ImageUploadIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    purpose: ImagePurpose
    video_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _video_only_for_thumbnail(self) -> "ImageUploadIn":
        if (self.purpose == ImagePurpose.thumbnail) != (self.video_id is not None):
            raise ValueError("video_id is required for a thumbnail and only for a thumbnail")
        return self


class ImageUploadOut(BaseModel):
    id: uuid.UUID
    purpose: ImagePurpose
    status: ImageUploadStatus
    failure_reason: str | None


class ImageTicketOut(BaseModel):
    image: ImageUploadOut
    upload: UploadTicket


class ImageTooLarge(AppError):
    status_code = 413
    code = "upload_too_large"
    message = "Images are limited to 5 MB"


class TooManyImages(AppError):
    status_code = 429
    code = "too_many_uploads"
    message = "Too many unfinished image uploads"


def _out(row: ImageUpload) -> ImageUploadOut:
    return ImageUploadOut(
        id=row.id, purpose=row.purpose, status=row.status, failure_reason=row.failure_reason
    )


async def start_upload(db: AsyncSession, actor: User, data: ImageUploadIn) -> ImageTicketOut:
    s = get_settings()
    async with db.begin():
        if data.video_id is not None:
            video = await db.get(Video, data.video_id)
            if video is None or not policies.can_edit_video(actor, video):
                raise NotFound()  # someone else's video: no policy for it (IMG-04)
            if video.status != VideoStatus.ready:
                raise InvalidState()  # processing would overwrite the custom thumbnail
        await db.execute(select(Channel.id).where(Channel.id == actor.id).with_for_update())
        pending = await db.scalar(
            select(func.count())
            .select_from(ImageUpload)
            .where(
                ImageUpload.user_id == actor.id,
                ImageUpload.status.in_([ImageUploadStatus.pending, ImageUploadStatus.processing]),
                ImageUpload.created_at > func.now() - func.make_interval(0, 0, 0, 1),
            )
        )
        if (pending or 0) >= MAX_PENDING_IMAGES:
            raise TooManyImages()
        row = ImageUpload(
            user_id=actor.id,
            purpose=data.purpose,
            video_id=data.video_id,
            raw_key=f"img-{uuid.uuid4().hex}",  # server-generated (invariant 6)
        )
        db.add(row)
        await db.flush()
        out = _out(row)
    post = storage.presign_upload(
        row.raw_key,
        max_bytes=MAX_IMAGE_BYTES,
        content_type_prefix="image/",
        expires_s=s.upload_policy_ttl_s,
    )
    ticket = UploadTicket(
        url=post.url,
        fields=post.fields,
        max_bytes=MAX_IMAGE_BYTES,
        expires_in_s=s.upload_policy_ttl_s,
    )
    return ImageTicketOut(image=out, upload=ticket)


async def _owned(db: AsyncSession, actor: User, upload_id: uuid.UUID) -> ImageUpload:
    row = await db.get(ImageUpload, upload_id, populate_existing=True)
    if row is None or not policies.can_manage_image_upload(actor, row.user_id):
        raise NotFound()  # only the upload issued to this user (IMG-04)
    return row


async def complete(db: AsyncSession, actor: User, upload_id: uuid.UUID) -> ImageUploadOut:
    async with db.begin():
        row = await _owned(db, actor, upload_id)
        if row.status != ImageUploadStatus.pending:
            raise InvalidState()
        raw_key = row.raw_key
    size = await run_in_threadpool(storage.raw_object_size, raw_key)
    if size is None:
        raise UploadMissing()
    if size > MAX_IMAGE_BYTES:
        raise ImageTooLarge()
    async with db.begin():
        moved = await db.scalar(
            update(ImageUpload)
            .where(ImageUpload.id == upload_id, ImageUpload.status == ImageUploadStatus.pending)
            .values(status=ImageUploadStatus.processing)
            .returning(ImageUpload.id)
            .execution_options(synchronize_session=False)
        )
        if moved is None:
            raise InvalidState()
        enqueue(db, JobType.process_image, {"image_upload_id": str(upload_id)})
    return await get(db, actor, upload_id)


async def get(db: AsyncSession, actor: User, upload_id: uuid.UUID) -> ImageUploadOut:
    async with db.begin():
        return _out(await _owned(db, actor, upload_id))
