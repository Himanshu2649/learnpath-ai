"""Turn loaded ORM objects into response schemas.

Course content (titles, order, durations) is shared, but progress (status, completed_at) is
per learner. These functions combine the two, so the same course looks right for each viewer.
"""

import uuid

from app.api.access import AccessLevel
from app.models import Course, Lesson, LessonProgress, Module
from app.models.enums import LessonStatus
from app.schemas.course import CourseDetail, CourseSummary, LatestImport, LessonOut, ModuleOut
from app.services import progress_service as ps


def lesson_out(lesson: Lesson, progress: LessonProgress | None) -> LessonOut:
    node = lesson.path_node
    return LessonOut(
        id=lesson.id, course_id=lesson.course_id, module_id=lesson.module_id, title=lesson.title,
        video_url=lesson.video_url, video_minutes=lesson.video_minutes,
        duration_minutes=lesson.duration_minutes, duration_unknown=lesson.duration_unknown,
        has_practice=lesson.has_practice, objectives=lesson.objectives,
        description=lesson.description, topics=sorted(t.name for t in lesson.topics),
        prerequisite_ids=[uuid.UUID(i) for i in (node.prerequisite_lesson_ids if node else [])],
        position=lesson.position, path_position=node.path_position if node else 0,
        locked=lesson.locked, sample=lesson.sample,
        status=progress.status if progress else LessonStatus.NOT_STARTED,
        previous_status=progress.previous_status if progress else None,
        suggested_skip=progress.suggested_skip if progress else False,
        completed_at=progress.completed_at if progress else None,
    )


def lesson_states(lessons, progress: dict[uuid.UUID, LessonProgress]) -> list[ps.LessonState]:
    return [ps.LessonState(status=progress[x.id].status if x.id in progress
                           else LessonStatus.NOT_STARTED, minutes=x.duration_minutes)
            for x in lessons]


def module_out(module: Module, progress: dict[uuid.UUID, LessonProgress]) -> ModuleOut:
    return ModuleOut(id=module.id, title=module.title, position=module.position,
                     locked=module.locked,
                     total_minutes=ps.duration(lesson_states(module.lessons, progress)),
                     lessons=[lesson_out(lesson, progress.get(lesson.id))
                              for lesson in module.lessons])


def course_summary(course: Course, access: AccessLevel, module_count: int, lesson_count: int,
                   states: list[ps.LessonState]) -> CourseSummary:
    return CourseSummary(
        id=course.id, owner_id=course.owner_id, title=course.title, subject=course.subject,
        description=course.description, level=course.level, prerequisites=course.prerequisites,
        is_shared=course.is_shared, color=course.color, path_source=course.path_source,
        path_fallback_reason=course.path_fallback_reason, access=access, module_count=module_count,
        lesson_count=lesson_count, completion_percent=ps.progress(states),
        status=ps.course_status(states), created_at=course.created_at,
        updated_at=course.updated_at,
    )


def course_detail(course: Course, access: AccessLevel, progress: dict[uuid.UUID, LessonProgress],
                  plan_id: uuid.UUID | None = None,
                  plan_needs_recalculation: bool = False,
                  latest_import: LatestImport | None = None) -> CourseDetail:
    lessons = [lesson for m in course.modules for lesson in m.lessons]
    summary = course_summary(course, access, len(course.modules), len(lessons),
                             lesson_states(lessons, progress))
    return CourseDetail(**summary.model_dump(), plan_id=plan_id,
                        plan_needs_recalculation=plan_needs_recalculation,
                        latest_import=latest_import,
                        modules=[module_out(m, progress) for m in course.modules])


def all_lesson_ids(course: Course) -> list[uuid.UUID]:
    return [lesson.id for m in course.modules for lesson in m.lessons]
