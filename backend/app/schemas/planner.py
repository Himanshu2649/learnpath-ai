"""Schemas for the F5 study planner."""

import datetime as dt
import uuid
from typing import Literal

from pydantic import BaseModel, Field

from app.models.enums import PlanHealth, PlanTaskStatus
from app.schemas.common import StrictModel
from app.schemas.profile import Availability


class PlanSettings(StrictModel):
    """FR-5.1 inputs. Sending them again recalculates the plan (FR-5.6)."""

    start_date: dt.date
    deadline: dt.date
    availability: Availability | None = Field(
        default=None, description="Minutes per weekday; omit to use your profile's availability")


class TaskOut(BaseModel):
    id: uuid.UUID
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
    course_id: uuid.UUID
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
    view: Literal["all", "day", "week"]
    tasks: list[TaskOut] = Field(description="All tasks, or just the requested day/week")


class PlanTaskUpdate(StrictModel):
    status: Literal["done", "skipped"] = Field(
        description="done: completes the lesson (or the revision). skipped: a lesson task "
                    "skips the lesson (FR-5.5, reversible from the lesson); a revision task "
                    "is dropped")


class RevisionTaskCreate(StrictModel):
    topic_id: uuid.UUID


class RescheduleOut(PlanOut):
    rescheduled: int = Field(description="How many missed tasks were moved")
