"""Application settings loaded from environment variables.

Secrets must never be committed. Local defaults are safe for development only.
"""

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Local-only fallback when SESSION_SECRET is unset. Never use in staging/production.
_LOCAL_SESSION_SECRET_FALLBACK = "atlas-local-dev-session-secret-not-for-production"


class Settings(BaseSettings):
    """Validated runtime configuration for the Atlas API and worker."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    app_env: Literal["local", "test", "staging", "production"] = Field(
        default="local",
        validation_alias="APP_ENV",
    )
    log_level: str = Field(default="INFO", validation_alias="LOG_LEVEL")
    web_origin: str = Field(
        default="http://localhost:3000",
        validation_alias="WEB_ORIGIN",
    )
    database_url: str = Field(
        default="postgresql+psycopg://atlas:atlas@localhost:5433/atlas",
        validation_alias="DATABASE_URL",
    )
    session_secret: str | None = Field(default=None, validation_alias="SESSION_SECRET")
    session_ttl_seconds: int = Field(
        default=60 * 60 * 24 * 7,
        validation_alias="SESSION_TTL_SECONDS",
        ge=60,
        le=60 * 60 * 24 * 90,
    )
    session_cookie_name: str = Field(
        default="atlas_session",
        validation_alias="SESSION_COOKIE_NAME",
    )
    password_min_length: int = Field(default=8, validation_alias="PASSWORD_MIN_LENGTH", ge=8)
    password_max_length: int = Field(
        default=128,
        validation_alias="PASSWORD_MAX_LENGTH",
        ge=8,
        le=256,
    )
    auth_rate_limit_attempts: int = Field(
        default=20,
        validation_alias="AUTH_RATE_LIMIT_ATTEMPTS",
        ge=1,
    )
    auth_rate_limit_window_seconds: int = Field(
        default=900,
        validation_alias="AUTH_RATE_LIMIT_WINDOW_SECONDS",
        ge=60,
    )
    instrument_search_rate_limit_attempts: int = Field(
        default=60,
        validation_alias="INSTRUMENT_SEARCH_RATE_LIMIT_ATTEMPTS",
        ge=1,
    )
    instrument_search_rate_limit_window_seconds: int = Field(
        default=60,
        validation_alias="INSTRUMENT_SEARCH_RATE_LIMIT_WINDOW_SECONDS",
        ge=1,
    )
    research_generate_rate_limit_attempts: int = Field(
        default=10,
        validation_alias="RESEARCH_GENERATE_RATE_LIMIT_ATTEMPTS",
        ge=1,
    )
    research_generate_rate_limit_window_seconds: int = Field(
        default=60,
        validation_alias="RESEARCH_GENERATE_RATE_LIMIT_WINDOW_SECONDS",
        ge=1,
    )
    # Only trust X-Forwarded-For when the API sits behind a known reverse proxy
    # that overwrites the header. Default false prevents client IP spoofing of
    # auth rate limits (Stage 11).
    trust_proxy_headers: bool = Field(
        default=False,
        validation_alias="TRUST_PROXY_HEADERS",
    )
    max_request_body_bytes: int = Field(
        default=1_048_576,
        validation_alias="MAX_REQUEST_BODY_BYTES",
        ge=1024,
        le=16_777_216,
    )
    market_data_api_key: str | None = Field(
        default=None,
        validation_alias="MARKET_DATA_API_KEY",
    )
    llm_api_key: str | None = Field(default=None, validation_alias="LLM_API_KEY")
    market_data_provider: str = Field(
        default="fake",
        validation_alias="MARKET_DATA_PROVIDER",
    )
    # Read-through quote cache TTL, in seconds, over market_data.market_quotes.
    # 0 disables the cache (current default: fixtures are free, so caching would
    # only add staleness). Raise it when a metered provider is enabled, keeping
    # it well below the 15-minute delay so the cache never widens the delay.
    market_data_quote_cache_ttl_seconds: int = Field(
        default=0,
        validation_alias="MARKET_DATA_QUOTE_CACHE_TTL_SECONDS",
        ge=0,
        le=900,
    )
    llm_provider: str = Field(default="fake", validation_alias="LLM_PROVIDER")
    # D9 deferred fallback: first-party email/password + server-side sessions.
    # Values: "password" (current), "deferred" (alias), future IdP modes TBD.
    auth_mode: str = Field(default="password", validation_alias="AUTH_MODE")
    # Postgres job queue hardening (no Redis / no extra secrets).
    # RUNNING jobs whose locked_at is older than this lease are reclaimed.
    job_running_lease_seconds: int = Field(
        default=300,
        validation_alias="JOB_RUNNING_LEASE_SECONDS",
        ge=1,
        le=86_400,
    )
    job_max_attempts: int = Field(
        default=3,
        validation_alias="JOB_MAX_ATTEMPTS",
        ge=1,
        le=20,
    )
    job_retry_backoff_base_seconds: float = Field(
        default=2.0,
        validation_alias="JOB_RETRY_BACKOFF_BASE_SECONDS",
        ge=0.0,
        le=3600.0,
    )
    job_retry_backoff_max_seconds: float = Field(
        default=60.0,
        validation_alias="JOB_RETRY_BACKOFF_MAX_SECONDS",
        ge=0.0,
        le=86_400.0,
    )

    @field_validator("log_level")
    @classmethod
    def normalize_log_level(cls, value: str) -> str:
        normalized = value.upper().strip()
        allowed = {"CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG"}
        if normalized not in allowed:
            msg = f"LOG_LEVEL must be one of {sorted(allowed)}"
            raise ValueError(msg)
        return normalized

    @field_validator("database_url")
    @classmethod
    def require_database_url(cls, value: str) -> str:
        if not value.strip():
            msg = "DATABASE_URL must not be empty"
            raise ValueError(msg)
        return value.strip()

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def is_local_or_test(self) -> bool:
        return self.app_env in {"local", "test"}

    @property
    def resolved_session_secret(self) -> str:
        """SESSION_SECRET for HMAC of session tokens. Required outside local/test."""
        if self.session_secret and self.session_secret.strip():
            return self.session_secret.strip()
        if self.is_local_or_test:
            return _LOCAL_SESSION_SECRET_FALLBACK
        msg = "SESSION_SECRET must be set when APP_ENV is staging or production"
        raise RuntimeError(msg)

    @property
    def cookie_secure(self) -> bool:
        """Secure cookie flag — required outside local/test (HTTPS-oriented)."""
        return not self.is_local_or_test


@lru_cache
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()


def clear_settings_cache() -> None:
    """Clear settings cache (tests / process reloads)."""
    get_settings.cache_clear()
