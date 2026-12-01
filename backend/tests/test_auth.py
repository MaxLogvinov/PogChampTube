"""Authentication and sessions: acceptance criteria AUTH-01…AUTH-17 (except AUTH-08, nginx)."""

import asyncio
import hashlib
import time
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from sqlalchemy import text

from app.core import security
from app.core.db import get_engine
from app.modules.auth import service as auth_service
from tests.conftest import register

pytestmark = pytest.mark.anyio

PASSWORD = "correct horse battery"


async def sql(query: str, **params: Any) -> list[Any]:
    async with get_engine().begin() as conn:
        result = await conn.execute(text(query), params)
        return list(result.all()) if result.returns_rows else []


async def login(client: httpx.AsyncClient, email: str, password: str) -> httpx.Response:
    return await client.post("/api/v1/auth/login", json={"email": email, "password": password})


# --- registration ---


async def test_register_creates_user_channel_and_signs_in(client: httpx.AsyncClient) -> None:
    # AC: AUTH-01, AUTH-15
    r = await register(client)
    assert r.status_code == 201
    body = r.json()
    assert body["role"] == "user"
    assert body["channel"]["handle"] == "alice"
    me = await client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["id"] == body["id"]
    assert me.json()["email"] == "alice@example.com"


@pytest.mark.parametrize("password", ["Zq7#kp", "x" * 129])
async def test_register_rejects_password_length(client: httpx.AsyncClient, password: str) -> None:
    # AC: AUTH-02
    r = await register(client, password=password)
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "validation_error"
    assert password not in r.text  # submitted values are never echoed


@pytest.mark.parametrize("handle", ["ab", "has space", "дима", "a" * 31, "bad-dash"])
async def test_register_rejects_bad_handle(client: httpx.AsyncClient, handle: str) -> None:
    # AC: AUTH-03
    assert (await register(client, handle=handle)).status_code == 422


async def test_handle_is_lowercased_and_unique_case_insensitively(
    client: httpx.AsyncClient, make_client: Callable[[], httpx.AsyncClient]
) -> None:
    # AC: AUTH-03
    r = await register(client, handle="Alice_01")
    assert r.json()["channel"]["handle"] == "alice_01"
    r2 = await register(make_client(), email="bob@example.com", handle="ALICE_01")
    assert r2.status_code == 409
    assert r2.json()["error"]["code"] == "handle_taken"


async def test_password_is_stored_as_argon2id(client: httpx.AsyncClient) -> None:
    # AC: AUTH-04
    await register(client)
    [(password_hash,)] = await sql("SELECT password_hash FROM users")
    assert password_hash.startswith("$argon2id$")
    assert PASSWORD not in password_hash


async def test_taken_email_gives_generic_error(
    client: httpx.AsyncClient, make_client: Callable[[], httpx.AsyncClient]
) -> None:
    # AC: AUTH-06 (email compared case-insensitively)
    await register(client)
    r = await register(make_client(), email="ALICE@example.com", handle="other")
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "registration_failed"
    assert "email" not in r.json()["error"]["message"].lower()


@pytest.mark.parametrize("field", ["role", "is_banned", "id", "failed_login_count"])
async def test_register_rejects_privileged_fields(client: httpx.AsyncClient, field: str) -> None:
    # AC: ADM-06, SEC-07 (mass assignment)
    r = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "eve@example.com",
            "password": PASSWORD,
            "handle": "eve",
            "channel_title": "Eve",
            field: "admin",
        },
    )
    assert r.status_code == 422
    assert await sql("SELECT 1 FROM users") == []


# --- login ---


async def test_unknown_email_and_wrong_password_look_the_same(
    client: httpx.AsyncClient, make_client: Callable[[], httpx.AsyncClient]
) -> None:
    # AC: AUTH-05
    await register(client)
    anon = make_client()
    wrong = await login(anon, "alice@example.com", "wrong password!")
    unknown = await login(anon, "nobody@example.com", "wrong password!")
    assert wrong.status_code == unknown.status_code == 401
    assert (
        wrong.json()
        == unknown.json()
        == {"error": {"code": "invalid_credentials", "message": "Invalid email or password"}}
    )


async def test_unknown_email_still_runs_argon2(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # AC: AUTH-05 (timing: the dummy hash is verified)
    calls: list[str | None] = []
    real = security.verify_password

    async def spy(password_hash: str | None, password: str) -> bool:
        calls.append(password_hash)
        return await real(password_hash, password)

    monkeypatch.setattr(auth_service, "verify_password", spy)
    await login(client, "nobody@example.com", "whatever123")
    assert calls == [None]


async def test_login_sets_secure_cookie_and_new_token_each_time(
    client: httpx.AsyncClient, make_client: Callable[[], httpx.AsyncClient]
) -> None:
    # AC: AUTH-09, AUTH-10, AUTH-11
    await register(client)
    tokens = []
    for _ in range(2):
        r = await login(make_client(), "alice@example.com", PASSWORD)
        assert r.status_code == 200
        cookie = r.headers["set-cookie"]
        for flag in ("HttpOnly", "Secure", "SameSite=lax", "Path=/"):
            assert flag.lower() in cookie.lower()
        assert "domain=" not in cookie.lower()
        tokens.append(r.cookies["pct_session"])
    assert tokens[0] != tokens[1]
    stored = {row[0] for row in await sql("SELECT token_hash FROM sessions")}
    for token in tokens:
        assert hashlib.sha256(token.encode()).digest() in stored
        assert token.encode() not in stored


async def test_token_in_query_or_header_is_ignored(
    client: httpx.AsyncClient, make_client: Callable[[], httpx.AsyncClient]
) -> None:
    # AC: AUTH-10
    r = await register(client)
    token = r.cookies["pct_session"]
    anon = make_client()
    assert (await anon.get(f"/api/v1/auth/me?pct_session={token}")).status_code == 401
    assert (
        await anon.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    ).status_code == 401


async def test_lockout_after_ten_consecutive_failures(
    client: httpx.AsyncClient, make_client: Callable[[], httpx.AsyncClient]
) -> None:
    # AC: AUTH-07
    await register(client)
    anon = make_client()
    for _ in range(10):
        assert (await login(anon, "alice@example.com", "wrong password!")).status_code == 401
    locked = await login(anon, "alice@example.com", PASSWORD)
    assert locked.status_code == 401
    assert locked.json()["error"]["code"] == "invalid_credentials"
    await sql("UPDATE users SET login_locked_until = now() - interval '1 second'")
    assert (await login(anon, "alice@example.com", PASSWORD)).status_code == 200


async def test_success_resets_failure_counter(
    client: httpx.AsyncClient, make_client: Callable[[], httpx.AsyncClient]
) -> None:
    # AC: AUTH-07
    await register(client)
    anon = make_client()
    for _ in range(9):
        await login(anon, "alice@example.com", "wrong password!")
    assert (await login(anon, "alice@example.com", PASSWORD)).status_code == 200
    for _ in range(9):
        await login(anon, "alice@example.com", "wrong password!")
    assert (await login(anon, "alice@example.com", PASSWORD)).status_code == 200


async def test_parallel_guesses_cannot_exceed_lockout_threshold(
    client: httpx.AsyncClient,
    make_client: Callable[[], httpx.AsyncClient],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # AC: AUTH-07 — at most 10 real password checks for 30 parallel attempts
    await register(client)
    real_checks = 0
    real = security.verify_password

    async def spy(password_hash: str | None, password: str) -> bool:
        nonlocal real_checks
        if password_hash is not None:
            real_checks += 1
        return await real(password_hash, password)

    monkeypatch.setattr(auth_service, "verify_password", spy)
    anon = make_client()
    results = await asyncio.gather(
        *(login(anon, "alice@example.com", f"wrong password {i}") for i in range(30))
    )
    assert all(r.status_code == 401 for r in results)
    assert real_checks <= 10


async def test_banned_user_is_told_only_with_correct_password(
    client: httpx.AsyncClient, make_client: Callable[[], httpx.AsyncClient]
) -> None:
    # AC: AUTH-14
    await register(client)
    await sql("UPDATE users SET is_banned = true")
    anon = make_client()
    right = await login(anon, "alice@example.com", PASSWORD)
    assert right.status_code == 403
    assert right.json()["error"]["code"] == "account_banned"
    wrong = await login(anon, "alice@example.com", "wrong password!")
    assert wrong.json()["error"]["code"] == "invalid_credentials"


# --- sessions ---


async def test_logout_invalidates_the_session(client: httpx.AsyncClient) -> None:
    # AC: AUTH-12
    r = await register(client)
    token = r.cookies["pct_session"]
    assert (await client.post("/api/v1/auth/logout")).status_code == 204
    client.cookies.set("pct_session", token)  # replay the old cookie
    assert (await client.get("/api/v1/auth/me")).status_code == 401


@pytest.mark.parametrize(
    "update",
    [
        "UPDATE sessions SET expires_at = now() - interval '1 second'",
        "UPDATE sessions SET last_seen_at = now() - interval '7 days 1 minute'",
    ],
    ids=["absolute-ttl", "idle-timeout"],
)
async def test_expired_sessions_are_rejected(client: httpx.AsyncClient, update: str) -> None:
    # AC: AUTH-13
    await register(client)
    await sql(update)
    assert (await client.get("/api/v1/auth/me")).status_code == 401


async def test_existing_session_of_banned_user_is_rejected(client: httpx.AsyncClient) -> None:
    # AC: AUTH-16 (a session row survived the ban, e.g. a login racing the ban)
    await register(client)
    await sql("UPDATE users SET is_banned = true")
    assert (await client.get("/api/v1/auth/me")).status_code == 401


async def test_me_requires_a_session(client: httpx.AsyncClient) -> None:
    # AC: AUTH-15
    r = await client.get("/api/v1/auth/me")
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "not_authenticated"


async def test_password_hashing_does_not_block_the_event_loop(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Argon2 runs in a worker thread: a slow login must not stall other requests
    # (e.g. /internal/media-auth for every HLS segment).
    real = security._verify_sync

    def slow_verify(password_hash: str | None, password: str) -> bool:
        time.sleep(0.5)
        return real(password_hash, password)

    monkeypatch.setattr(security, "_verify_sync", slow_verify)
    finished: dict[str, float] = {}

    async def timed(name: str, coro: Any) -> None:
        await coro
        finished[name] = time.monotonic()

    await asyncio.gather(
        timed("login", login(client, "nobody@example.com", "whatever123")),
        timed("healthz_req", client.get("/healthz")),
    )
    assert finished["healthz_req"] < finished["login"] - 0.3
