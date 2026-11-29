import datetime as dt
import uuid

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, Timestamps, UUIDPrimaryKey, enum_column
from app.models.enums import PlanTaskStatus, values


class PlanTask(UUIDPrimaryKey, Timestamps, Base):
    """PRD §11 `plan_tasks`: dated tasks referencing a lesson or a revision topic.

    A lesson task has `lesson_id`. A revision task (FR-4.8) has `revision_topic_id`, plus the
    `lesson_id` of the lesson that introduces the topic, so it is scheduled right after it.
    """

    __tablename__ = "plan_tasks"
    __table_args__ = (
        sa.CheckConstraint(
            "lesson_id IS NOT NULL OR revision_topic_id IS NOT NULL", name="has_target"
        ),
        sa.CheckConstraint("planned_minutes > 0", name="planned_minutes_positive"),
        sa.Index("ix_plan_tasks_plan_date", "plan_id", "date"),
    )

    plan_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("study_plans.id", ondelete="CASCADE"))
    date: Mapped[dt.date] = mapped_column(sa.Date)
    lesson_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("lessons.id", ondelete="CASCADE")
    )
    revision_topic_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("topics.id", ondelete="CASCADE")
    )
    title: Mapped[str] = mapped_column(sa.String(200), default="")
    planned_minutes: Mapped[float] = mapped_column(sa.Float)
    status: Mapped[str] = mapped_column(
        enum_column(*values(PlanTaskStatus), name="plan_task_status"),
        default=PlanTaskStatus.PLANNED,
    )
    long_session: Mapped[bool] = mapped_column(sa.Boolean, default=False)  # F5 step 2
    # Order within the plan (date, then queue order). Tasks on the same day must keep their
    # order, e.g. a lesson before its revision task. Added in migration 0003.
    position: Mapped[int] = mapped_column(sa.Integer, default=0, server_default="0")

    plan: Mapped["StudyPlan"] = relationship(back_populates="tasks")  # noqa: F821
