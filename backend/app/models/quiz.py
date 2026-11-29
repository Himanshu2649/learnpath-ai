import uuid

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, Timestamps, UUIDPrimaryKey, enum_column
from app.models.enums import NotesSource, QuizScope, values


class Quiz(UUIDPrimaryKey, Timestamps, Base):
    """PRD §11 `quizzes`: associated with a course, and optionally a lesson, module, or topic."""

    __tablename__ = "quizzes"
    __table_args__ = (sa.CheckConstraint("difficulty BETWEEN 1 AND 3", name="difficulty_range"),)

    course_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("courses.id", ondelete="CASCADE"), index=True
    )
    created_by: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id", ondelete="CASCADE"))
    scope: Mapped[str] = mapped_column(enum_column(*values(QuizScope), name="quiz_scope"))
    lesson_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("lessons.id", ondelete="SET NULL")
    )
    module_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("modules.id", ondelete="SET NULL")
    )
    topic_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("topics.id", ondelete="SET NULL")
    )
    # Shown in history ("JavaScript · Mixed practice · 60%"); added in migration 0002.
    title: Mapped[str] = mapped_column(sa.String(200), default="", server_default="")
    difficulty: Mapped[int] = mapped_column(sa.Integer, default=1)
    source: Mapped[str] = mapped_column(enum_column(*values(NotesSource), name="quiz_source"))

    questions: Mapped[list["QuizQuestion"]] = relationship(  # noqa: F821
        back_populates="quiz", cascade="all, delete-orphan", order_by="QuizQuestion.position"
    )
