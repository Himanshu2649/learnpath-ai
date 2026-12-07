"""Your account's data: download all of it, or delete the account (Phase A, privacy).

    GET    /api/me/export   everything stored for you, as one JSON document
    DELETE /api/me          delete your account and everything that belongs to it

Like /api/me/profile there is no ID in the URL: both act only on the user in the token.

Export: your account (never the password hash), profile, the courses you own with their
modules, lessons, topics, learning path and playlists, the quizzes you generated, and your own
notes, progress, quiz attempts, study plans, study sessions, activity and background-task
states, and your Shishpal conversations. Other learners' data never appears, even in a course
you shared with them.

Delete: needs your password again (a stolen token alone can't erase the account). A wrong
password counts towards the same limits as a failed login. Every table that belongs to a user
references users.id with ON DELETE CASCADE, so one DELETE removes all of it in the same
transaction, including anything other learners did inside courses you owned and shared. The
shared transcript cache holds no personal data and is kept. Tokens stop working at once,
because every request re-reads the user.
"""

import datetime as dt
import json
import uuid
from typing import Any

from fastapi import APIRouter, Request, Response, status
from sqlalchemy import delete, select

from app.core.deps import CurrentUser, SessionDep
from app.core.errors import Unprocessable
from app.core.rate_limit import LoginGuard
from app.core.security import verify_password
from app.core.time import now_utc
from app.models import (
    ActivityEvent,
    BackgroundTask,
    ChatConversation,
    ChatMessage,
    Course,
    CourseMember,
    LearnerProfile,
    LearningPathNode,
    Lesson,
    LessonNotes,
    LessonProgress,
    LessonTopic,
    Module,
    PlanTask,
    Playlist,
    Quiz,
    QuizAttempt,
    QuizAttemptAnswer,
    QuizQuestion,
    StudyPlan,
    StudyPlanCourse,
    StudySession,
    Topic,
    User,
)
from app.schemas.account import DeleteAccountRequest

router = APIRouter(prefix="/api/me")

EXPORT_FORMAT = "learnpath-account-export"
EXPORT_VERSION = 1
_USER_FIELDS = ("id", "name", "email", "role", "timezone", "created_at", "updated_at")
_TASK_FIELDS = ("id", "kind", "state", "created_at", "updated_at", "finished_at")


def _json(value: Any) -> Any:
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, (dt.datetime, dt.date, dt.time)):
        return value.isoformat()
    if isinstance(value, list):
        return [_json(v) for v in value]
    if isinstance(value, dict):
        return {k: _json(v) for k, v in value.items()}
    return value


def _row(obj: Any, fields: tuple[str, ...] | None = None) -> dict:
    names = fields or tuple(c.key for c in obj.__table__.columns)
    return {name: _json(getattr(obj, name)) for name in names}


async def _rows(session, model, *where, fields: tuple[str, ...] | None = None) -> list[dict]:
    found = (await session.scalars(select(model).where(*where))).all()
    return [_row(obj, fields) for obj in found]


@router.get("/export")
async def export_account(user: CurrentUser, session: SessionDep) -> Response:
    owned = select(Course.id).where(Course.owner_id == user.id)
    lessons = select(Lesson.id).where(Lesson.course_id.in_(owned))
    my_quizzes = select(Quiz.id).where(Quiz.created_by == user.id)
    my_attempts = select(QuizAttempt.id).where(QuizAttempt.user_id == user.id)
    my_plans = select(StudyPlan.id).where(StudyPlan.user_id == user.id)
    data = {
        "format": EXPORT_FORMAT, "version": EXPORT_VERSION, "exported_at": _json(now_utc()),
        "account": _row(user, _USER_FIELDS),
        "profile": next(iter(await _rows(session, LearnerProfile,
                                         LearnerProfile.user_id == user.id)), None),
        "courses": await _rows(session, Course, Course.owner_id == user.id),
        "modules": await _rows(session, Module, Module.course_id.in_(owned)),
        "lessons": await _rows(session, Lesson, Lesson.course_id.in_(owned)),
        "topics": await _rows(session, Topic, Topic.course_id.in_(owned)),
        "lesson_topics": await _rows(session, LessonTopic, LessonTopic.lesson_id.in_(lessons)),
        "learning_path": await _rows(session, LearningPathNode,
                                     LearningPathNode.course_id.in_(owned)),
        "playlists": await _rows(session, Playlist, Playlist.course_id.in_(owned)),
        "quizzes": await _rows(session, Quiz, Quiz.created_by == user.id),
        "quiz_questions": await _rows(session, QuizQuestion, QuizQuestion.quiz_id.in_(my_quizzes)),
        "quiz_attempts": await _rows(session, QuizAttempt, QuizAttempt.user_id == user.id),
        "quiz_answers": await _rows(session, QuizAttemptAnswer,
                                    QuizAttemptAnswer.attempt_id.in_(my_attempts)),
        "notes": await _rows(session, LessonNotes, LessonNotes.user_id == user.id),
        "progress": await _rows(session, LessonProgress, LessonProgress.user_id == user.id),
        "study_plans": await _rows(session, StudyPlan, StudyPlan.user_id == user.id),
        "study_plan_courses": await _rows(session, StudyPlanCourse,
                                          StudyPlanCourse.user_id == user.id),
        "plan_tasks": await _rows(session, PlanTask, PlanTask.plan_id.in_(my_plans)),
        "study_sessions": await _rows(session, StudySession, StudySession.user_id == user.id),
        # Shared courses you joined (the course itself is the tutor's, so only the membership).
        "course_memberships": await _rows(session, CourseMember, CourseMember.user_id == user.id),
        "activity": await _rows(session, ActivityEvent, ActivityEvent.user_id == user.id),
        "chat_conversations": await _rows(session, ChatConversation,
                                          ChatConversation.user_id == user.id),
        "chat_messages": await _rows(session, ChatMessage, ChatMessage.conversation_id.in_(
            select(ChatConversation.id).where(ChatConversation.user_id == user.id))),
        "background_tasks": await _rows(session, BackgroundTask,
                                        BackgroundTask.user_id == user.id, fields=_TASK_FIELDS),
    }
    name = f"learnpath-export-{now_utc().date().isoformat()}.json"
    return Response(json.dumps(data, ensure_ascii=False, indent=2),
                    media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="{name}"',
                             "Cache-Control": "no-store"})


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
async def delete_account(body: DeleteAccountRequest, request: Request, user: CurrentUser,
                         session: SessionDep) -> Response:
    guard = LoginGuard(request, user.email)
    guard.check()                      # 429 before any password work once a limit is reached
    if not verify_password(body.password, user.hashed_password):
        guard.failed()
        raise Unprocessable("Incorrect password", details=[
            {"loc": ["body", "password"], "msg": "Incorrect password", "type": "wrong_password"}])
    guard.succeeded()
    user_id = user.id
    session.expunge(user)              # the database cascade removes the rest, not the ORM
    await session.execute(delete(User).where(User.id == user_id))
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
