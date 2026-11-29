"""Schemas for study sessions (FR-3.1, FR-3.2) and the progress dashboard (FR-3.3)."""

import datetime as dt
import uuid

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import ActivityType, CourseStatus, SessionSource
from app.schemas.common import StrictModel


class StudySessionCreate(StrictModel):
    date: dt.date = Field(description="Your local calendar date; can't be in the future")
    minutes: float = Field(gt=0, le=1440, description="Under 1 minute is discarded (FR-3.1)")
    source: SessionSource
    course_id: uuid.UUID | None = None
    lesson_id: uuid.UUID | None = Field(default=None,
                                        description="If set, course_id is taken from the lesson")
    submission_key: uuid.UUID | None = Field(
        default=None, description="Optional idempotency key (a UUID the client makes per session): "
        "resending the same key returns the session already saved (200) instead of a duplicate")


class StudySessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    date: dt.date
    minutes: float
    source: SessionSource
    course_id: uuid.UUID | None
    lesson_id: uuid.UUID | None
    created_at: dt.datetime


class LessonCountsOut(BaseModel):
    total: int
    completed: int
    remaining: int = Field(description="not-started + in-progress")
    skipped: int


class StudyMinutesOut(BaseModel):
    today: float
    week: float = Field(description="Last 7 days including today")
    all_time: float


class DailyGoalOut(BaseModel):
    goal_minutes: int
    today_minutes: float = Field(description="All courses: the daily goal is personal")
    percent: float = Field(description="Capped at 100")
    minutes_left: int
    reached: bool


class StreakOut(BaseModel):
    current: int
    longest: int
    today_active: bool
    message: str = Field(description="FR-3.6 encouraging, non-punitive message")


class CourseProgressOut(BaseModel):
    course_id: uuid.UUID
    title: str
    completion_percent: int
    status: CourseStatus
    lessons: LessonCountsOut
    estimated_remaining_minutes: float


class ProgressSummary(BaseModel):
    course_id: uuid.UUID | None = Field(description="null = all your courses")
    today: dt.date = Field(description="Your local date, from your profile time zone")
    completion_percent: int
    lessons: LessonCountsOut
    estimated_total_minutes: float
    estimated_remaining_minutes: float
    study_minutes: StudyMinutesOut
    daily_goal: DailyGoalOut
    streak: StreakOut
    courses: list[CourseProgressOut]


class DayMinutes(BaseModel):
    date: dt.date
    minutes: float
    active: bool = Field(default=False, description="An active day (PRD F3): ≥ 10 study minutes, "
                         "a completed lesson or a quiz attempt; same rule as the streak")


class ActivityEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    type: ActivityType
    title: str
    course_id: uuid.UUID | None
    ref_id: uuid.UUID | None
    local_date: dt.date
    created_at: dt.datetime


class ActivityOut(BaseModel):
    days: list[DayMinutes] = Field(description="Study minutes per day, oldest → today")
    recent: list[ActivityEventOut] = Field(description="Last 10 events, newest first")
