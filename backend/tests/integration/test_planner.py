import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.core.time import local_today
from app.models import ActivityEvent, LearningPathNode, PlanTask, Topic

WEEKDAYS = lambda m: {"mon": m, "tue": m, "wed": m, "thu": m, "fri": m,  # noqa: E731
                      "sat": 0, "sun": 0}


def next_monday():
    today = local_today("UTC")
    return today + timedelta(days=(7 - today.weekday()) % 7 or 7)


@pytest.fixture
def plan_course(client):
    """A course with `n` lessons of exactly 30 estimated minutes (20 min video × 1.5, no
    practice), each requiring the previous one, plus a "Topic" tag per lesson."""

    async def _make(user, n=10, minutes=20, **course_extra):
        course = (await client.post("/api/courses", headers=user["headers"], json={
            "title": "Plan course", "level": "beginner", **course_extra})).json()
        module = (await client.post(f"/api/courses/{course['id']}/modules", json={"title": "M"},
                                    headers=user["headers"])).json()
        ids, previous = [], None
        for i in range(n):
            lesson = (await client.post(f"/api/courses/{course['id']}/lessons",
                                        headers=user["headers"], json={
                                            "module_id": module["id"], "title": f"L{i + 1}",
                                            "video_minutes": minutes, "has_practice": False,
                                            "topics": [f"Topic {i + 1}"],
                                            "prerequisite_ids": [previous] if previous else []}
                                        )).json()
            ids.append(lesson["id"])
            previous = lesson["id"]
        return course["id"], ids

    return _make


async def _plan(client, user, course_id, start=None, deadline_days=13, availability=None,
                expect=200):
    start = start or next_monday()
    body = {"start_date": start.isoformat(),
            "deadline": (start + timedelta(days=deadline_days)).isoformat()}
    if availability is not None:
        body["availability"] = availability
    response = await client.post(f"/api/courses/{course_id}/study-plan", json=body,
                                 headers=user["headers"])
    assert response.status_code == expect, response.text
    return response.json()


def _by_date(plan):
    days = {}
    for task in plan["tasks"]:
        days.setdefault(task["date"], []).append(task["title"])
    return days


async def test_prd_acceptance_weekdays_only_and_on_track(client, register, plan_course):
    """F5 acceptance: 10 lessons of 30 min, 60 min available Mon–Fri and a two-week deadline →
    lessons spread across weekdays only, plan On track."""
    user = await register()
    course_id, _ = await plan_course(user)
    plan = await _plan(client, user, course_id, availability=WEEKDAYS(60))
    assert (plan["health"], plan["health_label"], plan["shortfall_minutes"]) == (
        "on-track", "On track", 0)
    monday = next_monday()
    assert _by_date(plan) == {(monday + timedelta(days=d)).isoformat():
                              [f"L{2 * d + 1}", f"L{2 * d + 2}"] for d in range(5)}
    assert plan["finish_date"] == (monday + timedelta(days=4)).isoformat()
    assert plan["at_risk_options"] is None


async def test_prd_acceptance_missed_monday_is_rescheduled_without_duplicates(
        client, register, plan_course, session):
    """F5 acceptance: missing Monday's tasks and selecting Reschedule moves them to the next
    available days without duplicating or losing tasks."""
    user = await register()
    course_id, lessons = await plan_course(user)
    plan = await _plan(client, user, course_id, availability=WEEKDAYS(60))
    # Pretend Monday was yesterday and nothing was done.
    yesterday = local_today("UTC") - timedelta(days=1)
    first_day = plan["tasks"][0]["date"]
    for row in await session.scalars(select(PlanTask)):
        if row.date.isoformat() == first_day:
            row.date = yesterday
    await session.commit()

    behind = (await client.get(f"/api/study-plans/{plan['id']}", headers=user["headers"])).json()
    assert behind["health"] == "behind"
    assert [t["status"] for t in behind["tasks"][:2]] == ["missed", "missed"]   # FR-5.4

    response = await client.post(f"/api/study-plans/{plan['id']}/reschedule-missed",
                                 headers=user["headers"])
    after = response.json()
    assert response.status_code == 200 and after["rescheduled"] == 2
    lesson_ids = [t["lesson_id"] for t in after["tasks"]]
    assert sorted(lesson_ids) == sorted(lessons)                       # nothing lost or doubled
    assert all(t["date"] >= local_today("UTC").isoformat() for t in after["tasks"])
    assert after["tasks"][0]["title"] == "L1"                           # missed work comes first
    assert after["health"] in ("on-track", "at-risk")
    event = await session.scalar(select(ActivityEvent).where(
        ActivityEvent.title == "2 missed tasks rescheduled"))
    assert event is not None and event.type == "plan_rescheduled"


async def test_prd_acceptance_halving_time_recalculates_and_warns(client, register,
                                                                  plan_course):
    """F5 acceptance: halving available time triggers recalculation and, if the deadline is
    no longer feasible, an At risk warning with the three options."""
    user = await register()
    course_id, _ = await plan_course(user)
    plan = await _plan(client, user, course_id, availability=WEEKDAYS(60), deadline_days=8)
    assert plan["health"] == "on-track"
    risky = await _plan(client, user, course_id, availability=WEEKDAYS(30), deadline_days=8)
    assert risky["id"] == plan["id"]                         # same plan, recalculated
    assert (risky["health_label"], risky["shortfall_minutes"]) == ("At risk", 90)
    options = risky["at_risk_options"]
    assert options["skip_content_minutes"] == 90
    assert options["extend_deadline"] == risky["finish_date"]
    assert options["increase_daily_time"] == 13                # 90 ÷ 7 weekdays, rounded up
    fits = await _plan(client, user, course_id, availability=WEEKDAYS(30), deadline_days=13)
    assert fits["health"] == "on-track"                        # two weeks still fits


async def test_long_session_flag(client, register, plan_course):
    user = await register()
    course_id, _ = await plan_course(user, n=2, minutes=60)    # 90-minute lessons
    plan = await _plan(client, user, course_id, availability=WEEKDAYS(60))
    assert [t["long_session"] for t in plan["tasks"]] == [True, True]
    assert len({t["date"] for t in plan["tasks"]}) == 2        # each alone on its day


@pytest.mark.parametrize("deadline_days, availability, message", [
    (-1, WEEKDAYS(60), "The deadline must be on or after the start date."),
    (6, WEEKDAYS(0), "Add study time to at least one weekday."),
])
async def test_plan_validation(client, register, plan_course, deadline_days, availability,
                               message):
    user = await register()
    course_id, _ = await plan_course(user, n=1)
    error = (await _plan(client, user, course_id, deadline_days=deadline_days,
                         availability=availability, expect=422))["error"]
    assert error["message"] == message


async def test_availability_defaults_to_profile(client, register, plan_course):
    user = await register()           # profile default: 60 min Mon–Fri
    course_id, _ = await plan_course(user, n=2)
    plan = await _plan(client, user, course_id)
    assert plan["availability"] == WEEKDAYS(60)


async def test_completed_tasks_are_kept_through_recalculation(client, register, plan_course):
    user = await register()
    course_id, lessons = await plan_course(user)
    plan = await _plan(client, user, course_id, availability=WEEKDAYS(60))
    first = plan["tasks"][0]
    done = await client.patch(f"/api/plan-tasks/{first['id']}", json={"status": "done"},
                              headers=user["headers"])
    assert done.status_code == 200
    lesson = (await client.get(f"/api/courses/{course_id}", headers=user["headers"])).json()
    assert lesson["modules"][0]["lessons"][0]["status"] == "completed"       # FR-5.7
    recalculated = await _plan(client, user, course_id, availability=WEEKDAYS(30),
                               deadline_days=20)
    kept = next(t for t in recalculated["tasks"] if t["lesson_id"] == lessons[0])
    assert (kept["id"], kept["status"], kept["date"]) == (first["id"], "done", first["date"])
    assert sorted(t["lesson_id"] for t in recalculated["tasks"]) == sorted(lessons)


async def test_completing_from_the_lesson_marks_the_task_done(client, register, plan_course):
    user = await register()
    course_id, lessons = await plan_course(user, n=3)
    plan = await _plan(client, user, course_id)
    await client.patch(f"/api/lessons/{lessons[0]}", json={"status": "completed"},
                       headers=user["headers"])
    fresh = (await client.get(f"/api/study-plans/{plan['id']}", headers=user["headers"])).json()
    assert [t["status"] for t in fresh["tasks"]] == ["done", "planned", "planned"]
    # The plan starts next Monday, so the current week (FR-5.8) has no tasks yet.
    assert fresh["this_week"] == {**fresh["this_week"], "planned_minutes": 0, "done_minutes": 0}


async def test_task_done_checks_prerequisites(client, register, plan_course):
    user = await register()
    course_id, _ = await plan_course(user, n=3)
    plan = await _plan(client, user, course_id)
    response = await client.patch(f"/api/plan-tasks/{plan['tasks'][2]['id']}",
                                  json={"status": "done"}, headers=user["headers"])
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "prerequisites_incomplete"


async def test_skip_replans_excludes_from_completion_and_is_reversible(client, register,
                                                                       plan_course):
    """FR-5.5: Skip removes the lesson from the plan and from completion %; un-skip restores."""
    user = await register()
    course_id, lessons = await plan_course(user, n=4)
    plan = await _plan(client, user, course_id)
    skipped = (await client.patch(f"/api/plan-tasks/{plan['tasks'][0]['id']}",
                                  json={"status": "skipped"}, headers=user["headers"])).json()
    assert [t["title"] for t in skipped["tasks"]] == ["L2", "L3", "L4"]   # re-planned, L1 gone
    summary = (await client.get(f"/api/progress/summary?course_id={course_id}",
                                headers=user["headers"])).json()
    assert summary["lessons"]["skipped"] == 1 and summary["estimated_remaining_minutes"] == 90
    await client.patch(f"/api/lessons/{lessons[1]}", json={"status": "completed"},
                       headers=user["headers"])             # allowed: L1 is skipped
    await client.patch(f"/api/lessons/{lessons[0]}", json={"status": "not-started"},
                       headers=user["headers"])             # un-skip from the lesson page
    back = (await client.get(f"/api/study-plans/{plan['id']}", headers=user["headers"])).json()
    titles = {t["title"]: t["status"] for t in back["tasks"]}
    assert titles["L1"] == "planned" and titles["L2"] == "done"


async def test_revision_tasks(client, register, plan_course, session):
    user = await register()
    course_id, lessons = await plan_course(user, n=3)
    plan = await _plan(client, user, course_id)
    topics = {t.name: t.id for t in await session.scalars(select(Topic))}
    url = f"/api/study-plans/{plan['id']}/revision-tasks"
    added = await client.post(url, json={"topic_id": str(topics["Topic 2"])},
                              headers=user["headers"])
    assert added.status_code == 201
    titles = [t["title"] for t in added.json()["tasks"]]
    assert titles == ["L1", "L2", "Revise: Topic 2", "L3"]        # right after its lesson
    revision = added.json()["tasks"][2]
    assert (revision["planned_minutes"], revision["lesson_id"]) == (15, lessons[1])

    duplicate = await client.post(url, json={"topic_id": str(topics["Topic 2"])},
                                  headers=user["headers"])
    assert duplicate.json()["error"]["code"] == "revision_exists"
    unknown = await client.post(url, json={"topic_id": str(uuid.uuid4())},
                                headers=user["headers"])
    assert unknown.json()["error"]["details"][0]["type"] == "unknown_topic"

    early = await client.patch(f"/api/plan-tasks/{revision['id']}", json={"status": "done"},
                               headers=user["headers"])
    assert early.json()["error"]["code"] == "source_lesson_incomplete"
    recalculated = await _plan(client, user, course_id, deadline_days=20)
    assert "Revise: Topic 2" in [t["title"] for t in recalculated["tasks"]]   # survives recalc
    for lesson in lessons[:2]:
        await client.patch(f"/api/lessons/{lesson}", json={"status": "completed"},
                           headers=user["headers"])
    revision_id = next(t["id"] for t in recalculated["tasks"] if t["title"].startswith("Revise"))
    done = (await client.patch(f"/api/plan-tasks/{revision_id}", json={"status": "done"},
                               headers=user["headers"])).json()
    assert next(t for t in done["tasks"] if t["id"] == revision_id)["status"] == "done"


async def test_revision_needs_a_tagged_lesson(client, register, plan_course, session):
    user = await register()
    course_id, lessons = await plan_course(user, n=1)
    plan = await _plan(client, user, course_id)
    await client.patch(f"/api/lessons/{lessons[0]}", json={"topics": ["Other"]},
                       headers=user["headers"])
    orphan = await session.scalar(select(Topic).where(Topic.name == "Topic 1"))
    response = await client.post(f"/api/study-plans/{plan['id']}/revision-tasks",
                                 json={"topic_id": str(orphan.id)}, headers=user["headers"])
    assert response.json()["error"]["details"][0]["type"] == "no_lesson_for_topic"


async def test_revision_skip(client, register, plan_course, session):
    user = await register()
    course_id, _ = await plan_course(user, n=2)
    plan = await _plan(client, user, course_id)
    topic = await session.scalar(select(Topic).where(Topic.name == "Topic 1"))
    added = (await client.post(f"/api/study-plans/{plan['id']}/revision-tasks",
                               json={"topic_id": str(topic.id)}, headers=user["headers"])).json()
    revision = next(t for t in added["tasks"] if t["revision_topic_id"])
    skipped = (await client.patch(f"/api/plan-tasks/{revision['id']}",
                                  json={"status": "skipped"}, headers=user["headers"])).json()
    assert next(t for t in skipped["tasks"] if t["id"] == revision["id"])["status"] == "skipped"


async def test_day_and_week_views(client, register, plan_course):
    user = await register()
    course_id, _ = await plan_course(user)
    plan = await _plan(client, user, course_id, availability=WEEKDAYS(60))
    url = f"/api/study-plans/{plan['id']}"
    monday = next_monday()
    day = (await client.get(f"{url}?view=day&date={monday.isoformat()}",
                            headers=user["headers"])).json()
    assert [t["title"] for t in day["tasks"]] == ["L1", "L2"] and day["view"] == "day"
    week = (await client.get(f"{url}?view=week&date={(monday + timedelta(days=3)).isoformat()}",
                             headers=user["headers"])).json()
    assert len(week["tasks"]) == 10
    later = (await client.get(f"{url}?view=week&date={(monday + timedelta(days=7)).isoformat()}",
                              headers=user["headers"])).json()
    assert later["tasks"] == []
    assert (await client.get(f"{url}?view=month", headers=user["headers"])).status_code == 422


async def test_plan_is_private_and_shared_courses_can_be_planned(client, register, plan_course):
    owner, stranger, tutor = await register(), await register(), await register(role="tutor")
    course_id, _ = await plan_course(owner, n=2)
    plan = await _plan(client, owner, course_id)
    for response in [
        await client.get(f"/api/study-plans/{plan['id']}", headers=stranger["headers"]),
        await client.patch(f"/api/plan-tasks/{plan['tasks'][0]['id']}", json={"status": "done"},
                           headers=stranger["headers"]),
        await client.post(f"/api/study-plans/{plan['id']}/reschedule-missed",
                          headers=stranger["headers"]),
        await client.post(f"/api/courses/{course_id}/study-plan", headers=stranger["headers"],
                          json={"start_date": "2030-01-07", "deadline": "2030-01-20"}),
        await client.patch(f"/api/plan-tasks/{uuid.uuid4()}", json={"status": "done"},
                           headers=owner["headers"]),
    ]:
        assert response.status_code == 404
    shared_id, _ = await plan_course(tutor, n=2, is_shared=True)
    learner_plan = await _plan(client, stranger, shared_id)
    assert len(learner_plan["tasks"]) == 2                    # a learner plans a tutor's course


async def test_prerequisite_cycle_is_reported_not_crashed(client, register, plan_course,
                                                          session):
    """The API never creates a cycle, but if stored data has one the planner says so."""
    user = await register()
    course_id, lessons = await plan_course(user, n=2)
    first = await session.scalar(select(LearningPathNode).where(
        LearningPathNode.lesson_id == uuid.UUID(lessons[0])))
    first.prerequisite_lesson_ids = [lessons[1]]
    await session.commit()
    error = (await _plan(client, user, course_id, expect=409))["error"]
    assert error["code"] == "plan_not_possible"
    assert error["message"].startswith("A prerequisite is missing or circular")
