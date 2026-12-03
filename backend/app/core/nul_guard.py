"""Reject NUL characters in requests (pentest F2).

PostgreSQL text cannot hold U+0000: a NUL in any string that reaches a query (search, titles,
comments, …) made asyncpg raise and the API answer 500. Instead of a validator on every
string field, requests carrying a NUL anywhere — query string or JSON body — get a 422.
Bodies are small (nginx caps API bodies at 1 MB), so buffering one is cheap.
"""

import re

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.errors import error_response

# %00 in a query string; \u0000 (any case) or a raw NUL byte in a body.
QUERY_NUL = re.compile(rb"%00|\x00")
BODY_NUL = re.compile(rb"\\u0000|\x00", re.IGNORECASE)  # regex \\ = one literal backslash


def _reject() -> object:
    return error_response(422, "validation_error", "NUL characters are not allowed")


class NulGuardMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        if QUERY_NUL.search(scope.get("query_string", b"")):
            await _reject()(scope, receive, send)  # type: ignore[operator]
            return
        chunks: list[bytes] = []
        more = True
        while more:
            message = await receive()
            if message["type"] != "http.request":  # client went away
                await self.app(scope, _replay([message]), send)
                return
            chunks.append(message.get("body", b""))
            more = message.get("more_body", False)
        body = b"".join(chunks)
        if BODY_NUL.search(body):
            await _reject()(scope, receive, send)  # type: ignore[operator]
            return
        await self.app(scope, _replay([{"type": "http.request", "body": body}]), send)


def _replay(messages: list[Message]) -> Receive:
    queue = list(messages)

    async def receive() -> Message:
        if queue:
            return queue.pop(0)
        return {"type": "http.disconnect"}

    return receive
