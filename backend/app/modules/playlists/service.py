"""Playlists (PL-*). Items are filtered per viewer with `viewable_videos_clause` (VIS-07)."""

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator
from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import policies
from app.core.errors import AppError, NotFound
from app.modules.auth.schemas import ChannelBrief
from app.modules.playlists.models import Playlist, PlaylistItem, PlaylistVisibility
from app.modules.users.models import Channel, User
from app.modules.videos import service as videos
from app.modules.videos.models import Video
from app.modules.videos.presenters import VideoCard, channel_brief, video_card

MAX_ITEMS = 500
MAX_PLAYLISTS = 100

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]
Description = Annotated[str, StringConstraints(max_length=1000)]


class PlaylistIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Title
    description: Description = ""
    visibility: PlaylistVisibility = PlaylistVisibility.public


class PlaylistUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Title | None = None
    description: Description | None = None
    visibility: PlaylistVisibility | None = None

    @model_validator(mode="after")
    def _not_empty(self) -> "PlaylistUpdateIn":
        if not self.model_fields_set or any(
            getattr(self, f) is None for f in self.model_fields_set
        ):
            raise ValueError("nothing to update")
        return self


class OrderIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    video_ids: list[uuid.UUID]


class PlaylistCard(BaseModel):
    id: uuid.UUID
    title: str
    visibility: PlaylistVisibility
    videos_count: int  # visible to the viewer only (VIS-08)
    thumbnail_url: str | None
    updated_at: datetime
    contains_video: bool | None = None


class PlaylistOut(BaseModel):
    id: uuid.UUID
    title: str
    description: str
    visibility: PlaylistVisibility
    channel: ChannelBrief
    updated_at: datetime
    can_edit: bool
    items: list[VideoCard]


class PlaylistFull(AppError):
    status_code = 409
    code = "playlist_full"
    message = f"A playlist holds at most {MAX_ITEMS} videos"


class TooManyPlaylists(AppError):
    status_code = 409
    code = "too_many_playlists"
    message = f"At most {MAX_PLAYLISTS} playlists per channel"


async def _visible_items(
    db: AsyncSession, actor: User | None, playlist_id: uuid.UUID
) -> list[Video]:
    return list(
        (
            await db.scalars(
                select(Video)
                .join(PlaylistItem, PlaylistItem.video_id == Video.id)
                .where(
                    PlaylistItem.playlist_id == playlist_id, policies.viewable_videos_clause(actor)
                )
                .order_by(PlaylistItem.position, PlaylistItem.added_at)
            )
        ).all()
    )


async def _cards(
    db: AsyncSession, actor: User | None, playlists: list[Playlist], video_id: uuid.UUID | None
) -> list[PlaylistCard]:
    cards = []
    for p in playlists:
        items = await _visible_items(db, actor, p.id)
        first_playable = next(
            (
                v
                for v in items
                if policies.can_play_video(actor, v, is_allowed=True, has_open_report=False)
            ),
            None,
        )
        cards.append(
            PlaylistCard(
                id=p.id,
                title=p.title,
                visibility=p.visibility,
                videos_count=len(items),
                thumbnail_url=video_card(first_playable).thumbnail_url if first_playable else None,
                updated_at=p.updated_at,
                contains_video=None if video_id is None else any(v.id == video_id for v in items),
            )
        )
    return cards


async def _load(
    db: AsyncSession, actor: User | None, playlist_id: uuid.UUID, *, edit: bool
) -> Playlist:
    playlist = await db.get(Playlist, playlist_id, populate_existing=True)
    allowed = playlist is not None and (
        policies.can_edit_playlist(actor, playlist)
        if edit
        else policies.can_view_playlist(actor, playlist)
    )
    if playlist is None or not allowed:
        raise NotFound()  # PL-03, PL-04
    return playlist


async def create(db: AsyncSession, actor: User, data: PlaylistIn) -> PlaylistCard:
    async with db.begin():
        count = await db.scalar(
            select(func.count()).select_from(Playlist).where(Playlist.channel_id == actor.id)
        )
        if (count or 0) >= MAX_PLAYLISTS:
            raise TooManyPlaylists()
        playlist = Playlist(channel_id=actor.id, **data.model_dump())
        db.add(playlist)
        await db.flush()
        await db.refresh(playlist)
        return (await _cards(db, actor, [playlist], None))[0]


async def get(db: AsyncSession, actor: User | None, playlist_id: uuid.UUID) -> PlaylistOut:
    async with db.begin():
        playlist = await _load(db, actor, playlist_id, edit=False)
        owner = await db.get_one(Channel, playlist.channel_id)
        items = await _visible_items(db, actor, playlist.id)
        return PlaylistOut(
            id=playlist.id,
            title=playlist.title,
            description=playlist.description,
            visibility=playlist.visibility,
            channel=channel_brief(owner),
            updated_at=playlist.updated_at,
            can_edit=policies.can_edit_playlist(actor, playlist),
            items=[
                video_card(
                    v,
                    can_play=policies.can_play_video(
                        actor, v, is_allowed=True, has_open_report=False
                    ),
                )
                for v in items
            ],
        )


async def update_playlist(
    db: AsyncSession, actor: User, playlist_id: uuid.UUID, data: PlaylistUpdateIn
) -> PlaylistOut:
    async with db.begin():
        playlist = await _load(db, actor, playlist_id, edit=True)
        for field in data.model_fields_set:
            setattr(playlist, field, getattr(data, field))
    return await get(db, actor, playlist_id)


async def delete_playlist(db: AsyncSession, actor: User, playlist_id: uuid.UUID) -> None:
    async with db.begin():
        await db.delete(await _load(db, actor, playlist_id, edit=True))


async def add_video(
    db: AsyncSession, actor: User, playlist_id: uuid.UUID, video_id: uuid.UUID
) -> None:
    async with db.begin():
        playlist = await _load(db, actor, playlist_id, edit=True)
        video = await videos.require_visible(db, actor, video_id)
        if not policies.can_add_to_playlist(actor, video, can_view=True):
            raise NotFound()  # someone else's unlisted/private video (PL-02)
        # Lock the playlist row: concurrent adds get consecutive positions and respect the cap.
        await db.execute(select(Playlist.id).where(Playlist.id == playlist.id).with_for_update())
        count, last = (
            await db.execute(
                select(func.count(), func.coalesce(func.max(PlaylistItem.position), 0)).where(
                    PlaylistItem.playlist_id == playlist.id
                )
            )
        ).one()
        if count >= MAX_ITEMS:
            raise PlaylistFull()
        inserted = await db.scalar(
            insert(PlaylistItem)
            .values(playlist_id=playlist.id, video_id=video_id, position=last + 1)
            .on_conflict_do_nothing()  # adding twice is a no-op (PL-02)
            .returning(PlaylistItem.video_id)
        )
        if inserted is not None:
            playlist.updated_at = func.now()


async def remove_video(
    db: AsyncSession, actor: User, playlist_id: uuid.UUID, video_id: uuid.UUID
) -> None:
    async with db.begin():
        playlist = await _load(db, actor, playlist_id, edit=True)
        await db.execute(
            delete(PlaylistItem).where(
                PlaylistItem.playlist_id == playlist.id, PlaylistItem.video_id == video_id
            )
        )
        playlist.updated_at = func.now()


async def reorder(
    db: AsyncSession, actor: User, playlist_id: uuid.UUID, data: OrderIn
) -> PlaylistOut:
    async with db.begin():
        playlist = await _load(db, actor, playlist_id, edit=True)
        positions = {vid: i for i, vid in enumerate(data.video_ids, start=1)}
        for vid, pos in positions.items():
            await db.execute(
                update(PlaylistItem)
                .where(PlaylistItem.playlist_id == playlist.id, PlaylistItem.video_id == vid)
                .values(position=pos)
                .execution_options(synchronize_session=False)
            )
        playlist.updated_at = func.now()
    return await get(db, actor, playlist_id)


async def channel_playlists(
    db: AsyncSession, actor: User | None, handle: str
) -> list[PlaylistCard]:
    """The "Playlists" tab: public ones for visitors, all for the owner (CH-03)."""
    async with db.begin():
        channel_id = await db.scalar(select(Channel.id).where(Channel.handle == handle.lower()))
        if channel_id is None:
            raise NotFound()
        q = select(Playlist).where(Playlist.channel_id == channel_id)
        if actor is None or actor.id != channel_id:
            q = q.where(Playlist.visibility == PlaylistVisibility.public)
        playlists = list((await db.scalars(q.order_by(Playlist.updated_at.desc()))).all())
        return await _cards(db, actor, playlists, None)


async def my_playlists(
    db: AsyncSession, actor: User, video_id: uuid.UUID | None
) -> list[PlaylistCard]:
    async with db.begin():
        playlists = list(
            (
                await db.scalars(
                    select(Playlist)
                    .where(Playlist.channel_id == actor.id)
                    .order_by(Playlist.updated_at.desc())
                )
            ).all()
        )
        return await _cards(db, actor, playlists, video_id)
