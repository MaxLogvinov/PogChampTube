"""HTTP layer for reports, moderation and administration."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Response, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.errors import responses
from app.core.pagination import Cursor, Limit, Page
from app.core.security import CurrentUser
from app.modules.moderation import service
from app.modules.moderation.service import (
    ActionIn,
    AuditOut,
    QueueItem,
    ReportIn,
    RoleIn,
    UserOut,
)
from app.modules.users.models import HANDLE_PATTERN_ANY_CASE
from app.modules.videos.presenters import VideoCard

router = APIRouter(prefix="/api/v1", tags=["moderation"])
Db = Annotated[AsyncSession, Depends(get_db)]
VideoId = Annotated[uuid.UUID, Path()]
Handle = Annotated[str, Path(pattern=HANDLE_PATTERN_ANY_CASE)]


class RejectedOut(BaseModel):
    rejected_reports: int


@router.post(
    "/videos/{video_id}/reports",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Report a video",
    description="One open report per user per video (409 `already_reported`). 404 if the "
    "caller cannot see the video.",
    responses=responses(401, 403, 404, 409, 422),
)
async def report_video(video_id: VideoId, data: ReportIn, user: CurrentUser, db: Db) -> Response:
    await service.report_video(db, user, video_id, data)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/moderation/queue",
    summary="Videos with open reports (moderators and admins)",
    response_model=list[QueueItem],
    responses=responses(401, 403),
)
async def queue(user: CurrentUser, db: Db) -> list[QueueItem]:
    return await service.queue(db, user)


@router.get(
    "/moderation/hidden",
    summary="Videos hidden by moderation (moderators and admins)",
    response_model=list[VideoCard],
    responses=responses(401, 403),
)
async def hidden(user: CurrentUser, db: Db) -> list[VideoCard]:
    return await service.hidden_videos(db, user)


@router.post(
    "/moderation/videos/{video_id}/hide",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Hide a video and resolve its open reports",
    description="The video disappears from every list and its media stops being served at "
    "once, also to its owner. Audited.",
    responses=responses(401, 403, 404, 422),
)
async def hide(video_id: VideoId, data: ActionIn, user: CurrentUser, db: Db) -> Response:
    await service.hide_video(db, user, video_id, data.reason)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/moderation/videos/{video_id}/restore",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Restore a hidden video",
    responses=responses(401, 403, 404, 422),
)
async def restore(video_id: VideoId, data: ActionIn, user: CurrentUser, db: Db) -> Response:
    await service.restore_video(db, user, video_id, data.reason)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/moderation/videos/{video_id}/reject-reports",
    summary="Reject the open reports of a video",
    response_model=RejectedOut,
    responses=responses(401, 403, 404, 422),
)
async def reject(video_id: VideoId, data: ActionIn, user: CurrentUser, db: Db) -> RejectedOut:
    return RejectedOut(
        rejected_reports=await service.reject_reports(db, user, video_id, data.reason)
    )


@router.get(
    "/moderation/users/{handle}",
    summary="An account as moderators see it (role, ban state; never the email)",
    response_model=UserOut,
    responses=responses(401, 403, 404),
)
async def get_user(handle: Handle, user: CurrentUser, db: Db) -> UserOut:
    return await service.get_user(db, user, handle)


@router.post(
    "/moderation/users/{handle}/ban",
    summary="Ban an account and end all its sessions",
    description="Moderators ban users; admins also ban moderators. Admins cannot be banned, "
    "nobody can ban themselves (403).",
    response_model=UserOut,
    responses=responses(401, 403, 404, 422),
)
async def ban(handle: Handle, data: ActionIn, user: CurrentUser, db: Db) -> UserOut:
    return await service.set_banned(db, user, handle, True, data.reason)


@router.post(
    "/moderation/users/{handle}/unban",
    summary="Lift a ban",
    response_model=UserOut,
    responses=responses(401, 403, 404, 422),
)
async def unban(handle: Handle, data: ActionIn, user: CurrentUser, db: Db) -> UserOut:
    return await service.set_banned(db, user, handle, False, data.reason)


@router.put(
    "/admin/users/{handle}/role",
    summary="Make an account a moderator or a regular user (admins only)",
    description="The admin role cannot be granted through the API; an admin cannot change "
    "their own role. Ends the account's sessions. Audited.",
    response_model=UserOut,
    responses=responses(401, 403, 404, 422),
)
async def set_role(handle: Handle, data: RoleIn, user: CurrentUser, db: Db) -> UserOut:
    return await service.set_role(db, user, handle, data)


@router.get(
    "/admin/audit",
    summary="Moderation audit log, newest first (admins only)",
    response_model=Page[AuditOut],
    responses=responses(401, 403, 422),
)
async def audit_log(
    user: CurrentUser, db: Db, cursor: Cursor = None, limit: Limit = 50
) -> Page[AuditOut]:
    return await service.audit_log(db, user, cursor, limit)
