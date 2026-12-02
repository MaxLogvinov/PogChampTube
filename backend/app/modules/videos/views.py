"""View counting (SOC-09): one view per viewer per day, deduplicated in video_views.

The viewer key is an HMAC with a server secret — of the user id for signed-in viewers, of
(ip, user agent, day) for anonymous ones — so the table never stores IPs (database.md).
"""

import hashlib
import hmac
import uuid
from datetime import UTC, datetime

from sqlalchemy import update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import NotFound
from app.modules.users.models import User
from app.modules.videos import service as videos
from app.modules.videos.models import Video, VideoView

MIN_SECRET_LEN = 32


def viewer_key(actor: User | None, ip: str | None, day: str) -> bytes:
    """Anonymous viewers are keyed by IP only: the User-Agent is client-controlled, so
    including it would let one IP inflate views by rotating it. Several people behind one
    NAT count as one viewer per day — the accepted trade-off."""
    secret = get_settings().view_key_secret.get_secret_value()
    if len(secret) < MIN_SECRET_LEN:  # an empty key would make IP keys brute-forceable
        raise RuntimeError("VIEW_KEY_SECRET is not configured")
    material = f"u:{actor.id}" if actor else f"a:{ip or '-'}|{day}"
    return hmac.new(secret.encode(), material.encode(), hashlib.sha256).digest()


async def record_view(
    db: AsyncSession, actor: User | None, video_id: uuid.UUID, ip: str | None
) -> None:
    today = datetime.now(UTC).date()
    async with db.begin():
        video = await videos.load(db, video_id)
        can_view, can_play = await videos.access(db, actor, video) if video else (False, False)
        if not can_view:
            raise NotFound()  # VIS-04
        if not can_play:  # nothing was played (e.g. the owner on a processing video)
            return
        inserted = await db.scalar(
            insert(VideoView)
            .values(
                video_id=video_id,
                viewer_key=viewer_key(actor, ip, today.isoformat()),
                day=today,
            )
            .on_conflict_do_nothing()
            .returning(VideoView.video_id)
        )
        if inserted is not None:  # first view of this viewer today: count it (invariant 8)
            await db.execute(
                update(Video)
                .where(Video.id == video_id)
                .values(views_count=Video.views_count + 1)
                .execution_options(synchronize_session=False)
            )
