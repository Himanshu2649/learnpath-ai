"""Application settings, read from environment variables (and backend/.env in local dev).

Secrets such as JWT_SECRET and OPENAI_API_KEY live only in the environment, never in code
(PRD §15 security: "Keep API credentials and secrets on the backend").
"""

import os
from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

PLACEHOLDER_JWT_SECRET = "change-me-to-a-long-random-string-of-at-least-32-chars"  # .env.example



def _short_repr(value: str | None) -> str:
    """A non-secret switch's raw value for the startup log: repr() shows stray spaces or quotes;
    long values are not echoed."""
    if value is None:
        return "unset"
    return repr(value) if len(value) <= 12 else f"<{len(value)} characters>"

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    environment: str = Field(default="development", pattern="^(development|test|production)$")
    log_level: str = "INFO"
    # B10: /docs, /redoc and /openapi.json. Unset = on everywhere except ENVIRONMENT=production;
    # true/false overrides either way (staging runs ENVIRONMENT=production and sets API_DOCS=true).
    api_docs: bool | None = None

    # postgresql+asyncpg://user:pass@host:5432/db  (sqlite+aiosqlite:// is used by the test suite)
    database_url: str = "postgresql+asyncpg://learnpath:learnpath@localhost:5432/learnpath"

    # JWT: the secret has no default on purpose. The app refuses to start without one.
    jwt_secret: str = Field(min_length=32)
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = Field(default=60, ge=5, le=60 * 24)

    # Comma-separated list in the environment, e.g. "http://localhost:5173,http://localhost:3000"
    # NoDecode: don't try to parse the env value as JSON first; split_origins handles it.
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:5173"]

    # ---- AI generation (F1 paths, F2 notes, F4 quizzes) ----
    # "groq" uses Groq's OpenAI-compatible API *when GROQ_API_KEY is set*; otherwise, or with
    # "mock", nothing leaves the server and the rule-based generator / sample content is used.
    ai_provider: Literal["groq", "mock"] = "groq"
    # SecretStr: printing or logging the settings shows '**********', never the key.
    groq_api_key: SecretStr | None = None
    groq_model: str = "openai/gpt-oss-120b"   # change with GROQ_MODEL=... in .env
    groq_base_url: str = "https://api.groq.com/openai/v1"
    ai_timeout_seconds: float = Field(default=30.0, gt=0, le=120)
    ai_max_retries: int = Field(default=2, ge=0, le=5)   # retries on timeouts, 429 and 5xx
    ai_max_output_tokens: int = Field(default=2048, ge=256, le=8192)
    ai_rate_limit_per_minute: int = Field(default=10, ge=1)   # per user, costly operations
    # ---- Shishpal chat (Phase 1; docs/shishpal.md) ----
    # Empty = use GROQ_MODEL. Any chat model your Groq key can use.
    chat_model: str = ""
    chat_max_input_chars: int = Field(default=2000, ge=100, le=8000)      # one learner message
    chat_max_output_tokens: int = Field(default=1024, ge=128, le=4096)    # one reply
    chat_history_messages: int = Field(default=12, ge=2, le=40)           # earlier turns sent
    chat_rate_limit_per_minute: int = Field(default=6, ge=1, le=120)      # per user
    chat_daily_limit_per_user: int = Field(default=100, ge=1, le=10_000)  # per user, UTC day
    chat_daily_global_limit: int = Field(default=1000, ge=1, le=1_000_000)  # whole process
    chat_max_concurrent: int = Field(default=4, ge=1, le=64)              # AI calls at once
    chat_max_conversations: int = Field(default=50, ge=1, le=1000)        # kept per user
    # Failed logins per window (Phase 10B): per client IP + account, and per client IP.
    login_max_failures_per_account_ip: int = Field(default=5, ge=1, le=100)
    login_max_failures_per_ip: int = Field(default=20, ge=1, le=1000)
    login_window_seconds: int = Field(default=900, ge=60, le=86_400)
    # Sign-ups per client IP per window (audit S2): stops scripted account creation, which would
    # otherwise multiply the per-user AI limit and burn Argon2 CPU/RAM on a small instance.
    # Behind a proxy this needs TRUSTED_PROXY_HOPS set correctly, or every visitor shares one IP.
    register_max_per_ip: int = Field(default=10, ge=1, le=10_000)
    register_window_seconds: int = Field(default=3600, ge=60, le=86_400)
    # Invite-code joins per learner per window (tutor sharing): stops code guessing.
    join_max_per_user: int = Field(default=20, ge=1, le=10_000)
    join_window_seconds: int = Field(default=3600, ge=60, le=86_400)
    # Password reset (Phase 4, docs/password-reset.md). EMAIL_PROVIDER: "none" = reset is
    # unavailable (honest 503); "console" = MOCK delivery for development and tests only (the
    # message is kept in memory and, in development, logged); refused in production;
    # "resend" = real delivery through Resend's HTTP API (needs RESEND_API_KEY and an EMAIL_FROM
    # on a domain verified in Resend).
    email_provider: str = Field(default="none", pattern="^(none|console|resend)$")
    resend_api_key: SecretStr | None = None      # re_...; only on the server, never in the repo
    email_timeout_seconds: float = Field(default=10.0, gt=0, le=60)
    email_from: str = Field(default="LearnPath AI <no-reply@localhost>", max_length=200)
    frontend_url: str = Field(default="http://localhost:5173", max_length=300)  # reset links
    # EMAIL_PROVIDER=console only: also write each mock email to this folder (a local "mail
    # drop", since logs redact reset tokens). Empty = don't write files.
    mock_email_dir: str = Field(default="", max_length=500)
    password_reset_token_minutes: int = Field(default=30, ge=5, le=1440)
    password_reset_max_per_ip: int = Field(default=5, ge=1, le=1000)       # requests / window
    password_reset_max_per_email: int = Field(default=3, ge=1, le=100)     # emails / window
    password_reset_window_seconds: int = Field(default=3600, ge=60, le=86_400)
    # Client IP behind reverse proxies (Phase 10I hardening). 0 = ignore X-Forwarded-For and use
    # the direct connection's address (nothing to spoof). N = exactly N proxies you control append
    # to X-Forwarded-For in front of the app: the N-th entry from the right is the client.
    trusted_proxy_hops: int = Field(default=0, ge=0, le=5)
    # Read by uvicorn itself (--proxy-headers); declared here only so production refuses "*".
    forwarded_allow_ips: str = "127.0.0.1"

    # ---- Playlist import (yt-dlp) and background tasks ----
    playlist_max_videos: int = Field(default=100, ge=1, le=500)
    playlist_timeout_seconds: float = Field(default=30.0, gt=0, le=300)
    task_stale_minutes: int = Field(default=30, ge=1)   # unfinished after this → interrupted

    # ---- YouTube Data API v3 (B6): single-video titles/lengths; optional, free quota ----
    # Without a key, single videos use yt-dlp as before. Never in the frontend or the repository.
    youtube_api_key: SecretStr | None = None
    youtube_daily_unit_budget: int = Field(default=2000, ge=1, le=10_000)

    # ---- Transcripts (youtube-transcript-api) ----
    transcript_timeout_seconds: float = Field(default=15.0, gt=0, le=60)
    transcript_max_chars: int = Field(default=12000, ge=1000)   # excerpt sent to the AI

    @field_validator("api_docs", mode="before")
    @classmethod
    def blank_docs_is_unset(cls, value: object) -> object:
        if isinstance(value, str):                 # " true " from a dashboard must not stop startup
            value = value.strip()
            return value or None
        return value

    @field_validator("groq_api_key", "youtube_api_key", "resend_api_key", mode="before")
    @classmethod
    def blank_key_is_none(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value

    @model_validator(mode="after")
    def _refuse_unsafe_settings(self):
        """Fail at startup, with a clear message, instead of running insecurely."""
        if self.jwt_secret == PLACEHOLDER_JWT_SECRET:
            raise ValueError("JWT_SECRET is still the placeholder from .env.example. Generate "
                             "one: python -c \"import secrets; print(secrets.token_urlsafe(48))\"")
        if self.email_provider == "resend":
            problems = []
            if not self.resend_api_key:
                problems.append("RESEND_API_KEY is missing")
            if "localhost" in self.email_from or "@" not in self.email_from:
                problems.append("EMAIL_FROM must be an address on your Resend-verified domain, "
                                "e.g. 'LearnPath AI <no-reply@mail.example.org>'")
            if not self.frontend_url.startswith(("https://", "http://localhost",
                                                 "http://127.0.0.1")):
                problems.append("FRONTEND_URL must be https (reset links go to real inboxes)")
            if problems:
                raise ValueError("EMAIL_PROVIDER=resend: " + "; ".join(problems))
        if self.environment == "production":
            problems = []
            if self.database_url.startswith("sqlite"):
                problems.append("DATABASE_URL must be PostgreSQL in production")
            if "*" in self.cors_origins:
                problems.append("CORS_ORIGINS can't be * in production; list your frontend")
            insecure = [o for o in self.cors_origins if o.startswith("http://")
                        and not o.startswith(("http://localhost", "http://127.0.0.1"))]
            if insecure:
                problems.append(f"CORS_ORIGINS must use https in production: {insecure}")
            if "*" in [ip.strip() for ip in self.forwarded_allow_ips.split(",")]:
                problems.append("FORWARDED_ALLOW_IPS can't be * in production: callers could forge "
                                "their IP and bypass the login limits; use TRUSTED_PROXY_HOPS")
            if self.email_provider == "console":
                problems.append("EMAIL_PROVIDER=console is a development mock; it can't send "
                                "real email in production")
            if problems:
                raise ValueError("Unsafe production settings: " + "; ".join(problems))
        return self

    @property
    def docs_enabled(self) -> bool:
        return self.api_docs if self.api_docs is not None else self.environment != "production"

    @property
    def active_ai_provider(self) -> Literal["groq", "mock"]:
        """What actually runs: Groq only if it's selected *and* a key is present."""
        return "groq" if self.ai_provider == "groq" and self.groq_api_key else "mock"

    def ai_diagnostics(self) -> str:
        """One safe line for the startup log: presence only, never a key or any part of it.
        Variable NAMES containing GROQ are shown with repr() so a stray space or invisible
        character in a dashboard-entered name becomes visible."""
        raw = os.environ.get("GROQ_API_KEY")
        key = "missing" if raw is None else ("blank" if not raw.strip() else "present")
        names = sorted(repr(n) for n in os.environ if "GROQ" in n.upper())
        youtube = "present" if self.youtube_api_key else "missing"
        return (f"ai provider active={self.active_ai_provider} AI_PROVIDER={self.ai_provider!r} "
                f"(the Groq key is {key}) groq-like variable names {names} model {self.groq_model}"
                f" (the YouTube key is {youtube}) api docs {'on' if self.docs_enabled else 'off'}"
                f" (API_DOCS={_short_repr(os.environ.get('API_DOCS'))},"
                f" ENVIRONMENT={self.environment!r})"
                f" email provider={self.email_provider}"
                f" (the Resend key is {'present' if self.resend_api_key else 'missing'})")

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
