"""Application settings. Values come only from the environment (see .env.example)."""

from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=None, extra="ignore", frozen=True)

    database_url: SecretStr
    public_origin: str

    s3_endpoint_url: str = "http://garage:3900"
    s3_region: str = "garage"
    s3_access_key_id: str
    s3_secret_access_key: SecretStr
    s3_bucket_raw: str = "raw"
    s3_bucket_media: str = "media"

    # HMAC key for view de-duplication (video_views.viewer_key).
    view_key_secret: SecretStr = SecretStr("")

    # Upload and processing limits (docs/plan.md, ADR-0007).
    max_upload_bytes: int = 2 * 1024**3
    upload_policy_ttl_s: int = 3600
    max_pending_uploads: int = 10  # videos in `uploading` created in the last 24 h (UPL-09)
    max_in_flight: int = 3  # videos queued or processing per user: one account can't hog the worker
    max_duration_s: int = 3600
    max_dimension_px: int = 4096
    max_fps: float = 60.0
    media_url_ttl_s: int = 60  # presigned GET handed to nginx by media-auth (ADR-0008)

    # Worker.
    worker_scratch_dir: str = "/work"
    worker_poll_interval_s: float = 2.0
    transcode_timeout_s: int = 3 * 3600


@lru_cache
def get_settings() -> Settings:
    return Settings()
