"""Ownership and sharing rules for courses and everything inside them.

The rule (enforced here, on the server, for every course/module/lesson endpoint):

| Who                                          | Read | Edit content | Track own progress |
|----------------------------------------------|------|--------------|--------------------|
| Course owner (learner or tutor)              | yes  | yes          | yes                |
| A member (joined with the invite code), while the tutor shares it | yes | no (403) | yes |
| Anyone else                                  | 404  | 404          | 404                |

"Anyone else" gets 404, not 403: a 403 would confirm that the course ID exists.
Only tutors can share a course (checked in the course routes). Tutor sharing, Option B:
docs/tutor-sharing.md.
"""

import uuid
from enum import StrEnum

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.errors import Forbidden, NotFound
from app.models import Course, CourseMember, Lesson, LessonProgress, Module, User


def member_course_ids(user: User):
    """SQL: the IDs of the courses this user joined with an invite code."""
    return select(CourseMember.course_id).where(CourseMember.user_id == user.id)


def readable_by(user: User):
    """SQL condition on Course: yours, or shared by a tutor and joined by you."""
    return or_(Course.owner_id == user.id,
               and_(Course.is_shared.is_(True), Course.id.in_(member_course_ids(user))))


class AccessLevel(StrEnum):
    OWNER = "owner"
    SHARED = "shared"  # read-only course content; own progress only


def _structure_options():
    """Load modules → lessons → topics/path node in a few batched queries, up front.

    In async SQLAlchemy you can't lazy-load (touching `course.modules` later would need a
    hidden database call, which raises MissingGreenlet). So anything a route reads is loaded
    here, explicitly, with selectinload: one extra SELECT ... WHERE id IN (...) per level.
    """
    return [
        selectinload(Course.modules)
        .selectinload(Module.lessons)
        .options(selectinload(Lesson.topics), selectinload(Lesson.path_node))
    ]


async def get_course(session: AsyncSession, user: User, course_id: uuid.UUID, *,
                     write: bool = False, structure: bool = False) -> tuple[Course, AccessLevel]:
    query = select(Course).where(Course.id == course_id)
    if structure:
        query = query.options(*_structure_options())
    course = await session.scalar(query)
    if course is None:
        raise NotFound("Course not found")
    if course.owner_id == user.id:
        return course, AccessLevel.OWNER
    if course.is_shared and await session.scalar(select(CourseMember.id).where(
            CourseMember.course_id == course.id, CourseMember.user_id == user.id)):
        if write:
            raise Forbidden("This shared course is read-only for you")
        return course, AccessLevel.SHARED
    raise NotFound("Course not found")


async def readable_courses(session: AsyncSession, user: User,
                           course_ids: list[uuid.UUID]) -> dict[uuid.UUID, Course]:
    """Many courses at once, with their structure, by the same rule as `get_course` (yours, or
    shared by a tutor). The ones you can't read are simply missing from the result. One query
    for the courses plus a fixed few for their structure, however many courses are asked for."""
    if not course_ids:
        return {}
    rows = await session.scalars(
        select(Course)
        .where(Course.id.in_(course_ids), readable_by(user))
        .options(*_structure_options()))
    return {course.id: course for course in rows}


async def get_module(session: AsyncSession, user: User, module_id: uuid.UUID, *,
                     write: bool = False) -> tuple[Course, Module]:
    course_id = await session.scalar(select(Module.course_id).where(Module.id == module_id))
    if course_id is None:
        raise NotFound("Module not found")
    try:
        course, _ = await get_course(session, user, course_id, write=write, structure=True)
    except NotFound:
        raise NotFound("Module not found") from None
    module = next(m for m in course.modules if m.id == module_id)
    return course, module


async def get_lesson(session: AsyncSession, user: User, lesson_id: uuid.UUID, *,
                     write: bool = False) -> tuple[Course, Lesson, AccessLevel]:
    course_id = await session.scalar(select(Lesson.course_id).where(Lesson.id == lesson_id))
    if course_id is None:
        raise NotFound("Lesson not found")
    try:
        course, access = await get_course(session, user, course_id, write=write, structure=True)
    except NotFound:
        raise NotFound("Lesson not found") from None
    lesson = next(lesson for m in course.modules for lesson in m.lessons if lesson.id == lesson_id)
    return course, lesson, access


async def progress_by_lesson(session: AsyncSession, user_id: uuid.UUID,
                             lesson_ids: list[uuid.UUID]) -> dict[uuid.UUID, LessonProgress]:
    """This user's progress rows for these lessons (a missing row means 'not-started')."""
    if not lesson_ids:
        return {}
    rows = await session.scalars(select(LessonProgress).where(
        LessonProgress.user_id == user_id, LessonProgress.lesson_id.in_(lesson_ids)))
    return {row.lesson_id: row for row in rows}


async def my_course_ids(session: AsyncSession, user: User) -> list[uuid.UUID]:
    """"Your courses": the ones you own, plus shared ones you joined, oldest first. Used by the
    progress summary, combined study plans and Shishpal's context."""
    rows = await session.scalars(select(Course.id).where(readable_by(user))
                                 .order_by(Course.created_at, Course.id))
    return list(rows)
