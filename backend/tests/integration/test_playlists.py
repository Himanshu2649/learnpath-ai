"""Playlist import: endpoint + background worker + task polling, with YouTube faked."""

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from app.ai.client import AIError
from app.core.time import now_utc
from app.models import BackgroundTask, Playlist

LIST = "PLtestplaylist0001"
URL = f"https://www.youtube.com/playlist?list={LIST}"


def entries(n, duration=600):
    return [{"id": f"vid{i:08d}", "title": f"Lesson {i + 1}", "duration": duration}
            for i in range(n)]


@pytest.fixture
def course(client):
    async def _make(user, **extra):
        return (await client.post("/api/courses", headers=user["headers"], json={
            "title": "Python from a playlist", "subject": "Python", **extra})).json()["id"]

    return _make


async def _import(client, user, course_id, **body):
    return await client.post(f"/api/courses/{course_id}/import-playlist",
                             json={"url": URL, **body}, headers=user["headers"])


async def _task(client, user, task_id):
    return (await client.get(f"/api/tasks/{task_id}", headers=user["headers"])).json()


async def _lessons(client, user, course_id):
    detail = (await client.get(f"/api/courses/{course_id}", headers=user["headers"])).json()
    return detail, [x for m in detail["modules"] for x in m["lessons"]]


async def test_import_runs_in_background_and_builds_the_path(client, register, course,
                                                             playlists):
    user = await register()
    course_id = await course(user)
    playlists[LIST] = ("Python Tutorials", [
        *entries(9), {"id": "privatevid1", "title": "[Private video]", "duration": None},
        {"id": "deletedvid1", "title": "[Deleted video]", "duration": None},
        {"id": "nolength001", "title": "Bonus", "duration": None}])
    started = await _import(client, user, course_id)
    assert started.status_code == 202, started.text
    body = started.json()
    assert body["status_url"] == f"/api/tasks/{body['task_id']}"

    task = await _task(client, user, body["task_id"])
    assert (task["kind"], task["state"], task["error"]) == ("import_playlist", "succeeded", None)
    result = task["result"]
    assert (result["title"], result["imported"], result["modules"]) == ("Python Tutorials", 10, 2)
    assert [(s["position"], s["reason"]) for s in result["skipped"]] == [(10, "private"),
                                                                       (11, "deleted")]
    assert (result["source"], result["fallback_reason"]) == ("rule", None)   # mock mode

    detail, lessons = await _lessons(client, user, course_id)
    assert [m["title"] for m in detail["modules"]] == ["Part 1", "Part 2"]
    assert [len(m["lessons"]) for m in detail["modules"]] == [5, 5]
    first = lessons[0]
    assert first["video_url"] == "https://www.youtube.com/watch?v=vid00000000"
    assert (first["video_minutes"], first["duration_minutes"]) == (10.0, 20.0)   # 10 × 1.5 + 5
    assert lessons[-1]["title"] == "Bonus" and lessons[-1]["duration_unknown"] is True
    assert lessons[1]["prerequisite_ids"] == [first["id"]] and not first["sample"]
    assert first["topics"] == ["Python Tutorials"]


async def test_reimport_keeps_completion_and_locks(client, register, course, playlists):
    user = await register()
    course_id = await course(user)
    playlists[LIST] = ("P", entries(4))
    await _import(client, user, course_id)
    _, lessons = await _lessons(client, user, course_id)
    await client.patch(f"/api/lessons/{lessons[0]['id']}", json={"status": "completed"},
                       headers=user["headers"])
    await client.patch(f"/api/lessons/{lessons[1]['id']}", json={"title": "My title"},
                       headers=user["headers"])                                   # locks it
    playlists[LIST] = ("P", entries(6))                                           # 2 new videos
    assert (await _import(client, user, course_id)).json()["error"]["code"] == \
        "confirmation_required"
    task = await _task(client, user, (await _import(client, user, course_id,
                                                    confirm=True)).json()["task_id"])
    assert task["state"] == "succeeded" and task["result"]["summary"]["created"] == 2
    _, again = await _lessons(client, user, course_id)
    assert again[0]["id"] == lessons[0]["id"] and again[0]["status"] == "completed"
    assert again[1]["title"] == "My title" and again[1]["locked"] is True
    assert len(again) == 6


@pytest.mark.parametrize("url", ["https://vimeo.com/showcase/123",
                                 "https://www.youtube.com/watch?v=YYXdXT2l-Gg",
                                 f"http://www.youtube.com/playlist?list={LIST}",
                                 "https://www.youtube.com/playlist?list=RDmixmixmixmix"])
async def test_invalid_playlist_urls(client, register, course, url):
    user = await register()
    course_id = await course(user)
    response = await client.post(f"/api/courses/{course_id}/import-playlist", json={"url": url},
                                 headers=user["headers"])
    assert response.status_code == 422
    assert response.json()["error"]["details"][0]["type"] == "invalid_playlist_url"


async def test_duplicate_import_is_blocked_while_one_runs(client, register, course, session):
    user = await register()
    course_id = await course(user)
    task = BackgroundTask(user_id=uuid.UUID(user["user"]["id"]), kind="import_playlist",
                          state="running")
    session.add(task)
    await session.flush()
    session.add(Playlist(course_id=uuid.UUID(course_id), source_url=URL,
                         import_status="processing", task_id=task.id))
    await session.commit()
    response = await _import(client, user, course_id)
    assert response.status_code == 409
    assert response.json()["error"] == {**response.json()["error"], "code": "import_in_progress",
                                        "details": {"task_id": str(task.id)}}


async def test_a_stale_running_import_no_longer_blocks(client, register, course, session,
                                                       playlists):
    user = await register()
    course_id = await course(user)
    session.add(Playlist(course_id=uuid.UUID(course_id), source_url=URL,
                         import_status="processing"))
    await session.commit()
    await session.execute(update(Playlist).values(updated_at=now_utc() - timedelta(hours=2)))
    await session.commit()
    playlists[LIST] = ("P", entries(2))
    started = await _import(client, user, course_id)
    assert started.status_code == 202
    assert (await _task(client, user, started.json()["task_id"]))["state"] == "succeeded"


async def test_database_allows_one_active_import_per_course(register, course, session):
    user = await register()
    course_id = uuid.UUID(await course(user))
    session.add(Playlist(course_id=course_id, source_url=URL, import_status="pending"))
    await session.commit()
    session.add(Playlist(course_id=course_id, source_url=URL, import_status="processing"))
    with pytest.raises(IntegrityError):
        await session.commit()
    await session.rollback()
    session.add(Playlist(course_id=course_id, source_url=URL, import_status="completed"))
    await session.commit()                     # finished imports don't count


@pytest.mark.parametrize("fetched, code", [
    (Exception("ERROR: The playlist does not exist."), "playlist_unavailable"),
    (Exception("ERROR: This playlist is private"), "playlist_unavailable"),
    (Exception("Connection reset"), "fetch_failed"),
    (("Empty", [{"id": "privatevid1", "title": "[Private video]"}]), "no_available_videos"),
])
async def test_failed_imports_are_reported(client, register, course, playlists, session,
                                           fetched, code):
    user = await register()
    course_id = await course(user)
    playlists[LIST] = fetched
    task = await _task(client, user, (await _import(client, user, course_id)).json()["task_id"])
    assert (task["state"], task["result"]["error_code"]) == ("failed", code)
    assert task["error"] and task["finished_at"]
    playlist = await session.scalar(select(Playlist).execution_options(populate_existing=True))
    assert playlist.import_status == "failed"
    _, lessons = await _lessons(client, user, course_id)
    assert lessons == []                                         # nothing half-imported


async def test_slow_youtube_times_out(client, register, course, monkeypatch):
    import time

    from app.core.config import get_settings
    from app.services import playlist_service

    monkeypatch.setattr(playlist_service, "fetch_playlist_entries",
                        lambda *args: time.sleep(0.6) or ("P", entries(2)))
    monkeypatch.setattr(get_settings(), "playlist_timeout_seconds", 0.05)
    user = await register()
    course_id = await course(user)
    task = await _task(client, user, (await _import(client, user, course_id)).json()["task_id"])
    assert task["result"]["error_code"] == "timeout"


async def test_max_videos_is_respected(client, register, course, playlists, monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "playlist_max_videos", 3)
    user = await register()
    course_id = await course(user)
    playlists[LIST] = ("P", entries(10))
    task = await _task(client, user, (await _import(client, user, course_id)).json()["task_id"])
    assert task["result"]["imported"] == 3


async def test_ai_groups_the_videos(client, register, course, playlists, fake_ai):
    user = await register()
    course_id = await course(user)
    playlists[LIST] = ("P", entries(5))
    fake_ai.responses["playlist_path"] = {
        "modules": [{"title": "Setting up", "topics": ["Setup"], "size": 2},
                    {"title": "First programs", "topics": ["Basics"], "size": 3}],
        "prerequisites": ["A computer"]}
    task = await _task(client, user, (await _import(client, user, course_id)).json()["task_id"])
    assert (task["result"]["source"], task["result"]["modules"]) == ("ai", 2)
    detail, lessons = await _lessons(client, user, course_id)
    assert [m["title"] for m in detail["modules"]] == ["Setting up", "First programs"]
    assert detail["prerequisites"] == ["A computer"] and lessons[2]["topics"] == ["Basics"]
    sent = fake_ai.calls[0]["user"]
    assert '"index": 4, "title": "Lesson 5"' in sent


async def test_bad_ai_grouping_falls_back_to_an_even_split(client, register, course, playlists,
                                                           fake_ai):
    user = await register()
    course_id = await course(user)
    playlists[LIST] = ("P", entries(4))
    fake_ai.responses["playlist_path"] = {"modules": [{"title": "All", "topics": ["T"],
                                                       "size": 2}], "prerequisites": []}
    task = await _task(client, user, (await _import(client, user, course_id)).json()["task_id"])
    assert (task["result"]["source"], task["result"]["fallback_reason"]) == ("rule",
                                                                            "rule_violation")
    fake_ai.responses["playlist_path"] = AIError("timeout")
    again = await _task(client, user, (await _import(client, user, course_id,
                                                     confirm=True)).json()["task_id"])
    assert again["result"]["fallback_reason"] == "timeout"


async def test_generate_path_and_regeneration_use_the_imported_videos(client, register, course,
                                                                      playlists):
    user = await register()
    course_id = await course(user)
    playlists[LIST] = ("P", entries(4))
    await _import(client, user, course_id)
    _, before = await _lessons(client, user, course_id)
    data = (await client.post(f"/api/courses/{course_id}/generate-path", headers=user[
        "headers"], json={"confirm": True})).json()
    assert data["template"] == "playlist"
    assert [x["id"] for m in data["course"]["modules"] for x in m["lessons"]] == [
        x["id"] for x in before]                          # same videos, same lessons
    module = data["course"]["modules"][0]
    await client.patch(f"/api/modules/{module['id']}", json={"title": "Renamed",
                                                             "locked": False},
                       headers=user["headers"])
    regenerated = (await client.post(f"/api/modules/{module['id']}/regenerate",
                                     headers=user["headers"])).json()["module"]
    assert regenerated["title"] == "P" and regenerated["lessons"][0]["title"] == "Lesson 1"


async def test_import_access_and_task_privacy(client, register, course, playlists, join):
    owner, stranger, tutor = await register(), await register(), await register(role="tutor")
    course_id = await course(owner)
    assert (await _import(client, stranger, course_id)).status_code == 404
    shared = await course(tutor, is_shared=True)
    assert (await _import(client, owner, shared)).status_code == 404     # not joined
    await join(tutor, shared, owner)
    assert (await _import(client, owner, shared)).status_code == 403     # read-only for members
    playlists[LIST] = ("P", entries(2))
    task_id = (await _import(client, owner, course_id)).json()["task_id"]
    assert (await client.get(f"/api/tasks/{task_id}", headers=stranger["headers"])
            ).status_code == 404
    assert (await client.get(f"/api/tasks/{uuid.uuid4()}", headers=owner["headers"])
            ).status_code == 404


async def test_an_interrupted_task_is_reported_as_failed(client, register, session):
    user = await register()
    task = BackgroundTask(user_id=uuid.UUID(user["user"]["id"]), kind="import_playlist",
                          state="running")
    session.add(task)
    await session.commit()
    await session.execute(update(BackgroundTask).values(created_at=now_utc() - timedelta(hours=1)))
    await session.commit()
    result = await _task(client, user, task.id)
    assert (result["state"], result["error"]) == ("failed", "Interrupted")


async def test_a_second_import_while_one_is_running_is_refused(client, register, course,
                                                              monkeypatch):
    """Keep the first import running (YouTube 'hangs' until released), then try another."""
    import asyncio
    import threading

    from app.services import playlist_service

    release = threading.Event()

    def slow_fetch(list_id, max_videos, timeout):
        release.wait(5)
        return "P", entries(2)

    monkeypatch.setattr(playlist_service, "fetch_playlist_entries", slow_fetch)
    user = await register()
    course_id = await course(user)
    first = asyncio.create_task(_import(client, user, course_id))   # its job now waits
    for _ in range(100):                                             # until it's running
        await asyncio.sleep(0.02)
        second = await _import(client, user, course_id)
        if second.status_code == 409:
            break
    assert second.json()["error"]["code"] == "import_in_progress"
    release.set()
    started = await first
    assert started.status_code == 202
    assert (await _task(client, user, started.json()["task_id"]))["state"] == "succeeded"


# ---------- Phase 10C: path source and import recovery after a refresh ----------

async def test_playlist_paths_record_whether_ai_grouped_them(client, register, course,
                                                             playlists, fake_ai):
    user = await register()
    course_id = await course(user)
    playlists[LIST] = ("P", entries(4))
    fake_ai.responses["playlist_path"] = {
        "modules": [{"title": "Getting started", "topics": ["Setup"], "size": 2},
                    {"title": "Going further", "topics": ["Basics"], "size": 2}],
        "prerequisites": []}
    await _import(client, user, course_id)
    detail = (await client.get(f"/api/courses/{course_id}", headers=user["headers"])).json()
    assert (detail["path_source"], detail["path_fallback_reason"]) == ("playlist_ai", None)
    fake_ai.responses["playlist_path"] = AIError("timeout")
    await _import(client, user, course_id, confirm=True)
    detail = (await client.get(f"/api/courses/{course_id}", headers=user["headers"])).json()
    assert (detail["path_source"], detail["path_fallback_reason"]) == ("playlist", "timeout")


async def test_playlist_without_ai_is_recorded_as_playlist(client, register, course, playlists):
    user = await register()
    course_id = await course(user)
    playlists[LIST] = ("P", entries(3))
    await _import(client, user, course_id)
    detail = (await client.get(f"/api/courses/{course_id}", headers=user["headers"])).json()
    assert (detail["path_source"], detail["path_fallback_reason"]) == ("playlist", None)


async def test_latest_import_lets_a_refreshed_page_find_the_running_import(
        client, register, course, playlists, session):
    user = await register()
    course_id = await course(user)
    detail = (await client.get(f"/api/courses/{course_id}", headers=user["headers"])).json()
    assert detail["latest_import"] is None                         # nothing imported yet
    playlists[LIST] = ("P", entries(3))
    started = (await _import(client, user, course_id)).json()
    # Pretend the page was refreshed while the job was still running.
    await session.execute(update(BackgroundTask).where(BackgroundTask.id == uuid.UUID(
        started["task_id"])).values(state="running", finished_at=None))
    await session.commit()
    latest = (await client.get(f"/api/courses/{course_id}", headers=user["headers"])
              ).json()["latest_import"]
    assert (latest["task_id"], latest["kind"], latest["state"]) == (started["task_id"],
                                                                     "playlist", "running")
    assert latest["links"] == [URL]
    # The running import still blocks a duplicate, with its task ID to watch instead.
    await session.execute(update(Playlist).where(Playlist.course_id == uuid.UUID(course_id))
                          .values(import_status="processing"))
    await session.commit()
    again = await _import(client, user, course_id, confirm=True)
    assert again.status_code == 409
    assert again.json()["error"]["details"]["task_id"] == started["task_id"]


async def test_latest_import_reports_finished_failed_and_interrupted(client, register, course,
                                                                     playlists, session):
    user = await register()
    course_id = await course(user)
    playlists[LIST] = ("P", entries(3))
    done = (await _import(client, user, course_id)).json()
    latest = (await client.get(f"/api/courses/{course_id}", headers=user["headers"])
              ).json()["latest_import"]
    assert (latest["task_id"], latest["state"], latest["error"]) == (done["task_id"],
                                                                     "succeeded", None)
    playlists[LIST] = Exception("ERROR: The playlist does not exist.")
    failed = (await _import(client, user, course_id, confirm=True)).json()
    latest = (await client.get(f"/api/courses/{course_id}", headers=user["headers"])
              ).json()["latest_import"]
    assert (latest["task_id"], latest["state"], latest["error_code"]) == (
        failed["task_id"], "failed", "playlist_unavailable")
    # A job still "running" long after it started was interrupted (e.g. a restart).
    await session.execute(update(BackgroundTask).where(BackgroundTask.id == uuid.UUID(
        failed["task_id"])).values(state="running", created_at=now_utc() - timedelta(hours=2)))
    await session.commit()
    latest = (await client.get(f"/api/courses/{course_id}", headers=user["headers"])
              ).json()["latest_import"]
    assert (latest["state"], latest["error"]) == ("failed", "Interrupted")


async def test_latest_import_of_videos_lists_their_links(client, register, course, videos):
    user = await register()
    course_id = await course(user)
    videos["aaaaaaaaaa1"] = "private"
    await client.post(f"/api/courses/{course_id}/import-videos", headers=user["headers"],
                      json={"videos": [{"url": "https://youtu.be/aaaaaaaaaa1"}]})
    latest = (await client.get(f"/api/courses/{course_id}", headers=user["headers"])
              ).json()["latest_import"]
    assert (latest["kind"], latest["state"]) == ("videos", "failed")
    assert latest["links"] == ["https://www.youtube.com/watch?v=aaaaaaaaaa1"]


async def test_latest_import_is_private_to_the_person_who_started_it(client, register,
                                                                    playlists, join):
    """A tutor's import of a shared course isn't shown to learners (its task is the tutor's)."""
    tutor, learner = await register(role="tutor"), await register()
    shared = (await client.post("/api/courses", headers=tutor["headers"], json={
        "title": "Shared", "subject": "Python", "is_shared": True})).json()["id"]
    await join(tutor, shared, learner)
    playlists[LIST] = ("P", entries(2))
    await _import(client, tutor, shared)
    assert (await client.get(f"/api/courses/{shared}", headers=tutor["headers"])
            ).json()["latest_import"]["state"] == "succeeded"
    assert (await client.get(f"/api/courses/{shared}", headers=learner["headers"])
            ).json()["latest_import"] is None


# ---------- B7: large playlists (compact output, batching, all-or-nothing fallback) ----------

def _names_for_request(user_message):
    """Answer playlist_titles with exactly one name per module in THIS batch."""
    import json
    modules = json.loads(user_message.split("\n", 1)[1])["modules"]
    return {"modules": [{"title": f"Theme {m['index'] + 1} ({len(m['videos'])})",
                         "topics": ["Topic"]} for m in modules]}


async def test_large_playlist_is_split_by_the_server_and_named_by_one_ai_call(
        client, register, course, playlists, fake_ai):
    user = await register()
    course_id = await course(user)
    playlists[LIST] = ("Big", entries(100))
    fake_ai.responses["playlist_titles"] = _names_for_request
    task = await _task(client, user, (await _import(client, user, course_id)).json()["task_id"])
    assert (task["state"], task["result"]["source"]) == ("succeeded", "ai")
    detail, lessons = await _lessons(client, user, course_id)
    assert detail["path_source"] == "playlist_ai" and len(detail["modules"]) == 13
    assert [x["title"] for x in lessons] == [f"Lesson {i + 1}" for i in range(100)]   # order kept
    assert all(2 <= len(m["lessons"]) <= 8 for m in detail["modules"])
    assert [c["task"] for c in fake_ai.calls] == ["playlist_titles"]                  # one call
    assert detail["modules"][0]["title"].startswith("Theme 1 (")


async def test_very_large_playlist_names_modules_in_batches(client, register, course, playlists,
                                                            fake_ai, monkeypatch):
    from app.core.config import get_settings
    monkeypatch.setattr(get_settings(), "playlist_max_videos", 200)
    user = await register()
    course_id = await course(user)
    playlists[LIST] = ("Huge", entries(200))
    fake_ai.responses["playlist_titles"] = _names_for_request
    await _task(client, user, (await _import(client, user, course_id)).json()["task_id"])
    detail, lessons = await _lessons(client, user, course_id)
    assert len(detail["modules"]) == 25 and len(lessons) == 200
    assert [x["title"] for x in lessons] == [f"Lesson {i + 1}" for i in range(200)]
    assert [c["task"] for c in fake_ai.calls] == ["playlist_titles", "playlist_titles"]  # 15 + 10


@pytest.mark.parametrize("answer, reason", [
    ({"modules": [{"title": "Only one", "topics": ["T"]}]}, "rule_violation"),
    (AIError("upstream_400"), "upstream_400"),
])
async def test_a_failed_naming_call_keeps_the_whole_rule_split(client, register, course, playlists,
                                                               fake_ai, answer, reason):
    user = await register()
    course_id = await course(user)
    playlists[LIST] = ("Big", entries(100))
    fake_ai.responses["playlist_titles"] = answer
    task = await _task(client, user, (await _import(client, user, course_id)).json()["task_id"])
    assert (task["result"]["source"], task["result"]["fallback_reason"]) == ("rule", reason)
    detail, lessons = await _lessons(client, user, course_id)
    assert detail["path_source"] == "playlist" and detail["path_fallback_reason"] == reason
    assert [m["title"] for m in detail["modules"]][:2] == ["Part 1", "Part 2"]
    assert [x["title"] for x in lessons] == [f"Lesson {i + 1}" for i in range(100)]


async def test_small_playlists_still_let_the_ai_choose_sizes(client, register, course, playlists,
                                                             fake_ai):
    user = await register()
    course_id = await course(user)
    playlists[LIST] = ("Small", entries(40))
    fake_ai.responses["playlist_path"] = {
        "modules": [{"title": f"Module {i}", "topics": ["T"], "size": 8} for i in range(5)],
        "prerequisites": []}
    await _import(client, user, course_id)
    assert [c["task"] for c in fake_ai.calls] == ["playlist_path"]
    detail, lessons = await _lessons(client, user, course_id)
    assert detail["path_source"] == "playlist_ai" and len(lessons) == 40
