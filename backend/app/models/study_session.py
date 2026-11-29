import datetime as dt
import uuid

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Timestamps, UUIDPrimaryKey, enum_column
from app.models.enums import SessionSource, values


class StudySession(UUIDPrimaryKey, Timestamps, Base):
    """PRD §11 `study_sessions`: user study time by date, lesson, and source (timer / manual).

    `date` is the learner's local calendar date (FR-3.5). Sessions under 1 minute are rejected
    before they reach this table (FR-3.1), and the CHECK constraint backs that up.
    """

    __tablename__ = "study_sessions"
    __table_args__ = (
        sa.CheckConstraint("minutes >= 1 AND minutes <= 1440", name="minutes_range"),
        sa.Index("ix_study_sessions_user_date", "user_id", "date"),
        # Idempotency (Phase 10E, migration 0008): resending the same session (a retry after a
        # timeout) can't save it twice. NULL keys (older clients, manual logs) don't clash.
        sa.UniqueConstraint("user_id", "submission_key", name="uq_study_sessions_submission"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id", ondelete="CASCADE"))
    course_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("courses.id", ondelete="SET NULL"), index=True
    )
    lesson_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("lessons.id", ondelete="SET NULL")
    )
    date: Mapped[dt.date] = mapped_column(sa.Date)
    minutes: Mapped[float] = mapped_column(sa.Float)
    source: Mapped[str] = mapped_column(enum_column(*values(SessionSource), name="session_source"))
    submission_key: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
