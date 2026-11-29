"""F4 endpoints (PRD §15) for taking quizzes and seeing topic performance:

    GET  /api/quizzes/{quiz_id}                    the quiz, without answers
    POST /api/quizzes/{quiz_id}/attempts           submit + score (FR-4.2, FR-4.9)
    GET  /api/quizzes/{quiz_id}/attempts           your history + trend for this quiz (FR-4.7)
    GET  /api/courses/{course_id}/topic-performance  labels + course trend (FR-4.3/4.4/4.7)

Quiz *generation* (lesson, adaptive, topic; FR-4.1/4.6) and recommendations (FR-4.5) come
with the generators in Phase 5.
"""

import uuid

from fastapi import APIRouter
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from app.api.access import get_course
from app.core.deps import CurrentUser, SessionDep
from app.core.errors import Conflict, NotFound, Unprocessable
from app.core.time import local_today, now_utc, sortable_timestamp
from app.models import (
    ActivityEvent,
    Course,
    Quiz,
    QuizAttempt,
    QuizAttemptAnswer,
    Topic,
    User,
)
from app.models.enums import ActivityType, QuestionType
from app.schemas.quiz import (
    AttemptHistory,
    AttemptResult,
    AttemptSubmit,
    AttemptSummary,
    CourseTopicPerformance,
    QuestionOut,
    QuizOut,
    ReviewOut,
    TopicPerformanceOut,
    TopicResultOut,
)
from app.services.scoring_service import Question, score_quiz
from app.services.topic_performance import AttemptTopics, topic_performance

router = APIRouter(prefix="/api", tags=["quizzes"])
CHOICE_TYPES = {QuestionType.MCQ, QuestionType.TRUE_FALSE}


async def _get_quiz(session, user: User, quiz_id: uuid.UUID) -> tuple[Quiz, Course]:
    """A quiz is visible if you can read its course AND it's yours or the course owner's
    (a learner's personal practice quizzes in a shared course stay private)."""
    quiz = await session.scalar(select(Quiz).where(Quiz.id == quiz_id)
                                .options(selectinload(Quiz.questions)))
    if quiz is None:
        raise NotFound("Quiz not found")
    try:
        course, _ = await get_course(session, user, quiz.course_id)
    except NotFound:
        raise NotFound("Quiz not found") from None
    if quiz.created_by not in (user.id, course.owner_id):
        raise NotFound("Quiz not found")
    return quiz, course


async def _topic_names(session, course_id: uuid.UUID) -> dict[str, str]:
    rows = await session.execute(select(Topic.id, Topic.name).where(Topic.course_id == course_id))
    return {str(topic_id): name for topic_id, name in rows}


def _summary(attempt: QuizAttempt, quiz_title: str) -> AttemptSummary:
    return AttemptSummary(id=attempt.id, quiz_id=attempt.quiz_id, quiz_title=quiz_title,
                          score=attempt.score, correct=attempt.correct, total=attempt.total,
                          difficulty=attempt.difficulty, completed_at=attempt.completed_at)


async def _course_attempts(session, user: User, course_id: uuid.UUID):
    """Your attempts in a course with their quiz titles, oldest first."""
    rows = await session.execute(
        select(QuizAttempt, Quiz.title).join(Quiz, Quiz.id == QuizAttempt.quiz_id)
        .where(QuizAttempt.user_id == user.id, QuizAttempt.course_id == course_id)
        .order_by(QuizAttempt.completed_at, QuizAttempt.created_at))
    return rows.all()


def _performance(attempts, names: dict[str, str]) -> list[TopicPerformanceOut]:
    results = topic_performance([
        AttemptTopics(completed_at=sortable_timestamp(a.completed_at), topics=a.topic_results)
        for a, _ in attempts])
    return [TopicPerformanceOut(topic_id=uuid.UUID(r.topic), topic=names[r.topic],
                                correct=r.correct, total=r.total, answered=r.answered,
                                score=r.score, status=r.status, label=r.label)
            for r in results if r.topic in names]   # skips topics deleted since the attempt


def _question_out(question, names: dict[str, str]) -> QuestionOut:
    topic = str(question.topic_id) if question.topic_id else None
    return QuestionOut(id=question.id, position=question.position, type=question.type,
                       prompt=question.prompt, options=question.options,
                       topic_id=question.topic_id, topic=names.get(topic) if topic else None,
                       difficulty=question.difficulty)


@router.get("/quizzes/{quiz_id}", response_model=QuizOut)
async def get_quiz(quiz_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> QuizOut:
    """Questions only: correct answers and explanations are revealed after submitting."""
    quiz, course = await _get_quiz(session, user, quiz_id)
    names = await _topic_names(session, course.id)
    return QuizOut(id=quiz.id, course_id=quiz.course_id, title=quiz.title, scope=quiz.scope,
                   lesson_id=quiz.lesson_id, module_id=quiz.module_id, topic_id=quiz.topic_id,
                   difficulty=quiz.difficulty, source=quiz.source, created_at=quiz.created_at,
                   questions=[_question_out(q, names) for q in quiz.questions])


def _bad_answer(question_id: uuid.UUID, message: str, kind: str) -> Unprocessable:
    return Unprocessable(message, details=[{"loc": ["body", "answers", str(question_id)],
                                            "msg": message, "type": kind}])


def _read_answer(question, value) -> str | None:
    """Validate one submitted answer and turn it into text for the scoring service."""
    if value is None:
        return None
    if question.type in CHOICE_TYPES:
        if isinstance(value, bool) or not isinstance(value, int):
            raise _bad_answer(question.id, "Send the option index as a number", "invalid_answer")
        if not 0 <= value < len(question.options):
            raise _bad_answer(question.id, "Option index out of range", "invalid_answer")
        return str(value)
    if not isinstance(value, str) or len(value) > 500:
        raise _bad_answer(question.id, "Send a text answer of at most 500 characters",
                          "invalid_answer")
    return value.strip() or None


@router.post("/quizzes/{quiz_id}/attempts", response_model=AttemptResult, status_code=201)
async def submit_attempt(quiz_id: uuid.UUID, body: AttemptSubmit, user: CurrentUser,
                         session: SessionDep) -> AttemptResult:
    quiz, course = await _get_quiz(session, user, quiz_id)

    # FR-4.9 double submission: friendly check first; the UNIQUE constraint is the real guard.
    already = await session.scalar(select(QuizAttempt.id).where(
        QuizAttempt.user_id == user.id, QuizAttempt.submission_key == body.submission_key))
    if already:
        raise Conflict("This quiz attempt was already submitted", code="already_submitted",
                       details={"attempt_id": str(already)})

    by_id = {q.id: q for q in quiz.questions}
    unknown = [str(qid) for qid in body.answers if qid not in by_id]
    if unknown:
        raise Unprocessable("Answers for questions that aren't in this quiz",
                            details=[{"loc": ["body", "answers"], "msg": f"Unknown: {unknown}",
                                      "type": "unknown_question"}])
    selected = {q.id: _read_answer(q, body.answers.get(q.id)) for q in quiz.questions}

    # FR-4.9: flag unanswered questions before submitting; they count as incorrect if confirmed.
    unanswered = [str(qid) for qid, value in selected.items() if value is None]
    if unanswered and not body.allow_unanswered:
        raise Conflict(f"{len(unanswered)} question(s) unanswered. Send allow_unanswered=true "
                       "to submit anyway; unanswered questions count as incorrect.",
                       code="unanswered_questions", details=unanswered)

    result = score_quiz([Question(id=q.id, topic=str(q.topic_id) if q.topic_id else None,
                                  answer=q.correct_answer) for q in quiz.questions], selected)
    attempt = QuizAttempt(
        id=uuid.uuid4(), quiz_id=quiz.id, user_id=user.id, course_id=course.id,
        submission_key=body.submission_key, score=result.score, correct=result.correct,
        total=result.total, difficulty=quiz.difficulty,
        topic_results={topic: vars(tally) for topic, tally in result.topics.items()},
        completed_at=now_utc(), local_date=local_today(user.timezone),   # active day (F3)
        answers=[QuizAttemptAnswer(question_id=item.question_id,
                                   topic_id=by_id[item.question_id].topic_id,
                                   selected=item.selected, is_correct=item.is_correct)
                 for item in result.review])
    session.add(attempt)
    session.add(ActivityEvent(  # F3 recent history, same title format as the frontend
        user_id=user.id, course_id=course.id, type=ActivityType.QUIZ_SUBMITTED,
        ref_id=attempt.id, title=f"{quiz.title} · {result.score}%",
        local_date=attempt.local_date))
    try:
        await session.commit()
    except IntegrityError:   # two identical submissions raced; the database kept one
        await session.rollback()
        raise Conflict("This quiz attempt was already submitted",
                       code="already_submitted") from None

    names = await _topic_names(session, course.id)
    attempts = await _course_attempts(session, user, course.id)
    return AttemptResult(
        **_summary(attempt, quiz.title).model_dump(),
        topic_results=[TopicResultOut(topic_id=uuid.UUID(t), topic=names[t], **vars(tally))
                       for t, tally in result.topics.items() if t in names],
        review=[ReviewOut(question_id=q.id, prompt=q.prompt, type=q.type, options=q.options,
                          selected=item.selected, correct_answer=q.correct_answer,
                          is_correct=item.is_correct, explanation=q.explanation,
                          topic=names.get(str(q.topic_id)) if q.topic_id else None)
                for q, item in zip(quiz.questions, result.review, strict=True)],
        topic_performance=_performance(attempts, names))


@router.get("/quizzes/{quiz_id}/attempts", response_model=AttemptHistory)
async def attempt_history(quiz_id: uuid.UUID, user: CurrentUser,
                          session: SessionDep) -> AttemptHistory:
    """Your own attempts at this quiz (never other learners')."""
    quiz, _ = await _get_quiz(session, user, quiz_id)
    rows = list(await session.scalars(
        select(QuizAttempt).where(QuizAttempt.quiz_id == quiz.id, QuizAttempt.user_id == user.id)
        .order_by(QuizAttempt.completed_at, QuizAttempt.created_at)))
    return AttemptHistory(attempts=[_summary(a, quiz.title) for a in reversed(rows)],
                          trend=[a.score for a in rows])


@router.get("/courses/{course_id}/topic-performance", response_model=CourseTopicPerformance)
async def course_topic_performance(course_id: uuid.UUID, user: CurrentUser,
                                   session: SessionDep) -> CourseTopicPerformance:
    course, _ = await get_course(session, user, course_id)
    attempts = await _course_attempts(session, user, course.id)
    names = await _topic_names(session, course.id)
    return CourseTopicPerformance(
        course_id=course.id, topics=_performance(attempts, names),
        score_trend=[_summary(attempt, title) for attempt, title in attempts])
