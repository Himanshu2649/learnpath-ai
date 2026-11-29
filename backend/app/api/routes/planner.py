"""F5 endpoints (PRD §15):

    POST  /api/courses/{course_id}/study-plan          create or recalculate (FR-5.1/5.3/5.6)
    GET   /api/study-plans/{plan_id}?view=day|week      plan, health, tasks (FR-5.2, FR-5.8)
    PATCH /api/plan-tasks/{task_id}                     mark done or skipped (FR-5.5, FR-5.7)
    POST  /api/study-plans/{plan_id}/reschedule-missed  move missed tasks forward (FR-5.4)
    POST  /api/study-plans/{plan_id}/revision-tasks     add weak-topic revision (FR-4.8)

    POST   /api/study-plans                            combined plan over several courses
    GET    /api/study-plans                            your plans (find them after a reload)
    DELETE /api/study-plans/{plan_id}                  remove a plan (progress is kept)

A plan belongs to one learner; only that learner can see or change it. The courses it schedules
are its rows in study_plan_courses: one row for a single-course plan, several (in queue order)
for a combined plan. A course is in at most one of your plans, so no lesson is planned twice.
"""

import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, Query, Response, status
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from app.api.access import get_course, my_course_ids
from app.api.lesson_status import set_status
from app.api.planning import (
    PLAN_LOAD,
    as_task,
    courses_in_other_plans,
    lesson_statuses,
    load_combined_plan,
    load_plan,
    mark_missed_rows,
    plan_courses,
    refresh_health,
    replan,
    revision_title,
    set_members,
    staleness,
)
from app.api.structure import ordered_lessons
from app.core.deps import CurrentUser, SessionDep
from app.core.errors import Conflict, NotFound, Unprocessable
from app.core.time import local_today
from app.models import (
    ActivityEvent,
    Course,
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
    CombinedPlanOut,
    CombinedPlanSettings,
    PlanOut,
    PlanSettings,
    PlanSummary,
    PlanTaskUpdate,
    RescheduleOut,
    RevisionTaskCreate,
    TaskOut,
    WeekOut,
)
from app.services.planner_service import (
    HEALTH_LABELS,
    KEPT_STATUSES,
    RevisionRequest,
    at_risk_options,
    validate_plan,
    week_of,
    week_summary,
)

router = APIRouter(prefix="/api")


def _plan_event(user: User, plan: StudyPlan, title: str) -> ActivityEvent:
    return ActivityEvent(user_id=user.id, course_id=plan.course_id,
                         type=ActivityType.PLAN_RESCHEDULED, ref_id=plan.id, title=title,
                         local_date=local_today(user.timezone))


async def plan_out(session, user: User, plan: StudyPlan, courses: list[Course], today: date,
                   view: str = "all", day: date | None = None) -> PlanOut:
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
    course_of = {lesson.id: c.id for c in courses for lesson in ordered_lessons(c)}
    reasons = await staleness(session, user, plan, courses)
    return PlanOut(
        id=plan.id, course_id=plan.course_id, course_ids=[c.id for c in courses],
        combined=plan.course_id is None, course_mode=plan.course_mode,
        start_date=plan.start_date, deadline=plan.deadline,
        availability=plan.availability, today=today, health=plan.health,
        health_label=HEALTH_LABELS[PlanHealth(plan.health)],
        shortfall_minutes=plan.shortfall_minutes, finish_date=plan.finish_date,
        at_risk_options=options, this_week=WeekOut(**vars(week)),
        generated_at=plan.generated_at, needs_recalculation=bool(reasons),
        recalculation_reasons=reasons, view=view,
        tasks=[TaskOut(id=r.id, course_id=course_of.get(r.lesson_id), date=r.date,
                       lesson_id=r.lesson_id, revision_topic_id=r.revision_topic_id,
                       title=r.title, planned_minutes=r.planned_minutes, status=r.status,
                       long_session=r.long_session) for r in tasks])


async def _own_plan(session, user: User, plan_id: uuid.UUID) -> StudyPlan:
    plan = await session.scalar(select(StudyPlan).where(StudyPlan.id == plan_id)
                                .options(*PLAN_LOAD))
    if plan is None or plan.user_id != user.id:   # someone else's plan looks like none
        raise NotFound("Study plan not found")
    return plan


async def _validated_availability(session, user: User, body: PlanSettings) -> dict:
    availability = (body.availability.model_dump() if body.availability else
                    await session.scalar(select(LearnerProfile.availability)
                                         .where(LearnerProfile.user_id == user.id)))
    error = validate_plan(body.start_date, body.deadline, availability)   # FR-5.1
    if error:
        raise Unprocessable(error, details=[{"loc": ["body"], "msg": error,
                                             "type": "invalid_plan"}])
    return availability


async def _save_plan(session, user: User, plan: StudyPlan, courses: list[Course],
                     body: PlanSettings, availability: dict, created: bool) -> StudyPlan:
    plan.start_date, plan.deadline, plan.availability = (body.start_date, body.deadline,
                                                         availability)
    await replan(session, user, courses, plan)       # the one scheduler, for every plan kind
    await session.flush()
    session.add(_plan_event(user, plan, "Study plan generated" if created
                            else "Future study plan recalculated"))
    return plan


def _in_other_plan(conflicts: dict[uuid.UUID, uuid.UUID]) -> Conflict:
    return Conflict("A course you chose is already in another of your study plans",
                    code="course_in_other_plan",
                    details={"courses": [{"course_id": str(c), "plan_id": str(p)}
                                         for c, p in conflicts.items()]})


async def _race_safe(session, work):
    """Run a plan write; if the database refuses it because a simultaneous request planned the
    same course a moment ago (unique (user, course) row, or the one-combined-plan index), roll
    everything back and answer 409. The refusal can come from any flush, not only the final
    commit, so the whole write is inside the try."""
    try:
        return await work
    except IntegrityError:
        await session.rollback()
        raise Conflict("Your plans changed at the same moment; reload and try again",
                       code="conflict") from None


@router.post("/courses/{course_id}/study-plan", response_model=PlanOut)
async def create_or_recalculate(course_id: uuid.UUID, body: PlanSettings, user: CurrentUser,
                                session: SessionDep) -> PlanOut:
    """Build a plan, or recalculate it with new settings. Recalculating keeps every done and
    skipped task and rebuilds the rest from today (FR-5.6), like the frontend's recalc().
    A course your combined plan already schedules gets 409 course_in_other_plan."""
    return await _race_safe(session, _single_plan(course_id, body, user, session))


async def _single_plan(course_id: uuid.UUID, body: PlanSettings, user: User,
                       session) -> PlanOut:
    course, _ = await get_course(session, user, course_id, structure=True)
    availability = await _validated_availability(session, user, body)
    plan = await load_plan(session, user, course.id)
    if plan is None:
        others = await courses_in_other_plans(session, user, None)
        if course.id in others:
            raise _in_other_plan({course.id: others[course.id]})
        plan = StudyPlan(user_id=user.id, course_id=course.id, course_mode="course", tasks=[],
                         memberships=[], start_date=body.start_date, deadline=body.deadline,
                         availability=availability)
        set_members(plan, user, [course.id])
        session.add(plan)
        created = True
    else:
        created = False
    plan = await _save_plan(session, user, plan, [course], body, availability, created)
    await session.commit()
    return await plan_out(session, user, plan, [course], local_today(user.timezone))


async def _move_into(session, user: User, combined: StudyPlan,
                     conflicts: dict[uuid.UUID, uuid.UUID]) -> list[uuid.UUID]:
    """"Move with history": each course's single-course plan hands its done and skipped tasks
    to the combined plan, then is deleted (its open tasks are rebuilt by the re-plan).
    Lesson progress, sessions and history are separate tables and never touched."""
    moved = []
    for plan_id in conflicts.values():
        old = await _own_plan(session, user, plan_id)
        for row in [r for r in old.tasks if r.status in KEPT_STATUSES]:
            row.plan = combined                     # same row, new parent: history kept
        await session.delete(old)
        moved.append(plan_id)
    # Remove the old membership rows before the combined plan adds rows for the same courses:
    # within one flush SQLAlchemy inserts before it deletes, which the unique (user, course)
    # constraint would refuse.
    await session.flush()
    return moved


@router.post("/study-plans", response_model=CombinedPlanOut)
async def create_or_recalculate_combined(body: CombinedPlanSettings, user: CurrentUser,
                                         session: SessionDep) -> CombinedPlanOut:
    """One plan over several courses sharing a single daily capacity (the frontend planner's
    "all courses"). Lessons are queued course by course: in `course_ids` order, or (without
    it) all your eligible courses oldest first. The same scheduler as a course plan."""
    return await _race_safe(session, _combined_plan(body, user, session))


async def _combined_plan(body: CombinedPlanSettings, user: User, session) -> CombinedPlanOut:
    availability = await _validated_availability(session, user, body)
    plan = await load_combined_plan(session, user)
    mode = "selected" if body.course_ids is not None else "all"
    if body.course_ids is not None:
        for course_id in body.course_ids:          # every course must be readable (404 else)
            await get_course(session, user, course_id)
        wanted = list(body.course_ids)
    else:
        wanted = await my_course_ids(session, user)
    others = await courses_in_other_plans(session, user, plan.id if plan else None)
    conflicts = {c: others[c] for c in wanted if c in others}
    excluded: list[uuid.UUID] = []
    if conflicts and not body.move_existing_plans:
        if mode == "selected":
            raise _in_other_plan(conflicts)
        excluded = list(conflicts)                 # "all eligible" leaves them where they are
        wanted = [c for c in wanted if c not in conflicts]
        conflicts = {}
    if not wanted:
        raise Unprocessable("You have no courses to plan yet", details=[
            {"loc": ["body", "course_ids"], "msg": "No eligible courses",
             "type": "no_courses"}])

    created = plan is None
    if created:
        plan = StudyPlan(user_id=user.id, course_id=None, tasks=[], memberships=[],
                         start_date=body.start_date, deadline=body.deadline,
                         availability=availability)
        session.add(plan)
    plan.course_mode = mode
    moved = await _move_into(session, user, plan, conflicts) if conflicts else []
    set_members(plan, user, wanted)
    courses = await plan_courses(session, user, plan)
    plan = await _save_plan(session, user, plan, courses, body, availability, created)
    for _ in moved:
        session.add(_plan_event(user, plan, "Course plan moved into the combined plan"))
    await session.commit()
    out = await plan_out(session, user, plan, courses, local_today(user.timezone))
    return CombinedPlanOut(**out.model_dump(), moved_plan_ids=moved,
                           excluded_course_ids=excluded)


@router.get("/study-plans", response_model=list[PlanSummary])
async def list_plans(user: CurrentUser, session: SessionDep) -> list[PlanSummary]:
    """Your study plans (per-course and combined), newest first, so a client can find them
    again after a reload."""
    plans = await session.scalars(select(StudyPlan).where(StudyPlan.user_id == user.id)
                                  .options(selectinload(StudyPlan.memberships))
                                  .order_by(StudyPlan.generated_at.desc()))
    return [PlanSummary(id=p.id, course_id=p.course_id,
                        course_ids=[m.course_id for m in sorted(p.memberships,
                                                                key=lambda m: m.position)],
                        combined=p.course_id is None, course_mode=p.course_mode,
                        start_date=p.start_date, deadline=p.deadline, health=p.health,
                        health_label=HEALTH_LABELS[PlanHealth(p.health)],
                        finish_date=p.finish_date, generated_at=p.generated_at)
            for p in plans]


@router.delete("/study-plans/{plan_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_plan(plan_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> Response:
    """Remove a plan and its tasks, freeing its courses for another plan. Lesson progress,
    study sessions, quiz results and history are kept (they aren't plan data)."""
    plan = await _own_plan(session, user, plan_id)
    await session.execute(delete(StudyPlan).where(StudyPlan.id == plan.id))   # DB cascades
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/study-plans/{plan_id}", response_model=PlanOut)
async def get_plan(plan_id: uuid.UUID, user: CurrentUser, session: SessionDep,
                   view: Literal["all", "day", "week"] = "all",
                   day: date | None = Query(default=None, alias="date",
                                            description="Day or week to show; default today"),
                   ) -> PlanOut:
    plan = await _own_plan(session, user, plan_id)
    today = local_today(user.timezone)
    changed = mark_missed_rows(plan, today)   # FR-5.4: tasks not done by the end of their day
    refresh_health(plan, today)
    if changed:
        await session.commit()
    return await plan_out(session, user, plan, await plan_courses(session, user, plan), today,
                          view, day)


@router.patch("/plan-tasks/{task_id}", response_model=PlanOut)
async def update_task(task_id: uuid.UUID, body: PlanTaskUpdate, user: CurrentUser,
                      session: SessionDep) -> PlanOut:
    plan_id = await session.scalar(select(PlanTask.plan_id).where(PlanTask.id == task_id))
    if plan_id is None:
        raise NotFound("Plan task not found")
    plan = await _own_plan(session, user, plan_id)
    task = next(row for row in plan.tasks if row.id == task_id)
    courses = await plan_courses(session, user, plan)
    course, lesson = next(((c, x) for c in courses for x in ordered_lessons(c)
                           if x.id == task.lesson_id), (None, None))
    if lesson is None:
        raise NotFound("Plan task not found")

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

    await session.flush()       # set_status may have re-planned this plan in place
    refresh_health(plan, local_today(user.timezone))
    await session.commit()
    return await plan_out(session, user, plan, courses, local_today(user.timezone))


@router.post("/study-plans/{plan_id}/reschedule-missed", response_model=RescheduleOut)
async def reschedule_missed(plan_id: uuid.UUID, user: CurrentUser,
                            session: SessionDep) -> RescheduleOut:
    """FR-5.4: re-run the algorithm from today for all incomplete tasks. Done and skipped tasks
    stay where they are; every other lesson appears exactly once in the new plan."""
    plan = await _own_plan(session, user, plan_id)
    courses = await plan_courses(session, user, plan)
    mark_missed_rows(plan, local_today(user.timezone))
    missed = sum(1 for row in plan.tasks if row.status == PlanTaskStatus.MISSED)
    await replan(session, user, courses, plan)
    if missed:
        session.add(_plan_event(user, plan, f"{missed} missed task"
                                f"{'' if missed == 1 else 's'} rescheduled"))
    await session.commit()
    out = await plan_out(session, user, plan, courses, local_today(user.timezone))
    return RescheduleOut(**out.model_dump(), rescheduled=missed)


@router.post("/study-plans/{plan_id}/revision-tasks", response_model=PlanOut, status_code=201)
async def add_revision_task(plan_id: uuid.UUID, body: RevisionTaskCreate, user: CurrentUser,
                            session: SessionDep) -> PlanOut:
    """FR-4.8 "Add revision to plan": a 15-minute revision task right after the first lesson
    (in path order) tagged with the topic. In a combined plan the topic may come from any of
    its courses."""
    plan = await _own_plan(session, user, plan_id)
    courses = await plan_courses(session, user, plan)
    topic = await session.get(Topic, body.topic_id)
    course = next((c for c in courses if topic is not None and c.id == topic.course_id), None)
    if course is None:
        raise Unprocessable("Topic not found in this plan's courses", details=[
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
    await replan(session, user, courses, plan, new_revisions=[RevisionRequest(
        topic=str(topic.id), source_lesson_id=str(source.id), title=revision_title(topic.name))])
    session.add(_plan_event(user, plan, f"Revision added: {topic.name}"))
    await session.commit()
    return await plan_out(session, user, plan, courses, local_today(user.timezone))
