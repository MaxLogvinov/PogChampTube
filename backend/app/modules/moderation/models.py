"""Reports and the moderation audit log (docs/database.md)."""

import enum
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, Enum, ForeignKey, Index, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, CreatedAtMixin


class ReportReason(enum.StrEnum):
    spam = "spam"
    violence = "violence"
    sexual = "sexual"
    hate = "hate"
    copyright = "copyright"
    other = "other"


class ReportStatus(enum.StrEnum):
    open = "open"
    resolved = "resolved"
    rejected = "rejected"


class Report(CreatedAtMixin, Base):
    __tablename__ = "reports"
    __table_args__ = (
        CheckConstraint("length(details) <= 1000", name="details_length"),
        # One open report per user per video (MOD-01).
        Index(
            "uq_reports_open_per_user",
            "video_id",
            "reporter_id",
            unique=True,
            postgresql_where=text("status = 'open'"),
        ),
        Index("ix_reports_queue", "status", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    video_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("videos.id", ondelete="CASCADE"), nullable=False, index=True
    )
    reporter_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    reason: Mapped[ReportReason] = mapped_column(
        Enum(ReportReason, name="report_reason"), nullable=False
    )
    details: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    status: Mapped[ReportStatus] = mapped_column(
        Enum(ReportStatus, name="report_status"),
        nullable=False,
        default=ReportStatus.open,
        server_default=ReportStatus.open.value,
    )
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ModerationAction(enum.StrEnum):
    hide_video = "hide_video"
    restore_video = "restore_video"
    ban_user = "ban_user"
    unban_user = "unban_user"
    change_role = "change_role"
    resolve_report = "resolve_report"  # reserved: hiding records resolved_reports instead
    reject_report = "reject_report"
    delete_comment = "delete_comment"
    view_video = "view_video"


class AuditEntry(CreatedAtMixin, Base):
    """Append-only: the application has no code that updates or deletes these rows (R1)."""

    __tablename__ = "moderation_actions"
    __table_args__ = (
        CheckConstraint("length(reason) <= 1000", name="reason_length"),
        Index("ix_moderation_actions_created", text("created_at DESC"), text("id DESC")),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[ModerationAction] = mapped_column(
        Enum(ModerationAction, name="moderation_action"), nullable=False
    )
    target_type: Mapped[str] = mapped_column(Text, nullable=False)  # video | user | comment
    target_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    details: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
