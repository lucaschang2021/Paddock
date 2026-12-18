"""Runtime settings for Paddock Event Radar service (zero hardcoded secrets)."""

from __future__ import annotations

import os
from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from paddock_service import API_VERSION, EXPECTED_MIGRATION_HEAD, SERVICE_NAME


class Settings(BaseSettings):
    """Environment-backed service configuration."""

    model_config = SettingsConfigDict(
        env_prefix="PADDOCK_",
        extra="ignore",
        case_sensitive=False,
    )

    service_name: str = SERVICE_NAME
    api_version: str = API_VERSION
    environment: str = Field(default="development")
    database_url: str = Field(default="")
    db_pool_size: int = Field(default=10, ge=1, le=50)
    db_max_overflow: int = Field(default=10, ge=0, le=50)
    log_level: str = Field(default="INFO")
    expected_migration_head: str = Field(default=EXPECTED_MIGRATION_HEAD)
    browser_dynamic_enabled: bool = Field(default=False)

    @field_validator("database_url", mode="before")
    @classmethod
    def _fallback_database_url(cls, value: object) -> str:
        raw = str(value or "").strip()
        if raw:
            return raw
        return os.environ.get("DATABASE_URL", "").strip()

    @field_validator("browser_dynamic_enabled")
    @classmethod
    def _forbid_dynamic_browser(cls, value: bool) -> bool:
        if value:
            raise ValueError(
                "BROWSER_DYNAMIC_ENABLED must remain False until WP-3 R3/R4/R5 gates pass"
            )
        return False

    def require_database_url(self) -> str:
        """Return validated async PostgreSQL URL or raise RuntimeError."""
        url = self.database_url.strip()
        if not url:
            raise RuntimeError(
                "PADDOCK_DATABASE_URL (or DATABASE_URL) is required; never embed credentials in git"
            )
        if url.startswith("postgresql://"):
            return "postgresql+asyncpg://" + url[len("postgresql://") :]
        if not url.startswith("postgresql+asyncpg://"):
            raise RuntimeError("Database URL must use postgresql+asyncpg:// scheme")
        return url


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached process settings."""
    return Settings()
