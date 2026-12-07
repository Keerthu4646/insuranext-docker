"""Base settings shared by all services. Values come from environment variables only."""

from __future__ import annotations

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class ServiceSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    service_name: str = "service"
    service_version: str = "1.0.0"
    environment: str = "dev"  # dev | staging | prod | test
    tenant_id: str = "insuranext"
    log_level: str = "INFO"

    # Persistence
    database_url: str = "sqlite:///./local.db"
    db_auto_create: bool = False  # tests / local only; prod uses Alembic migrations
    db_pool_size: int = 5

    # Events
    redis_url: str | None = None  # None => in-memory bus (single process only)
    event_stream: str = "insurance.events"
    workers_enabled: bool = True
    outbox_poll_seconds: float = 1.0

    # JWT verification (RS256). Either a static public key or the auth service JWKS URL.
    jwt_issuer: str = "insurance-auth"
    jwt_audience: str = "insurance-platform"
    jwt_public_key: str | None = None
    auth_jwks_url: str | None = None

    cors_origins: list[str] = []
    max_body_bytes: int = 1_000_000

    @field_validator("jwt_public_key")
    @classmethod
    def _unescape_newlines(cls, v: str | None) -> str | None:
        # Allows PEMs passed as single-line env vars with literal "\n".
        return v.replace("\\n", "\n") if v else v

    @property
    def is_prod(self) -> bool:
        return self.environment == "prod"
