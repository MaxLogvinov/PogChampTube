"""Videos, private-video allowlist and the job queue (ADR-0003).

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-02 13:43:03.998342
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "jobs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "type",
            sa.Enum("transcode_video", "process_image", "delete_media", name="job_type"),
            nullable=False,
        ),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "status",
            sa.Enum("queued", "running", "done", "failed", name="job_status"),
            server_default="queued",
            nullable=False,
        ),
        sa.Column("attempts", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("max_attempts", sa.Integer(), server_default=sa.text("3"), nullable=False),
        sa.Column(
            "run_after", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_jobs")),
    )
    op.create_index(
        "ix_jobs_claim",
        "jobs",
        ["run_after"],
        unique=False,
        postgresql_where=sa.text("status IN ('queued', 'running')"),
    )
    op.create_table(
        "videos",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("channel_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), server_default="", nullable=False),
        sa.Column(
            "visibility",
            sa.Enum("public", "unlisted", "private", name="video_visibility"),
            server_default="public",
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.Enum("uploading", "queued", "processing", "ready", "failed", name="video_status"),
            server_default="uploading",
            nullable=False,
        ),
        sa.Column("failure_reason", sa.Text(), nullable=True),
        sa.Column(
            "moderation_state",
            sa.Enum("ok", "hidden", name="moderation_state"),
            server_default="ok",
            nullable=False,
        ),
        sa.Column("raw_key", sa.Text(), nullable=True),
        sa.Column("hls_prefix", sa.Text(), nullable=True),
        sa.Column("thumbnail_key", sa.Text(), nullable=True),
        sa.Column("duration_s", sa.Integer(), nullable=True),
        sa.Column("width", sa.Integer(), nullable=True),
        sa.Column("height", sa.Integer(), nullable=True),
        sa.Column("views_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("likes_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("dislikes_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("comments_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status <> 'ready' OR (hls_prefix IS NOT NULL AND published_at IS NOT NULL)",
            name=op.f("ck_videos_ready_has_media"),
        ),
        sa.CheckConstraint(
            "length(description) <= 5000", name=op.f("ck_videos_description_length")
        ),
        sa.CheckConstraint("length(title) BETWEEN 1 AND 100", name=op.f("ck_videos_title_length")),
        sa.CheckConstraint(
            "views_count >= 0 AND likes_count >= 0 AND dislikes_count >= 0 AND comments_count >= 0",
            name=op.f("ck_videos_counters_non_negative"),
        ),
        sa.ForeignKeyConstraint(
            ["channel_id"],
            ["channels.id"],
            name=op.f("fk_videos_channel_id_channels"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_videos")),
    )
    op.create_index(
        "ix_videos_channel",
        "videos",
        ["channel_id", sa.literal_column("created_at DESC"), sa.literal_column("id DESC")],
        unique=False,
    )
    op.create_index(
        "ix_videos_feed",
        "videos",
        [sa.literal_column("published_at DESC"), sa.literal_column("id DESC")],
        unique=False,
        postgresql_where=sa.text(
            "status = 'ready' AND visibility = 'public' AND moderation_state = 'ok'"
        ),
    )
    op.create_index(
        "ix_videos_title_trgm",
        "videos",
        [sa.literal_column("lower(title) gin_trgm_ops")],
        unique=False,
        postgresql_using="gin",
    )
    op.create_table(
        "video_access",
        sa.Column("video_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_video_access_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["video_id"],
            ["videos.id"],
            name=op.f("fk_video_access_video_id_videos"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("video_id", "user_id", name=op.f("pk_video_access")),
    )
    op.create_index(op.f("ix_video_access_user_id"), "video_access", ["user_id"], unique=False)

    # Worker grants (docs/database.md -> "Роли и права"). pct_api gets DML via default privileges.
    op.execute("GRANT SELECT, UPDATE, DELETE ON jobs TO pct_worker")
    op.execute(
        "GRANT SELECT, UPDATE (status, failure_reason, hls_prefix, thumbnail_key, raw_key, "
        "duration_s, width, height, published_at, updated_at) ON videos TO pct_worker"
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_video_access_user_id"), table_name="video_access")
    op.drop_table("video_access")
    op.drop_index("ix_videos_title_trgm", table_name="videos", postgresql_using="gin")
    op.drop_index(
        "ix_videos_feed",
        table_name="videos",
        postgresql_where=sa.text(
            "status = 'ready' AND visibility = 'public' AND moderation_state = 'ok'"
        ),
    )
    op.drop_index("ix_videos_channel", table_name="videos")
    op.drop_table("videos")
    op.drop_index(
        "ix_jobs_claim",
        table_name="jobs",
        postgresql_where=sa.text("status IN ('queued', 'running')"),
    )
    op.drop_table("jobs")
    for enum_name in (
        "video_visibility",
        "video_status",
        "moderation_state",
        "job_type",
        "job_status",
    ):
        op.execute(f"DROP TYPE IF EXISTS {enum_name}")
