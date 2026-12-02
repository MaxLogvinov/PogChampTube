"""process_image: re-encode an uploaded avatar / banner / thumbnail with Pillow (IMG-*).

Untrusted input, so (threat D3):
- only JPEG, PNG and WebP decoders (`formats=`): no EPS/Ghostscript, PSD, SVG, TIFF …;
- a hard pixel cap checked from the header *before* decoding, and Pillow's
  DecompressionBombWarning turned into an error;
- the output is a fresh WebP without EXIF/GPS (IMG-03), under a new server-generated key.
"""

from __future__ import annotations

import io
import logging
import uuid
import warnings
from dataclasses import dataclass

import anyio.to_thread
from PIL import Image, ImageOps
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core import storage
from app.core.config import get_settings
from app.modules.images.models import ImagePurpose, ImageUpload, ImageUploadStatus
from app.modules.users.models import Channel
from app.modules.videos.models import Video
from app.worker.ffmpeg import ContentError

logger = logging.getLogger(__name__)

MAX_PIXELS = 40_000_000
Image.MAX_IMAGE_PIXELS = MAX_PIXELS
SIZES = {
    ImagePurpose.avatar: (176, 176),
    ImagePurpose.banner: (2048, 1152),
    ImagePurpose.thumbnail: (1280, 720),
}
NOT_AN_IMAGE = "Файл не является изображением JPEG, PNG или WebP"


@dataclass(frozen=True)
class Job:
    upload_id: uuid.UUID
    user_id: uuid.UUID
    purpose: ImagePurpose
    video_id: uuid.UUID | None
    raw_key: str


def reencode(data: bytes, size: tuple[int, int]) -> bytes:
    """Decode safely, crop-to-fill to `size`, return WebP bytes without metadata."""
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        try:
            with Image.open(io.BytesIO(data), formats=["JPEG", "PNG", "WEBP"]) as img:
                # Header only so far: refuse huge images before allocating pixels (IMG-02).
                if img.width * img.height > MAX_PIXELS:
                    raise ContentError("Изображение слишком большое")
                img.load()
                oriented = ImageOps.exif_transpose(img)
                rgb = oriented.convert("RGB")
        except (Image.DecompressionBombWarning, Image.DecompressionBombError):
            raise ContentError("Изображение слишком большое") from None
        except (OSError, ValueError, SyntaxError) as exc:
            raise ContentError(NOT_AN_IMAGE, str(exc)) from None
    fitted = ImageOps.fit(rgb, size, method=Image.Resampling.LANCZOS)
    out = io.BytesIO()
    fitted.save(out, format="WEBP", quality=85, method=4)  # no exif= → no metadata (IMG-03)
    return out.getvalue()


async def run(sessions: async_sessionmaker[AsyncSession], upload_id: uuid.UUID) -> None:
    async with sessions() as db, db.begin():
        row = (
            await db.execute(
                select(
                    ImageUpload.user_id,
                    ImageUpload.purpose,
                    ImageUpload.video_id,
                    ImageUpload.raw_key,
                    ImageUpload.status,
                ).where(ImageUpload.id == upload_id)
            )
        ).first()
    if row is None or row.status != ImageUploadStatus.processing:
        return
    job = Job(upload_id, row.user_id, row.purpose, row.video_id, row.raw_key)

    data = await anyio.to_thread.run_sync(_download, job.raw_key)
    webp = await anyio.to_thread.run_sync(reencode, data, SIZES[job.purpose])
    name = uuid.uuid4().hex
    key = f"v/{job.video_id}/thumb_{name}.webp" if job.video_id else f"i/{name}.webp"
    await anyio.to_thread.run_sync(_put, key, webp)

    old_key: str | None = None
    async with sessions() as db, db.begin():
        if job.purpose == ImagePurpose.thumbnail:
            # Row lock: concurrent uploads for the same video replace keys one at a time.
            old_key = await db.scalar(
                select(Video.thumbnail_key).where(Video.id == job.video_id).with_for_update()
            )
            target = await db.scalar(
                update(Video)
                .where(Video.id == job.video_id)
                .values(thumbnail_key=key, updated_at=func.now())
                .returning(Video.id)
                .execution_options(synchronize_session=False)
            )
        else:
            column = (
                Channel.avatar_key if job.purpose == ImagePurpose.avatar else Channel.banner_key
            )
            old_key = await db.scalar(
                select(column).where(Channel.id == job.user_id).with_for_update()
            )
            target = await db.scalar(
                update(Channel)
                .where(Channel.id == job.user_id)
                .values({column.key: key})
                .returning(Channel.id)
                .execution_options(synchronize_session=False)
            )
        await db.execute(
            update(ImageUpload)
            .where(ImageUpload.id == job.upload_id)
            .values(status=ImageUploadStatus.done if target else ImageUploadStatus.failed)
            .execution_options(synchronize_session=False)
        )
    # Cleanup: the source, and the replaced image (never the auto thumbnail of the video).
    for stale, bucket in ((job.raw_key, "raw"), (old_key if target else key, "media")):
        if stale and (bucket == "raw" or "/thumb_" in stale or stale.startswith("i/")):
            try:
                await anyio.to_thread.run_sync(_delete, bucket, stale)
            except Exception:
                logger.warning("could not delete %s/%s", bucket, stale, exc_info=True)


async def mark_failed(
    sessions: async_sessionmaker[AsyncSession], upload_id: uuid.UUID, reason: str
) -> None:
    async with sessions() as db, db.begin():
        raw_key = await db.scalar(select(ImageUpload.raw_key).where(ImageUpload.id == upload_id))
        await db.execute(
            update(ImageUpload)
            .where(ImageUpload.id == upload_id)
            .values(status=ImageUploadStatus.failed, failure_reason=reason)
            .execution_options(synchronize_session=False)
        )
    if raw_key:
        try:
            await anyio.to_thread.run_sync(_delete, "raw", raw_key)
        except Exception:
            logger.warning("could not delete raw image %s", raw_key, exc_info=True)


def _download(key: str) -> bytes:
    s = get_settings()
    obj = storage.get_s3_client().get_object(Bucket=s.s3_bucket_raw, Key=key)
    return bytes(obj["Body"].read(6 * 1024**2))  # the policy caps uploads at 5 MB


def _put(key: str, data: bytes) -> None:
    storage.get_s3_client().put_object(
        Bucket=get_settings().s3_bucket_media, Key=key, Body=data, ContentType="image/webp"
    )


def _delete(bucket: str, key: str) -> None:
    s = get_settings()
    storage.get_s3_client().delete_object(
        Bucket=s.s3_bucket_raw if bucket == "raw" else s.s3_bucket_media, Key=key
    )
