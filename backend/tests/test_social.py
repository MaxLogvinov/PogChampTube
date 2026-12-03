"""Stage 5: reactions, subscriptions, views, comments, channels, playlists, feed, search.
Acceptance criteria SOC-*, CMT-*, CH-*, PL-*, FEED-*, SRCH-*, VIS-05…VIS-11, VID-10."""

import asyncio
import itertools
import uuid
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from sqlalchemy import select

from app.core import policies
from app.core.db import get_engine
from app.modules.users.models import UserRole
from app.modules.videos.models import Video
from tests.conftest import signup, sql

pytestmark = pytest.mark.anyio
Make = Callable[..., httpx.AsyncClient]


async def make_video(
    owner_id: uuid.UUID,
    title: str = "Video",
    *,
    visibility: str = "public",
    status: str = "ready",
    moderation: str = "ok",
    minutes_ago: int = 0,
) -> uuid.UUID:
    """Insert a video row directly (media content does not matter for these tests)."""
    vid = uuid.uuid4()
    ready = status == "ready"
    await sql(
        "INSERT INTO videos (id, channel_id, title, visibility, status, moderation_state, "
        "hls_prefix, thumbnail_key, published_at, duration_s) VALUES (:id, :ch, :t, "
        "CAST(:v AS video_visibility), CAST(:s AS video_status), CAST(:m AS moderation_state), "
        ":hls, :thumb, CASE WHEN :ready THEN now() - make_interval(mins => :ago) END, 42)",
        id=vid,
        ch=owner_id,
        t=title,
        v=visibility,
        s=status,
        m=moderation,
        hls=f"v/{vid}/" if ready else None,
        thumb=f"v/{vid}/thumb.jpg" if ready else None,
        ready=ready,
        ago=minutes_ago,
    )
    return vid


async def counters(vid: uuid.UUID) -> dict[str, int]:
    [row] = await sql(
        "SELECT likes_count, dislikes_count, comments_count, views_count "
        "FROM videos WHERE id = :id",
        id=vid,
    )
    return dict(row._mapping)


# --- reactions (SOC-01…04, SOC-10) ---


async def test_like_dislike_switch_and_clear(make_client: Make) -> None:
    _, oid = await signup(make_client, "owner")
    fan, _ = await signup(make_client, "fan")
    vid = await make_video(oid)
    url = f"/api/v1/videos/{vid}/reaction"
    r = await fan.put(url, json={"value": "like"})
    assert r.json() == {"likes_count": 1, "viewer_reaction": "like"}
    await fan.put(url, json={"value": "like"})  # repeat: no change
    assert await counters(vid) == {
        "likes_count": 1,
        "dislikes_count": 0,
        "comments_count": 0,
        "views_count": 0,
    }
    await fan.put(url, json={"value": "dislike"})  # switch
    assert (await counters(vid))["likes_count"] == 0 and (await counters(vid))[
        "dislikes_count"
    ] == 1
    assert (await fan.delete(url)).json() == {"likes_count": 0, "viewer_reaction": None}
    assert (await counters(vid))["dislikes_count"] == 0
    assert (await fan.get(f"/api/v1/videos/{vid}")).json()["viewer_reaction"] is None


async def test_parallel_likes_count_once(make_client: Make) -> None:
    # AC: SOC-03
    _, oid = await signup(make_client, "owner")
    fan, _ = await signup(make_client, "fan")
    vid = await make_video(oid)
    await asyncio.gather(
        *(fan.put(f"/api/v1/videos/{vid}/reaction", json={"value": "like"}) for _ in range(20))
    )
    assert (await counters(vid))["likes_count"] == 1


async def test_anonymous_cannot_react_and_viewer_sees_own_reaction(make_client: Make) -> None:
    # AC: SOC-02, SOC-04
    _, oid = await signup(make_client, "owner")
    fan, _ = await signup(make_client, "fan")
    vid = await make_video(oid)
    assert (
        await make_client().put(f"/api/v1/videos/{vid}/reaction", json={"value": "like"})
    ).status_code == 401
    await fan.put(f"/api/v1/videos/{vid}/reaction", json={"value": "dislike"})
    assert (await fan.get(f"/api/v1/videos/{vid}")).json()["viewer_reaction"] == "dislike"


async def test_dislikes_are_shown_only_to_the_owner(make_client: Make) -> None:
    # AC: SOC-10
    owner, oid = await signup(make_client, "owner")
    fan, _ = await signup(make_client, "fan")
    vid = await make_video(oid)
    await fan.put(f"/api/v1/videos/{vid}/reaction", json={"value": "dislike"})
    assert (await fan.get(f"/api/v1/videos/{vid}")).json()["dislikes_count"] is None
    assert (await owner.get(f"/api/v1/videos/{vid}")).json()["dislikes_count"] == 1
    studio = (await owner.get("/api/v1/me/videos")).json()["items"]
    assert studio[0]["dislikes_count"] == 1


# --- subscriptions (SOC-05…08) ---


async def test_subscribe_unsubscribe_and_my_list(make_client: Make) -> None:
    _, oid = await signup(make_client, "creator")
    fan, _ = await signup(make_client, "fan")
    r = await fan.put("/api/v1/channels/creator/subscription")
    assert r.json() == {"subscribed": True, "subscribers_count": 1}
    assert (await fan.put("/api/v1/channels/creator/subscription")).json()["subscribers_count"] == 1
    assert [c["handle"] for c in (await fan.get("/api/v1/me/subscriptions")).json()] == ["creator"]
    channel = (await fan.get("/api/v1/channels/Creator")).json()
    assert channel["viewer_subscribed"] is True and channel["subscribers_count"] == 1
    vid = await make_video(oid)
    assert (await fan.get(f"/api/v1/videos/{vid}")).json()["viewer_subscribed"] is True
    r = await fan.delete("/api/v1/channels/creator/subscription")
    assert r.json() == {"subscribed": False, "subscribers_count": 0}


async def test_cannot_subscribe_to_self(make_client: Make) -> None:
    # AC: SOC-06 (API + DB CHECK)
    me, uid = await signup(make_client, "selfie")
    r = await me.put("/api/v1/channels/selfie/subscription")
    assert r.status_code == 422
    with pytest.raises(Exception, match="ck_subscriptions_not_self"):
        await sql("INSERT INTO subscriptions (subscriber_id, channel_id) VALUES (:u, :u)", u=uid)


async def test_parallel_subscriptions_count_once(make_client: Make) -> None:
    # AC: SOC-08
    await signup(make_client, "creator")
    fan, _ = await signup(make_client, "fan")
    await asyncio.gather(*(fan.put("/api/v1/channels/creator/subscription") for _ in range(20)))
    [(count,)] = await sql("SELECT subscribers_count FROM channels WHERE handle = 'creator'")
    assert count == 1


# --- views (SOC-09, VIS-04) ---


async def test_view_counted_once_per_viewer_per_day(make_client: Make) -> None:
    _, oid = await signup(make_client, "owner")
    fan, _ = await signup(make_client, "fan")
    vid = await make_video(oid)
    for _ in range(3):
        assert (await fan.post(f"/api/v1/videos/{vid}/view")).status_code == 204
    anon = make_client()
    await anon.post(f"/api/v1/videos/{vid}/view")
    await anon.post(f"/api/v1/videos/{vid}/view")
    assert (await counters(vid))["views_count"] == 2
    keys = await sql("SELECT viewer_key FROM video_views")
    assert all(len(k[0]) == 32 for k in keys)  # HMACs, not ids or IPs


async def test_actions_on_invisible_video_are_404(make_client: Make) -> None:
    # AC: VIS-04 — reaction, comment, view, playlist add
    _, oid = await signup(make_client, "owner")
    stranger, _ = await signup(make_client, "stranger")
    vid = await make_video(oid, visibility="private")
    pl = (await stranger.post("/api/v1/playlists", json={"title": "Mine"})).json()["id"]
    for method, path, body in [
        ("PUT", f"/api/v1/videos/{vid}/reaction", {"value": "like"}),
        ("POST", f"/api/v1/videos/{vid}/comments", {"body": "hi"}),
        ("GET", f"/api/v1/videos/{vid}/comments", None),
        ("POST", f"/api/v1/videos/{vid}/view", None),
        ("PUT", f"/api/v1/playlists/{pl}/videos/{vid}", None),
        ("GET", f"/api/v1/videos/{vid}/recommendations", None),
    ]:
        assert (await stranger.request(method, path, json=body)).status_code == 404, path
    assert await counters(vid) == {
        "likes_count": 0,
        "dislikes_count": 0,
        "comments_count": 0,
        "views_count": 0,
    }


# --- comments (CMT-*) ---


async def comment(
    client: httpx.AsyncClient, vid: uuid.UUID, body: str, parent: str | None = None
) -> dict[str, Any]:
    r = await client.post(
        f"/api/v1/videos/{vid}/comments", json={"body": body, "parent_id": parent}
    )
    assert r.status_code == 201, r.text
    return dict(r.json())


async def test_comments_replies_and_counters(make_client: Make) -> None:
    # AC: CMT-01, CMT-02, CMT-03
    owner, oid = await signup(make_client, "owner")
    fan, _ = await signup(make_client, "fan")
    vid = await make_video(oid)
    first = await comment(fan, vid, "first")
    await comment(fan, vid, "second")
    reply = await comment(owner, vid, "reply", first["id"])
    assert (await counters(vid))["comments_count"] == 3
    page = (await make_client().get(f"/api/v1/videos/{vid}/comments")).json()
    assert [c["body"] for c in page["items"]] == ["second", "first"]
    assert page["items"][1]["replies_count"] == 1
    replies = (await fan.get(f"/api/v1/comments/{first['id']}/replies")).json()["items"]
    assert [r["body"] for r in replies] == ["reply"]
    bad = await fan.post(
        f"/api/v1/videos/{vid}/comments", json={"body": "x", "parent_id": reply["id"]}
    )
    assert bad.status_code == 422  # no reply to a reply
    other = await make_video(oid, "other")
    bad = await fan.post(
        f"/api/v1/videos/{other}/comments", json={"body": "x", "parent_id": first["id"]}
    )
    assert bad.status_code == 422  # parent from another video


async def test_comment_pagination(make_client: Make) -> None:
    _, oid = await signup(make_client, "owner")
    fan, _ = await signup(make_client, "fan")
    vid = await make_video(oid)
    for i in range(5):
        await comment(fan, vid, f"c{i}")
    seen: list[str] = []
    cursor = None
    while True:
        params = {"limit": 2, **({"cursor": cursor} if cursor else {})}
        page = (await fan.get(f"/api/v1/videos/{vid}/comments", params=params)).json()
        seen += [c["body"] for c in page["items"]]
        if not (cursor := page["next_cursor"]):
            break
    assert seen == ["c4", "c3", "c2", "c1", "c0"]
    assert (
        await fan.get(f"/api/v1/videos/{vid}/comments", params={"cursor": "garbage!"})
    ).status_code == 422


async def test_comment_deletion_rules(make_client: Make) -> None:
    # AC: CMT-04, CMT-06
    owner, oid = await signup(make_client, "owner")
    fan, _ = await signup(make_client, "fan")
    stranger, _ = await signup(make_client, "stranger")
    vid = await make_video(oid)
    root = await comment(fan, vid, "root")
    reply = await comment(stranger, vid, "reply", root["id"])
    lonely = await comment(fan, vid, "lonely")
    assert (await stranger.delete(f"/api/v1/comments/{root['id']}")).status_code == 404
    assert (await fan.delete(f"/api/v1/comments/{root['id']}")).status_code == 204  # author
    assert (
        await owner.delete(f"/api/v1/comments/{lonely['id']}")
    ).status_code == 204  # video owner
    items = (await fan.get(f"/api/v1/videos/{vid}/comments")).json()["items"]
    assert [(c["body"], c["deleted"], c["author"]) for c in items] == [
        ("Комментарий удалён", True, None)
    ]
    assert (
        await fan.post(
            f"/api/v1/videos/{vid}/comments", json={"body": "x", "parent_id": root["id"]}
        )
    ).status_code == 422
    assert (await stranger.delete(f"/api/v1/comments/{reply['id']}")).status_code == 204
    assert (await fan.get(f"/api/v1/videos/{vid}/comments")).json()["items"] == []
    assert (await counters(vid))["comments_count"] == 0


async def test_comment_body_is_plain_text_and_limited(make_client: Make) -> None:
    # AC: SEC-02 (stored as text; the SPA escapes), CMT-01 length
    _, oid = await signup(make_client, "owner")
    fan, _ = await signup(make_client, "fan")
    vid = await make_video(oid)
    evil = '<img src=x onerror="alert(1)">'
    assert (await comment(fan, vid, evil))["body"] == evil
    too_long = await fan.post(f"/api/v1/videos/{vid}/comments", json={"body": "x" * 2001})
    assert too_long.status_code == 422


# --- channels (CH-*) ---


async def test_channel_page_and_tabs(make_client: Make) -> None:
    owner, oid = await signup(make_client, "creator")
    await make_video(oid, "listed")
    await make_video(oid, "unlisted", visibility="unlisted")
    await make_video(oid, "private", visibility="private")
    await make_video(oid, "processing", status="processing")
    await make_video(oid, "hidden", moderation="hidden")
    visitor = make_client()
    channel = (await visitor.get("/api/v1/channels/creator")).json()
    assert channel["videos_count"] == 1 and channel["can_edit"] is False  # VIS-08
    titles = [
        v["title"] for v in (await visitor.get("/api/v1/channels/creator/videos")).json()["items"]
    ]
    assert titles == ["listed"]  # VIS-05, VIS-09: also for the owner
    assert [
        v["title"] for v in (await owner.get("/api/v1/channels/creator/videos")).json()["items"]
    ] == ["listed"]
    assert (await visitor.get("/api/v1/channels/nobody_here")).status_code == 404


async def test_owner_edits_channel_but_not_handle(make_client: Make) -> None:
    # AC: CH-02
    owner, _ = await signup(make_client, "creator")
    r = await owner.patch(
        "/api/v1/me/channel", json={"title": " New name ", "description": "About"}
    )
    assert r.status_code == 200 and r.json()["title"] == "New name"
    assert (await owner.patch("/api/v1/me/channel", json={"handle": "stolen"})).status_code == 422


# --- playlists (PL-*, VIS-07) ---


async def test_playlist_lifecycle_and_order(make_client: Make) -> None:
    # AC: PL-01, PL-02
    owner, oid = await signup(make_client, "owner")
    a, b = await make_video(oid, "A"), await make_video(oid, "B")
    pl = (await owner.post("/api/v1/playlists", json={"title": "Best"})).json()
    for vid in (a, b, a):  # adding twice is a no-op
        assert (await owner.put(f"/api/v1/playlists/{pl['id']}/videos/{vid}")).status_code == 204
    got = (await owner.get(f"/api/v1/playlists/{pl['id']}")).json()
    assert [v["title"] for v in got["items"]] == ["A", "B"]
    r = await owner.put(f"/api/v1/playlists/{pl['id']}/order", json={"video_ids": [str(b), str(a)]})
    assert [v["title"] for v in r.json()["items"]] == ["B", "A"]
    await owner.delete(f"/api/v1/playlists/{pl['id']}/videos/{b}")
    mine = (await owner.get("/api/v1/me/playlists", params={"video_id": str(a)})).json()
    assert mine[0]["videos_count"] == 1 and mine[0]["contains_video"] is True


async def test_playlist_visibility_and_foreign_edits(make_client: Make) -> None:
    # AC: PL-03, PL-04, CH-03
    owner, oid = await signup(make_client, "owner")
    stranger, _ = await signup(make_client, "stranger")
    private = (
        await owner.post("/api/v1/playlists", json={"title": "P", "visibility": "private"})
    ).json()
    unlisted = (
        await owner.post("/api/v1/playlists", json={"title": "U", "visibility": "unlisted"})
    ).json()
    public = (await owner.post("/api/v1/playlists", json={"title": "Pub"})).json()
    assert (await stranger.get(f"/api/v1/playlists/{private['id']}")).status_code == 404
    assert (await stranger.get(f"/api/v1/playlists/{unlisted['id']}")).status_code == 200
    assert [
        p["title"] for p in (await stranger.get("/api/v1/channels/owner/playlists")).json()
    ] == ["Pub"]
    assert len((await owner.get("/api/v1/channels/owner/playlists")).json()) == 3
    vid = await make_video(oid)
    for method, path, body in [
        ("PATCH", f"/api/v1/playlists/{public['id']}", {"title": "pwned"}),
        ("DELETE", f"/api/v1/playlists/{public['id']}", None),
        ("PUT", f"/api/v1/playlists/{public['id']}/videos/{vid}", None),
    ]:
        assert (await stranger.request(method, path, json=body)).status_code == 404


async def test_playlist_hides_videos_the_viewer_cannot_see(make_client: Make) -> None:
    # AC: VIS-07, VIS-08, VIS-09
    owner, oid = await signup(make_client, "owner")
    vids = {
        name: await make_video(oid, name, **kw)  # type: ignore[arg-type]
        for name, kw in {
            "public": {},
            "unlisted": {"visibility": "unlisted"},
            "private": {"visibility": "private"},
            "hidden": {"moderation": "hidden"},
            "processing": {"status": "processing"},
        }.items()
    }
    pl = (await owner.post("/api/v1/playlists", json={"title": "Mix"})).json()["id"]
    for vid in vids.values():
        await owner.put(f"/api/v1/playlists/{pl}/videos/{vid}")
    seen = [
        v["title"] for v in (await make_client().get(f"/api/v1/playlists/{pl}")).json()["items"]
    ]
    assert seen == ["public", "unlisted"]  # the owner's unlisted video is fine in their playlist
    card = (await make_client().get("/api/v1/channels/owner/playlists")).json()[0]
    assert card["videos_count"] == 2


async def test_cannot_add_someone_elses_unlisted_video(make_client: Make) -> None:
    # AC: PL-02
    _, oid = await signup(make_client, "owner")
    stranger, _ = await signup(make_client, "stranger")
    unlisted = await make_video(oid, visibility="unlisted")
    public = await make_video(oid)
    pl = (await stranger.post("/api/v1/playlists", json={"title": "Mine"})).json()["id"]
    assert (await stranger.put(f"/api/v1/playlists/{pl}/videos/{unlisted}")).status_code == 404
    assert (await stranger.put(f"/api/v1/playlists/{pl}/videos/{public}")).status_code == 204


# --- feed, recommendations, search (FEED-*, SRCH-*, VIS-05) ---


async def test_home_feed_lists_only_public_ready_videos_newest_first(make_client: Make) -> None:
    owner, oid = await signup(make_client, "owner")
    await make_video(oid, "old", minutes_ago=30)
    await make_video(oid, "new", minutes_ago=1)
    for kw in (
        {"visibility": "unlisted"},
        {"visibility": "private"},
        {"status": "failed"},
        {"moderation": "hidden"},
    ):
        await make_video(oid, "secret", **kw)  # type: ignore[arg-type]
    for client in (make_client(), owner):
        titles = [v["title"] for v in (await client.get("/api/v1/feed")).json()["items"]]
        assert titles == ["new", "old"]
    page = (await owner.get("/api/v1/feed", params={"limit": 1})).json()
    nxt = (
        await owner.get("/api/v1/feed", params={"limit": 1, "cursor": page["next_cursor"]})
    ).json()
    assert [page["items"][0]["title"], nxt["items"][0]["title"]] == ["new", "old"]


async def test_recommendations_are_listed_videos(make_client: Make) -> None:
    # AC: FEED-03
    _, oid = await signup(make_client, "owner")
    current = await make_video(oid, "current")
    await make_video(oid, "sibling")
    await make_video(oid, "secret", visibility="private")
    titles = [
        v["title"]
        for v in (await make_client().get(f"/api/v1/videos/{current}/recommendations")).json()
    ]
    assert titles == ["sibling"]


async def test_search_substring_typo_and_cyrillic(make_client: Make) -> None:
    # AC: SRCH-01, SRCH-02
    _, oid = await signup(make_client, "owner")
    await make_video(oid, "Как приготовить борщ")
    await make_video(oid, "Rust programming tutorial")
    await make_video(oid, "Секретный борщ", visibility="private")
    c = make_client()

    async def titles(q: str) -> list[str]:
        return [
            v["title"] for v in (await c.get("/api/v1/search", params={"q": q})).json()["items"]
        ]

    assert await titles("борщ") == ["Как приготовить борщ"]
    assert await titles("programing") == ["Rust programming tutorial"]  # typo
    assert await titles("TUTORIAL") == ["Rust programming tutorial"]


@pytest.mark.parametrize("q", ["%", "_", "'", "\\", "' OR 1=1 --", "%%%"])
async def test_search_special_characters_are_literal(make_client: Make, q: str) -> None:
    # AC: SRCH-04
    _, oid = await signup(make_client, "owner")
    await make_video(oid, "Normal title")
    r = await make_client().get("/api/v1/search", params={"q": q})
    assert r.status_code == 200 and r.json()["items"] == []


@pytest.mark.parametrize("q", ["", "   ", "x" * 101])
async def test_search_rejects_empty_and_long_queries(make_client: Make, q: str) -> None:
    # AC: SRCH-03
    assert (await make_client().get("/api/v1/search", params={"q": q})).status_code == 422


# --- studio (VID-10) ---


async def test_my_videos_lists_everything_of_mine_only(make_client: Make) -> None:
    owner, oid = await signup(make_client, "owner")
    _, other = await signup(make_client, "other")
    for kw in ({}, {"visibility": "private"}, {"status": "failed"}, {"moderation": "hidden"}):
        await make_video(oid, "mine", **kw)  # type: ignore[arg-type]
    await make_video(other, "theirs")
    items = (await owner.get("/api/v1/me/videos")).json()["items"]
    assert len(items) == 4 and {i["title"] for i in items} == {"mine"}
    hidden = next(i for i in items if i["moderation_state"] == "hidden")
    assert hidden["thumbnail_url"] is None  # MED-03: no media for hidden, even to the owner


# --- VIS-11: SQL clause == policy function on the whole matrix ---


async def test_viewable_clause_matches_can_view_video(make_client: Make) -> None:
    _, oid = await signup(make_client, "owner")
    _, friend = await signup(make_client, "friend")
    _, stranger = await signup(make_client, "stranger")
    combos = list(
        itertools.product(
            ["public", "unlisted", "private"],
            ["uploading", "processing", "ready", "failed"],
            ["ok", "hidden"],
            [False, True],  # open report: its own axis, every cell both ways (pentest F1)
        )
    )
    ids = [
        await make_video(oid, f"{v}-{s}-{m}-{r}", visibility=v, status=s, moderation=m)
        for v, s, m, r in combos
    ]
    for vid in ids:
        await sql("INSERT INTO video_access (video_id, user_id) VALUES (:v, :u)", v=vid, u=friend)
    # MOD-08: an open report opens private videos to staff.
    reported = {vid for vid, (*_, r) in zip(ids, combos, strict=True) if r}
    for vid in reported:
        await sql(
            "INSERT INTO reports (id, video_id, reporter_id, reason) "
            "VALUES (gen_random_uuid(), :v, :u, 'spam')",
            v=vid,
            u=stranger,
        )
    # A closed report changes nothing.
    await sql(
        "INSERT INTO reports (id, video_id, reporter_id, reason, status) "
        "VALUES (gen_random_uuid(), :v, :u, 'spam', 'rejected')",
        v=ids[1],
        u=stranger,
    )
    actors: dict[str, Any] = {
        "anon": None,
        "owner": SimpleNamespace(id=oid, role=UserRole.user),
        "friend": SimpleNamespace(id=friend, role=UserRole.user),
        "stranger": SimpleNamespace(id=stranger, role=UserRole.user),
        "moderator": SimpleNamespace(id=uuid.uuid4(), role=UserRole.moderator),
        "admin": SimpleNamespace(id=uuid.uuid4(), role=UserRole.admin),
    }
    async with get_engine().connect() as conn:
        rows = (await conn.execute(select(Video.__table__).where(Video.id.in_(ids)))).all()
        for name, actor in actors.items():
            in_sql = set(
                (
                    await conn.execute(
                        select(Video.id).where(
                            Video.id.in_(ids), policies.viewable_videos_clause(actor)
                        )
                    )
                ).scalars()
            )
            for row in rows:
                video: Any = row  # a Row has every attribute the policy reads
                expected = policies.can_view_video(
                    actor,
                    video,
                    is_allowed=name == "friend",
                    has_open_report=row.id in reported,
                )
                assert (row.id in in_sql) == expected, (name, row.title)


# --- review findings (stage 5) ---


async def test_video_made_unlisted_later_leaves_strangers_public_playlist(
    make_client: Make,
) -> None:
    # Security review S1 / VIS-09: unlisted videos only in their owner's playlists
    owner, oid = await signup(make_client, "owner")
    curator, _ = await signup(make_client, "curator")
    vid = await make_video(oid)
    pl = (await curator.post("/api/v1/playlists", json={"title": "Picks"})).json()["id"]
    await curator.put(f"/api/v1/playlists/{pl}/videos/{vid}")
    await owner.patch(f"/api/v1/videos/{vid}", json={"visibility": "unlisted"})
    third, _ = await signup(make_client, "third")
    for viewer in (make_client(), third):
        assert (await viewer.get(f"/api/v1/playlists/{pl}")).json()["items"] == []
    assert (await make_client().get("/api/v1/channels/curator/playlists")).json()[0][
        "videos_count"
    ] == 0
    assert (await make_client().get(f"/api/v1/videos/{vid}")).status_code == 200  # link still works


async def test_playlist_cards_use_a_constant_number_of_queries(make_client: Make) -> None:
    # Security review S2: no N+1 on the channel's playlists tab
    from sqlalchemy import event

    owner, oid = await signup(make_client, "owner")
    vid = await make_video(oid)
    for i in range(6):
        pl = (await owner.post("/api/v1/playlists", json={"title": f"P{i}"})).json()["id"]
        await owner.put(f"/api/v1/playlists/{pl}/videos/{vid}")
    statements: list[str] = []

    def count(*args: Any) -> None:
        statements.append(str(args[2]))

    sync_engine = get_engine().sync_engine
    event.listen(sync_engine, "before_cursor_execute", count)
    try:
        r = await make_client().get("/api/v1/channels/owner/playlists")
    finally:
        event.remove(sync_engine, "before_cursor_execute", count)
    assert len(r.json()) == 6 and all(p["videos_count"] == 1 for p in r.json())
    assert len(statements) <= 5, statements


async def test_reorder_requires_the_exact_set_and_is_bounded(make_client: Make) -> None:
    # Security review S3
    owner, oid = await signup(make_client, "owner")
    a, b = await make_video(oid, "A"), await make_video(oid, "B")
    pl = (await owner.post("/api/v1/playlists", json={"title": "L"})).json()["id"]
    for vid in (a, b):
        await owner.put(f"/api/v1/playlists/{pl}/videos/{vid}")
    url = f"/api/v1/playlists/{pl}/order"
    assert (await owner.put(url, json={"video_ids": [str(a)]})).status_code == 422  # partial
    assert (await owner.put(url, json={"video_ids": [str(a), str(a)]})).status_code == 422
    too_many = [str(uuid.uuid4()) for _ in range(501)]
    assert (await owner.put(url, json={"video_ids": too_many})).status_code == 422
    r = await owner.put(url, json={"video_ids": [str(b), str(a)]})
    assert [v["title"] for v in r.json()["items"]] == ["B", "A"]


async def test_rotating_user_agent_does_not_inflate_anonymous_views(make_client: Make) -> None:
    # Security review S4 / SOC-09
    _, oid = await signup(make_client, "owner")
    vid = await make_video(oid)
    anon = make_client()
    for i in range(5):
        await anon.post(f"/api/v1/videos/{vid}/view", headers={"User-Agent": f"bot-{i}"})
    assert (await counters(vid))["views_count"] == 1


@pytest.mark.parametrize(
    "cursor",
    [
        "MDAwMS0wMS0wMVQwMDowMDowMCsxNDowMHwwMDAwMDAwMC0wMDAwLTAwMDAtMDAwMC0wMDAwMDAwMDAwMDA=",
        "OTk5OS0xMi0zMVQyMzo1OTo1OS0xNDowMHwwMDAwMDAwMC0wMDAwLTAwMDAtMDAwMC0wMDAwMDAwMDAwMDA=",
        "MjAyNi0wMS0wMVQwMDowMDowMHwwMDAwMDAwMC0wMDAwLTAwMDAtMDAwMC0wMDAwMDAwMDAwMDA=",  # naive
        "!!!",
    ],
)
async def test_malformed_feed_cursors_are_422(make_client: Make, cursor: str) -> None:
    # Security review N1: never a 500
    r = await make_client().get("/api/v1/feed", params={"cursor": cursor})
    assert r.status_code == 422 and r.json()["error"]["code"] == "bad_cursor"


@pytest.mark.parametrize("cursor", ["\u00b2", "-1", "501", "abc"])
async def test_malformed_search_cursors_are_422(make_client: Make, cursor: str) -> None:
    r = await make_client().get(
        "/api/v1/search", params={"q": "a", "cursor": cursor.encode().decode("unicode_escape")}
    )
    assert r.status_code == 422


async def test_housekeeping_runs_as_the_worker_role(make_client: Make, worker_db: Any) -> None:
    # Code review: the worker's grants cover every cleanup statement
    from app.worker import __main__ as worker

    _, oid = await signup(make_client, "owner")
    vid = await make_video(oid)
    await sql(
        "INSERT INTO video_views (video_id, viewer_key, day) "
        "VALUES (:v, decode(repeat('ab', 32), 'hex'), current_date - 40)",
        v=vid,
    )
    await worker.housekeeping(worker_db)
    assert await sql("SELECT 1 FROM video_views") == []


async def test_deleting_a_root_with_live_replies_keeps_counts_right(make_client: Make) -> None:
    owner, oid = await signup(make_client, "owner")
    vid = await make_video(oid)
    root = await comment(owner, vid, "root")
    await comment(owner, vid, "reply", root["id"])
    await owner.delete(f"/api/v1/comments/{root['id']}")
    assert (await counters(vid))["comments_count"] == 1
    items = (await owner.get(f"/api/v1/videos/{vid}/comments")).json()["items"]
    assert items[0]["deleted"] is True and items[0]["replies_count"] == 1


async def test_feed_pagination_with_equal_timestamps(make_client: Make) -> None:
    _, oid = await signup(make_client, "owner")
    ids = [await make_video(oid, f"v{i}") for i in range(5)]
    await sql("UPDATE videos SET published_at = '2026-01-01T00:00:00Z'")
    seen: list[str] = []
    cursor = None
    while True:
        page = (
            await make_client().get(
                "/api/v1/feed", params={"limit": 2, **({"cursor": cursor} if cursor else {})}
            )
        ).json()
        seen += [v["id"] for v in page["items"]]
        if not (cursor := page["next_cursor"]):
            break
    assert sorted(seen) == sorted(str(i) for i in ids) and len(seen) == 5
