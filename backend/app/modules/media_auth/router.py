"""nginx `auth_request` target for /media/* (ADR-0008). Not reachable from outside
(nginx returns 404 for /internal/) and not part of the public API schema.

Answers 204 + `X-Media-Upstream` (a 60-second presigned GET) to allow, 403 to deny:
`auth_request` only understands 2xx/401/403, and nginx turns the denial into a plain 404.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.security import OptionalUser
from app.modules.media_auth import service

router = APIRouter(include_in_schema=False)


@router.get("/internal/media-auth")
async def media_auth(
    user: OptionalUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    x_original_uri: Annotated[str, Header()] = "",
) -> Response:
    upstream = await service.authorize(db, user, x_original_uri)
    if upstream is None:
        return Response(status_code=status.HTTP_403_FORBIDDEN)
    return Response(status_code=status.HTTP_204_NO_CONTENT, headers={"X-Media-Upstream": upstream})
