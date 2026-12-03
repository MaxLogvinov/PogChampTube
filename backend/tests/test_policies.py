"""The visibility matrix of ADR-0011 / acceptance criteria VIS-01, MED-02…MED-04, on the pure
policy functions. Every cell is a test case."""

import uuid
from types import SimpleNamespace
from typing import Any

import pytest

from app.core import policies
from app.modules.users.models import UserRole
from app.modules.videos.models import ModerationState, VideoStatus, VideoVisibility

OWNER = uuid.uuid4()


def user(role: UserRole = UserRole.user, uid: uuid.UUID | None = None) -> Any:
    return SimpleNamespace(id=uid or uuid.uuid4(), role=role)


def video(
    visibility: VideoVisibility = VideoVisibility.public,
    status: VideoStatus = VideoStatus.ready,
    moderation: ModerationState = ModerationState.ok,
) -> Any:
    return SimpleNamespace(
        channel_id=OWNER, visibility=visibility, status=status, moderation_state=moderation
    )


ACTORS = {
    "anon": (None, False),
    "stranger": (user(), False),
    "allowed": (user(), True),
    "owner": (user(uid=OWNER), False),
    "moderator": (user(UserRole.moderator), False),
    "admin": (user(UserRole.admin), False),
}

V = VideoVisibility
S = VideoStatus
M = ModerationState
# (video, {actor: (view_metadata, play_media)}) — straight from the acceptance criteria table.
MATRIX = [
    (video(V.public), dict.fromkeys(ACTORS, (True, True))),
    (video(V.unlisted), dict.fromkeys(ACTORS, (True, True))),
    (
        video(V.private),
        {
            "anon": (False, False),
            "stranger": (False, False),
            "allowed": (True, True),
            "owner": (True, True),
            "moderator": (False, False),  # no open report
            "admin": (False, False),
        },
    ),
    *[
        (
            video(V.public, status=st),
            {
                "anon": (False, False),
                "stranger": (False, False),
                "allowed": (False, False),
                "owner": (True, False),  # status visible, no media yet (MED-04)
                "moderator": (True, False),
                "admin": (True, False),
            },
        )
        for st in (S.uploading, S.queued, S.processing, S.failed)
    ],
    (
        video(V.public, moderation=M.hidden),
        {
            "anon": (False, False),
            "stranger": (False, False),
            "allowed": (False, False),
            "owner": (True, False),  # sees the mark, cannot play (MED-03)
            "moderator": (True, True),
            "admin": (True, True),
        },
    ),
]

CASES = [
    pytest.param(v, actor, expected, id=f"{v.visibility}-{v.status}-{v.moderation_state}-{actor}")
    for v, row in MATRIX
    for actor, expected in row.items()
]


@pytest.mark.parametrize(("vid", "actor", "expected"), CASES)
def test_visibility_matrix(vid: Any, actor: str, expected: tuple[bool, bool]) -> None:
    who, is_allowed = ACTORS[actor]
    kwargs = {"is_allowed": is_allowed, "has_open_report": False}
    assert policies.can_view_video(who, vid, **kwargs) is expected[0]
    assert policies.can_play_video(who, vid, **kwargs) is expected[1]


@pytest.mark.parametrize("role", [UserRole.moderator, UserRole.admin])
def test_staff_sees_private_video_only_with_open_report(role: UserRole) -> None:
    # ADR-0011, MOD-08
    staff, vid = user(role), video(V.private)
    assert policies.can_view_video(staff, vid, is_allowed=False, has_open_report=True)
    assert not policies.can_view_video(staff, vid, is_allowed=False, has_open_report=False)


def test_allowlist_does_not_open_unready_or_hidden_videos() -> None:
    allowed = user()
    for vid in (video(V.private, status=S.processing), video(V.private, moderation=M.hidden)):
        assert not policies.can_view_video(allowed, vid, is_allowed=True, has_open_report=False)


@pytest.mark.parametrize("actor", ["anon", "stranger", "allowed", "moderator", "admin"])
def test_only_owner_can_edit(actor: str) -> None:
    assert not policies.can_edit_video(ACTORS[actor][0], video())
    assert policies.can_edit_video(ACTORS["owner"][0], video())


@pytest.mark.parametrize("role", [UserRole.moderator, UserRole.admin])
@pytest.mark.parametrize("status", ["uploading", "queued", "processing", "failed"])
def test_staff_never_see_someones_private_draft(role: UserRole, status: str) -> None:
    # Pentest F1 / MOD-08: an unprocessed private video is not open to staff without a report.
    staff, vid = user(role), video(V.private)
    vid.status = VideoStatus(status)
    assert not policies.can_view_video(staff, vid, is_allowed=False, has_open_report=False)
    assert policies.can_view_video(staff, vid, is_allowed=False, has_open_report=True)


@pytest.mark.parametrize("role", [UserRole.moderator, UserRole.admin])
def test_staff_see_a_private_video_they_hid(role: UserRole) -> None:
    # Hiding closes the reports; staff must still be able to review and restore it.
    staff, vid = user(role), video(V.private)
    vid.moderation_state = ModerationState.hidden
    assert policies.can_view_video(staff, vid, is_allowed=False, has_open_report=False)
