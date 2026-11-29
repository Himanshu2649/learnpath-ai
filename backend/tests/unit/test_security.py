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
])
def test_redaction_removes_secrets(raw, leaked):
    cleaned = redact(raw)
    assert leaked not in cleaned and "[REDACTED]" in cleaned


def test_redaction_filter_applies_to_formatted_log_args():
    record = logging.LogRecord("t", logging.INFO, __file__, 1, "headers=%s",
                               ("Bearer secret.jwt.value",), None)
    RedactSecretsFilter().filter(record)
    assert "secret.jwt.value" not in record.getMessage()


def test_cors_origins_accept_a_list():
    assert Settings(cors_origins=["http://a.test"]).cors_origins == ["http://a.test"]
