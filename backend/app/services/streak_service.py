"""F3 active days and streaks as pure functions. Mirrors `streaks(state, today, courseId)` in
src/domain.js.

PRD rules:
- Active day: a local calendar day with ≥ 10 study minutes, or at least one completed lesson,
  or a quiz attempt.
- Current streak: consecutive active days ending today, or ending yesterday if today is not
  yet active (so the streak doesn't "break" in the morning before you've studied).
- Longest streak: the longest run of consecutive active days ever.
All dates are the learner's *local* dates (FR-3.5); callers convert using the stored time zone.
"""

import uuid
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta

from app.services.progress_service import Session
from app.services.rules import RULES

NEW_STREAK_MESSAGE = "New streak started — keep going!"   # FR-3.6, same text as the frontend
KEEP_GOING_MESSAGE = "Keep showing up for yourself."


@dataclass(frozen=True)
class DatedEvent:
    """A completed lesson (activity event) or a quiz attempt, on a local date."""

    date: date
    course_id: uuid.UUID | None = None


@dataclass(frozen=True)
class Streaks:
    current: int
    longest: int
    dates: frozenset[date]   # every active day

    @property
    def message(self) -> str:
        return KEEP_GOING_MESSAGE if self.current else NEW_STREAK_MESSAGE


def active_days(sessions: Iterable[Session], lesson_events: Iterable[DatedEvent],
                attempts: Iterable[DatedEvent],
                course_id: uuid.UUID | None = None) -> set[date]:
    def wanted(item_course: uuid.UUID | None) -> bool:
        return course_id is None or item_course == course_id

    daily: dict[date, float] = defaultdict(float)
    for session in sessions:
        if wanted(session.course_id):
            daily[session.date] += session.minutes
    dates = {day for day, minutes in daily.items() if minutes >= RULES["active_day_minutes"]}
    dates.update(e.date for e in lesson_events if wanted(e.course_id))
    dates.update(a.date for a in attempts if wanted(a.course_id))
    return dates


def streaks(sessions: Iterable[Session], lesson_events: Iterable[DatedEvent],
            attempts: Iterable[DatedEvent], today: date,
            course_id: uuid.UUID | None = None) -> Streaks:
    dates = active_days(sessions, lesson_events, attempts, course_id)

    longest = run = 0
    previous: date | None = None
    for day in sorted(d for d in dates if d <= today):
        run = run + 1 if previous is not None and previous + timedelta(days=1) == day else 1
        longest = max(longest, run)
        previous = day

    current = 0
    cursor = today if today in dates else today - timedelta(days=1)
    while cursor in dates:
        current += 1
        cursor -= timedelta(days=1)
    return Streaks(current=current, longest=longest, dates=frozenset(dates))
