"""Backend rules must give *identical* results to the frontend (PRD §15: "Python services
(same rules), shared test fixtures").

tests/fixtures/parity.json is produced by running the real frontend functions in src/domain.js
(`node backend/scripts/generate_parity_fixtures.mjs`). Each test below feeds the same inputs
to the Python version and compares outputs.
"""

import json
import uuid
from datetime import date, timedelta
from pathlib import Path

import pytest

from app.services.path_generator import (
    OldLesson,
    OldModule,
    estimate_duration,
    generate_path,
    recommended_prerequisites,
    subject_key,
)
from app.services.path_structure import prerequisite_violations, remove_violations
from app.services.planner_service import (
    PlanLesson,
    RevisionRequest,
    Task,
    plan_health,
    schedule,
    validate_plan,
)
from app.services.progress_service import (
    LessonState,
    Session,
    course_status,
    duration,
    progress,
    remaining,
    study_minutes,
    study_session_problem,
    week_minutes,
)
from app.services.scoring_service import Question, score_quiz
from app.services.streak_service import DatedEvent, streaks
from app.services.topic_performance import AttemptTopics, topic_performance

FIXTURES = json.loads((Path(__file__).parents[1] / "fixtures" / "parity.json").read_text())
COURSES: dict[str | None, uuid.UUID | None] = {None: None}


def course_id(key: str | None) -> uuid.UUID | None:
    """The fixtures use 'c1'/'c2'; the backend uses UUIDs. Map them consistently."""
    return COURSES.setdefault(key, uuid.uuid5(uuid.NAMESPACE_URL, key) if key else None)


def ids(cases):
    return [case["name"] for case in cases]


@pytest.mark.parametrize("case", FIXTURES["progressCases"], ids=ids(FIXTURES["progressCases"]))
def test_progress_course_status_duration_remaining(case):
    lessons = [LessonState(status=x["status"], minutes=x["minutes"]) for x in case["lessons"]]
    assert progress(lessons) == case["progress"]
    assert course_status(lessons) == case["courseStatus"]
    assert duration(lessons) == pytest.approx(case["duration"])
    assert remaining(lessons) == pytest.approx(case["remaining"])


def _sessions(raw):
    return [Session(date=date.fromisoformat(s["date"]), minutes=s["minutes"],
                    course_id=course_id(s["courseId"])) for s in raw]


SESSIONS = [
    {"date": "2026-11-23", "minutes": 25, "courseId": "c1"},
    {"date": "2026-11-27", "minutes": 5, "courseId": "c2"},
    {"date": "2026-11-29", "minutes": 12.5, "courseId": "c1"},
    {"date": "2026-11-29", "minutes": 30, "courseId": "c2"},
    {"date": "2026-11-22", "minutes": 40, "courseId": "c1"},
    {"date": "2026-11-29", "minutes": 8, "courseId": None},
]  # same list as `sessions` in generate_parity_fixtures.mjs


@pytest.mark.parametrize("case", FIXTURES["minuteCases"])
def test_study_minutes(case):
    day = date.fromisoformat(case["date"]) if case["date"] else None
    assert study_minutes(_sessions(SESSIONS), day, course_id(case["courseId"])) == case["minutes"]


@pytest.mark.parametrize("case", FIXTURES["weekCases"])
def test_this_week_is_the_last_seven_days(case):
    result = week_minutes(_sessions(SESSIONS), date.fromisoformat(case["today"]),
                          course_id(case["courseId"]))
    assert result == case["minutes"]


@pytest.mark.parametrize("case", FIXTURES["streakCases"], ids=ids(FIXTURES["streakCases"]))
def test_streaks(case):
    lessons = [DatedEvent(date.fromisoformat(h["date"]), course_id(h["courseId"]))
               for h in case["history"]]
    attempts = [DatedEvent(date.fromisoformat(a["completedAt"][:10]), course_id(a["courseId"]))
                for a in case["attempts"]]
    result = streaks(_sessions(case["sessions"]), lessons, attempts,
                     date.fromisoformat(case["today"]), course_id(case["courseId"]))
    assert (result.current, result.longest) == (case["current"], case["longest"])
    assert sorted(d.isoformat() for d in result.dates) == case["dates"]


@pytest.mark.parametrize("case", FIXTURES["scoreCases"], ids=ids(FIXTURES["scoreCases"]))
def test_score_quiz(case):
    questions = [Question(id=q["id"], topic=q["topic"], answer=str(q["answer"]))
                 for q in case["questions"]]
    answers = {qid: str(value) for qid, value in case["answers"].items()}
    result = score_quiz(questions, answers)
    expected = case["result"]
    assert (result.score, result.correct, result.total) == (
        expected["score"], expected["correct"], expected["total"])
    assert {topic: vars(t) for topic, t in result.topics.items()} == expected["topics"]


@pytest.mark.parametrize("case", FIXTURES["topicCases"], ids=ids(FIXTURES["topicCases"]))
def test_topic_performance(case):
    attempts = [AttemptTopics(completed_at=a["completedAt"], topics=a["topics"])
                for a in case["attempts"]]
    result = [{"topic": r.topic, "correct": r.correct, "total": r.total,
               "answered": r.answered, "score": r.score, "status": r.label}
              for r in topic_performance(attempts)]
    assert result == case["result"]


@pytest.mark.parametrize("case", FIXTURES["durationCases"])
def test_duration_estimate(case):
    estimate = estimate_duration(case["videoMinutes"], case["level"])
    assert estimate.minutes == pytest.approx(case["minutes"], abs=0.005)


# ---------- F5 planner: schedule(), planHealth(), validatePlan() ----------

HEALTH = {"On track": "on-track", "At risk": "at-risk", "Behind": "behind"}


def _task(raw) -> Task:
    return Task(date=date.fromisoformat(raw["date"]), lesson_id=raw["lessonId"],
                revision_topic=raw.get("revisionTopicId"), title=raw.get("title", ""),
                minutes=raw["minutes"], status=raw["status"])


@pytest.mark.parametrize("case", FIXTURES["plannerCases"], ids=ids(FIXTURES["plannerCases"]))
def test_schedule(case):
    given = case["input"]
    lessons = [PlanLesson(id=x["id"], title=x["title"], minutes=x["minutes"], status=x["status"],
                          prerequisites=tuple(x["prerequisites"])) for x in given["lessons"]]
    revisions = [RevisionRequest(topic=r["topic"], source_lesson_id=r["sourceLessonId"],
                                 title=f"Revise: {r['topic']}") for r in given["revisions"]]
    result = schedule(lessons, revisions, [_task(t) for t in given["plan"]],
                      given["availability"], date.fromisoformat(given["startDate"]),
                      date.fromisoformat(given["deadline"]), date.fromisoformat(given["today"]),
                      from_today=given["fromToday"])
    expected = case["result"]
    assert result.error == expected["error"]
    assert result.health == HEALTH[expected["health"]]
    assert result.shortfall == expected["shortfall"]
    finish = result.finish_date.isoformat() if result.finish_date and not result.error else None
    assert finish == expected["finishDate"]
    every = sorted(result.kept + result.tasks, key=lambda t: t.date)   # frontend: stable sort
    assert [{"date": t.date.isoformat(), "lessonId": t.lesson_id,
             "revisionTopicId": t.revision_topic, "minutes": t.minutes, "status": t.status,
             "longSession": t.long_session} for t in every] == expected["tasks"]


@pytest.mark.parametrize("case", FIXTURES["healthCases"], ids=ids(FIXTURES["healthCases"]))
def test_plan_health(case):
    result = plan_health([_task(t) for t in case["plan"]], date.fromisoformat(case["deadline"]),
                         date.fromisoformat(case["today"]))
    assert (result.label, result.shortfall, result.finish_date.isoformat()) == (
        case["result"]["health"], case["result"]["shortfall"], case["result"]["finishDate"])


@pytest.mark.parametrize("case", FIXTURES["validationCases"])
def test_validate_plan(case):
    assert validate_plan(date.fromisoformat(case["startDate"]), date.fromisoformat(
        case["deadline"]), case["availability"]) == case["error"]


# ---------- F1 path generator: subjectKey(), recommendedPrerequisites(), generatePath() ----------

@pytest.mark.parametrize("case", FIXTURES["subjectCases"])
def test_subject_key(case):
    assert subject_key(case["subject"], case["title"]) == case["key"]


def _old_modules(raw) -> list[OldModule]:
    return [OldModule(id=m["id"], title=m["title"], locked=m["locked"], lessons=tuple(
        OldLesson(id=x["id"], title=x["title"], video_url=x["video"], locked=x["locked"],
                  prerequisites=tuple(x["prerequisites"])) for x in m["lessons"]))
            for m in raw]


def _shape(modules, old_raw) -> list[dict]:
    """Same normalisation as shape() in generate_parity_fixtures.mjs."""
    old_lessons = {x["id"]: x for m in old_raw for x in m["lessons"]}
    title_of = {lesson.id: lesson.title for m in modules for lesson in m.lessons}
    out = []
    for module in modules:
        lessons = []
        for lesson in module.lessons:
            old = old_lessons.get(lesson.id)
            if lesson.kept:   # a locked/kept lesson: compare what was kept
                lessons.append({"id": lesson.id, "title": old["title"], "video": old["video"],
                                "locked": old["locked"], "status": old["status"],
                                "prerequisites": [title_of.get(p, p)
                                                  for p in lesson.prerequisites]})
                continue
            lessons.append({
                "id": lesson.id if old else "new", "title": lesson.title,
                "video": lesson.video_url, "locked": False,
                "status": old["status"] if old and lesson.keep_status else "not-started",
                "minutes": lesson.minutes, "videoMinutes": lesson.video_minutes,
                "suggestedSkip": lesson.suggested_skip, "topicIds": lesson.topics,
                "objectives": lesson.objectives,
                "prerequisites": [title_of.get(p, p) for p in lesson.prerequisites]})
        kept_module = next((m for m in old_raw if m["id"] == module.id), None)
        out.append({"id": module.id if kept_module else "new", "title": module.title,
                    "locked": bool(kept_module and kept_module["locked"] and module.kept),
                    "lessons": lessons})
    return out


def _compare_lessons(actual: list[dict], expected: list[dict]) -> None:
    assert [m["title"] for m in actual] == [m["title"] for m in expected]
    for got_module, want_module in zip(actual, expected, strict=True):
        assert (got_module["id"], got_module["locked"]) == (want_module["id"],
                                                            want_module["locked"])
        assert len(got_module["lessons"]) == len(want_module["lessons"])
        for got, want in zip(got_module["lessons"], want_module["lessons"], strict=True):
            for key, value in got.items():   # kept lessons carry fewer keys
                if key == "minutes":
                    assert value == pytest.approx(want[key], abs=0.005), (got["title"], key)
                else:
                    assert value == want[key], (got["title"], key)


@pytest.mark.parametrize("case", FIXTURES["pathCases"], ids=ids(FIXTURES["pathCases"]))
def test_generate_path(case):
    key = subject_key(case["course"]["subject"], case["course"]["title"])
    assert key == case["subjectKey"]
    assert recommended_prerequisites(key) == case["recommended"]
    known = [t.strip() for t in case["goal"].get("knownTopics", "").split(",") if t.strip()]
    counter = iter(range(1000))
    modules = generate_path(key, case["goal"]["level"].lower(), known,
                            _old_modules(case["old"]), new_id=lambda: f"new-{next(counter)}")
    _compare_lessons(_shape(modules, case["old"]), case["result"])


# ---------- Phase 7 additions ----------

@pytest.mark.parametrize("case", FIXTURES["prereqCases"], ids=ids(FIXTURES["prereqCases"]))
def test_prerequisite_violations_and_removal(case):
    """prerequisiteViolations() / removeBrokenPrerequisites(): FR-1.4 + the reorder rule."""
    order = [lesson["id"] for module in case["modules"] for lesson in module]
    prereqs = {lesson["id"]: lesson["prerequisites"] for module in case["modules"]
               for lesson in module}
    violations = prerequisite_violations(order, prereqs)
    assert [{"lessonId": v.lesson_id, "prerequisiteId": v.prerequisite_id}
            for v in violations] == case["violations"]
    assert remove_violations(prereqs, violations) == case["fixed"]


@pytest.mark.parametrize("case", FIXTURES["estimateNoPracticeCases"])
def test_duration_without_practice(case):
    estimate = estimate_duration(case["videoMinutes"], case["level"], has_practice=False)
    assert estimate.minutes == pytest.approx(case["minutes"], abs=0.005)


@pytest.mark.parametrize("case", FIXTURES["sessionCases"])
def test_study_session_rules(case):
    today = date(2026, 11, 29)
    day = today + timedelta(days=case["dayOffset"])
    accepted = study_session_problem(case["minutes"], day, today) is None
    assert accepted == case["accepted"], case


@pytest.mark.parametrize("case", FIXTURES["streakEdgeCases"], ids=ids(FIXTURES["streakEdgeCases"]))
def test_streak_edge_cases(case):
    test_streaks(case)


@pytest.mark.parametrize("case", FIXTURES["tieCases"], ids=ids(FIXTURES["tieCases"]))
def test_topic_performance_ties_and_empty_topics(case):
    test_topic_performance(case)
