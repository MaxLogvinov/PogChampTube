"""Worker process: `python -m app.worker`.

Loop: claim a job (SKIP LOCKED) → run its handler → mark done / retry / failed.

Leases (ADR-0003): a claimed job holds a short lease that a background task renews while the
handler is alive. A crashed worker stops renewing, so its job becomes claimable within
LEASE seconds; a live job is never taken over, however long the transcode runs.
On SIGTERM the handler is cancelled (ffmpeg is killed) and the job goes back to the queue
without spending an attempt.
"""

from __future__ import annotations

import asyncio
import contextlib
import ctypes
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
from app.modules.videos.models import Video, VideoStatus, VideoView
from app.worker import jobs
from app.worker.ffmpeg import ContentError
from app.worker.handlers import delete_media, process_image, transcode
from app.worker.healthcheck import HEARTBEAT_FILE
from app.worker.models import Job, JobStatus, JobType

logger = logging.getLogger("app.worker")

LEASE = timedelta(minutes=2)
LEASE_RENEW_EVERY_S = 30
HOUSEKEEPING_EVERY_S = 24 * 3600
GENERIC_FAILURE = "Не удалось обработать видео. Попробуйте загрузить его ещё раз."
MAX_ERROR_LEN = 2000


def backoff(attempt: int) -> timedelta:
    return timedelta(seconds=min(30 * 2 ** (attempt - 1), 3600))


def _video_id(job: jobs.ClaimedJob) -> uuid.UUID | None:
    raw = job.payload.get("video_id")
    return uuid.UUID(raw) if raw else None


async def claim_next(sessions: async_sessionmaker[AsyncSession]) -> jobs.ClaimedJob | None:
    async with sessions() as db, db.begin():
        job = await jobs.claim(db, LEASE)
        video_id = _video_id(job) if job else None
        if job is not None and job.type == JobType.transcode_video and video_id:
            # Same transaction as the claim: the video shows "processing" (database.md).
            await db.execute(
                update(Video)
                .where(
                    Video.id == video_id,
                    Video.status.in_([VideoStatus.queued, VideoStatus.processing]),
                )
                .values(status=VideoStatus.processing, updated_at=func.now())
                .execution_options(synchronize_session=False)
            )
        return job


async def renew_lease(sessions: async_sessionmaker[AsyncSession], job_id: uuid.UUID) -> None:
    """Keep extending the lease while the handler runs (cancelled when it ends)."""
    while True:
        await asyncio.sleep(LEASE_RENEW_EVERY_S)
        async with sessions() as db, db.begin():
            await db.execute(
                update(Job)
                .where(Job.id == job_id, Job.status == JobStatus.running)
                .values(locked_until=func.now() + LEASE)
                .execution_options(synchronize_session=False)
            )


async def finish(
    sessions: async_sessionmaker[AsyncSession],
    job: jobs.ClaimedJob,
    status: JobStatus,
    *,
    error: str | None = None,
    retry_in: timedelta | None = None,
    refund_attempt: bool = False,
) -> None:
    values: dict[str, object] = {"status": status, "locked_until": None, "updated_at": func.now()}
    if error is not None:
        values["last_error"] = error[:MAX_ERROR_LEN]
    if retry_in is not None:
        values["run_after"] = func.now() + retry_in
    if refund_attempt:
        values["attempts"] = Job.attempts - 1
    async with sessions() as db, db.begin():
        # Only the run that holds the current claim may record the outcome: a stale run
        # (its lease expired and the job was re-claimed) must not overwrite the new one.
        await db.execute(
            update(Job)
            .where(
                Job.id == job.id,
                Job.attempts == job.attempts,
                Job.status == JobStatus.running,
            )
            .values(**values)
            .execution_options(synchronize_session=False)
        )


async def process(sessions: async_sessionmaker[AsyncSession], job: jobs.ClaimedJob) -> None:
    video_id = _video_id(job)
    image_id = (
        uuid.UUID(job.payload["image_upload_id"]) if "image_upload_id" in job.payload else None
    )
    renewer = asyncio.create_task(renew_lease(sessions, job.id))
    try:
        if job.type == JobType.transcode_video and video_id:
            await transcode.run(sessions, job.id, video_id, job.attempts)
        elif job.type == JobType.process_image and image_id:
            await process_image.run(sessions, image_id)
        elif job.type == JobType.delete_media:
            await delete_media.run(job.payload)
        else:
            raise NotImplementedError(f"no handler for {job.type}")
    except asyncio.CancelledError:
        # Shutdown: put the job back without spending an attempt; another start resumes it.
        logger.info("job %s interrupted by shutdown; re-queued", job.id)
        if video_id:
            await transcode.requeue(sessions, video_id)
        await finish(sessions, job, JobStatus.queued, refund_attempt=True)
        raise
    except ContentError as exc:
        # The file is the problem: fail now, no retries (WRK-03…WRK-05).
        logger.info("job %s: content rejected: %s", job.id, exc)
        if video_id:
            await transcode.mark_failed(sessions, video_id, exc.user_message)
        if image_id:
            await process_image.mark_failed(sessions, image_id, exc.user_message)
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
            if image_id:
                await process_image.mark_failed(
                    sessions, image_id, "Не удалось обработать изображение"
                )
            await finish(sessions, job, JobStatus.failed, error=repr(exc))
        return
    finally:
        renewer.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await renewer
    await finish(sessions, job, JobStatus.done)
    logger.info("job %s (%s) done", job.id, job.type)


async def fail_exhausted_jobs(sessions: async_sessionmaker[AsyncSession]) -> int:
    """Poison jobs: the worker died on them max_attempts times (e.g. OOM) and the lease
    expired — give up instead of retrying forever (WRK-14). Cheap; runs every cycle."""
    async with sessions() as db, db.begin():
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
            if payload.get("video_id"):
                await db.execute(
                    update(Video)
                    .where(
                        Video.id == uuid.UUID(payload["video_id"]),
                        Video.status.in_([VideoStatus.queued, VideoStatus.processing]),
                    )
                    .values(status=VideoStatus.failed, failure_reason=GENERIC_FAILURE)
                    .execution_options(synchronize_session=False)
                )
    if stale:
        logger.warning("%s exhausted jobs marked failed", len(stale))
    return len(stale)


async def housekeeping(sessions: async_sessionmaker[AsyncSession]) -> None:
    """Daily cleanup (docs/database.md → "Уборка")."""
    async with sessions() as db, db.begin():
        await db.execute(
            delete(Session)
            .where(
                (Session.expires_at < func.now())
                | (Session.last_seen_at < func.now() - timedelta(days=7))
            )
            .execution_options(synchronize_session=False)
        )
        await db.execute(
            delete(Job)
            .where(
                Job.status.in_([JobStatus.done, JobStatus.failed]),
                Job.updated_at < func.now() - timedelta(days=7),
            )
            .execution_options(synchronize_session=False)
        )
        # synchronize_session=False: no ORM pre-SELECT of primary keys, which the worker
        # role may not read (it only has SELECT on video_views.day).
        await db.execute(
            delete(VideoView)
            .where(VideoView.day < func.current_date() - 30)
            .execution_options(synchronize_session=False)
        )
    logger.info("housekeeping done")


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
        if time.monotonic() >= next_housekeeping:
            # Schedule first: a failing cleanup must never block job processing.
            next_housekeeping = time.monotonic() + HOUSEKEEPING_EVERY_S
            try:
                await housekeeping(sessions)
            except Exception:
                logger.exception("worker: housekeeping failed")
        try:
            await fail_exhausted_jobs(sessions)
            job = await claim_next(sessions)
        except Exception:
            logger.exception("worker: cannot claim jobs")
            job = None
        if job is None:
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), timeout=get_settings().worker_poll_interval_s)
            continue
        task = asyncio.create_task(process(sessions, job))
        stopping = asyncio.create_task(stop.wait())
        await asyncio.wait({task, stopping}, return_when=asyncio.FIRST_COMPLETED)
        stopping.cancel()
        if not task.done():  # SIGTERM during a job: cancel it (kills ffmpeg), re-queue
            task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
    await beat
    logger.info("worker stopped")


def harden_process() -> None:
    """Make /proc/<pid>/environ of the worker unreadable to its own children: ffmpeg runs
    with an empty env, but a compromised decoder could otherwise read the parent's env
    (DB password, storage key) via /proc. PR_SET_DUMPABLE=0 makes /proc/<pid> root-owned."""
    with contextlib.suppress(OSError, AttributeError):
        ctypes.CDLL("libc.so.6", use_errno=True).prctl(4, 0, 0, 0, 0)  # PR_SET_DUMPABLE


if __name__ == "__main__":
    harden_process()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    asyncio.run(run())
