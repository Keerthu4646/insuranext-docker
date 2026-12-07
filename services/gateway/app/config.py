from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_ROUTES = {
    "auth": "http://auth-service:8000",
    "customers": "http://customer-service:8000",
    "quotes": "http://policy-service:8000",
    "policies": "http://policy-service:8000",
    "premium": "http://premium-service:8000",
    "payments": "http://payment-service:8000",
    "notifications": "http://notification-service:8000",
    "admin": "http://admin-service:8000",
    "documents": "http://document-service:8000",
    "claims": "http://claims-service:8000",
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    service_name: str = "api-gateway"
    environment: str = "dev"
    log_level: str = "INFO"
    tenant_id: str = "insuranext"
    routes: dict[str, str] = Field(default_factory=lambda: dict(DEFAULT_ROUTES))
    jwt_issuer: str = "insurance-auth"
    jwt_audience: str = "insurance-platform"
    jwt_public_key: str | None = None
    auth_jwks_url: str | None = "http://auth-service:8000/auth/.well-known/jwks.json"
    cors_origins: list[str] = ["http://localhost:5173", "http://localhost:3000"]
    rate_limit_per_minute: int = 300
    login_rate_limit_per_minute: int = 10
    redis_url: str | None = None
    upstream_timeout_seconds: float = 90.0  # AI answers (/documents/ask) can take tens of seconds
    max_body_bytes: int = 1_000_000
