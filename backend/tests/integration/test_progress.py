import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.core.time import local_today
from app.models import ActivityEvent
from tests.fixtures.factories import create_quiz


def today(tz="UTC"):
    return local_today(tz)


async def _log(client, user, minutes, day=None, **extra):
    body = {"date": (day or today()).isoformat(), "minutes": minutes, "source": "manual", **extra}
    return await client.post("/api/study-sessions", json=body, headers=user["headers"])


async def _summary(client, user, course_id=None):
    url = "/api/progress/summary" + (f"?course_id={course_id}" if course_id else "")
    response = await client.get(url, headers=user["headers"])
    assert response.status_code == 200, response.text
    return response.json()


async def _complete(client, user, lesson_id):
    response = await client.patch(f"/api/lessons/{lesson_id}", json={"status": "completed"},
                                  headers=user["headers"])
    assert response.status_code == 200, response.text


# ---------- study sessions (FR-3.1, FR-3.2) ----------

async def test_log_session_creates_history_event_with_frontend_title(client, register, session):
    user = await register()
    created = await _log(client, user, 15.5)
    assert created.status_code == 201
    assert created.json()["source"] == "manual" and created.json()["minutes"] == 15.5
    await _log(client, user, 15)
    titles = sorted(e.title for e in await session.scalars(select(ActivityEvent)))
    assert titles == ["15 min study session", "15.5 min study session"]


@pytest.mark.parametrize("minutes, kind", [(0.5, "session_too_short"), (0.99, "session_too_short")])
async def test_sessions_under_one_minute_are_discarded(client, register, minutes, kind):
    user = await register()
    response = await _log(client, user, minutes, source="timer")
    assert response.status_code == 422
    assert response.json()["error"]["details"][0]["type"] == kind


@pytest.mark.parametrize("minutes", [0, -5, 1441])
async def test_session_minutes_out_of_range(client, register, minutes):
    user = await register()
    assert (await _log(client, user, minutes)).status_code == 422


async def test_future_date_uses_the_learners_time_zone(client, register):
    """Kiritimati is UTC+14: its 'today' is often the UTC tomorrow, and must be accepted."""
    user = await register(timezone="Pacific/Kiritimati")
    local = today("Pacific/Kiritimati")
    assert (await _log(client, user, 20, day=local)).status_code == 201
    future = await _log(client, user, 20, day=local + timedelta(days=1))
    assert future.json()["error"]["details"][0]["type"] == "date_in_future"


async def test_lesson_sets_course_and_access_is_checked(client, register, build):
    user, stranger = await register(), await register()
    ids = await build(user, {"M1": ["A"]})
    other = await build(user, {"X": []})
    logged = (await _log(client, user, 20, lesson_id=ids["A"])).json()
    assert logged["course_id"] == ids["course"]
    mismatch = await _log(client, user, 20, lesson_id=ids["A"], course_id=other["course"])
    assert mismatch.json()["error"]["details"][0]["type"] == "course_mismatch"
    assert (await _log(client, stranger, 20, lesson_id=ids["A"])).status_code == 404
    assert (await _log(client, stranger, 20, course_id=ids["course"])).status_code == 404


async def test_list_and_delete_own_sessions_only(client, register, session):
    user, stranger = await register(), await register()
    first = (await _log(client, user, 20)).json()
    await _log(client, user, 30, day=today() - timedelta(days=1))
    await _log(client, stranger, 45)
    listed = (await client.get("/api/study-sessions", headers=user["headers"])).json()
    assert [s["minutes"] for s in listed] == [20, 30]          # newest date first, own only

    url = f"/api/study-sessions/{first['id']}"
    assert (await client.delete(url, headers=stranger["headers"])).status_code == 404
    assert (await client.delete(url, headers=user["headers"])).status_code == 204
    events = [e.title for e in await session.scalars(
        select(ActivityEvent).where(ActivityEvent.user_id == uuid.UUID(user["user"]["id"])))]
    assert events == ["30 min study session"]                  # its history event went too
    assert (await client.delete(url, headers=user["headers"])).status_code == 404


# ---------- progress summary (FR-3.3) ----------

async def test_prd_acceptance_complete_lesson_and_log_15_minutes_today(client, register, build):
    """F3 acceptance: completing a lesson and logging 15 minutes today makes today active,
    increments the streak, and updates completion %, today's goal progress and the weekly
    chart."""
    user = await register()
    ids = await build(user, {"M1": ["A", "B"]})
    await _log(client, user, 20, day=today() - timedelta(days=1), course_id=ids["course"])
    before = await _summary(client, user)
    assert before["streak"] == {"current": 1, "longest": 1, "today_active": False,
                                "message": "Keep showing up for yourself."}
    assert before["completion_percent"] == 0

    await _complete(client, user, ids["A"])
    await _log(client, user, 15, course_id=ids["course"])
    after = await _summary(client, user)
    assert after["streak"]["current"] == 2 and after["streak"]["today_active"] is True
    assert after["completion_percent"] == 50
    assert after["daily_goal"] == {"goal_minutes": 30, "today_minutes": 15, "percent": 50.0,
                                   "minutes_left": 15, "reached": False}
    assert after["study_minutes"] == {"today": 15, "week": 35, "all_time": 35}
    assert after["estimated_total_minutes"] == 40 and after["estimated_remaining_minutes"] == 20
    activity = (await client.get("/api/progress/activity", headers=user["headers"])).json()
    assert [d["minutes"] for d in activity["days"]][-2:] == [20, 15]


async def test_gap_day_resets_current_streak_keeps_longest(client, register):
    user = await register()
    for days_ago in (5, 4, 3):
        await _log(client, user, 10, day=today() - timedelta(days=days_ago))
    streak = (await _summary(client, user))["streak"]
    assert (streak["current"], streak["longest"]) == (0, 3)
    assert streak["message"] == "New streak started — keep going!"   # FR-3.6


async def test_skipped_lessons_excluded_and_counted_separately(client, register, build):
    user = await register()
    ids = await build(user, {"M1": ["A", "B", "C", "D"]})
    await _complete(client, user, ids["A"])
    await client.patch(f"/api/lessons/{ids['B']}", json={"status": "skipped"},
                       headers=user["headers"])
    summary = await _summary(client, user, ids["course"])
    assert summary["completion_percent"] == 33                       # 1 ÷ (4 − 1)
    assert summary["lessons"] == {"total": 4, "completed": 1, "remaining": 2, "skipped": 1}
    assert summary["courses"][0]["status"] == "in-progress"
    assert summary["estimated_remaining_minutes"] == 40              # C and D


async def test_course_filter_and_daily_goal_stays_personal(client, register, build):
    user = await register()
    js, py = await build(user, {"M": ["A"]}), await build(user, {"M": ["B", "C"]})
    await _complete(client, user, js["A"])
    await _log(client, user, 12, course_id=js["course"])
    await _log(client, user, 8, course_id=py["course"])
    await client.put("/api/me/profile", headers=user["headers"], json={
        "goal": "", "level": "beginner", "known_topics": [], "weekly_minutes": 300,
        "availability": {d: 60 for d in ("mon", "tue", "wed", "thu", "fri", "sat", "sun")},
        "target_date": None, "daily_goal_minutes": 10, "show_practice_tasks": True})

    everything = await _summary(client, user)
    assert everything["completion_percent"] == 33            # 1 of 3 lessons across courses
    assert [c["completion_percent"] for c in everything["courses"]] == [100, 0]
    assert everything["courses"][0]["status"] == "completed"
    one = await _summary(client, user, js["course"])
    assert one["completion_percent"] == 100 and one["study_minutes"]["today"] == 12
    assert one["daily_goal"]["today_minutes"] == 20 and one["daily_goal"]["reached"] is True


async def test_shared_course_counts_once_you_join_it(client, register, build, join):
    tutor, learner = await register(role="tutor"), await register()
    ids = await build(tutor, {"M": ["A", "B"]}, is_shared=True)
    assert (await _summary(client, learner))["courses"] == []
    await join(tutor, ids["course"], learner)          # Option B: joining = enrolling
    assert [c["completion_percent"] for c in (await _summary(client, learner))["courses"]] == [0]
    await _complete(client, learner, ids["A"])
    summary = await _summary(client, learner)
    assert [c["completion_percent"] for c in summary["courses"]] == [50]
    tutor_view = await _summary(client, tutor, ids["course"])
    assert tutor_view["completion_percent"] == 0                     # progress is per learner


async def test_summary_today_uses_profile_time_zone(client, register):
    user = await register(timezone="Pacific/Kiritimati")
    assert (await _summary(client, user))["today"] == today("Pacific/Kiritimati").isoformat()


async def test_quiz_attempt_makes_day_active(client, register, build, session):
    user = await register()
    ids = await build(user, {"M": ["A"]})
    quiz = await create_quiz(session, uuid.UUID(ids["course"]), uuid.UUID(user["user"]["id"]),
                             ["js1", "js2", "js3"])
    await client.post(f"/api/quizzes/{quiz.id}/attempts", headers=user["headers"], json={
        "submission_key": str(uuid.uuid4()), "answers": {}, "allow_unanswered": True})
    assert (await _summary(client, user))["streak"]["current"] == 1


async def test_summary_access(client, register, build):
    owner, stranger = await register(), await register()
    ids = await build(owner, {"M": ["A"]})
    response = await client.get(f"/api/progress/summary?course_id={ids['course']}",
                                headers=stranger["headers"])
    assert response.status_code == 404
    assert (await client.get("/api/progress/summary")).status_code == 401


# ---------- activity ----------

async def test_activity_days_and_last_ten_events(client, register, build):
    user = await register()
    ids = await build(user, {"M": ["A"]})
    for minutes in range(1, 13):
        await _log(client, user, minutes)
    await _complete(client, user, ids["A"])
    activity = (await client.get("/api/progress/activity?days=3",
                                 headers=user["headers"])).json()
    assert [d["date"] for d in activity["days"]] == [
        (today() - timedelta(days=n)).isoformat() for n in (2, 1, 0)]
    assert activity["days"][-1]["minutes"] == sum(range(1, 13))
    recent = activity["recent"]
    assert len(recent) == 10 and recent[0]["type"] == "lesson_completed"
    assert recent[1]["title"] == "12 min study session"

    filtered = (await client.get(f"/api/progress/activity?course_id={ids['course']}",
                                 headers=user["headers"])).json()
    assert [e["type"] for e in filtered["recent"]] == ["lesson_completed"]
    assert filtered["days"][-1]["minutes"] == 0


@pytest.mark.parametrize("days", [0, 91])
async def test_activity_days_range(client, register, days):
    user = await register()
    response = await client.get(f"/api/progress/activity?days={days}", headers=user["headers"])
    assert response.status_code == 422


async def test_list_sessions_filtered_by_course(client, register, build):
    user = await register()
    ids = await build(user, {"M": []})
    await _log(client, user, 20, course_id=ids["course"])
    await _log(client, user, 30)
    listed = (await client.get(f"/api/study-sessions?course_id={ids['course']}&limit=5",
                               headers=user["headers"])).json()
    assert [s["minutes"] for s in listed] == [20]


# ---------- Phase 10E: idempotent session saves and active days in the activity chart ----------

async def test_resending_a_session_with_its_key_saves_it_once(client, register, build, session):
    """A retry after a timeout (the first save may have succeeded) must not double-count."""
    user = await register()
    ids = await build(user, {"M1": ["A"]})
    key = str(uuid.uuid4())
    body = {"lesson_id": ids["A"], "source": "timer", "submission_key": key}
    first = await _log(client, user, 25, **body)
    again = await _log(client, user, 25, **body)
    assert (first.status_code, again.status_code) == (201, 200)
    assert again.json()["id"] == first.json()["id"]
    summary = await _summary(client, user)
    assert summary["study_minutes"]["all_time"] == 25                 # not 50
    events = list(await session.scalars(select(ActivityEvent).where(
        ActivityEvent.ref_id == uuid.UUID(first.json()["id"]))))
    assert len(events) == 1                                           # one history entry


async def test_a_reused_key_for_a_different_session_is_refused(client, register):
    user = await register()
    key = str(uuid.uuid4())
    assert (await _log(client, user, 25, submission_key=key)).status_code == 201
    reused = await _log(client, user, 40, submission_key=key)
    assert reused.status_code == 409
    assert reused.json()["error"]["code"] == "submission_key_reused"
    assert (await _summary(client, user))["study_minutes"]["all_time"] == 25


async def test_keys_are_per_learner_and_optional(client, register):
    a, b = await register(), await register()
    key = str(uuid.uuid4())
    assert (await _log(client, a, 10, submission_key=key)).status_code == 201
    assert (await _log(client, b, 10, submission_key=key)).status_code == 201   # someone else's
    for _ in range(2):                                                 # manual logs, no key
        assert (await _log(client, a, 10)).status_code == 201
    assert (await _summary(client, a))["study_minutes"]["all_time"] == 30


async def test_two_simultaneous_saves_with_one_key_store_one_session(client, register):
    import asyncio

    user = await register()
    key = str(uuid.uuid4())
    responses = await asyncio.gather(*(_log(client, user, 15, submission_key=key)
                                       for _ in range(3)))
    assert sorted(r.status_code for r in responses) == [200, 200, 201]
    assert len({r.json()["id"] for r in responses}) == 1
    assert (await _summary(client, user))["study_minutes"]["all_time"] == 15


async def test_activity_days_say_which_days_were_active(client, register, build):
    """Same rule as the streak: ≥ 10 minutes (added up), a completed lesson or a quiz attempt."""
    user = await register()
    ids = await build(user, {"M1": ["A", "B"]})
    await _log(client, user, 5, day=today() - timedelta(days=3))       # 5 min: not active
    await _log(client, user, 6, day=today() - timedelta(days=2))       # 6 + 6 = 12: active
    await _log(client, user, 6, day=today() - timedelta(days=2))
    await _complete(client, user, ids["A"])                            # today: a completion
    days = (await client.get("/api/progress/activity", headers=user["headers"])).json()["days"]
    assert [(d["minutes"], d["active"]) for d in days][-4:] == [(5, False), (12, True),
                                                                (0, False), (0, True)]
    other = (await client.get(f"/api/progress/activity?course_id={ids['course']}",
                              headers=user["headers"])).json()["days"]
    assert [d["active"] for d in other][-4:] == [False, False, False, True]   # course filter


async def test_skipping_remembers_the_status_to_restore(client, register, build):
    user = await register()
    ids = await build(user, {"M1": ["A"]})
    patch = lambda status: client.patch(f"/api/lessons/{ids['A']}", json={"status": status},  # noqa: E731
                                        headers=user["headers"])
    await patch("in-progress")
    skipped = (await patch("skipped")).json()
    assert (skipped["status"], skipped["previous_status"]) == ("skipped", "in-progress")
    restored = (await patch(skipped["previous_status"])).json()
    assert (restored["status"], restored["previous_status"]) == ("in-progress", None)
