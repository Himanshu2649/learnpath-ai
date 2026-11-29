import uuid

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, Timestamps, UUIDPrimaryKey


class Module(UUIDPrimaryKey, Timestamps, Base):
    """PRD §11 `modules`: belongs to a course; ordered by position. FR-1.2 groups 2–8 lessons
    per module (enforced by the path generator, since users may temporarily edit outside it)."""

    __tablename__ = "modules"

    course_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("courses.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(sa.String(200))
    position: Mapped[int] = mapped_column(sa.Integer, default=0)
    locked: Mapped[bool] = mapped_column(sa.Boolean, default=False)  # FR-1.8

    course: Mapped["Course"] = relationship(back_populates="modules")  # noqa: F821
    lessons: Mapped[list["Lesson"]] = relationship(  # noqa: F821
        back_populates="module", cascade="all, delete-orphan", order_by="Lesson.position"
    )
