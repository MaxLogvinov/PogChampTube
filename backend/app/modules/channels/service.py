"""Channel pages, subscriptions and editing one's own channel (CH-*, SOC-05…08)."""

import uuid
from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator
from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import pagination, policies
from app.core.errors import AppError, NotFound
from app.core.storage import media_url
from app.modules.auth.schemas import ChannelBrief
from app.modules.subscriptions.models import Subscription
from app.modules.users.models import Channel, User
from app.modules.videos.models import Video
from app.modules.videos.presenters import VideoCard, channel_brief, video_card


class ChannelOut(BaseModel):
    id: uuid.UUID
    handle: str
    title: str
    description: str
    avatar_url: str | None
    banner_url: str | None
    subscribers_count: int
    videos_count: int  # listed videos only: never reveals private/unlisted ones (VIS-08)
    viewer_subscribed: bool
    can_edit: bool


class ChannelUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)] | None
    ) = None
    description: Annotated[str, StringConstraints(max_length=1000)] | None = None

    @model_validator(mode="after")
    def _not_empty(self) -> "ChannelUpdateIn":
        if not self.model_fields_set or any(
            getattr(self, f) is None for f in self.model_fields_set
        ):
            raise ValueError("nothing to update")
        return self


class SubscriptionOut(BaseModel):
    subscribed: bool
    subscribers_count: int


class CannotSubscribeToSelf(AppError):
    status_code = 422
    code = "cannot_subscribe_to_self"
    message = "You cannot subscribe to your own channel"


async def _by_handle(db: AsyncSession, handle: str) -> Channel:
    channel = await db.scalar(
        select(Channel)
        .where(Channel.handle == handle.lower())
        .execution_options(populate_existing=True)
    )
    if channel is None:
        raise NotFound()
    return channel


async def _is_subscribed(db: AsyncSession, actor: User | None, channel_id: uuid.UUID) -> bool:
    if actor is None:
        return False
    found = await db.scalar(
        select(Subscription.channel_id).where(
            Subscription.subscriber_id == actor.id, Subscription.channel_id == channel_id
        )
    )
    return found is not None


async def get_channel(db: AsyncSession, actor: User | None, handle: str) -> ChannelOut:
    async with db.begin():
        channel = await _by_handle(db, handle)
        videos_count = await db.scalar(
            select(func.count())
            .select_from(Video)
            .where(Video.channel_id == channel.id, policies.listed_videos_clause())
        )
        return ChannelOut(
            id=channel.id,
            handle=channel.handle,
            title=channel.title,
            description=channel.description,
            avatar_url=media_url(channel.avatar_key),
            banner_url=media_url(channel.banner_key),
            subscribers_count=channel.subscribers_count,
            videos_count=videos_count or 0,
            viewer_subscribed=await _is_subscribed(db, actor, channel.id),
            can_edit=policies.can_edit_channel(actor, channel.id),
        )


async def channel_videos(
    db: AsyncSession, handle: str, cursor: str | None, limit: int
) -> pagination.Page[VideoCard]:
    """The channel's "Videos" tab: listed videos only, for everyone (VIS-05)."""
    after = pagination.decode(cursor)
    async with db.begin():
        channel = await _by_handle(db, handle)
        q = (
            select(Video)
            .where(Video.channel_id == channel.id, policies.listed_videos_clause())
            .order_by(Video.published_at.desc(), Video.id.desc())
        )
        if after:
            q = q.where(
                or_(
                    Video.published_at < after[0],
                    and_(Video.published_at == after[0], Video.id < after[1]),
                )
            )
        rows = (await db.scalars(q.limit(limit + 1))).all()
        last = rows[limit - 1] if len(rows) > limit else None
        return pagination.Page(
            items=[video_card(v) for v in rows[:limit]],
            next_cursor=pagination.encode(last.published_at, last.id)
            if last and last.published_at
            else None,
        )


async def _set_subscription(
    db: AsyncSession, actor: User, handle: str, subscribe: bool
) -> SubscriptionOut:
    async with db.begin():
        channel = await _by_handle(db, handle)
        if channel.id == actor.id:
            raise CannotSubscribeToSelf()  # also a CHECK in the DB (SOC-06)
        if subscribe:
            changed = await db.scalar(
                insert(Subscription)
                .values(subscriber_id=actor.id, channel_id=channel.id)
                .on_conflict_do_nothing()
                .returning(Subscription.channel_id)
            )
            delta = 1
        else:
            changed = await db.scalar(
                delete(Subscription)
                .where(
                    Subscription.subscriber_id == actor.id,
                    Subscription.channel_id == channel.id,
                )
                .returning(Subscription.channel_id)
            )
            delta = -1
        if changed is not None:  # only a real change moves the counter (SOC-05, SOC-08)
            await db.execute(
                update(Channel)
                .where(Channel.id == channel.id)
                .values(subscribers_count=Channel.subscribers_count + delta)
                .execution_options(synchronize_session=False)
            )
        count = await db.scalar(select(Channel.subscribers_count).where(Channel.id == channel.id))
        return SubscriptionOut(subscribed=subscribe, subscribers_count=count or 0)


async def subscribe(db: AsyncSession, actor: User, handle: str) -> SubscriptionOut:
    return await _set_subscription(db, actor, handle, True)


async def unsubscribe(db: AsyncSession, actor: User, handle: str) -> SubscriptionOut:
    return await _set_subscription(db, actor, handle, False)


async def my_subscriptions(db: AsyncSession, actor: User) -> list[ChannelBrief]:
    async with db.begin():
        channels = (
            await db.scalars(
                select(Channel)
                .join(Subscription, Subscription.channel_id == Channel.id)
                .where(Subscription.subscriber_id == actor.id)
                .order_by(Channel.title)
                .limit(200)
            )
        ).all()
        return [channel_brief(c) for c in channels]


async def update_my_channel(db: AsyncSession, actor: User, data: ChannelUpdateIn) -> ChannelOut:
    async with db.begin():
        values = {f: getattr(data, f) for f in data.model_fields_set}  # title/description only
        await db.execute(
            update(Channel)
            .where(Channel.id == actor.id)
            .values(**values)
            .execution_options(synchronize_session=False)
        )
        handle = await db.scalar(select(Channel.handle).where(Channel.id == actor.id))
    return await get_channel(db, actor, handle or "")
