"""Settings from environment variables (and a local .env file, never committed)."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # The default matches compose.yaml's database for local development only.
    # 127.0.0.1, not localhost: on Windows localhost tries IPv6 (::1) first and
    # waits about a minute, because compose binds the port to 127.0.0.1 only.
    database_url: str = "postgresql+psycopg://mova:mova-local-dev@127.0.0.1:5432/mova"


@lru_cache
def get_settings() -> Settings:
    return Settings()
