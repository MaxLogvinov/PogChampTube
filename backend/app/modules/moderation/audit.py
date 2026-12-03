"""Write to the moderation audit log — always inside the transaction of the action itself,
so an action and its audit entry commit or roll back together (MOD-07, threat R1)."""

import uuid
from typing import Any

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
