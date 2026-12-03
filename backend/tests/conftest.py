import asyncio
import os
import subprocess
import uuid
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any

import boto3
import httpx
import pytest
from botocore.config import Config
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core import storage
from app.core.config import get_settings
from app.core.db import get_engine
from app.main import create_app
from app.worker import __main__ as worker
from app.worker import jobs


def pytest_configure(config: pytest.Config) -> None:
    # The suite deletes rows freely: refuse to run against anything but a *_test database.
    database = get_settings().database_url.get_secret_value().rsplit("/", 1)[-1].split("?")[0]
    if not database.endswith("_test"):
        raise pytest.UsageError(f"refusing to run tests against database {database!r}")


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


async def _wipe() -> None:
    async with get_engine().begin() as conn:
        await conn.execute(text("DELETE FROM jobs"))
        # cascades to channels, sessions, videos and the allowlist
        await conn.execute(text("DELETE FROM users"))
    # The audit log is append-only for pct_api (threat R1): only the owner may clear it.
    owner = create_async_engine(os.environ["OWNER_DATABASE_URL"])
    try:
        async with owner.begin() as conn:
            await conn.execute(text("DELETE FROM moderation_actions"))
    finally:
        await owner.dispose()


@pytest.fixture(autouse=True)
async def _clean_db_and_pool(anyio_backend: str) -> AsyncIterator[None]:
    await _wipe()  # also before: a killed previous run may have left rows behind
    yield
    await _wipe()
    # Every test runs in its own event loop: drop pooled connections bound to the old loop.
    await get_engine().dispose()


def same_origin_headers() -> dict[str, str]:
    """What the SPA sends: same origin + the CSRF header (ADR-0006)."""
    return {"Origin": get_settings().public_origin, "X-Requested-With": "XMLHttpRequest"}


@pytest.fixture
async def client() -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=create_app())
    async with httpx.AsyncClient(
        transport=transport, base_url="https://testserver", headers=same_origin_headers()
    ) as c:
        yield c


@pytest.fixture
async def make_client() -> AsyncIterator[Any]:
    """Factory for extra independent clients (separate cookie jars)."""
    clients: list[httpx.AsyncClient] = []

    def _make(**kwargs: Any) -> httpx.AsyncClient:
        c = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=create_app(), **kwargs),
            base_url="https://testserver",
            headers=same_origin_headers(),
        )
        clients.append(c)
        return c

    yield _make
    for c in clients:
        await c.aclose()


async def register(
    client: httpx.AsyncClient,
    email: str = "alice@example.com",
    password: str = "correct horse battery",
    handle: str = "alice",
    channel_title: str = "Alice",
) -> httpx.Response:
    return await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": password,
            "handle": handle,
            "channel_title": channel_title,
        },
    )


# --- shared helpers for video tests ---

FIXTURES = Path("/tmp/pct-fixtures")


async def sql(query: str, **params: Any) -> list[Any]:
    async with get_engine().begin() as conn:
        result = await conn.execute(text(query), params)
        return list(result.all()) if result.returns_rows else []


async def signup(make: Any, handle: str) -> tuple[httpx.AsyncClient, uuid.UUID]:
    """A new signed-in user with its own cookie jar."""
    c: httpx.AsyncClient = make()
    r = await register(c, email=f"{handle}@example.com", handle=handle, channel_title=handle)
    assert r.status_code == 201, r.text
    return c, uuid.UUID(r.json()["id"])


def make_video_file(
    name: str,
    *,
    size: str = "640x360",
    duration: float = 2,
    rate: int = 25,
    extra: list[str] | None = None,
) -> Path:
    """Generate a small real video with ffmpeg (cached per name). Test-only helper:
    production code runs ffmpeg exclusively through app.worker.ffmpeg."""
    FIXTURES.mkdir(exist_ok=True)
    path = FIXTURES / name
    if not path.exists():
        subprocess.run(
            [
                "ffmpeg", "-v", "error", "-y",
                "-f", "lavfi", "-i", f"testsrc=duration={duration}:size={size}:rate={rate}",
                "-f", "lavfi", "-i", f"sine=duration={duration}",
                "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                *(extra or []), str(path),
            ],
            check=True,
        )  # fmt: skip
    return path


def post_to_storage(
    upload: dict[str, Any], data: bytes, content_type: str = "video/mp4", key: str | None = None
) -> httpx.Response:
    """Do what the browser does with the presigned POST (via the internal storage URL)."""
    fields = dict(upload["fields"])
    if key is not None:
        fields["key"] = key
    fields["Content-Type"] = content_type
    return httpx.post(
        "http://garage:3900/raw", data=fields, files={"file": ("video.mp4", data)}, timeout=60
    )


async def upload_video(client: httpx.AsyncClient, data: bytes, **create: Any) -> uuid.UUID:
    """Create + upload + complete; returns the video id (status: queued)."""
    body = {"title": "Test video", **create}
    r = await client.post("/api/v1/videos", json=body)
    assert r.status_code == 201, r.text
    ticket = r.json()
    up = await asyncio.to_thread(post_to_storage, ticket["upload"], data)
    assert up.status_code in (200, 201, 204), up.text
    vid = uuid.UUID(ticket["video"]["id"])
    done = await client.post(f"/api/v1/videos/{vid}/complete")
    assert done.status_code == 202, done.text
    return vid


# --- worker in-process, with the worker's own storage key and DB role ---


@pytest.fixture
def worker_storage(monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    client = boto3.client(
        "s3",
        endpoint_url="http://garage:3900",
        region_name="garage",
        aws_access_key_id=os.environ["S3_WORKER_KEY_ID"],
        aws_secret_access_key=os.environ["S3_WORKER_SECRET"],
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
    )
    monkeypatch.setattr(storage, "get_s3_client", lambda: client)
    yield client


@pytest.fixture
async def worker_db() -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    engine = create_async_engine(os.environ["WORKER_DATABASE_URL"])
    yield async_sessionmaker(engine, expire_on_commit=False, autobegin=False)
    await engine.dispose()


async def run_one(sessions: async_sessionmaker[AsyncSession]) -> jobs.ClaimedJob:
    job = await worker.claim_next(sessions)
    assert job is not None, "no job to run"
    await worker.process(sessions, job)
    return job
