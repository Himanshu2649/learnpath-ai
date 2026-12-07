"""Tutor sharing with invite codes (Option B, docs/tutor-sharing.md).

- The owner (a tutor) turns sharing on with PATCH /api/courses/{id} {"is_shared": true}; the
  course gets an invite code. GET …/sharing shows it and how many learners joined (no names).
- POST …/sharing/new-code replaces the code (old code stops working; members stay).
- A learner joins with POST /api/courses/join {code}, and can leave with DELETE …/membership.
"""

import math
import uuid

from fastapi import APIRouter, status
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from app.api.access import get_course
from app.core.config import get_settings
from app.core.deps import CurrentUser, SessionDep
from app.core.errors import Conflict, NotFound, TooManyRequests
from app.core.rate_limit import limiter
from app.models import Course, CourseMember
from app.schemas.sharing import JoinCourse, JoinResult, SharingOut
from app.services.invite_codes import display, new_code, normalize

router = APIRouter(prefix="/api/courses")


async def _sharing(session, course: Course) -> SharingOut:
    count = await session.scalar(select(func.count(CourseMember.id))
                                 .where(CourseMember.course_id == course.id))
    return SharingOut(is_shared=course.is_shared, invite_code=display(course.invite_code),
                      member_count=count or 0)


@router.get("/{course_id}/sharing", response_model=SharingOut)
async def get_sharing(course_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> SharingOut:
    """Owner only (members get 403, others 404)."""
    course, _ = await get_course(session, user, course_id, write=True)
    return await _sharing(session, course)


@router.post("/{course_id}/sharing/new-code", response_model=SharingOut)
async def new_invite_code(course_id: uuid.UUID, user: CurrentUser,
                          session: SessionDep) -> SharingOut:
    course, _ = await get_course(session, user, course_id, write=True)
    if not course.is_shared:
        raise Conflict("Turn sharing on first", code="not_shared")
    course.invite_code = new_code()
    await session.commit()
    return await _sharing(session, course)


@router.post("/join", response_model=JoinResult)
async def join_course(body: JoinCourse, user: CurrentUser, session: SessionDep) -> JoinResult:
    """Join a shared course with its invite code. Unknown, replaced and unshared codes all get
    the same 404, and attempts are limited per learner, so codes can't be guessed."""
    settings = get_settings()
    wait = limiter.hit(f"join:{user.id}", settings.join_max_per_user,
                       window=float(settings.join_window_seconds))
    if wait:
        raise TooManyRequests("Too many invite codes tried. Please wait and try again.",
                              details={"retry_after_seconds": math.ceil(wait)})
    code = normalize(body.code)
    course = await session.scalar(select(Course).where(Course.invite_code == code,
                                                       Course.is_shared.is_(True)))
    if course is None:
        raise NotFound("That invite code doesn't match a shared course. Check it with your "
                       "tutor.", code="invite_not_found")
    if course.owner_id == user.id:
        return JoinResult(course_id=course.id, title=course.title, already_member=True)
    existing = await session.scalar(select(CourseMember.id).where(
        CourseMember.course_id == course.id, CourseMember.user_id == user.id))
    if existing is None:
        session.add(CourseMember(course_id=course.id, user_id=user.id))
        try:
            await session.commit()
        except IntegrityError:            # joined twice at the same moment
            await session.rollback()
    return JoinResult(course_id=course.id, title=course.title, already_member=existing is not None)


@router.delete("/{course_id}/membership", status_code=status.HTTP_204_NO_CONTENT)
async def leave_course(course_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> None:
    """Leave a shared course. Your progress in it is kept (joining again brings it back)."""
    result = await session.execute(delete(CourseMember).where(
        CourseMember.course_id == course_id, CourseMember.user_id == user.id))
    if not result.rowcount:
        if await session.scalar(select(Course.id).where(Course.id == course_id,
                                                        Course.owner_id == user.id)):
            raise Conflict("You own this course: delete it or stop sharing instead",
                           code="owner_cannot_leave")
        raise NotFound("You're not a member of this course", code="not_a_member")
    await session.commit()
