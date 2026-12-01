"""Liveness and readiness probes used by Docker healthchecks."""

import logging

from fastapi import APIRouter, Response, status
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from app.core.db import ping_database
from app.core.storage import ping_storage

logger = logging.getLogger(__name__)
router = APIRouter(tags=["health"])


class HealthOut(BaseModel):
    status: str


class ReadyOut(BaseModel):
    status: str
    database: bool
    storage: bool


@router.get("/healthz", summary="Liveness probe: the process is up", response_model=HealthOut)
async def healthz() -> HealthOut:
    return HealthOut(status="ok")


@router.get(
    "/readyz",
    summary="Readiness probe: database and object storage are reachable",
    response_model=ReadyOut,
    responses={503: {"model": ReadyOut, "description": "A dependency is unavailable"}},
)
async def readyz(response: Response) -> ReadyOut:
    database = storage = True
    try:
        await ping_database()
    except Exception:
        logger.exception("readiness: database check failed")
        database = False
    try:
        await run_in_threadpool(ping_storage)
    except Exception:
        logger.exception("readiness: storage check failed")
        storage = False
    ok = database and storage
    if not ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadyOut(status="ok" if ok else "unavailable", database=database, storage=storage)
