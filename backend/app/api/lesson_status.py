"""Changing a learner's lesson status: complete, skip, un-skip (F3, FR-5.5, FR-5.7).

Shared by PATCH /api/lessons/{id} and PATCH /api/plan-tasks/{id}, so completing a lesson from
the planner follows exactly the same rules as completing it from the lesson page.
"""

import uuid

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.access import progress_by_lesson
from app.api.planning import replan_if_planned
from app.api.structure import prerequisites_of
from app.core.errors import Conflict
from app.core.time import local_today, now_utc
from app.models import ActivityEvent, Course, Lesson, LessonProgress, PlanTask, StudyPlan, User
from app.models.enums import ActivityType, LessonStatus, PlanTaskStatus


async def progress_row(session: AsyncSession, user: User, lesson: Lesson) -> LessonProgress:
    row = (await progress_by_lesson(session, user.id, [lesson.id])).get(lesson.id)
    if row is None:
        row = LessonProgress(user_id=user.id, lesson_id=lesson.id,
                             status=LessonStatus.NOT_STARTED)
        session.add(row)
    return row


async def set_status(session: AsyncSession, user: User, course: Course, lesson: Lesson,
                      new: LessonStatus) -> LessonProgress:
    row = await progress_row(session, user, lesson)
    old = row.status
    if new == old:
        return row  # idempotent: no duplicate "lesson completed" events

    if new == LessonStatus.COMPLETED:
        if old == LessonStatus.SKIPPED:
            raise Conflict("Un-skip this lesson before completing it", code="lesson_skipped")
        # Same rule as isAvailable() in src/domain.js: each prerequisite is completed or skipped.
        prereq_ids = [uuid.UUID(i) for i in prerequisites_of(lesson)]
        done = {LessonStatus.COMPLETED, LessonStatus.SKIPPED}
        progress = await progress_by_lesson(session, user.id, prereq_ids)
        pending = [i for i in prereq_ids if (progress.get(i) and progress[i].status) not in done]
        if pending:
            raise Conflict("Complete the prerequisite lessons first",
                           code="prerequisites_incomplete", details=[str(i) for i in pending])
        today = local_today(user.timezone)
        row.completed_at, row.completed_on = now_utc(), today
        # F3 "Recent history" + active day for streaks
        session.add(ActivityEvent(user_id=user.id, course_id=course.id,
                                  type=ActivityType.LESSON_COMPLETED, ref_id=lesson.id,
                                  title=lesson.title, local_date=today))
        # FR-5.7: completing a lesson anywhere marks its plan task Done.
        user_plans = select(StudyPlan.id).where(StudyPlan.user_id == user.id)
        await session.execute(
            update(PlanTask)
            .where(PlanTask.plan_id.in_(user_plans), PlanTask.lesson_id == lesson.id,
                   PlanTask.revision_topic_id.is_(None))
            .values(status=PlanTaskStatus.DONE))
    elif old == LessonStatus.COMPLETED:
        row.completed_at = row.completed_on = None

    if new == LessonStatus.SKIPPED:
        # FR-5.5 "Skip — I already know this" is reversible: remember the old status.
        row.previous_status, row.suggested_skip = old, False
    elif old == LessonStatus.SKIPPED:
        row.previous_status = None
    row.status = new
    if LessonStatus.SKIPPED in (old, new):
        # FR-5.5: a skipped lesson leaves the plan; un-skipping puts it back. Re-plan from
        # today (like the frontend's setSkipped), keeping done tasks.
        await replan_if_planned(session, user, course)
    return row
