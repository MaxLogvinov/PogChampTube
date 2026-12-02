"""transcode_video: raw upload → ffprobe checks → HLS 360p/720p + thumbnail → media bucket.

The worker DB role sees only the columns it needs: queries select columns explicitly and
never load the ORM `Video` entity (whose eager channel join it may not read).
Idempotent: outputs go to deterministic keys `v/{video_id}/…`, so a re-run after a crash
simply overwrites them (ADR-0003).
"""

from __future__ import annotations

import logging
import shutil
import uuid
from pathlib import Path

import anyio.to_thread
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core import storage
from app.core.config import get_settings
from app.modules.videos.models import Video, VideoStatus
from app.worker import ffmpeg

logger = logging.getLogger(__name__)


async def run(
    sessions: async_sessionmaker[AsyncSession], job_id: uuid.UUID, video_id: uuid.UUID
) -> None:
    s = get_settings()
    async with sessions() as db, db.begin():
        raw_key = await db.scalar(
            select(Video.raw_key).where(
                Video.id == video_id, Video.status == VideoStatus.processing
            )
        )
    if raw_key is None:
        logger.info("video %s is gone or not processing; nothing to do", video_id)
        return

    workdir = Path(s.worker_scratch_dir) / str(job_id)
    shutil.rmtree(workdir, ignore_errors=True)  # leftovers of a crashed attempt
    out = workdir / "out"
    out.mkdir(parents=True)
    src = workdir / "source"
    try:
        await anyio.to_thread.run_sync(storage.download_raw, raw_key, src)
        probe = await ffmpeg.probe(src)
        ffmpeg.validate(
            probe,
            max_duration_s=s.max_duration_s,
            max_dimension_px=s.max_dimension_px,
            max_fps=s.max_fps,
        )
        entries = []
        for variant in ffmpeg.variants_for(probe):
            w, h = await ffmpeg.transcode_variant(
                src,
                out / variant.name,
                probe,
                variant,
                max_duration_s=s.max_duration_s,
                timeout_s=s.transcode_timeout_s,
            )
            entries.append((variant, w, h))
        (out / "master.m3u8").write_text(ffmpeg.master_playlist(entries), encoding="utf-8")
        await ffmpeg.thumbnail(src, out / "thumb.jpg", at_s=probe.duration_s * 0.1)

        prefix = f"v/{video_id}/"
        await anyio.to_thread.run_sync(storage.upload_media_dir, out, prefix)

        async with sessions() as db, db.begin():
            # Conditional: if the owner deleted the video meanwhile, nothing matches (WRK-13).
            done = await db.scalar(
                update(Video)
                .where(Video.id == video_id, Video.status == VideoStatus.processing)
                .values(
                    status=VideoStatus.ready,
                    failure_reason=None,
                    hls_prefix=prefix,
                    thumbnail_key=f"{prefix}thumb.jpg",
                    duration_s=round(min(probe.duration_s, s.max_duration_s)),
                    width=probe.width,
                    height=probe.height,
                    published_at=func.coalesce(Video.published_at, func.now()),
                    raw_key=None,
                    updated_at=func.now(),
                )
                .returning(Video.id)
                .execution_options(synchronize_session=False)
            )
        if done is None:
            logger.info("video %s was deleted during processing; removing its media", video_id)
            await anyio.to_thread.run_sync(storage.delete_media_prefix, prefix)
        # The source is no longer needed (WRK-11). Lifecycle on `raw` is the safety net.
        try:
            await anyio.to_thread.run_sync(storage.delete_raw, raw_key)
        except Exception:
            logger.warning("could not delete raw object of video %s", video_id, exc_info=True)
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


async def mark_failed(
    sessions: async_sessionmaker[AsyncSession], video_id: uuid.UUID, reason: str
) -> None:
    async with sessions() as db, db.begin():
        await db.execute(
            update(Video)
            .where(
                Video.id == video_id,
                Video.status.in_([VideoStatus.processing, VideoStatus.queued]),
            )
            .values(status=VideoStatus.failed, failure_reason=reason, updated_at=func.now())
            .execution_options(synchronize_session=False)
        )


async def requeue(sessions: async_sessionmaker[AsyncSession], video_id: uuid.UUID) -> None:
    async with sessions() as db, db.begin():
        await db.execute(
            update(Video)
            .where(Video.id == video_id, Video.status == VideoStatus.processing)
            .values(status=VideoStatus.queued, updated_at=func.now())
            .execution_options(synchronize_session=False)
        )
