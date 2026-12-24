from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def _async_db_url(url: str) -> str:
    """Render/Heroku provide postgres://; SQLAlchemy async needs postgresql+asyncpg://."""
    if url.startswith("postgres://"):
        return "postgresql+asyncpg://" + url[len("postgres://") :]
    if url.startswith("postgresql://") and "+asyncpg" not in url:
        return url.replace("postgresql://", "postgresql+asyncpg://", 1)
    return url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    environment: str = "local"
    database_url: str = "postgresql+asyncpg://school:school@localhost:5432/school_erp"
    test_database_url: str = "postgresql+asyncpg://school:school@localhost:5432/school_erp_test"
    secret_key: str = "dev-secret-change-me"
    field_encryption_key: str = ""
    access_token_minutes: int = 15
    refresh_token_days: int = 7
    cors_origins: str = "http://localhost:5173"
    frontend_url: str = "http://localhost:5173"
    storage_dir: str = "./storage"

    email_enabled: bool = True
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_from: str = "no-reply@school.local"

    sms_provider: str = "console"

    anthropic_api_key: str = ""
    anthropic_model: str = "claude-sonnet-5-5"

    admin_email: str = "admin@school.local"
    admin_password: str = "Admin@12345"

    background_worker: bool = True
    max_failed_logins: int = 5
    lockout_minutes: int = 15
    fee_reminder_interval_days: int = 7
    fee_reminder_min_days_overdue: int = 1
    attendance_edit_window_days: int = 2
    rate_limit_enabled: bool = True
    rate_limit_auth_per_min: int = 10
    rate_limit_ai_per_min: int = 30
    rate_limit_default_per_min: int = 300

    @field_validator("database_url", "test_database_url", mode="before")
    @classmethod
    def normalize_database_url(cls, v: str) -> str:
        return _async_db_url(v) if isinstance(v, str) else v

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
