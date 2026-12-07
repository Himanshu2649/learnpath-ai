"""Tutor sharing, Option B: invite codes and memberships (docs/tutor-sharing.md)."""

import re

from app.core.rate_limit import limiter
from app.services.invite_codes import ALPHABET, normalize

CODE = re.compile(rf"^[{ALPHABET}]{{4}}-[{ALPHABET}]{{4}}-[{ALPHABET}]{{4}}$")


async def _shared(client, tutor, **extra):
    return (await client.post("/api/courses", headers=tutor["headers"], json={
        "title": "Tutor course", "is_shared": True, **extra})).json()


async def _sharing(client, user, course_id):
    return await client.get(f"/api/courses/{course_id}/sharing", headers=user["headers"])


async def _join(client, user, code):
    return await client.post("/api/courses/join", headers=user["headers"], json={"code": code})


async def test_sharing_gives_a_code_and_joining_with_it_gives_read_access(client, register):
    tutor, learner, other = await register(role="tutor"), await register(), await register()
    course = await _shared(client, tutor)
    sharing = (await _sharing(client, tutor, course["id"])).json()
    assert sharing["is_shared"] and CODE.match(sharing["invite_code"])
    assert sharing["member_count"] == 0
    url = f"/api/courses/{course['id']}"
    assert (await client.get(url, headers=learner["headers"])).status_code == 404

    typed = sharing["invite_code"].lower().replace("-", " ")         # forgiving input
    joined = await _join(client, learner, typed)
    assert joined.status_code == 200
    assert joined.json() == {"course_id": course["id"], "title": "Tutor course",
                             "already_member": False}
    assert (await client.get(url, headers=learner["headers"])).json()["access"] == "shared"
    assert (await client.get(url, headers=other["headers"])).status_code == 404
    again = await _join(client, learner, sharing["invite_code"])
    assert again.json()["already_member"] is True
    assert (await _sharing(client, tutor, course["id"])).json()["member_count"] == 1


async def test_only_the_owner_sees_the_code_and_members_are_never_named(client, register):
    tutor, learner, stranger = await register(role="tutor"), await register(), await register()
    course = await _shared(client, tutor)
    code = (await _sharing(client, tutor, course["id"])).json()["invite_code"]
    await _join(client, learner, code)
    assert (await _sharing(client, learner, course["id"])).status_code == 403
    assert (await _sharing(client, stranger, course["id"])).status_code == 404
    detail = (await client.get(f"/api/courses/{course['id']}", headers=learner["headers"])).text
    assert code not in detail and normalize(code) not in detail
    owner_view = (await _sharing(client, tutor, course["id"])).text
    assert learner["user"]["email"] not in owner_view and learner["user"]["name"] not in owner_view


async def test_a_new_code_stops_the_old_one_but_members_stay(client, register):
    tutor, first, second = await register(role="tutor"), await register(), await register()
    course = await _shared(client, tutor)
    old = (await _sharing(client, tutor, course["id"])).json()["invite_code"]
    await _join(client, first, old)
    new = await client.post(f"/api/courses/{course['id']}/sharing/new-code",
                            headers=tutor["headers"])
    assert new.status_code == 200 and new.json()["invite_code"] != old
    late = await _join(client, second, old)
    assert late.status_code == 404 and late.json()["error"]["code"] == "invite_not_found"
    assert (await client.get(f"/api/courses/{course['id']}", headers=first["headers"])
            ).status_code == 200
    assert (await _join(client, second, new.json()["invite_code"])).status_code == 200


async def test_stop_sharing_hides_the_course_and_sharing_again_restores_it_with_a_new_code(
        client, register):
    tutor, learner = await register(role="tutor"), await register()
    course = await _shared(client, tutor)
    url = f"/api/courses/{course['id']}"
    old = (await _sharing(client, tutor, course["id"])).json()["invite_code"]
    await _join(client, learner, old)
    lesson_free = await client.patch(url, headers=tutor["headers"], json={"is_shared": False})
    assert lesson_free.status_code == 200
    off = (await _sharing(client, tutor, course["id"])).json()
    assert off == {"is_shared": False, "invite_code": None, "member_count": 1}
    assert (await client.get(url, headers=learner["headers"])).status_code == 404
    assert (await _join(client, learner, old)).status_code == 404
    assert (await client.post(f"{url}/sharing/new-code", headers=tutor["headers"])
            ).json()["error"]["code"] == "not_shared"

    await client.patch(url, headers=tutor["headers"], json={"is_shared": True})
    back = (await _sharing(client, tutor, course["id"])).json()
    assert back["invite_code"] not in (None, old)
    assert (await client.get(url, headers=learner["headers"])).status_code == 200


async def test_leaving_keeps_progress_and_rejoining_brings_it_back(client, register, build):
    tutor, learner = await register(role="tutor"), await register()
    ids = await build(tutor, {"M": ["A", "B"]}, is_shared=True)
    code = (await _sharing(client, tutor, ids["course"])).json()["invite_code"]
    await _join(client, learner, code)
    await client.patch(f"/api/lessons/{ids['A']}", headers=learner["headers"],
                       json={"status": "completed"})
    leave = f"/api/courses/{ids['course']}/membership"
    assert (await client.delete(leave, headers=learner["headers"])).status_code == 204
    assert (await client.delete(leave, headers=learner["headers"])
            ).json()["error"]["code"] == "not_a_member"
    assert (await client.get("/api/courses", headers=learner["headers"])).json() == []
    owner_leave = await client.delete(leave, headers=tutor["headers"])
    assert owner_leave.status_code == 409
    assert owner_leave.json()["error"]["code"] == "owner_cannot_leave"

    await _join(client, learner, code)
    detail = (await client.get(f"/api/courses/{ids['course']}", headers=learner["headers"])
              ).json()
    assert detail["modules"][0]["lessons"][0]["status"] == "completed"


async def test_learners_cannot_share_and_private_courses_have_no_code(client, register):
    learner, tutor = await register(), await register(role="tutor")
    refused = await client.post("/api/courses", headers=learner["headers"],
                                json={"title": "Mine", "is_shared": True})
    assert refused.status_code == 403
    private = (await client.post("/api/courses", headers=tutor["headers"],
                                 json={"title": "Draft"})).json()
    assert (await _sharing(client, tutor, private["id"])).json()["invite_code"] is None


async def test_guessing_codes_is_rate_limited(client, register, monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "join_max_per_user", 3)
    limiter.reset()
    learner = await register()
    for _ in range(3):
        assert (await _join(client, learner, "AAAA-BBBB-CCCC")).status_code == 404
    limited = await _join(client, learner, "AAAA-BBBB-CCCC")
    assert limited.status_code == 429
    assert limited.json()["error"]["details"]["retry_after_seconds"] > 0
    limiter.reset()
