import uuid

import pytest

COURSE = {"title": "JavaScript Foundations", "subject": "Web development",
          "description": "Learn JS from scratch", "level": "beginner",
          "prerequisites": ["Basic HTML", "basic html", "A code editor"]}


async def _create(client, user, **overrides):
    response = await client.post("/api/courses", json={**COURSE, **overrides},
                                 headers=user["headers"])
    assert response.status_code == 201, response.text
    return response.json()


async def test_create_and_get_course(client, register):
    user = await register()
    created = await _create(client, user)
    assert created["access"] == "owner" and created["modules"] == []
    assert created["prerequisites"] == ["Basic HTML", "A code editor"]   # FR-1.4, deduped
    detail = (await client.get(f"/api/courses/{created['id']}", headers=user["headers"])).json()
    assert detail["title"] == "JavaScript Foundations" and detail["lesson_count"] == 0


async def test_list_only_own_and_shared_courses_with_filters(client, register, join):
    alice, bob, tutor = await register(), await register(), await register(role="tutor")
    await _create(client, alice, title="Alice JS")
    await _create(client, alice, title="Alice Python", level="advanced", subject="Python")
    await _create(client, bob, title="Bob private")
    shared = await _create(client, tutor, title="Tutor shared", is_shared=True)
    await _create(client, tutor, title="Tutor draft")

    titles = lambda r: sorted(c["title"] for c in r.json())  # noqa: E731
    # Option B: a shared course is listed only for learners who joined with its code.
    assert titles(await client.get("/api/courses", headers=alice["headers"])) == [
        "Alice JS", "Alice Python"]
    await join(tutor, shared["id"], alice)
    assert titles(await client.get("/api/courses", headers=bob["headers"])) == ["Bob private"]
    listed = await client.get("/api/courses", headers=alice["headers"])
    assert titles(listed) == ["Alice JS", "Alice Python", "Tutor shared"]
    shared = next(c for c in listed.json() if c["title"] == "Tutor shared")
    assert shared["access"] == "shared"

    h = alice["headers"]
    assert titles(await client.get("/api/courses?q=python", headers=h)) == ["Alice Python"]
    assert titles(await client.get("/api/courses?level=advanced", headers=h)) == ["Alice Python"]
    assert titles(await client.get("/api/courses?subject=PYTHON", headers=h)) == ["Alice Python"]
    assert titles(await client.get("/api/courses?q=%25", headers=h)) == []  # "%" is literal


async def test_other_users_private_course_is_404_not_403(client, register):
    owner, stranger = await register(), await register()
    course = await _create(client, owner)
    for method in ("get", "patch", "delete"):
        kwargs = {"json": {"title": "Hacked"}} if method == "patch" else {}
        response = await getattr(client, method)(f"/api/courses/{course['id']}",
                                                 headers=stranger["headers"], **kwargs)
        assert response.status_code == 404, method
    missing = await client.get(f"/api/courses/{uuid.uuid4()}", headers=owner["headers"])
    assert missing.status_code == 404


async def test_shared_course_is_read_only_for_others(client, register, join):
    tutor, learner = await register(role="tutor"), await register()
    course = await _create(client, tutor, is_shared=True)
    url = f"/api/courses/{course['id']}"
    assert (await client.get(url, headers=learner["headers"])).status_code == 404  # not joined
    await join(tutor, course["id"], learner)
    assert (await client.get(url, headers=learner["headers"])).json()["access"] == "shared"
    patch = await client.patch(url, json={"title": "Mine now"}, headers=learner["headers"])
    delete = await client.delete(url, headers=learner["headers"])
    assert patch.status_code == delete.status_code == 403


async def test_only_tutors_can_share(client, register):
    learner, tutor = await register(), await register(role="tutor")
    response = await client.post("/api/courses", json={**COURSE, "is_shared": True},
                                 headers=learner["headers"])
    assert response.status_code == 403
    own = await _create(client, learner)
    patch = await client.patch(f"/api/courses/{own['id']}", json={"is_shared": True},
                               headers=learner["headers"])
    assert patch.status_code == 403
    assert (await _create(client, tutor, is_shared=True))["is_shared"] is True


async def test_patch_course_partial_update(client, register):
    user = await register()
    course = await _create(client, user)
    response = await client.patch(f"/api/courses/{course['id']}",
                                  json={"description": "New text"}, headers=user["headers"])
    assert response.status_code == 200
    assert response.json()["description"] == "New text"
    assert response.json()["title"] == COURSE["title"]          # untouched


@pytest.mark.parametrize("body", [{"title": None}, {"title": ""}, {"level": "expert"},
                                  {"owner_id": str(uuid.uuid4())}])
async def test_patch_course_validation(client, register, body):
    user = await register()
    course = await _create(client, user)
    response = await client.patch(f"/api/courses/{course['id']}", json=body,
                                  headers=user["headers"])
    assert response.status_code == 422


async def test_delete_course(client, register):
    user = await register()
    course = await _create(client, user)
    assert (await client.delete(f"/api/courses/{course['id']}",
                                headers=user["headers"])).status_code == 204
    assert (await client.get(f"/api/courses/{course['id']}",
                             headers=user["headers"])).status_code == 404


async def test_courses_require_auth(client):
    assert (await client.get("/api/courses")).status_code == 401
    assert (await client.post("/api/courses", json=COURSE)).status_code == 401


async def test_us01_list_shows_your_status_and_progress_and_filters_by_status(client, register,
                                                                              build):
    """US-01: the dashboard shows title, subject, status and progress, per viewer."""
    user, other = await register(), await register()
    started = await build(user, {"M": ["A", "B", "C"]}, title="Started")
    await build(user, {"M": ["X"]}, title="Untouched")
    await client.patch(f"/api/lessons/{started['A']}", json={"status": "completed"},
                       headers=user["headers"])
    listed = {c["title"]: c for c in (await client.get("/api/courses",
                                                       headers=user["headers"])).json()}
    assert (listed["Started"]["completion_percent"], listed["Started"]["status"]) == (
        33, "in-progress")
    assert (listed["Untouched"]["completion_percent"], listed["Untouched"]["status"]) == (
        0, "not-started")
    in_progress = (await client.get("/api/courses?status=in-progress",
                                    headers=user["headers"])).json()
    assert [c["title"] for c in in_progress] == ["Started"]
    assert (await client.get("/api/courses", headers=other["headers"])).json() == []
    bad = await client.get("/api/courses?status=finished", headers=user["headers"])
    assert bad.status_code == 422


async def test_us14_modules_show_total_time_without_skipped_lessons(client, register, build):
    user = await register()
    ids = await build(user, {"M1": ["A", "B"], "M2": ["C"]})          # 20 min each
    await client.patch(f"/api/lessons/{ids['B']}", json={"status": "skipped"},
                       headers=user["headers"])
    detail = (await client.get(f"/api/courses/{ids['course']}", headers=user["headers"])).json()
    assert [m["total_minutes"] for m in detail["modules"]] == [20.0, 20.0]
    assert detail["status"] == "not-started" and detail["completion_percent"] == 0


async def test_course_detail_tells_you_your_plan_after_a_reload(client, register, build):
    user = await register()
    ids = await build(user, {"M": ["A"]})
    url = f"/api/courses/{ids['course']}"
    assert (await client.get(url, headers=user["headers"])).json()["plan_id"] is None
    plan = (await client.post(f"{url}/study-plan", headers=user["headers"], json={
        "start_date": "2030-01-07", "deadline": "2030-01-20"})).json()
    assert (await client.get(url, headers=user["headers"])).json()["plan_id"] == plan["id"]


async def test_course_colours_persist_and_cycle_like_the_frontend(client, register):
    """Phase 9: palette[number of your courses % 3] by default; explicit values are kept;
    only the palette is accepted (the value becomes a CSS class)."""
    user = await register()
    colors = [(await _create(client, user, title=f"C{i}"))["color"] for i in range(4)]
    assert colors == ["sage", "lavender", "peach", "sage"]
    chosen = await _create(client, user, color="peach")
    assert chosen["color"] == "peach"
    patched = await client.patch(f"/api/courses/{chosen['id']}", json={"color": "lavender"},
                                 headers=user["headers"])
    assert patched.json()["color"] == "lavender"
    listed = {c["id"]: c["color"] for c in (await client.get(
        "/api/courses", headers=user["headers"])).json()}
    assert listed[chosen["id"]] == "lavender"
    for bad in ("red", "sage; background:url(x)", "", "SAGE"):
        response = await client.post("/api/courses", json={**COURSE, "color": bad},
                                     headers=user["headers"])
        assert response.status_code == 422, bad
