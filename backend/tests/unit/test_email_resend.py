"""Password-reset email through Resend (EMAIL_PROVIDER=resend): the request Resend receives,
retries that can't double-send, failures that never raise or leak, and startup checks.
No network: every call goes to an httpx.MockTransport."""
import json
import logging

import httpx
import pytest

from app.core.config import Settings, get_settings
from app.core.logging import redact
from app.services import email as email_service
from app.services.email import EmailMessage, ResendEmailSender

KEY = "re_" + "Ab3" * 10                 # the shape of a Resend key; fake
LINK = "https://learnpath-ai.pages.dev/#/reset-password?token=SECRET-TOKEN-123456"
MESSAGE = EmailMessage(to="learner@example.com", subject="Reset your LearnPath AI password",
                       text=f"Open this link: {LINK}")


@pytest.fixture
def resend_env(monkeypatch):
    monkeypatch.setenv("EMAIL_PROVIDER", "resend")
    monkeypatch.setenv("RESEND_API_KEY", KEY)
    monkeypatch.setenv("EMAIL_FROM", "LearnPath AI <no-reply@mail.example.org>")
    monkeypatch.setenv("FRONTEND_URL", "https://learnpath-ai.pages.dev")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def sender_for(responses, calls, sleeps):
    def handler(request):
        calls.append(request)
        result = responses.pop(0)
        if isinstance(result, Exception):
            raise result
        return result
    async def no_sleep(seconds):
        sleeps.append(seconds)
    return ResendEmailSender(transport=httpx.MockTransport(handler), sleep=no_sleep)


async def test_the_request_resend_receives(resend_env):
    calls, sleeps = [], []
    await sender_for([httpx.Response(200, json={"id": "e-1"})], calls, sleeps).send(MESSAGE)
    [request] = calls
    assert str(request.url) == "https://api.resend.com/emails" and request.method == "POST"
    assert request.headers["Authorization"] == f"Bearer {KEY}"
    assert len(request.headers["Idempotency-Key"]) == 36
    assert json.loads(request.content) == {
        "from": "LearnPath AI <no-reply@mail.example.org>", "to": ["learner@example.com"],
        "subject": MESSAGE.subject, "text": MESSAGE.text}
    assert sleeps == []


async def test_429_and_5xx_are_retried_with_backoff_under_one_idempotency_key(resend_env):
    calls, sleeps = [], []
    responses = [httpx.Response(429, json={"name": "rate_limit_exceeded"}),
                 httpx.ConnectError("boom"), httpx.Response(502), httpx.Response(200, json={})]
    await sender_for(responses, calls, sleeps).send(MESSAGE)
    assert len(calls) == 4 and sleeps == [1.0, 2.0, 4.0]
    assert len({c.headers["Idempotency-Key"] for c in calls}) == 1      # never a second email


async def test_a_4xx_is_not_retried_and_failure_is_logged_without_secrets(resend_env, caplog):
    calls, sleeps = [], []
    caplog.set_level(logging.INFO, logger="app.email")
    responses = [httpx.Response(403, json={"name": "validation_error",
                                           "message": f"domain not verified for {LINK}"})]
    await sender_for(responses, calls, sleeps).send(MESSAGE)      # must not raise
    assert len(calls) == 1 and sleeps == []
    text = caplog.text
    assert "NOT sent" in text and "HTTP 403 validation_error" in text
    for secret in (KEY, "SECRET-TOKEN", "learner@example.com", "domain not verified"):
        assert secret not in text


async def test_giving_up_after_the_last_retry(resend_env, caplog):
    calls, sleeps = [], []
    caplog.set_level(logging.ERROR, logger="app.email")
    await sender_for([httpx.Response(500)] * 4, calls, sleeps).send(MESSAGE)
    assert len(calls) == 4 and "after 4 attempt(s): HTTP 500" in caplog.text


def test_resend_is_selected_by_email_provider(resend_env):
    assert email_service.get_email_sender() is email_service._resend


def make(monkeypatch, **env):
    for name in ("EMAIL_PROVIDER", "RESEND_API_KEY", "EMAIL_FROM", "FRONTEND_URL"):
        monkeypatch.delenv(name, raising=False)
    return Settings(_env_file=None, jwt_secret="x" * 40, **env)


@pytest.mark.parametrize(("env", "problem"), [
    ({}, "RESEND_API_KEY is missing"),
    ({"resend_api_key": "  "}, "RESEND_API_KEY is missing"),
    ({"resend_api_key": KEY, "email_from": "LearnPath AI <no-reply@localhost>"}, "EMAIL_FROM"),
    ({"resend_api_key": KEY, "email_from": "a@mail.example.org",
      "frontend_url": "http://learnpath-ai.pages.dev"}, "FRONTEND_URL must be https"),
])
def test_startup_refuses_an_incomplete_resend_setup(monkeypatch, env, problem):
    with pytest.raises(ValueError, match=problem):
        make(monkeypatch, email_provider="resend", **env)


def test_a_complete_setup_starts_and_the_key_never_appears(monkeypatch):
    settings = make(monkeypatch, email_provider="resend", resend_api_key=KEY,
                    email_from="LearnPath AI <no-reply@mail.example.org>",
                    frontend_url="https://learnpath-ai.pages.dev", environment="production",
                    database_url="postgresql+asyncpg://u:p@db.example.com/lp",
                    cors_origins="https://learnpath-ai.pages.dev")
    line = settings.ai_diagnostics()
    assert "email provider=resend (the Resend key is present)" in line and KEY not in line
    assert KEY not in repr(settings)


def test_resend_keys_are_redacted_from_logs():
    assert redact(f"Authorization {KEY} failed") == "Authorization [REDACTED] failed"
