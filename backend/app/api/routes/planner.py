"""F5 endpoints (PRD §15):

    POST  /api/courses/{course_id}/study-plan          create or recalculate (FR-5.1/5.3/5.6)
    GET   /api/study-plans/{plan_id}?view=day|week      plan, health, tasks (FR-5.2, FR-5.8)
    PATCH /api/plan-tasks/{task_id}                     mark done or skipped (FR-5.5, FR-5.7)
    POST  /api/study-plans/{plan_id}/reschedule-missed  move missed tasks forward (FR-5.4)
    POST  /api/study-plans/{plan_id}/revision-tasks     add weak-topic revision (FR-4.8)

A plan belongs to one learner and one course; only that learner can see or change it.
"""

import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, Query
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.access import get_course
from app.api.lesson_status import set_status
from app.api.planning import (
    as_task,
    lesson_statuses,
    load_plan,
    mark_missed_rows,
    refresh_health,
    replan,
    revision_title,
)
from app.api.structure import ordered_lessons
from app.core.deps import CurrentUser, SessionDep
from app.core.errors import Conflict, NotFound, Unprocessable
from app.core.time import local_today
from app.models import (
    ActivityEvent,
    LearnerProfile,
    LessonTopic,
    PlanTask,
    StudyPlan,
    Topic,
    User,
)
from app.models.enums import ActivityType, LessonStatus, PlanHealth, PlanTaskStatus
from app.schemas.planner import (
    AtRiskOptionsOut,
    PlanOut,
    PlanSettings,
    PlanTaskUpdate,
    RescheduleOut,
    RevisionTaskCreate,
    TaskOut,
    WeekOut,
)
from app.services.planner_service import (
    HEALTH_LABELS,
    RevisionRequest,
    at_risk_options,
    validate_plan,
    week_of,
    week_summary,
)

router = APIRouter(prefix="/api", tags=["planner"])


def _plan_event(user: User, plan: StudyPlan, title: str) -> ActivityEvent:
    return ActivityEvent(user_id=user.id, course_id=plan.course_id,
                         type=ActivityType.PLAN_RESCHEDULED, ref_id=plan.id, title=title,
                         local_date=local_today(user.timezone))


def plan_out(plan: StudyPlan, today: date, view: str = "all",
             day: date | None = None) -> PlanOut:
    tasks = sorted(plan.tasks, key=lambda row: row.position)
    week = week_summary([as_task(row) for row in tasks], today)
    if view == "day":
        tasks = [row for row in tasks if row.date == (day or today)]
    elif view == "week":
        days = set(week_of(day or today))
        tasks = [row for row in tasks if row.date in days]
    options = None
    if plan.health == PlanHealth.AT_RISK and plan.finish_date:
        found = at_risk_options(plan.shortfall_minutes, plan.finish_date, plan.availability,
                                plan.start_date, plan.deadline, today)
        options = AtRiskOptionsOut(increase_daily_time=found.extra_minutes_per_study_day,
                                   extend_deadline=found.suggested_deadline,
                                   skip_content_minutes=found.minutes_to_skip)
    return PlanOut(
        id=plan.id, course_id=plan.course_id, start_date=plan.start_date, deadline=plan.deadline,
        availability=plan.availability, today=today, health=plan.health,
        health_label=HEALTH_LABELS[PlanHealth(plan.health)],
        shortfall_minutes=plan.shortfall_minutes, finish_date=plan.finish_date,
        at_risk_options=options, this_week=WeekOut(**vars(week)),
        generated_at=plan.generated_at, view=view,
        tasks=[TaskOut(id=r.id, date=r.date, lesson_id=r.lesson_id,
                       revision_topic_id=r.revision_topic_id, title=r.title,
                       planned_minutes=r.planned_minutes, status=r.status,
                       long_session=r.long_session) for r in tasks])


async def _own_plan(session, user: User, plan_id: uuid.UUID) -> StudyPlan:
    plan = await session.scalar(select(StudyPlan).where(StudyPlan.id == plan_id)
                                .options(selectinload(StudyPlan.tasks)))
    if plan is None or plan.user_id != user.id:   # someone else's plan looks like none
        raise NotFound("Study plan not found")
    return plan


@router.post("/courses/{course_id}/study-plan", response_model=PlanOut)
async def create_or_recalculate(course_id: uuid.UUID, body: PlanSettings, user: CurrentUser,
                                session: SessionDep) -> PlanOut:
    """Build a plan, or recalculate it with new settings. Recalculating keeps every done and
    skipped task and rebuilds the rest from today (FR-5.6), like the frontend's recalc()."""
    course, _ = await get_course(session, user, course_id, structure=True)
    availability = (body.availability.model_dump() if body.availability else
                    await session.scalar(select(LearnerProfile.availability)
                                         .where(LearnerProfile.user_id == user.id)))
    error = validate_plan(body.start_date, body.deadline, availability)   # FR-5.1
    if error:
        raise Unprocessable(error, details=[{"loc": ["body"], "msg": error,
                                             "type": "invalid_plan"}])

    plan = await load_plan(session, user, course.id)
    created = plan is None
    if created:
        plan = StudyPlan(user_id=user.id, course_id=course.id, tasks=[],
                         start_date=body.start_date, deadline=body.deadline,
                         availability=availability)
        session.add(plan)
    plan.start_date, plan.deadline, plan.availability = (body.start_date, body.deadline,
                                                         availability)
    await replan(session, user, course, plan)
    await session.flush()
    session.add(_plan_event(user, plan, "Study plan generated" if created
                            else "Future study plan recalculated"))
    await session.commit()
    return plan_out(plan, local_today(user.timezone))


@router.get("/study-plans/{plan_id}", response_model=PlanOut)
async def get_plan(plan_id: uuid.UUID, user: CurrentUser, session: SessionDep,
                   view: Literal["all", "day", "week"] = "all",
                   day: date | None = Query(default=None, alias="date",
                                            description="Day or week to show; default today"),
                   ) -> PlanOut:
    plan = await _own_plan(session, user, plan_id)
    today = local_today(user.timezone)
    if mark_missed_rows(plan, today):   # FR-5.4: tasks not done by the end of their day
        refresh_health(plan, today)
        await session.commit()
    else:
        refresh_health(plan, today)
    return plan_out(plan, today, view, day)


@router.patch("/plan-tasks/{task_id}", response_model=PlanOut)
async def update_task(task_id: uuid.UUID, body: PlanTaskUpdate, user: CurrentUser,
                      session: SessionDep) -> PlanOut:
    plan_id = await session.scalar(select(PlanTask.plan_id).where(PlanTask.id == task_id))
    if plan_id is None:
        raise NotFound("Plan task not found")
    plan = await _own_plan(session, user, plan_id)
    task = next(row for row in plan.tasks if row.id == task_id)
    course, _ = await get_course(session, user, plan.course_id, structure=True)
    lesson = next((x for x in ordered_lessons(course) if x.id == task.lesson_id), None)

    if task.revision_topic_id is None:
        # A lesson task follows the lesson: done = complete the lesson (prerequisites checked,
        # FR-5.7 marks this task done); skipped = "Skip — I already know this" (FR-5.5).
        new = LessonStatus.COMPLETED if body.status == "done" else LessonStatus.SKIPPED
        await set_status(session, user, course, lesson, new)
    elif body.status == "done":
        source_status = (await lesson_statuses(session, user, course)).get(lesson.id)
        if source_status not in (LessonStatus.COMPLETED, LessonStatus.SKIPPED):
            raise Conflict("Complete or skip the source lesson before its revision",
                           code="source_lesson_incomplete")
        task.status = PlanTaskStatus.DONE
        session.add(_plan_event(user, plan, f"Revision completed: {task.title}"))
    else:
        task.status = PlanTaskStatus.SKIPPED

    await session.flush()
    plan = await load_plan(session, user, course.id)   # re-read: set_status may have re-planned
    refresh_health(plan, local_today(user.timezone))
    await session.commit()
    return plan_out(plan, local_today(user.timezone))


@router.post("/study-plans/{plan_id}/reschedule-missed", response_model=RescheduleOut)
async def reschedule_missed(plan_id: uuid.UUID, user: CurrentUser,
                            session: SessionDep) -> RescheduleOut:
    """FR-5.4: re-run the algorithm from today for all incomplete tasks. Done and skipped tasks
    stay where they are; every other lesson appears exactly once in the new plan."""
    plan = await _own_plan(session, user, plan_id)
    course, _ = await get_course(session, user, plan.course_id, structure=True)
    mark_missed_rows(plan, local_today(user.timezone))
    missed = sum(1 for row in plan.tasks if row.status == PlanTaskStatus.MISSED)
    await replan(session, user, course, plan)
    if missed:
        session.add(_plan_event(user, plan, f"{missed} missed task"
                                f"{'' if missed == 1 else 's'} rescheduled"))
    await session.commit()
    return RescheduleOut(**plan_out(plan, local_today(user.timezone)).model_dump(),
                         rescheduled=missed)


@router.post("/study-plans/{plan_id}/revision-tasks", response_model=PlanOut, status_code=201)
async def add_revision_task(plan_id: uuid.UUID, body: RevisionTaskCreate, user: CurrentUser,
                            session: SessionDep) -> PlanOut:
    """FR-4.8 "Add revision to plan": a 15-minute revision task right after the first lesson
    (in path order) tagged with the topic."""
    plan = await _own_plan(session, user, plan_id)
    course, _ = await get_course(session, user, plan.course_id, structure=True)
    topic = await session.get(Topic, body.topic_id)
    if topic is None or topic.course_id != course.id:
        raise Unprocessable("Topic not found in this course", details=[
            {"loc": ["body", "topic_id"], "msg": "Topic not found", "type": "unknown_topic"}])
    if any(row.revision_topic_id == topic.id and row.status not in ("done", "skipped")
           for row in plan.tasks):
        raise Conflict("This revision is already in your plan", code="revision_exists")
    tagged = set(await session.scalars(select(LessonTopic.lesson_id)
                                       .where(LessonTopic.topic_id == topic.id)))
    source = next((x for x in ordered_lessons(course) if x.id in tagged), None)
    if source is None:
        raise Unprocessable("No lesson is tagged with this topic", details=[
            {"loc": ["body", "topic_id"], "msg": "No lesson has this topic",
             "type": "no_lesson_for_topic"}])
    await replan(session, user, course, plan, new_revisions=[RevisionRequest(
        topic=str(topic.id), source_lesson_id=str(source.id), title=revision_title(topic.name))])
    session.add(_plan_event(user, plan, f"Revision added: {topic.name}"))
    await session.commit()
    return plan_out(plan, local_today(user.timezone))
