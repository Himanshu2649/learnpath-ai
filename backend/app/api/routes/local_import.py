"""POST /api/me/import-local-data: the optional, one-time move of browser data to the server.

The mapping and every validation rule live in app/services/local_import.py (pure, unit-tested).
This route only checks "once per learner", then saves the plan in ONE transaction: either all of
it is imported or nothing is (any failure rolls back, and the import can be tried again).
Imported data becomes ordinary rows, owned by you, with new server IDs; nothing in it is shared.
"""

import json
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.deps import CurrentUser, SessionDep
from app.core.errors import Conflict, Unprocessable
from app.core.time import local_today, now_utc
from app.models import (
    ActivityEvent,
    BackgroundTask,
    Course,
    LearnerProfile,
    LearningPathNode,
    Lesson,
    LessonNotes,
    LessonProgress,
    Module,
    Quiz,
    QuizAttempt,
    QuizAttemptAnswer,
    QuizQuestion,
    StudySession,
    Topic,
)
from app.models.enums import ActivityType, QuizScope, TaskState
from app.schemas.local_import import LocalImportOut, LocalImportRequest
from app.services.local_import import ImportPlan, InvalidExport, build_plan
from app.services.rules import format_number, js_round_1
from app.services.scoring_service import Question, score_quiz

router = APIRouter(prefix="/api")
KIND = "import_local_data"
MAX_BYTES = 5_000_000


@router.post("/me/import-local-data", response_model=LocalImportOut)
async def import_local_data(body: LocalImportRequest, user: CurrentUser,
                            session: SessionDep) -> LocalImportOut:
    """Import the frontend's exported browser data into your account, once. Send
    `dry_run: true` first to see what would be imported and skipped."""
    if len(json.dumps(body.data)) > MAX_BYTES:
        raise Unprocessable("The export is too large (5 MB at most)", details=[
            {"loc": ["body", "data"], "msg": "Too large", "type": "export_too_large"}])
    done = await session.scalar(select(BackgroundTask.id).where(
        BackgroundTask.user_id == user.id, BackgroundTask.kind == KIND))
    if done is not None:
        raise Conflict("Your browser data was already imported", code="already_imported",
                       details={"task_id": str(done)})
    try:
        plan = build_plan(body.data, local_today(user.timezone))
    except InvalidExport as exc:
        raise Unprocessable("This isn't a LearnPath browser export", details=[
            {"loc": ["body", *path.split(".")], "msg": message, "type": "invalid_export"}
            for path, message in exc.problems]) from None
    if body.dry_run:
        return LocalImportOut(dry_run=True, imported=plan.counts(), skipped=plan.skipped,
                              course_ids=[], settings_updated=False)

    course_ids = await _save(session, user, plan, import_settings=body.import_settings)
    result = {"imported": plan.counts(), "skipped": plan.skipped,
              "course_ids": [str(i) for i in course_ids]}
    session.add(BackgroundTask(user_id=user.id, kind=KIND, state=TaskState.SUCCEEDED,
                               result=result, finished_at=now_utc()))
    try:
        await session.commit()
    except IntegrityError:        # a second import request won the race; nothing is saved
        await session.rollback()
        raise Conflict("Your browser data was already imported",
                       code="already_imported") from None
    return LocalImportOut(dry_run=False, imported=plan.counts(), skipped=plan.skipped,
                          course_ids=course_ids, settings_updated=body.import_settings)


def _local_day(user, moment: datetime):
    return local_today(user.timezone, moment)


async def _save_settings(session, user, plan: ImportPlan) -> None:
    profile = await session.scalar(select(LearnerProfile).where(LearnerProfile.user_id ==
                                                                user.id))
    s = plan.settings
    if s.name:
        user.name = s.name
    profile.daily_goal_minutes, profile.availability = s.daily_goal_minutes, s.availability
    for column in ("level", "weekly_minutes", "goal", "known_topics", "show_practice_tasks"):
        if getattr(s, column) is not None:
            setattr(profile, column, getattr(s, column))


async def _save(session, user, plan: ImportPlan, *, import_settings: bool = True
                ) -> list[uuid.UUID]:
    if import_settings:                 # opt-out (Phase 10H): keep the account's own settings
        await _save_settings(session, user, plan)

    course_of: dict[str, uuid.UUID] = {}
    lesson_of: dict[str, uuid.UUID] = {}
    topics_of: dict[uuid.UUID, dict[str, Topic]] = {}

    def topic(course_id: uuid.UUID, name: str) -> Topic:
        known = topics_of[course_id]
        if name.casefold() not in known:
            known[name.casefold()] = Topic(id=uuid.uuid4(), course_id=course_id, name=name)
            session.add(known[name.casefold()])
        return known[name.casefold()]

    later: list = []      # rows that need their lesson saved first
    base = now_utc()
    for index, record in enumerate(plan.courses):
        created = (datetime(record.created_on.year, record.created_on.month,
                            record.created_on.day, 12, tzinfo=UTC) if record.created_on
                   else base) + timedelta(microseconds=index)   # keeps the export's order
        course = Course(id=uuid.uuid4(), owner_id=user.id, title=record.title,
                        subject=record.subject, description=record.description,
                        level=record.level, prerequisites=record.prerequisites,
                        color=record.color, is_shared=False, created_at=created)
        session.add(course)
        course_of[record.ref] = course.id
        topics_of[course.id] = {}
        path_position = 0
        nodes: list[tuple[LearningPathNode, list[str]]] = []
        for m, module_record in enumerate(record.modules):
            module = Module(id=uuid.uuid4(), course_id=course.id, title=module_record.title,
                            position=m, locked=module_record.locked)
            session.add(module)
            for p, x in enumerate(module_record.lessons):
                node = LearningPathNode(course_id=course.id, path_position=path_position,
                                        prerequisite_lesson_ids=[])
                path_position += 1
                lesson = Lesson(id=uuid.uuid4(), course_id=course.id, module_id=module.id,
                                title=x.title, video_url=x.video_url,
                                video_minutes=x.video_minutes,
                                duration_minutes=x.duration_minutes,
                                duration_unknown=x.duration_unknown,
                                has_practice=x.has_practice, objectives=x.objectives,
                                description="", position=p, locked=x.locked, sample=x.sample,
                                topics=[topic(course.id, t) for t in x.topics], path_node=node)
                session.add(lesson)
                lesson_of[x.ref] = lesson.id
                nodes.append((node, x.prerequisite_refs))
                if x.status != "not-started" or x.suggested_skip:
                    later.append(LessonProgress(
                        user_id=user.id, lesson_id=lesson.id, status=x.status,
                        suggested_skip=x.suggested_skip, completed_at=x.completed_at,
                        completed_on=_local_day(user, x.completed_at) if x.completed_at
                        else None))
                if x.notes:
                    n = x.notes
                    later.append(LessonNotes(
                        lesson_id=lesson.id, user_id=user.id, summary=n.summary,
                        key_concepts=[{**c, "topic_id": str(topic(course.id, c["topic"]).id)
                                       if c["topic"] else None} for c in n.key_concepts],
                        takeaways=n.takeaways, revision_notes=n.revision_notes,
                        practice_tasks=n.practice_tasks, source=n.source,
                        low_confidence=n.low_confidence, generated_at=n.generated_at,
                        edited_at=n.edited_at, is_edited=n.edited_at is not None, version=1))
        # Prerequisites point at lessons of the same course (FR-1.4); others are dropped.
        in_course = {x.ref for mod in record.modules for x in mod.lessons}
        for node, refs in nodes:
            node.prerequisite_lesson_ids = [str(lesson_of[r]) for r in refs
                                            if r in in_course and r in lesson_of]

    # Save the courses first: sessions, events and quizzes point at them, and some of those
    # tables have no ORM relationship that would tell SQLAlchemy the insert order.
    await session.flush()
    session.add_all(later)
    for record in plan.sessions:
        row = StudySession(id=uuid.uuid4(), user_id=user.id,
                           course_id=course_of.get(record.course_ref),
                           lesson_id=lesson_of.get(record.lesson_ref) if record.lesson_ref
                           else None, date=record.date, minutes=record.minutes,
                           source=record.source)
        session.add(row)
        session.add(ActivityEvent(
            user_id=user.id, course_id=row.course_id, type=ActivityType.SESSION_LOGGED,
            ref_id=row.id, title=f"{format_number(js_round_1(record.minutes))} min study session",
            local_date=record.date))
    for record in plan.history:
        session.add(ActivityEvent(user_id=user.id, course_id=course_of.get(record.course_ref),
                                  type=record.type, title=record.title,
                                  local_date=record.date))

    await session.flush()
    attempts = []          # added after their quizzes: an answer points at its question
    for record in plan.attempts:
        course_id = course_of[record.course_ref]
        questions = [QuizQuestion(id=uuid.uuid4(), position=i, type=q.type, prompt=q.prompt,
                                  options=q.options, correct_answer=str(q.answer),
                                  explanation=q.explanation,
                                  topic_id=topic(course_id, q.topic).id if q.topic else None,
                                  difficulty=record.difficulty)
                     for i, q in enumerate(record.questions)]
        quiz = Quiz(id=uuid.uuid4(), course_id=course_id, created_by=user.id,
                    scope=QuizScope.ADAPTIVE, title=record.title, difficulty=record.difficulty,
                    source="sample", questions=questions)
        # Re-score with the backend's own rule, so imported attempts can't claim a score
        # their answers don't support.
        result = score_quiz([Question(q.id, str(q.topic_id) if q.topic_id else None,
                                      q.correct_answer) for q in questions],
                            {q.id: str(r.selected) if r.selected is not None else None
                             for q, r in zip(questions, record.questions, strict=True)})
        session.add(quiz)
        attempts.append(QuizAttempt(
            quiz_id=quiz.id, user_id=user.id, course_id=course_id,
            submission_key=uuid.uuid4(), score=result.score, correct=result.correct,
            total=result.total, difficulty=record.difficulty,
            topic_results={t: vars(tally) for t, tally in result.topics.items() if t},
            completed_at=record.completed_at,
            local_date=_local_day(user, record.completed_at),
            answers=[QuizAttemptAnswer(question_id=item.question_id,
                                       topic_id=q.topic_id, selected=item.selected,
                                       is_correct=item.is_correct)
                     for q, item in zip(questions, result.review, strict=True)]))
    await session.flush()
    session.add_all(attempts)
    await session.flush()
    return [course_of[c.ref] for c in plan.courses]
