"""Courses (PRD §15): GET/POST /api/courses, GET/PATCH/DELETE /api/courses/{course_id}.

Course CRUD is core scope (PRD §6); course-level prerequisites are FR-1.4.
Every handler goes through app.api.access, so ownership is checked in exactly one place.
"""

import uuid

from fastapi import APIRouter, Query, Response, status
from sqlalchemy import delete, func, or_, select

from app.api.access import AccessLevel, get_course, get_module, progress_by_lesson
from app.api.presenters import all_lesson_ids, course_detail, course_summary, module_out
from app.api.structure import enforce_prerequisite_order, forget_lessons, renumber
from app.core.deps import CurrentUser, SessionDep
from app.core.errors import Forbidden
from app.models import Course, Lesson, Module, User
from app.models.enums import Level, Role
from app.schemas.course import (
    CourseCreate,
    CourseDetail,
    CourseSummary,
    CourseUpdate,
    ModuleCreate,
    ModuleOut,
    ModuleUpdate,
)
from app.services.path_generator import estimate_duration
from app.services.path_structure import move

router = APIRouter(prefix="/api")


def _check_can_share(user: User, wants_shared: bool | None) -> None:
    if wants_shared and user.role != Role.TUTOR:
        raise Forbidden("Only tutors can share a course with learners")


@router.get("/courses", response_model=list[CourseSummary], tags=["courses"])
async def list_courses(
    user: CurrentUser,
    session: SessionDep,
    q: str | None = Query(default=None, max_length=100, description="Search title/description"),
    level: Level | None = None,
    subject: str | None = Query(default=None, max_length=120),
) -> list[CourseSummary]:
    """Courses you own, plus courses tutors have shared."""
    module_count = (select(func.count(Module.id)).where(Module.course_id == Course.id)
                    .correlate(Course).scalar_subquery())
    lesson_count = (select(func.count(Lesson.id)).where(Lesson.course_id == Course.id)
                    .correlate(Course).scalar_subquery())
    query = (select(Course, module_count, lesson_count)
             .where(or_(Course.owner_id == user.id, Course.is_shared.is_(True)))
             .order_by(Course.updated_at.desc()))
    if q:
        # Escape LIKE wildcards so searching "100%" matches the text "100%", not everything.
        pattern = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        query = query.where(or_(Course.title.ilike(pattern, escape="\\"),
                                Course.description.ilike(pattern, escape="\\")))
    if level:
        query = query.where(Course.level == level)
    if subject:
        query = query.where(func.lower(Course.subject) == subject.strip().lower())

    rows = await session.execute(query)
    return [course_summary(course, AccessLevel.OWNER if course.owner_id == user.id
                           else AccessLevel.SHARED, modules, lessons)
            for course, modules, lessons in rows]


@router.post("/courses", response_model=CourseDetail, status_code=status.HTTP_201_CREATED,
             tags=["courses"])
async def create_course(body: CourseCreate, user: CurrentUser,
                        session: SessionDep) -> CourseDetail:
    _check_can_share(user, body.is_shared)
    course = Course(owner_id=user.id, **body.model_dump())
    course.modules = []
    session.add(course)
    await session.commit()
    return course_detail(course, AccessLevel.OWNER, {})


@router.get("/courses/{course_id}", response_model=CourseDetail, tags=["courses"])
async def get_course_detail(course_id: uuid.UUID, user: CurrentUser,
                            session: SessionDep) -> CourseDetail:
    """Course details with modules and lessons, showing *your* lesson status."""
    course, access = await get_course(session, user, course_id, structure=True)
    progress = await progress_by_lesson(session, user.id, all_lesson_ids(course))
    return course_detail(course, access, progress)


@router.patch("/courses/{course_id}", response_model=CourseDetail, tags=["courses"])
async def update_course(course_id: uuid.UUID, body: CourseUpdate, user: CurrentUser,
                        session: SessionDep) -> CourseDetail:
    course, access = await get_course(session, user, course_id, write=True, structure=True)
    changes = body.changes()
    _check_can_share(user, changes.get("is_shared"))

    level_changed = "level" in changes and changes["level"] != course.level
    for field, value in changes.items():
        setattr(course, field, value)
    if level_changed:
        # paceFactor depends on the level, so every lesson's estimate changes (FR-1.3).
        for lesson in (lesson for m in course.modules for lesson in m.lessons):
            estimate = estimate_duration(lesson.video_minutes, course.level, lesson.has_practice)
            lesson.duration_minutes, lesson.duration_unknown = estimate.minutes, estimate.unknown

    await session.commit()
    progress = await progress_by_lesson(session, user.id, all_lesson_ids(course))
    return course_detail(course, access, progress)


@router.delete("/courses/{course_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["courses"])
async def delete_course(course_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> Response:
    """Deletes the course with its modules, lessons, notes, quizzes and plans (ON DELETE
    CASCADE). Study sessions are kept with course_id set to NULL, so study time history
    and streaks don't change."""
    course, _ = await get_course(session, user, course_id, write=True)
    # One SQL DELETE; the database cascades to children. (session.delete(course) would first
    # try to load every child row through the ORM, which can't happen implicitly in async.)
    await session.execute(delete(Course).where(Course.id == course.id))
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------- Modules (FR-1.7 edit/reorder/remove, FR-1.8 locks) ----------

@router.post("/courses/{course_id}/modules", response_model=ModuleOut,
             status_code=status.HTTP_201_CREATED, tags=["modules"])
async def create_module(course_id: uuid.UUID, body: ModuleCreate, user: CurrentUser,
                        session: SessionDep) -> ModuleOut:
    course, _ = await get_course(session, user, course_id, write=True, structure=True)
    module = Module(course_id=course.id, title=body.title, lessons=[])
    # A module created by hand is user content, so it's locked against regeneration (FR-1.8).
    module.locked = True
    course.modules.insert(len(course.modules) if body.position is None else body.position, module)
    renumber(course)
    await session.commit()
    return module_out(module, {})


@router.patch("/modules/{module_id}", response_model=ModuleOut, tags=["modules"])
async def update_module(module_id: uuid.UUID, body: ModuleUpdate, user: CurrentUser,
                        session: SessionDep) -> ModuleOut:
    """Rename, lock/unlock, or reorder a module. Renaming locks it unless `locked` is sent."""
    course, module = await get_module(session, user, module_id, write=True)
    changes = body.changes()

    if "title" in changes:
        module.title = changes["title"]
        module.locked = True                          # FR-1.8: edited → locked
    if "locked" in changes:
        module.locked = changes["locked"]             # explicit value always wins
    if "position" in changes:
        new_order = move(course.modules, module, changes["position"])
        for i, m in enumerate(new_order):
            m.position = i
        course.modules.sort(key=lambda m: m.position)  # in-memory order = new order
        renumber(course)
        # Moving a whole module can put its lessons before their prerequisites.
        enforce_prerequisite_order(course, remove_broken=body.remove_broken_prerequisites)

    await session.commit()
    progress = await progress_by_lesson(session, user.id, [lesson.id for lesson in module.lessons])
    return module_out(module, progress)


@router.delete("/modules/{module_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["modules"])
async def delete_module(module_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> Response:
    """Remove a module and its lessons (FR-1.7). Not in the PRD §15 table, but FR-1.7 needs it.
    Links from other lessons to the removed lessons are dropped."""
    course, module = await get_module(session, user, module_id, write=True)
    removed = {lesson.id for lesson in module.lessons}
    course.modules.remove(module)   # delete-orphan cascade: the ORM deletes it and its lessons
    forget_lessons(course, removed)
    renumber(course)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
