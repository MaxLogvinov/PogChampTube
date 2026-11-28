import httpx
import pytest

pytestmark = pytest.mark.anyio


async def test_media_auth_denies_with_403_for_nginx(client: httpx.AsyncClient) -> None:
    # AC: MED-01. nginx auth_request only understands 2xx/401/403; nginx maps 403 to 404.
    r = await client.get(
        "/internal/media-auth", headers={"X-Original-URI": "/media/v/x/master.m3u8"}
    )
    assert r.status_code == 403


async def test_internal_routes_are_not_in_openapi(client: httpx.AsyncClient) -> None:
    # AC: SEC-09
    paths = (await client.get("/openapi.json")).json()["paths"]
    assert not any(p.startswith("/internal") for p in paths)


async def test_docs_are_not_served_by_api(client: httpx.AsyncClient) -> None:
    # Swagger UI is static in nginx; the API must not serve CDN-based docs (CSP).
    assert (await client.get("/docs")).status_code == 404
