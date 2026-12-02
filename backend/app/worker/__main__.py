"""Worker process: `python -m app.worker`.

Loop: claim a job (SKIP LOCKED) → run its handler → mark done / retry / failed.
A separate task writes the heartbeat for the Docker healthcheck, and a daily timer does
housekeeping (docs/database.md → "Уборка").
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import signal
import time
import uuid
from datetime import timedelta

from sqlalchemy import and_, delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.core.db import get_sessionmaker, ping_database
from app.modules.auth.models import Session
from app.modules.videos.models import Video, VideoStatus
from app.worker import jobs
from app.worker.ffmpeg import ContentError
from app.worker.handlers import delete_media, transcode
from app.worker.healthcheck import HEARTBEAT_FILE
from app.worker.models import Job, JobStatus, JobType

logger = logging.getLogger("app.worker")

HOUSEKEEPING_EVERY_S = 24 * 3600
GENERIC_FAILURE = "Не удалось обработать видео. Попробуйте загрузить его ещё раз."
MAX_ERROR_LEN = 2000


def lease() -> timedelta:
    # Longer than the longest handler, so a live job is never re-claimed (ADR-0003).
    return timedelta(seconds=get_settings().transcode_timeout_s + 300)


def backoff(attempt: int) -> timedelta:
    return timedelta(seconds=min(30 * 2 ** (attempt - 1), 3600))


async def claim_next(sessions: async_sessionmaker[AsyncSession]) -> jobs.ClaimedJob | None:
    async with sessions() as db, db.begin():
        job = await jobs.claim(db, lease())
        if job is not None and job.type == JobType.transcode_video:
            # Same transaction as the claim: the video shows "processing" (database.md).
            await db.execute(
                update(Video)
                .where(
                    Video.id == uuid.UUID(job.payload["video_id"]),
                    Video.status.in_([VideoStatus.queued, VideoStatus.processing]),
                )
                .values(status=VideoStatus.processing, updated_at=func.now())
                .execution_options(synchronize_session=False)
            )
        return job


async def finish(
    sessions: async_sessionmaker[AsyncSession],
    job: jobs.ClaimedJob,
    status: JobStatus,
    *,
    error: str | None = None,
    retry_in: timedelta | None = None,
) -> None:
    values: dict[str, object] = {"status": status, "locked_until": None, "updated_at": func.now()}
    if error is not None:
        values["last_error"] = error[:MAX_ERROR_LEN]
    if retry_in is not None:
        values["run_after"] = func.now() + retry_in
    async with sessions() as db, db.begin():
        await db.execute(
            update(Job)
            .where(Job.id == job.id)
            .values(**values)
            .execution_options(synchronize_session=False)
        )


async def process(sessions: async_sessionmaker[AsyncSession], job: jobs.ClaimedJob) -> None:
    video_id = uuid.UUID(job.payload["video_id"]) if "video_id" in job.payload else None
    try:
        if job.type == JobType.transcode_video and video_id:
            await transcode.run(sessions, job.id, video_id)
        elif job.type == JobType.delete_media:
            await delete_media.run(job.payload)
        else:
            raise NotImplementedError(f"no handler for {job.type}")
    except ContentError as exc:
        # The file is the problem: fail now, no retries (WRK-03…WRK-05).
        logger.info("job %s: content rejected: %s", job.id, exc)
        if video_id:
            await transcode.mark_failed(sessions, video_id, exc.user_message)
        await finish(sessions, job, JobStatus.failed, error=str(exc))
        return
    except Exception as exc:
        logger.exception("job %s (%s) failed, attempt %s", job.id, job.type, job.attempts)
        if job.attempts < job.max_attempts:  # infrastructure trouble: retry later (WRK-08)
            if video_id:
                await transcode.requeue(sessions, video_id)
            await finish(
                sessions, job, JobStatus.queued, error=repr(exc), retry_in=backoff(job.attempts)
            )
        else:
            if video_id:
                await transcode.mark_failed(sessions, video_id, GENERIC_FAILURE)
            await finish(sessions, job, JobStatus.failed, error=repr(exc))
        return
    await finish(sessions, job, JobStatus.done)
    logger.info("job %s (%s) done", job.id, job.type)


async def housekeeping(sessions: async_sessionmaker[AsyncSession]) -> None:
    """Daily cleanup (docs/database.md → "Уборка")."""
    async with sessions() as db, db.begin():
        await db.execute(
            delete(Session).where(
                (Session.expires_at < func.now())
                | (Session.last_seen_at < func.now() - timedelta(days=7))
            )
        )
        await db.execute(
            delete(Job).where(
                Job.status.in_([JobStatus.done, JobStatus.failed]),
                Job.updated_at < func.now() - timedelta(days=7),
            )
        )
        # Poison jobs: the worker died on them max_attempts times (e.g. OOM) — give up.
        stale = (
            await db.execute(
                select(Job.id, Job.payload).where(
                    and_(
                        Job.status == JobStatus.running,
                        Job.locked_until < func.now(),
                        Job.attempts >= Job.max_attempts,
                    )
                )
            )
        ).all()
        for job_id, payload in stale:
            await db.execute(
                update(Job)
                .where(Job.id == job_id)
                .values(status=JobStatus.failed, last_error="lease expired too many times")
                .execution_options(synchronize_session=False)
            )
            if "video_id" in payload:
                await db.execute(
                    update(Video)
                    .where(
                        Video.id == uuid.UUID(payload["video_id"]),
                        Video.status.in_([VideoStatus.queued, VideoStatus.processing]),
                    )
                    .values(status=VideoStatus.failed, failure_reason=GENERIC_FAILURE)
                    .execution_options(synchronize_session=False)
                )
    logger.info("housekeeping done (%s stale jobs failed)", len(stale))


async def heartbeat(stop: asyncio.Event) -> None:
    while not stop.is_set():
        try:
            await ping_database()
            HEARTBEAT_FILE.write_text(str(time.time()))
        except Exception:
            logger.exception("worker: database unavailable")
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), timeout=5)


async def run() -> None:
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)

    sessions = get_sessionmaker()
    beat = asyncio.create_task(heartbeat(stop))
    next_housekeeping = 0.0
    logger.info("worker started")
    while not stop.is_set():
        try:
            if time.monotonic() >= next_housekeeping:
                await housekeeping(sessions)
                next_housekeeping = time.monotonic() + HOUSEKEEPING_EVERY_S
            job = await claim_next(sessions)
        except Exception:
            logger.exception("worker: cannot claim jobs")
            job = None
        if job is not None:
            await process(sessions, job)
            continue
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), timeout=get_settings().worker_poll_interval_s)
    await beat
    logger.info("worker stopped")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    asyncio.run(run())
