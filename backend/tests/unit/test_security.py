import logging
import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from pydantic import ValidationError

from app.core.config import Settings, get_settings
from app.core.logging import RedactSecretsFilter, redact
from app.core.security import (
    InvalidToken,
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)


def test_password_hash_roundtrip_and_never_plaintext():
    hashed = hash_password("s3cret-pass")
    assert hashed != "s3cret-pass" and hashed.startswith("$argon2")
    assert verify_password("s3cret-pass", hashed)
    assert not verify_password("wrong-pass", hashed)


def test_token_roundtrip_returns_user_id():
    user_id = uuid.uuid4()
    token, expires_in = create_access_token(user_id, "learner")
    assert expires_in == get_settings().access_token_expire_minutes * 60
    assert decode_access_token(token) == user_id


def _encode(payload: dict, secret: str | None = None, algorithm: str = "HS256") -> str:
    return jwt.encode(payload, secret or get_settings().jwt_secret, algorithm=algorithm)


def test_expired_token_rejected():
    now = datetime.now(UTC)
    token = _encode({"sub": str(uuid.uuid4()), "iat": now - timedelta(hours=2),
                     "exp": now - timedelta(hours=1), "type": "access"})
    with pytest.raises(InvalidToken):
        decode_access_token(token)


def test_token_signed_with_other_secret_rejected():
    now = datetime.now(UTC)
    token = _encode({"sub": str(uuid.uuid4()), "iat": now, "exp": now + timedelta(hours=1),
                     "type": "access"}, secret="an-attacker-secret-that-is-also-32-chars-long")
    with pytest.raises(InvalidToken):
        decode_access_token(token)


def test_unsigned_alg_none_token_rejected():
    now = datetime.now(UTC)
    token = jwt.encode({"sub": str(uuid.uuid4()), "iat": now, "exp": now + timedelta(hours=1),
                        "type": "access"}, key=None, algorithm="none")
    with pytest.raises(InvalidToken):
        decode_access_token(token)


@pytest.mark.parametrize("payload", [
    {"type": "access"},                                   # no sub/exp/iat
    {"sub": "not-a-uuid", "type": "access"},              # sub is not a UUID
    {"sub": str(uuid.uuid4()), "type": "refresh"},        # wrong token type
])
def test_malformed_claims_rejected(payload):
    now = datetime.now(UTC)
    base = {"iat": now, "exp": now + timedelta(hours=1)} if "sub" in payload else {}
    with pytest.raises(InvalidToken):
        decode_access_token(_encode({**base, **payload}))


def test_settings_require_a_long_jwt_secret(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "short")
    with pytest.raises(ValidationError):
        Settings()


def test_cors_origins_parse_comma_separated(monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", "http://a.test, http://b.test")
    assert Settings().cors_origins == ["http://a.test", "http://b.test"]


@pytest.mark.parametrize("raw, leaked", [
    ("Authorization: Bearer eyJhbGciOi.payload.sig", "eyJhbGciOi"),
    ('{"password": "hunter22", "email": "a@b.c"}', "hunter22"),
    ("access_token=abc123def", "abc123def"),
    ("key is sk-proj-ABCDEFGHIJKLMNOPQRSTUV", "sk-proj-ABCDEFGHIJKLMNOPQRSTUV"),
    # Phase 10I hardening: the three gaps (synthetic values only)
    ("token eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjMifQ.c2lnbmF0dXJlLXh5eg", "eyJzdWIiOiIxMjMifQ"),
    ("could not connect to postgresql+asyncpg://learnpath:S3cret-Pass@db.example.com:5432/lp",
     "S3cret-Pass"),
    ("redis://default:r3dis-pw@cache.example.com:6379/0", "r3dis-pw"),
    ("hash=$argon2id$v=19$m=65536,t=3,p=4$c2FsdHNhbHRzYWx0$aGFzaGhhc2hoYXNoaGFzaA",
     "aGFzaGhhc2hoYXNoaGFzaA"),
    ("hash=$argon2id$v=19$m=65536,t=3,p=4$c2FsdHNhbHRzYWx0$aGFzaGhhc2hoYXNoaGFzaA",
     "c2FsdHNhbHRzYWx0"),
    # Environment-style secrets
    ("JWT_SECRET=ci-only-not-real-0123456789abcdef", "ci-only-not-real-0123456789abcdef"),
    ("GROQ_API_KEY=gsk_SYNTHETICSYNTHETIC1234", "gsk_SYNTHETICSYNTHETIC1234"),
    ("DATABASE_URL=postgresql://u:pw-not-real@h/db", "pw-not-real"),
])
def test_redaction_removes_secrets(raw, leaked):
    cleaned = redact(raw)
    assert leaked not in cleaned and "[REDACTED]" in cleaned


@pytest.mark.parametrize("text", [
    "https://www.youtube.com/watch?v=W6NZfCO5SIk&t=600s",
    "http://localhost:8000/api/health",
    "postgresql+asyncpg://postgres:@/lp_test?host=/tmp/pg",       # no password: nothing to hide
    "learner@example.com logged in",
    "GET /api/courses/1f2e3d4c HTTP/1.1 200",
])
def test_redaction_leaves_ordinary_text_alone(text):
    assert redact(text) == text


def test_secrets_in_exception_tracebacks_are_redacted():
    import io

    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.addFilter(RedactSecretsFilter())
    log = logging.getLogger("test.redaction.traceback")
    log.addHandler(handler)
    try:
        raise ConnectionError("cannot reach postgresql://app:Db-Pass-1@db.example.com/lp with "
                             "token eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiI3In0.c2lnbmF0dXJl")
    except ConnectionError:
        log.exception("database down")
    finally:
        log.removeHandler(handler)
    output = stream.getvalue()
    assert "ConnectionError" in output and "database down" in output     # still useful
    assert "Db-Pass-1" not in output and "eyJzdWIiOiI3In0" not in output


def test_redaction_filter_applies_to_formatted_log_args():
    record = logging.LogRecord("t", logging.INFO, __file__, 1, "headers=%s",
                               ("Bearer secret.jwt.value",), None)
    RedactSecretsFilter().filter(record)
    assert "secret.jwt.value" not in record.getMessage()


def _access_record(path: str) -> logging.LogRecord:
    """A record exactly as uvicorn's access logger creates it."""
    return logging.LogRecord("uvicorn.access", logging.INFO, __file__, 1, '%s - "%s %s HTTP/%s" %d',
                             ("127.0.0.1:5000", "GET", path, "1.1", 200), None)


def test_redaction_keeps_uvicorn_access_log_lines_formattable():
    """Regression (Phase 10I hardening): the filter used to set `record.args = None` on every
    record; uvicorn's AccessFormatter unpacks `record.args`, so every request under the Docker
    image's `uvicorn` command produced a "--- Logging error ---" traceback instead of a line."""
    from uvicorn.logging import AccessFormatter

    record = _access_record("/api/health")
    RedactSecretsFilter().filter(record)
    line = AccessFormatter('%(client_addr)s - "%(request_line)s" %(status_code)s',
                           use_colors=False).format(record)
    assert line == '127.0.0.1:5000 - "GET /api/health HTTP/1.1" 200 OK'


def test_a_secret_in_an_access_log_line_is_still_removed():
    from uvicorn.logging import AccessFormatter

    record = _access_record("/api/x?token=abc123secret&api_key=gsk_ABCDEFGHIJKLMNOPQRST")
    RedactSecretsFilter().filter(record)
    line = AccessFormatter('%(client_addr)s - "%(request_line)s" %(status_code)s',
                           use_colors=False).format(record)
    assert "abc123secret" not in line and "gsk_ABCDEFGHIJKLMNOPQRST" not in line
    assert line.startswith('127.0.0.1:5000 - "GET /api/x?token=[REDACTED]')


def test_a_secret_split_across_format_and_args_collapses_to_safe_text():
    record = logging.LogRecord("t", logging.INFO, __file__, 1, "password=%s", ("hunter22",), None)
    RedactSecretsFilter().filter(record)
    assert "hunter22" not in record.getMessage() and record.args is None


@pytest.mark.parametrize("value", ["*", "10.0.0.1, *"])
def test_production_refuses_trusting_every_forwarded_for_sender(value):
    with pytest.raises(ValidationError, match="FORWARDED_ALLOW_IPS"):
        Settings(environment="production", database_url="postgresql+asyncpg://u:p@h/db",
                 cors_origins=["https://app.example.com"], forwarded_allow_ips=value)


def test_development_still_starts_and_the_safe_default_is_used():
    settings = Settings(environment="development")
    assert (settings.forwarded_allow_ips, settings.trusted_proxy_hops) == ("127.0.0.1", 0)


def test_cors_origins_accept_a_list():
    assert Settings(cors_origins=["http://a.test"]).cors_origins == ["http://a.test"]


def test_the_env_example_placeholder_secret_is_refused():
    from app.core.config import PLACEHOLDER_JWT_SECRET

    with pytest.raises(ValidationError, match="placeholder"):
        Settings(jwt_secret=PLACEHOLDER_JWT_SECRET)


@pytest.mark.parametrize("overrides, problem", [
    ({"database_url": "sqlite+aiosqlite:///./prod.db"}, "PostgreSQL"),
    ({"cors_origins": ["*"]}, "can't be \\*"),
    ({"cors_origins": ["http://myapp.example.com"]}, "https"),
])
def test_unsafe_production_settings_are_refused(overrides, problem):
    base = {"jwt_secret": "p" * 48, "environment": "production",
            "database_url": "postgresql+asyncpg://u:p@db:5432/learnpath",
            "cors_origins": ["https://himanshu2649.github.io"]}
    with pytest.raises(ValidationError, match=problem):
        Settings(**{**base, **overrides})


def test_safe_production_settings_are_accepted():
    settings = Settings(jwt_secret="p" * 48, environment="production",
                        database_url="postgresql+asyncpg://u:p@db:5432/learnpath",
                        cors_origins=["https://himanshu2649.github.io", "http://localhost:5173"])
    assert settings.environment == "production"


def test_env_example_documents_exactly_the_real_settings():
    import re
    from pathlib import Path

    example = (Path(__file__).parents[2] / ".env.example").read_text()
    documented = set(re.findall(r"^([A-Z_]+)=", example, re.MULTILINE))
    assert documented == {name.upper() for name in Settings.model_fields}
    assert re.search(r"^GROQ_API_KEY=$", example, re.MULTILINE)        # never a real key
