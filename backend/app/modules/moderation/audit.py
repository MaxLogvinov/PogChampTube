"""Write to the moderation audit log — always inside the transaction of the action itself,
so an action and its audit entry commit or roll back together (MOD-07, threat R1)."""

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.moderation.models import AuditEntry, ModerationAction
from app.modules.users.models import User


def record(
    db: AsyncSession,
    actor: User,
    action: ModerationAction,
    target_type: str,
    target_id: uuid.UUID,
    *,
    reason: str = "",
    details: dict[str, Any] | None = None,
) -> None:
    db.add(
        AuditEntry(
            actor_id=actor.id,
            action=action,
            target_type=target_type,
            target_id=target_id,
            reason=reason[:1000],
            details=details or {},
        )
    )


VIEW_DEDUP = timedelta(minutes=10)


async def record_view(db: AsyncSession, actor: User, video_id: uuid.UUID) -> None:
    """`view_video` (MOD-08), at most once per staff member and video per 10 minutes: page
    refetches (window focus, cache invalidation) must not flood the log."""
    recent = await db.scalar(
        select(AuditEntry.id)
        .where(
            AuditEntry.actor_id == actor.id,
            AuditEntry.action == ModerationAction.view_video,
            AuditEntry.target_id == video_id,
            AuditEntry.created_at > func.now() - VIEW_DEDUP,
        )
        .limit(1)
    )
    if recent is None:
        record(db, actor, ModerationAction.view_video, "video", video_id)
