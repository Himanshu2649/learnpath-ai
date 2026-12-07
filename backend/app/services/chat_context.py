"""What Shishpal may know about the learner (Phase 1): a small, read-only summary of THEIR data.

Privacy rules (docs/shishpal.md, docs/privacy.md):
- Only the current user's own data, read with the same access checks as the rest of the API
  (`my_course_ids`, `get_lesson`). Never another learner's notes, progress or attempts.
- Minimal: course titles and progress, the next lesson per course, weak/needs-review topics,
  streak, today's minutes against the goal, the next planned tasks, goal and level, and the
  lesson the learner has open. No name, email, password, time zone or IDs.
- Every number comes from the same services as the dashboard; nothing is estimated. If a
  value isn't available it's left out, and the prompt tells the model to say so instead of
  guessing.
The result is sent to the model as JSON *data* inside the system message, never as
instructions.
"""

import uuid

from sqlalchemy import select

from app.api.access import get_course, get_lesson, my_course_ids
from app.core.errors import NotFound
from app.core.time import local_today
from app.models import LearnerProfile, LessonNotes, LessonProgress, PlanTask, StudyPlan, User
from app.models.enums import LessonStatus, PlanTaskStatus

MAX_COURSES = 5           # most recent first would need more queries; owned order is fine
MAX_WEAK_TOPICS = 5
MAX_COMPLETED_TITLES = 5      # the latest completed lessons per course, in course order
MAX_PLAN_TASKS = 5
MAX_TEXT = 300            # any free text (goal, notes summary) is cut to this


def _cut(text: str | None, limit: int = MAX_TEXT) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "…"


async def learning_context(session, user: User, lesson_id: uuid.UUID | None = None) -> dict:
    # Imported here: the route modules import this service's callers.
    from app.api.routes.progress import progress_summary
    from app.api.routes.quizzes import _course_attempts, _performance, _topic_names

    today = local_today(user.timezone)
    context: dict = {"today": today.isoformat()}

    profile = await session.scalar(select(LearnerProfile).where(LearnerProfile.user_id == user.id))
    if profile is not None:
        context["learner"] = {"goal": _cut(profile.goal), "level": profile.level,
                              "daily_goal_minutes": profile.daily_goal_minutes}

    summary = await progress_summary(user, session, None)
    context["progress"] = {
        "studied_today_minutes": summary.study_minutes.today,
        "studied_this_week_minutes": summary.study_minutes.week,
        "current_streak_days": summary.streak.current,
        "longest_streak_days": summary.streak.longest,
        "overall_completion_percent": summary.completion_percent,
    }

    ids = (await my_course_ids(session, user))[:MAX_COURSES]
    by_id = {c.course_id: c for c in summary.courses}
    courses, weak = [], []
    for course_id in ids:
        course, _ = await get_course(session, user, course_id, structure=True)
        states = await _lesson_status(session, user, course)
        nxt = next((lesson for m in course.modules for lesson in m.lessons
                    if states.get(lesson.id) not in (LessonStatus.COMPLETED,
                                                     LessonStatus.SKIPPED)), None)
        row = by_id.get(course_id)
        in_order = [lesson for m in course.modules for lesson in m.lessons]
        done = [lesson.title for lesson in in_order
                if states.get(lesson.id) == LessonStatus.COMPLETED]
        courses.append({
            "title": course.title, "subject": course.subject, "level": course.level,
            "completion_percent": row.completion_percent if row else None,
            "lessons_completed": row.lessons.completed if row else None,
            "lessons_total": row.lessons.total if row else None,
            # Explicit titles, so the model never has to guess which lessons are finished.
            "completed_lessons_latest": [_cut(t, 120) for t in done[-MAX_COMPLETED_TITLES:]],
            "next_lesson": ({"title": nxt.title, "estimated_minutes": round(nxt.duration_minutes),
                             "status": "not started or in progress"} if nxt else None)})
        names = await _topic_names(session, course.id)
        for topic in _performance(await _course_attempts(session, user, course.id), names):
            if topic.status in ("weak", "needs-review") and len(weak) < MAX_WEAK_TOPICS:
                weak.append({"course": course.title, "topic": topic.topic,
                             "recent_score_percent": topic.score, "status": topic.label})
    context["courses"] = courses
    context["weak_topics"] = weak

    tasks = (await session.execute(
        select(PlanTask.date, PlanTask.title, PlanTask.planned_minutes)
        .join(StudyPlan, StudyPlan.id == PlanTask.plan_id)
        .where(StudyPlan.user_id == user.id, PlanTask.status == PlanTaskStatus.PLANNED,
               PlanTask.date >= today)
        .order_by(PlanTask.date, PlanTask.id).limit(MAX_PLAN_TASKS))).all()
    context["upcoming_plan"] = [{"date": d.isoformat(), "task": _cut(t, 120),
                                 "minutes": round(m), "status": "planned, not done yet"}
                                for d, t, m in tasks]

    if lesson_id is not None:
        try:
            course, lesson, _ = await get_lesson(session, user, lesson_id)
        except NotFound:
            lesson = None      # not theirs / gone: simply no "current lesson"
        if lesson is not None:
            notes = await session.scalar(select(LessonNotes.summary).where(
                LessonNotes.lesson_id == lesson.id, LessonNotes.user_id == user.id))
            context["current_lesson"] = {
                "course": course.title, "title": lesson.title,
                "topics": [t.name for t in lesson.topics][:8],
                "description": _cut(lesson.description),
                "my_notes_summary": _cut(notes) if notes else None}
    return context


async def _lesson_status(session, user: User, course) -> dict:
    lesson_ids = [lesson.id for m in course.modules for lesson in m.lessons]
    rows = await session.execute(select(LessonProgress.lesson_id, LessonProgress.status).where(
        LessonProgress.user_id == user.id, LessonProgress.lesson_id.in_(lesson_ids)))
    return dict(rows.all())
