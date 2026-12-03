"""Response shapes for «История»."""

from datetime import datetime

from pydantic import BaseModel

from app.modules.videos.presenters import VideoCard


class HistoryItem(BaseModel):
    video: VideoCard
    watched_at: datetime
