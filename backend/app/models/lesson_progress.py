import uuid
from datetime import date, datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Timestamps, UUIDPrimaryKey, enum_column
from app.models.enums import LessonStatus, values


class LessonProgress(UUIDPrimaryKey, Timestamps, Base):
    """PRD §11 `lesson_progress`: User × lesson status (completed, skipped, ...) and timestamps.

    A missing row means "not-started". A tutor's shared course gives each learner their own rows.
    """

    __tablename__ = "lesson_progress"
    __table_args__ = (sa.UniqueConstraint("user_id", "lesson_id", name="uq_lesson_progress_user"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    lesson_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("lessons.id", ondelete="CASCADE"), index=True
    )
    status: Mapped[str] = mapped_column(
        enum_column(*values(LessonStatus), name="lesson_status"), default=LessonStatus.NOT_STARTED
    )
    # FR-5.5 skip is reversible: remember what the status was before skipping.
    previous_status: Mapped[str | None] = mapped_column(sa.String(32))
    suggested_skip: Mapped[bool] = mapped_column(sa.Boolean, default=False)  # FR-1.5
    completed_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    completed_on: Mapped[date | None] = mapped_column(sa.Date)  # learner's *local* date (FR-3.5)
