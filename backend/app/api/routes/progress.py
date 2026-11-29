"""F3 endpoints (PRD §15): study sessions, progress summary, activity.

    POST   /api/study-sessions             log a session (FR-3.1 timer, FR-3.2 manual)
    GET    /api/study-sessions             list your logs, so a mistaken one can be found
    DELETE /api/study-sessions/{id}        remove a mistaken log (FR-3.2)
    GET    /api/progress/summary           every F3 metric, all courses or one (FR-3.3)
    GET    /api/progress/activity          per-day minutes + last 10 events

Routes only load rows and convert them; every number comes from the pure functions in
services/progress_service.py and services/streak_service.py.
"""

import uuid

from fastapi import APIRouter, Query, Response, status
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from app.api.access import get_course, get_lesson, my_course_ids
from app.core.deps import CurrentUser, SessionDep
from app.core.errors import Conflict, NotFound, Unprocessable
from app.core.time import local_today
from app.models import (
    ActivityEvent,
    Course,
    LearnerProfile,
    LessonProgress,
    Module,
    QuizAttempt,
    StudySession,
    User,
)
from app.models.enums import ActivityType, LessonStatus
from app.schemas.progress import (
    ActivityEventOut,
    ActivityOut,
    CourseProgressOut,
    DailyGoalOut,
    DayMinutes,
    LessonCountsOut,
    ProgressSummary,
    StreakOut,
    StudyMinutesOut,
    StudySessionCreate,
    StudySessionOut,
)
from app.services import progress_service as ps
from app.services.rules import format_number, js_round_1
from app.services.streak_service import DatedEvent, streaks

router = APIRouter(prefix="/api")
RECENT_EVENTS = 10


def _field_error(field: str, message: str, kind: str) -> Unprocessable:
    return Unprocessable(message, details=[{"loc": ["body", field], "msg": message, "type": kind}])


# ---------- study sessions ----------

@router.post("/study-sessions", response_model=StudySessionOut,
             status_code=status.HTTP_201_CREATED)
async def log_session(body: StudySessionCreate, user: CurrentUser, session: SessionDep,
                      response: Response) -> StudySessionOut:
    # FR-3.1 "sessions under 1 minute are discarded": the pure rule mirrors logSession().
    problem = ps.study_session_problem(body.minutes, body.date, local_today(user.timezone))
    messages = {"session_too_short": ("minutes", "Sessions under 1 minute aren't saved"),
                "session_too_long": ("minutes", "A session can't be longer than a day"),
                "date_in_future": ("date", "A study session can't be in the future")}
    if problem:
        field, message = messages[problem]
        raise _field_error(field, message, problem)
    # Read now: a rollback below expires `user`, and re-reading it would trigger an autoflush.
    user_id = user.id
    if body.submission_key is not None:          # a retry of a session already saved?
        saved = await _replayed(session, user_id, body)
        if saved is not None:
            response.status_code = status.HTTP_200_OK
            return saved

    course_id = body.course_id
    if body.lesson_id is not None:  # the lesson decides the course, and must be readable by you
        course, lesson, _ = await get_lesson(session, user, body.lesson_id)
        if course_id is not None and course_id != course.id:
            raise _field_error("course_id", "The lesson belongs to a different course",
                               "course_mismatch")
        course_id = course.id
    elif course_id is not None:
        await get_course(session, user, course_id)

    row = StudySession(user_id=user.id, course_id=course_id, lesson_id=body.lesson_id,
                       date=body.date, minutes=body.minutes, source=body.source,
                       submission_key=body.submission_key)
    session.add(row)
    try:
        await session.flush()  # assigns row.id; a duplicate key is refused right here
        session.add(ActivityEvent(  # F3 recent history; same title as the frontend's addEvent()
            user_id=user.id, course_id=course_id, type=ActivityType.SESSION_LOGGED,
            ref_id=row.id, title=f"{format_number(js_round_1(body.minutes))} min study session",
            local_date=body.date))
        await session.commit()
    except IntegrityError:          # the same key arrived twice at the same moment: one wins
        await session.rollback()
        if row in session:          # drop the refused row so nothing tries to insert it again
            session.expunge(row)
        saved = await _replayed(session, user_id, body)
        if saved is None:           # pragma: no cover - only if the winner was deleted meanwhile
            raise
        response.status_code = status.HTTP_200_OK
        return saved
    return StudySessionOut.model_validate(row)


async def _replayed(session, user_id: uuid.UUID,
                    body: StudySessionCreate) -> StudySessionOut | None:
    """The session already saved with this key, if any. The same key with different content is
    a client bug, not a retry: refuse it instead of silently returning the other session."""
    with session.no_autoflush:             # a read-only lookup: never write pending state here
        row = await session.scalar(select(StudySession).where(
            StudySession.user_id == user_id, StudySession.submission_key == body.submission_key))
    if row is None:
        return None
    if (row.date, row.minutes, row.source, row.lesson_id) != (body.date, body.minutes,
                                                               body.source, body.lesson_id):
        raise Conflict("This submission key was already used for a different session",
                       code="submission_key_reused")
    return StudySessionOut.model_validate(row)


@router.get("/study-sessions", response_model=list[StudySessionOut])
async def list_sessions(user: CurrentUser, session: SessionDep,
                        course_id: uuid.UUID | None = None,
                        limit: int = Query(default=50, ge=1, le=200)) -> list[StudySessionOut]:
    """Your own logs, newest first. (Not in the PRD §15 table; FR-3.2 needs a list to pick a
    mistaken log from.)"""
    query = select(StudySession).where(StudySession.user_id == user.id)
    if course_id is not None:
        query = query.where(StudySession.course_id == course_id)
    rows = await session.scalars(
        query.order_by(StudySession.date.desc(), StudySession.created_at.desc()).limit(limit))
    return [StudySessionOut.model_validate(r) for r in rows]


@router.delete("/study-sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_session(session_id: uuid.UUID, user: CurrentUser,
                         session: SessionDep) -> Response:
    row = await session.get(StudySession, session_id)
    if row is None or row.user_id != user.id:   # someone else's log looks exactly like none
        raise NotFound("Study session not found")
    # Remove its history event too, like the frontend, so totals and history agree.
    await session.execute(delete(ActivityEvent).where(
        ActivityEvent.user_id == user.id, ActivityEvent.type == ActivityType.SESSION_LOGGED,
        ActivityEvent.ref_id == row.id))
    await session.delete(row)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------- loaders: database rows → plain values for the services ----------

async def _sessions(session, user: User) -> list[ps.Session]:
    rows = await session.execute(select(StudySession.date, StudySession.minutes,
                                        StudySession.course_id)
                                 .where(StudySession.user_id == user.id))
    return [ps.Session(date=d, minutes=m, course_id=c) for d, m, c in rows]


async def _streak_inputs(session, user: User) -> tuple[list[DatedEvent], list[DatedEvent]]:
    lessons = await session.execute(select(ActivityEvent.local_date, ActivityEvent.course_id)
                                    .where(ActivityEvent.user_id == user.id,
                                           ActivityEvent.type == ActivityType.LESSON_COMPLETED))
    attempts = await session.execute(select(QuizAttempt.local_date, QuizAttempt.course_id)
                                     .where(QuizAttempt.user_id == user.id))
    return ([DatedEvent(d, c) for d, c in lessons], [DatedEvent(d, c) for d, c in attempts])


async def _my_courses(session, user: User, course_id: uuid.UUID | None) -> list[Course]:
    """One course (if readable), or all *your* courses: owned ones plus shared courses you've
    started tracking (have progress in). Modules and lessons are loaded up front."""
    load = selectinload(Course.modules).selectinload(Module.lessons)
    if course_id is not None:
        await get_course(session, user, course_id)   # 404 / access check
        return list(await session.scalars(select(Course).where(Course.id == course_id)
                                          .options(load)))
    ids = await my_course_ids(session, user)
    courses = {c.id: c for c in await session.scalars(
        select(Course).where(Course.id.in_(ids)).options(load))}
    return [courses[i] for i in ids]


async def _lesson_states(session, user: User,
                         courses: list[Course]) -> dict[uuid.UUID, list[ps.LessonState]]:
    lessons = [lesson for c in courses for m in c.modules for lesson in m.lessons]
    rows = await session.execute(select(LessonProgress.lesson_id, LessonProgress.status).where(
        LessonProgress.user_id == user.id,
        LessonProgress.lesson_id.in_([lesson.id for lesson in lessons])))
    status_of = dict(rows.all())
    return {c.id: [ps.LessonState(status=status_of.get(lesson.id, LessonStatus.NOT_STARTED),
                                  minutes=lesson.duration_minutes)
                   for m in c.modules for lesson in m.lessons] for c in courses}


def _counts(lessons: list[ps.LessonState]) -> LessonCountsOut:
    counts = ps.lesson_counts(lessons)
    return LessonCountsOut(total=counts.total, completed=counts.completed,
                           remaining=counts.remaining, skipped=counts.skipped)


# ---------- dashboard ----------

@router.get("/progress/summary", response_model=ProgressSummary)
async def progress_summary(user: CurrentUser, session: SessionDep,
                           course_id: uuid.UUID | None = None) -> ProgressSummary:
    """Every F3 metric for all your courses, or one course (FR-3.3). Nothing is stored:
    everything is derived from saved data, so a refresh shows the same numbers (F3)."""
    today = local_today(user.timezone)   # FR-3.5: the learner's local date
    courses = await _my_courses(session, user, course_id)
    by_course = await _lesson_states(session, user, courses)
    all_lessons = [state for states in by_course.values() for state in states]
    sessions = await _sessions(session, user)
    lesson_events, attempts = await _streak_inputs(session, user)
    goal = await session.scalar(select(LearnerProfile.daily_goal_minutes)
                                .where(LearnerProfile.user_id == user.id)) or 30

    streak = streaks(sessions, lesson_events, attempts, today, course_id)
    daily = ps.daily_goal_progress(ps.study_minutes(sessions, today), goal)
    return ProgressSummary(
        course_id=course_id,
        today=today,
        # Across several courses, completion % is over *all* their lessons (frontend
        # progressView), not an average of per-course percentages.
        completion_percent=ps.progress(all_lessons),
        lessons=_counts(all_lessons),
        estimated_total_minutes=ps.duration(all_lessons),
        estimated_remaining_minutes=ps.remaining(all_lessons),
        study_minutes=StudyMinutesOut(
            today=ps.study_minutes(sessions, today, course_id),
            week=ps.week_minutes(sessions, today, course_id),
            all_time=ps.study_minutes(sessions, None, course_id)),
        daily_goal=DailyGoalOut(**vars(daily)),
        streak=StreakOut(current=streak.current, longest=streak.longest,
                         today_active=today in streak.dates, message=streak.message),
        courses=[CourseProgressOut(
            course_id=c.id, title=c.title, completion_percent=ps.progress(by_course[c.id]),
            status=ps.course_status(by_course[c.id]), lessons=_counts(by_course[c.id]),
            estimated_remaining_minutes=ps.remaining(by_course[c.id])) for c in courses],
    )


@router.get("/progress/activity", response_model=ActivityOut)
async def progress_activity(user: CurrentUser, session: SessionDep,
                            days: int = Query(default=7, ge=1, le=90),
                            course_id: uuid.UUID | None = None) -> ActivityOut:
    """Weekly activity (study minutes per day) and recent history (last 10 events)."""
    if course_id is not None:
        await get_course(session, user, course_id)
    today = local_today(user.timezone)
    sessions = await _sessions(session, user)
    lesson_events, attempts = await _streak_inputs(session, user)
    active = streaks(sessions, lesson_events, attempts, today, course_id).dates   # same rule
    events = select(ActivityEvent).where(ActivityEvent.user_id == user.id)
    if course_id is not None:
        events = events.where(ActivityEvent.course_id == course_id)
    recent = await session.scalars(events.order_by(ActivityEvent.created_at.desc())
                                   .limit(RECENT_EVENTS))
    return ActivityOut(
        days=[DayMinutes(date=d, minutes=m, active=d in active)
              for d, m in ps.weekly_activity(sessions, today, days, course_id)],
        recent=[ActivityEventOut.model_validate(e) for e in recent])
