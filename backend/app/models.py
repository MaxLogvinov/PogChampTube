"""Import every model so `Base.metadata` is complete (used by Alembic)."""

from app.core.db import Base
from app.modules.auth.models import Session
from app.modules.users.models import Channel, User
from app.modules.videos.models import Video, VideoAccess
from app.worker.models import Job

__all__ = ["Base", "Channel", "Job", "Session", "User", "Video", "VideoAccess"]
