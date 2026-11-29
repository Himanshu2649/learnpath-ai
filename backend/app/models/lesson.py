import uuid

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, JSONType, Timestamps, UUIDPrimaryKey


class Lesson(UUIDPrimaryKey, Timestamps, Base):
    """PRD §11 `lessons`: belongs to a course and a module.

    The lesson *status* is per learner, so it lives in `lesson_progress`, not here.
    Prerequisites and path position live in `learning_path_nodes`.
    """

    __tablename__ = "lessons"
    __table_args__ = (
        sa.CheckConstraint("video_minutes IS NULL OR video_minutes >= 0", name="video_minutes"),
        sa.CheckConstraint("duration_minutes >= 0", name="duration_minutes"),
    )

    course_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("courses.id", ondelete="CASCADE"), index=True
    )
    module_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("modules.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(sa.String(200))
    video_url: Mapped[str | None] = mapped_column(sa.String(500))
    video_minutes: Mapped[float | None] = mapped_column(sa.Float)  # NULL = unknown length
    # F1 rule: videoMinutes × paceFactor + practiceMinutes (calculated in services/path_generator)
    duration_minutes: Mapped[float] = mapped_column(sa.Float, default=0)
    duration_unknown: Mapped[bool] = mapped_column(sa.Boolean, default=False)
    has_practice: Mapped[bool] = mapped_column(sa.Boolean, default=True)
    objectives: Mapped[list[str]] = mapped_column(JSONType, default=list)
    description: Mapped[str] = mapped_column(sa.Text, default="")
    position: Mapped[int] = mapped_column(sa.Integer, default=0)  # position inside its module
    locked: Mapped[bool] = mapped_column(sa.Boolean, default=False)  # FR-1.8 user-edited → locked
    sample: Mapped[bool] = mapped_column(sa.Boolean, default=False)

    module: Mapped["Module"] = relationship(back_populates="lessons")  # noqa: F821
    path_node: Mapped["LearningPathNode | None"] = relationship(  # noqa: F821
        back_populates="lesson", uselist=False, cascade="all, delete-orphan"
    )
    topics: Mapped[list["Topic"]] = relationship(  # noqa: F821
        secondary="lesson_topics", back_populates="lessons"
    )
