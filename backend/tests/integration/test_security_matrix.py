"""Security across *every* endpoint, generated from the OpenAPI spec (PRD §15: "Enforce course
ownership and tutor/learner permissions on every protected endpoint").

If someone adds an endpoint and forgets the auth or ownership check, these tests fail without
anyone having to remember to write a new test.
"""

import re
import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from sqlalchemy import delete

from app.core.config import get_settings
from app.main import app
from app.models import User

SPEC = app.openapi()
PUBLIC = {("GET", "/api/health"), ("POST", "/api/auth/register"), ("POST", "/api/auth/login"),
          ("POST", "/api/auth/forgot-password"), ("POST", "/api/auth/reset-password")}
PROTECTED = [(m.upper(), p) for p, ops in SPEC["paths"].items() for m in ops
             if (m.upper(), p) not in PUBLIC]
WITH_IDS = [(m, p) for m, p in PROTECTED if "{" in p]

# A *valid* body for each endpoint, so a stranger's request gets past validation and reaches
# the ownership check (otherwise we'd only be testing that bad bodies give 422).
BODIES = {
    ("PATCH", "/api/courses/{course_id}"): {"title": "Mine now"},
    ("POST", "/api/courses/{course_id}/modules"): {"title": "Injected"},
    ("PATCH", "/api/modules/{module_id}"): {"title": "Injected"},
    ("POST", "/api/courses/{course_id}/lessons"): {"module_id": "{module_id}", "title": "X"},
    ("PATCH", "/api/lessons/{lesson_id}"): {"status": "completed"},
    ("POST", "/api/courses/{course_id}/generate-path"): {"confirm": True, "use_ai": False},
    ("POST", "/api/courses/{course_id}/import-playlist"): {
        "url": "https://www.youtube.com/playlist?list=PLsecuritytest01", "confirm": True},
    ("POST", "/api/courses/{course_id}/import-videos"): {
        "videos": [{"url": "https://www.youtube.com/watch?v=securitytes"}], "confirm": True},
    ("POST", "/api/lessons/{lesson_id}/generate-notes"): {"confirm": True},
    ("PATCH", "/api/lessons/{lesson_id}/notes"): {"summary": "Overwritten"},
    ("POST", "/api/study-sessions"): {"date": "2026-01-01", "minutes": 10, "source": "manual",
                                      "lesson_id": "{lesson_id}"},
    ("POST", "/api/quizzes/{quiz_id}/attempts"): {"submission_key": str(uuid.uuid4()),
                                                  "answers": {}, "allow_unanswered": True},
    ("POST", "/api/lessons/{lesson_id}/generate-quiz"): {"count": 3},
    ("POST", "/api/courses/{course_id}/adaptive-quiz"): {"count": 3},
    ("POST", "/api/courses/{course_id}/study-plan"): {"start_date": "2030-01-07",
                                                      "deadline": "2030-01-20"},
    ("PATCH", "/api/plan-tasks/{task_id}"): {"status": "done"},
    ("POST", "/api/study-plans/{plan_id}/revision-tasks"): {"topic_id": "{topic_id}"},
    ("POST", "/api/chat/conversations/{conversation_id}/retry"): {},
}


@pytest.fixture
async def world(client, register, build, playlists):
    """Everything an owner can have: course, modules, lessons, notes, quiz + attempt, study
    session, plan + tasks, topic, and a background task."""
    owner = await register()
    ids = await build(owner, {"M1": ["A", "B"]})
    h = owner["headers"]
    course = ids["course"]
    await client.patch(f"/api/lessons/{ids['A']}", json={"topics": ["Variables"]}, headers=h)
    await client.post(f"/api/lessons/{ids['A']}/generate-notes", json={}, headers=h)
    await client.patch(f"/api/lessons/{ids['A']}/notes", json={"summary": "Mine"}, headers=h)
    quiz = (await client.post(f"/api/courses/{course}/adaptive-quiz", json={"count": 3},
                              headers=h)).json()
    attempt = (await client.post(f"/api/quizzes/{quiz['id']}/attempts", headers=h, json={
        "submission_key": str(uuid.uuid4()), "answers": {}, "allow_unanswered": True})).json()
    session_row = (await client.post("/api/study-sessions", headers=h, json={
        "date": "2026-01-01", "minutes": 25, "source": "manual"})).json()
    plan = (await client.post(f"/api/courses/{course}/study-plan", headers=h, json={
        "start_date": "2030-01-07", "deadline": "2030-02-20"})).json()
    playlists["PLsecuritytest01"] = ("P", [{"id": "secvideo001", "title": "V", "duration": 60},
                                           {"id": "secvideo002", "title": "W", "duration": 60}])
    started = (await client.post(f"/api/courses/{course}/import-playlist", headers=h, json={
        "url": "https://www.youtube.com/playlist?list=PLsecuritytest01", "confirm": True})).json()
    detail = (await client.get(f"/api/courses/{course}", headers=h)).json()
    lesson = detail["modules"][0]["lessons"][0]
    topic = quiz["questions"][0]["topic_id"]
    plan = (await client.get(f"/api/study-plans/{plan['id']}", headers=h)).json()
    # Mock AI mode: the offline helper answers, so the owner's retry is a real, allowed request.
    chat = (await client.post("/api/chat/messages", headers=h,
                              json={"content": "My private question"})).json()
    return {"owner": owner, "params": {
        "course_id": course, "module_id": detail["modules"][0]["id"], "lesson_id": lesson["id"],
        "quiz_id": quiz["id"], "plan_id": plan["id"], "task_id": None, "topic_id": topic,
        "session_id": session_row["id"], "attempt_id": attempt["id"],
        "conversation_id": chat["conversation"]["id"]},
        "plan_task": plan["tasks"][0]["id"],
        "background_task": started["task_id"]}


def fill(path: str, params: dict, world: dict) -> str:
    def value(match):
        name = match.group(1)
        if name == "task_id":     # two different kinds of task share this name
            return world["background_task"] if path.startswith("/api/tasks") \
                else world["plan_task"]
        return params[name]

    return re.sub(r"\{(\w+)\}", value, path)


def body_for(method, path, params):
    """BODIES[...] with "{lesson_id}"-style placeholders replaced by the owner's real IDs."""
    def substitute(value):
        if isinstance(value, str) and value.startswith("{") and value.endswith("}"):
            return params[value[1:-1]]
        if isinstance(value, dict):
            return {k: substitute(v) for k, v in value.items()}
        return value

    body = BODIES.get((method, path))
    return None if body is None else substitute(body)


@pytest.mark.parametrize("method, path", PROTECTED, ids=[f"{m} {p}" for m, p in PROTECTED])
async def test_every_protected_endpoint_needs_a_token(client, method, path):
    url = re.sub(r"\{\w+\}", str(uuid.uuid4()), path)
    response = await client.request(method, url, json={"anything": "at all"})
    assert response.status_code == 401, response.text
    assert response.json()["error"]["code"] == "unauthorized"


@pytest.mark.parametrize("method, path", WITH_IDS, ids=[f"{m} {p}" for m, p in WITH_IDS])
async def test_a_stranger_gets_404_for_everything_of_yours(client, register, world, method,
                                                           path):
    stranger = await register()
    url = fill(path, world["params"], world)
    response = await client.request(method, url, headers=stranger["headers"],
                                    json=body_for(method, path, world["params"]))
    assert response.status_code == 404, f"{method} {url}: {response.text}"
    assert "hashed_password" not in response.text


@pytest.mark.parametrize("method, path", WITH_IDS, ids=[f"{m} {p}" for m, p in WITH_IDS])
async def test_control_the_owner_never_gets_404_for_the_same_requests(client, world, method,
                                                                       path):
    """Proves the stranger's 404s come from the ownership checks, not from bad IDs or bodies
    in this test: the owner sending exactly the same request is not 'not found'."""
    url = fill(path, world["params"], world)
    response = await client.request(method, url, headers=world["owner"]["headers"],
                                    json=body_for(method, path, world["params"]))
    assert response.status_code != 404, f"{method} {url}: {response.text}"
    assert response.status_code < 500


async def test_the_owner_still_sees_their_data_after_the_attacks(client, register, world):
    """The stranger's attempts changed nothing."""
    stranger = await register()
    p, h = world["params"], world["owner"]["headers"]
    for method, path in WITH_IDS:
        await client.request(method, fill(path, p, world), headers=stranger["headers"],
                             json=body_for(method, path, p))
    notes = (await client.get(f"/api/lessons/{p['lesson_id']}/notes", headers=h))
    detail = (await client.get(f"/api/courses/{p['course_id']}", headers=h)).json()
    assert detail["title"] == "Course" and len(detail["modules"]) >= 1
    assert notes.status_code in (200, 404)        # the imported lesson may have no notes yet
    sessions = (await client.get("/api/study-sessions", headers=h)).json()
    assert [s["id"] for s in sessions] == [p["session_id"]]
    conversation = (await client.get(f"/api/chat/conversations/{p['conversation_id']}",
                                     headers=h)).json()
    assert conversation["messages"][0]["content"] == "My private question"


def _token(**claims) -> str:
    now = datetime.now(UTC)
    payload = {"sub": str(uuid.uuid4()), "iat": now, "exp": now + timedelta(hours=1),
               "type": "access", **claims}
    return jwt.encode(payload, get_settings().jwt_secret, algorithm="HS256")


def _expired(user) -> str:
    gone = datetime.now(UTC) - timedelta(seconds=1)
    return f"Bearer {_token(sub=user['user']['id'], exp=gone)}"


@pytest.mark.parametrize("make_header", [
    _expired,
    lambda user: f"Bearer {jwt.encode({'sub': user['user']['id'], 'type': 'access'}, 'x' * 40)}",
    lambda user: "Bearer " + jwt.encode({"sub": user["user"]["id"], "type": "access",
                                         "iat": 0, "exp": 9999999999}, None, algorithm="none"),
    lambda user: f"Bearer {_token(sub=user['user']['id'], type='refresh')}",
    lambda user: "Bearer",
    lambda user: user["headers"]["Authorization"].replace("Bearer", "Token"),
    lambda user: user["headers"]["Authorization"][:-3] + "abc",            # tampered signature
], ids=["expired", "other-secret", "alg-none", "wrong-type", "empty", "wrong-scheme",
        "tampered"])
async def test_bad_tokens_are_rejected_at_the_api(client, register, make_header):
    user = await register()
    response = await client.get("/api/me/profile", headers={"Authorization": make_header(user)})
    assert response.status_code == 401


async def test_a_deleted_users_token_stops_working(client, register, session):
    user = await register()
    await session.execute(delete(User).where(User.id == uuid.UUID(user["user"]["id"])))
    await session.commit()
    assert (await client.get("/api/courses", headers=user["headers"])).status_code == 401


async def test_tutor_role_gives_no_access_to_other_peoples_private_courses(client, register,
                                                                            build):
    learner, tutor = await register(), await register(role="tutor")
    ids = await build(learner, {"M": ["A"]})
    for response in [
        await client.get(f"/api/courses/{ids['course']}", headers=tutor["headers"]),
        await client.patch(f"/api/lessons/{ids['A']}", json={"title": "x"},
                           headers=tutor["headers"]),
        await client.get(f"/api/progress/summary?course_id={ids['course']}",
                         headers=tutor["headers"]),
    ]:
        assert response.status_code == 404


async def test_tutor_cannot_edit_another_tutors_shared_course(client, register, build, join):
    tutor_a, tutor_b = await register(role="tutor"), await register(role="tutor")
    ids = await build(tutor_a, {"M": ["A"]}, is_shared=True)
    await join(tutor_a, ids["course"], tutor_b)
    assert (await client.patch(f"/api/courses/{ids['course']}", json={"title": "x"},
                               headers=tutor_b["headers"])).status_code == 403
    assert (await client.post(f"/api/modules/{ids['M']}/regenerate",
                              headers=tutor_b["headers"])).status_code == 403
