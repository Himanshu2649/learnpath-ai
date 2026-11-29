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

from app.api.access import get_course, my_course_ids
from app.api.structure import ordered_lessons, prerequisites_of
from app.core.errors import Conflict, NotFound
from app.core.time import local_today, now_utc
from app.models import (
    Course,
    LessonProgress,
    PlanTask,
    StudyPlan,
    StudyPlanCourse,
    Topic,
    User,
)
from app.models.enums import LessonStatus, PlanTaskStatus
from app.services.planner_service import (
    KEPT_STATUSES,
    PlanLesson,
    RevisionRequest,
    ScheduleResult,
    Task,
    plan_health,
    plan_staleness,
    schedule,
)


def revision_title(topic_name: str) -> str:
    return f"Revise: {topic_name}"   # same title as the frontend's revision tasks


PLAN_LOAD = (selectinload(StudyPlan.tasks), selectinload(StudyPlan.memberships))


async def load_plan(session: AsyncSession, user: User, course_id: uuid.UUID) -> StudyPlan | None:
    """The course's own (single-course) plan, if any."""
    return await session.scalar(select(StudyPlan).where(
        StudyPlan.user_id == user.id, StudyPlan.course_id == course_id).options(*PLAN_LOAD))


async def plan_containing(session: AsyncSession, user: User,
                          course_id: uuid.UUID) -> StudyPlan | None:
    """The ONE plan of yours that schedules this course (its own plan or your combined plan),
    found through study_plan_courses. The unique (user, course) row guarantees at most one."""
    return await session.scalar(
        select(StudyPlan).join(StudyPlanCourse, StudyPlanCourse.plan_id == StudyPlan.id)
        .where(StudyPlanCourse.user_id == user.id, StudyPlanCourse.course_id == course_id)
        .options(*PLAN_LOAD))


async def courses_in_other_plans(session: AsyncSession, user: User,
                                 plan_id: uuid.UUID | None) -> dict[uuid.UUID, uuid.UUID]:
    """{course_id: plan_id} for your courses that belong to a plan other than `plan_id`."""
    query = select(StudyPlanCourse.course_id, StudyPlanCourse.plan_id).where(
        StudyPlanCourse.user_id == user.id)
    if plan_id is not None:
        query = query.where(StudyPlanCourse.plan_id != plan_id)
    return dict((await session.execute(query)).all())


async def eligible_course_ids(session: AsyncSession, user: User,
                              plan_id: uuid.UUID | None) -> list[uuid.UUID]:
    """"All eligible courses" for a combined plan, in the frontend's order (creation date):
    your own courses plus tutor-shared ones you've started, minus courses already scheduled
    by another of your plans."""
    others = await courses_in_other_plans(session, user, plan_id)
    return [c for c in await my_course_ids(session, user) if c not in others]


async def lesson_statuses(session: AsyncSession, user: User,
                          courses: list[Course] | Course) -> dict[uuid.UUID, str]:
    courses = courses if isinstance(courses, list) else [courses]
    ids = [lesson.id for course in courses for lesson in ordered_lessons(course)]
    rows = await session.execute(select(LessonProgress.lesson_id, LessonProgress.status).where(
        LessonProgress.user_id == user.id, LessonProgress.lesson_id.in_(ids)))
    return dict(rows.all())


async def plan_courses(session: AsyncSession, user: User, plan: StudyPlan) -> list[Course]:
    """The courses a plan schedules, with structure loaded, in stored queue order
    (study_plan_courses.position). A deleted course has no row any more (ON DELETE CASCADE);
    a course you can no longer read (a tutor stopped sharing it) is left out until it's
    readable again, without losing its row."""
    courses = []
    for member in sorted(plan.memberships, key=lambda m: m.position):
        try:
            course, _ = await get_course(session, user, member.course_id, structure=True)
        except NotFound:
            continue
        courses.append(course)
    return courses


def set_members(plan: StudyPlan, user: User, course_ids: list[uuid.UUID]) -> None:
    """Make the plan's stored membership exactly `course_ids`, in that order. Rows for courses
    that stay are updated in place (no delete + re-insert, which the unique (user, course)
    constraint could trip over within one flush)."""
    wanted = {course_id: position for position, course_id in enumerate(course_ids)}
    for member in list(plan.memberships):
        if member.course_id not in wanted:
            plan.memberships.remove(member)          # delete-orphan: the row is deleted
        else:
            member.position = wanted.pop(member.course_id)
    for course_id, position in wanted.items():
        plan.memberships.append(StudyPlanCourse(course_id=course_id, user_id=user.id,
                                                position=position))


async def plan_lessons(session: AsyncSession, user: User,
                       courses: list[Course]) -> list[PlanLesson]:
    """Every lesson of the plan's courses, course by course, in path order."""
    statuses = await lesson_statuses(session, user, courses)
    return [PlanLesson(id=str(lesson.id), title=lesson.title, minutes=lesson.duration_minutes,
                       status=statuses.get(lesson.id, LessonStatus.NOT_STARTED),
                       prerequisites=tuple(prerequisites_of(lesson)))
            for course in courses for lesson in ordered_lessons(course)]


async def staleness(session: AsyncSession, user: User, plan: StudyPlan,
                    courses: list[Course] | None = None) -> list[str]:
    """FR-5.6 reasons the plan should be recalculated (empty = it's up to date). An "all
    courses" plan also reports `new_courses`: an eligible course that isn't in it yet. New
    courses never join silently; they're added when the learner recalculates."""
    courses = courses if courses is not None else await plan_courses(session, user, plan)
    reasons = plan_staleness(await plan_lessons(session, user, courses),
                             [as_task(row) for row in plan.tasks])
    if plan.course_mode == "all":
        members = {m.course_id for m in plan.memberships}
        if any(c not in members for c in await eligible_course_ids(session, user, plan.id)):
            reasons = sorted([*reasons, "new_courses"])
    return reasons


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


async def _topic_names(session: AsyncSession, courses: list[Course]) -> dict[str, str]:
    rows = await session.execute(select(Topic.id, Topic.name).where(
        Topic.course_id.in_([c.id for c in courses])))
    return {str(topic_id): name for topic_id, name in rows}


async def replan(session: AsyncSession, user: User, courses: list[Course] | Course,
                 plan: StudyPlan, *, new_revisions: list[RevisionRequest] = ()) -> ScheduleResult:
    """Re-run the scheduler from today and save it. Courses must have their structure loaded.
    One course for a per-course plan; several, in queue order, for a combined plan. They all
    share the plan's daily capacity, because they're scheduled as one queue."""
    courses = courses if isinstance(courses, list) else [courses]
    today = local_today(user.timezone)
    mark_missed_rows(plan, today)
    lessons = await plan_lessons(session, user, courses)
    # Revision requests live on as revision tasks: every revision task that isn't done or
    # skipped is requested again, so re-planning never drops one (FR-4.8).
    names = await _topic_names(session, courses)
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


async def load_combined_plan(session: AsyncSession, user: User) -> StudyPlan | None:
    return await session.scalar(select(StudyPlan).where(
        StudyPlan.user_id == user.id, StudyPlan.course_id.is_(None)).options(*PLAN_LOAD))


async def replan_if_planned(session: AsyncSession, user: User, course: Course) -> None:
    """FR-5.5: keep the plan that schedules this course in step with skipped/un-skipped
    lessons (its own plan or the combined plan: never both, see study_plan_courses)."""
    plan = await plan_containing(session, user, course.id)
    if plan is not None:
        await replan(session, user, await plan_courses(session, user, plan), plan)


async def plan_state(session: AsyncSession, user: User,
                     course: Course) -> tuple[uuid.UUID | None, bool]:
    """(the plan that schedules this course, does it need recalculating?) for course
    responses (FR-5.6)."""
    plan = await plan_containing(session, user, course.id)
    if plan is None:
        return None, False
    return plan.id, bool(await staleness(session, user, plan))


async def refresh_after_course_removed(session: AsyncSession, plan_id: uuid.UUID) -> None:
    """A course in this combined plan was deleted (its rows and tasks are already gone). With
    no courses left the plan is removed; otherwise it's re-planned for its learner, so health
    and the finish date are right and the queue positions are 0..n-1 again."""
    plan = await session.scalar(select(StudyPlan).where(StudyPlan.id == plan_id)
                                .options(*PLAN_LOAD))
    if plan is None:
        return
    if not plan.memberships:
        await session.delete(plan)
        return
    learner = await session.get(User, plan.user_id)
    set_members(plan, learner, [m.course_id for m in sorted(plan.memberships,
                                                             key=lambda m: m.position)])
    await replan(session, learner, await plan_courses(session, learner, plan), plan)
