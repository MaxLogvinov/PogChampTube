"""Stage 7: the demo seed must never touch data it cannot prove is its own (review H1),
and the demo clip generator must produce a real, probe-able video."""

from collections.abc import Callable
from pathlib import Path

import httpx
import pytest

from app.core.db import get_sessionmaker
from app.worker import ffmpeg
from scripts import seed
from tests.conftest import signup, sql
from tests.test_social import make_video

pytestmark = pytest.mark.anyio
Make = Callable[..., httpx.AsyncClient]


async def state() -> str:
    async with get_sessionmaker()() as db:
        return await seed.previous_run(db)


async def test_fresh_database_is_seeded() -> None:
    assert await state() == "none"


async def test_a_real_user_with_a_demo_handle_blocks_the_seed_and_is_kept(
    make_client: Make,
) -> None:
    _, uid = await signup(make_client, "anna")  # a real person called Anna
    vid = await make_video(uid)
    assert await state() == "conflict"
    assert await seed.seed("demo-password-1", "moderator-pass-1") == 0  # skipped, not failed
    assert await sql("SELECT id FROM videos WHERE id = :v", v=vid) == [(vid,)]
    assert await sql("SELECT count(*) FROM users") == [(1,)]


async def test_demo_email_domain_alone_is_not_trusted(make_client: Make) -> None:
    # Registration does not verify e-mail: anyone can claim @demo.pogchamptube.local.
    c = make_client()
    r = await c.post(
        "/api/v1/auth/register",
        json={
            "email": f"zed@{seed.EMAIL_DOMAIN}",
            "password": "correct horse battery",
            "handle": "zed",
            "channel_title": "Zed",
        },
    )
    assert r.status_code == 201
    assert await state() == "conflict"


async def test_complete_demo_set_counts_as_loaded() -> None:
    async with get_sessionmaker()() as db:
        await seed.create_users(db, "demo-password-1", "moderator-pass-1")
    assert await state() == "loaded"
    [(role,)] = await sql(
        "SELECT role::text FROM users WHERE email = :e", e=f"moderator@{seed.EMAIL_DOMAIN}"
    )
    assert role == "moderator"


async def test_demo_moderator_has_its_own_password(make_client: Make) -> None:
    # Security review M1: the shared demo login must not open moderation.
    async with get_sessionmaker()() as db:
        await seed.create_users(db, "demo-password-1", "moderator-pass-1")
    c = make_client()
    email = f"moderator@{seed.EMAIL_DOMAIN}"
    shared = {"email": email, "password": "demo-password-1"}
    own = {"email": email, "password": "moderator-pass-1"}
    assert (await c.post("/api/v1/auth/login", json=shared)).status_code == 401
    assert (await c.post("/api/v1/auth/login", json=own)).status_code == 200


async def test_generate_demo_video_produces_a_valid_clip(tmp_path: Path) -> None:
    dest = tmp_path / "clip.mp4"
    await ffmpeg.generate_demo_video(
        dest, pattern="bars", caption="Тест: 100% «ок», a=b", hue=30, tone_hz=440, duration_s=2
    )
    probe = await ffmpeg.probe(dest)
    assert (probe.width, probe.height) == (1280, 720)
    assert probe.audio_index is not None
    assert 1.5 < probe.duration_s < 3
    assert not (tmp_path / "clip.txt").exists()  # the caption file is cleaned up
