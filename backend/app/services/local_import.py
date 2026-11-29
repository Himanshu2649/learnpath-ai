"""One-time import of the frontend's browser data (Phase 9).

The frontend keeps everything in localStorage under `learnpath:atlas:v3`; its "Export data"
button downloads exactly that object (JSON.stringify(state)). This module turns that object into
plain records the API can save. It is pure (no database, no clock), so every rule is unit-tested
against a real export made by the frontend's own createSeed()
(tests/fixtures/local_export.json, from scripts/generate_local_export_fixture.mjs).

Treat the export as untrusted input: it came from a browser and could have been edited by hand.
So every value is checked and cleaned here, IDs from the browser are only used to connect records
inside the export (never saved as database IDs), and the size of each list is capped.

What's imported: settings (name, daily goal, availability, level, weekly hours, goal, known
topics), courses (with colour), modules, lessons (status, locks, durations, topics,
prerequisites, notes), study sessions, lesson / quiz / plan history, and quiz attempts (each with
its own questions, so topic performance works). What isn't, and why, is listed in `skipped`.
"""

import math
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any
from urllib.parse import urlparse

from app.services.notes_generator import clean_text

LEVELS = {"beginner", "intermediate", "advanced"}
COLORS = ("sage", "lavender", "peach")
STATUSES = {"not-started", "in-progress", "completed", "skipped"}
NOTE_SOURCES = {"sample", "ai", "manual"}
# JavaScript's getDay(): 0 = Sunday … 6 = Saturday (the frontend's availability keys).
JS_WEEKDAYS = ("sun", "mon", "tue", "wed", "thu", "fri", "sat")
HISTORY_TYPES = {"lesson": "lesson_completed", "quiz": "quiz_submitted",
                 "plan": "plan_rescheduled"}     # "session" events are rebuilt from sessions
QUESTION_TYPES = {"mcq": "mcq", "true / false": "true-false", "true-false": "true-false",
                  "true/false": "true-false"}
LIMITS = {"courses": 50, "lessons_per_course": 300, "sessions": 5000, "history": 5000,
          "attempts": 2000, "questions_per_attempt": 50}
NOT_IMPORTED = {
    "plan": "study plan tasks: build a new plan with POST /api/study-plans",
    "revisions": "revision requests belong to the old plan",
    "planner": "planner settings: send them when you build the new plan",
    "timer": "a running timer can't move between devices",
    "quizDraft": "an unfinished quiz",
    "wizardDraft": "an unfinished goal form",
}


class InvalidExport(ValueError):
    """The data isn't a LearnPath export. `problems` = [(path, message)]."""

    def __init__(self, problems: list[tuple[str, str]]):
        super().__init__("; ".join(f"{p}: {m}" for p, m in problems))
        self.problems = problems


# ---------- records (all references are the export's own IDs) ----------

@dataclass
class SettingsRecord:
    name: str | None
    daily_goal_minutes: int
    availability: dict[str, int]
    level: str | None
    weekly_minutes: int | None
    goal: str | None
    known_topics: list[str] | None
    show_practice_tasks: bool | None


@dataclass
class NotesRecord:
    summary: str
    key_concepts: list[dict]
    takeaways: list[str]
    revision_notes: str
    practice_tasks: list[str]
    source: str
    low_confidence: bool
    generated_at: datetime | None
    edited_at: datetime | None


@dataclass
class LessonRecord:
    ref: str
    title: str
    video_url: str | None
    video_minutes: float | None
    duration_minutes: float
    duration_unknown: bool
    has_practice: bool
    objectives: list[str]
    locked: bool
    sample: bool
    topics: list[str]
    prerequisite_refs: list[str]
    status: str
    completed_at: datetime | None
    suggested_skip: bool
    notes: NotesRecord | None


@dataclass
class ModuleRecord:
    title: str
    locked: bool
    lessons: list[LessonRecord]


@dataclass
class CourseRecord:
    ref: str
    title: str
    subject: str
    description: str
    level: str
    color: str
    prerequisites: list[str]
    created_on: date | None
    modules: list[ModuleRecord]


@dataclass
class SessionRecord:
    date: date
    minutes: float
    source: str
    course_ref: str | None
    lesson_ref: str | None
    title: str


@dataclass
class HistoryRecord:
    type: str
    title: str
    date: date
    course_ref: str | None


@dataclass
class QuestionRecord:
    type: str
    prompt: str
    options: list[str]
    answer: int
    explanation: str
    topic: str | None
    selected: int | None


@dataclass
class AttemptRecord:
    course_ref: str
    title: str
    difficulty: int
    completed_at: datetime
    questions: list[QuestionRecord]


@dataclass
class ImportPlan:
    settings: SettingsRecord
    courses: list[CourseRecord]
    sessions: list[SessionRecord]
    history: list[HistoryRecord]
    attempts: list[AttemptRecord]
    skipped: list[dict] = field(default_factory=list)   # [{"what", "count", "reason"}]

    def counts(self) -> dict[str, int]:
        lessons = [x for c in self.courses for m in c.modules for x in m.lessons]
        return {"courses": len(self.courses), "modules": sum(len(c.modules) for c in self.courses),
                "lessons": len(lessons), "notes": sum(1 for x in lessons if x.notes),
                "sessions": len(self.sessions), "history_events": len(self.history),
                "quiz_attempts": len(self.attempts)}


# ---------- small cleaners ----------

def _text(value: Any, limit: int, default: str = "") -> str:
    return " ".join(clean_text(str(value)).split())[:limit] if isinstance(value, str) else default


def _long_text(value: Any, limit: int = 20_000) -> str:
    return clean_text(value)[:limit] if isinstance(value, str) else ""


def _texts(value: Any, limit: int, count: int = 30) -> list[str]:
    if not isinstance(value, list):
        return []
    out = [_text(v, limit) for v in value[:count] if isinstance(v, str)]
    return [v for v in out if v]


def _number(value: Any, low: float, high: float) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        return None
    return value if low <= value <= high else None


def _date(value: Any) -> date | None:
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def _datetime(value: Any) -> datetime | None:
    """ISO text from the browser → aware UTC datetime. A bare date means noon UTC (the
    frontend's own convention for seeded history), so its local day doesn't shift."""
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        day = _date(value)
        return datetime(day.year, day.month, day.day, 12, tzinfo=UTC) if day else None
    if len(value) <= 10:
        parsed = parsed.replace(hour=12)
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


def _url(value: Any) -> str | None:
    """Same rule as the API: http(s) with a host, at most 500 characters; anything else is
    dropped (a javascript: link in an edited export must never be saved)."""
    if not isinstance(value, str) or not value or len(value) > 500:
        return None
    parsed = urlparse(value.strip())
    return value.strip() if parsed.scheme in ("http", "https") and parsed.netloc else None


def _ref(value: Any) -> str | None:
    return value if isinstance(value, str) and 0 < len(value) <= 100 else None


_COMMA = re.compile(r"\s*,\s*")


# ---------- the export → an ImportPlan ----------

def check_export(data: Any) -> list[tuple[str, str]]:
    """The frontend's validateState(), as problems instead of true/false."""
    if not isinstance(data, Mapping):
        return [("data", "must be the exported JSON object")]
    problems = []
    if data.get("version") != 3:
        problems.append(("data.version", "must be 3 (LearnPath browser data, v3)"))
    settings = data.get("settings")
    if not isinstance(settings, Mapping):
        problems.append(("data.settings", "missing"))
    else:
        if _number(settings.get("dailyGoal"), 10, 240) is None:
            problems.append(("data.settings.dailyGoal", "must be 10–240"))
        if not isinstance(settings.get("name"), str):
            problems.append(("data.settings.name", "must be text"))
        if not isinstance(settings.get("availability"), Mapping):
            problems.append(("data.settings.availability", "missing"))
    for key in ("courses", "sessions", "plan", "attempts", "history", "revisions"):
        if not isinstance(data.get(key), list):
            problems.append((f"data.{key}", "must be a list"))
    if not isinstance(data.get("planner"), Mapping):
        problems.append(("data.planner", "missing"))
    if problems:
        return problems
    for key, limit in (("courses", LIMITS["courses"]), ("sessions", LIMITS["sessions"]),
                       ("history", LIMITS["history"]), ("attempts", LIMITS["attempts"])):
        if len(data[key]) > limit:
            problems.append((f"data.{key}", f"at most {limit} items"))
    for i, course in enumerate(data["courses"]):
        where = f"data.courses[{i}]"
        if not isinstance(course, Mapping) or not isinstance(course.get("title"), str) \
                or not isinstance(course.get("modules"), list):
            problems.append((where, "needs a title and modules"))
            continue
        if not all(isinstance(m, Mapping) for m in course["modules"]):
            problems.append((where, "every module must be an object"))
            continue
        lessons = [x for m in course["modules"]
                   for x in (m.get("lessons") if isinstance(m.get("lessons"), list) else [None])]
        if len(lessons) > LIMITS["lessons_per_course"]:
            problems.append((where, f"at most {LIMITS['lessons_per_course']} lessons"))
        for j, lesson in enumerate(lessons):
            if not isinstance(lesson, Mapping) or not isinstance(lesson.get("title"), str) \
                    or _number(lesson.get("minutes"), 0, 10_000) is None \
                    or not isinstance(lesson.get("topicIds"), list) \
                    or not isinstance(lesson.get("prerequisites"), list):
                problems.append((f"{where}.lessons[{j}]",
                                 "needs title, minutes, topicIds and prerequisites"))
    return problems


def _availability(raw: Any) -> dict[str, int]:
    raw = raw if isinstance(raw, Mapping) else {}
    out = {}
    for index, name in enumerate(JS_WEEKDAYS):
        minutes = _number(raw.get(str(index), raw.get(index)), 0, 1440)
        out[name] = round(minutes) if minutes is not None else 0
    return out


def _settings(raw: Mapping) -> SettingsRecord:
    level = _text(raw.get("level"), 20).casefold()
    hours = _number(raw.get("weeklyHours"), 0, 168)
    known = raw.get("knownTopics")
    known_list = None
    if isinstance(known, str):
        known_list = list(dict.fromkeys(t for t in (_text(x, 120) for x in _COMMA.split(known))
                                        if t))[:50]
    name = _text(raw.get("name"), 120)
    practice = raw.get("showPracticeTasks")
    return SettingsRecord(
        name=name or None, daily_goal_minutes=round(raw["dailyGoal"]),
        availability=_availability(raw.get("availability")),
        level=level if level in LEVELS else None,
        weekly_minutes=round(hours * 60) if hours is not None else None,
        goal=_text(raw.get("objective"), 500) or None, known_topics=known_list,
        show_practice_tasks=practice if isinstance(practice, bool) else None)


def _notes(raw: Any, lesson_topics: list[str]) -> NotesRecord | None:
    if not isinstance(raw, Mapping):
        return None
    concepts = []
    for concept in (raw.get("keyConcepts") or [])[:20]:
        if isinstance(concept, Mapping) and _text(concept.get("term"), 200):
            topic = _text(concept.get("topicId"), 120) or None
            concepts.append({"term": _text(concept["term"], 200),
                             "definition": _text(concept.get("definition"), 2000),
                             "topic": topic if topic in lesson_topics else None})
    source = raw.get("source") if raw.get("source") in NOTE_SOURCES else "sample"
    notes = NotesRecord(
        summary=_long_text(raw.get("summary")), key_concepts=concepts,
        takeaways=_texts(raw.get("takeaways"), 1000), revision_notes=_long_text(
            raw.get("revisionNotes")), practice_tasks=_texts(raw.get("practiceTasks"), 1000),
        source=source, low_confidence=raw.get("lowerConfidence") is True,
        generated_at=_datetime(raw.get("generatedAt")), edited_at=_datetime(raw.get("editedAt")))
    empty = not (notes.summary or concepts or notes.takeaways or notes.revision_notes
                 or notes.practice_tasks)
    return None if empty else notes


def _lesson(raw: Mapping, index: int) -> LessonRecord:
    topics = list(dict.fromkeys(t for t in (_text(x, 120) for x in raw["topicIds"][:20]) if t))
    status = raw.get("status") if raw.get("status") in STATUSES else "not-started"
    video_minutes = _number(raw.get("videoMinutes"), 0.01, 1440)
    unknown = raw.get("unknownDuration") is True or video_minutes is None
    notes = _notes(raw.get("notes"), topics)
    practice = bool(notes.practice_tasks) if notes else True
    return LessonRecord(
        ref=_ref(raw.get("id")) or f"#lesson{index}", title=_text(raw["title"], 200) or
        f"Lesson {index + 1}", video_url=_url(raw.get("video")),
        video_minutes=None if unknown else video_minutes,
        duration_minutes=round(float(raw["minutes"]), 2), duration_unknown=unknown,
        has_practice=practice, objectives=_texts(raw.get("objectives"), 300, 10),
        locked=raw.get("locked") is True, sample=raw.get("sample") is True,
        topics=topics or ["Practice"],
        prerequisite_refs=[r for r in (_ref(x) for x in raw["prerequisites"][:30]) if r],
        status=status,
        completed_at=_datetime(raw.get("completedAt")) if status == "completed" else None,
        suggested_skip=raw.get("suggestedSkip") is True, notes=notes)


def _course(raw: Mapping, index: int, counter: list[int]) -> CourseRecord:
    level = _text(raw.get("difficulty"), 20).casefold()
    modules = []
    for m, module in enumerate(raw["modules"]):
        lessons = []
        for lesson in module.get("lessons") or []:
            lessons.append(_lesson(lesson, counter[0]))
            counter[0] += 1
        modules.append(ModuleRecord(_text(module.get("title"), 200) or f"Module {m + 1}",
                                    module.get("locked") is True, lessons))
    color = raw.get("color") if raw.get("color") in COLORS else COLORS[index % len(COLORS)]
    return CourseRecord(
        ref=_ref(raw.get("id")) or f"#course{index}",
        title=_text(raw["title"], 200) or f"Course {index + 1}",
        subject=_text(raw.get("subject"), 120), description=_long_text(raw.get("description"),
                                                                        5000),
        level=level if level in LEVELS else "beginner", color=color,
        prerequisites=_texts(raw.get("prerequisites"), 200, 20),
        created_on=_date(raw.get("createdAt")), modules=modules)


def _attempt(raw: Any, courses: set[str]) -> AttemptRecord | None:
    if not isinstance(raw, Mapping) or raw.get("courseId") not in courses:
        return None
    completed = _datetime(raw.get("completedAt"))
    review = raw.get("review")
    if completed is None or not isinstance(review, list) or not review:
        return None
    questions = []
    for item in review[:LIMITS["questions_per_attempt"]]:
        if not isinstance(item, Mapping):
            return None
        kind = QUESTION_TYPES.get(_text(item.get("type"), 20).casefold())
        options = _texts(item.get("options"), 500, 6)
        answer = item.get("answer")
        selected = item.get("selected")
        if kind is None or len(options) < 2 or not isinstance(answer, int) \
                or isinstance(answer, bool) or not 0 <= answer < len(options):
            return None
        if not (isinstance(selected, int) and not isinstance(selected, bool)
                and 0 <= selected < len(options)):
            selected = None
        questions.append(QuestionRecord(kind, _text(item.get("prompt"), 1000) or "Question",
                                        options, answer, _long_text(item.get("explanation"),
                                                                    2000),
                                        _text(item.get("topic"), 120) or None, selected))
    difficulty = _number(raw.get("difficulty"), 1, 3)
    return AttemptRecord(raw["courseId"], _text(raw.get("title"), 200) or "Imported quiz",
                         int(difficulty) if difficulty else 1, completed, questions)


def build_plan(data: Any, today: date) -> ImportPlan:
    """Validate and map an export. Raises InvalidExport when it isn't one. Records that can't
    be used (a session in the future, an attempt with broken questions) are counted in
    `skipped`, never silently lost."""
    problems = check_export(data)
    if problems:
        raise InvalidExport(problems)
    counter = [0]
    courses = [_course(c, i, counter) for i, c in enumerate(data["courses"])]
    course_refs = {c.ref for c in courses}
    lesson_refs = {x.ref for c in courses for m in c.modules for x in m.lessons}
    skipped: list[dict] = []

    def skip(what: str, count: int, reason: str) -> None:
        if count:
            skipped.append({"what": what, "count": count, "reason": reason})

    sessions, bad_sessions = [], 0
    for raw in data["sessions"]:
        day = _date(raw.get("date")) if isinstance(raw, Mapping) else None
        minutes = _number(raw.get("minutes"), 1, 1440) if isinstance(raw, Mapping) else None
        if day is None or minutes is None or day > today:
            bad_sessions += 1
            continue
        course = raw.get("courseId") if raw.get("courseId") in course_refs else None
        lesson = raw.get("lessonId") if raw.get("lessonId") in lesson_refs else None
        sessions.append(SessionRecord(day, round(float(minutes), 2),
                                      "timer" if raw.get("source") == "timer" else "manual",
                                      course, lesson, _text(raw.get("title"), 200)))
    skip("sessions", bad_sessions, "no valid date, under 1 minute, or in the future")

    history, other_events = [], 0
    for raw in data["history"]:
        kind = HISTORY_TYPES.get(raw.get("type")) if isinstance(raw, Mapping) else None
        day = _date(raw.get("date")) if isinstance(raw, Mapping) else None
        if raw and isinstance(raw, Mapping) and raw.get("type") == "session":
            continue                                    # rebuilt from the sessions themselves
        if kind is None or day is None or day > today:
            other_events += 1
            continue
        course = raw.get("courseId") if raw.get("courseId") in course_refs else None
        history.append(HistoryRecord(kind, _text(raw.get("title"), 200), day, course))
    skip("history", other_events, "unknown type or invalid date")

    attempts = [a for a in (_attempt(raw, course_refs) for raw in data["attempts"]) if a]
    skip("attempts", len(data["attempts"]) - len(attempts),
         "course missing or questions unreadable")
    for key, reason in NOT_IMPORTED.items():
        value = data.get(key)
        count = len(value) if isinstance(value, list) else int(bool(value))
        if key == "planner":
            count = 1
        skip(key, count, reason)
    goals = sum(1 for c in data["courses"] if isinstance(c, Mapping) and c.get("goal"))
    skip("course goals", goals, "the course level and your profile are imported instead")
    transcripts = sum(1 for c in data["courses"] if isinstance(c, Mapping)
                      for m in c["modules"] if isinstance(m, Mapping)
                      for x in m.get("lessons") or [] if isinstance(x, Mapping)
                      and x.get("transcript"))
    skip("lesson transcripts", transcripts, "browser transcripts are sample text; real ones "
         "are fetched from YouTube when you generate notes")
    return ImportPlan(_settings(data["settings"]), courses, sessions, history, attempts, skipped)
