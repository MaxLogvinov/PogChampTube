"""Every "may X do Y" decision lives here (ADR-0011, CLAUDE.md invariant 1).

Pure functions without I/O: whatever needs a query (is the viewer on the allowlist, is there
an open report) is loaded by the service and passed in. That keeps them trivially testable
against the full matrix in docs/acceptance-criteria.md (VIS-*).

Rule of thumb for callers: if a `can_view_*` check fails, raise NotFound (404), never 403 —
the response must not reveal that the object exists (invariant 2).
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import ColumnElement, and_, exists, or_, select

from app.modules.moderation.models import Report, ReportStatus
from app.modules.playlists.models import PlaylistVisibility
from app.modules.users.models import UserRole
from app.modules.videos.models import (
    ModerationState,
    Video,
    VideoAccess,
    VideoStatus,
    VideoVisibility,
)

if TYPE_CHECKING:
    from app.modules.comments.models import Comment
    from app.modules.playlists.models import Playlist
    from app.modules.users.models import User

STAFF_ROLES = frozenset({UserRole.moderator, UserRole.admin})


def is_staff(actor: User | None) -> bool:
    return actor is not None and actor.role in STAFF_ROLES


def is_owner(actor: User | None, video: Video) -> bool:
    return actor is not None and actor.id == video.channel_id  # channel id == owner's user id


def can_view_video(
    actor: User | None, video: Video, *, is_allowed: bool, has_open_report: bool
) -> bool:
    """Metadata / watch page (VIS matrix).

    - owner: always (sees status, failures and moderation marks of their own videos);
    - staff: public/unlisted in any state; private only with an open report or once hidden
      by moderation (to review and restore it) — never someone's private draft (MOD-08);
    - everyone else: ready + not hidden + (public | unlisted | allowlisted private).
    """
    if is_owner(actor, video):
        return True
    ready = video.status == VideoStatus.ready
    hidden = video.moderation_state == ModerationState.hidden
    if is_staff(actor):
        if video.visibility == VideoVisibility.private:
            return has_open_report or hidden
        return True
    if not ready or hidden:
        return False
    if video.visibility == VideoVisibility.private:
        return is_allowed
    return True


def can_play_video(
    actor: User | None, video: Video, *, is_allowed: bool, has_open_report: bool
) -> bool:
    """Media (HLS playlists, segments, thumbnails). Stricter than metadata: the media must
    exist (ready), and a hidden video plays only for staff — not even for its owner."""
    if video.status != VideoStatus.ready:
        return False
    if video.moderation_state == ModerationState.hidden and not is_staff(actor):
        return False
    return can_view_video(actor, video, is_allowed=is_allowed, has_open_report=has_open_report)


def can_edit_video(actor: User | None, video: Video) -> bool:
    """Metadata, visibility, allowlist, delete, completing the upload: owner only."""
    return is_owner(actor, video)


def can_see_private_details(actor: User | None, video: Video) -> bool:
    """Processing status, failure reason, moderation state: owner and staff."""
    return is_owner(actor, video) or is_staff(actor)


# --- SQL forms for lists (ADR-0011): exactly two predicates, nothing ad hoc ---


def listed_videos_clause() -> ColumnElement[bool]:
    """Feed, search, channel tab, recommendations: public + ready + not hidden, for everyone
    (VIS-05). Unlisted and private never appear in these lists — not even for the owner."""
    return and_(
        Video.status == VideoStatus.ready,
        Video.visibility == VideoVisibility.public,
        Video.moderation_state == ModerationState.ok,
    )


def viewable_videos_clause(actor: User | None) -> ColumnElement[bool]:
    """SQL form of `can_view_video`, open reports included. Used for playlist items.
    A parity test checks it against the function on the whole matrix (VIS-11)."""
    playable_by_anyone = and_(
        Video.status == VideoStatus.ready,
        Video.moderation_state == ModerationState.ok,
        Video.visibility != VideoVisibility.private,
    )
    if actor is None:
        return playable_by_anyone
    allowed = exists(
        select(VideoAccess.user_id).where(
            VideoAccess.video_id == Video.id, VideoAccess.user_id == actor.id
        )
    )
    if actor.role in STAFF_ROLES:
        reported = exists(
            select(Report.id).where(Report.video_id == Video.id, Report.status == ReportStatus.open)
        )
        staff_sees = or_(
            Video.visibility != VideoVisibility.private,
            Video.moderation_state == ModerationState.hidden,
            reported,
        )
        return or_(Video.channel_id == actor.id, staff_sees)
    return or_(
        Video.channel_id == actor.id,
        playable_by_anyone,
        and_(
            Video.status == VideoStatus.ready,
            Video.moderation_state == ModerationState.ok,
            Video.visibility == VideoVisibility.private,
            allowed,
        ),
    )


def playlist_items_clause(
    actor: User | None, playlist_owner: ColumnElement[uuid.UUID] | uuid.UUID
) -> ColumnElement[bool]:
    """Items of a playlist the viewer may see (VIS-07, VIS-09): viewable to them AND, if
    unlisted, belonging to the playlist's owner. Re-checked at read time, so a video made
    unlisted after someone else added it disappears from their public playlist."""
    own_or_not_unlisted = or_(
        Video.visibility != VideoVisibility.unlisted,
        Video.channel_id == playlist_owner,
        *([Video.channel_id == actor.id] if actor is not None else []),
    )
    return and_(viewable_videos_clause(actor), own_or_not_unlisted)


def playable_clause() -> ColumnElement[bool]:
    """Media exists and is not hidden: safe to show a thumbnail in a list."""
    return and_(Video.status == VideoStatus.ready, Video.moderation_state == ModerationState.ok)


# --- channels & image uploads ---


def can_edit_channel(actor: User | None, channel_id: uuid.UUID) -> bool:
    return actor is not None and actor.id == channel_id


def can_manage_image_upload(actor: User | None, upload_user_id: uuid.UUID) -> bool:
    """Only the user the upload ticket was issued to (IMG-04)."""
    return actor is not None and actor.id == upload_user_id


# --- comments ---


def can_comment(actor: User | None, *, can_view: bool) -> bool:
    """Signed-in users who can see the video (CMT-01, VIS-04)."""
    return actor is not None and can_view


def can_delete_comment(actor: User | None, comment: Comment, video: Video) -> bool:
    """Author, the video's owner, or staff (CMT-04)."""
    if actor is None:
        return False
    return actor.id == comment.user_id or is_owner(actor, video) or is_staff(actor)


# --- playlists ---


def can_see_private_playlists(actor: User | None, channel_id: uuid.UUID) -> bool:
    """The channel's owner sees all its playlists; others only public ones (CH-03)."""
    return can_edit_channel(actor, channel_id)


def can_view_playlist(actor: User | None, playlist: Playlist) -> bool:
    """Public and unlisted: anyone with the link; private: the owner only (PL-03)."""
    if actor is not None and actor.id == playlist.channel_id:
        return True
    return playlist.visibility != PlaylistVisibility.private


def can_edit_playlist(actor: User | None, playlist: Playlist) -> bool:
    return actor is not None and actor.id == playlist.channel_id


def can_add_to_playlist(actor: User | None, video: Video, *, can_view: bool) -> bool:
    """Public videos of any channel; unlisted/private only one's own (PL-02): otherwise a
    stranger could republish someone's unlisted video in a public playlist."""
    if actor is None or not can_view:
        return False
    return is_owner(actor, video) or video.visibility == VideoVisibility.public


# --- moderation & administration (MOD-*, ADM-*) ---


def can_moderate(actor: User | None) -> bool:
    """Report queue, hiding/restoring videos, banning regular users."""
    return is_staff(actor)


def comment_deletion_is_moderation(actor: User, comment: Comment, video: Video) -> bool:
    """Staff removing someone else's comment under someone else's video (CMT-07); an owner
    tidying their own video is not a moderation action."""
    return is_staff(actor) and actor.id != comment.user_id and not is_owner(actor, video)


def can_moderate_video(actor: User | None, video: Video, *, has_open_report: bool) -> bool:
    """Hide / restore / reject reports only on a video staff may see: a private one only
    while it is reported (MOD-08). Otherwise hiding it would open it to staff."""
    return can_moderate(actor) and can_view_video(
        actor, video, is_allowed=False, has_open_report=has_open_report
    )


def can_ban(actor: User | None, target: User) -> bool:
    """Moderators ban users; admins also ban moderators. Nobody bans an admin or
    themselves (MOD-06, ADM-05)."""
    if actor is None or target.id == actor.id or target.role == UserRole.admin:
        return False
    if actor.role == UserRole.admin:
        return True
    return actor.role == UserRole.moderator and target.role == UserRole.user


def can_change_role(actor: User | None, target: User, new_role: UserRole) -> bool:
    """Only an admin, never for themselves, and only user <-> moderator: the admin role
    is created at deploy time, never granted through the API (ADM-02, ADM-05)."""
    return (
        actor is not None
        and actor.role == UserRole.admin
        and target.id != actor.id
        and target.role != UserRole.admin
        and new_role in {UserRole.user, UserRole.moderator}
    )


def is_admin(actor: User | None) -> bool:
    """Role management and the audit log are admin-only (ADM-05, MOD-07)."""
    return actor is not None and actor.role == UserRole.admin


def can_view_audit_log(actor: User | None) -> bool:
    return is_admin(actor)


def staff_view_is_audited(actor: User | None, video: Video) -> bool:
    """Staff opening someone's private or hidden video leaves a trace (MOD-08)."""
    return (
        is_staff(actor)
        and not is_owner(actor, video)
        and (
            video.visibility == VideoVisibility.private
            or video.moderation_state == ModerationState.hidden
        )
    )
