"""Video lifecycle: create (+ presigned upload), complete, read, edit, delete, allowlist.

State machine (docs/database.md): uploading → queued → processing → ready | failed.
Transitions are conditional UPDATEs (`WHERE status = :from`), so races resolve in the DB.
"""

import uuid
from datetime import timedelta

from fastapi.concurrency import run_in_threadpool
from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import policies, storage
from app.core.config import get_settings
from app.core.errors import AppError, Conflict, NotFound
from app.modules.moderation import audit
from app.modules.moderation.models import ModerationAction, Report, ReportStatus
from app.modules.reactions.models import VideoReaction
from app.modules.subscriptions.models import Subscription
from app.modules.users.models import Channel, User
from app.modules.videos.models import Video, VideoAccess, VideoStatus
from app.modules.videos.presenters import channel_brief
from app.modules.videos.schemas import (
    AccessEntryOut,
    UploadTicket,
    VideoCreatedOut,
    VideoCreateIn,
    VideoOut,
    VideoUpdateIn,
)
from app.worker.jobs import enqueue
from app.worker.models import JobType

MAX_ALLOWLIST = 50


class InvalidState(Conflict):
    code = "invalid_state"
    message = "The video is not in a state that allows this action"


class UploadMissing(Conflict):
    code = "upload_missing"
    message = "The file has not been uploaded yet"


class UploadTooLarge(AppError):
    status_code = 413
    code = "upload_too_large"
    message = "The uploaded file is too large"


class TooManyUploads(AppError):
    status_code = 429
    code = "too_many_uploads"
    message = "Too many unfinished uploads. Finish or delete some first."


class TooManyInFlight(AppError):
    status_code = 429
    code = "too_many_in_flight"
    message = "Too many videos are being processed. Wait until they are ready."


class AllowlistFull(Conflict):
    code = "allowlist_full"
    message = f"A video can be shared with at most {MAX_ALLOWLIST} channels"


class CannotShareWithSelf(AppError):
    status_code = 422
    code = "cannot_share_with_self"
    message = "You already have access to your own video"


class ChannelNotFound(NotFound):
    code = "channel_not_found"
    message = "Channel not found"


# --- helpers ---


async def _lock_channel(db: AsyncSession, channel_id: uuid.UUID) -> None:
    """Serialise per-user limit checks: parallel requests cannot all pass the same count."""
    await db.execute(select(Channel.id).where(Channel.id == channel_id).with_for_update())


async def load(db: AsyncSession, video_id: uuid.UUID) -> Video | None:
    return await db.get(Video, video_id, populate_existing=True)


async def _is_allowed(db: AsyncSession, actor: User | None, video: Video) -> bool:
    if actor is None:
        return False
    found = await db.scalar(
        select(VideoAccess.user_id).where(
            VideoAccess.video_id == video.id, VideoAccess.user_id == actor.id
        )
    )
    return found is not None


async def _has_open_report(db: AsyncSession, video: Video) -> bool:
    found = await db.scalar(
        select(Report.id)
        .where(Report.video_id == video.id, Report.status == ReportStatus.open)
        .limit(1)
    )
    return found is not None


def _to_out(
    video: Video,
    actor: User | None,
    *,
    can_play: bool,
    reaction: int | None = None,
    subscribed: bool = False,
) -> VideoOut:
    private_details = policies.can_see_private_details(actor, video)
    return VideoOut(
        id=video.id,
        title=video.title,
        description=video.description,
        visibility=video.visibility,
        status=video.status,
        failure_reason=video.failure_reason if private_details else None,
        moderation_state=video.moderation_state if private_details else None,
        duration_s=video.duration_s,
        width=video.width,
        height=video.height,
        views_count=video.views_count,
        likes_count=video.likes_count,
        dislikes_count=video.dislikes_count if policies.is_owner(actor, video) else None,
        comments_count=video.comments_count,
        published_at=video.published_at,
        created_at=video.created_at,
        channel=channel_brief(video.channel),
        channel_subscribers=video.channel.subscribers_count,
        hls_url=storage.media_url(f"{video.hls_prefix}master.m3u8")
        if can_play and video.hls_prefix
        else None,
        thumbnail_url=storage.media_url(video.thumbnail_key) if can_play else None,
        can_edit=policies.can_edit_video(actor, video),
        viewer_reaction={1: "like", -1: "dislike"}.get(reaction or 0),
        viewer_subscribed=subscribed,
    )


async def _load_owned(db: AsyncSession, actor: User, video_id: uuid.UUID) -> Video:
    """The video if `actor` may edit it; otherwise 404 — never reveal it exists (VID-12)."""
    video = await load(db, video_id)
    if video is None or not policies.can_edit_video(actor, video):
        raise NotFound()
    return video


# --- use cases ---


async def create_video(db: AsyncSession, actor: User, data: VideoCreateIn) -> VideoCreatedOut:
    s = get_settings()
    async with db.begin():
        await _lock_channel(db, actor.id)
        pending = await db.scalar(
            select(func.count())
            .select_from(Video)
            .where(
                Video.channel_id == actor.id,
                Video.status == VideoStatus.uploading,
                Video.created_at > func.now() - timedelta(hours=24),
            )
        )
        if (pending or 0) >= s.max_pending_uploads:
            raise TooManyUploads()
        video = Video(
            channel_id=actor.id,
            title=data.title,
            description=data.description,
            visibility=data.visibility,
            raw_key=uuid.uuid4().hex,  # server-generated, never from the client (invariant 6)
        )
        db.add(video)
        await db.flush()
        await db.refresh(video, ["channel", "created_at", "updated_at"])
        out = _to_out(video, actor, can_play=False)
    post = storage.presign_upload(
        video.raw_key or "",
        max_bytes=s.max_upload_bytes,
        content_type_prefix="video/",
        expires_s=s.upload_policy_ttl_s,
    )
    ticket = UploadTicket(
        url=post.url,
        fields=post.fields,
        max_bytes=s.max_upload_bytes,
        expires_in_s=s.upload_policy_ttl_s,
    )
    return VideoCreatedOut(video=out, upload=ticket)


async def complete_upload(db: AsyncSession, actor: User, video_id: uuid.UUID) -> VideoOut:
    async with db.begin():
        video = await _load_owned(db, actor, video_id)
        if video.status != VideoStatus.uploading or not video.raw_key:
            raise InvalidState()
        raw_key = video.raw_key
    # The key comes from the DB, never from the request (UPL-06). HEAD is a network call.
    size = await run_in_threadpool(storage.raw_object_size, raw_key)
    if size is None:
        raise UploadMissing()
    if size > get_settings().max_upload_bytes:
        raise UploadTooLarge()

    async with db.begin():
        await _lock_channel(db, actor.id)
        in_flight = await db.scalar(
            select(func.count())
            .select_from(Video)
            .where(
                Video.channel_id == actor.id,
                Video.status.in_([VideoStatus.queued, VideoStatus.processing]),
            )
        )
        if (in_flight or 0) >= get_settings().max_in_flight:
            raise TooManyInFlight()
        # Conditional transition: of two concurrent calls exactly one wins (UPL-08).
        moved = await db.scalar(
            update(Video)
            .where(Video.id == video_id, Video.status == VideoStatus.uploading)
            .values(status=VideoStatus.queued, updated_at=func.now())
            .returning(Video.id)
            .execution_options(synchronize_session=False)
        )
        if moved is None:
            raise InvalidState()
        # Same transaction as the status change (invariant 7, VID-02).
        enqueue(db, JobType.transcode_video, {"video_id": str(video_id)})
    async with db.begin():
        video = await _load_owned(db, actor, video_id)
        await db.refresh(video)
        return _to_out(video, actor, can_play=False)


async def access(db: AsyncSession, actor: User | None, video: Video) -> tuple[bool, bool]:
    """(can_view, can_play) for `actor` — the single entry point other modules use."""
    is_allowed = await _is_allowed(db, actor, video)
    has_report = await _has_open_report(db, video)
    kwargs = {"is_allowed": is_allowed, "has_open_report": has_report}
    return (
        policies.can_view_video(actor, video, **kwargs),
        policies.can_play_video(actor, video, **kwargs),
    )


async def require_visible(db: AsyncSession, actor: User | None, video_id: uuid.UUID) -> Video:
    """The video if `actor` may see it, else 404 (VIS-02, VIS-04). Call inside a transaction."""
    video = await load(db, video_id)
    if video is None or not (await access(db, actor, video))[0]:
        raise NotFound()
    return video


async def get_video(db: AsyncSession, actor: User | None, video_id: uuid.UUID) -> VideoOut:
    async with db.begin():
        video = await load(db, video_id)
        if video is None:
            raise NotFound()
        can_view, can_play = await access(db, actor, video)
        if not can_view:
            raise NotFound()
        if actor is not None and policies.staff_view_is_audited(actor, video):
            # Staff opened someone's private or hidden video: leave a trace (MOD-08).
            audit.record(db, actor, ModerationAction.view_video, "video", video.id)
        reaction, subscribed = None, False
        if actor is not None:
            reaction = await db.scalar(
                select(VideoReaction.value).where(
                    VideoReaction.user_id == actor.id, VideoReaction.video_id == video.id
                )
            )
            subscribed = (
                await db.scalar(
                    select(Subscription.channel_id).where(
                        Subscription.subscriber_id == actor.id,
                        Subscription.channel_id == video.channel_id,
                    )
                )
                is not None
            )
        return _to_out(video, actor, can_play=can_play, reaction=reaction, subscribed=subscribed)


async def update_video(
    db: AsyncSession, actor: User, video_id: uuid.UUID, data: VideoUpdateIn
) -> VideoOut:
    async with db.begin():
        video = await _load_owned(db, actor, video_id)
        for field in data.model_fields_set:  # only the three whitelisted fields exist here
            setattr(video, field, getattr(data, field))
        await db.flush()
        can_play = policies.can_play_video(actor, video, is_allowed=False, has_open_report=False)
        return _to_out(video, actor, can_play=can_play)


async def delete_video(db: AsyncSession, actor: User, video_id: uuid.UUID) -> None:
    async with db.begin():
        video = await _load_owned(db, actor, video_id)
        payload = {"prefix": f"v/{video.id}/", "raw_key": video.raw_key}
        await db.delete(video)  # cascades: allowlist (and reactions/comments later)
        # Media cleanup in the same transaction (VID-09). If the worker is transcoding this
        # video right now, its final conditional UPDATE matches 0 rows and it cleans up too.
        enqueue(db, JobType.delete_media, payload)


# --- private video allowlist (VID-08) ---


async def list_access(db: AsyncSession, actor: User, video_id: uuid.UUID) -> list[AccessEntryOut]:
    async with db.begin():
        await _load_owned(db, actor, video_id)
        channels = (
            await db.scalars(
                select(Channel)
                .join(VideoAccess, VideoAccess.user_id == Channel.id)
                .where(VideoAccess.video_id == video_id)
                .order_by(Channel.handle)
            )
        ).all()
        return [AccessEntryOut(channel=channel_brief(c)) for c in channels]


async def grant_access(
    db: AsyncSession, actor: User, video_id: uuid.UUID, handle: str
) -> AccessEntryOut:
    async with db.begin():
        await _load_owned(db, actor, video_id)
        channel = await db.scalar(select(Channel).where(Channel.handle == handle.lower()))
        if channel is None:
            raise ChannelNotFound()
        if channel.id == actor.id:
            raise CannotShareWithSelf()
        already = await db.scalar(
            select(VideoAccess.user_id).where(
                VideoAccess.video_id == video_id, VideoAccess.user_id == channel.id
            )
        )
        if already is not None:  # idempotent, even when the list is full
            return AccessEntryOut(channel=channel_brief(channel))
        # Lock the video row: concurrent grants cannot push the list past the limit.
        await db.execute(select(Video.id).where(Video.id == video_id).with_for_update())
        count = await db.scalar(
            select(func.count()).select_from(VideoAccess).where(VideoAccess.video_id == video_id)
        )
        if (count or 0) >= MAX_ALLOWLIST:
            raise AllowlistFull()
        await db.execute(
            insert(VideoAccess)
            .values(video_id=video_id, user_id=channel.id)
            .on_conflict_do_nothing()
        )
        return AccessEntryOut(channel=channel_brief(channel))


async def revoke_access(db: AsyncSession, actor: User, video_id: uuid.UUID, handle: str) -> None:
    async with db.begin():
        await _load_owned(db, actor, video_id)
        channel_id = await db.scalar(select(Channel.id).where(Channel.handle == handle.lower()))
        if channel_id is not None:
            await db.execute(
                delete(VideoAccess).where(
                    VideoAccess.video_id == video_id, VideoAccess.user_id == channel_id
                )
            )
