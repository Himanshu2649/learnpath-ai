"""B10 (API documentation off in production by default) and the running commit in /api/health."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from app.core.config import Settings
from app.core.version import running_commit

BACKEND = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("environment, api_docs, enabled", [
    ("development", None, True), ("test", None, True), ("production", None, False),
    ("production", "true", True), ("development", "false", False), ("production", "", False),
    ("production", "1", True), ("production", "0", False), ("production", " true ", True),
])
def test_docs_setting(monkeypatch, environment, api_docs, enabled):
    monkeypatch.delenv("API_DOCS", raising=False)
    if api_docs is not None:
        monkeypatch.setenv("API_DOCS", api_docs)
    extra = ({"database_url": "postgresql+asyncpg://u:p@h/db", "cors_origins": ["https://x.example"]}
             if environment == "production" else {})
    settings = Settings(_env_file=None, jwt_secret="x" * 40, environment=environment, **extra)
    assert settings.docs_enabled is enabled


@pytest.mark.parametrize("value, shown", [
    ("6f04455c0ffee1234567890abcdef0123456789a", "6f04455"),
    ("ABCDEF1234567", "abcdef1"),
    ("  a2d9a00  ", "a2d9a00"),
    ("", "unknown"), (None, "unknown"), ("abc12", "unknown"),            # missing / too short
    ("gsk_" + "s" * 30, "unknown"), ("6f04455; rm -rf /", "unknown"),    # never arbitrary text
    ("postgresql://u:p@h/db", "unknown"),
])
def test_running_commit_only_ever_returns_a_short_hash(monkeypatch, value, shown):
    if value is None:
        monkeypatch.delenv("RENDER_GIT_COMMIT", raising=False)
    else:
        monkeypatch.setenv("RENDER_GIT_COMMIT", value)
    assert running_commit() == shown


async def test_health_keeps_its_fields_and_adds_the_commit(client, monkeypatch):
    expected = {"status": "ok", "ai": "mock", "commit": "unknown"}
    assert (await client.get("/api/health")).json() == expected
    monkeypatch.setenv("RENDER_GIT_COMMIT", "a2d9a00f00d")
    assert (await client.get("/api/health")).json()["commit"] == "a2d9a00"


PROBE = """
import json
from starlette.testclient import TestClient
from app.main import app
with TestClient(app) as client:
    print(json.dumps({p: client.get(p).status_code for p in
                      ["/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect",
                       "/api/health"]}))
"""


def _app_in_production(**extra_env):
    env = {k: v for k, v in os.environ.items() if k not in {"API_DOCS", "RENDER_GIT_COMMIT"}}
    env.update(ENVIRONMENT="production", DATABASE_URL="postgresql+asyncpg://u:p@localhost:1/db",
               CORS_ORIGINS="https://learnpath.example", JWT_SECRET="p" * 48, AI_PROVIDER="mock",
               **extra_env)
    run = subprocess.run([sys.executable, "-c", PROBE], cwd=BACKEND, env=env, capture_output=True,
                         text=True, timeout=120)
    assert run.returncode == 0, run.stderr[-2000:]
    return json.loads(run.stdout.strip().splitlines()[-1])


def test_production_serves_no_api_documentation_but_health_works():
    assert _app_in_production() == {"/docs": 404, "/redoc": 404, "/openapi.json": 404,
                                    "/docs/oauth2-redirect": 404, "/api/health": 200}


def test_api_docs_true_turns_documentation_back_on_for_staging():
    status = _app_in_production(API_DOCS="true")
    assert (status["/docs"], status["/redoc"], status["/openapi.json"], status["/api/health"]) == (
        200, 200, 200, 200)


@pytest.mark.parametrize("raw, shown, state", [
    (None, "unset", "on"), ("true", "'true'", "on"), (" true ", "' true '", "on"),
    ("false", "'false'", "off"), ("x" * 40, "<40 characters>", None)])
def test_startup_line_says_what_the_process_sees_for_api_docs(monkeypatch, raw, shown, state):
    monkeypatch.delenv("API_DOCS", raising=False)
    if raw is not None:
        monkeypatch.setenv("API_DOCS", raw)
    if state is None:                                   # not a valid boolean: only the echo matters
        from app.core.config import _short_repr
        assert _short_repr(raw) == shown
        return
    line = Settings(_env_file=None, jwt_secret="x" * 40).ai_diagnostics()
    assert f"api docs {state} (API_DOCS={shown}, ENVIRONMENT=" in line
