import uuid

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, JSONType, Timestamps, UUIDPrimaryKey, enum_column
from app.models.enums import QuestionType, values


class QuizQuestion(UUIDPrimaryKey, Timestamps, Base):
    """PRD §11 `quiz_questions`: tagged with topic_id and difficulty (F4 question model).

    `correct_answer` is stored as text: an option index ("2") for mcq, "true"/"false" for
    true-false. It is never sent to the learner before they submit (FR-4.2).
    """

    __tablename__ = "quiz_questions"
    __table_args__ = (sa.CheckConstraint("difficulty BETWEEN 1 AND 3", name="difficulty_range"),)

    quiz_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("quizzes.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int] = mapped_column(sa.Integer, default=0)
    type: Mapped[str] = mapped_column(enum_column(*values(QuestionType), name="question_type"))
    prompt: Mapped[str] = mapped_column(sa.Text)
    options: Mapped[list[str]] = mapped_column(JSONType, default=list)
    correct_answer: Mapped[str] = mapped_column(sa.String(500))
    explanation: Mapped[str] = mapped_column(sa.Text, default="")
    topic_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("topics.id", ondelete="SET NULL"), index=True
    )
    difficulty: Mapped[int] = mapped_column(sa.Integer, default=1)
    source_lesson_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("lessons.id", ondelete="SET NULL")
    )

    quiz: Mapped["Quiz"] = relationship(back_populates="questions")  # noqa: F821
