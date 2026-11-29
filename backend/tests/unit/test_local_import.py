"""The browser-data mapper, against a real export from the frontend's createSeed()."""

import copy
import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from app.services.local_import import InvalidExport, build_plan, check_export

EXPORT = json.loads((Path(__file__).parent.parent / "fixtures" / "local_export.json").read_text())
FAR_FUTURE = date(2100, 1, 1)       # "today": nothing in the fixture is in the future


def lessons_of(plan):
    return [x for c in plan.courses for m in c.modules for x in m.lessons]


def test_real_export_maps_everything_the_frontend_saved():
    plan = build_plan(EXPORT, FAR_FUTURE)
    raw_lessons = [x for c in EXPORT["courses"] for m in c["modules"] for x in m["lessons"]]
    assert plan.counts() == {"courses": 3, "modules": sum(len(c["modules"])
                                                          for c in EXPORT["courses"]),
                             "lessons": len(raw_lessons), "notes": len(raw_lessons),
                             "sessions": 4, "history_events": 7, "quiz_attempts": 2}
    assert [(c.title, c.level, c.color) for c in plan.courses] == [
        ("JavaScript Essentials", "beginner", "sage"),
        ("The Art of UI Design", "intermediate", "lavender"),
        ("Python, from the Ground Up", "beginner", "peach")]
    lessons = lessons_of(plan)
    assert [x.status for x in lessons] == [x["status"] for x in raw_lessons]
    assert [x.duration_minutes for x in lessons] == [x["minutes"] for x in raw_lessons]
    first, second = lessons[0], lessons[1]
    assert second.prerequisite_refs == [first.ref]                # mapped by browser IDs
    assert first.completed_at is not None and first.completed_at.hour == 12
    assert first.notes.summary.startswith("Variables give a name")
    assert first.notes.key_concepts[0]["topic"] == "Variables"
    s = plan.settings
    assert (s.name, s.daily_goal_minutes, s.level, s.weekly_minutes) == ("Alex", 30,
                                                                         "beginner", 300)
    # JavaScript getDay(): "0" is Sunday.
    assert s.availability == {"sun": 0, "mon": 60, "tue": 60, "wed": 60, "thu": 60, "fri": 60,
                              "sat": 45}
    attempt = plan.attempts[0]
    assert len(attempt.questions) == 10 and attempt.questions[0].type == "mcq"
    assert {h.type for h in plan.history} == {"lesson_completed"}


def test_what_is_not_imported_is_reported():
    plan = build_plan(EXPORT, FAR_FUTURE)
    skipped = {item["what"]: item["count"] for item in plan.skipped}
    assert skipped["plan"] == len(EXPORT["plan"]) and skipped["planner"] == 1
    assert skipped["course goals"] == 3
    assert skipped["lesson transcripts"] == len(lessons_of(plan))
    assert "timer" not in skipped                                  # nothing running: no entry


def test_unsafe_or_broken_values_are_cleaned():
    data = copy.deepcopy(EXPORT)
    lesson = data["courses"][0]["modules"][0]["lessons"][0]
    lesson["video"] = "javascript:alert(1)"
    lesson["status"] = "hacked"
    lesson["title"] = "<b>Bold</b>\u0000 title"
    data["courses"][0]["color"] = "red; background:url(x)"
    data["courses"][0]["difficulty"] = "Expert"
    data["settings"]["availability"] = {"1": 9999, "2": -5, "3": "x", "4": 30.4}
    data["sessions"].append({"date": (date.today() + timedelta(days=3)).isoformat(),
                             "minutes": 20})
    data["sessions"].append({"date": "2026-01-01", "minutes": 0.5})
    data["attempts"][0]["review"][0]["answer"] = 99
    plan = build_plan(data, date.today())
    first = lessons_of(plan)[0]
    assert (first.video_url, first.status) == (None, "not-started")
    assert "\u0000" not in first.title
    assert (plan.courses[0].color, plan.courses[0].level) == ("sage", "beginner")
    assert plan.settings.availability["mon"] == 0 and plan.settings.availability["thu"] == 30
    skipped = {item["what"]: item["count"] for item in plan.skipped}
    assert skipped["sessions"] == 2 and skipped["attempts"] == 1


@pytest.mark.parametrize("mutate, where", [
    (lambda d: d.update(version=2), "data.version"),
    (lambda d: d["settings"].update(dailyGoal=5), "data.settings.dailyGoal"),
    (lambda d: d.update(courses="nope"), "data.courses"),
    (lambda d: d.pop("planner"), "data.planner"),
    (lambda d: d["courses"][0]["modules"][0]["lessons"][0].pop("topicIds"),
     "data.courses[0].lessons[0]"),
    (lambda d: d["courses"][0]["modules"].append("x"), "data.courses[0]"),
    (lambda d: d.update(sessions=[{}] * 5001), "data.sessions"),
])
def test_not_an_export_is_rejected_with_paths(mutate, where):
    data = copy.deepcopy(EXPORT)
    mutate(data)
    with pytest.raises(InvalidExport) as caught:
        build_plan(data, FAR_FUTURE)
    assert where in [path for path, _ in caught.value.problems]


def test_check_export_on_non_objects():
    assert check_export([]) == [("data", "must be the exported JSON object")]
    assert check_export(EXPORT) == []


def test_edge_values_in_settings_notes_lessons_and_attempts():
    data = copy.deepcopy(EXPORT)
    data["settings"].update(objective="  Learn  to build apps ", knownTopics="HTML, css ,, HTML",
                            weeklyHours="lots", showPracticeTasks="yes", level="Wizard")
    lessons = [x for m in data["courses"][0]["modules"] for x in m["lessons"]]
    lessons[0]["notes"] = {"summary": "", "keyConcepts": [], "takeaways": "not a list"}
    lessons[1]["notes"] = "not notes"
    lessons[2]["completedAt"] = "yesterday-ish"
    lessons[3]["completedAt"] = "2026-11-20T09:30:00Z"
    lessons[4]["completedAt"] = 12345
    data["courses"][1]["createdAt"] = "not a date"
    first, second = data["attempts"]
    first["review"][0]["selected"] = "1"                       # not an index → unanswered
    second["review"].append("broken")                          # unreadable → attempt skipped
    data["attempts"].append({**first, "completedAt": None})
    data["attempts"].append({**first, "review": []})
    data["attempts"] += ["junk", {**first, "courseId": "deleted-course"}]
    data["attempts"].append({**first, "review": [{**first["review"][1], "type": "Essay"}]})
    data["history"] += [{"type": "session", "date": "2026-11-01", "title": "10 min"},
                        {"type": "mystery", "date": "2026-11-01"}, "junk",
                        {"type": "quiz", "date": "2026-11-01", "title": "Q · 50%",
                         "courseId": "not-a-course"}]
    plan = build_plan(data, FAR_FUTURE)
    s = plan.settings
    assert (s.goal, s.known_topics, s.weekly_minutes) == ("Learn to build apps",
                                                          ["HTML", "css"], None)
    assert (s.show_practice_tasks, s.level) == (None, None)    # invalid → left unchanged
    first_lessons = lessons_of(plan)
    assert first_lessons[0].notes is None and first_lessons[1].notes is None
    assert first_lessons[2].completed_at is None                # unreadable date
    assert first_lessons[3].completed_at.isoformat() == "2026-11-20T09:30:00+00:00"
    assert first_lessons[4].completed_at is None
    assert plan.courses[1].created_on is None
    assert len(plan.attempts) == 1 and plan.attempts[0].questions[0].selected is None
    skipped = {item["what"]: item["count"] for item in plan.skipped}
    assert skipped["attempts"] == 6
    assert skipped["history"] == 2                             # session events aren't counted
    quiz_event = next(h for h in plan.history if h.type == "quiz_submitted")
    assert quiz_event.course_ref is None


@pytest.mark.parametrize("mutate, where", [
    (lambda d: d.update(settings=[]), "data.settings"),
    (lambda d: d["settings"].update(name=None), "data.settings.name"),
    (lambda d: d["settings"].pop("availability"), "data.settings.availability"),
    (lambda d: d["courses"].append({"title": 5, "modules": []}), "data.courses[3]"),
    (lambda d: d["courses"][0]["modules"][0].update(
        lessons=d["courses"][0]["modules"][0]["lessons"] * 301), "data.courses[0]"),
])
def test_more_shapes_that_are_not_exports(mutate, where):
    data = copy.deepcopy(EXPORT)
    mutate(data)
    assert where in [path for path, _ in check_export(data)]


def test_cleaners_reject_odd_types():
    from app.services.local_import import _date, _datetime, _texts, _url

    assert _texts("x", 10) == [] and _texts(["a", 3, " "], 10) == ["a"]
    assert _date(None) is None and _date("2026-13-40") is None
    assert _datetime(None) is None and _datetime("2026-11-20").hour == 12
    assert _url("ftp://x.org/a") is None and _url("https://x.org/" + "a" * 600) is None
