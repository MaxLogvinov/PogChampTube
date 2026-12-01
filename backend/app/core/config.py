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


@lru_cache
def get_settings() -> Settings:
    return Settings()
