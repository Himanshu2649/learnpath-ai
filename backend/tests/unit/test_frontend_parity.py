"""Backend rules must give *identical* results to the frontend (PRD §15: "Python services
(same rules), shared test fixtures").

tests/fixtures/parity.json is produced by running the real frontend functions in src/domain.js
(`node backend/scripts/generate_parity_fixtures.mjs`). Each test below feeds the same inputs
to the Python version and compares outputs.
"""

import json
import uuid
from datetime import date
from pathlib import Path

import pytest

from app.services.path_generator import estimate_duration
from app.services.progress_service import (
    LessonState,
    Session,
    course_status,
    duration,
    progress,
    remaining,
    study_minutes,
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
