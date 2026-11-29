"""Phase 9: individual YouTube video imports and manual Vimeo support (YouTube faked)."""

import pytest

YT = "https://www.youtube.com/watch?v="


@pytest.fixture
def course(client):
    async def _make(user):
        return (await client.post("/api/courses", headers=user["headers"], json={
            "title": "My video course", "subject": "Python"})).json()["id"]

    return _make


async def _import(client, user, course_id, videos, **extra):
    return await client.post(f"/api/courses/{course_id}/import-videos",
                             json={"videos": videos, **extra}, headers=user["headers"])


async def _lessons(client, user, course_id):
    detail = (await client.get(f"/api/courses/{course_id}", headers=user["headers"])).json()
    return [x for m in detail["modules"] for x in m["lessons"]]


async def test_youtube_and_vimeo_videos_become_lessons_in_order(client, register, course,
                                                               videos):
    user = await register()
    course_id = await course(user)
    videos["aaaaaaaaaa1"] = {"title": "Intro to Python", "duration": 600}
    videos["aaaaaaaaaa2"] = {"title": "Ignored title", "duration": 1200}
    started = await _import(client, user, course_id, [
        {"url": "https://youtu.be/aaaaaaaaaa1?si=share"},
        {"url": YT + "aaaaaaaaaa2&list=PLsomething", "title": "My own title"},
        {"url": "https://player.vimeo.com/video/123456789", "title": "Vimeo lesson",
         "minutes": 15},
        {"url": YT + "aaaaaaaaaa3", "title": "Unreadable but titled"}])       # no metadata
    assert started.status_code == 202, started.text
    task = (await client.get(started.json()["status_url"], headers=user["headers"])).json()
    assert (task["kind"], task["state"]) == ("import_videos", "succeeded"), task
    assert task["result"]["imported"] == 4 and task["result"]["skipped"] == []
    lessons = await _lessons(client, user, course_id)
    assert [(x["title"], x["video_url"], x["video_minutes"]) for x in lessons] == [
        ("Intro to Python", YT + "aaaaaaaaaa1", 10.0),
        ("My own title", YT + "aaaaaaaaaa2", 20.0),
        ("Vimeo lesson", "https://vimeo.com/123456789", 15.0),
        ("Unreadable but titled", YT + "aaaaaaaaaa3", None)]   # FR-1.3 unknown length
    assert lessons[3]["duration_minutes"] > 0
    # Only YouTube videos missing a title or length were looked up; Vimeo never is.
    assert videos["__calls__"] == [["aaaaaaaaaa1", "aaaaaaaaaa2", "aaaaaaaaaa3"]]


async def test_untitled_unreadable_video_is_skipped_and_all_skipped_fails(client, register,
                                                                         course, videos):
    user = await register()
    course_id = await course(user)
    videos["bbbbbbbbbb1"] = {"title": "Works", "duration": 300}
    videos["bbbbbbbbbb2"] = "private"
    task = (await client.get((await _import(client, user, course_id, [
        {"url": YT + "bbbbbbbbbb1"}, {"url": YT + "bbbbbbbbbb2"}])).json()["status_url"],
        headers=user["headers"])).json()
    assert task["state"] == "succeeded"
    assert [(s["position"], s["reason"]) for s in task["result"]["skipped"]] == [(2, "private")]
    failed = (await client.get((await _import(client, user, course_id, [
        {"url": YT + "bbbbbbbbbb2"}], confirm=True)).json()["status_url"],
        headers=user["headers"])).json()
    assert (failed["state"], failed["result"]["error_code"]) == ("failed", "no_available_videos")


async def test_reimport_keeps_completion_matched_by_video_url(client, register, course,
                                                              videos):
    user = await register()
    course_id = await course(user)
    one = [{"url": YT + "ccccccccc01", "title": "One", "minutes": 10},
           {"url": YT + "ccccccccc02", "title": "Two", "minutes": 10}]
    await _import(client, user, course_id, one)
    first = (await _lessons(client, user, course_id))[0]
    await client.patch(f"/api/lessons/{first['id']}", json={"status": "completed"},
                       headers=user["headers"])
    unconfirmed = await _import(client, user, course_id, one)
    assert unconfirmed.json()["error"]["code"] == "confirmation_required"
    await _import(client, user, course_id, [one[1], {**one[0], "url": "https://www.youtube.com/"
                                                     "embed/ccccccccc01"}], confirm=True)
    again = await _lessons(client, user, course_id)
    assert [(x["title"], x["status"]) for x in again] == [("Two", "not-started"),
                                                          ("One", "completed")]


@pytest.mark.parametrize("videos_body, kind", [
    ([{"url": "http://www.youtube.com/watch?v=aaaaaaaaaa1"}], "invalid_video_url"),
    ([{"url": "https://example.com/video.mp4"}], "invalid_video_url"),
    ([{"url": "https://www.youtube.com/watch?v=short"}], "invalid_video_url"),
    ([{"url": "https://vimeo.com/channels/staffpicks"}], "invalid_video_url"),
    ([{"url": "https://vimeo.com/123456789"}], "title_required"),
    ([{"url": YT + "aaaaaaaaaa1"}, {"url": "https://youtu.be/aaaaaaaaaa1"}], "duplicate_video"),
])
async def test_video_links_are_validated(client, register, course, videos_body, kind):
    user = await register()
    response = await _import(client, user, await course(user), videos_body)
    assert response.status_code == 422
    assert response.json()["error"]["details"][0]["type"] == kind


async def test_video_import_limits_and_permissions(client, register, course):
    owner, other = await register(), await register()
    course_id = await course(owner)
    too_many = [{"url": YT + f"dddddddd{i:03d}"} for i in range(51)]
    assert (await _import(client, owner, course_id, too_many)).status_code == 422
    assert (await _import(client, owner, course_id, [])).status_code == 422
    stranger = await _import(client, other, course_id, [{"url": YT + "aaaaaaaaaa1"}])
    assert stranger.status_code == 404


async def test_manual_vimeo_lesson(client, register, course):
    """Vimeo lessons can also be added by hand: any https link is accepted, with the length
    you type (FR-1.3 estimate without it)."""
    user = await register()
    course_id = await course(user)
    module = (await client.post(f"/api/courses/{course_id}/modules", json={"title": "Mine"},
                                headers=user["headers"])).json()
    lesson = (await client.post(f"/api/courses/{course_id}/lessons", headers=user["headers"],
                                json={"module_id": module["id"], "title": "On Vimeo",
                                      "video_url": "https://vimeo.com/76979871",
                                      "video_minutes": 12})).json()
    assert (lesson["video_url"], lesson["video_minutes"]) == ("https://vimeo.com/76979871", 12)
