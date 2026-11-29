"""Database-level rules: constraints, cascades and rollback (PRD §11 "PostgreSQL tables with
appropriate foreign keys, constraints, and migrations"). Rows are written *directly*, bypassing
the API, to prove the database itself refuses bad data. Runs on SQLite and on PostgreSQL
(TEST_DATABASE_URL).
"""

import uuid
from datetime import UTC, date, datetime

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.models import (
    ActivityEvent,
    Course,
    LearnerProfile,
    Lesson,
    LessonNotes,
    LessonProgress,
    LessonTopic,
    Module,
    PlanTask,
    Playlist,
    Quiz,
    QuizAttempt,
    QuizQuestion,
    StudyPlan,
    StudySession,
    Topic,
    User,
)


async def make_world(session):
    user = User(name="U", email=f"{uuid.uuid4().hex}@example.com", hashed_password="x")
    session.add(user)
    await session.flush()
    course = Course(owner_id=user.id, title="C")
    session.add(course)
    await session.flush()
    module = Module(course_id=course.id, title="M")
    session.add(module)
    await session.flush()
    lesson = Lesson(course_id=course.id, module_id=module.id, title="L", duration_minutes=20)
    topic = Topic(course_id=course.id, name="T")
    session.add_all([lesson, topic])
    await session.flush()
    return user, course, module, lesson, topic


async def rejected(session, *rows):
    """The database must refuse these rows; then the session is usable again."""
    session.add_all(rows)
    with pytest.raises(IntegrityError):
        await session.flush()
    await session.rollback()


@pytest.mark.parametrize("bad", [
    "profile_goal_low", "profile_goal_high", "session_short", "session_long", "plan_dates",
    "task_no_target", "task_zero", "quiz_difficulty", "question_difficulty", "attempt_score",
    "lesson_duration", "lesson_video"])
async def test_check_constraints(session, bad):
    user, course, module, lesson, topic = await make_world(session)
    plan = StudyPlan(user_id=user.id, course_id=course.id, start_date=date(2030, 1, 1),
                     deadline=date(2030, 2, 1), availability={})
    quiz = Quiz(course_id=course.id, created_by=user.id, scope="lesson", source="sample")
    if bad.startswith(("task", "question", "attempt")):
        session.add_all([plan, quiz])
        await session.flush()
    rows = {
        "profile_goal_low": LearnerProfile(user_id=user.id, daily_goal_minutes=9),       # F3
        "profile_goal_high": LearnerProfile(user_id=user.id, daily_goal_minutes=241),
        "session_short": StudySession(user_id=user.id, date=date(2026, 1, 1), minutes=0.5,
                                      source="manual"),                                  # FR-3.1
        "session_long": StudySession(user_id=user.id, date=date(2026, 1, 1), minutes=1441,
                                     source="manual"),
        "plan_dates": StudyPlan(user_id=user.id, course_id=course.id,
                                start_date=date(2030, 2, 1), deadline=date(2030, 1, 1),
                                availability={}),                                        # FR-5.1
        "task_no_target": PlanTask(plan_id=plan.id, date=date(2030, 1, 1), planned_minutes=10),
        "task_zero": PlanTask(plan_id=plan.id, date=date(2030, 1, 1), lesson_id=lesson.id,
                              planned_minutes=0),
        "quiz_difficulty": Quiz(course_id=course.id, created_by=user.id, scope="lesson",
                                source="sample", difficulty=4),
        "question_difficulty": QuizQuestion(quiz_id=quiz.id, type="mcq", prompt="?",
                                            correct_answer="0", difficulty=0),
        "attempt_score": QuizAttempt(quiz_id=quiz.id, user_id=user.id, course_id=course.id,
                                     submission_key=uuid.uuid4(), score=101, correct=1, total=1,
                                     completed_at=datetime.now(UTC), local_date=date.today()),
        "lesson_duration": Lesson(course_id=course.id, module_id=module.id, title="X",
                                  duration_minutes=-1),
        "lesson_video": Lesson(course_id=course.id, module_id=module.id, title="X",
                               video_minutes=-5),
    }
    await rejected(session, rows[bad])


@pytest.mark.parametrize("bad", ["status", "role", "question_type"])
async def test_enum_columns_only_take_known_values(session, bad):
    user, course, module, lesson, topic = await make_world(session)
    rows = {
        "status": LessonProgress(user_id=user.id, lesson_id=lesson.id, status="finished"),
        "role": User(name="A", email="a@example.com", hashed_password="x", role="admin"),
        "question_type": Quiz(course_id=course.id, created_by=user.id, scope="everything",
                              source="sample"),
    }
    await rejected(session, rows[bad])


@pytest.mark.parametrize("bad", ["email", "progress", "notes", "plan", "topic", "lesson_topic",
                                 "attempt_key"])
async def test_unique_constraints(session, bad):
    user, course, module, lesson, topic = await make_world(session)
    quiz = Quiz(course_id=course.id, created_by=user.id, scope="lesson", source="sample")
    session.add(quiz)
    await session.flush()
    key = uuid.uuid4()

    def attempt():
        return QuizAttempt(quiz_id=quiz.id, user_id=user.id, course_id=course.id,
                           submission_key=key, score=0, correct=0, total=1,
                           completed_at=datetime.now(UTC), local_date=date.today())

    pairs = {
        "email": lambda: User(name="B", email=user.email, hashed_password="x"),
        "progress": lambda: LessonProgress(user_id=user.id, lesson_id=lesson.id),
        "notes": lambda: LessonNotes(lesson_id=lesson.id, user_id=user.id, source="manual"),
        "plan": lambda: StudyPlan(user_id=user.id, course_id=course.id,
                                  start_date=date(2030, 1, 1), deadline=date(2030, 1, 2),
                                  availability={}),
        "topic": lambda: Topic(course_id=course.id, name="T2"),
        "lesson_topic": lambda: LessonTopic(lesson_id=lesson.id, topic_id=topic.id),
        "attempt_key": attempt,                                           # FR-4.9
    }
    if bad == "topic":
        await rejected(session, Topic(course_id=course.id, name="T"))      # same name
        return
    if bad != "email":
        session.add(pairs[bad]())
        await session.flush()
    await rejected(session, pairs[bad]())


async def test_foreign_keys_are_enforced(session):
    user, course, module, lesson, topic = await make_world(session)
    await rejected(session, Lesson(course_id=course.id, module_id=uuid.uuid4(), title="Orphan"))
    await rejected(session, StudySession(user_id=uuid.uuid4(), date=date(2026, 1, 1), minutes=5,
                                         source="manual"))


async def test_deleting_a_course_cascades_but_keeps_study_history(session):
    """Course delete removes everything inside it; study sessions and history events stay,
    with course_id set to NULL, so streaks and study time don't change."""
    user, course, module, lesson, topic = await make_world(session)
    quiz = Quiz(course_id=course.id, created_by=user.id, scope="lesson", source="sample")
    plan = StudyPlan(user_id=user.id, course_id=course.id, start_date=date(2030, 1, 1),
                     deadline=date(2030, 2, 1), availability={})
    session.add_all([quiz, plan])
    await session.flush()
    session.add_all([
        LessonProgress(user_id=user.id, lesson_id=lesson.id, status="completed"),
        LessonNotes(lesson_id=lesson.id, user_id=user.id, source="manual"),
        LessonTopic(lesson_id=lesson.id, topic_id=topic.id),
        QuizQuestion(quiz_id=quiz.id, type="mcq", prompt="?", correct_answer="0",
                     topic_id=topic.id),
        PlanTask(plan_id=plan.id, date=date(2030, 1, 1), lesson_id=lesson.id, planned_minutes=20),
        Playlist(course_id=course.id, source_url="https://www.youtube.com/playlist?list=PLx",
                 import_status="completed"),
        StudySession(user_id=user.id, course_id=course.id, lesson_id=lesson.id,
                     date=date(2026, 1, 1), minutes=30, source="timer"),
        ActivityEvent(user_id=user.id, course_id=course.id, type="lesson_completed",
                      local_date=date(2026, 1, 1)),
    ])
    await session.commit()
    await session.execute(Course.__table__.delete().where(Course.id == course.id))
    await session.commit()

    for model in (Module, Lesson, Topic, LessonProgress, LessonNotes, LessonTopic, Quiz,
                  QuizQuestion, StudyPlan, PlanTask, Playlist):
        assert await session.scalar(select(func.count()).select_from(model)) == 0, model
    kept = (await session.scalars(select(StudySession))).one()
    event = (await session.scalars(select(ActivityEvent))).one()
    assert (kept.minutes, kept.course_id, kept.lesson_id, event.course_id) == (30, None, None,
                                                                               None)


async def test_deleting_a_user_removes_their_data(session):
    user, course, module, lesson, topic = await make_world(session)
    session.add(StudySession(user_id=user.id, date=date(2026, 1, 1), minutes=5, source="manual"))
    await session.commit()
    await session.execute(User.__table__.delete().where(User.id == user.id))
    await session.commit()
    for model in (Course, Lesson, StudySession):
        assert await session.scalar(select(func.count()).select_from(model)) == 0, model


async def test_a_failed_request_leaves_nothing_behind(client, register, build, session):
    """Transaction rollback: when a request fails halfway, none of its changes are saved."""
    user = await register()
    ids = await build(user, {"M": ["A", "B"]})
    await client.patch(f"/api/lessons/{ids['B']}", json={"prerequisite_ids": [ids["A"]]},
                       headers=user["headers"])
    # Adds a topic + lesson, then fails on the prerequisite rule → nothing may remain.
    bad = await client.post(f"/api/courses/{ids['course']}/lessons", headers=user["headers"],
                            json={"module_id": ids["M"], "title": "Half", "position": 0,
                                  "topics": ["Brand new topic"], "prerequisite_ids": [ids["B"]]})
    assert bad.status_code == 422
    assert await session.scalar(select(func.count()).select_from(Lesson)) == 2
    assert await session.scalar(select(Topic).where(Topic.name == "Brand new topic")) is None
    # A plan request that fails validation creates no plan.
    invalid = await client.post(f"/api/courses/{ids['course']}/study-plan",
                                headers=user["headers"], json={
                                    "start_date": "2030-01-07", "deadline": "2030-01-20",
                                    "availability": {d: 0 for d in ("mon", "tue", "wed", "thu",
                                                                    "fri", "sat", "sun")}})
    assert invalid.status_code == 422
    assert await session.scalar(select(func.count()).select_from(StudyPlan)) == 0
