import uuid
from datetime import date

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Timestamps, UUIDPrimaryKey, enum_column
from app.models.enums import ActivityType, values


class ActivityEvent(UUIDPrimaryKey, Timestamps, Base):
    """PRD §11 `activity_events`: recent learning history (F3 "last 10 events").

    `ref_id` points at the thing the event is about (lesson, quiz attempt, session, plan).
    It is a plain UUID, not a foreign key, so history survives when that thing is deleted.
    """

    __tablename__ = "activity_events"
    __table_args__ = (sa.Index("ix_activity_events_user_created", "user_id", "created_at"),)

    user_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id", ondelete="CASCADE"))
    course_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("courses.id", ondelete="SET NULL")
    )
    type: Mapped[str] = mapped_column(enum_column(*values(ActivityType), name="activity_type"))
    ref_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    title: Mapped[str] = mapped_column(sa.String(200), default="")
    local_date: Mapped[date] = mapped_column(sa.Date)  # learner's local day, for streaks
