"""CSRF protection for state-changing requests (ADR-0006, SEC-05/06).

SameSite=Lax cookies + an Origin check (Referer as a fallback) + a mandatory
`X-Requested-With: XMLHttpRequest` header. A cross-site HTML form cannot set the header,
and a cross-site fetch with it needs a CORS preflight that we never allow.
"""

from urllib.parse import urlsplit

from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.errors import error_response

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def _origin_of(url: str) -> str | None:
    parts = urlsplit(url)
    if not parts.scheme or not parts.netloc:
        return None
    return f"{parts.scheme}://{parts.netloc}".lower()


class CSRFMiddleware:
    def __init__(self, app: ASGIApp, *, allowed_origin: str) -> None:
        self.app = app
        self.allowed_origin = allowed_origin.rstrip("/").lower()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] in SAFE_METHODS:
            await self.app(scope, receive, send)
            return
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
        if not self._is_allowed(headers):
            response = error_response(403, "csrf_failed", "Cross-site request rejected")
            await response(scope, receive, send)
            return
        await self.app(scope, receive, send)

    def _is_allowed(self, headers: dict[str, str]) -> bool:
        if headers.get("x-requested-with") != "XMLHttpRequest":
            return False
        origin = headers.get("origin")
        if origin and origin != "null":
            return origin.rstrip("/").lower() == self.allowed_origin
        referer = headers.get("referer")
        return referer is not None and _origin_of(referer) == self.allowed_origin
