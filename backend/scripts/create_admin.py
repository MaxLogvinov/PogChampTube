"""Create the first admin from ADMIN_EMAIL / ADMIN_PASSWORD (ADM-01). Idempotent.

Runs as the one-shot compose service `bootstrap-admin` on every deploy:
- no such account → create it with role admin and a channel @admin (or @admin_<hex>);
- the account exists → leave it alone (the password is never reset by a re-deploy).
The admin role exists only here: the API can never grant it (ADM-02).
"""

from __future__ import annotations

import asyncio
import logging
import os
import secrets
import sys

from sqlalchemy import select

from app.core.db import get_engine, get_sessionmaker
from app.core.security import hash_password
from app.modules.users.models import Channel, User, UserRole

log = logging.getLogger("bootstrap-admin")


async def main() -> int:
    email = os.environ.get("ADMIN_EMAIL", "").strip().lower()  # as login normalises it
    password = os.environ.get("ADMIN_PASSWORD", "")
    if not email or len(password) < 12:
        log.error("ADMIN_EMAIL and ADMIN_PASSWORD (>= 12 chars) must be set")
        return 1
    try:
        return await _create(email, password)
    finally:
        await get_engine().dispose()


async def _create(email: str, password: str) -> int:
    async with get_sessionmaker()() as db, db.begin():
        role = await db.scalar(select(User.role).where(User.email == email))
        if role == UserRole.admin:
            log.info("admin %s already exists; nothing to do", email)
            return 0
        if role is not None:  # someone registered this address: never promote it silently
            log.error("%s is a regular account, not an admin; set another ADMIN_EMAIL", email)
            return 1
        handle = "admin"
        if await db.scalar(select(Channel.id).where(Channel.handle == handle)):
            handle = f"admin_{secrets.token_hex(3)}"
        user = User(email=email, password_hash=await hash_password(password), role=UserRole.admin)
        user.channel = Channel(handle=handle, title="Администратор")
        db.add(user)
    log.info("admin %s created with channel @%s", email, handle)
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    sys.exit(asyncio.run(main()))
