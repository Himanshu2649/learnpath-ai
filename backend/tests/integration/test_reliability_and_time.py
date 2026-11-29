"""External-service safety nets and the learner's local date (FR-3.5)."""

import socket
from datetime import UTC, datetime

import pytest

from app.core import time as app_time


def test_the_suite_cannot_reach_the_internet():
    with pytest.raises(RuntimeError, match="must not use the network"):
        socket.create_connection(("api.groq.com", 443), timeout=1)
    with pytest.raises(RuntimeError, match="must not use the network"):
        socket.create_connection(("8.8.8.8", 53), timeout=1)


async def test_mock_mode_is_deterministic(client, register):
    """Same input, mock mode → identical content every time (no randomness, no network)."""
    results = []
    for _ in range(2):
        user = await register()
        course = (await client.post("/api/courses", headers=user["headers"], json={
            "title": "JavaScript Foundations", "subject": "Web development"})).json()
        path = (await client.post(f"/api/courses/{course['id']}/generate-path", json={},
                                  headers=user["headers"])).json()
        lesson = path["course"]["modules"][0]["lessons"][0]
        notes = (await client.post(f"/api/lessons/{lesson['id']}/generate-notes", json={},
                                   headers=user["headers"])).json()
        quiz = (await client.post(f"/api/courses/{course['id']}/adaptive-quiz", json={},
                                  headers=user["headers"])).json()
        results.append(([x["title"] for m in path["course"]["modules"] for x in m["lessons"]],
                        notes["summary"], [q["prompt"] for q in quiz["questions"]]))
    assert results[0] == results[1]


@pytest.fixture
def frozen_clock(monkeypatch):
    """05:00 UTC on 30 Nov 2026 = 19:00 on 29 Nov in Honolulu (UTC−10)."""
    instant = datetime(2026, 11, 30, 5, 0, tzinfo=UTC)
    monkeypatch.setattr(app_time, "now_utc", lambda: instant)
    return instant


async def test_today_follows_the_learners_time_zone(client, register, build, frozen_clock):
    honolulu = await register(timezone="Pacific/Honolulu")
    utc = await register()
    ids = await build(honolulu, {"M": ["A"]})
    await client.patch(f"/api/lessons/{ids['A']}", json={"status": "completed"},
                       headers=honolulu["headers"])
    ok = await client.post("/api/study-sessions", headers=honolulu["headers"], json={
        "date": "2026-11-29", "minutes": 15, "source": "timer", "lesson_id": ids["A"]})
    assert ok.status_code == 201
    future = await client.post("/api/study-sessions", headers=honolulu["headers"], json={
        "date": "2026-11-30", "minutes": 15, "source": "manual"})
    assert future.json()["error"]["details"][0]["type"] == "date_in_future"
    assert (await client.post("/api/study-sessions", headers=utc["headers"], json={
        "date": "2026-11-30", "minutes": 15, "source": "manual"})).status_code == 201

    summary = (await client.get("/api/progress/summary", headers=honolulu["headers"])).json()
    assert summary["today"] == "2026-11-29"
    assert summary["streak"] == {**summary["streak"], "current": 1, "today_active": True}
    assert summary["study_minutes"]["today"] == 15
    activity = (await client.get("/api/progress/activity?days=1",
                                 headers=honolulu["headers"])).json()
    assert activity["days"] == [{"date": "2026-11-29", "minutes": 15, "active": True}]
    assert {e["local_date"] for e in activity["recent"]} == {"2026-11-29"}
