import uuid

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, Timestamps, UUIDPrimaryKey


class Topic(UUIDPrimaryKey, Timestamps, Base):
    """PRD §11 `topics`: the shared tag that links lessons (F1), key concepts (FR-2.9),
    quiz questions (F4) and revision tasks (F5)."""

    __tablename__ = "topics"
    __table_args__ = (sa.UniqueConstraint("course_id", "name", name="uq_topics_course_name"),)

    course_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("courses.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(sa.String(120))

    lessons: Mapped[list["Lesson"]] = relationship(  # noqa: F821
        secondary="lesson_topics", back_populates="topics"
    )
