from insurance_common.config import ServiceSettings


class Settings(ServiceSettings):
    service_name: str = "auth-service"
    # RS256 signing key. Required in staging/prod (from a secret store). In dev it is generated
    # once and persisted to JWT_KEY_FILE so tokens survive restarts.
    jwt_private_key: str | None = None
    jwt_key_file: str = "./.secrets/jwt_private.pem"
    jwt_kid: str = "auth-key-1"
    access_token_ttl_seconds: int = 900
    refresh_token_ttl_days: int = 7
    bcrypt_rounds: int = 12
    max_failed_logins: int = 5
    lockout_minutes: int = 15
    bootstrap_admin_email: str | None = None
    bootstrap_admin_password: str | None = None
