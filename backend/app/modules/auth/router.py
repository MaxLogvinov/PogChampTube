"""HTTP layer for authentication: parse → call service → set cookie / respond."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.errors import responses
from app.core.security import (
    CurrentSession,
    CurrentUser,
    clear_session_cookie,
    optional_session,
    set_session_cookie,
)
from app.modules.auth import service
from app.modules.auth.schemas import LoginIn, MeOut, RegisterIn

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])
Db = Annotated[AsyncSession, Depends(get_db)]


def _client(request: Request) -> service.ClientInfo:
    return service.ClientInfo(
        ip=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )


@router.post(
    "/register",
    status_code=status.HTTP_201_CREATED,
    summary="Create an account and its channel, then sign in",
    description="Creates the user, their channel (`@handle`) and a session in one transaction; "
    "sets the `pct_session` cookie. A taken email gives a generic `registration_failed` "
    "(no account enumeration); a taken handle gives `handle_taken`. "
    "Rate limited by nginx per IP (429).",
    response_model=MeOut,
    responses=responses(403, 409, 422, 429),
)
async def register(data: RegisterIn, request: Request, response: Response, db: Db) -> MeOut:
    user, token = await service.register(db, data, _client(request))
    set_session_cookie(response, token)
    return service.to_me(user)


@router.post(
    "/login",
    summary="Sign in with email and password",
    description="Sets the `pct_session` cookie (HttpOnly, Secure, SameSite=Lax). "
    "After 10 consecutive failures the account is locked for 15 minutes. Unknown email, "
    "wrong password and a locked account all return the same 401 `invalid_credentials`. "
    "Rate limited by nginx per IP (429).",
    response_model=MeOut,
    responses=responses(401, 403, 422, 429),
)
async def login(data: LoginIn, request: Request, response: Response, db: Db) -> MeOut:
    user, token = await service.login(db, data.email, data.password, _client(request))
    set_session_cookie(response, token)
    return service.to_me(user)


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Sign out: delete the current session",
    description="Idempotent: always clears the cookie, deletes the session if there is one.",
    responses=responses(403),
)
async def logout(
    db: Db, current: Annotated[CurrentSession | None, Depends(optional_session)]
) -> Response:
    if current is not None:
        await service.logout(db, current.session_id)
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_session_cookie(response)
    return response


@router.get(
    "/me",
    summary="The signed-in user",
    description="The only endpoint that returns the user's email. 401 for anonymous visitors.",
    response_model=MeOut,
    responses=responses(401),
)
async def me(user: CurrentUser) -> MeOut:
    return service.to_me(user)
