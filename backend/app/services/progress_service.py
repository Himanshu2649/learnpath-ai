"""F3 progress metrics as pure functions (PRD §7 F3 "Metrics and rules").

Function names mirror src/domain.js so results can be cross-checked one-to-one:
    progress()      ↔ progress(course)        completion %
    course_status() ↔ courseStatus(course)
    duration()      ↔ duration(course)        total estimated minutes (non-skipped)
    remaining()     ↔ remaining(course)       estimated minutes still to study
    study_minutes() ↔ studyMinutes(state, date, courseId)
The rest (weekly activity, this week, daily goal) mirror the formulas in the frontend's
activityChart(), progressView() and dailyGoal() components.
"""

import math
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from app.models.enums import CourseStatus, LessonStatus
from app.services.rules import js_round


@dataclass(frozen=True)
class LessonState:
    status: str       # this learner's status: not-started / in-progress / completed / skipped
    minutes: float    # estimated duration (FR-1.3)


@dataclass(frozen=True)
class Session:
    date: date        # learner's local calendar date
    minutes: float
    course_id: uuid.UUID | None = None


# ---------- lessons ----------

def active_lessons(lessons: Iterable[LessonState]) -> list[LessonState]:
    """Skipped lessons are counted separately and excluded from completion % (F3, FR-5.5)."""
    return [lesson for lesson in lessons if lesson.status != LessonStatus.SKIPPED]


def progress(lessons: Sequence[LessonState]) -> int:
    """Course completion % = completed ÷ (total − skipped) × 100, rounded (JS Math.round)."""
    active = active_lessons(lessons)
    if not active:
        return 0
    done = sum(1 for lesson in active if lesson.status == LessonStatus.COMPLETED)
    return js_round(done / len(active) * 100)


def course_status(lessons: Sequence[LessonState]) -> CourseStatus:
    """Derived course status (PRD §11): 100 % → completed; any started lesson → in-progress."""
    if progress(lessons) == 100:
        return CourseStatus.COMPLETED
    started = {LessonStatus.COMPLETED, LessonStatus.IN_PROGRESS}
    if any(lesson.status in started for lesson in active_lessons(lessons)):
        return CourseStatus.IN_PROGRESS
    return CourseStatus.NOT_STARTED


def duration(lessons: Sequence[LessonState]) -> float:
    return sum(lesson.minutes for lesson in active_lessons(lessons))


def remaining(lessons: Sequence[LessonState]) -> float:
    """Estimated time remaining = durations of non-skipped, incomplete lessons."""
    return sum(lesson.minutes for lesson in active_lessons(lessons)
               if lesson.status != LessonStatus.COMPLETED)


@dataclass(frozen=True)
class LessonCounts:
    total: int
    completed: int
    remaining: int   # not-started + in-progress
    skipped: int


def lesson_counts(lessons: Sequence[LessonState]) -> LessonCounts:
    """F3 "Completed / remaining lessons; skipped lessons are counted separately"."""
    completed = sum(1 for lesson in lessons if lesson.status == LessonStatus.COMPLETED)
    skipped = sum(1 for lesson in lessons if lesson.status == LessonStatus.SKIPPED)
    return LessonCounts(total=len(lessons), completed=completed,
                        remaining=len(lessons) - completed - skipped, skipped=skipped)


# ---------- study time ----------

def study_minutes(sessions: Iterable[Session], day: date | None = None,
                  course_id: uuid.UUID | None = None) -> float:
    """Sum of session minutes, optionally for one day and/or one course."""
    return sum(s.minutes for s in sessions
               if (day is None or s.date == day)
               and (course_id is None or s.course_id == course_id))


def last_days(today: date, days: int) -> list[date]:
    """The last `days` calendar days ending today, oldest first."""
    return [today - timedelta(days=offset) for offset in range(days - 1, -1, -1)]


def weekly_activity(sessions: Sequence[Session], today: date, days: int = 7,
                    course_id: uuid.UUID | None = None) -> list[tuple[date, float]]:
    """F3 weekly activity: study minutes per day for the last 7 days (oldest → today)."""
    return [(day, study_minutes(sessions, day, course_id)) for day in last_days(today, days)]


def week_minutes(sessions: Sequence[Session], today: date,
                 course_id: uuid.UUID | None = None) -> float:
    """"This week" = the last 7 days including today (rolling, like the frontend)."""
    return sum(minutes for _, minutes in weekly_activity(sessions, today, 7, course_id))


@dataclass(frozen=True)
class DailyGoalProgress:
    goal_minutes: int
    today_minutes: float
    percent: float        # capped at 100
    minutes_left: int     # rounded up, never negative
    reached: bool


def daily_goal_progress(today_minutes: float, goal_minutes: int) -> DailyGoalProgress:
    """F3: today's progress = today's study minutes ÷ goal (frontend dailyGoal())."""
    percent = min(100.0, today_minutes / goal_minutes * 100)
    return DailyGoalProgress(
        goal_minutes=goal_minutes, today_minutes=today_minutes, percent=round(percent, 2),
        minutes_left=max(0, math.ceil(goal_minutes - today_minutes)), reached=percent >= 100)


def study_session_problem(minutes: float, day: date, today: date) -> str | None:
    """FR-3.1/3.2: why a study session can't be saved, or None. Same rules as the frontend's
    logSession(): at least 1 minute, at most a day (1440), not in the future."""
    if not math.isfinite(minutes) or minutes < 1:
        return "session_too_short"
    if minutes > 1440:
        return "session_too_long"
    if day > today:
        return "date_in_future"
    return None
