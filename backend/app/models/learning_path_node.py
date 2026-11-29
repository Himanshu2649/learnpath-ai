import uuid

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, JSONType, Timestamps, UUIDPrimaryKey


class LearningPathNode(UUIDPrimaryKey, Timestamps, Base):
    """PRD §11 `learning_path_nodes`: links lessons to pathway positions and prerequisites.

    One node per lesson. `path_position` is the lesson's order across the *whole* course
    (module order, then lesson order), which F4 recommendations and the F5 planner use as
    "path order". `prerequisite_lesson_ids` holds lesson IDs (FR-1.4); the path service checks
    they exist in the same course and appear earlier in the path.
    """

    __tablename__ = "learning_path_nodes"

    course_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("courses.id", ondelete="CASCADE"), index=True
    )
    lesson_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("lessons.id", ondelete="CASCADE"), unique=True
    )
    path_position: Mapped[int] = mapped_column(sa.Integer, default=0)
    prerequisite_lesson_ids: Mapped[list[str]] = mapped_column(JSONType, default=list)

    lesson: Mapped["Lesson"] = relationship(back_populates="path_node")  # noqa: F821
