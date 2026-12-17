import ipaddress

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Known placeholder secrets shipped in dev config, examples and docker-compose.
# These must never be accepted when running in production.
INSECURE_SECRET_KEYS = frozenset(
    {
        "insecure-dev-secret-change-me",
        "change-me-generate-a-long-random-string",
        "dev-only-secret-change-me-please-32-bytes",
    }
)


def validate_secret_key(secret_key: str, environment: str) -> None:
    """Reject obviously insecure secrets when running in production."""
    if environment != "production":
        return
    if secret_key in INSECURE_SECRET_KEYS:
        raise RuntimeError("SECRET_KEY must be set to a custom value in production")
    if len(secret_key.encode("utf-8")) < 32:
        raise RuntimeError("SECRET_KEY must be at least 32 bytes in production")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Museum API"
    environment: str = "development"
    secret_key: str = "insecure-dev-secret-change-me"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 14
    database_url: str = "sqlite:///./museo.db"
    cors_origins: list[str] = [
        "http://localhost:3000",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]
    login_rate_limit: str = "5 per minute"
    refresh_rate_limit: str = "20 per minute"
    signup_rate_limit: str = "10 per hour"
    default_rate_limit: str = "100 per minute"
    max_failed_attempts: int = 5
    lockout_minutes: int = 15
    max_sessions_per_user: int = 10
    session_retention_days: int = 7
    audit_retention_days: int = 0
    refresh_cookie_name: str = "refresh_token"
    refresh_cookie_secure: bool = True
    refresh_cookie_samesite: str = "lax"
    force_https: bool = False
    content_security_policy: str = (
        "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
    )
    bcrypt_rounds: int = 12
    log_level: str = "INFO"
    ratelimit_storage_uri: str | None = None
    trusted_proxies: list[str] = []
    # Empty: /metrics is public. Otherwise only direct (not proxied) requests from
    # these IPs/CIDR ranges may read it.
    metrics_allowed_networks: list[str] = []
    audit_anchor_path: str | None = None
    db_pool_size: int = 5
    db_max_overflow: int = 10
    db_pool_recycle_seconds: int = 1800
    db_pool_pre_ping: bool = True

    frontend_url: str = "http://localhost:5173"
    oauth_rate_limit: str = "20 per minute"
    google_client_id: str | None = None
    google_client_secret: str | None = None
    google_redirect_uri: str = "http://localhost:8000/auth/google/callback"
    # Fixed (never client-supplied) URI where the mobile app receives the one-time
    # code after Google sign-in. Reverse-domain private-use scheme (RFC 8252 7.1).
    mobile_oauth_redirect_uri: str = "es.museo.app://oauth"
    mobile_oauth_code_ttl_seconds: int = 60

    @field_validator("trusted_proxies", "metrics_allowed_networks")
    @classmethod
    def _require_ip_or_cidr(cls, entries: list[str]) -> list[str]:
        for entry in entries:
            try:
                ipaddress.ip_network(entry, strict=False)
            except ValueError as exc:
                raise ValueError(f"{entry!r} is not an IP address or CIDR range") from exc
        return entries


settings = Settings()
