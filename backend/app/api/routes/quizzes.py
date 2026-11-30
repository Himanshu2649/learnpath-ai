"""F4 endpoints (PRD §15) for taking quizzes and seeing topic performance:

    GET  /api/quizzes/{quiz_id}                    the quiz, without answers
    POST /api/quizzes/{quiz_id}/attempts           submit + score (FR-4.2, FR-4.9)
    GET  /api/quizzes/{quiz_id}/attempts           your history + trend for this quiz (FR-4.7)
    GET  /api/courses/{course_id}/topic-performance  labels + course trend (FR-4.3/4.4/4.7)

Quiz *generation* (lesson, adaptive, topic; FR-4.1/4.6) and recommendations (FR-4.5) come
with the generators in Phase 5.
"""

import uuid
from dataclasses import dataclass

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from app.ai.client import JSONProvider, get_ai_provider
from app.ai.generation import ai_or_fallback
from app.api.access import get_course, get_lesson, progress_by_lesson
from app.api.planning import plan_containing
from app.api.routes.notes import lesson_topic_names
from app.api.structure import ordered_lessons
from app.api.topics import course_topics, resolve_topics
from app.core.config import get_settings
from app.core.deps import CurrentUser, SessionDep
from app.core.errors import Conflict, NotFound, Unprocessable
from app.core.rate_limit import GenerationUser
from app.core.time import as_utc, local_today, now_utc, sortable_timestamp
from app.models import (
    ActivityEvent,
    Course,
    LessonNotes,
    Quiz,
    QuizAttempt,
    QuizAttemptAnswer,
    QuizQuestion,
    Topic,
    Transcript,
    User,
)
from app.models.enums import ActivityType, NotesSource, QuestionType, QuizScope
from app.schemas.quiz import (
    Action,
    AdaptiveQuizRequest,
    AttemptHistory,
    AttemptResult,
    AttemptSubmit,
    AttemptSummary,
    CourseTopicPerformance,
    GeneratedQuiz,
    LessonQuizRequest,
    QuestionOut,
    QuizOut,
    Recommendation,
    Recommendations,
    ReviewOut,
    RevisionLesson,
    TopicPerformanceOut,
    TopicResultOut,
)
from app.services.path_generator import subject_key
from app.services.quiz_generator import (
    BankQuestion,
    PastAttempt,
    QuizLesson,
    bank_for,
    next_difficulty,
    parse_ai_questions,
    scope_material,
    select_questions,
)
from app.services.scoring_service import Question, score_quiz
from app.services.topic_performance import AttemptTopics, TopicStatus, topic_performance
from app.services.transcript_service import get_transcript, youtube_video_id

router = APIRouter(prefix="/api")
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
                          difficulty=attempt.difficulty,
                          completed_at=as_utc(attempt.completed_at))   # SQLite reads back naive


async def _topic_order(session, attempt_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[str]]:
    """Each attempt's topics in the order they first appear in its quiz (question position).

    `topic_results` is stored as a JSON object, and PostgreSQL's JSONB does NOT keep the order of
    an object's keys (it sorts them by length, then bytes); SQLite does. So the order must come
    from something that has one: the questions' positions. One grouped query for all attempts.
    """
    if not attempt_ids:
        return {}
    first = func.min(QuizQuestion.position)
    rows = await session.execute(
        select(QuizAttemptAnswer.attempt_id, QuizAttemptAnswer.topic_id, first)
        .join(QuizQuestion, QuizQuestion.id == QuizAttemptAnswer.question_id)
        .where(QuizAttemptAnswer.attempt_id.in_(attempt_ids),
               QuizAttemptAnswer.topic_id.is_not(None))
        .group_by(QuizAttemptAnswer.attempt_id, QuizAttemptAnswer.topic_id))
    order: dict[uuid.UUID, list[tuple[int, str]]] = {}
    for attempt_id, topic_id, position in rows:
        order.setdefault(attempt_id, []).append((position, str(topic_id)))
    return {a: [t for _, t in sorted(pairs)] for a, pairs in order.items()}


def _ordered_topics(topic_results: dict, order: list[str]) -> dict:
    """topic_results with its keys in question order (any key without answers last, sorted)."""
    known = [t for t in order if t in topic_results]
    rest = sorted(t for t in topic_results if t not in set(known))
    return {t: topic_results[t] for t in known + rest}


async def _course_attempts(session, user: User, course_id: uuid.UUID):
    """Your attempts in a course, oldest first: (attempt, quiz title, topic results in question
    order). The order is explicit, so PostgreSQL and SQLite give the same answer."""
    rows = (await session.execute(
        select(QuizAttempt, Quiz.title).join(Quiz, Quiz.id == QuizAttempt.quiz_id)
        .where(QuizAttempt.user_id == user.id, QuizAttempt.course_id == course_id)
        .order_by(QuizAttempt.completed_at, QuizAttempt.created_at, QuizAttempt.id))).all()
    order = await _topic_order(session, [a.id for a, _ in rows])
    return [(a, title, _ordered_topics(a.topic_results, order.get(a.id, []))) for a, title in rows]


def _performance(attempts, names: dict[str, str]) -> list[TopicPerformanceOut]:
    results = topic_performance([
        AttemptTopics(completed_at=sortable_timestamp(a.completed_at), topics=topics)
        for a, _, topics in attempts])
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
    return QuizOut(**_quiz_out(quiz, await _topic_names(session, course.id)))


def _quiz_out(quiz: Quiz, names: dict[str, str]) -> dict:
    return {"id": quiz.id, "course_id": quiz.course_id, "title": quiz.title,
            "scope": quiz.scope, "lesson_id": quiz.lesson_id, "module_id": quiz.module_id,
            "topic_id": quiz.topic_id, "difficulty": quiz.difficulty, "source": quiz.source,
            "created_at": quiz.created_at,
            "questions": [_question_out(q, names) for q in quiz.questions]}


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

    return await _attempt_result(session, user, course, quiz, attempt,
                                 {item.question_id: item for item in result.review})


async def _attempt_result(session, user: User, course: Course, quiz: Quiz, attempt: QuizAttempt,
                          answers: dict) -> AttemptResult:
    """The full result (score, per-question review with the correct answers, updated topic
    labels). Built the same way right after submitting and when the attempt is read later, so a
    refreshed results page shows exactly what was shown the first time."""
    names = await _topic_names(session, course.id)
    attempts = await _course_attempts(session, user, course.id)
    topics = next((t for a, _, t in attempts if a.id == attempt.id), None)
    if topics is None:                      # not in this course's list (shouldn't happen)
        order = await _topic_order(session, [attempt.id])
        topics = _ordered_topics(attempt.topic_results, order.get(attempt.id, []))
    return AttemptResult(
        **_summary(attempt, quiz.title).model_dump(), course_id=course.id,
        topic_results=[TopicResultOut(topic_id=uuid.UUID(t), topic=names[t], **tally)
                       for t, tally in topics.items() if t in names],
        review=[ReviewOut(question_id=q.id, prompt=q.prompt, type=q.type, options=q.options,
                          selected=answers[q.id].selected, correct_answer=q.correct_answer,
                          is_correct=answers[q.id].is_correct, explanation=q.explanation,
                          topic=names.get(str(q.topic_id)) if q.topic_id else None)
                for q in quiz.questions],
        topic_performance=_performance(attempts, names))


@router.get("/quiz-attempts/{attempt_id}", response_model=AttemptResult)
async def get_attempt(attempt_id: uuid.UUID, user: CurrentUser,
                      session: SessionDep) -> AttemptResult:
    """One of YOUR attempts with its full review, e.g. to show the results page again after a
    refresh, or after a retried submission answered 409 already_submitted (Phase 10F)."""
    attempt = await session.scalar(select(QuizAttempt).where(QuizAttempt.id == attempt_id)
                                   .options(selectinload(QuizAttempt.answers)))
    if attempt is None or attempt.user_id != user.id:     # someone else's looks like none
        raise NotFound("Quiz attempt not found")
    try:
        quiz, course = await _get_quiz(session, user, attempt.quiz_id)
    except NotFound:
        raise NotFound("Quiz attempt not found") from None
    return await _attempt_result(session, user, course, quiz, attempt,
                                 {a.question_id: a for a in attempt.answers})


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
        score_trend=[_summary(attempt, title) for attempt, title, _ in attempts])


# ---------------------------------------------------------------------------------------------
# Generation (FR-4.1, FR-4.5, FR-4.6) and recommendations (FR-4.5)
# ---------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class _NewQuestion:
    type: str
    prompt: str
    options: tuple[str, ...]
    answer: int
    explanation: str
    topic: str | None
    difficulty: int
    source_lesson_id: uuid.UUID | None


async def _quiz_lessons(session, user: User, course: Course) -> list[QuizLesson]:
    lessons = ordered_lessons(course)
    progress = await progress_by_lesson(session, user.id, [x.id for x in lessons])
    out = []
    for module in course.modules:
        for lesson in module.lessons:
            row = progress.get(lesson.id)
            out.append(QuizLesson(
                id=lesson.id, module_id=module.id,
                topics=tuple(sorted(t.name for t in lesson.topics)),
                status=row.status if row else "not-started",
                completed_at=sortable_timestamp(row.completed_at)
                if row and row.completed_at else ""))
    return out


async def _past_attempts(session, user: User, course: Course,
                         names: dict[str, str]) -> list[PastAttempt]:
    """This learner's attempts, with topic IDs turned into names (the banks use names)."""
    return [PastAttempt(completed_at=sortable_timestamp(a.completed_at), score=a.score,
                        difficulty=a.difficulty,
                        topics={names[t]: v for t, v in topics.items() if t in names})
            for a, _, topics in await _course_attempts(session, user, course.id)]


async def _question_pool(session, user: User, course: Course) -> list[BankQuestion]:
    """The sample bank for the course subject, then the questions already generated for this
    course (yours or the owner's), without repeating a question. The bank comes first, so
    template courses select exactly like the frontend; AI and playlist courses, whose topics
    aren't in any bank, still get topic practice (FR-4.5)."""
    pool = bank_for(subject_key(course.subject, course.title))
    seen = {q.prompt.casefold() for q in pool}
    names = await _topic_names(session, course.id)
    rows = await session.scalars(
        select(QuizQuestion).join(Quiz, Quiz.id == QuizQuestion.quiz_id)
        .where(Quiz.course_id == course.id, Quiz.created_by.in_([user.id, course.owner_id]),
               QuizQuestion.type.in_(list(CHOICE_TYPES)))
        .order_by(Quiz.created_at, QuizQuestion.position))
    for row in rows:
        topic = names.get(str(row.topic_id)) if row.topic_id else None
        if topic is None or row.prompt.casefold() in seen:
            continue
        seen.add(row.prompt.casefold())
        pool.append(BankQuestion(id=str(row.id), topic=topic, prompt=row.prompt,
                                 options=tuple(row.options), answer=int(row.correct_answer),
                                 explanation=row.explanation, type=row.type,
                                 difficulty=row.difficulty))
    return pool


async def _save_quiz(session, user: User, course: Course, *, scope: QuizScope, title: str,
                     difficulty: int, source: str, questions: list[_NewQuestion],
                     lesson_id=None, module_id=None, topic_id=None) -> Quiz:
    topics = await resolve_topics(session, course.id,
                                  list(dict.fromkeys(q.topic for q in questions if q.topic)),
                                  await course_topics(session, course.id))
    await session.flush()    # new topics get their IDs when saved
    by_name = {t.name.casefold(): t.id for t in topics}
    quiz = Quiz(course_id=course.id, created_by=user.id, scope=scope, title=title,
                difficulty=difficulty, source=source, lesson_id=lesson_id, module_id=module_id,
                topic_id=topic_id, questions=[
                    QuizQuestion(position=i, type=q.type, prompt=q.prompt, options=list(q.options),
                                 correct_answer=str(q.answer), explanation=q.explanation,
                                 topic_id=by_name.get(q.topic.casefold()) if q.topic else None,
                                 difficulty=q.difficulty, source_lesson_id=q.source_lesson_id)
                    for i, q in enumerate(questions)])
    session.add(quiz)
    await session.flush()
    return quiz


def _from_bank(questions: list[BankQuestion]) -> list[_NewQuestion]:
    return [_NewQuestion(q.type, q.prompt, q.options, q.answer, q.explanation, q.topic,
                         q.difficulty, q.source_lesson_id) for q in questions]


def _no_questions(reason: str | None) -> Unprocessable:
    return Unprocessable("No sample questions match this lesson's topic tags. Try the course "
                         "practice.", details=[{"loc": ["path"], "msg": "No questions",
                                                "type": "no_questions",
                                                "fallback_reason": reason}])


@router.post("/lessons/{lesson_id}/generate-quiz", response_model=GeneratedQuiz,
             status_code=201)
async def generate_lesson_quiz(lesson_id: uuid.UUID, body: LessonQuizRequest,
                               user: GenerationUser, session: SessionDep,
                               provider: JSONProvider | None = Depends(get_ai_provider),
                               ) -> GeneratedQuiz:
    """Practice questions for one lesson (FR-4.1). AI writes them from your notes for the
    lesson (or its transcript); with nothing to base them on, in mock mode, or if the AI output
    fails validation, they come from the sample bank for the lesson's topics."""
    course, lesson, _ = await get_lesson(session, user, lesson_id)
    names = await _topic_names(session, course.id)
    lessons = await _quiz_lessons(session, user, course)
    attempts = await _past_attempts(session, user, course, names)
    difficulty = next_difficulty(attempts)
    topics = lesson_topic_names(course, lesson)

    notes = await session.scalar(select(LessonNotes).where(
        LessonNotes.lesson_id == lesson.id, LessonNotes.user_id == user.id))
    source_text: dict = {}
    if notes is not None:
        source_text["notes"] = {"summary": notes.summary, "takeaways": notes.takeaways,
                                "key_concepts": [{"term": c["term"], "definition": c["definition"]}
                                                 for c in notes.key_concepts]}
    else:
        transcript = await get_transcript(session, lesson.video_url)
        if transcript.text:
            source_text["transcript_excerpt"] = transcript.text

    pool = await _question_pool(session, user, course)

    def fallback() -> list[_NewQuestion]:
        return _from_bank(select_questions(pool, lessons, attempts, lesson_id=lesson.id,
                                           count=body.count))

    def parse(data: dict) -> list[_NewQuestion]:
        return [_NewQuestion(q.type, q.prompt, q.options, q.answer, q.explanation, q.topic,
                             q.difficulty, lesson.id)
                for q in parse_ai_questions(data, topics, body.count)]

    outcome = await ai_or_fallback(
        provider if source_text else None, task="quiz",
        data={"lesson_title": lesson.title, "lesson_topics": topics, "count": body.count,
              "target_difficulty": difficulty, **source_text},
        parse=parse, fallback=fallback)
    if not outcome.value:
        await session.commit()     # keep any cached transcript status
        raise _no_questions(outcome.fallback_reason)
    quiz = await _save_quiz(session, user, course, scope=QuizScope.LESSON,
                            title=f"{lesson.title} · Practice", difficulty=difficulty,
                            source=NotesSource.AI if outcome.source == "ai" else NotesSource.SAMPLE,
                            questions=outcome.value, lesson_id=lesson.id)
    await session.commit()
    return GeneratedQuiz(**_quiz_out(quiz, await _topic_names(session, course.id)),
                         fallback_reason=outcome.fallback_reason)


@router.post("/courses/{course_id}/adaptive-quiz", response_model=GeneratedQuiz, status_code=201)
async def adaptive_quiz(course_id: uuid.UUID, body: AdaptiveQuizRequest, user: GenerationUser,
                        session: SessionDep,
                        provider: JSONProvider | None = Depends(get_ai_provider),
                        ) -> GeneratedQuiz:
    """FR-4.6 adaptive mix (selected like the frontend's selectQuestions()), or FR-4.1/4.5
    module and topic quizzes: AI-written from your notes and cached transcripts when Groq is
    configured, otherwise (or if the AI result fails validation) selected the same way."""
    course, _ = await get_course(session, user, course_id, structure=True)
    names = await _topic_names(session, course.id)
    lessons = await _quiz_lessons(session, user, course)
    attempts = await _past_attempts(session, user, course, names)
    topic_name = module = None
    if body.topic_id is not None:
        topic_name = names.get(str(body.topic_id))
        if topic_name is None:
            raise Unprocessable("Topic not found in this course", details=[
                {"loc": ["body", "topic_id"], "msg": "Unknown topic", "type": "unknown_topic"}])
    if body.module_id is not None:
        module = next((m for m in course.modules if m.id == body.module_id), None)
        if module is None:
            raise Unprocessable("Module not found in this course", details=[
                {"loc": ["body", "module_id"], "msg": "Unknown module",
                 "type": "module_not_found"}])

    pool = await _question_pool(session, user, course)

    def selection() -> list[_NewQuestion]:
        return _from_bank(select_questions(pool, lessons, attempts, topic=topic_name,
                                           module_id=module.id if module else None,
                                           count=body.count))

    difficulty = next_difficulty(attempts)
    questions, source, reason = None, NotesSource.SAMPLE, None
    if module is not None or topic_name is not None:          # FR-4.1: AI-written if possible
        want_ai = (provider is not None) if body.use_ai is None else body.use_ai
        if want_ai and provider is None:
            reason = "ai_not_configured"
        elif want_ai:
            outcome = await _ai_scope_quiz(session, user, course, module, topic_name, names,
                                           body.count, difficulty, provider, selection)
            if outcome is not None:
                questions, reason = outcome.value, outcome.fallback_reason
                source = NotesSource.AI if outcome.source == "ai" else NotesSource.SAMPLE
    if questions is None:
        questions = selection()
    if not questions:
        raise _no_questions(reason)
    if topic_name:
        scope, title = QuizScope.TOPIC, f"{topic_name} · Focused practice"
    elif module:
        scope, title = QuizScope.MODULE, f"{module.title} · Practice"
    else:
        scope, title = QuizScope.ADAPTIVE, f"{course.title} · Mixed practice"
    quiz = await _save_quiz(session, user, course, scope=scope, title=title,
                            difficulty=difficulty, source=source, questions=questions,
                            module_id=body.module_id, topic_id=body.topic_id)
    await session.commit()
    return GeneratedQuiz(**_quiz_out(quiz, await _topic_names(session, course.id)),
                         fallback_reason=reason)


async def _ai_scope_quiz(session, user: User, course: Course, module, topic_name: str | None,
                         names: dict[str, str], count: int, difficulty: int,
                         provider: JSONProvider, selection):
    """AI questions for a module or a topic from your notes and *cached* transcripts of its
    lessons (never fetches transcripts here: a module could need 8 YouTube calls). Returns None
    when there's no material, so the caller uses the sample-bank selection without an AI call.
    """
    scoped = (list(module.lessons) if module is not None else
              [x for x in ordered_lessons(course) if any(t.name == topic_name for t in x.topics)])
    if not scoped:
        return None
    ids = [x.id for x in scoped]
    notes = {n.lesson_id: n for n in await session.scalars(select(LessonNotes).where(
        LessonNotes.user_id == user.id, LessonNotes.lesson_id.in_(ids)))}
    video_ids = {x.id: youtube_video_id(x.video_url) for x in scoped}
    cached = {t.video_id: t.text for t in await session.scalars(select(Transcript).where(
        Transcript.video_id.in_([v for v in video_ids.values() if v]),
        Transcript.status == "available"))}
    material = scope_material([
        (x.title,
         {"summary": notes[x.id].summary, "takeaways": notes[x.id].takeaways,
          "key_concepts": [{"term": c["term"], "definition": c["definition"]}
                           for c in notes[x.id].key_concepts]} if x.id in notes else None,
         cached.get(video_ids[x.id]))
        for x in scoped], get_settings().transcript_max_chars)
    if not material:
        return None
    topics = ([topic_name] if topic_name else
              sorted({t.name for x in scoped for t in x.topics}))

    def parse(data: dict) -> list[_NewQuestion]:
        questions = parse_ai_questions(data, topics, count)
        source_of = {t: next((x.id for x in scoped if any(tp.name == t for tp in x.topics)),
                             scoped[0].id) for t in topics}
        return [_NewQuestion(q.type, q.prompt, q.options, q.answer, q.explanation, q.topic,
                             q.difficulty, source_of.get(q.topic, scoped[0].id))
                for q in questions]

    return await ai_or_fallback(
        provider, task="quiz",
        data={"quiz_scope": "module" if module is not None else "topic",
              "title": module.title if module is not None else topic_name,
              "lesson_topics": topics, "count": count, "target_difficulty": difficulty,
              "lessons": material},
        parse=parse, fallback=selection)


@router.get("/courses/{course_id}/recommendations", response_model=Recommendations)
async def recommendations(course_id: uuid.UUID, user: CurrentUser,
                          session: SessionDep) -> Recommendations:
    """FR-4.5: for each Weak topic, the lessons tagged with it (in path order) with a link to
    your revision notes, a focused practice quiz, and "Add revision to plan" (FR-4.8)."""
    course, _ = await get_course(session, user, course_id, structure=True)
    names = await _topic_names(session, course.id)
    attempts = await _course_attempts(session, user, course.id)
    weak = [t for t in _performance(attempts, names) if t.status == TopicStatus.WEAK]
    lessons = ordered_lessons(course)
    with_notes = set(await session.scalars(select(LessonNotes.lesson_id).where(
        LessonNotes.user_id == user.id, LessonNotes.lesson_id.in_([x.id for x in lessons]))))
    plan = await plan_containing(session, user, course.id)
    return Recommendations(course_id=course.id, recommendations=[Recommendation(
        topic_id=t.topic_id, topic=t.topic, score=t.score,
        revision_lessons=[RevisionLesson(lesson_id=x.id, title=x.title,
                                         has_notes=x.id in with_notes)
                          for x in lessons if any(tp.id == t.topic_id for tp in x.topics)],
        practice_quiz=Action(method="POST", path=f"/api/courses/{course.id}/adaptive-quiz",
                             body={"topic_id": str(t.topic_id)}),
        add_to_plan=Action(method="POST", path=f"/api/study-plans/{plan.id}/revision-tasks",
                           body={"topic_id": str(t.topic_id)}) if plan else None)
        for t in weak])
