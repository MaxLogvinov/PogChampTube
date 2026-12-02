"""Image uploads and processing: IMG-01…IMG-05, MED-11, VID-11."""

import asyncio
import io
import struct
import uuid
import zlib
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from PIL import Image

from app.worker.ffmpeg import ContentError
from app.worker.handlers.process_image import reencode
from tests.conftest import post_to_storage, run_one, signup, sql
from tests.test_social import make_video

pytestmark = pytest.mark.anyio
Make = Callable[..., httpx.AsyncClient]


def png(width: int = 600, height: int = 400) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (width, height), (200, 30, 90)).save(out, format="PNG")
    return out.getvalue()


def jpeg_with_gps() -> bytes:
    img = Image.new("RGB", (400, 300), (10, 120, 200))
    exif = Image.Exif()
    exif[0x010F] = "SpyCam"  # Make
    exif[0x8825] = {2: (55.0, 45.0, 0.0), 4: (37.0, 37.0, 0.0)}  # GPS IFD
    out = io.BytesIO()
    img.save(out, format="JPEG", exif=exif)
    return out.getvalue()


def png_bomb_header(width: int = 50_000, height: int = 50_000) -> bytes:
    """A tiny file whose header claims a gigantic image (decompression bomb)."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
        )

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(b"\x00" * 10))
        + chunk(b"IEND", b"")
    )


async def upload_image(
    client: httpx.AsyncClient,
    data: bytes,
    purpose: str = "avatar",
    video_id: uuid.UUID | None = None,
    content_type: str = "image/png",
) -> str:
    body: dict[str, Any] = {"purpose": purpose}
    if video_id:
        body["video_id"] = str(video_id)
    r = await client.post("/api/v1/images", json=body)
    assert r.status_code == 201, r.text
    ticket = r.json()
    up = await asyncio.to_thread(post_to_storage, ticket["upload"], data, content_type)
    assert up.status_code in (200, 201, 204), up.text
    done = await client.post(f"/api/v1/images/{ticket['image']['id']}/complete")
    assert done.status_code == 202, done.text
    return str(ticket["image"]["id"])


def media_object(client: Any, key: str) -> bytes:
    return bytes(client.get_object(Bucket="media", Key=key)["Body"].read())


async def test_avatar_is_reencoded_to_webp(
    make_client: Make, worker_storage: Any, worker_db: Any
) -> None:
    # AC: IMG-01
    owner, _ = await signup(make_client, "creator")
    image_id = await upload_image(owner, png())
    await run_one(worker_db)
    assert (await owner.get(f"/api/v1/images/{image_id}")).json()["status"] == "done"
    avatar_url = (await owner.get("/api/v1/channels/creator")).json()["avatar_url"]
    assert avatar_url.startswith("/media/i/") and avatar_url.endswith(".webp")
    with Image.open(
        io.BytesIO(media_object(worker_storage, avatar_url.removeprefix("/media/")))
    ) as img:
        assert (img.format, img.size) == ("WEBP", (176, 176))
    assert (await owner.get("/api/v1/auth/me")).json()["channel"]["avatar_url"] == avatar_url


async def test_exif_and_gps_are_stripped(
    make_client: Make, worker_storage: Any, worker_db: Any
) -> None:
    # AC: IMG-03
    owner, _ = await signup(make_client, "creator")
    await upload_image(owner, jpeg_with_gps(), "banner", content_type="image/jpeg")
    await run_one(worker_db)
    banner = (await owner.get("/api/v1/channels/creator")).json()["banner_url"]
    data = media_object(worker_storage, banner.removeprefix("/media/"))
    with Image.open(io.BytesIO(data)) as img:
        assert img.size == (2048, 1152)
        assert not img.getexif() and "exif" not in img.info
    assert b"SpyCam" not in data


def test_decompression_bomb_is_rejected_before_decoding() -> None:
    # AC: IMG-02 — a 2.5-gigapixel header, a few bytes of data
    with pytest.raises(ContentError, match="слишком большое"):
        reencode(png_bomb_header(), (176, 176))


@pytest.mark.parametrize(
    "data",
    [
        b"%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 10 10\nshowpage\n",  # EPS → Ghostscript
        b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>",
        b"8BPS" + b"\x00" * 100,  # PSD
        b"not an image at all",
    ],
    ids=["eps", "svg", "psd", "text"],
)
def test_other_formats_are_rejected(data: bytes) -> None:
    # AC: IMG-05
    with pytest.raises(ContentError):
        reencode(data, (176, 176))


async def test_rejected_image_marks_upload_failed(
    make_client: Make, worker_storage: Any, worker_db: Any
) -> None:
    # AC: IMG-05 end to end
    owner, _ = await signup(make_client, "creator")
    image_id = await upload_image(owner, b"%!PS-Adobe-3.0 EPSF-3.0\nshowpage\n")
    await run_one(worker_db)
    status = (await owner.get(f"/api/v1/images/{image_id}")).json()
    assert status["status"] == "failed" and "JPEG" in status["failure_reason"]
    assert (await owner.get("/api/v1/channels/creator")).json()["avatar_url"] is None


async def test_cannot_complete_or_target_someone_elses_upload(make_client: Make) -> None:
    # AC: IMG-04
    owner, oid = await signup(make_client, "creator")
    stranger, _ = await signup(make_client, "stranger")
    r = await owner.post("/api/v1/images", json={"purpose": "avatar"})
    image_id = r.json()["image"]["id"]
    assert (await stranger.post(f"/api/v1/images/{image_id}/complete")).status_code == 404
    assert (await stranger.get(f"/api/v1/images/{image_id}")).status_code == 404
    vid = await make_video(oid)
    r = await stranger.post("/api/v1/images", json={"purpose": "thumbnail", "video_id": str(vid)})
    assert r.status_code == 404
    bad = await owner.post("/api/v1/images", json={"purpose": "avatar", "video_id": str(vid)})
    assert bad.status_code == 422


async def test_custom_thumbnail_follows_video_privacy(
    make_client: Make, worker_storage: Any, worker_db: Any
) -> None:
    # AC: VID-11, MED-11
    owner, oid = await signup(make_client, "creator")
    vid = await make_video(oid)
    await upload_image(owner, png(1920, 1080), "thumbnail", vid)
    await run_one(worker_db)
    thumb = (await owner.get(f"/api/v1/videos/{vid}")).json()["thumbnail_url"]
    assert thumb.startswith(f"/media/v/{vid}/thumb_") and thumb.endswith(".webp")
    anon = make_client()
    check = {"X-Original-URI": thumb}
    assert (await anon.get("/internal/media-auth", headers=check)).status_code == 204
    await owner.patch(f"/api/v1/videos/{vid}", json={"visibility": "private"})
    assert (await anon.get("/internal/media-auth", headers=check)).status_code == 403
    # an old custom thumbnail stops being served once replaced
    await sql("UPDATE videos SET visibility = 'public'")
    await upload_image(owner, png(), "thumbnail", vid)
    await run_one(worker_db)
    assert (await anon.get("/internal/media-auth", headers=check)).status_code == 403


async def test_thumbnail_needs_a_ready_video(make_client: Make) -> None:
    owner, oid = await signup(make_client, "creator")
    vid = await make_video(oid, status="processing")
    r = await owner.post("/api/v1/images", json={"purpose": "thumbnail", "video_id": str(vid)})
    assert r.status_code == 409
