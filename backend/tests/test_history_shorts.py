"""Watch history (HIST-*) and Shorts (SHORT-*), added in stage 8."""

import io
import itertools
import subprocess
import uuid
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from PIL import Image
from sqlalchemy import select

from app.core.db import get_engine
from app.modules.videos.models import Video, is_short, shorts_clause
from tests.conftest import FIXTURES, make_video_file, run_one, signup, sql, upload_video
from tests.test_social import make_video

pytestmark = pytest.mark.anyio
Make = Callable[..., httpx.AsyncClient]


async def set_dims(
    vid: uuid.UUID, width: int | None, height: int | None, duration: int | None
) -> None:
    await sql(
        "UPDATE videos SET width = :w, height = :h, duration_s = :d WHERE id = :id",
        w=width,
        h=height,
        d=duration,
        id=vid,
    )


async def history(c: httpx.AsyncClient, **params: Any) -> list[str]:
    r = await c.get("/api/v1/me/history", params=params)
    assert r.status_code == 200, r.text
    return [i["video"]["title"] for i in r.json()["items"]]


# --- watch history ---


async def test_history_lists_played_videos_latest_first_without_repeats(make_client: Make) -> None:
    fan, _ = await signup(make_client, "fan")
    _, oid = await signup(make_client, "owner")
    one = await make_video(oid, "one")
    two = await make_video(oid, "two")
    for vid in (one, two, one):  # replaying moves a video back to the top
        assert (await fan.post(f"/api/v1/videos/{vid}/view")).status_code == 204
    assert await history(fan) == ["one", "two"]
    # Keyset pagination.
    page = (await fan.get("/api/v1/me/history", params={"limit": 1})).json()
    assert [i["video"]["title"] for i in page["items"]] == ["one"]
    rest = await history(fan, limit=1, cursor=page["next_cursor"])
    assert rest == ["two"]


async def test_history_is_private_and_needs_login(make_client: Make) -> None:
    fan, _ = await signup(make_client, "fan")
    other, _ = await signup(make_client, "other")
    _, oid = await signup(make_client, "owner")
    vid = await make_video(oid, "watched")
    await fan.post(f"/api/v1/videos/{vid}/view")
    anon = make_client()
    await anon.post(f"/api/v1/videos/{vid}/view")  # anonymous plays leave no history
    assert await history(other) == []
    assert (await anon.get("/api/v1/me/history")).status_code == 401
    assert await sql("SELECT count(*) FROM watch_history") == [(1,)]
    # Someone else's DELETE cannot touch my rows.
    assert (await other.delete(f"/api/v1/me/history/{vid}")).status_code == 204
    assert await history(fan) == ["watched"]


async def test_videos_that_became_invisible_drop_out_of_history(make_client: Make) -> None:
    owner, oid = await signup(make_client, "owner")
    fan, _ = await signup(make_client, "fan")
    vid = await make_video(oid, "soon private")
    await fan.post(f"/api/v1/videos/{vid}/view")
    await owner.patch(f"/api/v1/videos/{vid}", json={"visibility": "private"})
    assert await history(fan) == []  # the title does not leak through the history
    await owner.patch(f"/api/v1/videos/{vid}", json={"visibility": "public"})
    assert await history(fan) == ["soon private"]
    await sql("UPDATE videos SET moderation_state = 'hidden' WHERE id = :v", v=vid)
    assert await history(fan) == []


async def test_remove_one_and_clear_history(make_client: Make) -> None:
    fan, _ = await signup(make_client, "fan")
    _, oid = await signup(make_client, "owner")
    a = await make_video(oid, "a")
    b = await make_video(oid, "b")
    for vid in (a, b):
        await fan.post(f"/api/v1/videos/{vid}/view")
    assert (await fan.delete(f"/api/v1/me/history/{b}")).status_code == 204
    assert await history(fan) == ["a"]
    assert (await fan.delete(f"/api/v1/me/history/{b}")).status_code == 204  # idempotent
    assert (await fan.delete("/api/v1/me/history")).status_code == 204
    assert await history(fan) == []
    # Clearing the history does not touch the view counters.
    assert await sql("SELECT views_count FROM videos WHERE id = :v", v=a) == [(1,)]


# --- Shorts ---


async def test_is_short_and_shorts_clause_agree(make_client: Make) -> None:
    _, oid = await signup(make_client, "owner")
    dims = [(1280, 720), (720, 1280), (720, 720), (1080, 1920)]
    durations = [5, 180, 181, 600]
    ids = []
    for (w, h), d in itertools.product(dims, durations):
        vid = await make_video(oid, f"{w}x{h}-{d}")
        await set_dims(vid, w, h, d)
        ids.append(vid)
    async with get_engine().connect() as conn:
        rows = (await conn.execute(select(Video.__table__).where(Video.id.in_(ids)))).all()
        in_sql = set(
            (await conn.execute(select(Video.id).where(Video.id.in_(ids), shorts_clause())))
            .scalars()
            .all()
        )
        unknown = await make_video(oid, "not processed", status="processing")
        await set_dims(unknown, None, None, None)
        not_short = set(
            (
                await conn.execute(
                    select(Video.id).where(Video.id.in_([*ids, unknown]), ~shorts_clause())
                )
            )
            .scalars()
            .all()
        )
    shorts = {r.id for r in rows if is_short(SimpleNamespace(**r._mapping))}  # type: ignore[arg-type]
    assert shorts == in_sql
    assert len(shorts) == 4  # the two vertical sizes x {5 s, 180 s}
    # The complement keeps rows with unknown sizes (NULL-safe), as is_short does.
    assert not_short == (set(ids) - shorts) | {unknown}


async def test_feed_kind_separates_shorts(make_client: Make) -> None:
    _, oid = await signup(make_client, "owner")
    video = await make_video(oid, "regular")
    short = await make_video(oid, "vertical")
    await set_dims(video, 1280, 720, 42)
    await set_dims(short, 720, 1280, 20)
    anon = make_client()

    async def titles(kind: str | None) -> list[str]:
        params = {"kind": kind} if kind else {}
        items = (await anon.get("/api/v1/feed", params=params)).json()["items"]
        return sorted(i["title"] for i in items)

    assert await titles(None) == ["regular", "vertical"]
    assert await titles("videos") == ["regular"]
    assert await titles("shorts") == ["vertical"]
    assert (await anon.get("/api/v1/feed", params={"kind": "nope"})).status_code == 422
    card = (await anon.get("/api/v1/feed", params={"kind": "shorts"})).json()["items"][0]
    assert card["is_short"] is True


def make_rotated_video() -> Path:
    """Test-only helper (like make_video_file): 640x360 frames shown rotated by 90 degrees."""
    src = make_video_file("landscape-frames.mp4", size="640x360", duration=3)
    rotated = FIXTURES / "rotated.mp4"
    if not rotated.exists():
        subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-display_rotation", "90", "-i", str(src),
             "-c", "copy", str(rotated)],
            check=True,
        )  # fmt: skip
    return rotated


async def test_phone_video_with_rotation_becomes_a_vertical_short(
    make_client: Make, worker_storage: Any, worker_db: Any
) -> None:
    # A phone stores portrait video as landscape frames + a display matrix (rotation 90).
    rotated = make_rotated_video()
    owner, _ = await signup(make_client, "owner")
    vid = await upload_video(owner, rotated.read_bytes())
    await run_one(worker_db)
    [(status, w, h)] = await sql("SELECT status, width, height FROM videos WHERE id = :v", v=vid)
    assert (status, w, h) == ("ready", 360, 640)  # displayed orientation, not coded frames
    master = worker_storage.get_object(Bucket="media", Key=f"v/{vid}/master.m3u8")["Body"].read()
    assert b"RESOLUTION=360x640" in master  # not squashed into 640x360
    thumb = worker_storage.get_object(Bucket="media", Key=f"v/{vid}/thumb.jpg")["Body"].read()
    assert Image.open(io.BytesIO(thumb)).size == (720, 1280)  # vertical cover for a Short


@pytest.mark.parametrize(
    ("stream", "expected"),
    [
        ({"side_data_list": [{"rotation": -90}]}, 270),
        ({"side_data_list": [{"rotation": 90}]}, 90),
        ({"side_data_list": [{"rotation": "180"}]}, 180),
        ({"side_data_list": [{"rotation": "1e400"}]}, 0),  # inf: no OverflowError
        ({"side_data_list": [{"rotation": "nan"}]}, 0),
        ({"side_data_list": [{"rotation": "garbage"}]}, 0),
        ({"side_data_list": "not a list"}, 0),
        ({"tags": {"rotate": "90"}}, 0),  # legacy tag: ffmpeg does not autorotate by it
        ({}, 0),
    ],
)
def test_rotation_parsing_is_robust(stream: dict[str, object], expected: int) -> None:
    # Security review: rotation comes from an untrusted file.
    from app.worker.ffmpeg import _rotation

    assert _rotation(stream) == expected
