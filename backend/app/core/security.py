"""Passwords (Argon2id), session tokens, the session cookie and `current_user` (ADR-0006)."""

import hashlib
import secrets
import threading
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated

import anyio.to_thread
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Depends, Request, Response
from sqlalchemy import select, update

from app.core.db import get_sessionmaker
from app.core.errors import Unauthorized
from app.modules.auth.models import Session
from app.modules.users.models import User

SESSION_COOKIE = "pct_session"
SESSION_TTL = timedelta(days=30)
SESSION_IDLE_TIMEOUT = timedelta(days=7)
LAST_SEEN_RESOLUTION = timedelta(minutes=5)  # don't write to the DB on every HLS segment

# RFC 9106 "low memory" profile: Argon2id, t=3, m=64 MiB, p=4.
_hasher = PasswordHasher()
# Verified when the email is unknown, so both paths cost one Argon2 run (AUTH-05).
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(32))
# Argon2 is CPU+memory heavy: run it in worker threads (never on the event loop, which also
# serves media auth for every HLS segment) and cap concurrency so N x 64 MiB stays bounded.
_HASH_SLOTS = threading.BoundedSemaphore(4)


def _hash_sync(password: str) -> str:
    with _HASH_SLOTS:
        return _hasher.hash(password)


def _verify_sync(password_hash: str | None, password: str) -> bool:
    with _HASH_SLOTS:
        try:
            verified = _hasher.verify(password_hash or _DUMMY_HASH, password)
        except (VerificationError, InvalidHashError):
            return False
    return verified and password_hash is not None


async def hash_password(password: str) -> str:
    return await anyio.to_thread.run_sync(_hash_sync, password)


async def verify_password(password_hash: str | None, password: str) -> bool:
    """Constant-work check: always runs Argon2, even when there is no user."""
    return await anyio.to_thread.run_sync(_verify_sync, password_hash, password)


def password_needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


def new_session_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=int(SESSION_TTL.total_seconds()),
        path="/",
        secure=True,
        httponly=True,
        samesite="lax",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/", secure=True, httponly=True, samesite="lax")


@dataclass(frozen=True)
class CurrentSession:
    user: User
    session_id: uuid.UUID


async def load_session(token: str | None) -> CurrentSession | None:
    """Resolve a session token to its user. Uses its own short DB session, so the request's
    session stays free for the service's transaction."""
    if not token or len(token) > 128:
        return None
    now = datetime.now(UTC)
    async with get_sessionmaker()() as db, db.begin():
        row = (
            await db.execute(
                select(Session, User)
                .join(User, User.id == Session.user_id)
                .where(Session.token_hash == token_hash(token))
            )
        ).first()
        if row is None:
            return None
        session, user = row
        # Ban is checked on every request: closes the "login while being banned" race (AUTH-16).
        if (
            user.is_banned
            or session.expires_at <= now
            or session.last_seen_at + SESSION_IDLE_TIMEOUT <= now
        ):
            return None
        if now - session.last_seen_at >= LAST_SEEN_RESOLUTION:
            await db.execute(
                update(Session).where(Session.id == session.id).values(last_seen_at=now)
            )
    # Detached but fully loaded (channel is eager-joined): use its columns, don't lazy-load.
    return CurrentSession(user=user, session_id=session.id)


async def optional_session(request: Request) -> CurrentSession | None:
    # Only from the cookie, never from the URL or body (AUTH-10).
    return await load_session(request.cookies.get(SESSION_COOKIE))


async def require_session(
    current: Annotated[CurrentSession | None, Depends(optional_session)],
) -> CurrentSession:
    if current is None:
        raise Unauthorized()
    return current


async def optional_user(
    current: Annotated[CurrentSession | None, Depends(optional_session)],
) -> User | None:
    return current.user if current else None


async def require_user(current: Annotated[CurrentSession, Depends(require_session)]) -> User:
    return current.user


OptionalUser = Annotated[User | None, Depends(optional_user)]
CurrentUser = Annotated[User, Depends(require_user)]
