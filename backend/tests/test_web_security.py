"""CSRF and error hygiene: acceptance criteria SEC-05…SEC-08, SEC-10."""

from collections.abc import Callable
from typing import Any

import httpx
import pytest

from app.core.config import get_settings
from app.main import create_app
from tests.conftest import register

pytestmark = pytest.mark.anyio

BODY = {
    "email": "a@example.com",
    "password": "correct horse",
    "handle": "abc",
    "channel_title": "A",
}


async def test_mutation_without_x_requested_with_is_rejected(
    make_client: Callable[[], httpx.AsyncClient],
) -> None:
    # AC: SEC-05
    c = make_client()
    del c.headers["X-Requested-With"]
    r = await c.post("/api/v1/auth/register", json=BODY)
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "csrf_failed"


async def test_mutation_with_valid_session_but_no_header_is_rejected(
    client: httpx.AsyncClient,
) -> None:
    # AC: SEC-05 — a valid session does not bypass CSRF
    await register(client)
    r = await client.post("/api/v1/auth/logout", headers={"X-Requested-With": ""})
    assert r.status_code == 403
    assert (await client.get("/api/v1/auth/me")).status_code == 200


@pytest.mark.parametrize(
    "headers",
    [
        {"Origin": "https://evil.example"},
        {"Origin": "null"},
        {"Origin": ""},
        {"Origin": "", "Referer": "https://evil.example/page"},
    ],
    ids=["foreign-origin", "null-origin", "no-origin-no-referer", "foreign-referer"],
)
async def test_foreign_or_missing_origin_is_rejected(
    make_client: Callable[[], httpx.AsyncClient], headers: dict[str, str]
) -> None:
    # AC: SEC-06
    c = make_client()
    for key, value in headers.items():
        if value:
            c.headers[key] = value
        else:
            del c.headers[key]
    r = await c.post("/api/v1/auth/register", json=BODY)
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "csrf_failed"


async def test_same_origin_referer_is_accepted_without_origin(
    make_client: Callable[[], httpx.AsyncClient],
) -> None:
    # AC: SEC-06 — Referer fallback
    c = make_client()
    del c.headers["Origin"]
    c.headers["Referer"] = get_settings().public_origin + "/register"
    assert (await c.post("/api/v1/auth/register", json=BODY)).status_code == 201


async def test_unknown_fields_are_rejected(client: httpx.AsyncClient) -> None:
    # AC: SEC-07
    r = await client.post("/api/v1/auth/login", json={"email": "a@b.c", "password": "x", "x": 1})
    assert r.status_code == 422


async def test_unexpected_errors_do_not_leak_internals() -> None:
    # AC: SEC-08
    app = create_app()

    @app.get("/boom")
    async def boom() -> None:
        raise RuntimeError("SELECT secret FROM /etc/passwd")

    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="https://testserver") as c:
        r = await c.get("/boom")
    assert r.status_code == 500
    assert r.json() == {"error": {"code": "internal_error", "message": "Internal server error"}}
    assert "server" not in {k.lower() for k in r.headers}


async def test_no_state_changing_get_endpoints(client: httpx.AsyncClient) -> None:
    # AC: SEC-10 — SameSite=Lax relies on GET being safe
    paths = (await client.get("/openapi.json")).json()["paths"]
    get_paths = {p for p, ops in paths.items() if "get" in ops}
    # Every GET route was reviewed as read-only; a new one must be added here consciously.
    assert get_paths <= {
        "/healthz",
        "/readyz",
        "/api/v1/auth/me",
        # Writes one `view_video` audit row for staff on private/hidden videos (MOD-08),
        # deduplicated per 10 minutes: an access log, not a state change.
        "/api/v1/videos/{video_id}",
        "/api/v1/videos/{video_id}/access",
        "/api/v1/videos/{video_id}/comments",
        "/api/v1/videos/{video_id}/recommendations",
        "/api/v1/comments/{comment_id}/replies",
        "/api/v1/channels/{handle}",
        "/api/v1/channels/{handle}/videos",
        "/api/v1/channels/{handle}/playlists",
        "/api/v1/me/subscriptions",
        "/api/v1/me/playlists",
        "/api/v1/me/videos",
        "/api/v1/playlists/{playlist_id}",
        "/api/v1/feed",
        "/api/v1/search",
        "/api/v1/images/{image_id}",
        "/api/v1/moderation/queue",
        "/api/v1/moderation/hidden",
        "/api/v1/moderation/users/{handle}",
        "/api/v1/admin/audit",
        "/api/v1/me/history",
    }


@pytest.mark.parametrize(
    ("method", "url", "body"),
    [
        ("GET", "/api/v1/search?q=a%00b", None),
        ("GET", "/api/v1/feed?cursor=%00", None),
        ("POST", "/api/v1/auth/login", {"email": "a\u0000@b.c", "password": "x" * 10}),
    ],
)
async def test_nul_characters_are_rejected_not_500(
    client: httpx.AsyncClient, method: str, url: str, body: dict[str, str] | None
) -> None:
    # Pentest F2: Postgres text cannot hold U+0000; it used to surface as a 500.
    r = await client.request(method, url, json=body)
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "validation_error"


async def test_escaped_backslash_u0000_text_is_allowed(make_client: Any) -> None:
    # The visible text \u0000 (JSON "\u0000") is not a NUL and must not be rejected.
    from tests.conftest import signup
    from tests.test_social import make_video

    c, oid = await signup(make_client, "writer")
    vid = await make_video(oid)
    text = "see \\u0000 in JSON"  # backslash, u, 0000: six visible characters, no NUL
    r = await c.post(f"/api/v1/videos/{vid}/comments", json={"body": text})
    assert r.status_code == 201, r.text
    assert r.json()["body"] == text
