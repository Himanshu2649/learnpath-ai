"""PRD §17 responsiveness: "Core path generation (rule-based) and plan generation complete in
under 2 seconds for a 50-lesson course." Measured on the pure functions and through the API."""

import time
from datetime import date, timedelta

from app.services.path_generator import generate_path
from app.services.planner_service import PlanLesson, schedule
from app.services.playlist_service import PlaylistVideo, template_from_videos

LIMIT_SECONDS = 2.0


def test_pure_path_and_plan_for_50_lessons_are_fast():
    videos = [PlaylistVideo(f"v{i:010d}", f"Video {i}", f"https://youtu.be/{i}", 12.0)
              for i in range(50)]
    started = time.perf_counter()
    modules = generate_path("general", "beginner", template=template_from_videos(videos, "P"))
    lessons = [PlanLesson(x.id, x.title, x.minutes, "not-started", tuple(x.prerequisites))
               for m in modules for x in m.lessons]
    monday = date(2030, 1, 7)
    result = schedule(lessons, [], [], {"mon": 60, "tue": 60, "wed": 60, "thu": 60, "fri": 60,
                                        "sat": 0, "sun": 0}, monday, monday + timedelta(days=90),
                      monday)
    elapsed = time.perf_counter() - started
    assert len(lessons) == 50 and len(result.tasks) == 50
    assert elapsed < LIMIT_SECONDS, f"{elapsed:.3f}s"


async def test_api_path_and_plan_for_a_50_lesson_course_are_fast(client, register, playlists):
    user = await register()
    course = (await client.post("/api/courses", headers=user["headers"], json={
        "title": "Big course", "subject": "Python"})).json()
    playlists["PLperformance001"] = ("Big", [{"id": f"perf{i:07d}", "title": f"Lesson {i}",
                                              "duration": 600} for i in range(50)])
    await client.post(f"/api/courses/{course['id']}/import-playlist", headers=user["headers"],
                      json={"url": "https://www.youtube.com/playlist?list=PLperformance001"})

    started = time.perf_counter()
    path = await client.post(f"/api/courses/{course['id']}/generate-path",
                             headers=user["headers"], json={"confirm": True, "use_ai": False})
    path_seconds = time.perf_counter() - started
    assert path.status_code == 200
    assert sum(len(m["lessons"]) for m in path.json()["course"]["modules"]) == 50

    started = time.perf_counter()
    plan = await client.post(f"/api/courses/{course['id']}/study-plan", headers=user["headers"],
                             json={"start_date": "2030-01-07", "deadline": "2030-04-30"})
    plan_seconds = time.perf_counter() - started
    assert plan.status_code == 200 and len(plan.json()["tasks"]) == 50
    assert path_seconds < LIMIT_SECONDS, f"path {path_seconds:.3f}s"
    assert plan_seconds < LIMIT_SECONDS, f"plan {plan_seconds:.3f}s"
    print(f"\n50-lesson course: generate-path {path_seconds * 1000:.0f} ms, "
          f"study-plan {plan_seconds * 1000:.0f} ms")
