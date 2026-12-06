import pytest
from fastapi import APIRouter, Depends
from sqlalchemy import select

from app.core.deps import CurrentUser, require_role
from app.models import LearnerProfile, User
from app.models.enums import Role

# --- A tiny router used only by these tests, to exercise auth + RBAC before real
# --- protected endpoints exist (Phase 2 adds them).
probe = APIRouter(prefix="/api/_test")


@probe.get("/me")
async def whoami(user: CurrentUser) -> dict:
    return {"id": str(user.id), "role": user.role}


@probe.get("/tutor-only")
async def tutor_only(user=Depends(require_role(Role.TUTOR))) -> dict:
    return {"ok": True}


@pytest.fixture(autouse=True, scope="module")
def _mount_probe():
    from app.main import app

    before = list(app.router.routes)
    app.include_router(probe)
    yield
    app.router.routes[:] = before  # restore: the probe routes exist only for this module


async def test_register_returns_token_and_creates_profile_with_prd_defaults(client, session):
    response = await client.post("/api/auth/register", json={
        "name": "Asha", "email": "Asha@Example.com", "password": "long-enough-pw",
        "timezone": "Asia/Kolkata"})
    assert response.status_code == 201
    data = response.json()
    assert data["token_type"] == "bearer" and data["access_token"]
    assert data["user"] == {**data["user"], "email": "asha@example.com", "role": "learner",
                            "timezone": "Asia/Kolkata"}
    assert "hashed_password" not in data["user"]

    user = await session.scalar(select(User).where(User.email == "asha@example.com"))
    profile = await session.scalar(select(LearnerProfile).where(LearnerProfile.user_id == user.id))
    assert profile.daily_goal_minutes == 30          # F3: default daily goal 30
    assert profile.level == "beginner"


async def test_register_accepts_the_legacy_zone_name_chrome_sends_for_india(client):
    # Chrome reports India as "Asia/Calcutta"; the deployed image rejected it
    # (see tests/unit/test_timezones.py).
    response = await client.post("/api/auth/register", json={
        "name": "Ravi", "email": "ravi@example.com", "password": "long-enough-pw",
        "timezone": "Asia/Calcutta"})
    assert response.status_code == 201
    data = response.json()
    assert data["user"]["timezone"] == "Asia/Calcutta"
    headers = {"Authorization": f"Bearer {data['access_token']}"}
    summary = await client.get("/api/progress/summary", headers=headers)   # "today" in that zone
    assert summary.status_code == 200 and summary.json()["today"]


async def test_duplicate_email_is_409_case_insensitive(client, register):
    await register(email="dup@example.com")
    response = await client.post("/api/auth/register", json={
        "name": "B", "email": "DUP@example.com", "password": "long-enough-pw"})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "email_taken"


@pytest.mark.parametrize("body", [
    {"name": "A", "email": "not-an-email", "password": "long-enough-pw"},
    {"name": "A", "email": "a@example.com", "password": "short"},
    {"name": "", "email": "a@example.com", "password": "long-enough-pw"},
    {"name": "A", "email": "a@example.com", "password": "long-enough-pw", "role": "admin"},
    {"name": "A", "email": "a@example.com", "password": "long-enough-pw", "timezone": "Mars/Base"},
    {"name": "A", "email": "a@example.com", "password": "long-enough-pw", "is_admin": True},
])
async def test_register_validation_errors_use_standard_format_and_hide_input(client, body):
    response = await client.post("/api/auth/register", json=body)
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert "long-enough-pw" not in response.text and "short" not in str(
        [d.get("input") for d in error["details"]])


async def test_login_success_and_token_works(client, register):
    await register(email="login@example.com")
    response = await client.post("/api/auth/login", json={
        "email": "LOGIN@example.com", "password": "correct-horse-battery"})
    assert response.status_code == 200
    token = response.json()["access_token"]
    me = await client.get("/api/_test/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200 and me.json()["role"] == "learner"


async def test_login_wrong_password_and_unknown_email_look_identical(client, register):
    await register(email="known@example.com")
    wrong = await client.post("/api/auth/login", json={"email": "known@example.com",
                                                       "password": "nope-nope"})
    unknown = await client.post("/api/auth/login", json={"email": "ghost@example.com",
                                                         "password": "nope-nope"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


@pytest.mark.parametrize("headers", [
    {},
    {"Authorization": "Bearer not-a-jwt"},
    {"Authorization": "Basic dXNlcjpwYXNz"},
])
async def test_protected_endpoint_rejects_missing_or_bad_tokens(client, headers):
    response = await client.get("/api/_test/me", headers=headers)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"


async def test_deactivated_user_token_stops_working(client, register, session):
    user = await register()
    db_user = await session.get(User, __import__("uuid").UUID(user["user"]["id"]))
    db_user.is_active = False
    await session.commit()
    response = await client.get("/api/_test/me", headers=user["headers"])
    assert response.status_code == 401


async def test_rbac_learner_forbidden_tutor_allowed(client, register):
    learner = await register(role="learner")
    tutor = await register(role="tutor")
    denied = await client.get("/api/_test/tutor-only", headers=learner["headers"])
    allowed = await client.get("/api/_test/tutor-only", headers=tutor["headers"])
    assert denied.status_code == 403 and denied.json()["error"]["code"] == "forbidden"
    assert allowed.status_code == 200


async def test_health_and_openapi_available(client):
    assert (await client.get("/api/health")).json() == {"status": "ok", "ai": "mock",
                                                        "commit": "unknown"}
    spec = (await client.get("/openapi.json")).json()
    assert "/api/auth/register" in spec["paths"] and "/api/auth/login" in spec["paths"]


# ---------- audit S1: nobody chooses their own role ----------

@pytest.mark.parametrize("role", ["tutor", "learner"])
async def test_sign_up_cannot_choose_a_role(client, role):
    """Before the fix, {"role": "tutor"} made any visitor a tutor who could push a shared
    course into every learner's course list. The field is gone: sending it is a 422."""
    response = await client.post("/api/auth/register", json={
        "name": "A", "email": "a@example.com", "password": "long-enough-pw", "role": role})
    assert response.status_code == 422
    assert response.json()["error"]["details"][0]["loc"][-1] == "role"


async def test_every_sign_up_is_a_learner_and_cannot_share(client):
    response = await client.post("/api/auth/register", json={
        "name": "A", "email": "a@example.com", "password": "long-enough-pw"})
    assert response.status_code == 201 and response.json()["user"]["role"] == "learner"
    headers = {"Authorization": f"Bearer {response.json()['access_token']}"}
    shared = await client.post("/api/courses", headers=headers,
                               json={"title": "Injected", "is_shared": True})
    assert shared.status_code == 403
    other = await client.post("/api/auth/register", json={
        "name": "B", "email": "b@example.com", "password": "long-enough-pw"})
    listed = await client.get("/api/courses", headers={
        "Authorization": f"Bearer {other.json()['access_token']}"})
    assert listed.json() == []


async def test_operator_script_grants_and_removes_tutor(client, register):
    from scripts.set_role import set_role

    user = await register(email="promote@example.com")
    assert (await client.get("/api/_test/tutor-only", headers=user["headers"])).status_code == 403
    changed = await set_role("PROMOTE@example.com", Role.TUTOR)
    assert changed == "promote@example.com: learner → tutor"
    assert (await client.get("/api/_test/tutor-only", headers=user["headers"])).status_code == 200
    await set_role("promote@example.com", Role.LEARNER)
    assert (await client.get("/api/_test/tutor-only", headers=user["headers"])).status_code == 403
    missing = await set_role("nobody@example.com", Role.TUTOR)
    assert missing == "No account with the email 'nobody@example.com'."


# ---------- audit S2: sign-ups are limited per client IP ----------

async def test_sign_ups_are_limited_per_client_ip(client, monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "register_max_per_ip", 3)
    codes = []
    for i in range(3):
        response = await client.post("/api/auth/register", json={
            "name": "n", "email": f"bulk{i}@example.com", "password": "long-enough-pw"})
        codes.append(response.status_code)
    # A failed attempt (duplicate email) counts too, so the 409 can't be used to probe freely.
    blocked = await client.post("/api/auth/register", json={
        "name": "n", "email": "bulk0@example.com", "password": "long-enough-pw"})
    assert codes == [201, 201, 201]
    assert blocked.status_code == 429 and blocked.json()["error"]["code"] == "rate_limited"
    assert int(blocked.headers["Retry-After"]) > 0
    login = await client.post("/api/auth/login", json={   # signing in is not affected
        "email": "bulk0@example.com", "password": "long-enough-pw"})
    assert login.status_code == 200


async def test_sign_up_limit_is_checked_before_any_password_hashing(client, monkeypatch):
    from app.api.routes import auth as auth_routes
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "register_max_per_ip", 1)
    await client.post("/api/auth/register", json={
        "name": "n", "email": "first@example.com", "password": "long-enough-pw"})
    hashed = []
    monkeypatch.setattr(auth_routes, "hash_password", lambda p: hashed.append(p) or "x")
    response = await client.post("/api/auth/register", json={
        "name": "n", "email": "second@example.com", "password": "long-enough-pw"})
    assert response.status_code == 429 and hashed == []
