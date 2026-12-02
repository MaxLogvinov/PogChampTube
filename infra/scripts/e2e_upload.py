"""End-to-end check through nginx: register → upload (presigned POST) → complete → worker
processes → HLS playlist and segment served via auth_request; strangers get 404 on private.

    python infra/scripts/e2e_upload.py https://127.0.0.1 path/to/video.mp4

Standard library only (runs anywhere Python 3.10+ is available). Self-signed TLS is accepted.
"""

from __future__ import annotations

import json
import ssl
import sys
import time
import urllib.error
import urllib.request
import uuid
from http.cookiejar import CookieJar
from pathlib import Path

BASE = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "https://127.0.0.1"
VIDEO = Path(sys.argv[2]) if len(sys.argv) > 2 else None
CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE  # self-signed stand (ADR-0005)


class Client:
    def __init__(self) -> None:
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(CookieJar()),
            urllib.request.HTTPSHandler(context=CTX),
        )

    def call(self, method: str, path: str, body: object | None = None,
             raw: bytes | None = None, headers: dict[str, str] | None = None) -> tuple[int, bytes]:
        h = {"Origin": BASE, "X-Requested-With": "XMLHttpRequest", **(headers or {})}
        data = raw
        if body is not None:
            data = json.dumps(body).encode()
            h["Content-Type"] = "application/json"
        req = urllib.request.Request(BASE + path, data=data, method=method, headers=h)
        try:
            with self.opener.open(req, timeout=120) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def json(self, method: str, path: str, body: object | None = None) -> tuple[int, dict]:
        status, data = self.call(method, path, body)
        try:
            return status, json.loads(data or b"{}")
        except ValueError:  # e.g. nginx 429/502 pages are HTML
            return status, {"non_json_body": data[:200].decode(errors="replace")}


def multipart(fields: dict[str, str], file_bytes: bytes) -> tuple[bytes, str]:
    boundary = uuid.uuid4().hex
    parts = []
    for k, v in fields.items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    parts.append(
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="v.mp4"\r\n'
        f"Content-Type: video/mp4\r\n\r\n".encode() + file_bytes + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def check(name: str, ok: bool, detail: object = "") -> None:
    print(f"  {'PASS' if ok else 'FAIL'} {name} {detail if not ok else ''}")
    if not ok:
        sys.exit(1)


def main() -> None:
    if VIDEO is None:
        sys.exit("usage: e2e_upload.py BASE_URL VIDEO_FILE")
    tag = uuid.uuid4().hex[:8]
    owner, stranger = Client(), Client()
    for c, name in ((owner, "own"), (stranger, "str")):
        s, _ = c.json("POST", "/api/v1/auth/register", {
            "email": f"{name}{tag}@example.com", "password": "correct horse battery",
            "handle": f"{name}_{tag}", "channel_title": f"E2E {name}"})
        check(f"register {name}", s == 201, s)

    s, created = owner.json("POST", "/api/v1/videos", {"title": f"E2E {tag}", "visibility": "public"})
    check("create video", s == 201, created)
    vid = created["video"]["id"]
    body, ctype = multipart({**created["upload"]["fields"], "Content-Type": "video/mp4"}, VIDEO.read_bytes())
    s, resp = owner.call("POST", created["upload"]["url"], raw=body, headers={"Content-Type": ctype})
    check("upload through nginx /upload/raw/", s in (200, 201, 204), (s, resp[:200]))
    s, _ = owner.json("POST", f"/api/v1/videos/{vid}/complete")
    check("complete", s == 202, s)

    deadline = time.time() + 180
    status = ""
    while time.time() < deadline:
        _, v = owner.json("GET", f"/api/v1/videos/{vid}")
        status = v["status"]
        if status in ("ready", "failed"):
            break
        time.sleep(2)
    check("worker processed the video", status == "ready", v)

    s, master = stranger.call("GET", v["hls_url"])
    check("master playlist via auth_request", s == 200 and b"#EXTM3U" in master, s)
    variant = master.decode().splitlines()[-1]
    base = v["hls_url"].rsplit("/", 1)[0]
    s, playlist = stranger.call("GET", f"{base}/{variant}")
    check("variant playlist", s == 200, s)
    seg = next(line for line in playlist.decode().splitlines() if line.endswith(".ts"))
    seg_url = f"{base}/{variant.rsplit('/', 1)[0]}/{seg}"
    s, data = stranger.call("GET", seg_url)
    check("segment", s == 200 and len(data) > 1000, (s, len(data)))
    s, _ = stranger.call("GET", v["thumbnail_url"])
    check("thumbnail", s == 200, s)

    owner.json("PATCH", f"/api/v1/videos/{vid}", {"visibility": "private"})
    s, _ = stranger.call("GET", seg_url)
    check("segment is 404 right after going private", s == 404, s)
    s, _ = owner.call("GET", seg_url)
    check("owner still plays the private video", s == 200, s)
    print("E2E upload/playback passed")


if __name__ == "__main__":
    main()
