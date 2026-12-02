"""Video API: VID-*, UPL-*, VIS-* (API level) and media authorisation MED-*.

Uploads go to the real Garage through presigned POST; jobs are checked in the real DB.
Processing itself (the worker) is covered in test_worker.py; here "ready" videos are
produced by setting the row directly where the media content does not matter.
"""

import asyncio
import uuid
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from app.core import storage
from tests.conftest import post_to_storage, signup, sql, upload_video

pytestmark = pytest.mark.anyio
SMALL = b"\x00\x00\x00\x18ftypmp42" + b"x" * 1000  # content is irrelevant before processing
Make = Callable[..., httpx.AsyncClient]


async def make_ready(vid: uuid.UUID, visibility: str = "public", moderation: str = "ok") -> None:
    await sql(
        "UPDATE videos SET status = 'ready', hls_prefix = 'v/' || id || '/', "
        "thumbnail_key = 'v/' || id || '/thumb.jpg', published_at = now(), "
        "visibility = CAST(:vis AS video_visibility), "
        "moderation_state = CAST(:mod AS moderation_state) WHERE id = :id",
        id=vid,
        vis=visibility,
        mod=moderation,
    )


async def create(client: httpx.AsyncClient, **body: Any) -> dict[str, Any]:
    r = await client.post("/api/v1/videos", json={"title": "My video", **body})
    assert r.status_code == 201, r.text
    return dict(r.json())


# --- create / upload / complete ---


async def test_create_returns_presigned_post_pinned_to_a_server_key(make_client: Make) -> None:
    # AC: VID-01, invariant 6
    owner, _ = await signup(make_client, "owner")
    body = await create(owner, visibility="private")
    assert body["video"]["status"] == "uploading"
    assert body["upload"]["url"] == "/upload/raw/"
    fields = body["upload"]["fields"]
    assert set(fields) >= {"key", "policy", "x-amz-signature"}
    assert len(fields["key"]) == 32  # uuid hex chosen by the server


async def test_anonymous_cannot_create(make_client: Make) -> None:
    r = await make_client().post("/api/v1/videos", json={"title": "x"})
    assert r.status_code == 401


async def test_complete_queues_exactly_one_job(make_client: Make) -> None:
    # AC: VID-02
    owner, _ = await signup(make_client, "owner")
    vid = await upload_video(owner, SMALL)
    [(status,)] = await sql("SELECT status FROM videos WHERE id = :id", id=vid)
    assert status == "queued"
    jobs = await sql("SELECT type, payload->>'video_id' FROM jobs")
    assert jobs == [("transcode_video", str(vid))]


async def test_complete_without_upload_is_409(make_client: Make) -> None:
    # AC: VID-03
    owner, _ = await signup(make_client, "owner")
    vid = (await create(owner))["video"]["id"]
    r = await owner.post(f"/api/v1/videos/{vid}/complete")
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "upload_missing"
    assert await sql("SELECT status FROM videos") == [("uploading",)]


async def test_complete_twice_is_409(make_client: Make) -> None:
    # AC: VID-04
    owner, _ = await signup(make_client, "owner")
    vid = await upload_video(owner, SMALL)
    r = await owner.post(f"/api/v1/videos/{vid}/complete")
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "invalid_state"


async def test_parallel_completes_create_one_job(make_client: Make) -> None:
    # AC: UPL-08
    owner, _ = await signup(make_client, "owner")
    body = await create(owner)
    await asyncio.to_thread(post_to_storage, body["upload"], SMALL)
    vid = body["video"]["id"]
    results = await asyncio.gather(
        *(owner.post(f"/api/v1/videos/{vid}/complete") for _ in range(5))
    )
    assert sorted(r.status_code for r in results) == [202, 409, 409, 409, 409]
    assert len(await sql("SELECT 1 FROM jobs")) == 1


async def test_policy_rejects_another_key(make_client: Make) -> None:
    # AC: UPL-05 — the client cannot choose where to write
    owner, _ = await signup(make_client, "owner")
    body = await create(owner)
    r = await asyncio.to_thread(post_to_storage, body["upload"], SMALL, key="someone-elses-key")
    assert 400 <= r.status_code < 500


async def test_policy_rejects_non_video_content_type(make_client: Make) -> None:
    # AC: UPL-07
    owner, _ = await signup(make_client, "owner")
    body = await create(owner)
    r = await asyncio.to_thread(post_to_storage, body["upload"], SMALL, "text/html")
    assert 400 <= r.status_code < 500


async def test_policy_rejects_oversized_file() -> None:
    # AC: UPL-04 — same policy with a tiny limit instead of uploading 2 GB
    key = uuid.uuid4().hex
    post = storage.presign_upload(key, max_bytes=100, content_type_prefix="video/", expires_s=60)
    r = await asyncio.to_thread(post_to_storage, {"fields": post.fields}, b"x" * 101, "video/mp4")
    assert 400 <= r.status_code < 500
    assert storage.raw_object_size(key) is None


async def test_expired_policy_is_rejected() -> None:
    # AC: UPL-10
    key = uuid.uuid4().hex
    post = storage.presign_upload(key, max_bytes=1000, content_type_prefix="video/", expires_s=1)
    await asyncio.sleep(2)
    r = await asyncio.to_thread(post_to_storage, {"fields": post.fields}, b"x" * 10)
    assert 400 <= r.status_code < 500


async def test_complete_ignores_any_key_in_the_request(make_client: Make) -> None:
    # AC: UPL-06 — no body is accepted at all
    owner, _ = await signup(make_client, "owner")
    vid = (await create(owner))["video"]["id"]
    r = await owner.post(f"/api/v1/videos/{vid}/complete", json={"key": "../../x"})
    assert r.status_code == 422


async def test_pending_upload_limit(make_client: Make) -> None:
    # AC: UPL-09
    owner, _ = await signup(make_client, "owner")
    for _ in range(10):
        await create(owner)
    r = await owner.post("/api/v1/videos", json={"title": "one too many"})
    assert r.status_code == 429
    assert r.json()["error"]["code"] == "too_many_uploads"


async def test_api_has_no_file_upload_endpoint(make_client: Make) -> None:
    # AC: UPL-03 — bytes never go through the API
    spec = (await make_client().get("/openapi.json")).json()
    for path in spec["paths"].values():
        for op in path.values():
            content = op.get("requestBody", {}).get("content", {})
            assert "multipart/form-data" not in content
            assert "application/octet-stream" not in content


# --- read / edit / delete ---


async def test_owner_sees_status_and_failure_reason(make_client: Make) -> None:
    # AC: VID-05
    owner, _ = await signup(make_client, "owner")
    vid = (await create(owner))["video"]["id"]
    await sql("UPDATE videos SET status = 'failed', failure_reason = 'bad' WHERE id = :id", id=vid)
    body = (await owner.get(f"/api/v1/videos/{vid}")).json()
    assert body["status"] == "failed"
    assert body["failure_reason"] == "bad"
    assert body["hls_url"] is None


async def test_ready_video_exposes_media_urls(make_client: Make) -> None:
    # AC: VID-05
    owner, _ = await signup(make_client, "owner")
    vid = (await create(owner))["video"]["id"]
    await make_ready(vid)
    body = (await make_client().get(f"/api/v1/videos/{vid}")).json()
    assert body["hls_url"] == f"/media/v/{vid}/master.m3u8"
    assert body["thumbnail_url"] == f"/media/v/{vid}/thumb.jpg"
    assert body["failure_reason"] is None and body["moderation_state"] is None


async def test_owner_edits_only_whitelisted_fields(make_client: Make) -> None:
    # AC: VID-06
    owner, _ = await signup(make_client, "owner")
    vid = (await create(owner))["video"]["id"]
    r = await owner.patch(
        f"/api/v1/videos/{vid}",
        json={"title": "  New title ", "description": "d", "visibility": "unlisted"},
    )
    assert r.status_code == 200
    assert (r.json()["title"], r.json()["visibility"]) == ("New title", "unlisted")


@pytest.mark.parametrize(
    "field",
    ["status", "moderation_state", "channel_id", "likes_count", "views_count", "hls_prefix"],
)
async def test_patch_rejects_privileged_fields(make_client: Make, field: str) -> None:
    # AC: VID-13, VID-14 (mass assignment)
    owner, _ = await signup(make_client, "owner")
    vid = (await create(owner))["video"]["id"]
    r = await owner.patch(f"/api/v1/videos/{vid}", json={field: "ready"})
    assert r.status_code == 422
    assert await sql("SELECT status, moderation_state FROM videos") == [("uploading", "ok")]


async def test_stranger_cannot_touch_someone_elses_video(make_client: Make) -> None:
    # AC: VID-12 — 404 everywhere, the video's existence is not revealed
    owner, _ = await signup(make_client, "owner")
    stranger, _ = await signup(make_client, "stranger")
    vid = (await create(owner))["video"]["id"]
    await make_ready(vid)
    for method, path, body in [
        ("PATCH", f"/api/v1/videos/{vid}", {"title": "pwned"}),
        ("DELETE", f"/api/v1/videos/{vid}", None),
        ("POST", f"/api/v1/videos/{vid}/complete", None),
        ("GET", f"/api/v1/videos/{vid}/access", None),
        ("PUT", f"/api/v1/videos/{vid}/access/stranger", None),
        ("DELETE", f"/api/v1/videos/{vid}/access/stranger", None),
    ]:
        r = await stranger.request(method, path, json=body)
        assert r.status_code == 404, (method, path)
    assert await sql("SELECT title FROM videos") == [("My video",)]


async def test_delete_removes_video_and_queues_media_cleanup(make_client: Make) -> None:
    # AC: VID-09
    owner, _ = await signup(make_client, "owner")
    vid = (await create(owner))["video"]["id"]
    await make_ready(vid)
    assert (await owner.delete(f"/api/v1/videos/{vid}")).status_code == 204
    assert (await owner.get(f"/api/v1/videos/{vid}")).status_code == 404
    [(payload,)] = await sql("SELECT payload FROM jobs WHERE type = 'delete_media'")
    assert payload["prefix"] == f"v/{vid}/"


# --- visibility at the API level ---


async def test_invisible_is_indistinguishable_from_missing(make_client: Make) -> None:
    # AC: VIS-02
    owner, _ = await signup(make_client, "owner")
    stranger, _ = await signup(make_client, "stranger")
    vid = (await create(owner))["video"]["id"]
    await make_ready(vid, "private")
    hidden = await stranger.get(f"/api/v1/videos/{vid}")
    missing = await stranger.get(f"/api/v1/videos/{uuid.uuid4()}")
    assert hidden.status_code == missing.status_code == 404
    assert hidden.json() == missing.json()
    assert hidden.headers.get("content-type") == missing.headers.get("content-type")


async def test_visibility_change_applies_immediately(make_client: Make) -> None:
    # AC: VID-07
    owner, _ = await signup(make_client, "owner")
    viewer = make_client()
    vid = (await create(owner))["video"]["id"]
    await make_ready(vid)
    assert (await viewer.get(f"/api/v1/videos/{vid}")).status_code == 200
    await owner.patch(f"/api/v1/videos/{vid}", json={"visibility": "private"})
    assert (await viewer.get(f"/api/v1/videos/{vid}")).status_code == 404


async def test_allowlist_grant_and_revoke(make_client: Make) -> None:
    # AC: VID-08, MED-05
    owner, _ = await signup(make_client, "owner")
    friend, _ = await signup(make_client, "friend")
    vid = (await create(owner))["video"]["id"]
    await make_ready(vid, "private")
    assert (await friend.get(f"/api/v1/videos/{vid}")).status_code == 404
    r = await owner.put(f"/api/v1/videos/{vid}/access/Friend")
    assert r.status_code == 200 and r.json()["channel"]["handle"] == "friend"
    assert (await friend.get(f"/api/v1/videos/{vid}")).status_code == 200
    assert [
        e["channel"]["handle"] for e in (await owner.get(f"/api/v1/videos/{vid}/access")).json()
    ] == ["friend"]
    assert (await media(friend, f"/media/v/{vid}/360p/seg_00000.ts")).status_code == 204
    assert (await owner.delete(f"/api/v1/videos/{vid}/access/friend")).status_code == 204
    assert (await friend.get(f"/api/v1/videos/{vid}")).status_code == 404
    # MED-05: the very next segment is denied too
    assert (await media(friend, f"/media/v/{vid}/360p/seg_00001.ts")).status_code == 403


async def test_allowlist_errors(make_client: Make) -> None:
    # AC: VID-08
    owner, _ = await signup(make_client, "owner")
    vid = (await create(owner))["video"]["id"]
    nobody = await owner.put(f"/api/v1/videos/{vid}/access/nobody_here")
    assert nobody.status_code == 404 and nobody.json()["error"]["code"] == "channel_not_found"
    me = await owner.put(f"/api/v1/videos/{vid}/access/owner")
    assert me.status_code == 422


# --- media authorisation (what nginx asks for every /media/* request) ---


async def media(client: httpx.AsyncClient, uri: str) -> httpx.Response:
    return await client.get("/internal/media-auth", headers={"X-Original-URI": uri})


@pytest.mark.parametrize(
    "rest", ["master.m3u8", "360p/index.m3u8", "720p/seg_00003.ts", "thumb.jpg"]
)
async def test_private_media_matrix(make_client: Make, rest: str) -> None:
    # AC: MED-02, VIS-03 — anon / stranger / allowed / owner for playlist, segment, thumbnail
    owner, _ = await signup(make_client, "owner")
    stranger, _ = await signup(make_client, "stranger")
    friend, _ = await signup(make_client, "friend")
    vid = (await create(owner))["video"]["id"]
    await make_ready(vid, "private")
    await owner.put(f"/api/v1/videos/{vid}/access/friend")
    uri = f"/media/v/{vid}/{rest}"
    assert (await media(make_client(), uri)).status_code == 403
    assert (await media(stranger, uri)).status_code == 403
    allowed = await media(friend, uri)
    assert allowed.status_code == 204
    upstream = allowed.headers["x-media-upstream"]
    assert upstream.startswith(f"/media/v/{vid}/{rest}?") and "X-Amz-Signature" in upstream
    assert "X-Amz-Expires=60" in upstream  # MED-08
    assert (await media(owner, uri)).status_code == 204


async def test_hidden_and_unready_media_are_denied_even_to_owner(make_client: Make) -> None:
    # AC: MED-03, MED-04
    owner, _ = await signup(make_client, "owner")
    hidden = (await create(owner))["video"]["id"]
    await make_ready(hidden, moderation="hidden")
    unready = (await create(owner))["video"]["id"]
    for vid in (hidden, unready):
        assert (await media(owner, f"/media/v/{vid}/master.m3u8")).status_code == 403


async def test_logout_revokes_media_access(make_client: Make) -> None:
    # AC: MED-05
    owner, _ = await signup(make_client, "owner")
    vid = (await create(owner))["video"]["id"]
    await make_ready(vid, "private")
    assert (await media(owner, f"/media/v/{vid}/master.m3u8")).status_code == 204
    await owner.post("/api/v1/auth/logout")
    assert (await media(owner, f"/media/v/{vid}/master.m3u8")).status_code == 403


@pytest.mark.parametrize(
    "uri",
    [
        "/media/v/{vid}/../../raw/x",
        "/media/v/{vid}/%2e%2e/master.m3u8",
        "/media/v/{vid}//master.m3u8",
        "/media/v/{vid}/master.m3u8?x=1",
        "/media/v/{vid}/1080p/index.m3u8",
        "/media/v/{vid}/360p/seg_1.ts",
        "/media/v/{vid}/source",
        "/media/raw/{vid}",
        "/media/v/{VID}/master.m3u8",
        "/media/i/../v/{vid}/master.m3u8",
    ],
)
async def test_unexpected_media_paths_are_denied(make_client: Make, uri: str) -> None:
    # AC: MED-06 — strict whitelist, even for a public ready video
    owner, _ = await signup(make_client, "owner")
    vid = (await create(owner))["video"]["id"]
    await make_ready(vid)
    path = uri.format(vid=vid, VID=str(vid).upper())
    assert (await media(make_client(), path)).status_code == 403


async def test_public_images_are_served(make_client: Make) -> None:
    # AC: MED-10
    r = await media(make_client(), f"/media/i/{uuid.uuid4().hex}.webp")
    assert r.status_code == 204


async def test_allowlist_is_capped_at_50(make_client: Make) -> None:
    # AC: VID-08
    owner, _ = await signup(make_client, "owner")
    vid = (await create(owner))["video"]["id"]
    await sql(
        "INSERT INTO users (id, email, password_hash) "
        "SELECT gen_random_uuid(), 'u' || g || '@example.com', 'x' FROM generate_series(1, 51) g"
    )
    await sql(
        "INSERT INTO channels (id, handle, title) "
        "SELECT id, 'user_' || split_part(email, '@', 1), 'U' FROM users WHERE password_hash = 'x'"
    )
    for i in range(1, 51):
        assert (await owner.put(f"/api/v1/videos/{vid}/access/user_u{i}")).status_code == 200
    over = await owner.put(f"/api/v1/videos/{vid}/access/user_u51")
    assert over.status_code == 409 and over.json()["error"]["code"] == "allowlist_full"
    # re-granting an existing entry stays idempotent at the limit
    assert (await owner.put(f"/api/v1/videos/{vid}/access/user_u1")).status_code == 200


async def test_failed_enqueue_rolls_back_the_status_change(
    make_client: Make, monkeypatch: pytest.MonkeyPatch
) -> None:
    # AC: VID-02 — status change and job are one transaction: neither or both
    from app.modules.videos import service as video_service

    owner, _ = await signup(make_client, "owner")
    body = await create(owner)
    await asyncio.to_thread(post_to_storage, body["upload"], SMALL)

    def boom(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("queue down")

    monkeypatch.setattr(video_service, "enqueue", boom)
    with pytest.raises(RuntimeError):
        await owner.post(f"/api/v1/videos/{body['video']['id']}/complete")
    assert await sql("SELECT status FROM videos") == [("uploading",)]
    assert await sql("SELECT 1 FROM jobs") == []


async def test_in_flight_limit_protects_the_worker(make_client: Make) -> None:
    # Security review: one account must not monopolise processing
    owner, _ = await signup(make_client, "owner")
    for _ in range(3):
        await upload_video(owner, SMALL)
    body = await create(owner)
    await asyncio.to_thread(post_to_storage, body["upload"], SMALL)
    r = await owner.post(f"/api/v1/videos/{body['video']['id']}/complete")
    assert r.status_code == 429 and r.json()["error"]["code"] == "too_many_in_flight"
    assert len(await sql("SELECT 1 FROM jobs")) == 3


async def test_parallel_creates_cannot_bypass_the_pending_limit(make_client: Make) -> None:
    # AC: UPL-09 under concurrency
    owner, _ = await signup(make_client, "owner")
    results = await asyncio.gather(
        *(owner.post("/api/v1/videos", json={"title": f"v{i}"}) for i in range(25))
    )
    assert sum(r.status_code == 201 for r in results) == 10
    assert len(await sql("SELECT 1 FROM videos WHERE status = 'uploading'")) == 10
