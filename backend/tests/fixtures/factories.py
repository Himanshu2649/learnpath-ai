"""Test-data builders shared by integration tests and the demo seed script.

Quizzes are inserted directly because quiz *generation* endpoints arrive in Phase 5. The
questions come from the frontend's own sample bank (app/data/question_bank_javascript.json,
exported by scripts/generate_parity_fixtures.mjs), so both sides score the same questions.
"""

import json
import uuid
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Quiz, QuizQuestion, Topic
from app.models.enums import NotesSource, QuestionType, QuizScope

BANK = json.loads((Path(__file__).parents[2] / "app" / "data"
                   / "question_bank_javascript.json").read_text())
BANK_BY_ID = {q["id"]: q for q in BANK}
FRONTEND_TYPES = {"MCQ": QuestionType.MCQ, "True / False": QuestionType.TRUE_FALSE}


async def topic_ids(session: AsyncSession, course_id: uuid.UUID,
                    names: set[str]) -> dict[str, uuid.UUID]:
    existing = {t.name: t for t in await session.scalars(
        select(Topic).where(Topic.course_id == course_id))}
    for name in names - existing.keys():
        existing[name] = Topic(course_id=course_id, name=name)
        session.add(existing[name])
    await session.flush()
    return {name: existing[name].id for name in names}


async def create_quiz(session: AsyncSession, course_id: uuid.UUID, created_by: uuid.UUID,
                      bank_ids: list[str], title: str = "JavaScript · Mixed practice",
                      difficulty: int = 1) -> Quiz:
    questions = [BANK_BY_ID[i] for i in bank_ids]
    topics = await topic_ids(session, course_id, {q["topic"] for q in questions})
    quiz = Quiz(course_id=course_id, created_by=created_by, scope=QuizScope.ADAPTIVE,
                title=title, difficulty=difficulty, source=NotesSource.SAMPLE, questions=[
                    QuizQuestion(position=i, type=FRONTEND_TYPES[q["type"]], prompt=q["prompt"],
                                 options=q["options"], correct_answer=str(q["answer"]),
                                 explanation=q["explanation"], topic_id=topics[q["topic"]],
                                 difficulty=1)
                    for i, q in enumerate(questions)])
    session.add(quiz)
    await session.commit()
    return quiz
