import uuid
from datetime import date

import pytest
from sqlalchemy import select

from app.models import ActivityEvent, PlanTask, StudyPlan


@pytest.fixture
def build(client):
    """Factory: create a course with modules of lessons. Returns ids by title."""

    async def _build(user, modules: dict[str, list[str]], level="beginner", **course_extra):
        course = (await client.post("/api/courses", headers=user["headers"], json={
            "title": "Course", "level": level, **course_extra})).json()
        ids = {"course": course["id"]}
        for module_title, lessons in modules.items():
            module = (await client.post(f"/api/courses/{course['id']}/modules",
                                        json={"title": module_title},
                                        headers=user["headers"])).json()
            ids[module_title] = module["id"]
            for title in lessons:
                response = await client.post(f"/api/courses/{course['id']}/lessons",
                                             headers=user["headers"], json={
                                                 "module_id": module["id"], "title": title,
                                                 "video_minutes": 10})
                assert response.status_code == 201, response.text
                ids[title] = response.json()["id"]
        return ids

    return _build


async def _detail(client, user, course_id):
    return (await client.get(f"/api/courses/{course_id}", headers=user["headers"])).json()


def _order(detail):
    return [(m["title"], [(lesson["title"], lesson["position"], lesson["path_position"])
                          for lesson in m["lessons"]]) for m in detail["modules"]]


async def _patch(client, user, lesson_id, body):
    return await client.patch(f"/api/lessons/{lesson_id}", json=body, headers=user["headers"])


# ---------- create ----------

async def test_create_lesson_duration_topics_and_defaults(client, register, build):
    user = await register()
    ids = await build(user, {"M1": []}, level="intermediate")
    response = await client.post(f"/api/courses/{ids['course']}/lessons", headers=user["headers"],
                                 json={"module_id": ids["M1"], "title": "Variables",
                                       "video_minutes": 12, "topics": ["Variables", "variables",
                                                                       "Types"],
                                       "video_url": "https://www.youtube.com/watch?v=abc"})
    lesson = response.json()
    assert response.status_code == 201
    assert lesson["duration_minutes"] == 20.0 and lesson["duration_unknown"] is False  # 12×1.25+5
    assert lesson["topics"] == ["Types", "Variables"] and lesson["locked"] is True
    assert lesson["status"] == "not-started" and lesson["path_position"] == 0

    unknown = (await client.post(f"/api/courses/{ids['course']}/lessons", headers=user["headers"],
                                 json={"module_id": ids["M1"], "title": "Mystery"})).json()
    assert unknown["duration_minutes"] == 17.5 and unknown["duration_unknown"] is True  # 10×1.25+5


async def test_create_lesson_with_prerequisites_and_position(client, register, build):
    user = await register()
    ids = await build(user, {"M1": ["A", "B"]})
    url = f"/api/courses/{ids['course']}/lessons"
    created = await client.post(url, headers=user["headers"], json={
        "module_id": ids["M1"], "title": "Middle", "position": 1, "prerequisite_ids": [ids["A"]]})
    assert created.status_code == 201
    assert created.json()["prerequisite_ids"] == [ids["A"]]
    assert _order(await _detail(client, user, ids["course"])) == [
        ("M1", [("A", 0, 0), ("Middle", 1, 1), ("B", 2, 2)])]
    # a prerequisite placed *after* the new lesson is rejected, and nothing is saved
    bad = await client.post(url, headers=user["headers"], json={
        "module_id": ids["M1"], "title": "First", "position": 0, "prerequisite_ids": [ids["B"]]})
    assert bad.status_code == 422
    assert len((await _detail(client, user, ids["course"]))["modules"][0]["lessons"]) == 3


async def test_topics_are_reused_case_insensitively_across_lessons(client, register, build):
    user = await register()
    ids = await build(user, {"M1": ["A", "B"]})
    await _patch(client, user, ids["A"], {"topics": ["HTML"]})
    b = (await _patch(client, user, ids["B"], {"topics": ["html", "CSS"]})).json()
    assert b["topics"] == ["CSS", "HTML"]   # reused the existing "HTML" spelling


@pytest.mark.parametrize("body", [
    {"title": "x", "video_url": "javascript:alert(1)"},
    {"title": "x", "video_url": "ftp://files.example.com/v.mp4"},
    {"title": "x", "video_minutes": -1},
    {"title": "x", "video_minutes": 2000},
    {"title": ""},
    {"title": "x", "module_id": "not-a-uuid"},
])
async def test_create_lesson_validation(client, register, build, body):
    user = await register()
    ids = await build(user, {"M1": []})
    response = await client.post(f"/api/courses/{ids['course']}/lessons",
                                 json={"module_id": ids["M1"], **body}, headers=user["headers"])
    assert response.status_code == 422


async def test_create_lesson_module_must_belong_to_course(client, register, build):
    user = await register()
    first, second = await build(user, {"M1": []}), await build(user, {"Other": []})
    response = await client.post(f"/api/courses/{first['course']}/lessons", headers=user["headers"],
                                 json={"module_id": second["Other"], "title": "x"})
    assert response.status_code == 422
    assert response.json()["error"]["details"][0]["type"] == "module_not_found"


# ---------- edit + lock (FR-1.7, FR-1.8) ----------

async def test_editing_content_locks_and_recomputes_duration(client, register, build):
    user = await register()
    ids = await build(user, {"M1": ["A"]})
    await _patch(client, user, ids["A"], {"locked": False})
    edited = (await _patch(client, user, ids["A"], {"video_minutes": 20,
                                                    "has_practice": False})).json()
    assert edited["duration_minutes"] == 30.0 and edited["locked"] is True   # 20×1.5, no practice
    cleared = (await _patch(client, user, ids["A"], {"video_minutes": None})).json()
    assert cleared["duration_unknown"] is True and cleared["duration_minutes"] == 15.0


async def test_changing_course_level_recomputes_every_lesson(client, register, build):
    user = await register()
    ids = await build(user, {"M1": ["A", "B"]})
    detail = (await client.patch(f"/api/courses/{ids['course']}", json={"level": "advanced"},
                                 headers=user["headers"])).json()
    assert {lesson["duration_minutes"] for lesson in detail["modules"][0]["lessons"]} == {16.0}


async def test_null_only_allowed_for_nullable_fields(client, register, build):
    user = await register()
    ids = await build(user, {"M1": ["A"]})
    assert (await _patch(client, user, ids["A"], {"title": None})).status_code == 422
    assert (await _patch(client, user, ids["A"], {"video_url": None})).status_code == 200


# ---------- reorder / move (FR-1.7) ----------

async def test_reorder_within_module(client, register, build):
    user = await register()
    ids = await build(user, {"M1": ["A", "B", "C"]})
    response = await _patch(client, user, ids["C"], {"position": 0})
    assert response.status_code == 200 and response.json()["locked"] is True  # unchanged lock
    assert _order(await _detail(client, user, ids["course"])) == [
        ("M1", [("C", 0, 0), ("A", 1, 1), ("B", 2, 2)])]


async def test_move_lesson_between_modules(client, register, build):
    user = await register()
    ids = await build(user, {"M1": ["A", "B"], "M2": ["C"]})
    response = await _patch(client, user, ids["A"], {"module_id": ids["M2"], "position": 1})
    assert response.status_code == 200 and response.json()["module_id"] == ids["M2"]
    assert _order(await _detail(client, user, ids["course"])) == [
        ("M1", [("B", 0, 0)]), ("M2", [("C", 0, 1), ("A", 1, 2)])]


# ---------- prerequisites (FR-1.4 + PRD reorder rule) ----------

async def test_prerequisites_must_exist_and_come_earlier(client, register, build):
    user = await register()
    ids = await build(user, {"M1": ["A", "B"]})
    other = await build(user, {"X": ["Elsewhere"]})
    ok = await _patch(client, user, ids["B"], {"prerequisite_ids": [ids["A"]]})
    assert ok.status_code == 200 and ok.json()["prerequisite_ids"] == [ids["A"]]
    cases = [([ids["B"]], "self_prerequisite"), ([other["Elsewhere"]], "unknown_lesson"),
             ([str(uuid.uuid4())], "unknown_lesson")]
    for prereqs, kind in cases:
        response = await _patch(client, user, ids["B"], {"prerequisite_ids": prereqs})
        assert response.status_code == 422
        assert response.json()["error"]["details"][0]["type"] == kind
    after = await _patch(client, user, ids["A"], {"prerequisite_ids": [ids["B"]]})
    assert after.json()["error"]["details"][0]["type"] == "prerequisite_after_lesson"


async def test_reorder_breaking_prerequisite_warns_then_removes_link(client, register, build):
    user = await register()
    ids = await build(user, {"M1": ["A", "B", "C"]})
    await _patch(client, user, ids["C"], {"prerequisite_ids": [ids["A"], ids["B"]]})

    warned = await _patch(client, user, ids["C"], {"position": 1})   # C before B
    assert warned.status_code == 409
    error = warned.json()["error"]
    assert error["code"] == "prerequisite_order"
    assert error["details"] == [{"lesson_id": ids["C"], "lesson_title": "C",
                                 "prerequisite_id": ids["B"], "prerequisite_title": "B"}]
    # "undo" = nothing was saved
    assert _order(await _detail(client, user, ids["course"]))[0][1][2][0] == "C"

    kept = await _patch(client, user, ids["C"], {"position": 1,
                                                 "remove_broken_prerequisites": True})
    assert kept.status_code == 200 and kept.json()["prerequisite_ids"] == [ids["A"]]


async def test_module_reorder_can_break_prerequisites_too(client, register, build):
    user = await register()
    ids = await build(user, {"M1": ["A"], "M2": ["B"]})
    await _patch(client, user, ids["B"], {"prerequisite_ids": [ids["A"]]})
    url = f"/api/modules/{ids['M2']}"
    warned = await client.patch(url, json={"position": 0}, headers=user["headers"])
    assert warned.status_code == 409
    kept = await client.patch(url, json={"position": 0, "remove_broken_prerequisites": True},
                              headers=user["headers"])
    assert kept.status_code == 200 and kept.json()["lessons"][0]["prerequisite_ids"] == []


async def test_deleting_a_lesson_removes_it_from_prerequisites(client, register, build):
    user = await register()
    ids = await build(user, {"M1": ["A", "B", "C"]})
    await _patch(client, user, ids["C"], {"prerequisite_ids": [ids["A"], ids["B"]]})
    assert (await client.delete(f"/api/lessons/{ids['A']}",
                                headers=user["headers"])).status_code == 204
    detail = await _detail(client, user, ids["course"])
    assert _order(detail) == [("M1", [("B", 0, 0), ("C", 1, 1)])]
    assert detail["modules"][0]["lessons"][1]["prerequisite_ids"] == [ids["B"]]


# ---------- status: complete / skip (F3, FR-5.5, FR-5.7) ----------

async def test_complete_requires_prerequisites_completed_or_skipped(client, register, build):
    user = await register()
    ids = await build(user, {"M1": ["A", "B"]})
    await _patch(client, user, ids["B"], {"prerequisite_ids": [ids["A"]]})
    blocked = await _patch(client, user, ids["B"], {"status": "completed"})
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "prerequisites_incomplete"
    await _patch(client, user, ids["A"], {"status": "skipped"})          # skipped counts as done
    done = await _patch(client, user, ids["B"], {"status": "completed"})
    assert done.status_code == 200 and done.json()["completed_at"]


async def test_completion_logs_one_event_and_marks_plan_tasks_done(client, register, build,
                                                                   session):
    user = await register()
    ids = await build(user, {"M1": ["A"]})
    plan = StudyPlan(user_id=uuid.UUID(user["user"]["id"]), course_id=uuid.UUID(ids["course"]),
                     start_date=date.today(), deadline=date.today(),
                     availability={"mon": 60})
    session.add(plan)
    await session.flush()
    session.add(PlanTask(plan_id=plan.id, date=date.today(), lesson_id=uuid.UUID(ids["A"]),
                         planned_minutes=20))
    await session.commit()

    await _patch(client, user, ids["A"], {"status": "completed"})
    await _patch(client, user, ids["A"], {"status": "completed"})        # idempotent
    events = (await session.scalars(select(ActivityEvent))).all()
    assert [(e.type, e.title) for e in events] == [("lesson_completed", "A")]
    task = await session.scalar(select(PlanTask).execution_options(populate_existing=True))
    assert task.status == "done"


async def test_skip_is_reversible_and_blocks_completion(client, register, build):
    user = await register()
    ids = await build(user, {"M1": ["A"]})
    await _patch(client, user, ids["A"], {"status": "in-progress"})
    skipped = (await _patch(client, user, ids["A"], {"status": "skipped"})).json()
    assert skipped["status"] == "skipped"
    assert (await _patch(client, user, ids["A"], {"status": "completed"})).json()["error"][
        "code"] == "lesson_skipped"
    restored = (await _patch(client, user, ids["A"], {"status": "in-progress"})).json()
    assert restored["status"] == "in-progress"


async def test_uncompleting_clears_completed_at(client, register, build):
    user = await register()
    ids = await build(user, {"M1": ["A"]})
    await _patch(client, user, ids["A"], {"status": "completed"})
    undone = (await _patch(client, user, ids["A"], {"status": "not-started"})).json()
    assert undone["status"] == "not-started" and undone["completed_at"] is None


# ---------- ownership + shared courses ----------

async def test_shared_course_learner_can_only_change_own_status(client, register, build):
    tutor, learner, other = await register(role="tutor"), await register(), await register()
    ids = await build(tutor, {"M1": ["A"]}, is_shared=True)
    for body in [{"title": "x"}, {"position": 0}, {"locked": False},
                 {"status": "completed", "title": "x"}]:
        assert (await _patch(client, learner, ids["A"], body)).status_code == 403, body
    assert (await client.delete(f"/api/lessons/{ids['A']}",
                                headers=learner["headers"])).status_code == 403

    done = await _patch(client, learner, ids["A"], {"status": "completed"})
    assert done.status_code == 200 and done.json()["status"] == "completed"
    # progress is per learner: the tutor and another learner still see not-started
    for viewer in (tutor, other):
        detail = await _detail(client, viewer, ids["course"])
        assert detail["modules"][0]["lessons"][0]["status"] == "not-started"


async def test_private_course_lessons_are_404_for_others(client, register, build):
    owner, stranger = await register(), await register()
    ids = await build(owner, {"M1": ["A"]})
    assert (await _patch(client, stranger, ids["A"], {"status": "completed"})).status_code == 404
    assert (await client.delete(f"/api/lessons/{ids['A']}",
                                headers=stranger["headers"])).status_code == 404
    assert (await client.post(f"/api/courses/{ids['course']}/lessons", headers=stranger["headers"],
                              json={"module_id": ids["M1"], "title": "x"})).status_code == 404
    assert (await _patch(client, owner, str(uuid.uuid4()), {"title": "x"})).status_code == 404
