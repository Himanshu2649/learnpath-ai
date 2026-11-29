"""Schemas for GET/PUT /api/me/profile (FR-1.1 learning goal form, FR-3.4 daily goal)."""

from datetime import date, datetime
from zoneinfo import available_timezones

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import Level
from app.schemas.common import Minutes, StrictModel, TopicName, dedupe_casefold

_TIMEZONES = available_timezones()


class Availability(StrictModel):
    """Minutes available per weekday (PRD §11 availability{mon…sun})."""

    mon: Minutes
    tue: Minutes
    wed: Minutes
    thu: Minutes
    fri: Minutes
    sat: Minutes
    sun: Minutes


class ProfileUpdate(StrictModel):
    """PUT replaces the whole profile. Every field is required except timezone."""

    goal: str = Field(max_length=500, examples=["Build interactive websites"])
    level: Level
    known_topics: list[TopicName] = Field(max_length=50, examples=[["HTML", "CSS"]])
    weekly_minutes: int = Field(ge=0, le=7 * 1440)
    availability: Availability
    target_date: date | None
    daily_goal_minutes: int = Field(ge=10, le=240, description="F3: default 30, range 10–240")
    show_practice_tasks: bool  # FR-2.5
    timezone: str | None = Field(default=None, examples=["Asia/Kolkata"])
    name: str | None = Field(default=None, min_length=1, max_length=120,
                             description="Optional: change your display name")

    @field_validator("name")
    @classmethod
    def _trimmed_name(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("Name can't be blank")
        return value.strip() if value is not None else None

    @field_validator("known_topics")
    @classmethod
    def unique_topics(cls, value: list[str]) -> list[str]:
        return dedupe_casefold(value)

    @field_validator("timezone")
    @classmethod
    def known_timezone(cls, value: str | None) -> str | None:
        if value is not None and value not in _TIMEZONES:
            raise ValueError("Unknown IANA time zone, e.g. 'Europe/London'")
        return value


class ProfileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    goal: str
    level: Level
    known_topics: list[str]
    weekly_minutes: int
    availability: Availability
    target_date: date | None
    daily_goal_minutes: int
    show_practice_tasks: bool
    timezone: str
    name: str
    updated_at: datetime
