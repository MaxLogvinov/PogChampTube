"""Reject NUL characters in requests (pentest F2).

PostgreSQL text cannot hold U+0000: a NUL in any string that reaches a query (search, titles,
comments, …) made asyncpg raise and the API answer 500. Instead of a validator on every
string field, requests carrying a NUL anywhere — query string or JSON body — get a 422.
Bodies are small (nginx caps every proxied path at 1 MB), so buffering one is cheap.

Path parameters are not checked: every path parameter is a UUID or a pattern-validated
handle. Do not add a free-form string path parameter without revisiting this.
"""

import re

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.errors import error_response

QUERY_NUL = re.compile(rb"%00|\x00")
# A raw NUL byte, or a JSON escape \u0000 that is not itself escaped: JSON "\\u0000" is the
# visible text \u0000 and must pass. The regex requires an even number of backslashes
# (possibly zero) before the final \u0000.
BODY_NUL = re.compile(rb"(?<!\\)(?:\\\\)*\\u0000|\x00", re.IGNORECASE)


def _reject() -> JSONResponse:
    return error_response(422, "validation_error", "NUL characters are not allowed")


class NulGuardMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        if QUERY_NUL.search(scope.get("query_string", b"")):
            await _reject()(scope, receive, send)
            return
        chunks: list[bytes] = []
        more = True
        while more:
            message = await receive()
            if message["type"] != "http.request":  # the client went away mid-body
                await self.app(scope, _replay([message], receive), send)
                return
            chunks.append(message.get("body", b""))
            more = message.get("more_body", False)
        body = b"".join(chunks)
        if BODY_NUL.search(body):
            await _reject()(scope, receive, send)
            return
        await self.app(scope, _replay([{"type": "http.request", "body": body}], receive), send)


def _replay(messages: list[Message], receive: Receive) -> Receive:
    """Hand the buffered messages to the app, then the real channel (so a later receive()
    waits for an actual disconnect instead of reporting one at once)."""
    queue = list(messages)

    async def replay() -> Message:
        if queue:
            return queue.pop(0)
        return await receive()

    return replay
