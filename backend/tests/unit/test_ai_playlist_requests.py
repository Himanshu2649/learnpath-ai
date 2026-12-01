"""B7: what the Groq client sends for playlist grouping, and what it logs when Groq says no."""
import asyncio
import json
import logging

import httpx
import pytest

from app.ai.client import AIError, GroqProvider
from app.core.config import Settings

OK = {"id": "x", "object": "chat.completion", "created": 0, "model": "m",
      "choices": [{"index": 0, "finish_reason": "stop",
                   "message": {"role": "assistant", "content": "{\"modules\": []}"}}],
      "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}}


def provider(handler, model="openai/gpt-oss-120b"):
    settings = Settings(_env_file=None, jwt_secret="x" * 40, groq_api_key="gsk_" + "t" * 40,
                        groq_model=model, ai_max_retries=0)
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return GroqProvider(settings, http_client=client)


def sent_body(task, model="openai/gpt-oss-120b"):
    seen = {}
    def handler(request):
        seen.update(json.loads(request.content))
        return httpx.Response(200, json=OK)
    asyncio.run(provider(handler, model).complete_json(task=task, system="s", user="u"))
    return seen


@pytest.mark.parametrize("task", ["playlist_path", "playlist_titles"])
def test_playlist_tasks_ask_gpt_oss_for_low_reasoning(task):
    assert sent_body(task)["reasoning_effort"] == "low"


GPT_OSS = "openai/gpt-oss-120b"


@pytest.mark.parametrize("task, model", [("notes", GPT_OSS), ("path", GPT_OSS), ("quiz", GPT_OSS),
                                         ("playlist_titles", "llama-3.3-70b-versatile")])
def test_other_tasks_and_other_models_are_unchanged(task, model):
    body = sent_body(task, model)
    assert "reasoning_effort" not in body and body["max_tokens"] == 2048


def test_a_rejection_logs_groqs_error_code_never_its_message_or_generation(caplog):
    error = {"error": {"message": "Failed to validate JSON. SECRET-TITLE-TEXT",
                       "type": "invalid_request_error", "code": "json_validate_failed",
                       "failed_generation": "{\"modules\": [SECRET-TITLE-TEXT"}}
    p = provider(lambda request: httpx.Response(400, json=error))
    with caplog.at_level(logging.WARNING, logger="learnpath.ai"), pytest.raises(AIError) as raised:
        asyncio.run(p.complete_json(task="playlist_titles", system="s", user="u"))
    assert raised.value.reason == "upstream_400"
    assert "error_code=json_validate_failed,invalid_request_error" in caplog.text
    assert "SECRET-TITLE-TEXT" not in caplog.text and "Failed to validate" not in caplog.text


def test_an_unexpected_error_body_logs_a_dash_not_its_content(caplog):
    p = provider(lambda request: httpx.Response(400, text="<html>proxy error: SECRET</html>"))
    with caplog.at_level(logging.WARNING, logger="learnpath.ai"), pytest.raises(AIError):
        asyncio.run(p.complete_json(task="playlist_path", system="s", user="u"))
    assert "outcome=upstream_400" in caplog.text and "SECRET" not in caplog.text
