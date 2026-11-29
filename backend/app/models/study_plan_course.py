import uuid

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, Timestamps, UUIDPrimaryKey


class StudyPlanCourse(UUIDPrimaryKey, Timestamps, Base):
    """Which courses a study plan schedules, in queue order (Phase 9, migration 0006).

    A join table: study_plans ←→ courses is many-to-many (a combined plan has many courses; a
    course is planned by many learners). Every plan has rows here, single-course plans too, so
    membership is always stored, never inferred.

    UNIQUE (user_id, course_id): a course is in at most ONE of your plans. That makes duplicate
    tasks for the same lesson, and two plans spending the same day on it, impossible, even for
    simultaneous requests. ON DELETE CASCADE: deleting a course (or the plan) removes the row.
    """

    __tablename__ = "study_plan_courses"
    __table_args__ = (
        sa.UniqueConstraint("user_id", "course_id", name="uq_study_plan_courses_user_course"),
    )

    plan_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("study_plans.id", ondelete="CASCADE"), index=True)
    course_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("courses.id", ondelete="CASCADE"), index=True)
    # Copied from the plan so the database can enforce "one plan per course per learner".
    user_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(sa.Integer)

    plan: Mapped["StudyPlan"] = relationship(back_populates="memberships")  # noqa: F821
