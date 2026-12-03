"""Reports, the moderation queue, hiding videos, bans, roles and the audit log (MOD-*, ADM-*).

Every action writes its audit entry in the same transaction (MOD-07). Role-gated endpoints
answer 403 to non-staff: the queue itself is not a secret object (ADR-0011).
"""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import status
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import and_, delete, func, or_, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core import pagination, policies
from app.core.errors import AppError, Conflict, Forbidden, NotFound
from app.modules.auth.models import Session
from app.modules.auth.schemas import ChannelBrief
from app.modules.moderation import audit
from app.modules.moderation.models import (
    AuditEntry,
    ModerationAction,
    Report,
    ReportReason,
    ReportStatus,
)
from app.modules.users.models import Channel, User, UserRole
from app.modules.videos import service as videos
from app.modules.videos.models import ModerationState, Video
from app.modules.videos.presenters import VideoCard, channel_brief, video_card

Reason = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)]
QUEUE_LIMIT = 100


class ReportIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: ReportReason
    details: Reason = ""


class ActionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Reason = ""


class RoleIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: UserRole
    reason: Reason = ""


class QueueItem(BaseModel):
    video: VideoCard
    moderation_state: ModerationState
    open_reports: int
    reasons: dict[ReportReason, int]
    latest_details: list[str]
    last_reported_at: datetime


class UserOut(BaseModel):
    """What staff see about an account. Never the email (AUTH-17)."""

    channel: ChannelBrief
    role: UserRole
    is_banned: bool
    can_ban: bool
    can_change_role: bool


class AuditOut(BaseModel):
    id: uuid.UUID
    action: ModerationAction
    actor: ChannelBrief | None
    target_type: str
    target_id: uuid.UUID
    target_channel: ChannelBrief | None  # for actions on a user
    reason: str
    details: dict[str, object]
    created_at: datetime


class SelfAction(AppError):
    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    code = "self_action"
    message = "You cannot do this to your own account"


class AlreadyReported(Conflict):
    code = "already_reported"
    message = "You have already reported this video"


def _require(allowed: bool) -> None:
    if not allowed:
        raise Forbidden()


# --- reports (any signed-in user) ---


async def report_video(db: AsyncSession, actor: User, video_id: uuid.UUID, data: ReportIn) -> None:
    async with db.begin():
        await videos.require_visible(db, actor, video_id)  # VIS-04: 404 for invisible videos
        created = await db.scalar(
            insert(Report)
            .values(
                video_id=video_id, reporter_id=actor.id, reason=data.reason, details=data.details
            )
            .on_conflict_do_nothing(
                index_elements=[Report.video_id, Report.reporter_id],
                # A SQL literal, not a bound parameter: with a parameter Postgres can match
                # the partial index only in custom plans, and after 5 executions of the
                # prepared statement (generic plan) the insert failed (pentest F3). Must stay
                # identical to the index predicate (ReportStatus.open, migration 0005).
                index_where=text("status = 'open'"),
            )
            .returning(Report.id)
        )
        if created is None:
            raise AlreadyReported()  # MOD-01


# --- queue (staff) ---


async def queue(db: AsyncSession, actor: User) -> list[QueueItem]:
    """Videos with open reports, most reported first (MOD-02)."""
    _require(policies.can_moderate(actor))
    async with db.begin():
        grouped = (
            await db.execute(
                select(
                    Report.video_id,
                    func.count(),
                    func.max(Report.created_at),
                )
                .where(Report.status == ReportStatus.open)
                .group_by(Report.video_id)
                .order_by(func.count().desc(), func.max(Report.created_at).desc())
                .limit(QUEUE_LIMIT)
            )
        ).all()
        if not grouped:
            return []
        ids = [row[0] for row in grouped]
        by_reason: dict[uuid.UUID, dict[ReportReason, int]] = {}
        for vid, reason, n in await db.execute(
            select(Report.video_id, Report.reason, func.count())
            .where(Report.status == ReportStatus.open, Report.video_id.in_(ids))
            .group_by(Report.video_id, Report.reason)
        ):
            by_reason.setdefault(vid, {})[reason] = n
        # The 3 latest comments per video, cut in SQL (not every report text in memory).
        latest = (
            select(
                Report.video_id,
                Report.details,
                func.row_number()
                .over(partition_by=Report.video_id, order_by=Report.created_at.desc())
                .label("n"),
            )
            .where(
                Report.status == ReportStatus.open, Report.video_id.in_(ids), Report.details != ""
            )
            .subquery()
        )
        details: dict[uuid.UUID, list[str]] = {}
        for vid, text_ in await db.execute(
            select(latest.c.video_id, latest.c.details).where(latest.c.n <= 3).order_by(latest.c.n)
        ):
            details.setdefault(vid, []).append(text_)
        found = {v.id: v for v in (await db.scalars(select(Video).where(Video.id.in_(ids)))).all()}
        return [
            QueueItem(
                video=video_card(
                    found[vid],
                    can_play=policies.can_play_video(
                        actor, found[vid], is_allowed=False, has_open_report=True
                    ),
                ),
                moderation_state=found[vid].moderation_state,
                open_reports=count,
                reasons=by_reason.get(vid, {}),
                latest_details=details.get(vid, []),
                last_reported_at=last,
            )
            for vid, count, last in grouped
            if vid in found
        ]


async def hidden_videos(db: AsyncSession, actor: User) -> list[VideoCard]:
    _require(policies.can_moderate(actor))
    async with db.begin():
        rows = (
            await db.scalars(
                select(Video)
                .where(Video.moderation_state == ModerationState.hidden)
                .order_by(Video.updated_at.desc())
                .limit(QUEUE_LIMIT)
            )
        ).all()
        return [
            video_card(
                v,
                can_play=policies.can_play_video(actor, v, is_allowed=False, has_open_report=False),
            )
            for v in rows
        ]


async def _close_reports(
    db: AsyncSession, actor: User, video_id: uuid.UUID, status: ReportStatus
) -> int:
    closed = await db.scalars(
        update(Report)
        .where(Report.video_id == video_id, Report.status == ReportStatus.open)
        .values(status=status, resolved_by=actor.id, resolved_at=func.now())
        .returning(Report.id)
        .execution_options(synchronize_session=False)
    )
    return len(closed.all())


async def _moderatable_video(db: AsyncSession, actor: User, video_id: uuid.UUID) -> Video:
    """The video, locked, if the actor may moderate it; 404 otherwise (invariant 2)."""
    video = await db.scalar(select(Video).where(Video.id == video_id).with_for_update(of=Video))
    if video is None or not policies.can_moderate_video(
        actor, video, has_open_report=await videos.has_open_report(db, video)
    ):
        raise NotFound()
    return video


async def _set_moderation(
    db: AsyncSession, actor: User, video_id: uuid.UUID, state: ModerationState, reason: str
) -> None:
    _require(policies.can_moderate(actor))
    async with db.begin():
        video = await _moderatable_video(db, actor, video_id)
        if video.moderation_state == state:
            return  # already so: nothing to do, nothing to audit
        video.moderation_state = state  # the row is locked: no lost update
        if state == ModerationState.hidden:
            resolved = await _close_reports(db, actor, video_id, ReportStatus.resolved)  # MOD-03
            audit.record(
                db,
                actor,
                ModerationAction.hide_video,
                "video",
                video_id,
                reason=reason,
                details={"resolved_reports": resolved},
            )
        else:
            audit.record(
                db, actor, ModerationAction.restore_video, "video", video_id, reason=reason
            )


async def hide_video(db: AsyncSession, actor: User, video_id: uuid.UUID, reason: str) -> None:
    await _set_moderation(db, actor, video_id, ModerationState.hidden, reason)


async def restore_video(db: AsyncSession, actor: User, video_id: uuid.UUID, reason: str) -> None:
    await _set_moderation(db, actor, video_id, ModerationState.ok, reason)  # MOD-04


async def reject_reports(db: AsyncSession, actor: User, video_id: uuid.UUID, reason: str) -> int:
    """The reports are unfounded: close them without touching the video (MOD-05)."""
    _require(policies.can_moderate(actor))
    async with db.begin():
        await _moderatable_video(db, actor, video_id)
        rejected = await _close_reports(db, actor, video_id, ReportStatus.rejected)
        audit.record(
            db,
            actor,
            ModerationAction.reject_report,
            "video",
            video_id,
            reason=reason,
            details={"rejected_reports": rejected},
        )
        return rejected


# --- users: bans and roles ---


async def _user_by_handle(db: AsyncSession, handle: str, *, lock: bool = False) -> User:
    q = select(User).join(Channel, Channel.id == User.id).where(Channel.handle == handle.lower())
    if lock:  # a concurrent role change must not slip between the check and the update
        q = q.with_for_update(of=User)
    user = await db.scalar(q.execution_options(populate_existing=True))
    if user is None:
        raise NotFound()
    return user


def _user_out(actor: User, user: User) -> UserOut:
    return UserOut(
        channel=channel_brief(user.channel),
        role=user.role,
        is_banned=user.is_banned,
        can_ban=policies.can_ban(actor, user),
        can_change_role=policies.can_change_role(actor, user, UserRole.moderator),
    )


async def get_user(db: AsyncSession, actor: User, handle: str) -> UserOut:
    _require(policies.can_moderate(actor))
    async with db.begin():
        return _user_out(actor, await _user_by_handle(db, handle))


async def set_banned(
    db: AsyncSession, actor: User, handle: str, banned: bool, reason: str
) -> UserOut:
    _require(policies.can_moderate(actor))
    async with db.begin():
        user = await _user_by_handle(db, handle, lock=True)
        if user.id == actor.id:
            raise SelfAction()  # ADM-05
        _require(policies.can_ban(actor, user))  # MOD-06, ADM-05
        if user.is_banned == banned:
            return _user_out(actor, user)  # nothing changes, nothing to audit
        user.is_banned = banned  # the row is locked (FOR UPDATE)
        if banned:  # every session dies at once (ADM-04)
            await db.execute(delete(Session).where(Session.user_id == user.id))
        audit.record(
            db,
            actor,
            ModerationAction.ban_user if banned else ModerationAction.unban_user,
            "user",
            user.id,
            reason=reason,
        )
        return _user_out(actor, user)


async def set_role(db: AsyncSession, actor: User, handle: str, data: RoleIn) -> UserOut:
    _require(policies.is_admin(actor))  # moderators: 403 (ADM-05)
    async with db.begin():
        user = await _user_by_handle(db, handle, lock=True)
        if user.id == actor.id:
            raise SelfAction()  # ADM-05
        _require(policies.can_change_role(actor, user, data.role))  # ADM-02, ADM-05
        previous = user.role
        if previous != data.role:
            user.role = data.role  # the row is locked (FOR UPDATE)
            # New privileges (or fewer) apply from a fresh login (ADM-03).
            await db.execute(delete(Session).where(Session.user_id == user.id))
            audit.record(
                db,
                actor,
                ModerationAction.change_role,
                "user",
                user.id,
                reason=data.reason,
                details={"from": previous.value, "to": data.role.value},
            )
        return _user_out(actor, user)


# --- audit log (admin) ---


async def audit_log(
    db: AsyncSession, actor: User, cursor: str | None, limit: int
) -> pagination.Page[AuditOut]:
    _require(policies.can_view_audit_log(actor))  # MOD-07: moderators get 403
    after = pagination.decode(cursor)
    async with db.begin():
        target = aliased(Channel)
        q = (
            select(AuditEntry, Channel, target)
            .outerjoin(Channel, Channel.id == AuditEntry.actor_id)
            .outerjoin(
                target, and_(AuditEntry.target_type == "user", target.id == AuditEntry.target_id)
            )
            .order_by(AuditEntry.created_at.desc(), AuditEntry.id.desc())
        )
        if after:
            q = q.where(
                or_(
                    AuditEntry.created_at < after[0],
                    and_(AuditEntry.created_at == after[0], AuditEntry.id < after[1]),
                )
            )
        rows = (await db.execute(q.limit(limit + 1))).all()
        items = [
            AuditOut(
                id=e.id,
                action=e.action,
                actor=channel_brief(ch) if ch else None,
                target_type=e.target_type,
                target_id=e.target_id,
                target_channel=channel_brief(tc) if tc else None,
                reason=e.reason,
                details=e.details,
                created_at=e.created_at,
            )
            for e, ch, tc in rows[:limit]
        ]
        last = rows[limit - 1][0] if len(rows) > limit else None
        return pagination.Page(
            items=items, next_cursor=pagination.encode(last.created_at, last.id) if last else None
        )
