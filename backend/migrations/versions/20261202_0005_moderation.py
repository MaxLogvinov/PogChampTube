"""Reports and the moderation audit log.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-02 23:40:04.975123
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "moderation_actions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=True),
        sa.Column(
            "action",
            sa.Enum(
                "hide_video",
                "restore_video",
                "ban_user",
                "unban_user",
                "change_role",
                "resolve_report",
                "reject_report",
                "delete_comment",
                "view_video",
                name="moderation_action",
            ),
            nullable=False,
        ),
        sa.Column("target_type", sa.Text(), nullable=False),
        sa.Column("target_id", sa.Uuid(), nullable=False),
        sa.Column("reason", sa.Text(), server_default="", nullable=False),
        sa.Column(
            "details",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "length(reason) <= 1000", name=op.f("ck_moderation_actions_reason_length")
        ),
        sa.ForeignKeyConstraint(
            ["actor_id"],
            ["users.id"],
            name=op.f("fk_moderation_actions_actor_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_moderation_actions")),
    )
    op.create_index(
        "ix_moderation_actions_created",
        "moderation_actions",
        [sa.literal_column("created_at DESC"), sa.literal_column("id DESC")],
        unique=False,
    )
    op.create_table(
        "reports",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("video_id", sa.Uuid(), nullable=False),
        sa.Column("reporter_id", sa.Uuid(), nullable=False),
        sa.Column(
            "reason",
            sa.Enum(
                "spam", "violence", "sexual", "hate", "copyright", "other", name="report_reason"
            ),
            nullable=False,
        ),
        sa.Column("details", sa.Text(), server_default="", nullable=False),
        sa.Column(
            "status",
            sa.Enum("open", "resolved", "rejected", name="report_status"),
            server_default="open",
            nullable=False,
        ),
        sa.Column("resolved_by", sa.Uuid(), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("length(details) <= 1000", name=op.f("ck_reports_details_length")),
        sa.ForeignKeyConstraint(
            ["reporter_id"],
            ["users.id"],
            name=op.f("fk_reports_reporter_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["resolved_by"],
            ["users.id"],
            name=op.f("fk_reports_resolved_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["video_id"], ["videos.id"], name=op.f("fk_reports_video_id_videos"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_reports")),
    )
    op.create_index("ix_reports_queue", "reports", ["status", "created_at"], unique=False)
    op.create_index(op.f("ix_reports_video_id"), "reports", ["video_id"], unique=False)
    op.create_index(
        "uq_reports_open_per_user",
        "reports",
        ["video_id", "reporter_id"],
        unique=True,
        postgresql_where=sa.text("status = 'open'"),
    )
    # The audit log is append-only for the application (threat R1): the API role may only
    # add and read entries. ON DELETE SET NULL still works: referential actions run as owner.
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON moderation_actions FROM pct_api")


def downgrade() -> None:
    op.drop_index(
        "uq_reports_open_per_user",
        table_name="reports",
        postgresql_where=sa.text("status = 'open'"),
    )
    op.drop_index(op.f("ix_reports_video_id"), table_name="reports")
    op.drop_index("ix_reports_queue", table_name="reports")
    op.drop_table("reports")
    op.drop_index("ix_moderation_actions_created", table_name="moderation_actions")
    op.drop_table("moderation_actions")
    for enum_name in ("report_reason", "report_status", "moderation_action"):
        op.execute(f"DROP TYPE IF EXISTS {enum_name}")
