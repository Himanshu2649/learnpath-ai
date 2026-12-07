import pytest

JS = {"title": "JavaScript Foundations", "subject": "Web development", "level": "beginner"}


@pytest.fixture
def course(client):
    async def _make(user, **extra):
        response = await client.post("/api/courses", json={**JS, **extra},
                                     headers=user["headers"])
        assert response.status_code == 201
        return response.json()

    return _make


async def _generate(client, user, course_id, **body):
    return await client.post(f"/api/courses/{course_id}/generate-path", json=body,
                             headers=user["headers"])


def _lessons(detail):
    return [x for m in detail["modules"] for x in m["lessons"]]


async def _detail(client, user, course_id):
    return (await client.get(f"/api/courses/{course_id}", headers=user["headers"])).json()


async def test_generate_fresh_javascript_path(client, register, course):
    user = await register()
    c = await course(user)
    response = await _generate(client, user, c["id"])
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["template"] == "javascript"
    assert data["recommended_prerequisites"] == ["Basic HTML & CSS", "Comfort with a code editor"]
    assert data["course"]["prerequisites"] == data["recommended_prerequisites"]
    lessons = _lessons(data["course"])
    assert [m["title"] for m in data["course"]["modules"]] == [
        "The foundations", "Think like a developer", "Work with data", "Bring it to life"]
    assert len(lessons) == 12 and all(x["sample"] and not x["locked"] for x in lessons)
    assert [x["duration_minutes"] for x in lessons[:3]] == [20.0, 23.0, 27.5]   # 10/12/15 × 1.5 + 5
    assert lessons[1]["video_url"].endswith("&t=600s") and lessons[0]["topics"] == ["Variables"]
    assert lessons[0]["prerequisite_ids"] == [] and lessons[1]["prerequisite_ids"] == [
        lessons[0]["id"]]                                                         # FR-1.4 chain
    assert data["summary"] == {"created": 12, "updated": 0, "kept_locked": 0,
                               "completion_kept": 0, "removed": 0}
    # FR-1.6: 282 remaining minutes at the profile default of 300 min/week → 1 week
    assert data["suggested_pace"]["weekly_minutes"] == 300 and data["suggested_pace"]["weeks"] == 1
    assert data["plan_needs_recalculation"] is False


async def test_whole_path_regeneration_needs_confirmation(client, register, course):
    user = await register()
    c = await course(user)
    await _generate(client, user, c["id"])
    response = await _generate(client, user, c["id"])
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "confirmation_required"
    assert response.json()["error"]["details"]["lessons"] == 12
    assert (await _generate(client, user, c["id"], confirm=True)).status_code == 200


async def test_regeneration_keeps_completion_by_video_url(client, register, course):
    user = await register()
    c = await course(user)
    first = _lessons((await _generate(client, user, c["id"])).json()["course"])
    for lesson in first[:2]:
        await client.patch(f"/api/lessons/{lesson['id']}", json={"status": "completed"},
                           headers=user["headers"])
    again = (await _generate(client, user, c["id"], confirm=True)).json()
    lessons = _lessons(again["course"])
    assert [x["id"] for x in lessons] == [x["id"] for x in first]      # same lessons, same ids
    assert [x["status"] for x in lessons[:3]] == ["completed", "completed", "not-started"]
    assert again["summary"]["completion_kept"] == 12 and again["summary"]["created"] == 0


async def test_new_level_updates_course_and_durations(client, register, course):
    user = await register()
    c = await course(user)
    await _generate(client, user, c["id"])
    data = (await _generate(client, user, c["id"], confirm=True, level="advanced")).json()
    assert data["course"]["level"] == "advanced"
    assert [x["duration_minutes"] for x in _lessons(data["course"])[:3]] == [16.0, 18.2, 21.5]


async def test_known_topics_suggest_skips_and_accepting_reduces_remaining_time(client, register,
                                                                               course):
    """F1 acceptance: known topics produce Suggested skip markers, and accepting them updates
    the remaining time."""
    user = await register()
    c = await course(user)
    data = (await _generate(client, user, c["id"], known_topics=["variables"])).json()
    lessons = _lessons(data["course"])
    assert [x["suggested_skip"] for x in lessons[:4]] == [True, True, True, False]
    summary = lambda: client.get(f"/api/progress/summary?course_id={c['id']}",  # noqa: E731
                                 headers=user["headers"])
    before = (await summary()).json()["estimated_remaining_minutes"]
    for lesson in lessons[:2]:      # accept two suggestions
        await client.patch(f"/api/lessons/{lesson['id']}", json={"status": "skipped"},
                           headers=user["headers"])
    rejected = await client.patch(f"/api/lessons/{lessons[2]['id']}",   # reject one
                                  json={"suggested_skip": False}, headers=user["headers"])
    assert rejected.json()["suggested_skip"] is False and rejected.json()["status"] == "not-started"
    after = (await summary()).json()["estimated_remaining_minutes"]
    assert after == before - 20 - 23


async def test_profile_known_topics_are_the_default(client, register, course):
    user = await register()
    await client.put("/api/me/profile", headers=user["headers"], json={
        "goal": "", "level": "beginner", "known_topics": ["DOM"], "weekly_minutes": 60,
        "availability": {d: 60 for d in ("mon", "tue", "wed", "thu", "fri", "sat", "sun")},
        "target_date": None, "daily_goal_minutes": 30, "show_practice_tasks": True})
    c = await course(user)
    data = (await _generate(client, user, c["id"])).json()
    assert [x["suggested_skip"] for x in _lessons(data["course"])][-3:] == [True, True, True]
    assert data["suggested_pace"]["weeks"] == 5       # ceil(282 ÷ 60)


async def test_locked_items_survive_regeneration(client, register, course):
    """F1 acceptance: locked lessons survive regeneration."""
    user = await register()
    c = await course(user)
    data = (await _generate(client, user, c["id"])).json()
    modules = data["course"]["modules"]
    edited = modules[1]["lessons"][0]
    await client.patch(f"/api/lessons/{edited['id']}", json={"title": "My conditionals"},
                       headers=user["headers"])                                  # locks it
    await client.patch(f"/api/modules/{modules[3]['id']}", json={"title": "My finale"},
                       headers=user["headers"])                                  # locks it
    extra = (await client.post(f"/api/courses/{c['id']}/modules", json={"title": "Scratch"},
                               headers=user["headers"])).json()
    await client.patch(f"/api/modules/{extra['id']}", json={"locked": False},
                       headers=user["headers"])                                  # unlocked extra
    again = (await _generate(client, user, c["id"], confirm=True)).json()
    titles = [m["title"] for m in again["course"]["modules"]]
    assert titles == ["The foundations", "Think like a developer", "Work with data", "My finale"]
    kept = again["course"]["modules"][1]["lessons"][0]
    assert (kept["id"], kept["title"], kept["locked"]) == (edited["id"], "My conditionals", True)
    assert again["summary"]["kept_locked"] == 4      # the edited lesson + the 3 in "My finale"


async def test_general_subject_matches_by_position(client, register, course):
    user = await register()
    c = await course(user, title="Kitchen basics", subject="Cooking")
    lessons = _lessons((await _generate(client, user, c["id"])).json()["course"])
    assert all(x["video_url"] is None for x in lessons)
    for lesson in lessons[:5]:      # in order: each lesson's prerequisite is the one before
        await client.patch(f"/api/lessons/{lesson['id']}", json={"status": "completed"},
                           headers=user["headers"])
    again = _lessons((await _generate(client, user, c["id"], confirm=True)).json()["course"])
    assert [x["id"] for x in again] == [x["id"] for x in lessons]
    assert [x["status"] for x in again][4:6] == ["completed", "not-started"]


async def test_changed_video_does_not_keep_completion(client, register, course, session):
    user = await register()
    c = await course(user)
    first = _lessons((await _generate(client, user, c["id"])).json()["course"])
    target = first[0]
    await client.patch(f"/api/lessons/{target['id']}", json={"status": "completed"},
                       headers=user["headers"])
    await client.patch(f"/api/lessons/{target['id']}", headers=user["headers"],
                       json={"video_url": "https://example.com/mine", "locked": False})
    again = (await _generate(client, user, c["id"], confirm=True)).json()
    lessons = _lessons(again["course"])
    assert target["id"] not in [x["id"] for x in lessons]      # replaced: URL didn't match
    assert lessons[0]["status"] == "not-started" and again["summary"]["removed"] == 1


async def test_regenerate_module(client, register, course):
    user = await register()
    c = await course(user)
    module = (await _generate(client, user, c["id"])).json()["course"]["modules"][0]
    url = f"/api/modules/{module['id']}"
    await client.patch(url, json={"title": "Renamed"}, headers=user["headers"])
    locked = await client.post(f"{url}/regenerate", headers=user["headers"])
    assert locked.status_code == 409 and locked.json()["error"]["code"] == "locked"
    await client.patch(url, json={"locked": False}, headers=user["headers"])
    response = await client.post(f"{url}/regenerate", headers=user["headers"])
    assert response.status_code == 200
    assert response.json()["module"]["title"] == "The foundations"
    assert [x["id"] for x in response.json()["module"]["lessons"]] == [
        x["id"] for x in module["lessons"]]


async def test_regenerate_manual_module_only_reestimates(client, register, course):
    user = await register()
    c = await course(user)
    await _generate(client, user, c["id"])
    extra = (await client.post(f"/api/courses/{c['id']}/modules", json={"title": "Mine"},
                               headers=user["headers"])).json()
    await client.patch(f"/api/modules/{extra['id']}", json={"locked": False},
                       headers=user["headers"])
    lesson = (await client.post(f"/api/courses/{c['id']}/lessons", headers=user["headers"],
                                json={"module_id": extra["id"], "title": "Own lesson",
                                      "video_minutes": 20, "locked": False})).json()
    await client.patch(f"/api/courses/{c['id']}", json={"level": "advanced"},
                       headers=user["headers"])
    response = (await client.post(f"/api/modules/{extra['id']}/regenerate",
                                  headers=user["headers"])).json()
    assert response["module"]["title"] == "Mine"
    assert response["module"]["lessons"][0]["id"] == lesson["id"]
    assert response["module"]["lessons"][0]["duration_minutes"] == 27.0   # 20 × 1.1 + 5


async def test_regenerate_lesson_keeps_place_and_links(client, register, course):
    user = await register()
    c = await course(user)
    lessons = _lessons((await _generate(client, user, c["id"])).json()["course"])
    target = lessons[4]
    url = f"/api/lessons/{target['id']}"
    await client.patch(url, json={"title": "Edited"}, headers=user["headers"])
    assert (await client.post(f"{url}/regenerate",
                              headers=user["headers"])).json()["error"]["code"] == "locked"
    await client.patch(url, json={"locked": False}, headers=user["headers"])
    response = (await client.post(f"{url}/regenerate", headers=user["headers"])).json()
    assert response["lesson"]["title"] == "Loops & iteration"
    assert response["lesson"]["prerequisite_ids"] == target["prerequisite_ids"]
    assert response["lesson"]["position"] == target["position"]


async def test_regenerate_manual_lesson_refreshes_objectives(client, register, course):
    user = await register()
    c = await course(user)
    module = (await _generate(client, user, c["id"])).json()["course"]["modules"][0]
    lesson = (await client.post(f"/api/courses/{c['id']}/lessons", headers=user["headers"],
                                json={"module_id": module["id"], "title": "Bonus Tips",
                                      "topics": ["Variables"], "locked": False})).json()
    response = (await client.post(f"/api/lessons/{lesson['id']}/regenerate",
                                  headers=user["headers"])).json()
    assert response["lesson"]["objectives"] == ["Explain bonus tips",
                                                "Apply Variables in a practical example"]


async def test_path_endpoints_access(client, register, course, join):
    owner, stranger, tutor = await register(), await register(), await register(role="tutor")
    c = await course(owner)
    module = (await _generate(client, owner, c["id"])).json()["course"]["modules"][0]
    assert (await _generate(client, stranger, c["id"])).status_code == 404
    assert (await client.post(f"/api/modules/{module['id']}/regenerate",
                              headers=stranger["headers"])).status_code == 404
    shared = await course(tutor, is_shared=True)
    assert (await _generate(client, owner, shared["id"])).status_code == 404   # not joined
    await join(tutor, shared["id"], owner)
    assert (await _generate(client, owner, shared["id"])).status_code == 403   # read-only


async def test_plan_needs_recalculation_flag(client, register, course):
    """FR-5.6: the flag means "your plan no longer matches the course", not "a plan exists".
    Regenerating the identical path keeps the plan valid; a new level changes every estimate."""
    user = await register()
    c = await course(user)
    await _generate(client, user, c["id"])
    await client.post(f"/api/courses/{c['id']}/study-plan", headers=user["headers"], json={
        "start_date": "2030-01-07", "deadline": "2030-02-28"})
    same = (await _generate(client, user, c["id"], confirm=True)).json()
    assert same["plan_needs_recalculation"] is False
    harder = (await _generate(client, user, c["id"], confirm=True, level="advanced")).json()
    assert harder["plan_needs_recalculation"] is True


async def test_position_match_with_a_different_video_resets_completion(client, register, course):
    """FR-1.9: completion carries over only when the video URL matches. A general-subject
    lesson is matched by position; if you gave it your own video, its completion resets."""
    user = await register()
    c = await course(user, title="Kitchen basics", subject="Cooking")
    first = _lessons((await _generate(client, user, c["id"])).json()["course"])[0]
    url = f"/api/lessons/{first['id']}"
    await client.patch(url, json={"status": "completed"}, headers=user["headers"])
    await client.patch(url, json={"video_url": "https://example.com/knife-skills",
                                  "locked": False}, headers=user["headers"])
    again = (await _generate(client, user, c["id"], confirm=True)).json()
    lesson = _lessons(again["course"])[0]
    assert lesson["id"] == first["id"] and lesson["video_url"] is None   # same lesson, refreshed
    assert lesson["status"] == "not-started"                           # completion reset
    assert again["summary"]["completion_kept"] == 8


async def test_module_regeneration_leaves_moved_lessons_where_they_are(client, register, course):
    user = await register()
    c = await course(user)
    modules = (await _generate(client, user, c["id"])).json()["course"]["modules"]
    moved = modules[0]["lessons"][2]
    response = await client.patch(f"/api/lessons/{moved['id']}", headers=user["headers"], json={
        "module_id": modules[1]["id"], "remove_broken_prerequisites": True})
    assert response.status_code == 200 and response.json()["locked"] is False  # moves don't lock
    response = (await client.post(f"/api/modules/{modules[0]['id']}/regenerate",
                                  headers=user["headers"])).json()
    assert [x["title"] for x in response["module"]["lessons"]] == [
        "Meet JavaScript", "Variables & data types"]
    detail = await _detail(client, user, c["id"])
    assert moved["id"] in [x["id"] for x in detail["modules"][1]["lessons"]]
