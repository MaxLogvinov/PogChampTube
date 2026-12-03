"""Import every model so `Base.metadata` is complete (used by Alembic)."""

from app.core.db import Base
from app.modules.auth.models import Session
from app.modules.comments.models import Comment
from app.modules.images.models import ImageUpload
from app.modules.moderation.models import AuditEntry, Report
from app.modules.playlists.models import Playlist, PlaylistItem
from app.modules.reactions.models import VideoReaction
from app.modules.subscriptions.models import Subscription
from app.modules.users.models import Channel, User
from app.modules.videos.models import Video, VideoAccess, VideoView, WatchHistory
from app.worker.models import Job

__all__ = [
    "AuditEntry",
    "Base",
    "Channel",
    "Comment",
    "ImageUpload",
    "Job",
    "Playlist",
    "PlaylistItem",
    "Report",
    "Session",
    "Subscription",
    "User",
    "Video",
    "VideoAccess",
    "VideoReaction",
    "VideoView",
    "WatchHistory",
]
