"""Keyset (cursor) pagination: `?cursor=…&limit=…` (architecture.md §5).

The cursor is an opaque base64 of "<iso timestamp>|<uuid>", i.e. the sort key of the last
item. It is validated strictly: a malformed cursor is a 422, never a SQL error.
"""

import base64
import binascii
import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Query
from pydantic import BaseModel

from app.core.errors import AppError

MAX_LIMIT = 50


class Page[T](BaseModel):
    items: list[T]
    next_cursor: str | None


class BadCursor(AppError):
    status_code = 422
    code = "bad_cursor"
    message = "Invalid cursor"


def encode(at: datetime, item_id: uuid.UUID) -> str:
    return base64.urlsafe_b64encode(f"{at.isoformat()}|{item_id}".encode()).decode()


def decode(cursor: str | None) -> tuple[datetime, uuid.UUID] | None:
    if not cursor:
        return None
    try:
        at, item_id = base64.urlsafe_b64decode(cursor.encode()).decode().split("|")
        moment = datetime.fromisoformat(at)
        if moment.tzinfo is None:
            raise ValueError("naive timestamp")
        # Normalise to UTC: extreme offsets (0001-01-01+14:00) overflow here, not in the DB.
        return moment.astimezone(UTC), uuid.UUID(item_id)
    except (ValueError, OverflowError, UnicodeDecodeError, binascii.Error):
        raise BadCursor() from None


Cursor = Annotated[
    str | None, Query(max_length=200, description="`next_cursor` of the previous page")
]
Limit = Annotated[int, Query(ge=1, le=MAX_LIMIT)]
