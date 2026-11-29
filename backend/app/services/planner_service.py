"""F5 study planner as pure functions. Mirrors `validatePlan`, `schedule` and `planHealth` in
src/domain.js (verified by the parity fixtures).

PRD F5 scheduling algorithm:
 1. Build the task queue from remaining lessons in path order; put revision tasks right after
    the lesson that introduces their topic.
 2. For each day from the start date, if the day has available minutes, add tasks from the
    queue while they fit within the day's capacity. A task longer than any single day's
    capacity is placed alone on the next available day and flagged Long session.
 3. Never schedule a lesson before its prerequisites.
 4. Stop when the queue is empty. If the last task's date is after the deadline, the plan is
    At risk; show the shortfall and offer: increase daily time, extend the deadline, or skip
    more content.

How "keep completed work" works (FR-5.4 reschedule, FR-5.6 recalculate): tasks that are already
done or skipped are *kept* exactly as they are and still use up their day's minutes; every
other task (planned or missed) is rebuilt from today. A lesson is never queued twice, because
completed/skipped lessons and lessons with a done task are excluded from the queue.
"""

import math
from collections.abc import Hashable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta

from app.models.enums import LessonStatus, PlanHealth, PlanTaskStatus

WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")   # date.weekday() order
REVISION_MINUTES = 15          # frontend: revision tasks are 15 minutes
MAX_DAYS_AHEAD = 3660          # frontend's dayGuard: stop looking after ~10 years
HEALTH_LABELS = {PlanHealth.ON_TRACK: "On track", PlanHealth.AT_RISK: "At risk",
                 PlanHealth.BEHIND: "Behind"}
KEPT_STATUSES = {PlanTaskStatus.DONE, PlanTaskStatus.SKIPPED}
CYCLE_ERROR = "A prerequisite is missing or circular. Fix the learning path before planning."


@dataclass(frozen=True)
class PlanLesson:
    id: Hashable
    title: str
    minutes: float
    status: str                          # this learner's lesson status
    prerequisites: tuple[Hashable, ...] = ()


@dataclass(frozen=True)
class RevisionRequest:
    """FR-4.8 "Add revision to plan": revise `topic` after `source_lesson_id`."""

    topic: Hashable
    source_lesson_id: Hashable
    title: str


@dataclass(frozen=True)
class Task:
    date: date
    lesson_id: Hashable | None
    revision_topic: Hashable | None
    title: str
    minutes: float
    status: str = PlanTaskStatus.PLANNED
    long_session: bool = False


@dataclass(frozen=True)
class ScheduleResult:
    kept: list[Task] = field(default_factory=list)    # done/skipped tasks, unchanged
    tasks: list[Task] = field(default_factory=list)   # newly scheduled tasks, in order
    shortfall: float = 0.0                            # minutes scheduled after the deadline
    finish_date: date | None = None
    health: PlanHealth = PlanHealth.ON_TRACK
    error: str = ""


def capacity(availability: Mapping[str, float], day: date) -> float:
    return float(availability.get(WEEKDAYS[day.weekday()], 0) or 0)


def validate_plan(start: date | None, deadline: date | None,
                  availability: Mapping[str, float]) -> str:
    """FR-5.1. Returns "" when valid, else the same message the frontend shows."""
    if not start or not deadline:
        return "Choose a start date and a deadline."
    if deadline < start:
        return "The deadline must be on or after the start date."
    values = [availability.get(day, 0) for day in WEEKDAYS]
    if any(not isinstance(v, int | float) or v < 0 or v > 1440 for v in values):
        return "Daily availability must be between 0 and 1,440 minutes."
    if not any(v > 0 for v in values):
        return "Add study time to at least one weekday."
    return ""


def schedule(lessons: Sequence[PlanLesson], revisions: Sequence[RevisionRequest],
             existing: Iterable[Task], availability: Mapping[str, float], start: date,
             deadline: date, today: date, from_today: bool = True) -> ScheduleResult:
    """Rebuild a plan. `lessons` must be in path order; `existing` is the current plan."""
    error = validate_plan(start, deadline, availability)
    if error:
        return ScheduleResult(error=error, health=PlanHealth.AT_RISK)

    kept = [task for task in existing if task.status in KEPT_STATUSES]
    done_lessons = {t.lesson_id for t in kept if t.revision_topic is None}
    done_revisions = {t.revision_topic for t in kept if t.revision_topic is not None}
    finished = {LessonStatus.COMPLETED, LessonStatus.SKIPPED}

    # 1. Queue: remaining lessons in path order, each followed by its revision tasks.
    queue: list[tuple[Task, tuple[Hashable, ...]]] = []
    for lesson in lessons:
        if lesson.status not in finished and lesson.id not in done_lessons:
            queue.append((Task(start, lesson.id, None, lesson.title, lesson.minutes),
                          tuple(lesson.prerequisites)))
        for revision in revisions:
            if revision.source_lesson_id == lesson.id and revision.topic not in done_revisions:
                queue.append((Task(start, lesson.id, revision.topic, revision.title,
                                   REVISION_MINUTES), (lesson.id,)))

    biggest_day = max(float(availability.get(day, 0) or 0) for day in WEEKDAYS)
    cursor = today if from_today and today > start else start
    used: dict[date, float] = {}
    for task in kept:
        if task.status != PlanTaskStatus.SKIPPED:   # done work still fills its day
            used[task.date] = used.get(task.date, 0) + task.minutes
    placed = {lesson.id for lesson in lessons if lesson.status in finished} | done_lessons

    scheduled: list[Task] = []
    pending = list(queue)
    while pending:
        # 3. The first queued task whose prerequisites are all placed (path order otherwise).
        index = next((i for i, (_, prereqs) in enumerate(pending)
                      if all(p in placed for p in prereqs)), None)
        if index is None:   # like the frontend, report what was placed before the cycle
            return ScheduleResult(kept=kept, tasks=scheduled, error=CYCLE_ERROR,
                                  health=PlanHealth.AT_RISK)
        task, _ = pending.pop(index)
        # 2. Walk forward from the cursor to the first day this task fits. The cursor never
        #    moves back, so a task can't land before anything scheduled earlier.
        for _ in range(MAX_DAYS_AHEAD):
            day_capacity, filled = capacity(availability, cursor), used.get(cursor, 0)
            long = task.minutes > biggest_day
            fits = filled == 0 if long else filled + task.minutes <= day_capacity
            if day_capacity > 0 and fits:
                status = PlanTaskStatus.MISSED if cursor < today else PlanTaskStatus.PLANNED
                scheduled.append(replace(task, date=cursor, status=status, long_session=long))
                used[cursor] = filled + task.minutes
                if task.revision_topic is None:
                    placed.add(task.lesson_id)
                break
            cursor += timedelta(days=1)

    # 4. Feasibility
    shortfall = sum(t.minutes for t in scheduled if t.date > deadline)
    if shortfall:
        health = PlanHealth.AT_RISK
    elif any(t.status == PlanTaskStatus.MISSED for t in scheduled):
        health = PlanHealth.BEHIND
    else:
        health = PlanHealth.ON_TRACK
    return ScheduleResult(kept=kept, tasks=scheduled, shortfall=shortfall,
                          finish_date=scheduled[-1].date if scheduled else today, health=health)


@dataclass(frozen=True)
class Health:
    health: PlanHealth
    shortfall: float
    finish_date: date

    @property
    def label(self) -> str:
        return HEALTH_LABELS[self.health]


def plan_health(tasks: Sequence[Task], deadline: date, today: date) -> Health:
    """FR-5.8 plan health of a saved plan (frontend planHealth()). `tasks` sorted by date."""
    active = [t for t in tasks if t.status not in KEPT_STATUSES]
    shortfall = sum(t.minutes for t in active if t.date > deadline)
    if shortfall:
        health = PlanHealth.AT_RISK
    elif any(t.date < today for t in active):
        health = PlanHealth.BEHIND
    else:
        health = PlanHealth.ON_TRACK
    return Health(health, shortfall, tasks[-1].date if tasks else today)


def mark_missed(tasks: Iterable[Task], today: date) -> list[Task]:
    """FR-5.4: a planned task whose day has ended (date before today) becomes Missed."""
    return [replace(t, status=PlanTaskStatus.MISSED)
            if t.status == PlanTaskStatus.PLANNED and t.date < today else t for t in tasks]


def week_of(day: date) -> list[date]:
    """Monday → Sunday of `day`'s week (the frontend planner's week view)."""
    monday = day - timedelta(days=day.weekday())
    return [monday + timedelta(days=i) for i in range(7)]


@dataclass(frozen=True)
class WeekSummary:
    start: date
    end: date
    planned_minutes: float
    done_minutes: float


def week_summary(tasks: Iterable[Task], today: date) -> WeekSummary:
    """FR-5.8 "minutes of planned vs. completed work this week" (skipped tasks excluded)."""
    days = set(week_of(today))
    weekly = [t for t in tasks if t.date in days and t.status != PlanTaskStatus.SKIPPED]
    return WeekSummary(min(days), max(days), sum(t.minutes for t in weekly),
                       sum(t.minutes for t in weekly if t.status == PlanTaskStatus.DONE))


@dataclass(frozen=True)
class AtRiskOptions:
    """F5 step 4: the three ways out of an At risk plan, with concrete numbers."""

    extra_minutes_per_study_day: int | None   # increase daily time
    suggested_deadline: date                  # extend the deadline
    minutes_to_skip: float                    # skip more content


def at_risk_options(shortfall: float, finish_date: date, availability: Mapping[str, float],
                    start: date, deadline: date, today: date) -> AtRiskOptions:
    first = max(start, today)
    study_days = sum(1 for n in range((deadline - first).days + 1)
                     if capacity(availability, first + timedelta(days=n)) > 0)
    return AtRiskOptions(
        extra_minutes_per_study_day=math.ceil(shortfall / study_days) if study_days else None,
        suggested_deadline=finish_date, minutes_to_skip=shortfall)


def plan_staleness(lessons: Sequence[PlanLesson], tasks: Iterable[Task]) -> list[str]:
    """FR-5.6: why a saved plan no longer matches its courses (empty = up to date). The API
    reports these so the client can *ask* the learner to recalculate, as the PRD describes.

    - durations_changed: an open task's minutes differ from the lesson's current estimate
      (e.g. the course level changed, so every paceFactor did);
    - new_lessons: a remaining lesson has no task at all (added or regenerated lessons);
    - lessons_finished: an open task is for a lesson that's now completed or skipped.
    """
    finished = {LessonStatus.COMPLETED, LessonStatus.SKIPPED}
    by_id = {lesson.id: lesson for lesson in lessons}
    lesson_tasks = [t for t in tasks if t.revision_topic is None and t.lesson_id is not None]
    planned = {t.lesson_id for t in lesson_tasks if t.status != PlanTaskStatus.SKIPPED}
    reasons = set()
    for task in lesson_tasks:
        lesson = by_id.get(task.lesson_id)
        if lesson is None or task.status in KEPT_STATUSES:
            continue
        if lesson.status in finished:
            reasons.add("lessons_finished")
        elif abs(task.minutes - lesson.minutes) > 0.01:
            reasons.add("durations_changed")
    if any(lesson.status not in finished and lesson.id not in planned for lesson in lessons):
        reasons.add("new_lessons")
    return sorted(reasons)
