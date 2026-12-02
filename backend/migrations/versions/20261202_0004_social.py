"""Social layer: reactions, comments, subscriptions, playlists, views, image uploads.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-02 15:34:47.300395
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "playlists",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("channel_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), server_default="", nullable=False),
        sa.Column(
            "visibility",
            sa.Enum("public", "unlisted", "private", name="playlist_visibility"),
            server_default="public",
            nullable=False,
        ),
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
            "length(description) <= 1000", name=op.f("ck_playlists_description_length")
        ),
        sa.CheckConstraint(
            "length(title) BETWEEN 1 AND 150", name=op.f("ck_playlists_title_length")
        ),
        sa.ForeignKeyConstraint(
            ["channel_id"],
            ["channels.id"],
            name=op.f("fk_playlists_channel_id_channels"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_playlists")),
    )
    op.create_index(op.f("ix_playlists_channel_id"), "playlists", ["channel_id"], unique=False)
    op.create_table(
        "subscriptions",
        sa.Column("subscriber_id", sa.Uuid(), nullable=False),
        sa.Column("channel_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("subscriber_id <> channel_id", name=op.f("ck_subscriptions_not_self")),
        sa.ForeignKeyConstraint(
            ["channel_id"],
            ["channels.id"],
            name=op.f("fk_subscriptions_channel_id_channels"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["subscriber_id"],
            ["users.id"],
            name=op.f("fk_subscriptions_subscriber_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("subscriber_id", "channel_id", name=op.f("pk_subscriptions")),
    )
    op.create_index(
        op.f("ix_subscriptions_channel_id"), "subscriptions", ["channel_id"], unique=False
    )
    op.create_table(
        "comments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("video_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("parent_id", sa.Uuid(), nullable=True),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("length(body) BETWEEN 1 AND 2000", name=op.f("ck_comments_body_length")),
        sa.ForeignKeyConstraint(
            ["parent_id"],
            ["comments.id"],
            name=op.f("fk_comments_parent_id_comments"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_comments_user_id_users"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["video_id"],
            ["videos.id"],
            name=op.f("fk_comments_video_id_videos"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_comments")),
    )
    op.create_index(
        "ix_comments_replies", "comments", ["parent_id", "created_at", "id"], unique=False
    )
    op.create_index(
        "ix_comments_roots",
        "comments",
        ["video_id", sa.literal_column("created_at DESC"), sa.literal_column("id DESC")],
        unique=False,
        postgresql_where=sa.text("parent_id IS NULL"),
    )
    op.create_index(op.f("ix_comments_user_id"), "comments", ["user_id"], unique=False)
    op.create_table(
        "image_uploads",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "purpose",
            sa.Enum("avatar", "banner", "thumbnail", name="image_purpose"),
            nullable=False,
        ),
        sa.Column("video_id", sa.Uuid(), nullable=True),
        sa.Column("raw_key", sa.Text(), nullable=False),
        sa.Column(
            "status",
            sa.Enum("pending", "processing", "done", "failed", name="image_upload_status"),
            server_default="pending",
            nullable=False,
        ),
        sa.Column("failure_reason", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(purpose = 'thumbnail') = (video_id IS NOT NULL)",
            name=op.f("ck_image_uploads_thumbnail_has_video"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_image_uploads_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["video_id"],
            ["videos.id"],
            name=op.f("fk_image_uploads_video_id_videos"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_image_uploads")),
    )
    op.create_index(op.f("ix_image_uploads_user_id"), "image_uploads", ["user_id"], unique=False)
    op.create_index(op.f("ix_image_uploads_video_id"), "image_uploads", ["video_id"], unique=False)
    op.create_table(
        "playlist_items",
        sa.Column("playlist_id", sa.Uuid(), nullable=False),
        sa.Column("video_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column(
            "added_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["playlist_id"],
            ["playlists.id"],
            name=op.f("fk_playlist_items_playlist_id_playlists"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["video_id"],
            ["videos.id"],
            name=op.f("fk_playlist_items_video_id_videos"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("playlist_id", "video_id", name=op.f("pk_playlist_items")),
    )
    op.create_index(
        "ix_playlist_items_order", "playlist_items", ["playlist_id", "position"], unique=False
    )
    op.create_index(
        op.f("ix_playlist_items_video_id"), "playlist_items", ["video_id"], unique=False
    )
    op.create_table(
        "video_reactions",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("video_id", sa.Uuid(), nullable=False),
        sa.Column("value", sa.SmallInteger(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "value IN (-1, 1)", name=op.f("ck_video_reactions_value_is_like_or_dislike")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_video_reactions_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["video_id"],
            ["videos.id"],
            name=op.f("fk_video_reactions_video_id_videos"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", "video_id", name=op.f("pk_video_reactions")),
    )
    op.create_index(
        op.f("ix_video_reactions_video_id"), "video_reactions", ["video_id"], unique=False
    )
    op.create_table(
        "video_views",
        sa.Column("video_id", sa.Uuid(), nullable=False),
        sa.Column("viewer_key", sa.LargeBinary(length=32), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.ForeignKeyConstraint(
            ["video_id"],
            ["videos.id"],
            name=op.f("fk_video_views_video_id_videos"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("video_id", "viewer_key", "day", name=op.f("pk_video_views")),
    )
    op.create_index(op.f("ix_video_views_day"), "video_views", ["day"], unique=False)

    op.create_index(
        "ix_videos_channel_listed",
        "videos",
        ["channel_id", sa.literal_column("published_at DESC"), sa.literal_column("id DESC")],
        unique=False,
        postgresql_where=sa.text(
            "status = 'ready' AND visibility = 'public' AND moderation_state = 'ok'"
        ),
    )

    # Worker grants (docs/database.md -> "Роли и права"). pct_api gets DML via default privileges.
    op.execute("GRANT SELECT, UPDATE (status, failure_reason) ON image_uploads TO pct_worker")
    op.execute("GRANT SELECT (day), DELETE ON video_views TO pct_worker")


def downgrade() -> None:
    op.drop_index("ix_videos_channel_listed", table_name="videos")
    op.drop_index(op.f("ix_video_views_day"), table_name="video_views")
    op.drop_table("video_views")
    op.drop_index(op.f("ix_video_reactions_video_id"), table_name="video_reactions")
    op.drop_table("video_reactions")
    op.drop_index(op.f("ix_playlist_items_video_id"), table_name="playlist_items")
    op.drop_index("ix_playlist_items_order", table_name="playlist_items")
    op.drop_table("playlist_items")
    op.drop_index(op.f("ix_image_uploads_video_id"), table_name="image_uploads")
    op.drop_index(op.f("ix_image_uploads_user_id"), table_name="image_uploads")
    op.drop_table("image_uploads")
    op.drop_index(op.f("ix_comments_user_id"), table_name="comments")
    op.drop_index(
        "ix_comments_roots", table_name="comments", postgresql_where=sa.text("parent_id IS NULL")
    )
    op.drop_index("ix_comments_replies", table_name="comments")
    op.drop_table("comments")
    op.drop_index(op.f("ix_subscriptions_channel_id"), table_name="subscriptions")
    op.drop_table("subscriptions")
    op.drop_index(op.f("ix_playlists_channel_id"), table_name="playlists")
    op.drop_table("playlists")
    for enum_name in ("playlist_visibility", "image_purpose", "image_upload_status"):
        op.execute(f"DROP TYPE IF EXISTS {enum_name}")
