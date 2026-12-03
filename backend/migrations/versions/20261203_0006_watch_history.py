"""Watch history («История»).

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-03
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "watch_history",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("video_id", sa.Uuid(), nullable=False),
        sa.Column(
            "watched_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_watch_history_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["video_id"],
            ["videos.id"],
            name=op.f("fk_watch_history_video_id_videos"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", "video_id", name=op.f("pk_watch_history")),
    )
    op.create_index(
        "ix_watch_history_user_recent",
        "watch_history",
        ["user_id", sa.literal_column("watched_at DESC")],
        unique=False,
    )
    op.create_index(op.f("ix_watch_history_video_id"), "watch_history", ["video_id"], unique=False)
    # Grants: pct_api gets DML through the default privileges (init-roles.sh); the worker
    # never touches the table (rows go away with ON DELETE CASCADE, run as the owner).


def downgrade() -> None:
    op.drop_index(op.f("ix_watch_history_video_id"), table_name="watch_history")
    op.drop_index("ix_watch_history_user_recent", table_name="watch_history")
    op.drop_table("watch_history")
