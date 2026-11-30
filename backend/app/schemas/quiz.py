"""Schemas for quizzes, attempts (FR-4.2, FR-4.7, FR-4.9) and topic performance (FR-4.3/4.4)."""

import uuid
from datetime import datetime

from pydantic import BaseModel, Field, StrictInt, StrictStr, model_validator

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
    course_id: uuid.UUID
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


# ---------- generation (FR-4.1, FR-4.5, FR-4.6) ----------

class LessonQuizRequest(StrictModel):
    count: int = Field(default=5, ge=3, le=10)


class AdaptiveQuizRequest(StrictModel):
    """No scope → adaptive mix (FR-4.6). topic_id → focused practice (FR-4.5). module_id →
    module quiz (FR-4.1). Send at most one."""

    topic_id: uuid.UUID | None = None
    module_id: uuid.UUID | None = None
    count: int = Field(default=10, ge=3, le=10)
    use_ai: bool | None = Field(
        default=None, description="Topic/module quizzes only (FR-4.1). null = AI when Groq is "
        "configured and you have notes or cached transcripts for those lessons; false = sample "
        "bank only. The adaptive mix (no scope) is always a selection (FR-4.6)")

    @model_validator(mode="after")
    def _one_scope(self):
        if self.topic_id and self.module_id:
            raise ValueError("Send topic_id or module_id, not both")
        return self


class GeneratedQuiz(QuizOut):
    fallback_reason: str | None = Field(description="Why AI output wasn't used; null if it "
                                                    "was, or for bank-only quizzes")


class RevisionLesson(BaseModel):
    lesson_id: uuid.UUID
    title: str
    has_notes: bool = Field(description="Your revision notes exist for this lesson")


class Action(BaseModel):
    method: str
    path: str
    body: dict


class Recommendation(BaseModel):
    topic_id: uuid.UUID
    topic: str
    score: float
    revision_lessons: list[RevisionLesson] = Field(description="Tagged with the topic, in path "
                                                               "order")
    practice_quiz: Action
    add_to_plan: Action | None = Field(description="Needs a study plan for this course")


class Recommendations(BaseModel):
    course_id: uuid.UUID
    recommendations: list[Recommendation]
