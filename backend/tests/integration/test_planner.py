import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.core.time import local_today
from app.models import ActivityEvent, LearningPathNode, PlanTask, StudyPlanCourse, Topic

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


async def test_plan_is_private_and_shared_courses_can_be_planned(client, register, plan_course,
                                                                  join):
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
    assert (await client.post(f"/api/courses/{shared_id}/study-plan", headers=stranger["headers"],
            json={"start_date": "2030-01-07", "deadline": "2030-01-20"})).status_code == 404
    await join(tutor, shared_id, stranger)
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


# ---------- Phase 9: combined plans (shared daily capacity) and FR-5.6 ----------

async def _combined(client, user, course_ids=None, expect=200, **extra):
    monday = next_monday()
    body = {"start_date": monday.isoformat(),
            "deadline": (monday + timedelta(days=27)).isoformat(),
            "availability": WEEKDAYS(60), **extra}
    if course_ids is not None:
        body["course_ids"] = course_ids
    response = await client.post("/api/study-plans", json=body, headers=user["headers"])
    assert response.status_code == expect, response.text
    return response.json()


async def _get(client, user, plan_id, expect=200):
    response = await client.get(f"/api/study-plans/{plan_id}", headers=user["headers"])
    assert response.status_code == expect, response.text
    return response.json()


async def _all_lesson_tasks(session):
    """Every open-or-done lesson task in the database (any plan): (plan_id, lesson_id)."""
    rows = await session.execute(select(PlanTask.plan_id, PlanTask.lesson_id).where(
        PlanTask.revision_topic_id.is_(None)))
    return list(rows.all())


async def test_combined_plan_shares_daily_capacity_course_by_course(client, register,
                                                                    plan_course, session):
    """Two courses × 3 lessons of 30 min, 60 min a day: one queue, one budget. Course A's
    lessons, then course B's, so Tuesday holds the end of A and the start of B."""
    user = await register()
    a_id, _ = await plan_course(user, n=3, title="Course A")
    b_id, _ = await plan_course(user, n=3, title="Course B")
    plan = await _combined(client, user)
    assert (plan["combined"], plan["course_id"], plan["course_mode"]) == (True, None, "all")
    assert plan["course_ids"] == [a_id, b_id]                 # creation order, like the frontend
    days = {}
    for task in plan["tasks"]:
        days.setdefault(task["date"], []).append((task["course_id"], task["title"]))
    monday = next_monday()
    assert days == {
        monday.isoformat(): [(a_id, "L1"), (a_id, "L2")],
        (monday + timedelta(days=1)).isoformat(): [(a_id, "L3"), (b_id, "L1")],   # shared day
        (monday + timedelta(days=2)).isoformat(): [(b_id, "L2"), (b_id, "L3")]}
    for day in days:                                           # never more than the budget
        assert sum(t["planned_minutes"] for t in plan["tasks"] if t["date"] == day) <= 60
    # Membership is stored, in queue order (not inferred from course_id IS NULL).
    rows = (await session.execute(select(StudyPlanCourse.course_id, StudyPlanCourse.position)
                                  .where(StudyPlanCourse.plan_id == uuid.UUID(plan["id"]))
                                  .order_by(StudyPlanCourse.position))).all()
    assert [(str(c), p) for c, p in rows] == [(a_id, 0), (b_id, 1)]


async def test_selected_courses_keep_their_order_and_recalculate_in_place(client, register,
                                                                         plan_course):
    user = await register()
    a_id, _ = await plan_course(user, n=2)
    b_id, _ = await plan_course(user, n=2)
    c_id, _ = await plan_course(user, n=2)
    plan = await _combined(client, user, course_ids=[b_id, a_id])
    assert (plan["course_mode"], plan["course_ids"]) == ("selected", [b_id, a_id])
    assert plan["tasks"][0]["course_id"] == b_id
    again = await _combined(client, user, course_ids=[c_id, b_id])     # recalculate
    assert again["id"] == plan["id"] and again["course_ids"] == [c_id, b_id]
    assert a_id not in {t["course_id"] for t in again["tasks"]}        # removed course's open
    listed = (await client.get("/api/study-plans", headers=user["headers"])).json()
    assert [(p["id"], p["course_ids"], p["course_mode"]) for p in listed] == [
        (plan["id"], [c_id, b_id], "selected")]


async def test_a_course_is_in_at_most_one_plan(client, register, plan_course, session):
    """No duplicate tasks or double-booked days: selecting a course that has its own plan is
    refused; 'all' leaves it out (and says so); a single plan for a course in the combined
    plan is refused too."""
    user = await register()
    a_id, _ = await plan_course(user, n=2)
    b_id, _ = await plan_course(user, n=2)
    single = await _plan(client, user, a_id)
    refused = await _combined(client, user, course_ids=[a_id, b_id], expect=409)
    assert refused["error"]["code"] == "course_in_other_plan"
    assert refused["error"]["details"]["courses"] == [{"course_id": a_id,
                                                       "plan_id": single["id"]}]
    combined = await _combined(client, user)                           # all eligible
    assert combined["course_ids"] == [b_id] and combined["excluded_course_ids"] == [a_id]
    c_id, _ = await plan_course(user, n=1)
    await _combined(client, user, course_ids=[b_id, c_id])
    blocked = await _plan(client, user, c_id, expect=409)
    assert blocked["error"]["details"]["courses"][0]["plan_id"] == combined["id"]
    pairs = await _all_lesson_tasks(session)
    assert len({lesson for _, lesson in pairs}) == len(pairs)          # no lesson planned twice
    # The single plan is untouched and its endpoint still works.
    assert (await _get(client, user, single["id"]))["course_ids"] == [a_id]
    detail = (await client.get(f"/api/courses/{b_id}", headers=user["headers"])).json()
    assert detail["plan_id"] == combined["id"]                         # the plan that schedules it


async def test_move_existing_plans_keeps_completed_work(client, register, plan_course, session):
    user = await register()
    a_id, a = await plan_course(user, n=3)
    b_id, _ = await plan_course(user, n=2)
    single = await _plan(client, user, a_id)
    first = single["tasks"][0]
    await client.patch(f"/api/plan-tasks/{first['id']}", json={"status": "done"},
                       headers=user["headers"])
    await client.patch(f"/api/lessons/{a[1]}", json={"status": "skipped"},
                       headers=user["headers"])
    moved = await _combined(client, user, course_ids=[a_id, b_id], move_existing_plans=True)
    assert moved["moved_plan_ids"] == [single["id"]]
    kept = {t["id"]: t["status"] for t in moved["tasks"]}
    assert kept[first["id"]] == "done"                                 # same row, moved
    lesson_ids = [t["lesson_id"] for t in moved["tasks"]]
    assert sorted(lesson_ids) == sorted(set(lesson_ids))               # each lesson once
    assert a[0] in lesson_ids and a[2] in lesson_ids
    await _get(client, user, single["id"], expect=404)                 # old plan is gone
    status = (await client.get(f"/api/courses/{a_id}", headers=user["headers"])).json()
    lessons = [x["status"] for m in status["modules"] for x in m["lessons"]]
    assert lessons == ["completed", "skipped", "not-started"]          # progress untouched
    events = list(await session.scalars(select(ActivityEvent.title)))
    assert "Course plan moved into the combined plan" in events


async def test_combined_plan_follows_skips_completions_and_revisions(client, register,
                                                                     plan_course, session):
    user = await register()
    _, a = await plan_course(user, n=2)
    b_id, b = await plan_course(user, n=2)
    plan = await _combined(client, user)
    first = plan["tasks"][0]
    done = (await client.patch(f"/api/plan-tasks/{first['id']}", json={"status": "done"},
                               headers=user["headers"])).json()
    assert next(t for t in done["tasks"] if t["id"] == first["id"])["status"] == "done"
    await client.patch(f"/api/lessons/{b[0]}", json={"status": "skipped"},
                       headers=user["headers"])                      # FR-5.5 re-plans it
    again = await _get(client, user, plan["id"])
    assert b[0] not in [t["lesson_id"] for t in again["tasks"]]
    assert next(t for t in again["tasks"] if t["id"] == first["id"])["status"] == "done"
    topic = await session.scalar(select(Topic).where(Topic.course_id == uuid.UUID(b_id),
                                                     Topic.name == "Topic 2"))
    added = (await client.post(f"/api/study-plans/{plan['id']}/revision-tasks",
                               json={"topic_id": str(topic.id)}, headers=user["headers"])).json()
    titles = [t["title"] for t in added["tasks"]]
    assert "Revise: Topic 2" in titles and titles.index("Revise: Topic 2") == len(titles) - 1


async def test_combined_missed_tasks_are_rescheduled_without_loss(client, register,
                                                                  plan_course, session):
    user = await register()
    a_id, _ = await plan_course(user, n=2)
    _, b = await plan_course(user, n=2)
    plan = await _combined(client, user)
    done_id = plan["tasks"][0]["id"]
    await client.patch(f"/api/plan-tasks/{plan['tasks'][0]['id']}", json={"status": "done"},
                       headers=user["headers"])
    yesterday = local_today("UTC") - timedelta(days=1)
    for row in await session.scalars(select(PlanTask).where(
            PlanTask.plan_id == uuid.UUID(plan["id"]), PlanTask.status == "planned")):
        row.date = yesterday
    await session.commit()
    behind = await _get(client, user, plan["id"])
    assert behind["health"] == "behind"
    after = (await client.post(f"/api/study-plans/{plan['id']}/reschedule-missed",
                               headers=user["headers"])).json()
    assert after["rescheduled"] == 3
    lessons = [t["lesson_id"] for t in after["tasks"]]
    assert len(lessons) == 4 and len(set(lessons)) == 4               # none lost, none twice
    assert [t["status"] for t in after["tasks"]].count("done") == 1
    assert done_id in {t["id"] for t in after["tasks"]}
    assert all(t["date"] >= local_today("UTC").isoformat() for t in after["tasks"]
               if t["status"] == "planned")
    assert b[1] in lessons and a_id in after["course_ids"]


async def test_combined_plan_ownership_and_privacy(client, register, plan_course):
    owner, stranger = await register(), await register()
    a_id, _ = await plan_course(owner, n=1)
    assert (await _combined(client, stranger, expect=422))["error"]["details"][0][
        "type"] == "no_courses"
    await _combined(client, stranger, course_ids=[a_id], expect=404)   # not readable by them
    await _combined(client, owner, course_ids=[a_id, a_id], expect=422)
    plan = await _combined(client, owner)
    for response in [
        await client.get(f"/api/study-plans/{plan['id']}", headers=stranger["headers"]),
        await client.delete(f"/api/study-plans/{plan['id']}", headers=stranger["headers"]),
        await client.post(f"/api/study-plans/{plan['id']}/reschedule-missed",
                          headers=stranger["headers"]),
        await client.patch(f"/api/plan-tasks/{plan['tasks'][0]['id']}", json={"status": "done"},
                           headers=stranger["headers"]),
    ]:
        assert response.status_code == 404
    assert (await client.get("/api/study-plans", headers=stranger["headers"])).json() == []


async def test_database_enforces_one_combined_plan_and_one_plan_per_course(register, session):
    from datetime import date

    from sqlalchemy.exc import IntegrityError

    from app.models import Course, StudyPlan

    user = await register()
    uid = uuid.UUID(user["user"]["id"])
    row = {"user_id": uid, "course_id": None, "course_mode": "all",
           "start_date": date(2030, 1, 1), "deadline": date(2030, 2, 1), "availability": {}}
    session.add(StudyPlan(**row))
    await session.commit()
    session.add(StudyPlan(**row))
    with pytest.raises(IntegrityError):
        await session.commit()
    await session.rollback()

    course = Course(owner_id=uid, title="C")
    session.add(course)
    await session.flush()
    plan_one = await session.scalar(select(StudyPlan).where(StudyPlan.user_id == uid))
    single = StudyPlan(**{**row, "course_id": course.id, "course_mode": "course"})
    session.add(single)
    await session.flush()
    session.add_all([StudyPlanCourse(plan_id=plan_one.id, course_id=course.id, user_id=uid,
                                     position=0),
                     StudyPlanCourse(plan_id=single.id, course_id=course.id, user_id=uid,
                                     position=0)])
    with pytest.raises(IntegrityError):                       # same course in two plans
        await session.commit()
    await session.rollback()


async def test_deleting_a_course_updates_or_removes_combined_plans(client, register,
                                                                   plan_course, join):
    tutor, learner = await register(role="tutor"), await register()
    shared_id, _ = await plan_course(tutor, n=2, is_shared=True)
    await join(tutor, shared_id, learner)
    own_id, _ = await plan_course(learner, n=2)
    plan = await _combined(client, learner, course_ids=[shared_id, own_id])
    assert len(plan["tasks"]) == 4
    assert (await client.delete(f"/api/courses/{shared_id}", headers=tutor["headers"])
            ).status_code == 204                          # the tutor deletes the shared course
    after = await _get(client, learner, plan["id"])
    assert after["course_ids"] == [own_id] and len(after["tasks"]) == 2
    assert {t["course_id"] for t in after["tasks"]} == {own_id}
    await client.delete(f"/api/courses/{own_id}", headers=learner["headers"])
    await _get(client, learner, plan["id"], expect=404)       # no courses left → plan removed
    assert (await client.get("/api/study-plans", headers=learner["headers"])).json() == []


async def test_new_courses_are_flagged_then_join_on_recalculation(client, register,
                                                                  plan_course):
    user = await register()
    a_id, _ = await plan_course(user, n=2)
    plan = await _combined(client, user)
    assert plan["needs_recalculation"] is False
    c_id, _ = await plan_course(user, n=1)
    flagged = await _get(client, user, plan["id"])
    assert flagged["course_ids"] == [a_id]                    # nothing joins silently
    assert flagged["recalculation_reasons"] == ["new_courses"]
    joined = await _combined(client, user)
    assert joined["course_ids"] == [a_id, c_id] and joined["needs_recalculation"] is False
    selected = await _combined(client, user, course_ids=[a_id])
    await plan_course(user, n=1)
    assert (await _get(client, user, selected["id"]))["needs_recalculation"] is False


async def test_deleting_a_plan_frees_its_courses_and_keeps_progress(client, register,
                                                                    plan_course):
    user = await register()
    a_id, a = await plan_course(user, n=2)
    plan = await _combined(client, user)
    await client.patch(f"/api/plan-tasks/{plan['tasks'][0]['id']}", json={"status": "done"},
                       headers=user["headers"])
    assert (await client.delete(f"/api/study-plans/{plan['id']}", headers=user["headers"])
            ).status_code == 204
    detail = (await client.get(f"/api/courses/{a_id}", headers=user["headers"])).json()
    assert detail["plan_id"] is None
    assert detail["modules"][0]["lessons"][0]["status"] == "completed"
    assert len((await _plan(client, user, a_id))["tasks"]) == 1      # free for its own plan


async def test_level_change_asks_for_recalculation(client, register, plan_course):
    """FR-5.6: changing a course's level changes every estimate, so the plan that schedules
    it (single or combined) reports needs_recalculation until recalculated."""
    user = await register()
    a_id, _ = await plan_course(user, n=3)
    b_id, _ = await plan_course(user, n=2)
    plan = await _plan(client, user, a_id)
    combined = await _combined(client, user, course_ids=[b_id])
    assert plan["needs_recalculation"] is False and combined["needs_recalculation"] is False
    patched = (await client.patch(f"/api/courses/{a_id}", json={"level": "advanced"},
                                  headers=user["headers"])).json()
    assert patched["plan_needs_recalculation"] is True
    assert (await _get(client, user, plan["id"]))["recalculation_reasons"] == [
        "durations_changed"]
    await client.patch(f"/api/courses/{b_id}", json={"level": "advanced"},
                       headers=user["headers"])
    assert (await _get(client, user, combined["id"]))["needs_recalculation"] is True
    fresh = await _plan(client, user, a_id)
    assert fresh["needs_recalculation"] is False
    assert {t["planned_minutes"] for t in fresh["tasks"]} == {22.0}       # 20 × 1.1


async def test_a_course_that_stops_being_shared_leaves_the_plan_without_losing_its_place(
        client, register, plan_course, join):
    """Ownership is checked on every read: if a tutor stops sharing a course, the learner's
    combined plan stops scheduling it (and its tasks can't be changed), but its stored place
    stays, so sharing it again brings it back."""
    tutor, learner = await register(role="tutor"), await register()
    shared_id, _ = await plan_course(tutor, n=1, is_shared=True)
    await join(tutor, shared_id, learner)
    own_id, _ = await plan_course(learner, n=1)
    plan = await _combined(client, learner, course_ids=[shared_id, own_id])
    shared_task = next(t for t in plan["tasks"] if t["course_id"] == shared_id)
    await client.patch(f"/api/courses/{shared_id}", json={"is_shared": False},
                       headers=tutor["headers"])
    hidden = await _get(client, learner, plan["id"])
    assert hidden["course_ids"] == [own_id]
    response = await client.patch(f"/api/plan-tasks/{shared_task['id']}",
                                  json={"status": "done"}, headers=learner["headers"])
    assert response.status_code == 404
    listed = (await client.get("/api/study-plans", headers=learner["headers"])).json()
    assert listed[0]["course_ids"] == [shared_id, own_id]             # stored membership kept
    await client.patch(f"/api/courses/{shared_id}", json={"is_shared": True},
                       headers=tutor["headers"])
    assert (await _get(client, learner, plan["id"]))["course_ids"] == [shared_id, own_id]


@pytest.mark.parametrize("target", ["combined", "single"])
async def test_simultaneous_plan_edits_get_a_clean_409(client, register, plan_course, session,
                                                       monkeypatch, target):
    """The race the unique (user, course) constraint exists for: request 1 already saved the
    course into a plan, request 2 passed its "is this course in another plan?" check just
    before that. We recreate request 2's view by making the check see nothing; the database
    must refuse the commit, the API must answer 409 conflict (not 500), and nothing of
    request 2 may be saved."""
    from app.api.routes import planner

    user = await register()
    a_id, _ = await plan_course(user, n=2)
    b_id, _ = await plan_course(user, n=2)
    if target == "combined":
        winner = await _plan(client, user, a_id)                       # request 1: A's own plan

        async def call():
            return await client.post("/api/study-plans", headers=user["headers"], json={
                "start_date": next_monday().isoformat(),
                "deadline": (next_monday() + timedelta(days=27)).isoformat(),
                "course_ids": [a_id, b_id]})
    else:
        winner = await _combined(client, user, course_ids=[a_id])      # request 1: combined

        async def call():
            return await client.post(f"/api/courses/{a_id}/study-plan", headers=user["headers"],
                                     json={"start_date": next_monday().isoformat(),
                                           "deadline": (next_monday() + timedelta(days=13)
                                                        ).isoformat()})

    async def stale_check(*args, **kwargs):     # request 2 looked before request 1 committed
        return {}

    monkeypatch.setattr(planner, "courses_in_other_plans", stale_check)
    before = {p["id"] for p in (await client.get("/api/study-plans",
                                                 headers=user["headers"])).json()}
    response = await call()
    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "conflict"
    monkeypatch.undo()
    after = (await client.get("/api/study-plans", headers=user["headers"])).json()
    assert {p["id"] for p in after} == before                          # nothing half-saved
    assert (await _get(client, user, winner["id"]))["course_ids"] == [a_id]   # winner intact
    rows = await session.scalars(select(StudyPlanCourse.course_id).where(
        StudyPlanCourse.user_id == uuid.UUID(user["user"]["id"])))
    assert sorted(map(str, rows)) == [a_id]                            # A is still in one plan


async def test_a_combined_plans_size_doesnt_multiply_database_work(client, register, plan_course):
    """Regression (M1, Phase 10I): every course detail and plan read checks the plan that
    schedules the course. Its courses used to be loaded one at a time (about 5 SQL statements
    per course in the plan), so one request cost 29 statements with 3 courses and 264 with 50.
    The statement count must not depend on how many courses the combined plan holds."""
    from sqlalchemy import event

    from app.db.session import engine

    async def statements(user, method, url, **kw):
        count = [0]

        def tick(*_args, **_kwargs):
            count[0] += 1

        event.listen(engine.sync_engine, "before_cursor_execute", tick)
        try:
            response = await client.request(method, url, headers=user["headers"], **kw)
        finally:
            event.remove(engine.sync_engine, "before_cursor_execute", tick)
        assert response.status_code == 200, response.text
        return count[0], response.json()

    measured = {}
    for size in (2, 8):
        user = await register()
        courses = [await plan_course(user, n=3) for _ in range(size)]
        settings = {"start_date": str(next_monday()),
                    "deadline": str(next_monday() + timedelta(30))}
        plan = (await client.post("/api/study-plans", headers=user["headers"],
                                  json=settings)).json()
        assert len(plan["course_ids"]) == size
        first_course_id, _ = courses[0]
        detail, body = await statements(user, "GET", f"/api/courses/{first_course_id}")
        assert body["plan_needs_recalculation"] is False
        read, _ = await statements(user, "GET", f"/api/study-plans/{plan['id']}")
        measured[size] = (detail, read)
    assert measured[8] == measured[2], measured
