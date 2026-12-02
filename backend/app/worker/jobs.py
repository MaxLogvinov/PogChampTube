"""Enqueue and claim jobs (ADR-0003). Enqueue is called inside the caller's transaction,
so a job exists if and only if the state change that needs it was committed (invariant 7)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.worker.models import Job, JobStatus, JobType


def enqueue(
    db: AsyncSession, job_type: JobType, payload: dict[str, Any], *, max_attempts: int = 3
) -> Job:
    job = Job(type=job_type, payload=payload, max_attempts=max_attempts)
    db.add(job)
    return job


@dataclass(frozen=True)
class ClaimedJob:
    id: uuid.UUID
    type: JobType
    payload: dict[str, Any]
    attempts: int
    max_attempts: int


async def claim(db: AsyncSession, lease: timedelta) -> ClaimedJob | None:
    """Take one runnable job: queued and due, or running with an expired lease (its worker
    died). Jobs that used up their attempts are never re-claimed (no poison-job loops).
    Must be called inside a transaction; `SKIP LOCKED` lets several workers run safely."""
    now = func.now()
    candidate = (
        select(Job.id)
        .where(
            Job.attempts < Job.max_attempts,
            or_(
                and_(Job.status == JobStatus.queued, Job.run_after <= now),
                and_(Job.status == JobStatus.running, Job.locked_until < now),
            ),
        )
        .order_by(Job.run_after)
        .limit(1)
        .with_for_update(skip_locked=True)
        .scalar_subquery()
    )
    row = (
        await db.execute(
            update(Job)
            .where(Job.id == candidate)
            .values(
                status=JobStatus.running,
                attempts=Job.attempts + 1,
                locked_until=now + lease,
                updated_at=now,
            )
            .returning(Job.id, Job.type, Job.payload, Job.attempts, Job.max_attempts)
            .execution_options(synchronize_session=False)
        )
    ).first()
    if row is None:
        return None
    return ClaimedJob(row.id, row.type, row.payload, row.attempts, row.max_attempts)
