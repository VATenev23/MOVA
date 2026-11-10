"""Settings from environment variables (and a local .env file, never committed)."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # The default matches compose.yaml's database for local development only.
    # 127.0.0.1, not localhost: on Windows localhost tries IPv6 (::1) first and
    # waits about a minute, because compose binds the port to 127.0.0.1 only.
    database_url: str = "postgresql+psycopg://mova:mova-local-dev@127.0.0.1:5432/mova"

    # Worker leases (brief §12.3): starting values, to tune after measuring.
    # A worker that misses heartbeats for lease_seconds loses the job.
    lease_seconds: int = 45
    heartbeat_seconds: int = 10

    # Login sessions (brief §14). cookie_secure must be true behind HTTPS in
    # production; it is false here only because local development is plain http.
    session_hours: int = 12
    cookie_secure: bool = False

    # Read-only share links (brief §10.5): how long a new link works.
    share_days: int = 30

    # Job inputs and uploaded results (storage.py). Relative to where the API runs.
    storage_dir: str = "storage"
    max_artifact_bytes: int = 50 * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()
