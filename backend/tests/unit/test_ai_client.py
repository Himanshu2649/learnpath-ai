"""The real GroqProvider + openai SDK, against a fake HTTP server (httpx.MockTransport)."""

import json
import logging

import httpx
import pytest

from app.ai.client import AIError, GroqProvider, get_ai_provider
from app.core.config import Settings, get_settings

KEY = "gsk_test_" + "a" * 40
SECRET_PROMPT = "PRIVATE-TRANSCRIPT-TEXT"


def settings(**extra) -> Settings:
    return Settings(jwt_secret="x" * 40, ai_provider="groq", groq_api_key=KEY,
                    ai_max_retries=1, **extra)


def completion(content: str, finish_reason: str = "stop") -> dict:
    return {"id": "c1", "object": "chat.completion", "created": 0, "model": "llama",
            "choices": [{"index": 0, "finish_reason": finish_reason,
                         "message": {"role": "assistant", "content": content}}],
            "usage": {"prompt_tokens": 5, "completion_tokens": 5, "total_tokens": 10}}


def provider_with(handler, **extra) -> tuple[GroqProvider, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def record(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    provider = GroqProvider(settings(**extra),
                            http_client=httpx.AsyncClient(transport=httpx.MockTransport(record)))
    provider._client._calculate_retry_timeout = lambda *a, **k: 0   # no backoff waits in tests
    return provider, seen


async def call(provider: GroqProvider):
    return await provider.complete_json(task="notes", system="Write notes.",
                                        user=SECRET_PROMPT)


async def test_success_sends_an_openai_style_request_to_groq(caplog):
    provider, seen = provider_with(lambda r: httpx.Response(200, json=completion('{"ok": 1}')))
    with caplog.at_level(logging.INFO):
        result = await call(provider)
    assert result.data == {"ok": 1} and result.total_tokens == 10
    request = seen[0]
    assert str(request.url) == "https://api.groq.com/openai/v1/chat/completions"
    assert request.headers["authorization"] == f"Bearer {KEY}"
    body = json.loads(request.content)
    assert body["model"] == "openai/gpt-oss-120b"
    assert body["response_format"] == {"type": "json_object"}
    assert [m["role"] for m in body["messages"]] == ["system", "user"]
    assert "outcome=ok" in caplog.text
    assert KEY not in caplog.text and SECRET_PROMPT not in caplog.text   # never logged


async def test_model_comes_from_settings():
    provider, seen = provider_with(lambda r: httpx.Response(200, json=completion("{}")),
                                   groq_model="llama-3.1-8b-instant")
    await call(provider)
    assert json.loads(seen[0].content)["model"] == "llama-3.1-8b-instant"


@pytest.mark.parametrize("content, reason", [
    ("not json at all", "invalid_json"),
    ('["a", "list"]', "invalid_json"),
    ("", "invalid_json"),
])
async def test_bad_json_is_an_error(content, reason):
    provider, _ = provider_with(lambda r: httpx.Response(200, json=completion(content)))
    with pytest.raises(AIError) as error:
        await call(provider)
    assert error.value.reason == reason


async def test_truncated_output_is_an_error():
    provider, _ = provider_with(lambda r: httpx.Response(200, json=completion('{"a"', "length")))
    with pytest.raises(AIError, match="truncated"):
        await call(provider)


@pytest.mark.parametrize("status, reason, attempts", [
    (429, "rate_limited", 2),     # retried once (ai_max_retries=1), then given up
    (500, "upstream_500", 2),
    (503, "upstream_503", 2),
    (401, "auth_failed", 1),      # not retried: a bad key won't fix itself
    (400, "upstream_400", 1),
])
async def test_http_errors_are_mapped_and_retried(status, reason, attempts, caplog):
    provider, seen = provider_with(
        lambda r: httpx.Response(status, json={"error": {"message": "nope"}}))
    with pytest.raises(AIError) as error:
        await call(provider)
    assert error.value.reason == reason and len(seen) == attempts
    assert KEY not in caplog.text


async def test_retry_then_success():
    responses = iter([httpx.Response(503, json={}), httpx.Response(200, json=completion("{}"))])
    provider, seen = provider_with(lambda r: next(responses))
    assert (await call(provider)).data == {} and len(seen) == 2


@pytest.mark.parametrize("exception, reason", [
    (httpx.ReadTimeout("slow"), "timeout"),
    (httpx.ConnectError("down"), "unreachable"),
])
async def test_network_failures(exception, reason):
    def fail(request):
        raise exception

    provider, seen = provider_with(fail)
    with pytest.raises(AIError) as error:
        await call(provider)
    assert error.value.reason == reason and len(seen) == 2


@pytest.mark.parametrize("env, expected", [
    ({"AI_PROVIDER": "groq", "GROQ_API_KEY": KEY}, "groq"),
    ({"AI_PROVIDER": "groq", "GROQ_API_KEY": ""}, "mock"),      # no key → mock mode
    ({"AI_PROVIDER": "groq", "GROQ_API_KEY": "   "}, "mock"),
    ({"AI_PROVIDER": "mock", "GROQ_API_KEY": KEY}, "mock"),     # explicitly off
])
def test_env_based_switching(monkeypatch, env, expected):
    from app.ai import client

    for name, value in env.items():
        monkeypatch.setenv(name, value)
    get_settings.cache_clear()
    client._groq.cache_clear()
    try:
        assert get_settings().active_ai_provider == expected
        provider = get_ai_provider()
        assert (provider.name if provider else "mock") == expected
    finally:
        get_settings.cache_clear()
        client._groq.cache_clear()


def test_key_never_appears_in_settings_repr():
    assert KEY not in repr(settings()) and KEY not in str(settings().model_dump())
