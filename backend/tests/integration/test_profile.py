from datetime import date, timedelta

import pytest

VALID = {
    "goal": "Build interactive websites",
    "level": "intermediate",
    "known_topics": ["HTML", "css", "CSS", "  "],
    "weekly_minutes": 300,
    "availability": {"mon": 60, "tue": 60, "wed": 0, "thu": 60, "fri": 60, "sat": 90, "sun": 0},
    "target_date": None,
    "daily_goal_minutes": 45,
    "show_practice_tasks": False,
}


async def test_get_profile_returns_prd_defaults(client, register):
    user = await register()
    response = await client.get("/api/me/profile", headers=user["headers"])
    assert response.status_code == 200
    data = response.json()
    assert data["daily_goal_minutes"] == 30 and data["level"] == "beginner"
    assert data["availability"]["mon"] == 60 and data["availability"]["sun"] == 0
    assert data["timezone"] == "UTC"


async def test_put_profile_saves_and_persists(client, register):
    user = await register()
    body = {**VALID, "known_topics": ["HTML", "css", "CSS"], "timezone": "Asia/Kolkata"}
    response = await client.put("/api/me/profile", json=body, headers=user["headers"])
    assert response.status_code == 200, response.text
    again = (await client.get("/api/me/profile", headers=user["headers"])).json()
    assert again["known_topics"] == ["HTML", "css"]   # case-insensitive de-duplication
    assert again["daily_goal_minutes"] == 45 and again["level"] == "intermediate"
    assert again["show_practice_tasks"] is False and again["timezone"] == "Asia/Kolkata"


@pytest.mark.parametrize("patch", [
    {"daily_goal_minutes": 9},                     # F3 range 10–240
    {"daily_goal_minutes": 241},
    {"level": "expert"},
    {"availability": {**VALID["availability"], "mon": 1441}},
    {"availability": {"mon": 60}},                 # every weekday required
    {"timezone": "Not/AZone"},
    {"known_topics": ["x"] * 51},
    {"is_admin": True},                            # unknown fields rejected
])
async def test_put_profile_validation(client, register, patch):
    user = await register()
    body = {**VALID, "known_topics": ["HTML"], **patch}
    response = await client.put("/api/me/profile", json=body, headers=user["headers"])
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


async def test_put_profile_requires_every_field(client, register):
    user = await register()
    body = {k: v for k, v in VALID.items() if k != "daily_goal_minutes"}
    response = await client.put("/api/me/profile", json=body, headers=user["headers"])
    assert response.status_code == 422


async def test_new_target_date_cannot_be_in_the_past_but_unchanged_one_can(client, register):
    user = await register()
    past = (date.today() - timedelta(days=3)).isoformat()
    future = (date.today() + timedelta(days=30)).isoformat()
    body = {**VALID, "known_topics": []}
    bad = await client.put("/api/me/profile", json={**body, "target_date": past},
                           headers=user["headers"])
    assert bad.status_code == 422
    assert bad.json()["error"]["details"][0]["type"] == "date_in_past"
    ok = await client.put("/api/me/profile", json={**body, "target_date": future},
                          headers=user["headers"])
    assert ok.status_code == 200


async def test_profile_requires_auth_and_is_per_user(client, register):
    assert (await client.get("/api/me/profile")).status_code == 401
    a, b = await register(), await register()
    await client.put("/api/me/profile", json={**VALID, "known_topics": [], "goal": "A's goal"},
                     headers=a["headers"])
    assert (await client.get("/api/me/profile", headers=b["headers"])).json()["goal"] == ""


async def test_display_name_can_be_changed_through_the_profile(client, register):
    """Phase 9: the Settings screen's name field. Omitting `name` keeps the current one."""
    user = await register(name="Old Name")
    base = {**VALID, "known_topics": []}
    renamed = await client.put("/api/me/profile", json={**base, "name": "  Asha Rao  "},
                               headers=user["headers"])
    assert renamed.status_code == 200 and renamed.json()["name"] == "Asha Rao"
    kept = await client.put("/api/me/profile", json=base, headers=user["headers"])
    assert kept.json()["name"] == "Asha Rao"
    login = await client.post("/api/auth/login", json={"email": user["user"]["email"],
                                                       "password": "correct-horse-battery"})
    assert login.json()["user"]["name"] == "Asha Rao"
    for bad in ("", "   ", "x" * 121):
        response = await client.put("/api/me/profile", json={**base, "name": bad},
                                    headers=user["headers"])
        assert response.status_code == 422, bad
