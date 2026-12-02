from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from sqlalchemy import text

from app.core.config import get_settings
from app.core.db import get_engine
from app.main import create_app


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
        await conn.execute(text("DELETE FROM users"))  # cascades to channels and sessions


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
