"""Lessons (PRD §15): POST /api/courses/{course_id}/lessons, PATCH /api/lessons/{lesson_id}
(+ DELETE /api/lessons/{lesson_id} for FR-1.7 "remove lessons").

PATCH /api/lessons/{id} is the PRD's "update lesson details, position, lock, or status
(complete / skip)" endpoint, so it handles four kinds of change; see `update_lesson`.
"""

import uuid

from fastapi import APIRouter, Response, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.access import AccessLevel, get_course, get_lesson, progress_by_lesson
from app.api.presenters import lesson_out
from app.api.structure import (
    enforce_prerequisite_order,
    forget_lessons,
    ordered_lessons,
    prerequisites_of,
    renumber,
)
from app.core.deps import CurrentUser, SessionDep
from app.core.errors import Conflict, Forbidden, Unprocessable
from app.core.time import local_today, now_utc
from app.models import (
    ActivityEvent,
    Course,
    Lesson,
    LessonProgress,
    Module,
    PlanTask,
    StudyPlan,
    Topic,
    User,
)
from app.models.enums import ActivityType, LessonStatus, PlanTaskStatus
from app.schemas.course import LessonCreate, LessonOut, LessonUpdate
from app.services.path_generator import estimate_duration
from app.services.path_structure import move, prerequisite_violations

router = APIRouter(prefix="/api", tags=["lessons"])


def _field_error(field: str, message: str, kind: str) -> Unprocessable:
    return Unprocessable(message, details=[{"loc": ["body", field], "msg": message, "type": kind}])


async def _resolve_topics(session: AsyncSession, course_id: uuid.UUID,
                          names: list[str]) -> list[Topic]:
    """Topic names → Topic rows in this course, reusing existing ones case-insensitively
    ("html" reuses "HTML") and creating the rest. Topics are shared by F2 concepts and F4
    questions, so one spelling per topic matters."""
    existing = {t.name.casefold(): t for t in await session.scalars(
        select(Topic).where(Topic.course_id == course_id))}
    topics = []
    for name in names:
        topic = existing.get(name.casefold())
        if topic is None:
            topic = Topic(course_id=course_id, name=name)
            session.add(topic)
            existing[name.casefold()] = topic
        topics.append(topic)
    return topics


def _module_in_course(course: Course, module_id: uuid.UUID) -> Module:
    module = next((m for m in course.modules if m.id == module_id), None)
    if module is None:
        raise _field_error("module_id", "Module not found in this course", "module_not_found")
    return module


def _set_prerequisites(course: Course, lesson: Lesson, ids: list[uuid.UUID]) -> None:
    """FR-1.4: prerequisites must be other lessons of this course that come earlier."""
    order = [str(item.id) for item in ordered_lessons(course)]
    wanted = [str(i) for i in ids]
    if str(lesson.id) in wanted:
        raise _field_error("prerequisite_ids", "A lesson can't be its own prerequisite",
                           "self_prerequisite")
    unknown = [i for i in wanted if i not in order]
    if unknown:
        raise _field_error("prerequisite_ids", f"Not lessons of this course: {unknown}",
                           "unknown_lesson")
    if prerequisite_violations(order, {str(lesson.id): wanted}):
        raise _field_error("prerequisite_ids", "Prerequisites must come before the lesson",
                           "prerequisite_after_lesson")
    lesson.path_node.prerequisite_lesson_ids = wanted


def _apply_duration(course: Course, lesson: Lesson) -> None:
    estimate = estimate_duration(lesson.video_minutes, course.level, lesson.has_practice)
    lesson.duration_minutes, lesson.duration_unknown = estimate.minutes, estimate.unknown


async def _progress_row(session: AsyncSession, user: User, lesson: Lesson) -> LessonProgress:
    row = (await progress_by_lesson(session, user.id, [lesson.id])).get(lesson.id)
    if row is None:
        row = LessonProgress(user_id=user.id, lesson_id=lesson.id,
                             status=LessonStatus.NOT_STARTED)
        session.add(row)
    return row


async def _set_status(session: AsyncSession, user: User, course: Course, lesson: Lesson,
                      new: LessonStatus) -> LessonProgress:
    row = await _progress_row(session, user, lesson)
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
        # (Phase 4 adds re-planning when a skip changes the remaining lessons.)
        row.previous_status, row.suggested_skip = old, False
    elif old == LessonStatus.SKIPPED:
        row.previous_status = None
    row.status = new
    return row


@router.post("/courses/{course_id}/lessons", response_model=LessonOut,
             status_code=status.HTTP_201_CREATED)
async def create_lesson(course_id: uuid.UUID, body: LessonCreate, user: CurrentUser,
                        session: SessionDep) -> LessonOut:
    course, _ = await get_course(session, user, course_id, write=True, structure=True)
    module = _module_in_course(course, body.module_id)
    lesson = Lesson(
        id=uuid.uuid4(), course_id=course.id, title=body.title, video_url=body.video_url,
        video_minutes=body.video_minutes, has_practice=body.has_practice,
        objectives=body.objectives, description=body.description, locked=body.locked,
    )
    lesson.topics = await _resolve_topics(session, course.id, body.topics)
    _apply_duration(course, lesson)
    module.lessons.insert(len(module.lessons) if body.position is None else body.position, lesson)
    renumber(course)  # also creates the lesson's learning_path_node
    if body.prerequisite_ids:
        _set_prerequisites(course, lesson, body.prerequisite_ids)
    await session.commit()
    return lesson_out(lesson, None)


@router.patch("/lessons/{lesson_id}", response_model=LessonOut)
async def update_lesson(lesson_id: uuid.UUID, body: LessonUpdate, user: CurrentUser,
                        session: SessionDep) -> LessonOut:
    changes = body.changes()
    content = changes.keys() & LessonUpdate.CONTENT
    structure = changes.keys() & LessonUpdate.STRUCTURE
    edits_course = bool(content or structure or "locked" in changes)

    course, lesson, access = await get_lesson(session, user, lesson_id)
    # 1. Permission: on a tutor's shared course you may only track your own status.
    if edits_course and access != AccessLevel.OWNER:
        raise Forbidden("This shared course is read-only for you; only status can be changed")

    # 2. Structure (FR-1.7): reorder inside the module and/or move to another module.
    if structure:
        source = next(m for m in course.modules if m.id == lesson.module_id)
        target = _module_in_course(course, changes.get("module_id", source.id))
        if target is source:
            # Compute the new order first: during list.sort() Python treats the list as empty.
            new_order = {id(item): i for i, item in
                         enumerate(move(source.lessons, lesson, changes.get("position")))}
            source.lessons.sort(key=lambda item: new_order[id(item)])
        else:
            source.lessons.remove(lesson)
            position = changes.get("position")
            target.lessons.insert(len(target.lessons) if position is None else position, lesson)
        renumber(course)

    # 3. Content
    for field in content - {"topics", "prerequisite_ids"}:
        setattr(lesson, field, changes[field])
    if content & {"video_minutes", "has_practice"}:
        _apply_duration(course, lesson)
    if "topics" in content:
        lesson.topics = await _resolve_topics(session, course.id, changes["topics"])
    if "prerequisite_ids" in content:
        _set_prerequisites(course, lesson, changes["prerequisite_ids"])

    # 4. Lock (FR-1.8): user-edited lessons are kept by regeneration unless unlocked.
    if content:
        lesson.locked = True
    if "locked" in changes:
        lesson.locked = changes["locked"]

    # 5. A move may now put this (or another) lesson before its prerequisites.
    if structure:
        enforce_prerequisite_order(course, remove_broken=body.remove_broken_prerequisites)

    # 6. This learner's status
    progress = None
    if "status" in changes:
        progress = await _set_status(session, user, course, lesson, changes["status"])

    await session.commit()
    if progress is None:
        progress = (await progress_by_lesson(session, user.id, [lesson.id])).get(lesson.id)
    return lesson_out(lesson, progress)


@router.delete("/lessons/{lesson_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_lesson(lesson_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> Response:
    """Remove a lesson (FR-1.7). Other lessons' links to it are dropped."""
    course, lesson, _ = await get_lesson(session, user, lesson_id, write=True)
    module = next(m for m in course.modules if m.id == lesson.module_id)
    module.lessons.remove(lesson)   # delete-orphan cascade deletes the row
    forget_lessons(course, {lesson.id})
    renumber(course)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
