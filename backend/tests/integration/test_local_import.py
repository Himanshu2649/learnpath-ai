"""POST /api/me/import-local-data: optional, one-time, all-or-nothing."""

import copy
import json
from pathlib import Path

from sqlalchemy import func, select

from app.models import Course

EXPORT = json.loads((Path(__file__).parent.parent / "fixtures" / "local_export.json").read_text())
URL = "/api/me/import-local-data"


async def test_import_moves_browser_data_into_the_account(client, register):
    user = await register(name="Before Import")
    preview = await client.post(URL, json={"data": EXPORT, "dry_run": True},
                                headers=user["headers"])
    assert preview.status_code == 200, preview.text
    assert preview.json()["dry_run"] is True and preview.json()["course_ids"] == []
    assert (await client.get("/api/courses", headers=user["headers"])).json() == []

    response = await client.post(URL, json={"data": EXPORT}, headers=user["headers"])
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["imported"] == preview.json()["imported"] and len(body["course_ids"]) == 3

    courses = (await client.get("/api/courses", headers=user["headers"])).json()
    assert {c["title"]: c["color"] for c in courses} == {
        "JavaScript Essentials": "sage", "The Art of UI Design": "lavender",
        "Python, from the Ground Up": "peach"}
    js_id = body["course_ids"][0]
    detail = (await client.get(f"/api/courses/{js_id}", headers=user["headers"])).json()
    lessons = [x for m in detail["modules"] for x in m["lessons"]]
    raw = [x for m in EXPORT["courses"][0]["modules"] for x in m["lessons"]]
    assert [(x["title"], x["status"]) for x in lessons] == [(x["title"], x["status"])
                                                           for x in raw]
    assert lessons[1]["prerequisite_ids"] == [lessons[0]["id"]]
    notes = (await client.get(f"/api/lessons/{lessons[0]['id']}/notes",
                              headers=user["headers"])).json()
    assert notes["summary"].startswith("Variables give a name")

    profile = (await client.get("/api/me/profile", headers=user["headers"])).json()
    assert (profile["name"], profile["daily_goal_minutes"]) == ("Alex", 30)
    assert profile["availability"]["sat"] == 45 and profile["availability"]["sun"] == 0
    sessions = (await client.get("/api/study-sessions", headers=user["headers"])).json()
    assert sorted(s["minutes"] for s in sessions) == [18, 25, 35, 42]
    summary = (await client.get(f"/api/progress/summary?course_id={js_id}",
                                headers=user["headers"])).json()
    assert summary["lessons"]["completed"] == 5
    performance = (await client.get(f"/api/courses/{js_id}/topic-performance",
                                    headers=user["headers"])).json()
    assert {t["topic"] for t in performance["topics"]} >= {"Variables", "DOM"}
    # Imported data is ordinary data: a combined plan over the imported courses works.
    plan = await client.post("/api/study-plans", headers=user["headers"], json={
        "start_date": EXPORT["planner"]["startDate"], "deadline": "2099-12-31"})
    assert plan.status_code == 200 and plan.json()["course_ids"] == body["course_ids"]


async def test_import_is_one_time(client, register):
    user = await register()
    assert (await client.post(URL, json={"data": EXPORT}, headers=user["headers"])
            ).status_code == 200
    again = await client.post(URL, json={"data": EXPORT}, headers=user["headers"])
    assert again.status_code == 409 and again.json()["error"]["code"] == "already_imported"
    dry = await client.post(URL, json={"data": EXPORT, "dry_run": True},
                            headers=user["headers"])
    assert dry.status_code == 409
    other = await register()                                   # per learner, not global
    assert (await client.post(URL, json={"data": EXPORT}, headers=other["headers"])
            ).status_code == 200


async def test_invalid_export_is_rejected_and_nothing_is_saved(client, register):
    user = await register()
    bad = copy.deepcopy(EXPORT)
    bad["version"] = 2
    response = await client.post(URL, json={"data": bad}, headers=user["headers"])
    assert response.status_code == 422
    assert response.json()["error"]["details"][0]["loc"] == ["body", "data", "version"]
    assert (await client.get("/api/courses", headers=user["headers"])).json() == []
    assert (await client.post(URL, json={"data": EXPORT}, headers=user["headers"])
            ).status_code == 200                               # a failed try doesn't count


async def test_failure_midway_rolls_everything_back(client, register, session, monkeypatch):
    from app.api.routes import local_import

    def broken(*args, **kwargs):
        raise RuntimeError("disk on fire")

    monkeypatch.setattr(local_import, "score_quiz", broken)    # fails after courses were added
    user = await register()
    response = await client.post(URL, json={"data": EXPORT}, headers=user["headers"])
    assert response.status_code == 500
    assert await session.scalar(select(func.count(Course.id))) == 0
    monkeypatch.undo()
    assert (await client.post(URL, json={"data": EXPORT}, headers=user["headers"])
            ).status_code == 200


async def test_import_requires_auth_and_drops_unsafe_links(client, register):
    assert (await client.post(URL, json={"data": EXPORT})).status_code == 401
    user = await register()
    data = copy.deepcopy(EXPORT)
    data["courses"][0]["modules"][0]["lessons"][0]["video"] = "javascript:alert(1)"
    body = (await client.post(URL, json={"data": data}, headers=user["headers"])).json()
    detail = (await client.get(f"/api/courses/{body['course_ids'][0]}",
                               headers=user["headers"])).json()
    assert detail["modules"][0]["lessons"][0]["video_url"] is None


async def test_import_can_keep_the_accounts_own_settings(client, register):
    """Phase 10H: `import_settings: false` imports the learning data but keeps the profile."""
    user = await register(name="Server Name")
    before = (await client.get("/api/me/profile", headers=user["headers"])).json()
    response = await client.post(URL, json={"data": EXPORT, "import_settings": False},
                                 headers=user["headers"])
    assert response.status_code == 200, response.text
    assert response.json()["settings_updated"] is False and len(response.json()["course_ids"]) == 3
    after = (await client.get("/api/me/profile", headers=user["headers"])).json()
    assert after == before                                     # name, goal, availability …


async def test_import_never_changes_or_removes_existing_account_data(client, register):
    user = await register()
    mine = (await client.post("/api/courses", headers=user["headers"], json={
        "title": "Already on the server", "description": "mine"})).json()
    logged = (await client.post("/api/study-sessions", headers=user["headers"], json={
        "date": "2026-01-05", "minutes": 20, "source": "manual",
        "submission_key": "00000000-0000-4000-8000-000000000001"})).json()
    body = (await client.post(URL, json={"data": EXPORT}, headers=user["headers"])).json()
    courses = (await client.get("/api/courses", headers=user["headers"])).json()
    assert {c["id"] for c in courses} == {mine["id"], *body["course_ids"]}
    detail = (await client.get(f"/api/courses/{mine['id']}", headers=user["headers"])).json()
    assert (detail["title"], detail["description"]) == ("Already on the server", "mine")
    sessions = (await client.get("/api/study-sessions", headers=user["headers"])).json()
    assert logged["id"] in {s["id"] for s in sessions} and len(sessions) == 5


async def test_simultaneous_imports_save_exactly_once(client, register, session):
    import asyncio

    user = await register()
    responses = await asyncio.gather(*[client.post(URL, json={"data": EXPORT},
                                                   headers=user["headers"]) for _ in range(2)])
    assert sorted(r.status_code for r in responses) == [200, 409]
    assert await session.scalar(select(func.count(Course.id))) == 3
