"""Every "may X do Y" decision lives here (ADR-0011, CLAUDE.md invariant 1).

Pure functions without I/O: whatever needs a query (is the viewer on the allowlist, is there
an open report) is loaded by the service and passed in. That keeps them trivially testable
against the full matrix in docs/acceptance-criteria.md (VIS-*).

Rule of thumb for callers: if a `can_view_*` check fails, raise NotFound (404), never 403 —
the response must not reveal that the object exists (invariant 2).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.modules.users.models import UserRole
from app.modules.videos.models import ModerationState, VideoStatus, VideoVisibility

if TYPE_CHECKING:
    from app.modules.users.models import User
    from app.modules.videos.models import Video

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
    - staff: anything that is hidden or not ready; private only when reported;
    - everyone else: ready + not hidden + (public | unlisted | allowlisted private).
    """
    if is_owner(actor, video):
        return True
    ready = video.status == VideoStatus.ready
    hidden = video.moderation_state == ModerationState.hidden
    if is_staff(actor):
        if hidden or not ready:
            return True
        if video.visibility == VideoVisibility.private:
            return has_open_report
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
