"""Database glue for the F5 planner: turns saved rows into planner_service inputs, runs the
pure `schedule()`, and writes the result back.

The one rule this file protects: tasks that are done or skipped are never deleted or changed
by re-planning (FR-5.4, FR-5.6). Only planned/missed rows are replaced.
"""

import uuid
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.structure import ordered_lessons, prerequisites_of
from app.core.errors import Conflict
from app.core.time import local_today, now_utc
from app.models import Course, LessonProgress, PlanTask, StudyPlan, Topic, User
from app.models.enums import LessonStatus, PlanTaskStatus
from app.services.planner_service import (
    KEPT_STATUSES,
    PlanLesson,
    RevisionRequest,
    ScheduleResult,
    Task,
    plan_health,
    schedule,
)


def revision_title(topic_name: str) -> str:
    return f"Revise: {topic_name}"   # same title as the frontend's revision tasks


async def load_plan(session: AsyncSession, user: User, course_id: uuid.UUID) -> StudyPlan | None:
    return await session.scalar(select(StudyPlan).where(
        StudyPlan.user_id == user.id, StudyPlan.course_id == course_id)
        .options(selectinload(StudyPlan.tasks)))


async def plan_id_for(session: AsyncSession, user: User, course_id: uuid.UUID) -> uuid.UUID | None:
    return await session.scalar(select(StudyPlan.id).where(
        StudyPlan.user_id == user.id, StudyPlan.course_id == course_id))


async def lesson_statuses(session: AsyncSession, user: User,
                          course: Course) -> dict[uuid.UUID, str]:
    ids = [lesson.id for lesson in ordered_lessons(course)]
    rows = await session.execute(select(LessonProgress.lesson_id, LessonProgress.status).where(
        LessonProgress.user_id == user.id, LessonProgress.lesson_id.in_(ids)))
    return dict(rows.all())


def as_task(row: PlanTask) -> Task:
    return Task(date=row.date, lesson_id=str(row.lesson_id) if row.lesson_id else None,
                revision_topic=str(row.revision_topic_id) if row.revision_topic_id else None,
                title=row.title, minutes=row.planned_minutes, status=row.status,
                long_session=row.long_session)


def mark_missed_rows(plan: StudyPlan, today: date) -> int:
    """FR-5.4: planned tasks from days that have ended become Missed. Returns how many."""
    count = 0
    for row in plan.tasks:
        if row.status == PlanTaskStatus.PLANNED and row.date < today:
            row.status = PlanTaskStatus.MISSED
            count += 1
    return count


def refresh_health(plan: StudyPlan, today: date) -> None:
    tasks = sorted((as_task(row) for row in plan.tasks), key=lambda t: t.date)
    health = plan_health(tasks, plan.deadline, today)
    plan.health, plan.shortfall_minutes = health.health, health.shortfall
    plan.finish_date = health.finish_date if plan.tasks else None


async def _topic_names(session: AsyncSession, course_id: uuid.UUID) -> dict[str, str]:
    rows = await session.execute(select(Topic.id, Topic.name).where(Topic.course_id == course_id))
    return {str(topic_id): name for topic_id, name in rows}


async def replan(session: AsyncSession, user: User, course: Course, plan: StudyPlan, *,
                 new_revisions: list[RevisionRequest] = ()) -> ScheduleResult:
    """Re-run the scheduler from today and save it. `course` must have its structure loaded."""
    today = local_today(user.timezone)
    mark_missed_rows(plan, today)
    statuses = await lesson_statuses(session, user, course)
    lessons = [PlanLesson(id=str(lesson.id), title=lesson.title,
                          minutes=lesson.duration_minutes,
                          status=statuses.get(lesson.id, LessonStatus.NOT_STARTED),
                          prerequisites=tuple(prerequisites_of(lesson)))
               for lesson in ordered_lessons(course)]
    # Revision requests live on as revision tasks: every revision task that isn't done or
    # skipped is requested again, so re-planning never drops one (FR-4.8).
    names = await _topic_names(session, course.id)
    revisions, seen = [], set()
    for row in plan.tasks:
        topic = str(row.revision_topic_id) if row.revision_topic_id else None
        if topic and row.status not in KEPT_STATUSES and topic not in seen and topic in names:
            seen.add(topic)
            revisions.append(RevisionRequest(topic=topic, source_lesson_id=str(row.lesson_id),
                                             title=revision_title(names[topic])))
    revisions += [r for r in new_revisions if r.topic not in seen]

    result = schedule(lessons, revisions, [as_task(row) for row in plan.tasks],
                      plan.availability, plan.start_date, plan.deadline, today, from_today=True)
    if result.error:
        raise Conflict(result.error, code="plan_not_possible")

    kept_rows = [row for row in plan.tasks if row.status in KEPT_STATUSES]
    new_rows = [PlanTask(date=t.date, title=t.title, planned_minutes=t.minutes, status=t.status,
                         long_session=t.long_session,
                         lesson_id=uuid.UUID(t.lesson_id) if t.lesson_id else None,
                         revision_topic_id=uuid.UUID(t.revision_topic) if t.revision_topic
                         else None) for t in result.tasks]
    # Same order as the frontend: kept tasks, then new ones, stable-sorted by date.
    ordered = sorted(kept_rows + new_rows, key=lambda row: row.date)
    for position, row in enumerate(ordered):
        row.position = position
    plan.tasks = ordered       # planned/missed rows not in the list are deleted (orphans)
    plan.generated_at = now_utc()
    refresh_health(plan, today)
    return result


async def replan_if_planned(session: AsyncSession, user: User, course: Course) -> None:
    """FR-5.5: keep an existing plan in step with skipped/un-skipped lessons."""
    plan = await load_plan(session, user, course.id)
    if plan is not None:
        await replan(session, user, course, plan)
