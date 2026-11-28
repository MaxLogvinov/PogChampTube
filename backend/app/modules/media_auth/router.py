"""nginx `auth_request` target for /media/* (ADR-0008).

Stage 2 stub: no media exists yet, so every request is denied. The answer is 403 because
nginx `auth_request` only understands 2xx/401/403; nginx maps the denial to a plain 404.
"""

from fastapi import APIRouter, Response, status

router = APIRouter(include_in_schema=False)


@router.get("/internal/media-auth")
async def media_auth() -> Response:
    return Response(status_code=status.HTTP_403_FORBIDDEN)
