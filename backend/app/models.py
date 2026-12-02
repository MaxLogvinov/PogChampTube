"""Import every model so `Base.metadata` is complete (used by Alembic)."""

from app.core.db import Base
from app.modules.auth.models import Session
from app.modules.users.models import Channel, User

__all__ = ["Base", "Channel", "Session", "User"]
