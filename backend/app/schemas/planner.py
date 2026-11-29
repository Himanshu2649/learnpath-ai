"""Schemas for the F5 study planner."""

import datetime as dt
import uuid
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.models.enums import PlanHealth, PlanTaskStatus
from app.schemas.common import StrictModel
from app.schemas.profile import Availability


class PlanSettings(StrictModel):
    """FR-5.1 inputs. Sending them again recalculates the plan (FR-5.6)."""

    start_date: dt.date
    deadline: dt.date
    availability: Availability | None = Field(
        default=None, description="Minutes per weekday; omit to use your profile's availability")


class CombinedPlanSettings(PlanSettings):
    """A combined plan: several courses share one daily capacity (Phase 9)."""

    course_ids: list[uuid.UUID] | None = Field(
        default=None, min_length=1, max_length=20,
        description="Courses in queue order; null = all your eligible courses (your own and "
        "started shared ones, oldest first, not already in another plan)")
    move_existing_plans: bool = Field(
        default=False, description="A chosen course that has its own plan: false → 409 "
        "course_in_other_plan (or, for 'all', it's left out); true → its done and skipped "
        "tasks move into this plan and its old plan is removed")

    @field_validator("course_ids")
    @classmethod
    def _unique(cls, value: list[uuid.UUID] | None) -> list[uuid.UUID] | None:
        if value is not None and len(set(value)) != len(value):
            raise ValueError("A course can appear only once")
        return value


class TaskOut(BaseModel):
    id: uuid.UUID
    course_id: uuid.UUID | None = Field(description="The task's course (useful in combined "
                                        "plans)")
    date: dt.date
    lesson_id: uuid.UUID | None = Field(description="The lesson (or, for revision, its source)")
    revision_topic_id: uuid.UUID | None
    title: str
    planned_minutes: float
    status: PlanTaskStatus
    long_session: bool = Field(description='Shown as "Long session"')


class WeekOut(BaseModel):
    start: dt.date
    end: dt.date
    planned_minutes: float = Field(description="This week, excluding skipped tasks")
    done_minutes: float


class AtRiskOptionsOut(BaseModel):
    """F5 step 4: the three options offered when the plan is At risk."""

    increase_daily_time: int | None = Field(
        description="Extra minutes per remaining study day that would cover the shortfall")
    extend_deadline: dt.date = Field(description="A deadline the current plan meets")
    skip_content_minutes: float = Field(description="Minutes of lessons to skip")


class PlanOut(BaseModel):
    id: uuid.UUID
    course_id: uuid.UUID | None = Field(description="null for a combined plan")
    course_ids: list[uuid.UUID] = Field(description="The courses scheduled, in queue order")
    combined: bool
    course_mode: Literal["course", "selected", "all"]
    start_date: dt.date
    deadline: dt.date
    availability: Availability
    today: dt.date
    health: PlanHealth
    health_label: str = Field(description='"On track", "At risk" or "Behind"')
    shortfall_minutes: float
    finish_date: dt.date | None
    at_risk_options: AtRiskOptionsOut | None
    this_week: WeekOut
    generated_at: dt.datetime
    needs_recalculation: bool = Field(description="FR-5.6: the courses changed since the plan "
                                      "was made; ask the learner to recalculate")
    recalculation_reasons: list[str] = Field(description="durations_changed, new_lessons, "
                                             "lessons_finished, new_courses")
    view: Literal["all", "day", "week"]
    tasks: list[TaskOut] = Field(description="All tasks, or just the requested day/week")


class PlanTaskUpdate(StrictModel):
    status: Literal["done", "skipped"] = Field(
        description="done: completes the lesson (or the revision). skipped: a lesson task "
                    "skips the lesson (FR-5.5, reversible from the lesson); a revision task "
                    "is dropped")


class RevisionTaskCreate(StrictModel):
    topic_id: uuid.UUID


class CombinedPlanOut(PlanOut):
    moved_plan_ids: list[uuid.UUID] = Field(description="Single-course plans whose history "
                                            "moved into this plan (move_existing_plans)")
    excluded_course_ids: list[uuid.UUID] = Field(
        description="'all' mode: courses left in their own plans (send move_existing_plans "
        "to include them)")


class RescheduleOut(PlanOut):
    rescheduled: int = Field(description="How many missed tasks were moved")


class PlanSummary(BaseModel):
    id: uuid.UUID
    course_id: uuid.UUID | None
    course_ids: list[uuid.UUID] = Field(description="The plan's courses, in queue order")
    combined: bool
    course_mode: Literal["course", "selected", "all"]
    start_date: dt.date
    deadline: dt.date
    health: PlanHealth
    health_label: str
    finish_date: dt.date | None
    generated_at: dt.datetime
