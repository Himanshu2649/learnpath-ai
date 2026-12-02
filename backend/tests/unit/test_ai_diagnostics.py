"""Step 11b: a safe way to see which AI provider a deployment really runs.

The startup log line and /api/health report presence and status only; the key (or any part of it)
must never appear. These tests pin that, plus the cases that make a dashboard-configured key
silently ineffective (missing, blank, or a variable name with a hidden character).
"""
import pytest

from app.core.config import Settings, get_settings

SECRET = "gsk_" + "Zq9" * 16   # looks like a key; must never be printed


def make(monkeypatch, **env):
    for name in ("AI_PROVIDER", "GROQ_API_KEY", "GROQ_API_KEY "):
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    return Settings(_env_file=None, jwt_secret="x" * 40)


def test_present_key_is_reported_as_present_never_shown(monkeypatch):
    line = make(monkeypatch, AI_PROVIDER="groq", GROQ_API_KEY=SECRET).ai_diagnostics()
    assert "active=groq" in line and "the Groq key is present" in line and "'groq'" in line
    assert SECRET not in line and SECRET[:8] not in line and "Zq9" not in line


@pytest.mark.parametrize("env, expected", [
    ({"AI_PROVIDER": "groq"}, "the Groq key is missing"),
    ({"AI_PROVIDER": "groq", "GROQ_API_KEY": "   "}, "the Groq key is blank"),
    ({"AI_PROVIDER": "mock", "GROQ_API_KEY": SECRET}, "AI_PROVIDER='mock'"),
])
def test_why_a_deployment_runs_mock_is_visible(monkeypatch, env, expected):
    line = make(monkeypatch, **env).ai_diagnostics()
    assert "active=mock" in line and expected in line
    assert SECRET not in line


def test_the_line_survives_log_redaction(monkeypatch):
    import logging

    from app.core.logging import RedactSecretsFilter
    line = make(monkeypatch, AI_PROVIDER="groq", GROQ_API_KEY=SECRET).ai_diagnostics()
    record = logging.LogRecord("learnpath", logging.INFO, __file__, 1, line, None, None)
    RedactSecretsFilter().filter(record)
    assert "the Groq key is present" in record.getMessage() and SECRET not in record.getMessage()


def test_a_variable_name_with_a_hidden_space_is_shown_escaped(monkeypatch):
    line = make(monkeypatch, AI_PROVIDER="groq", **{"GROQ_API_KEY ": SECRET}).ai_diagnostics()
    assert "the Groq key is missing" in line and "'GROQ_API_KEY '" in line
    assert SECRET not in line


async def test_health_reports_the_provider_that_actually_runs(client, monkeypatch):
    settings = get_settings()
    assert (await client.get("/api/health")).json() == {"status": "ok", "ai": "mock",
                                                        "commit": "unknown"}
    monkeypatch.setattr(settings, "ai_provider", "groq")
    monkeypatch.setattr(settings, "groq_api_key", None)
    assert (await client.get("/api/health")).json()["ai"] == "mock"      # selected but no key
    from pydantic import SecretStr
    monkeypatch.setattr(settings, "groq_api_key", SecretStr(SECRET))
    body = (await client.get("/api/health")).text
    assert '"ai":"groq"' in body and SECRET not in body
