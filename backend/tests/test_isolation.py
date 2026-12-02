"""AC: DEP-08 — api and worker use different, least-privilege DB roles and storage keys."""

import os
import urllib.error
import urllib.request
import uuid
from typing import Any

import boto3
import pytest
from botocore.config import Config
from botocore.exceptions import ClientError
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.ext.asyncio import create_async_engine


def _s3(key_id: str, secret: str) -> Any:
    return boto3.client(
        "s3",
        endpoint_url="http://garage:3900",
        region_name="garage",
        aws_access_key_id=key_id,
        aws_secret_access_key=secret,
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
    )


@pytest.mark.anyio
@pytest.mark.parametrize("env_var", ["OWNER_DATABASE_URL", "DATABASE_URL", "WORKER_DATABASE_URL"])
async def test_app_roles_are_not_superusers(env_var: str) -> None:
    engine = create_async_engine(os.environ[env_var])
    try:
        async with engine.connect() as conn:
            is_super = await conn.scalar(
                text("SELECT rolsuper FROM pg_roles WHERE rolname = current_user")
            )
    finally:
        await engine.dispose()
    assert is_super is False


@pytest.mark.anyio
@pytest.mark.parametrize("env_var", ["DATABASE_URL", "WORKER_DATABASE_URL"])
async def test_app_roles_cannot_run_ddl(env_var: str) -> None:
    engine = create_async_engine(os.environ[env_var])
    try:
        async with engine.connect() as conn:
            with pytest.raises(ProgrammingError, match="permission denied"):
                await conn.execute(text("CREATE TABLE ddl_probe (id int)"))
    finally:
        await engine.dispose()


def test_api_key_cannot_write_or_delete_media() -> None:
    api = _s3(os.environ["S3_ACCESS_KEY_ID"], os.environ["S3_SECRET_ACCESS_KEY"])
    with pytest.raises(ClientError, match="AccessDenied"):
        api.put_object(Bucket="media", Key=f"probe/{uuid.uuid4()}", Body=b"x")
    with pytest.raises(ClientError, match="AccessDenied"):
        api.delete_object(Bucket="media", Key="probe/anything")


def test_worker_key_writes_media_and_cannot_change_bucket_settings() -> None:
    worker = _s3(os.environ["S3_WORKER_KEY_ID"], os.environ["S3_WORKER_SECRET"])
    key = f"probe/{uuid.uuid4()}"
    worker.put_object(Bucket="media", Key=key, Body=b"x")
    worker.delete_object(Bucket="media", Key=key)
    with pytest.raises(ClientError, match="AccessDenied"):
        worker.get_bucket_lifecycle_configuration(Bucket="raw")


def test_buckets_are_not_readable_anonymously() -> None:
    # AC: MED-07
    with pytest.raises(urllib.error.HTTPError) as exc:
        urllib.request.urlopen("http://garage:3900/media/", timeout=5)
    assert exc.value.code == 403


WORKER_DENIED = [
    "INSERT INTO sessions (id, user_id, token_hash, expires_at, last_seen_at) "
    "VALUES (gen_random_uuid(), gen_random_uuid(), decode('00', 'hex'), now(), now())",
    "UPDATE users SET role = 'admin'",
    "SELECT password_hash FROM users",
    "UPDATE channels SET title = 'x'",
    "UPDATE sessions SET expires_at = now()",
]


@pytest.mark.anyio
@pytest.mark.parametrize("statement", WORKER_DENIED)
async def test_worker_role_cannot_touch_auth_data(statement: str) -> None:
    # AC: DEP-08 — an RCE in the worker must not be able to mint sessions or change roles
    engine = create_async_engine(os.environ["WORKER_DATABASE_URL"])
    try:
        async with engine.connect() as conn:
            with pytest.raises(ProgrammingError, match="permission denied"):
                await conn.execute(text(statement))
    finally:
        await engine.dispose()


@pytest.mark.anyio
async def test_worker_role_has_its_granted_rights() -> None:
    # AC: DEP-08 — exactly the grants from docs/database.md
    engine = create_async_engine(os.environ["WORKER_DATABASE_URL"])
    try:
        async with engine.begin() as conn:
            await conn.execute(text("UPDATE channels SET avatar_key = avatar_key WHERE false"))
            await conn.execute(
                text("DELETE FROM sessions WHERE expires_at < now() - interval '1 year'")
            )
    finally:
        await engine.dispose()
