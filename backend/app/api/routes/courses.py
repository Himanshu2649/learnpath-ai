"""Courses (PRD §15): GET/POST /api/courses, GET/PATCH/DELETE /api/courses/{course_id}.

Course CRUD is core scope (PRD §6); course-level prerequisites are FR-1.4.
Every handler goes through app.api.access, so ownership is checked in exactly one place.
"""

import uuid

from fastapi import APIRouter, Query, Response, status
from sqlalchemy import and_, delete, func, or_, select

from app.api.access import AccessLevel, get_course, get_module, progress_by_lesson, readable_by
from app.api.imports import latest_import
from app.api.planning import plan_state, refresh_after_course_removed
from app.api.presenters import all_lesson_ids, course_detail, course_summary, module_out
from app.api.structure import enforce_prerequisite_order, forget_lessons, renumber
from app.core.deps import CurrentUser, SessionDep
from app.core.errors import Forbidden
from app.models import Course, Lesson, LessonProgress, Module, StudyPlan, StudyPlanCourse, User
from app.models.enums import CourseStatus, LessonStatus, Level, Role
from app.schemas.course import (
    COURSE_COLORS,
    CourseCreate,
    CourseDetail,
    CourseSummary,
    CourseUpdate,
    ModuleCreate,
    ModuleOut,
    ModuleUpdate,
)
from app.services import progress_service as ps
from app.services.invite_codes import new_code
from app.services.path_generator import estimate_duration
from app.services.path_structure import move

router = APIRouter(prefix="/api")


def _check_can_share(user: User, wants_shared: bool | None) -> None:
    if wants_shared and user.role != Role.TUTOR:
        raise Forbidden("Only tutors can share a course with learners")


@router.get("/courses", response_model=list[CourseSummary])
async def list_courses(
    user: CurrentUser,
    session: SessionDep,
    q: str | None = Query(default=None, max_length=100, description="Search title/description"),
    level: Level | None = None,
    subject: str | None = Query(default=None, max_length=120),
    course_status: CourseStatus | None = Query(default=None, alias="status",
                                               description="Your progress status (derived)"),
) -> list[CourseSummary]:
    """Courses you own, plus courses tutors have shared, with your completion and status."""
    module_count = (select(func.count(Module.id)).where(Module.course_id == Course.id)
                    .correlate(Course).scalar_subquery())
    lesson_count = (select(func.count(Lesson.id)).where(Lesson.course_id == Course.id)
                    .correlate(Course).scalar_subquery())
    query = (select(Course, module_count, lesson_count)
             .where(readable_by(user))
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

    rows = (await session.execute(query)).all()
    # Your status per lesson for all listed courses, in one query (missing = not-started).
    states: dict[uuid.UUID, list[ps.LessonState]] = {course.id: [] for course, _, _ in rows}
    if states:
        lesson_rows = await session.execute(
            select(Lesson.course_id, Lesson.duration_minutes, LessonProgress.status)
            .outerjoin(LessonProgress, and_(LessonProgress.lesson_id == Lesson.id,
                                            LessonProgress.user_id == user.id))
            .where(Lesson.course_id.in_(list(states))))
        for course_id, minutes, lesson_status in lesson_rows:
            states[course_id].append(ps.LessonState(lesson_status or LessonStatus.NOT_STARTED,
                                                    minutes))
    summaries = [course_summary(course, AccessLevel.OWNER if course.owner_id == user.id
                                else AccessLevel.SHARED, modules, lessons, states[course.id])
                 for course, modules, lessons in rows]
    return [c for c in summaries if course_status is None or c.status == course_status]


@router.post("/courses", response_model=CourseDetail, status_code=status.HTTP_201_CREATED)
async def create_course(body: CourseCreate, user: CurrentUser,
                        session: SessionDep) -> CourseDetail:
    _check_can_share(user, body.is_shared)
    values = body.model_dump()
    if values["color"] is None:      # frontend rule: palette[number of your courses % 3]
        owned = await session.scalar(select(func.count(Course.id))
                                     .where(Course.owner_id == user.id))
        values["color"] = COURSE_COLORS[owned % len(COURSE_COLORS)]
    course = Course(owner_id=user.id, **values)
    if course.is_shared:
        course.invite_code = new_code()
    course.modules = []
    session.add(course)
    await session.commit()
    return course_detail(course, AccessLevel.OWNER, {})


@router.get("/courses/{course_id}", response_model=CourseDetail)
async def get_course_detail(course_id: uuid.UUID, user: CurrentUser,
                            session: SessionDep) -> CourseDetail:
    """Course details with modules and lessons, showing *your* lesson status, and your latest
    import of it (so the frontend can resume an import's progress after a refresh)."""
    course, access = await get_course(session, user, course_id, structure=True)
    progress = await progress_by_lesson(session, user.id, all_lesson_ids(course))
    return course_detail(course, access, progress, *await plan_state(session, user, course),
                         latest_import=await latest_import(session, user, course))


@router.patch("/courses/{course_id}", response_model=CourseDetail)
async def update_course(course_id: uuid.UUID, body: CourseUpdate, user: CurrentUser,
                        session: SessionDep) -> CourseDetail:
    course, access = await get_course(session, user, course_id, write=True, structure=True)
    changes = body.changes()
    _check_can_share(user, changes.get("is_shared"))

    level_changed = "level" in changes and changes["level"] != course.level
    for field, value in changes.items():
        setattr(course, field, value)
    if "is_shared" in changes:
        # Sharing on → a fresh code (an old, possibly leaked one never comes back); off → no code.
        # Members are kept: they lose access while it's off and get it back when it's on again.
        course.invite_code = (course.invite_code or new_code()) if course.is_shared else None
    if level_changed:
        # paceFactor depends on the level, so every lesson's estimate changes (FR-1.3).
        for lesson in (lesson for m in course.modules for lesson in m.lessons):
            estimate = estimate_duration(lesson.video_minutes, course.level, lesson.has_practice)
            lesson.duration_minutes, lesson.duration_unknown = estimate.minutes, estimate.unknown

    await session.commit()
    progress = await progress_by_lesson(session, user.id, all_lesson_ids(course))
    return course_detail(course, access, progress, *await plan_state(session, user, course))


@router.delete("/courses/{course_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_course(course_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> Response:
    """Deletes the course with its modules, lessons, notes, quizzes and plans (ON DELETE
    CASCADE). Study sessions are kept with course_id set to NULL, so study time history
    and streaks don't change."""
    course, _ = await get_course(session, user, course_id, write=True)
    # Combined plans that schedule this course (yours, or other learners' for a shared course).
    affected = list(await session.scalars(select(StudyPlanCourse.plan_id).join(
        StudyPlan, StudyPlan.id == StudyPlanCourse.plan_id).where(
        StudyPlanCourse.course_id == course.id, StudyPlan.course_id.is_(None))))
    # One SQL DELETE; the database cascades to children (single-course plans, membership rows,
    # lesson tasks). session.delete(course) would first try to load every child row through
    # the ORM, which can't happen implicitly in async.
    await session.execute(delete(Course).where(Course.id == course.id))
    session.expire_all()                 # the ORM's copies don't know what the DB cascaded
    for plan_id in affected:
        await refresh_after_course_removed(session, plan_id)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------- Modules (FR-1.7 edit/reorder/remove, FR-1.8 locks) ----------

@router.post("/courses/{course_id}/modules", response_model=ModuleOut,
             status_code=status.HTTP_201_CREATED)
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


@router.patch("/modules/{module_id}", response_model=ModuleOut)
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


@router.delete("/modules/{module_id}", status_code=status.HTTP_204_NO_CONTENT)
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
