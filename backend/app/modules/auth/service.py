"""Registration, login, logout. Owns the transactions; no HTTP here."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, case, delete, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, Conflict, Forbidden
from app.core.security import (
    SESSION_TTL,
    hash_password,
    new_session_token,
    password_needs_rehash,
    token_hash,
    verify_password,
)
from app.modules.auth.models import Session
from app.modules.auth.schemas import ChannelBrief, MeOut, RegisterIn
from app.modules.users.models import Channel, User

LOCKOUT_THRESHOLD = 10  # consecutive failures (AUTH-07)
LOCKOUT_DURATION = timedelta(minutes=15)
USER_AGENT_MAX = 512


class InvalidCredentials(AppError):
    status_code = 401
    code = "invalid_credentials"
    message = "Invalid email or password"


class RegistrationFailed(Conflict):
    # Deliberately vague: does not say "email is taken" (AUTH-06).
    code = "registration_failed"
    message = "Registration failed. If you already have an account, sign in."


class HandleTaken(Conflict):
    code = "handle_taken"
    message = "This handle is already taken"


class AccountBanned(Forbidden):
    code = "account_banned"
    message = "This account is banned"


@dataclass(frozen=True)
class ClientInfo:
    ip: str | None
    user_agent: str | None


def to_me(user: User) -> MeOut:
    ch = user.channel
    return MeOut(
        id=user.id,
        email=user.email,
        role=user.role,
        channel=ChannelBrief(id=ch.id, handle=ch.handle, title=ch.title, avatar_url=None),
    )


async def _create_session(db: AsyncSession, user_id: uuid.UUID, client: ClientInfo) -> str:
    token = new_session_token()
    now = datetime.now(UTC)
    db.add(
        Session(
            user_id=user_id,
            token_hash=token_hash(token),
            expires_at=now + SESSION_TTL,
            last_seen_at=now,
            ip=client.ip,
            user_agent=(client.user_agent or "")[:USER_AGENT_MAX] or None,
        )
    )
    return token


def _violated_constraint(exc: IntegrityError) -> str | None:
    # Only the structured constraint name: the message text contains user input (the email).
    cause = getattr(exc.orig, "__cause__", None)
    name = getattr(cause, "constraint_name", None)
    return str(name) if name else None


async def register(db: AsyncSession, data: RegisterIn, client: ClientInfo) -> tuple[User, str]:
    password_hash = await hash_password(data.password)  # before the transaction: Argon2 is slow
    async with db.begin():
        if await db.scalar(select(Channel.id).where(Channel.handle == data.handle)):
            raise HandleTaken()
        user = User(email=data.email, password_hash=password_hash)
        user.channel = Channel(handle=data.handle, title=data.channel_title)
        db.add(user)
        try:
            await db.flush()
        except IntegrityError as exc:
            constraint = _violated_constraint(exc)
            if constraint == "uq_channels_handle":
                raise HandleTaken() from None
            if constraint == "uq_users_email":
                raise RegistrationFailed() from None
            raise  # anything else is a bug: let it surface as a 500
        token = await _create_session(db, user.id, client)
    return user, token


async def login(
    db: AsyncSession, email: str, password: str, client: ClientInfo
) -> tuple[User, str]:
    # 1. Atomically reserve an attempt *before* the slow password check, so parallel guesses
    #    cannot exceed the threshold (AUTH-07). A locked account matches no row.
    now = func.now()
    lock_expired = and_(User.login_locked_until.is_not(None), User.login_locked_until <= now)
    attempts = case((lock_expired, 1), else_=User.failed_login_count + 1)
    async with db.begin():
        row = (
            await db.execute(
                update(User)
                .where(
                    User.email == email,
                    or_(User.login_locked_until.is_(None), User.login_locked_until <= now),
                )
                .values(
                    failed_login_count=attempts,
                    login_locked_until=case(
                        (attempts >= LOCKOUT_THRESHOLD, now + LOCKOUT_DURATION), else_=None
                    ),
                )
                .returning(User.id, User.password_hash, User.is_banned)
                .execution_options(synchronize_session=False)
            )
        ).first()

    # 2. Always one Argon2 run: unknown, locked and wrong-password look the same (AUTH-05).
    if not await verify_password(row.password_hash if row else None, password) or row is None:
        raise InvalidCredentials()
    if row.is_banned:
        raise AccountBanned()  # only revealed to someone who knows the password (AUTH-14)

    values: dict[str, object] = {"failed_login_count": 0, "login_locked_until": None}
    if password_needs_rehash(row.password_hash):  # outside the transaction: Argon2 is slow
        values["password_hash"] = await hash_password(password)
    async with db.begin():
        await db.execute(
            update(User)
            .where(User.id == row.id)
            .values(**values)
            .execution_options(synchronize_session=False)
        )
        token = await _create_session(db, row.id, client)  # always a new session (AUTH-10)
        user = await db.get_one(User, row.id, populate_existing=True)
    return user, token


async def logout(db: AsyncSession, session_id: uuid.UUID) -> None:
    async with db.begin():
        await db.execute(delete(Session).where(Session.id == session_id))
