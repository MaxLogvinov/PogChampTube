"""delete_media: remove a deleted video's objects (VID-09)."""

from __future__ import annotations

import logging
from typing import Any

import anyio.to_thread
from botocore.exceptions import ClientError

from app.core import storage

logger = logging.getLogger(__name__)


async def run(payload: dict[str, Any]) -> None:
    prefix = str(payload["prefix"])
    if not prefix.startswith("v/") or not prefix.endswith("/") or ".." in prefix:
        raise ValueError(f"refusing to delete unexpected prefix {prefix!r}")
    deleted = await anyio.to_thread.run_sync(storage.delete_media_prefix, prefix)
    raw_key = payload.get("raw_key")
    if raw_key:
        try:
            await anyio.to_thread.run_sync(storage.delete_raw, str(raw_key))
        except ClientError:
            logger.info("raw object %s already gone", raw_key)
    logger.info("deleted %s media objects under %s", deleted, prefix)
