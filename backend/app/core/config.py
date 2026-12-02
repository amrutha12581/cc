"""Application settings loaded from environment variables and .env."""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


def normalize_database_url(database_url: str) -> str:
    """Select the bundled psycopg 3 driver for PostgreSQL URLs without a driver."""
    if database_url.startswith("postgres://"):
        return database_url.replace("postgres://", "postgresql+psycopg://", 1)
    if database_url.startswith("postgresql://"):
        return database_url.replace("postgresql://", "postgresql+psycopg://", 1)
    return database_url


class Settings(BaseSettings):
    """Runtime configuration for the API."""

    database_url: str = "sqlite:///./campus_care.db"
    secret_key: str = "development-only-change-me"
    access_token_minutes: int = 30
    upload_dir: Path = Path("uploads")
    ai_provider: str = "local"
    ai_timeout_seconds: float = 5.0
    llm_api_key: str = ""
    llm_api_url: str = "https://api.openai.com/v1/chat/completions"
    llm_model: str = "gpt-4o-mini"
    reassess_interval_minutes: int = 15
    priority_seriousness_weights: str = "1:0,2:10,3:25,4:45,5:65"
    priority_bonus_per_day: float = 2.0
    priority_bonus_cap: float = 20.0
    priority_medium_threshold: float = 20.0
    priority_high_threshold: float = 40.0
    priority_critical_threshold: float = 70.0
    force_password_change: bool = True
    frontend_origin: str = "http://localhost:5173"

    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[3] / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache

def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()


settings = get_settings()
