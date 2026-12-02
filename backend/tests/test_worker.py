"""Worker: WRK-01…WRK-13 on real files, real ffmpeg, real Postgres and Garage.

Runs the worker code in-process with the *worker's* storage credentials and DB role, exactly
as the worker container does.
"""

import asyncio
import http.server
import os
import threading
import uuid
from collections.abc import AsyncIterator, Callable, Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import boto3
import httpx
import pytest
from botocore.config import Config
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core import storage
from app.core.config import get_settings
from app.worker import __main__ as worker
from app.worker import ffmpeg, jobs
from app.worker.handlers import transcode as transcode_handler
from app.worker.models import JobStatus
from tests.conftest import FIXTURES, make_video_file, signup, sql, upload_video

pytestmark = pytest.mark.anyio
Make = Callable[..., httpx.AsyncClient]
# Process-spawning APIs that must not appear outside app/worker/ffmpeg.py (WRK-07).
SPAWN_APIS = ("subprocess", "os." + "system", "Popen", "os.spawn", "os.exec")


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


def with_limits(monkeypatch: pytest.MonkeyPatch, **limits: Any) -> None:
    patched = get_settings().model_copy(update=limits)
    for module in ("app.worker.handlers.transcode", "app.worker.__main__"):
        monkeypatch.setattr(f"{module}.get_settings", lambda: patched)


async def run_one(sessions: async_sessionmaker[AsyncSession]) -> jobs.ClaimedJob:
    job = await worker.claim_next(sessions)
    assert job is not None, "no job to run"
    await worker.process(sessions, job)
    return job


async def video_row(vid: uuid.UUID) -> dict[str, Any]:
    [row] = await sql(
        "SELECT status, failure_reason, duration_s, width, height, hls_prefix, raw_key, "
        "published_at FROM videos WHERE id = :id",
        id=vid,
    )
    return dict(row._mapping)


def media_keys(client: Any, vid: uuid.UUID) -> set[str]:
    resp = client.list_objects_v2(Bucket="media", Prefix=f"v/{vid}/")
    return {o["Key"].removeprefix(f"v/{vid}/") for o in resp.get("Contents", [])}


async def test_720p_source_becomes_ready_with_two_variants(
    make_client: Make, worker_storage: Any, worker_db: Any
) -> None:
    # AC: WRK-01, WRK-11
    owner, _ = await signup(make_client, "owner")
    data = make_video_file("hd.mp4", size="1280x720", duration=3).read_bytes()
    vid = await upload_video(owner, data)
    [(raw_key,)] = await sql("SELECT raw_key FROM videos WHERE id = :id", id=vid)
    await run_one(worker_db)

    row = await video_row(vid)
    assert row["status"] == "ready" and row["failure_reason"] is None
    assert (row["width"], row["height"], row["duration_s"]) == (1280, 720, 3)
    assert row["hls_prefix"] == f"v/{vid}/" and row["published_at"] is not None
    keys = media_keys(worker_storage, vid)
    assert {"master.m3u8", "thumb.jpg", "360p/index.m3u8", "720p/index.m3u8"} <= keys
    assert any(k.startswith("720p/seg_") for k in keys)
    master = worker_storage.get_object(Bucket="media", Key=f"v/{vid}/master.m3u8")["Body"].read()
    assert b"RESOLUTION=640x360" in master and b"RESOLUTION=1280x720" in master
    # source removed, raw_key cleared (WRK-11)
    assert row["raw_key"] is None
    assert storage.raw_object_size(raw_key) is None
    assert await sql("SELECT status FROM jobs") == [("done",)]


async def test_small_source_is_not_upscaled(
    make_client: Make, worker_storage: Any, worker_db: Any
) -> None:
    # AC: WRK-02
    owner, _ = await signup(make_client, "owner")
    vid = await upload_video(owner, make_video_file("small.mp4", size="640x360").read_bytes())
    await run_one(worker_db)
    keys = media_keys(worker_storage, vid)
    assert "360p/index.m3u8" in keys and not any(k.startswith("720p/") for k in keys)


async def test_not_a_video_fails_without_retry(
    make_client: Make, worker_storage: Any, worker_db: Any
) -> None:
    # AC: WRK-03, WRK-12
    owner, _ = await signup(make_client, "owner")
    vid = await upload_video(owner, b"this is just text, not a video" * 100)
    await run_one(worker_db)
    row = await video_row(vid)
    assert row["status"] == "failed"
    assert row["failure_reason"] == "Файл не является поддерживаемым видео"
    assert await sql("SELECT status, attempts FROM jobs") == [("failed", 1)]


@pytest.mark.parametrize(
    ("limits", "file_kwargs", "message"),
    [
        ({"max_duration_s": 1}, {"duration": 2}, "слишком длинное"),
        ({"max_dimension_px": 600}, {"size": "640x360"}, "разрешение"),
        ({"max_fps": 30}, {"rate": 50}, "частота кадров"),
    ],
    ids=["too-long", "too-large", "too-many-fps"],
)
async def test_limits_are_enforced_before_transcoding(
    make_client: Make,
    worker_storage: Any,
    worker_db: Any,
    monkeypatch: pytest.MonkeyPatch,
    limits: dict[str, Any],
    file_kwargs: dict[str, Any],
    message: str,
) -> None:
    # AC: WRK-04, WRK-05 (limits lowered so the fixtures stay tiny)
    with_limits(monkeypatch, **limits)
    owner, _ = await signup(make_client, "owner")
    name = "limit-" + "-".join(f"{k}{v}" for k, v in file_kwargs.items()) + ".mp4"
    vid = await upload_video(owner, make_video_file(name, **file_kwargs).read_bytes())
    await run_one(worker_db)
    row = await video_row(vid)
    assert row["status"] == "failed" and message in row["failure_reason"]
    assert media_keys(worker_storage, vid) == set()


class _Hits(http.server.BaseHTTPRequestHandler):
    hits: list[str] = []

    def do_GET(self) -> None:
        _Hits.hits.append(self.path)
        self.send_response(404)
        self.end_headers()

    def log_message(self, *args: Any) -> None:
        pass


@pytest.mark.parametrize(
    "payload",
    [
        b"#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXTINF:2,\nhttp://127.0.0.1:{port}/ssrf.ts\n"
        b"#EXTINF:2,\nfile:///proc/self/environ\n#EXT-X-ENDLIST\n",
        b"ffconcat version 1.0\nfile /proc/self/environ\nfile http://127.0.0.1:{port}/x\n",
    ],
    ids=["hls-playlist", "concat-list"],
)
async def test_playlist_disguised_as_video_reads_nothing(
    make_client: Make, worker_storage: Any, worker_db: Any, payload: bytes
) -> None:
    # AC: WRK-06 — no network request, no local file read; the format is rejected
    server = http.server.HTTPServer(("127.0.0.1", 0), _Hits)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    _Hits.hits = []
    try:
        owner, _ = await signup(make_client, "owner")
        body = payload.replace(b"{port}", str(server.server_port).encode())
        vid = await upload_video(owner, body)
        await run_one(worker_db)
    finally:
        server.shutdown()
    row = await video_row(vid)
    assert row["status"] == "failed"
    assert _Hits.hits == []


async def test_wrapper_runs_only_ffmpeg_and_ffprobe() -> None:
    # AC: WRK-07
    with pytest.raises(ValueError, match="only ffmpeg"):
        await ffmpeg.run(["sh", "-c", "id"], timeout_s=1)
    assert "-protocol_whitelist" in ffmpeg.SAFE_INPUT and "-format_whitelist" in ffmpeg.SAFE_INPUT


def test_no_process_spawning_outside_the_wrapper() -> None:
    # AC: WRK-07 — grep check: only app/worker/ffmpeg.py starts processes
    root = Path(__file__).resolve().parents[1] / "app"
    offenders = [
        str(p.relative_to(root))
        for p in root.rglob("*.py")
        if p.name != "ffmpeg.py" and any(s in p.read_text(encoding="utf-8") for s in SPAWN_APIS)
    ]
    assert offenders == []


async def test_storage_outage_is_retried_with_backoff(
    make_client: Make, worker_storage: Any, worker_db: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    # AC: WRK-08
    owner, _ = await signup(make_client, "owner")
    vid = await upload_video(owner, make_video_file("small.mp4").read_bytes())

    def broken(*args: Any) -> None:
        raise ConnectionError("storage is down")

    monkeypatch.setattr(storage, "download_raw", broken)
    await run_one(worker_db)
    [(status, attempts, later)] = await sql(
        "SELECT status, attempts, run_after > now() + interval '20 seconds' FROM jobs"
    )
    assert (status, attempts, later) == ("queued", 1, True)
    assert (await video_row(vid))["status"] == "queued"

    # The last attempt fails for good.
    await sql("UPDATE jobs SET run_after = now(), attempts = max_attempts - 1")
    await run_one(worker_db)
    assert (await video_row(vid))["status"] == "failed"
    assert await sql("SELECT status FROM jobs") == [("failed",)]


async def test_job_of_a_dead_worker_is_reclaimed(
    make_client: Make, worker_storage: Any, worker_db: Any
) -> None:
    # AC: WRK-09 — lease expired: another worker picks it up and finishes it
    owner, _ = await signup(make_client, "owner")
    vid = await upload_video(owner, make_video_file("small.mp4").read_bytes())
    async with worker_db() as db, db.begin():
        assert await jobs.claim(db, timedelta(seconds=-1)) is not None  # "died" at once
    await run_one(worker_db)
    assert (await video_row(vid))["status"] == "ready"
    assert await sql("SELECT status, attempts FROM jobs") == [("done", 2)]


async def test_two_workers_never_get_the_same_job(
    make_client: Make, worker_storage: Any, worker_db: Any
) -> None:
    # AC: WRK-10 — deterministic: the first claim's transaction is still open (row locked,
    # lease not committed yet) when the second worker looks: SKIP LOCKED makes it skip.
    owner, _ = await signup(make_client, "owner")
    await upload_video(owner, make_video_file("small.mp4").read_bytes())
    async with worker_db() as first, first.begin():
        assert await jobs.claim(first, timedelta(minutes=5)) is not None
        async with worker_db() as second, second.begin():
            assert await jobs.claim(second, timedelta(minutes=5)) is None
        await first.rollback()


async def test_stale_run_cannot_overwrite_the_reclaimed_job(
    make_client: Make, worker_storage: Any, worker_db: Any
) -> None:
    # Security review: a run whose lease expired must not record its outcome
    owner, _ = await signup(make_client, "owner")
    await upload_video(owner, make_video_file("small.mp4").read_bytes())
    async with worker_db() as db, db.begin():
        stale = await jobs.claim(db, timedelta(seconds=-1))  # lease already expired
    async with worker_db() as db, db.begin():
        current = await jobs.claim(db, timedelta(minutes=5))
    assert stale is not None and current is not None and current.attempts == 2
    await worker.finish(worker_db, stale, JobStatus.failed, error="late")
    assert await sql("SELECT status, attempts, last_error FROM jobs") == [("running", 2, None)]


async def test_poison_job_is_not_reclaimed_forever(
    make_client: Make, worker_storage: Any, worker_db: Any
) -> None:
    # Review finding: a file that kills the worker must not loop forever
    owner, _ = await signup(make_client, "owner")
    vid = await upload_video(owner, make_video_file("small.mp4").read_bytes())
    await sql(
        "UPDATE jobs SET status = 'running', attempts = max_attempts, "
        "locked_until = now() - interval '1 minute'"
    )
    async with worker_db() as db, db.begin():
        assert await jobs.claim(db, timedelta(minutes=5)) is None
    assert await worker.fail_exhausted_jobs(worker_db) == 1
    assert await sql("SELECT status FROM jobs") == [("failed",)]
    assert (await video_row(vid))["status"] == "failed"


async def test_video_deleted_during_processing_leaves_no_media(
    make_client: Make, worker_storage: Any, worker_db: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    # AC: WRK-13
    owner, _ = await signup(make_client, "owner")
    vid = await upload_video(owner, make_video_file("small.mp4").read_bytes())
    real_upload = storage.upload_media_dir
    loop = asyncio.get_running_loop()

    def upload_then_owner_deletes(local_dir: Path, prefix: str) -> None:
        real_upload(local_dir, prefix)
        asyncio.run_coroutine_threadsafe(
            sql("DELETE FROM videos WHERE id = :id", id=vid), loop
        ).result()

    monkeypatch.setattr(storage, "upload_media_dir", upload_then_owner_deletes)
    await run_one(worker_db)
    assert media_keys(worker_storage, vid) == set()


async def test_delete_media_job_removes_objects(
    make_client: Make, worker_storage: Any, worker_db: Any
) -> None:
    # AC: VID-09
    owner, _ = await signup(make_client, "owner")
    vid = await upload_video(owner, make_video_file("small.mp4").read_bytes())
    await run_one(worker_db)
    assert media_keys(worker_storage, vid)
    assert (await owner.delete(f"/api/v1/videos/{vid}")).status_code == 204
    await run_one(worker_db)
    assert media_keys(worker_storage, vid) == set()


def test_fixtures_dir_is_outside_the_repo() -> None:
    assert FIXTURES.is_absolute() and str(FIXTURES).startswith("/tmp")


async def test_shutdown_requeues_the_job_without_spending_an_attempt(
    make_client: Make, worker_storage: Any, worker_db: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Review finding: SIGTERM during a transcode must not leave the video "processing"
    owner, _ = await signup(make_client, "owner")
    vid = await upload_video(owner, make_video_file("small.mp4").read_bytes())
    started = asyncio.Event()

    async def slow_transcode(*args: Any) -> None:
        started.set()
        await asyncio.sleep(3600)

    monkeypatch.setattr(transcode_handler, "run", slow_transcode)
    job = await worker.claim_next(worker_db)
    assert job is not None
    task = asyncio.create_task(worker.process(worker_db, job))
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert await sql("SELECT status, attempts FROM jobs") == [("queued", 0)]
    assert (await video_row(vid))["status"] == "queued"


async def test_lease_is_renewed_while_the_handler_runs(
    make_client: Make, worker_storage: Any, worker_db: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A long transcode keeps its job: the lease is extended, never left to expire
    monkeypatch.setattr(worker, "LEASE_RENEW_EVERY_S", 0.2)
    owner, _ = await signup(make_client, "owner")
    await upload_video(owner, make_video_file("small.mp4").read_bytes())

    async def slow_transcode(*args: Any) -> None:
        await sql("UPDATE jobs SET locked_until = now() - interval '1 second'")  # about to expire
        await asyncio.sleep(0.6)
        [(locked_ok,)] = await sql("SELECT locked_until > now() + interval '1 minute' FROM jobs")
        assert locked_ok, "lease was not renewed"

    monkeypatch.setattr(transcode_handler, "run", slow_transcode)
    await run_one(worker_db)
    assert await sql("SELECT status FROM jobs") == [("done",)]
