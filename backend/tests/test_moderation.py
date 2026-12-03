"""Stage 6: reports, the moderation queue, hide/restore, bans, roles, the audit log.
Acceptance criteria MOD-*, ADM-*, CMT-07."""

import uuid
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from sqlalchemy.exc import DBAPIError

from tests.conftest import signup, sql
from tests.test_social import make_video
from tests.test_videos import media

pytestmark = pytest.mark.anyio
Make = Callable[..., httpx.AsyncClient]
PASSWORD = "correct horse battery"


async def staff(make: Make, handle: str, role: str) -> tuple[httpx.AsyncClient, uuid.UUID]:
    c, uid = await signup(make, handle)
    await sql("UPDATE users SET role = CAST(:r AS user_role) WHERE id = :id", r=role, id=uid)
    return c, uid


async def audit_rows(action: str | None = None) -> list[Any]:
    rows = await sql(
        "SELECT action::text AS action, actor_id, target_type, target_id, reason, details "
        "FROM moderation_actions ORDER BY created_at"
    )
    return [r for r in rows if action is None or r.action == action]


async def report(c: httpx.AsyncClient, vid: uuid.UUID, **body: Any) -> httpx.Response:
    return await c.post(f"/api/v1/videos/{vid}/reports", json={"reason": "spam", **body})


async def sessions_of(uid: uuid.UUID) -> int:
    [(n,)] = await sql("SELECT count(*) FROM sessions WHERE user_id = :u", u=uid)
    return int(n)


# --- reports (MOD-01) ---


async def test_report_once_per_open_report(make_client: Make) -> None:
    _, oid = await signup(make_client, "owner")
    fan, _ = await signup(make_client, "fan")
    vid = await make_video(oid)
    assert (await report(fan, vid, details="looks like spam")).status_code == 204
    again = await report(fan, vid)
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "already_reported"
    # After the report is closed, a new one is accepted.
    await sql("UPDATE reports SET status = 'rejected' WHERE video_id = :v", v=vid)
    assert (await report(fan, vid)).status_code == 204


async def test_report_validation_and_visibility(make_client: Make) -> None:
    _, oid = await signup(make_client, "owner")
    fan, _ = await signup(make_client, "fan")
    vid = await make_video(oid)
    private = await make_video(oid, visibility="private")
    assert (await report(make_client(), vid)).status_code == 401
    assert (await report(fan, vid, reason="boring")).status_code == 422
    assert (await report(fan, vid, details="x" * 1001)).status_code == 422
    assert (await report(fan, vid, status="resolved")).status_code == 422  # mass assignment
    assert (await report(fan, private)).status_code == 404  # VIS-04
    assert (await report(fan, uuid.uuid4())).status_code == 404


# --- queue, hide, restore, reject (MOD-02…05, MOD-07) ---


async def test_queue_is_staff_only_and_grouped(make_client: Make) -> None:
    _, oid = await signup(make_client, "owner")
    a, _ = await signup(make_client, "aaa")
    b, _ = await signup(make_client, "bbb")
    mod, _ = await staff(make_client, "mod", "moderator")
    admin, _ = await staff(make_client, "boss", "admin")
    one = await make_video(oid, "one")
    two = await make_video(oid, "two")
    await report(a, one)
    await report(a, two, reason="hate", details="slur at 0:42")
    await report(b, two, reason="hate")
    assert (await a.get("/api/v1/moderation/queue")).status_code == 403
    assert (await make_client().get("/api/v1/moderation/queue")).status_code == 401
    for c in (mod, admin):
        r = await c.get("/api/v1/moderation/queue")
        assert r.status_code == 200
        items = r.json()
        assert [i["video"]["id"] for i in items] == [str(two), str(one)]
        assert items[0]["open_reports"] == 2
        assert items[0]["reasons"] == {"hate": 2}
        assert items[0]["latest_details"] == ["slur at 0:42"]


async def test_hide_resolves_reports_removes_video_and_restore_brings_it_back(
    make_client: Make,
) -> None:
    owner, oid = await signup(make_client, "owner")
    fan, _ = await signup(make_client, "fan")
    mod, mid = await staff(make_client, "mod", "moderator")
    vid = await make_video(oid)
    await report(fan, vid)
    assert (await fan.post(f"/api/v1/moderation/videos/{vid}/hide", json={})).status_code == 403
    r = await mod.post(f"/api/v1/moderation/videos/{vid}/hide", json={"reason": "spam"})
    assert r.status_code == 204
    [(state,)] = await sql("SELECT moderation_state::text FROM videos WHERE id = :v", v=vid)
    assert state == "hidden"
    assert await sql("SELECT status::text FROM reports WHERE video_id = :v", v=vid) == [
        ("resolved",)
    ]
    # Gone for everyone except staff; media 404 even for the owner (MOD-03).
    assert (await fan.get(f"/api/v1/videos/{vid}")).status_code == 404
    assert (await make_client().get("/api/v1/channels/owner/videos")).json()["items"] == []
    assert (await media(owner, f"/media/v/{vid}/master.m3u8")).status_code == 403
    assert (await mod.get("/api/v1/moderation/queue")).json() == []
    hidden = (await mod.get("/api/v1/moderation/hidden")).json()
    assert [v["id"] for v in hidden] == [str(vid)]
    [entry] = await audit_rows("hide_video")
    assert (entry.actor_id, entry.target_id, entry.reason) == (mid, vid, "spam")
    assert entry.details == {"resolved_reports": 1}

    r = await mod.post(f"/api/v1/moderation/videos/{vid}/restore", json={})
    assert r.status_code == 204
    assert (await fan.get(f"/api/v1/videos/{vid}")).status_code == 200
    assert len(await audit_rows("restore_video")) == 1


async def test_reject_reports_keeps_video(make_client: Make) -> None:
    _, oid = await signup(make_client, "owner")
    fan, _ = await signup(make_client, "fan")
    admin, _ = await staff(make_client, "boss", "admin")
    vid = await make_video(oid)
    await report(fan, vid)
    r = await admin.post(f"/api/v1/moderation/videos/{vid}/reject-reports", json={})
    assert r.json() == {"rejected_reports": 1}
    assert await sql("SELECT status::text FROM reports WHERE video_id = :v", v=vid) == [
        ("rejected",)
    ]
    assert (await fan.get(f"/api/v1/videos/{vid}")).status_code == 200
    assert (
        await admin.post(f"/api/v1/moderation/videos/{uuid.uuid4()}/hide", json={})
    ).status_code == 404


# --- staff access to private videos (MOD-08) ---


async def test_staff_sees_private_video_only_with_open_report_and_it_is_audited(
    make_client: Make,
) -> None:
    _, oid = await signup(make_client, "owner")
    reporter, rid = await signup(make_client, "reporter")
    mod, mid = await staff(make_client, "mod", "moderator")
    vid = await make_video(oid, visibility="private")
    assert (await mod.get(f"/api/v1/videos/{vid}")).status_code == 404
    assert (await media(mod, f"/media/v/{vid}/master.m3u8")).status_code == 403
    # The reporter got the private link from somewhere they could see it; simulate the report.
    await sql(
        "INSERT INTO reports (id, video_id, reporter_id, reason) "
        "VALUES (gen_random_uuid(), :v, :u, 'violence')",
        v=vid,
        u=rid,
    )
    assert (await mod.get(f"/api/v1/videos/{vid}")).status_code == 200
    assert (await media(mod, f"/media/v/{vid}/360p/seg_00001.ts")).status_code == 204
    [entry] = await audit_rows("view_video")
    assert (entry.actor_id, entry.target_id) == (mid, vid)
    # Public videos do not flood the log.
    pub = await make_video(oid)
    await mod.get(f"/api/v1/videos/{pub}")
    assert len(await audit_rows("view_video")) == 1
    assert (await reporter.get(f"/api/v1/videos/{vid}")).status_code == 404


# --- bans (MOD-06, ADM-04, ADM-05) ---


async def test_ban_kills_sessions_and_unban_restores_login(make_client: Make) -> None:
    user, uid = await signup(make_client, "victim")
    mod, _ = await staff(make_client, "mod", "moderator")
    r = await mod.post("/api/v1/moderation/users/victim/ban", json={"reason": "spam bot"})
    assert r.status_code == 200
    body = r.json()
    assert body["is_banned"] is True and body["role"] == "user"
    assert "email" not in body and "email" not in body["channel"]
    assert await sessions_of(uid) == 0
    assert (await user.get("/api/v1/auth/me")).status_code == 401  # ADM-04
    login = {"email": "victim@example.com", "password": PASSWORD}
    assert (await make_client().post("/api/v1/auth/login", json=login)).status_code == 403
    assert (await mod.post("/api/v1/moderation/users/victim/unban", json={})).status_code == 200
    assert (await make_client().post("/api/v1/auth/login", json=login)).status_code == 200
    assert [r.action for r in await audit_rows()] == ["ban_user", "unban_user"]
    admin, _ = await staff(make_client, "boss", "admin")
    log = (await admin.get("/api/v1/admin/audit")).json()["items"]
    assert [e["target_channel"]["handle"] for e in log] == ["victim", "victim"]
    assert log[1]["reason"] == "spam bot" and log[0]["actor"]["handle"] == "mod"


async def test_ban_matrix(make_client: Make) -> None:
    user, _ = await signup(make_client, "plain")
    mod, _ = await staff(make_client, "mod", "moderator")
    await staff(make_client, "mod2", "moderator")
    admin, _ = await staff(make_client, "boss", "admin")
    await staff(make_client, "boss2", "admin")

    async def ban(c: httpx.AsyncClient, handle: str) -> int:
        return (await c.post(f"/api/v1/moderation/users/{handle}/ban", json={})).status_code

    assert await ban(user, "mod") == 403  # users cannot ban
    assert await ban(mod, "mod2") == 403  # moderators ban only users
    assert await ban(mod, "boss") == 403
    assert await ban(admin, "boss2") == 403  # nobody bans an admin
    assert await ban(mod, "mod") == 422  # nor themselves
    assert await ban(admin, "boss") == 422
    assert await ban(mod, "nobody") == 404
    assert await ban(admin, "mod2") == 200  # admins ban moderators
    assert await ban(mod, "PLAIN") == 200  # handles are case-insensitive
    seen = (await mod.get("/api/v1/moderation/users/boss")).json()
    assert seen["can_ban"] is False and seen["can_change_role"] is False


# --- roles (ADM-02, ADM-03, ADM-05, ADM-06) ---


async def test_admin_grants_and_revokes_moderator(make_client: Make) -> None:
    user, uid = await signup(make_client, "plain")
    admin, aid = await staff(make_client, "boss", "admin")
    r = await admin.put("/api/v1/admin/users/plain/role", json={"role": "moderator"})
    assert r.status_code == 200 and r.json()["role"] == "moderator"
    assert await sessions_of(uid) == 0  # ADM-03: new rights from a fresh login
    assert (await user.get("/api/v1/auth/me")).status_code == 401
    [entry] = await audit_rows("change_role")
    assert entry.details == {"from": "user", "to": "moderator"}
    assert entry.actor_id == aid
    r = await admin.put("/api/v1/admin/users/plain/role", json={"role": "user"})
    assert r.json()["role"] == "user"
    # Setting the same role again is a no-op: no audit entry.
    await admin.put("/api/v1/admin/users/plain/role", json={"role": "user"})
    assert len(await audit_rows("change_role")) == 2


async def test_role_changes_are_admin_only_and_never_grant_admin(make_client: Make) -> None:
    user, _ = await signup(make_client, "plain")
    mod, _ = await staff(make_client, "mod", "moderator")
    admin, _ = await staff(make_client, "boss", "admin")
    await staff(make_client, "boss2", "admin")

    async def put(c: httpx.AsyncClient, handle: str, role: str) -> int:
        r = await c.put(f"/api/v1/admin/users/{handle}/role", json={"role": role})
        return r.status_code

    assert await put(mod, "plain", "moderator") == 403  # ADM-05
    assert await put(mod, "mod", "user") == 403
    assert await put(user, "plain", "moderator") == 403
    assert await put(admin, "plain", "admin") == 403  # ADM-02
    assert await put(admin, "boss2", "user") == 403  # admins are not demoted via the API
    assert await put(admin, "boss", "user") == 422  # ADM-05: not yourself
    [(role,)] = await sql(
        "SELECT role::text FROM users u JOIN channels c ON c.id = u.id WHERE c.handle = 'plain'"
    )
    assert role == "user"
    assert await audit_rows() == []


async def test_role_cannot_be_set_through_registration_or_profile(make_client: Make) -> None:
    # ADM-06
    c = make_client()
    r = await c.post(
        "/api/v1/auth/register",
        json={
            "email": "x@example.com",
            "password": PASSWORD,
            "handle": "sneaky",
            "channel_title": "S",
            "role": "admin",
        },
    )
    assert r.status_code == 422
    user, _ = await signup(make_client, "plain")
    assert (await user.patch("/api/v1/me/channel", json={"role": "admin"})).status_code == 422


# --- audit log (MOD-07) and comment deletion (CMT-07) ---


async def test_audit_log_is_admin_only_and_paginated(make_client: Make) -> None:
    owner, oid = await signup(make_client, "owner")
    fan, _ = await signup(make_client, "fan")
    mod, _ = await staff(make_client, "mod", "moderator")
    admin, _ = await staff(make_client, "boss", "admin")
    vid = await make_video(oid)
    c = await fan.post(f"/api/v1/videos/{vid}/comments", json={"body": "rude"})
    cid = c.json()["id"]
    assert (await mod.delete(f"/api/v1/comments/{cid}")).status_code == 204
    [entry] = await audit_rows("delete_comment")
    assert entry.target_type == "comment" and str(entry.target_id) == cid
    # The owner deleting a comment under their own video is not a moderation action.
    c2 = (await fan.post(f"/api/v1/videos/{vid}/comments", json={"body": "meh"})).json()["id"]
    await owner.delete(f"/api/v1/comments/{c2}")
    assert len(await audit_rows("delete_comment")) == 1

    for i, step in enumerate(["hide", "restore", "hide"]):
        r = await mod.post(f"/api/v1/moderation/videos/{vid}/{step}", json={"reason": f"r{i}"})
        assert r.status_code == 204
    assert (await mod.get("/api/v1/admin/audit")).status_code == 403
    page = (await admin.get("/api/v1/admin/audit?limit=2")).json()
    assert [e["reason"] for e in page["items"]] == ["r2", "r1"]
    assert page["items"][0]["actor"]["handle"] == "mod"
    rest = (await admin.get(f"/api/v1/admin/audit?limit=2&cursor={page['next_cursor']}")).json()
    assert [e["action"] for e in rest["items"]] == ["hide_video", "delete_comment"]
    assert page["items"][1]["action"] == "restore_video"
    assert rest["next_cursor"] is None


@pytest.mark.parametrize(
    "statement",
    ["UPDATE moderation_actions SET reason = 'x'", "DELETE FROM moderation_actions"],
)
async def test_api_role_cannot_rewrite_the_audit_log(statement: str) -> None:
    # Threat R1: even with an SQL injection the API cannot cover its tracks.
    with pytest.raises(DBAPIError, match="permission denied"):
        await sql(statement)


# --- first admin (ADM-01) ---


async def test_create_admin_is_idempotent_and_never_resets_the_password(
    make_client: Make, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scripts import create_admin

    login = {"email": "root@example.com", "password": "first-admin-password"}
    monkeypatch.setenv("ADMIN_EMAIL", login["email"])
    monkeypatch.setenv("ADMIN_PASSWORD", login["password"])
    assert await create_admin.main() == 0
    monkeypatch.setenv("ADMIN_PASSWORD", "another-password-123")
    assert await create_admin.main() == 0  # re-deploy: nothing changes
    assert await sql("SELECT role::text FROM users WHERE email = :e", e=login["email"]) == [
        ("admin",)
    ]
    c = make_client()
    assert (await c.post("/api/v1/auth/login", json=login)).status_code == 200
    me = (await c.get("/api/v1/auth/me")).json()
    assert me["role"] == "admin" and me["channel"]["handle"] == "admin"
    monkeypatch.setenv("ADMIN_PASSWORD", "short")
    assert await create_admin.main() == 1


async def test_create_admin_normalises_email_and_never_promotes_an_existing_user(
    make_client: Make, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Review L2: login lowercases emails; an address taken by a user is an error, not a no-op.
    from scripts import create_admin

    monkeypatch.setenv("ADMIN_PASSWORD", "first-admin-password")
    monkeypatch.setenv("ADMIN_EMAIL", "Root@Example.com")
    assert await create_admin.main() == 0
    login = {"email": "root@example.com", "password": "first-admin-password"}
    assert (await make_client().post("/api/v1/auth/login", json=login)).status_code == 200
    await signup(make_client, "plain")
    monkeypatch.setenv("ADMIN_EMAIL", "plain@example.com")
    assert await create_admin.main() == 1
    assert await sql("SELECT role::text FROM users WHERE email = 'plain@example.com'") == [
        ("user",)
    ]


# --- review findings (stage 6) ---


async def test_staff_cannot_moderate_a_private_video_without_an_open_report(
    make_client: Make,
) -> None:
    # Security review M1: hiding it would open an unreported private video to staff.
    _, oid = await signup(make_client, "owner")
    _, rid = await signup(make_client, "reporter")
    mod, _ = await staff(make_client, "mod", "moderator")
    vid = await make_video(oid, visibility="private")
    for step in ("hide", "restore", "reject-reports"):
        r = await mod.post(f"/api/v1/moderation/videos/{vid}/{step}", json={})
        assert r.status_code == 404, step
    [(state,)] = await sql("SELECT moderation_state::text FROM videos WHERE id = :v", v=vid)
    assert state == "ok"
    await sql(
        "INSERT INTO reports (id, video_id, reporter_id, reason) "
        "VALUES (gen_random_uuid(), :v, :u, 'spam')",
        v=vid,
        u=rid,
    )
    assert (await mod.post(f"/api/v1/moderation/videos/{vid}/hide", json={})).status_code == 204
    # Hidden now, so staff can still restore it.
    assert (await mod.post(f"/api/v1/moderation/videos/{vid}/restore", json={})).status_code == 204


async def test_no_op_actions_are_not_audited(make_client: Make) -> None:
    _, oid = await signup(make_client, "owner")
    await signup(make_client, "plain")
    mod, _ = await staff(make_client, "mod", "moderator")
    vid = await make_video(oid)
    assert (await mod.post(f"/api/v1/moderation/videos/{vid}/restore", json={})).status_code == 204
    for _ in range(2):
        await mod.post(f"/api/v1/moderation/videos/{vid}/hide", json={})
        await mod.post("/api/v1/moderation/users/plain/ban", json={})
    assert sorted(r.action for r in await audit_rows()) == ["ban_user", "hide_video"]


async def test_staff_views_are_audited_once_per_ten_minutes(make_client: Make) -> None:
    _, oid = await signup(make_client, "owner")
    mod, _ = await staff(make_client, "mod", "moderator")
    vid = await make_video(oid, moderation="hidden")
    for _ in range(3):
        assert (await mod.get(f"/api/v1/videos/{vid}")).status_code == 200
    assert len(await audit_rows("view_video")) == 1


async def test_regular_users_get_403_on_every_staff_endpoint(make_client: Make) -> None:
    user, _ = await signup(make_client, "plain")
    _, oid = await signup(make_client, "owner")
    vid = await make_video(oid)
    for method, url in [
        ("GET", "/api/v1/moderation/hidden"),
        ("GET", "/api/v1/moderation/users/owner"),
        ("POST", f"/api/v1/moderation/videos/{vid}/hide"),
        ("POST", f"/api/v1/moderation/videos/{vid}/restore"),
        ("POST", f"/api/v1/moderation/videos/{vid}/reject-reports"),
        ("POST", "/api/v1/moderation/users/owner/ban"),
        ("POST", "/api/v1/moderation/users/owner/unban"),
        ("GET", "/api/v1/admin/audit"),
    ]:
        r = await user.request(method, url, json={} if method == "POST" else None)
        assert r.status_code == 403, url


async def test_moderator_cannot_unban_a_moderator_and_hidden_videos_cannot_be_reported(
    make_client: Make,
) -> None:
    fan, _ = await signup(make_client, "fan")
    _, oid = await signup(make_client, "owner")
    mod, _ = await staff(make_client, "mod", "moderator")
    await staff(make_client, "mod2", "moderator")
    await sql(
        "UPDATE users SET is_banned = true "
        "WHERE id = (SELECT id FROM channels WHERE handle = 'mod2')"
    )
    assert (await mod.post("/api/v1/moderation/users/mod2/unban", json={})).status_code == 403
    hidden = await make_video(oid, moderation="hidden")
    assert (await report(fan, hidden)).status_code == 404
    vid = await make_video(oid)
    for field in ("reporter_id", "video_id"):
        assert (await report(fan, vid, **{field: str(uuid.uuid4())})).status_code == 422


async def test_owner_deleting_a_comment_under_own_video_is_not_moderation(
    make_client: Make,
) -> None:
    # CMT-07 applies to staff acting on other people's videos only.
    owner, oid = await staff(make_client, "owner", "moderator")
    fan, _ = await signup(make_client, "fan")
    vid = await make_video(oid)
    cid = (await fan.post(f"/api/v1/videos/{vid}/comments", json={"body": "hi"})).json()["id"]
    assert (await owner.delete(f"/api/v1/comments/{cid}")).status_code == 204
    assert await audit_rows("delete_comment") == []


async def test_reports_work_with_generic_plans(make_client: Make) -> None:
    # Pentest F3: ON CONFLICT ... WHERE status = $1 could not use the partial unique index
    # once Postgres used a generic plan for the prepared statement (after 5 executions on a
    # connection) -> 500. Forcing generic plans makes this deterministic.
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app.core.config import get_settings
    from app.modules.moderation import service as moderation
    from app.modules.users.models import User

    _, oid = await signup(make_client, "owner")
    vid = await make_video(oid)
    reporters = [(await signup(make_client, f"reporter{i}"))[1] for i in range(3)]
    engine = create_async_engine(
        get_settings().database_url.get_secret_value(),
        connect_args={"server_settings": {"plan_cache_mode": "force_generic_plan"}},
    )
    try:
        sessions = async_sessionmaker(engine, expire_on_commit=False, autobegin=False)
        async with sessions() as db:
            for uid in reporters:
                async with db.begin():
                    actor = await db.get(User, uid)
                assert actor is not None
                await moderation.report_video(db, actor, vid, moderation.ReportIn(reason="spam"))
                with pytest.raises(moderation.AlreadyReported):
                    await moderation.report_video(
                        db, actor, vid, moderation.ReportIn(reason="spam")
                    )
    finally:
        await engine.dispose()
