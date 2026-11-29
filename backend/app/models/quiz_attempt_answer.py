import uuid

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, UUIDPrimaryKey


class QuizAttemptAnswer(UUIDPrimaryKey, Base):
    """PRD §11 `quiz_attempt_answers`: per-question correctness, used for topic performance.

    `selected` is NULL for an unanswered question, which counts as incorrect (FR-4.9).
    """

    __tablename__ = "quiz_attempt_answers"

    attempt_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("quiz_attempts.id", ondelete="CASCADE"), index=True
    )
    question_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("quiz_questions.id", ondelete="CASCADE")
    )
    topic_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("topics.id", ondelete="SET NULL"), index=True
    )
    selected: Mapped[str | None] = mapped_column(sa.String(500))
    is_correct: Mapped[bool] = mapped_column(sa.Boolean)

    attempt: Mapped["QuizAttempt"] = relationship(back_populates="answers")  # noqa: F821
