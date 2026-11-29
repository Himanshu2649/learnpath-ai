import uuid
from datetime import date, datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, JSONType, Timestamps, UUIDPrimaryKey, enum_column, utcnow
from app.models.enums import PlanHealth, values


class StudyPlan(UUIDPrimaryKey, Timestamps, Base):
    """PRD §11 `study_plans`: User × course plan settings and health (F5).

    Unique per (user, course): "Create or recalculate" updates the same plan, so completed
    tasks and history stay attached to it (FR-5.6).
    """

    __tablename__ = "study_plans"
    __table_args__ = (
        sa.UniqueConstraint("user_id", "course_id", name="uq_study_plans_user_course"),
        sa.CheckConstraint("deadline >= start_date", name="deadline_after_start"),  # FR-5.1
        # One combined ("all courses") plan per learner. The constraint above can't do this:
        # PostgreSQL treats NULLs as distinct, so it would allow many course_id = NULL rows.
        sa.Index("uq_study_plans_one_combined", "user_id", unique=True,
                 postgresql_where=sa.text("course_id IS NULL"),
                 sqlite_where=sa.text("course_id IS NULL")),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id", ondelete="CASCADE"))
    # Single-course plan: the course. NULL = a combined plan (Phase 9). Either way the courses a
    # plan schedules are the rows in study_plan_courses; this column only tells the two kinds
    # apart and keeps the original one-plan-per-course rule working.
    course_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("courses.id", ondelete="CASCADE"), index=True
    )
    # "course" (single), "selected" (combined, the courses you chose) or "all" (combined, all
    # your eligible courses; new ones are flagged and join on the next recalculation).
    course_mode: Mapped[str] = mapped_column(sa.String(16), default="course",
                                             server_default="course")
    start_date: Mapped[date] = mapped_column(sa.Date)
    deadline: Mapped[date] = mapped_column(sa.Date)
    availability: Mapped[dict[str, int]] = mapped_column(JSONType)  # {"mon": 60, ..., "sun": 0}
    health: Mapped[str] = mapped_column(
        enum_column(*values(PlanHealth), name="plan_health"), default=PlanHealth.ON_TRACK
    )
    shortfall_minutes: Mapped[float] = mapped_column(sa.Float, default=0)
    finish_date: Mapped[date | None] = mapped_column(sa.Date)
    generated_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), default=utcnow, server_default=sa.func.now()
    )

    tasks: Mapped[list["PlanTask"]] = relationship(  # noqa: F821
        back_populates="plan", cascade="all, delete-orphan", order_by="PlanTask.position"
    )
    memberships: Mapped[list["StudyPlanCourse"]] = relationship(  # noqa: F821
        back_populates="plan", cascade="all, delete-orphan",
        order_by="StudyPlanCourse.position")
