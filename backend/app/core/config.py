"""Application settings, read from environment variables (and backend/.env in local dev).

Secrets such as JWT_SECRET and OPENAI_API_KEY live only in the environment, never in code
(PRD §15 security: "Keep API credentials and secrets on the backend").
"""

from functools import lru_cache
from typing import Annotated

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    environment: str = Field(default="development", pattern="^(development|test|production)$")
    log_level: str = "INFO"

    # postgresql+asyncpg://user:pass@host:5432/db  (sqlite+aiosqlite:// is used by the test suite)
    database_url: str = "postgresql+asyncpg://learnpath:learnpath@localhost:5432/learnpath"

    # JWT: the secret has no default on purpose. The app refuses to start without one.
    jwt_secret: str = Field(min_length=32)
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = Field(default=60, ge=5, le=60 * 24)

    # Comma-separated list in the environment, e.g. "http://localhost:5173,http://localhost:3000"
    # NoDecode: don't try to parse the env value as JSON first; split_origins handles it.
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:5173"]

    # AI + transcripts (used from Phase 5)
    openai_api_key: str | None = None
    openai_model: str = "gpt-4o-mini"
    openai_timeout_seconds: float = 30.0
    openai_max_retries: int = 2

    @field_validator("cors_origins", mode="before")
    @classmethod
    def split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value


@lru_cache
def get_settings() -> Settings:
    """One Settings object per process. Tests clear this cache to swap configuration."""
    return Settings()
