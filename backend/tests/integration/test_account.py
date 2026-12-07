"""Your account's data: GET /api/me/export and DELETE /api/me (Phase A, privacy)."""

import uuid
from datetime import timedelta

from sqlalchemy import func, select

from app.core.time import local_today
from app.models import (
    ActivityEvent,
    Course,
    LearnerProfile,
    Lesson,
    LessonNotes,
    QuizAttempt,
    StudyPlan,
    StudySession,
    Topic,
    Transcript,
    User,
)

PASSWORD = "correct-horse-battery"   # the register fixture's password


async def _course_with_everything(client, user):
    """A JavaScript template course (modules, lessons, topics, path), notes, a quiz attempt, a
    study session and a study plan, all through the API."""
    headers = user["headers"]
    course = (await client.post("/api/courses", headers=headers, json={
        "title": "JavaScript Foundations", "subject": "Web development"})).json()
    detail = (await client.post(f"/api/courses/{course['id']}/generate-path", headers=headers,
                                json={"use_ai": False})).json()["course"]
    lesson = detail["modules"][0]["lessons"][0]
    assert (await client.patch(f"/api/lessons/{lesson['id']}/notes", headers=headers,
                               json={"summary": "My private summary."})).status_code == 200
    quiz = await client.post(f"/api/lessons/{lesson['id']}/generate-quiz", headers=headers,
                             json={})
    assert quiz.status_code == 201, quiz.text
    quiz = quiz.json()
    answers = {q["id"]: 0 for q in quiz["questions"]}
    attempt = await client.post(f"/api/quizzes/{quiz['id']}/attempts", headers=headers,
                                json={"submission_key": "00000000-0000-4000-8000-000000000001",
                                      "answers": answers})
    assert attempt.status_code == 201, attempt.text
    logged = await client.post("/api/study-sessions", headers=headers, json={
        "date": local_today("UTC").isoformat(), "minutes": 25, "source": "manual",
        "course_id": course["id"]})
    assert logged.status_code == 201, logged.text
    start = local_today("UTC") + timedelta(days=1)
    plan = await client.post(f"/api/courses/{course['id']}/study-plan", headers=headers, json={
        "start_date": start.isoformat(), "deadline": (start + timedelta(days=27)).isoformat()})
    assert plan.status_code == 200, plan.text
    return course["id"], lesson["id"]


# ---------- export ----------

async def test_export_holds_all_of_your_data_and_nothing_secret(client, register):
    user = await register()
    course_id, lesson_id = await _course_with_everything(client, user)
    response = await client.get("/api/me/export", headers=user["headers"])
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert response.headers["content-disposition"].startswith(
        'attachment; filename="learnpath-export-')
    assert response.headers["cache-control"] == "no-store"
    data = response.json()
    assert (data["format"], data["version"]) == ("learnpath-account-export", 1)
    assert data["account"]["email"] == user["user"]["email"]
    assert data["profile"]["user_id"] == user["user"]["id"]
    assert [c["id"] for c in data["courses"]] == [course_id]
    for key in ("modules", "lessons", "topics", "lesson_topics", "learning_path", "quizzes",
                "quiz_questions", "quiz_attempts", "quiz_answers", "notes", "study_plans",
                "plan_tasks", "study_sessions", "activity"):
        assert data[key], f"{key} is empty"
    assert data["notes"][0]["summary"] == "My private summary."
    assert lesson_id in {x["id"] for x in data["lessons"]}
    text = response.text
    assert "hashed_password" not in text and "$argon2" not in text
    assert PASSWORD not in text


async def test_export_never_contains_another_learners_data(client, register, join):
    tutor = await register(role="tutor")
    course_id, lesson_id = await _course_with_everything(client, tutor)
    await client.patch(f"/api/courses/{course_id}", headers=tutor["headers"],
                       json={"is_shared": True})
    learner = await register()
    await join(tutor, course_id, learner)
    await client.patch(f"/api/lessons/{lesson_id}/notes", headers=learner["headers"],
                       json={"summary": "The learner's own words."})

    tutor_export = (await client.get("/api/me/export", headers=tutor["headers"])).text
    assert "The learner's own words." not in tutor_export
    learner_export = (await client.get("/api/me/export", headers=learner["headers"])).json()
    assert [m["course_id"] for m in learner_export["course_memberships"]] == [course_id]
    assert '"course_memberships": []' in tutor_export
    assert learner["user"]["email"] not in tutor_export
    learner_data = (await client.get("/api/me/export", headers=learner["headers"])).json()
    assert learner_data["courses"] == []                       # shared, but not theirs
    assert [n["summary"] for n in learner_data["notes"]] == ["The learner's own words."]
    assert "My private summary." not in str(learner_data)


async def test_export_needs_a_valid_token(client):
    assert (await client.get("/api/me/export")).status_code == 401


# ---------- delete ----------

async def _count(session, model, *where):
    return await session.scalar(select(func.count()).select_from(model).where(*where))


async def test_delete_needs_the_password_and_removes_everything(client, register, session):
    user = await register()
    other = await register()
    await _course_with_everything(client, user)
    other_course, _ = await _course_with_everything(client, other)
    session.add(Transcript(video_id="abcdefghijk", status="unavailable"))
    await session.commit()

    wrong = await client.request("DELETE", "/api/me", headers=user["headers"],
                                 json={"password": "not-my-password"})
    assert wrong.status_code == 422
    assert wrong.json()["error"]["details"][0]["loc"] == ["body", "password"]
    assert (await client.get("/api/me/profile", headers=user["headers"])).status_code == 200

    done = await client.request("DELETE", "/api/me", headers=user["headers"],
                                json={"password": PASSWORD})
    assert done.status_code == 204 and done.content == b""

    uid = uuid.UUID(user["user"]["id"])
    session.expire_all()
    assert await _count(session, User, User.id == uid) == 0
    for model, column in ((LearnerProfile, LearnerProfile.user_id), (Course, Course.owner_id),
                          (LessonNotes, LessonNotes.user_id), (QuizAttempt, QuizAttempt.user_id),
                          (StudySession, StudySession.user_id), (StudyPlan, StudyPlan.user_id),
                          (ActivityEvent, ActivityEvent.user_id)):
        assert await _count(session, model, column == uid) == 0, model.__name__
    # The other learner and the shared transcript cache are untouched.
    assert await _count(session, Course, Course.id == uuid.UUID(other_course)) == 1
    assert await _count(session, Lesson) > 0 and await _count(session, Topic) > 0
    assert await _count(session, Transcript) == 1
    assert (await client.get("/api/me/profile", headers=other["headers"])).status_code == 200

    # The old token stops working at once; login fails; the email can sign up again.
    assert (await client.get("/api/me/profile", headers=user["headers"])).status_code == 401
    login = await client.post("/api/auth/login", json={"email": user["user"]["email"],
                                                       "password": PASSWORD})
    assert login.status_code == 401
    again = await client.post("/api/auth/register", json={
        "name": "Again", "email": user["user"]["email"], "password": PASSWORD})
    assert again.status_code == 201
    assert again.json()["user"]["id"] != user["user"]["id"]


async def test_deleting_a_tutor_removes_learner_data_inside_their_shared_course(
        client, register, join, session):
    tutor = await register(role="tutor")
    course_id, lesson_id = await _course_with_everything(client, tutor)
    await client.patch(f"/api/courses/{course_id}", headers=tutor["headers"],
                       json={"is_shared": True})
    learner = await register()
    await join(tutor, course_id, learner)
    await client.patch(f"/api/lessons/{lesson_id}/notes", headers=learner["headers"],
                       json={"summary": "Mine."})
    assert (await client.request("DELETE", "/api/me", headers=tutor["headers"],
                                 json={"password": PASSWORD})).status_code == 204
    assert (await client.get("/api/me/export", headers=learner["headers"])).json()["notes"] == []
    assert (await client.get("/api/me/profile", headers=learner["headers"])).status_code == 200


async def test_wrong_passwords_are_limited_like_logins(client, register, monkeypatch):
    monkeypatch.setenv("LOGIN_MAX_FAILURES_PER_ACCOUNT_IP", "2")
    from app.core.config import get_settings
    get_settings.cache_clear()
    try:
        user = await register()
        for _ in range(2):
            response = await client.request("DELETE", "/api/me", headers=user["headers"],
                                            json={"password": "wrong-password"})
            assert response.status_code == 422
        blocked = await client.request("DELETE", "/api/me", headers=user["headers"],
                                       json={"password": PASSWORD})
        assert blocked.status_code == 429 and "Retry-After" in blocked.headers
        assert (await client.get("/api/me/profile", headers=user["headers"])).status_code == 200
    finally:
        get_settings.cache_clear()


async def test_delete_validates_the_body_and_needs_a_token(client, register):
    user = await register()
    for body in ({}, {"password": ""}, {"password": PASSWORD, "extra": 1}):
        response = await client.request("DELETE", "/api/me", headers=user["headers"], json=body)
        assert response.status_code == 422
    assert (await client.request("DELETE", "/api/me", json={"password": PASSWORD})
            ).status_code == 401
