"""Schemas for quizzes, attempts (FR-4.2, FR-4.7, FR-4.9) and topic performance (FR-4.3/4.4)."""

import uuid
from datetime import datetime

from pydantic import BaseModel, Field, StrictInt, StrictStr

from app.models.enums import NotesSource, QuestionType, QuizScope
from app.schemas.common import StrictModel


class QuestionOut(BaseModel):
    """What a learner sees *before* submitting: no correct answer, no explanation."""

    id: uuid.UUID
    position: int
    type: QuestionType
    prompt: str
    options: list[str]
    topic_id: uuid.UUID | None
    topic: str | None
    difficulty: int


class QuizOut(BaseModel):
    id: uuid.UUID
    course_id: uuid.UUID
    title: str
    scope: QuizScope
    lesson_id: uuid.UUID | None
    module_id: uuid.UUID | None
    topic_id: uuid.UUID | None
    difficulty: int
    source: NotesSource
    created_at: datetime
    questions: list[QuestionOut]


class AttemptSubmit(StrictModel):
    submission_key: uuid.UUID = Field(
        description="A UUID the client creates when the quiz opens. Re-sending the same key "
                    "can't create a second attempt (FR-4.9).")
    # Strict types: plain `int` would quietly accept true/false and "2" as option indexes.
    answers: dict[uuid.UUID, StrictInt | StrictStr | None] = Field(
        description="question_id → option index (mcq / true-false) or text (short-answer); "
                    "null or missing = unanswered")
    allow_unanswered: bool = Field(
        default=False,
        description="FR-4.9: false → 409 listing unanswered questions; true → submit anyway, "
                    "unanswered count as incorrect")


class TopicResultOut(BaseModel):
    topic_id: uuid.UUID
    topic: str
    correct: int
    total: int
    answered: int


class ReviewOut(BaseModel):
    """Shown *after* submission (FR-4.2): your answer, the correct one, and why."""

    question_id: uuid.UUID
    prompt: str
    type: QuestionType
    options: list[str]
    selected: str | None
    correct_answer: str
    is_correct: bool
    explanation: str
    topic: str | None


class TopicPerformanceOut(BaseModel):
    topic_id: uuid.UUID
    topic: str
    correct: int
    total: int
    answered: int
    score: float = Field(description="Accuracy % over your last 3 attempts with this topic")
    status: str = Field(description="weak | needs-review | strong | not-enough-data")
    label: str = Field(description='"Weak", "Needs review", "Strong" or "Not enough data"')


class AttemptSummary(BaseModel):
    id: uuid.UUID
    quiz_id: uuid.UUID
    quiz_title: str
    score: int
    correct: int
    total: int
    difficulty: int
    completed_at: datetime


class AttemptResult(AttemptSummary):
    topic_results: list[TopicResultOut]
    review: list[ReviewOut]
    topic_performance: list[TopicPerformanceOut] = Field(
        description="Your updated topic labels for this course")


class AttemptHistory(BaseModel):
    attempts: list[AttemptSummary] = Field(description="Newest first")
    trend: list[int] = Field(description="Scores oldest → newest, for the trend chart")


class CourseTopicPerformance(BaseModel):
    course_id: uuid.UUID
    topics: list[TopicPerformanceOut]
    score_trend: list[AttemptSummary] = Field(description="All your attempts in this course, "
                                                          "oldest → newest (FR-4.7)")
