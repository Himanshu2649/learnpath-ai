"""Password hashing and JWT access tokens (PRD §15 "JWT-based authentication and RBAC")."""

import uuid
from datetime import UTC, datetime, timedelta

import jwt
from pwdlib import PasswordHash

from app.core.config import get_settings

# Argon2id: a slow, memory-hard hash, so a leaked database cannot be brute-forced quickly.
_hasher = PasswordHash.recommended()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    return _hasher.verify(password, hashed)


# A real hash of a random string. Login checks against it when the email doesn't exist, so a
# missing account takes as long as a wrong password and attackers can't probe for emails.
DUMMY_HASH = hash_password(uuid.uuid4().hex)


def create_access_token(user_id: uuid.UUID, role: str) -> tuple[str, int]:
    """Return (token, expires_in_seconds). The token carries only the user ID and role."""
    settings = get_settings()
    expires_in = settings.access_token_expire_minutes * 60
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),   # subject: who this token belongs to
        "role": role,          # convenience only; the server re-reads the role from the DB
        "iat": now,            # issued at
        "exp": now + timedelta(seconds=expires_in),  # PyJWT rejects the token after this
        "type": "access",
    }
    token = jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)
    return token, expires_in


class InvalidToken(Exception):
    pass


def decode_access_token(token: str) -> uuid.UUID:
    """Return the user ID inside a valid token, or raise InvalidToken."""
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],  # a fixed list blocks "alg: none" attacks
            options={"require": ["sub", "exp", "iat"]},
        )
        if payload.get("type") != "access":
            raise InvalidToken("wrong token type")
        return uuid.UUID(payload["sub"])
    except (jwt.PyJWTError, ValueError) as exc:
        raise InvalidToken(str(exc)) from exc
