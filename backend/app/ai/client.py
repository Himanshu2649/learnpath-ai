"""AI provider interface + the Groq implementation (OpenAI-compatible API).

How switching works (env-based):
    AI_PROVIDER=groq + GROQ_API_KEY set   → GroqProvider (real generation)
    AI_PROVIDER=groq + no key             → None (mock mode)
    AI_PROVIDER=mock                      → None (mock mode)
`None` means "mock mode": nothing leaves the server; every generator uses its rule-based or
sample fallback. Routes receive the provider through the `get_ai_provider` dependency, so tests
swap in a fake provider without touching the network.

Groq speaks the same HTTP API as OpenAI's /chat/completions, so we use the official `openai`
SDK and only change `base_url`, the key and the model. Groq's JSON mode guarantees *syntactically
valid JSON*, not our schema, so callers must still validate (app/ai/validation.py).

Privacy: we log the task, model, latency, token counts and outcome. Never the key (it's a
SecretStr), never prompts, never generated text.
"""

import json
import logging
import time
from dataclasses import dataclass
from functools import lru_cache
from typing import Protocol

import httpx
import openai
from openai import AsyncOpenAI

from app.core.config import Settings, get_settings

logger = logging.getLogger("learnpath.ai")


class AIError(Exception):
    """A generation attempt failed. `reason` is a short, safe code shown to clients."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class AIResult:
    data: dict
    model: str
    latency_ms: int
    total_tokens: int | None


class JSONProvider(Protocol):
    name: str
    model: str

    async def complete_json(self, *, task: str, system: str, user: str) -> AIResult: ...


class GroqProvider:
    name = "groq"

    def __init__(self, settings: Settings, http_client: httpx.AsyncClient | None = None):
        self.model = settings.groq_model
        self._max_tokens = settings.ai_max_output_tokens
        self._client = AsyncOpenAI(
            api_key=settings.groq_api_key.get_secret_value(),
            base_url=settings.groq_base_url,
            timeout=settings.ai_timeout_seconds,      # per request, including connect + read
            max_retries=settings.ai_max_retries,      # SDK retries 408/409/429/5xx + timeouts
            http_client=http_client,                  # tests inject a mock transport here
        )

    async def complete_json(self, *, task: str, system: str, user: str) -> AIResult:
        started = time.monotonic()
        try:
            response = await self._client.chat.completions.create(
                model=self.model,
                messages=[{"role": "system", "content": system},
                          {"role": "user", "content": user}],
                response_format={"type": "json_object"},   # JSON mode (not schema-enforced)
                temperature=0.2,                           # steady, factual output
                max_tokens=self._max_tokens,
            )
        except openai.APITimeoutError:
            raise self._fail(task, started, "timeout") from None
        except openai.RateLimitError:
            raise self._fail(task, started, "rate_limited") from None
        except (openai.AuthenticationError, openai.PermissionDeniedError):
            raise self._fail(task, started, "auth_failed") from None
        except openai.APIConnectionError:
            raise self._fail(task, started, "unreachable") from None
        except openai.APIStatusError as exc:
            raise self._fail(task, started, f"upstream_{exc.status_code}") from None

        choice = response.choices[0] if response.choices else None
        if choice is None or choice.finish_reason == "length":
            raise self._fail(task, started, "truncated")
        try:
            data = json.loads(choice.message.content or "")
        except json.JSONDecodeError:
            raise self._fail(task, started, "invalid_json") from None
        if not isinstance(data, dict):
            raise self._fail(task, started, "invalid_json")

        latency = int((time.monotonic() - started) * 1000)
        tokens = response.usage.total_tokens if response.usage else None
        logger.info("ai task=%s provider=groq model=%s outcome=ok latency_ms=%d tokens=%s",
                    task, self.model, latency, tokens)
        return AIResult(data=data, model=self.model, latency_ms=latency, total_tokens=tokens)

    def _fail(self, task: str, started: float, reason: str) -> AIError:
        latency = int((time.monotonic() - started) * 1000)
        logger.warning("ai task=%s provider=groq model=%s outcome=%s latency_ms=%d",
                       task, self.model, reason, latency)
        return AIError(reason)


@lru_cache
def _groq() -> GroqProvider:
    return GroqProvider(get_settings())   # one client (and connection pool) per process


def get_ai_provider() -> JSONProvider | None:
    """FastAPI dependency. None = mock mode (no key, or AI_PROVIDER=mock)."""
    return _groq() if get_settings().active_ai_provider == "groq" else None
