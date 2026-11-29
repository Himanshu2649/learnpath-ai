import uuid
from datetime import date

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, JSONType, Timestamps, UUIDPrimaryKey, enum_column
from app.models.enums import Level, values

DEFAULT_AVAILABILITY = {"mon": 60, "tue": 60, "wed": 60, "thu": 60, "fri": 60, "sat": 0, "sun": 0}


class LearnerProfile(UUIDPrimaryKey, Timestamps, Base):
    """PRD §11 `learner_profiles`: one per user. Feeds F1 (goal/level/known topics),
    F3 (daily goal) and F5 (availability)."""

    __tablename__ = "learner_profiles"
    __table_args__ = (
        # F3: "Daily goal ... default 30, range 10–240", enforced by the database too.
        sa.CheckConstraint("daily_goal_minutes BETWEEN 10 AND 240", name="daily_goal_range"),
        sa.CheckConstraint("weekly_minutes >= 0", name="weekly_minutes_positive"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("users.id", ondelete="CASCADE"), unique=True
    )
    goal: Mapped[str] = mapped_column(sa.Text, default="")
    level: Mapped[str] = mapped_column(enum_column(*values(Level), name="level"),
                                       default=Level.BEGINNER)
    known_topics: Mapped[list[str]] = mapped_column(JSONType, default=list)
    weekly_minutes: Mapped[int] = mapped_column(sa.Integer, default=300)
    availability: Mapped[dict[str, int]] = mapped_column(
        JSONType, default=lambda: dict(DEFAULT_AVAILABILITY)
    )
    target_date: Mapped[date | None] = mapped_column(sa.Date)
    daily_goal_minutes: Mapped[int] = mapped_column(sa.Integer, default=30)
    show_practice_tasks: Mapped[bool] = mapped_column(sa.Boolean, default=True)  # FR-2.5

    user: Mapped["User"] = relationship(back_populates="profile")  # noqa: F821
