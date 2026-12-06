"""Password reset (Phase 4) with MOCK email delivery: no enumeration, single-use hashed tokens,
expiry, limits, and every earlier session signed out."""

import re
from datetime import timedelta

from sqlalchemy import select, update

from app.core.time import now_utc
from app.models import PasswordResetToken

PASSWORD = "correct-horse-battery"


def link_token(message) -> str:
    return re.search(r"#/reset-password\?token=([\w-]+)", message.text).group(1)


async def forgot(client, email):
    return await client.post("/api/auth/forgot-password", json={"email": email})


async def test_without_email_set_up_reset_says_it_is_unavailable(client, register):
    user = await register()
    for email in (user["user"]["email"], "nobody@example.com"):        # same answer for both
        response = await forgot(client, email)
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "password_reset_unavailable"


async def test_the_full_reset_flow(client, register, outbox):
    user = await register()
    response = await forgot(client, user["user"]["email"].upper())        # case-insensitive
    assert response.status_code == 202
    [message] = outbox
    assert message.to == user["user"]["email"]
    assert message.text.count("http://localhost:5173/#/reset-password?token=") == 1
    token = link_token(message)

    reset = await client.post("/api/auth/reset-password",
                              json={"token": token, "password": "a-brand-new-password"})
    assert reset.status_code == 200, reset.text
    new_headers = {"Authorization": f"Bearer {reset.json()['access_token']}"}
    assert (await client.get("/api/me/profile", headers=new_headers)).status_code == 200
    # Every earlier session is signed out; the old password no longer works, the new one does.
    assert (await client.get("/api/me/profile", headers=user["headers"])).status_code == 401
    login = lambda pw: client.post("/api/auth/login",  # noqa: E731
                                   json={"email": user["user"]["email"], "password": pw})
    assert (await login(PASSWORD)).status_code == 401
    assert (await login("a-brand-new-password")).status_code == 200
    assert outbox[-1].subject == "Your LearnPath AI password was changed"
    # Single use.
    again = await client.post("/api/auth/reset-password",
                              json={"token": token, "password": "yet-another-password"})
    assert again.status_code == 400 and again.json()["error"]["code"] == "invalid_reset_token"


async def test_unknown_email_gets_the_same_answer_and_no_email(client, register, outbox):
    user = await register()
    known, unknown = await forgot(client, user["user"]["email"]), await forgot(client,
                                                                              "ghost@example.com")
    assert (known.status_code, known.json()) == (unknown.status_code, unknown.json())
    assert len(outbox) == 1


async def test_only_a_hash_is_stored_and_a_new_link_replaces_the_old(client, register, outbox,
                                                                   session):
    user = await register()
    await forgot(client, user["user"]["email"])
    await forgot(client, user["user"]["email"])
    first, second = link_token(outbox[0]), link_token(outbox[1])
    rows = (await session.scalars(select(PasswordResetToken))).all()
    assert len(rows) == 2 and all(len(r.token_hash) == 64 for r in rows)
    assert {first, second}.isdisjoint({r.token_hash for r in rows})          # never the raw token
    old = await client.post("/api/auth/reset-password",
                            json={"token": first, "password": "a-brand-new-password"})
    assert old.json()["error"]["code"] == "invalid_reset_token"
    assert (await client.post("/api/auth/reset-password", json={
        "token": second, "password": "a-brand-new-password"})).status_code == 200


async def test_expired_and_made_up_tokens_are_refused(client, register, outbox, session):
    user = await register()
    await forgot(client, user["user"]["email"])
    await session.execute(update(PasswordResetToken).values(
        expires_at=now_utc() - timedelta(minutes=1)))
    await session.commit()
    for token in (link_token(outbox[0]), "x" * 43):
        response = await client.post("/api/auth/reset-password",
                                     json={"token": token, "password": "a-brand-new-password"})
        assert response.json()["error"]["code"] == "invalid_reset_token"
    assert (await client.get("/api/me/profile", headers=user["headers"])).status_code == 200


async def test_validation(client, outbox):
    for body in ({"email": "not-an-email"}, {"email": "a@example.com", "extra": 1}):
        assert (await client.post("/api/auth/forgot-password", json=body)).status_code == 422
    for body in ({"token": "short", "password": "long-enough-pw"},
                 {"token": "x" * 43, "password": "short"}):
        assert (await client.post("/api/auth/reset-password", json=body)).status_code == 422


async def test_limits(client, register, outbox, monkeypatch):
    from app.core.config import get_settings
    monkeypatch.setenv("PASSWORD_RESET_MAX_PER_EMAIL", "2")
    monkeypatch.setenv("PASSWORD_RESET_MAX_PER_IP", "4")
    get_settings.cache_clear()
    try:
        user = await register()
        codes = [(await forgot(client, user["user"]["email"])).status_code for _ in range(4)]
        assert codes == [202, 202, 202, 202] and len(outbox) == 2      # per email: silent cap
        limited = await forgot(client, "someone@example.com")
        assert limited.status_code == 429                               # per IP
    finally:
        get_settings.cache_clear()


async def test_deleting_the_account_removes_its_reset_tokens(client, register, outbox, session):
    user = await register()
    await forgot(client, user["user"]["email"])
    assert (await client.request("DELETE", "/api/me", headers=user["headers"],
                                 json={"password": PASSWORD})).status_code == 204
    session.expire_all()
    assert (await session.scalars(select(PasswordResetToken))).all() == []


async def test_reset_links_are_never_logged_outside_development(client, register, outbox,
                                                                caplog):
    user = await register()
    with caplog.at_level("DEBUG"):
        await forgot(client, user["user"]["email"])
    assert link_token(outbox[0]) not in caplog.text


def test_the_mock_email_sender_is_refused_in_production():
    import pytest
    from pydantic import ValidationError

    from app.core.config import Settings
    prod = {"jwt_secret": "x" * 40, "environment": "production",
            "database_url": "postgresql+asyncpg://u:p@db/x", "cors_origins": ["https://app.example"]}
    assert Settings(**prod).email_provider == "none"
    with pytest.raises(ValidationError, match="EMAIL_PROVIDER=console"):
        Settings(**prod, email_provider="console")


async def test_the_mock_mail_drop_writes_messages_to_a_folder(client, register, outbox,
                                                             monkeypatch, tmp_path):
    from app.core.config import get_settings
    monkeypatch.setenv("MOCK_EMAIL_DIR", str(tmp_path))
    get_settings.cache_clear()
    try:
        user = await register()
        await forgot(client, user["user"]["email"])
        [written] = list(tmp_path.glob("*.txt"))
        assert link_token(outbox[0]) in written.read_text()
    finally:
        get_settings.cache_clear()
