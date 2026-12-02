"""Auth request/response schemas. Inputs carry only user-editable fields (invariant 4)."""

import uuid
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints

from app.modules.users.models import HANDLE_PATTERN, UserRole

Email = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=3, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
    ),
]
# NIST SP 800-63B: length matters, composition rules don't (AUTH-02).
Password = Annotated[str, StringConstraints(min_length=8, max_length=128)]


def _normalize_handle(value: object) -> object:
    return value.strip().lower() if isinstance(value, str) else value


# Normalize first: StringConstraints checks `pattern` before applying `to_lower`.
Handle = Annotated[
    str, BeforeValidator(_normalize_handle), StringConstraints(pattern=HANDLE_PATTERN)
]
ChannelTitle = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]


class RegisterIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: Email
    password: Password
    handle: Handle = Field(description="Public channel handle, `@handle`. Lowercase a-z, 0-9, _")
    channel_title: ChannelTitle


class LoginIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=254)]
    password: Annotated[str, StringConstraints(min_length=1, max_length=128)]


class ChannelBrief(BaseModel):
    id: uuid.UUID
    handle: str
    title: str
    avatar_url: str | None


class MeOut(BaseModel):
    """The only response that contains the user's email (AUTH-17)."""

    id: uuid.UUID
    email: str
    role: UserRole
    channel: ChannelBrief
