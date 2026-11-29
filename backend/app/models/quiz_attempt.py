import uuid
from datetime import date, datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, JSONType, Timestamps, UUIDPrimaryKey


class QuizAttempt(UUIDPrimaryKey, Timestamps, Base):
    """PRD §11 `quiz_attempts`: a user's submitted answers and score (FR-4.7).

    Double submission (FR-4.9) is blocked by the database itself: the client sends a
    `submission_key` (a UUID it generates when the quiz opens), and the unique constraint means a
    second identical POST cannot create a second attempt, even if two requests race.
    """

    __tablename__ = "quiz_attempts"
    __table_args__ = (
        sa.UniqueConstraint("user_id", "submission_key", name="uq_quiz_attempts_submission"),
        sa.CheckConstraint("score BETWEEN 0 AND 100", name="score_range"),
        sa.Index("ix_quiz_attempts_user_completed", "user_id", "completed_at"),
    )

    quiz_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("quizzes.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id", ondelete="CASCADE"))
    course_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("courses.id", ondelete="CASCADE"), index=True
    )
    submission_key: Mapped[uuid.UUID] = mapped_column(sa.Uuid)
    score: Mapped[int] = mapped_column(sa.Integer)  # percent, correct ÷ total, rounded
    correct: Mapped[int] = mapped_column(sa.Integer)
    total: Mapped[int] = mapped_column(sa.Integer)
    difficulty: Mapped[int] = mapped_column(sa.Integer, default=1)
    # {topicId: {"correct": n, "total": n, "answered": n}}  (PRD §11 topicResults)
    topic_results: Mapped[dict] = mapped_column(JSONType, default=dict)
    completed_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True))
    local_date: Mapped[date] = mapped_column(sa.Date)  # counts as an active day (F3)

    answers: Mapped[list["QuizAttemptAnswer"]] = relationship(  # noqa: F821
        back_populates="attempt", cascade="all, delete-orphan"
    )
