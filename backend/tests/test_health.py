import httpx
import pytest

pytestmark = pytest.mark.anyio


async def test_healthz_is_ok(client: httpx.AsyncClient) -> None:
    r = await client.get("/healthz")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


async def test_readyz_sees_real_database_and_storage(client: httpx.AsyncClient) -> None:
    # Runs inside the compose network against real Postgres and Garage.
    r = await client.get("/readyz")
    assert r.json() == {"status": "ok", "database": True, "storage": True}
    assert r.status_code == 200
