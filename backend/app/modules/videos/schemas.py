"""Video request/response schemas. Inputs carry only owner-editable fields (invariant 4)."""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator

from app.modules.auth.schemas import ChannelBrief
from app.modules.videos.models import ModerationState, VideoStatus, VideoVisibility

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Description = Annotated[str, StringConstraints(max_length=5000)]


class VideoCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Title
    description: Description = ""
    visibility: VideoVisibility = VideoVisibility.public


class VideoUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Title | None = None
    description: Description | None = None
    visibility: VideoVisibility | None = None

    @model_validator(mode="after")
    def _not_empty(self) -> "VideoUpdateIn":
        if not self.model_fields_set:
            raise ValueError("nothing to update")
        for field in self.model_fields_set:
            if getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


class NoBody(BaseModel):
    """Endpoints that take no input reject any fields (e.g. a client-chosen key, UPL-06)."""

    model_config = ConfigDict(extra="forbid")


class UploadTicket(BaseModel):
    """Presigned POST: send a multipart form with `fields` + `Content-Type` + `file` to `url`."""

    url: str
    fields: dict[str, str]
    max_bytes: int
    expires_in_s: int


class VideoOut(BaseModel):
    id: uuid.UUID
    title: str
    description: str
    visibility: VideoVisibility
    status: VideoStatus
    failure_reason: str | None = None
    moderation_state: ModerationState | None = None  # owner and staff only
    is_short: bool = False  # vertical and at most 3 minutes
    duration_s: int | None
    width: int | None
    height: int | None
    views_count: int
    likes_count: int
    dislikes_count: int | None = None  # owner only: hidden from viewers like on YouTube (SOC-10)
    comments_count: int
    published_at: datetime | None
    created_at: datetime
    channel: ChannelBrief
    channel_subscribers: int
    hls_url: str | None
    thumbnail_url: str | None
    can_edit: bool
    viewer_reaction: Literal["like", "dislike"] | None = None
    viewer_subscribed: bool = False


class VideoCreatedOut(BaseModel):
    video: VideoOut
    upload: UploadTicket


class AccessEntryOut(BaseModel):
    channel: ChannelBrief
