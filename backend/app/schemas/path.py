"""Schemas for F1 path generation and regeneration."""

import datetime as dt

from pydantic import BaseModel, Field, field_validator

from app.models.enums import Level
from app.schemas.common import StrictModel, TopicName, dedupe_casefold
from app.schemas.course import CourseDetail, LessonOut, ModuleOut


class GeneratePathRequest(StrictModel):
    confirm: bool = Field(default=False, description="FR-1.9: required when the course "
                                                     "already has lessons")
    level: Level | None = Field(default=None, description="Default: the course level. If "
                                "sent, the course level is updated (sets the paceFactor).")
    known_topics: list[TopicName] | None = Field(default=None, max_length=50,
                                                 description="Default: your profile's")
    use_ai: bool | None = Field(
        default=None, description="null (default) = use the AI when Groq is configured; true = "
        "ask for AI (reports ai_not_configured in mock mode); false = rules only. Falls back to "
        "the sample template / even playlist split on any AI failure")

    @field_validator("known_topics")
    @classmethod
    def _unique(cls, value: list[str] | None) -> list[str] | None:
        return dedupe_casefold(value) if value is not None else None


class SuggestedPaceOut(BaseModel):
    weekly_minutes: int
    weeks: int | None
    estimated_finish_date: dt.date | None


class GenerationSummary(BaseModel):
    created: int = Field(description="New lessons")
    updated: int = Field(description="Existing lessons refreshed from the template")
    kept_locked: int = Field(description="Locked lessons kept exactly as they were (FR-1.8)")
    completion_kept: int = Field(description="Refreshed lessons whose completion was kept "
                                             "because the video URL matched (FR-1.9)")
    removed: int = Field(description="Lessons no longer in the path")


class GeneratePathResponse(BaseModel):
    course: CourseDetail
    template: str = Field(description="javascript | design | python | general | playlist | ai")
    source: str = Field(description='"ai" or "rule"')
    fallback_reason: str | None = Field(description="Why an AI outline wasn't used, e.g. "
                                        "ai_not_configured, timeout, schema_mismatch")
    recommended_prerequisites: list[str]
    suggested_pace: SuggestedPaceOut
    summary: GenerationSummary
    plan_needs_recalculation: bool = Field(description="You have a study plan for this "
                                                       "course; recalculate it (FR-5.6)")


class RegenerateModuleResponse(BaseModel):
    module: ModuleOut
    plan_needs_recalculation: bool


class RegenerateLessonResponse(BaseModel):
    lesson: LessonOut
    plan_needs_recalculation: bool
