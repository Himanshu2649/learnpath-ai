"""Schemas for courses, modules and lessons (PRD §11 Course / Module / Lesson)."""

import uuid
from datetime import datetime
from typing import Annotated, ClassVar, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.models.enums import CourseStatus, LessonStatus, Level
from app.schemas.common import ShortText, StrictModel, TopicName, dedupe_casefold, safe_http_url

Objective = Annotated[str, Field(min_length=1, max_length=300)]
# The frontend's course-card palette. A fixed list: the value ends up in a CSS class name.
CourseColor = Literal["sage", "lavender", "peach"]
COURSE_COLORS: tuple[str, ...] = ("sage", "lavender", "peach")


class PatchModel(StrictModel):
    """Base for PATCH bodies: send only the fields you want to change.

    `None` means "not sent". A field may be set to JSON null only if it's listed in
    `nullable` (e.g. video_minutes: null = "length unknown"); otherwise null is a 422.
    """

    nullable: ClassVar[frozenset[str]] = frozenset()

    @model_validator(mode="after")
    def _reject_nulls(self):
        bad = [f for f in self.model_fields_set
               if getattr(self, f) is None and f not in self.nullable]
        if bad:
            raise ValueError(f"These fields can't be null: {', '.join(sorted(bad))}")
        return self

    def changes(self) -> dict:
        """Only the fields the client actually sent."""
        return {f: getattr(self, f) for f in self.model_fields_set}


# ---------- Courses ----------

class CourseCreate(StrictModel):
    title: ShortText
    subject: str = Field(default="", max_length=120)
    description: str = Field(default="", max_length=5000)
    level: Level = Level.BEGINNER
    prerequisites: list[ShortText] = Field(default_factory=list, max_length=20,
                                           examples=[["Basic HTML"]])
    is_shared: bool = Field(default=False, description="Tutors only: let all learners read it")
    color: CourseColor | None = Field(default=None, description="Card colour; omit to cycle "
                                      "sage → lavender → peach like the frontend")

    @field_validator("prerequisites")
    @classmethod
    def _unique(cls, value: list[str]) -> list[str]:
        return dedupe_casefold(value)


class CourseUpdate(PatchModel):
    title: ShortText | None = None
    subject: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=5000)
    level: Level | None = None
    prerequisites: list[ShortText] | None = Field(default=None, max_length=20)
    is_shared: bool | None = None
    color: CourseColor | None = None

    @field_validator("prerequisites")
    @classmethod
    def _unique(cls, value: list[str] | None) -> list[str] | None:
        return dedupe_casefold(value) if value is not None else None


class CourseSummary(BaseModel):
    id: uuid.UUID
    owner_id: uuid.UUID
    title: str
    subject: str
    description: str
    level: Level
    prerequisites: list[str]
    is_shared: bool
    color: str | None
    path_source: Literal["ai", "template", "playlist", "playlist_ai"] | None = Field(
        default=None, description="Where the current path came from: AI outline, rule-based "
        "template, imported videos in order, or imported videos grouped by AI. null = no path "
        "yet, or built before this was recorded")
    path_fallback_reason: str | None = Field(
        default=None, description="Why AI wasn't used although it was wanted (e.g. "
        "schema_mismatch, rate_limited); null when AI was used or not wanted/configured")
    access: str = Field(description='"owner" or "shared" (read-only, own progress)')
    module_count: int
    lesson_count: int
    completion_percent: int = Field(description="Your completion: completed ÷ (total − "
                                    "skipped), JS-rounded (F3)")
    status: CourseStatus = Field(description="Derived from your lesson progress (PRD §11)")
    created_at: datetime
    updated_at: datetime


# ---------- Modules ----------

class ModuleCreate(StrictModel):
    title: ShortText
    position: int | None = Field(default=None, ge=0, description="Omit to add at the end")


class ModuleUpdate(PatchModel):
    title: ShortText | None = None
    position: int | None = Field(default=None, ge=0, description="New 0-based position (reorder)")
    locked: bool | None = None
    remove_broken_prerequisites: bool = Field(
        default=False,
        description="If the reorder breaks prerequisite order: false → 409 warning, "
                    "true → keep the new order and remove the broken links")

    def changes(self) -> dict:
        return {k: v for k, v in super().changes().items() if k != "remove_broken_prerequisites"}


# ---------- Lessons ----------

class _LessonFields(StrictModel):
    @field_validator("video_url", check_fields=False)
    @classmethod
    def _safe_url(cls, value: str | None) -> str | None:
        return safe_http_url(value)

    @field_validator("topics", check_fields=False)
    @classmethod
    def _unique_topics(cls, value: list[str] | None) -> list[str] | None:
        return dedupe_casefold(value) if value is not None else None

    @field_validator("prerequisite_ids", check_fields=False)
    @classmethod
    def _unique_ids(cls, value: list[uuid.UUID] | None) -> list[uuid.UUID] | None:
        return list(dict.fromkeys(value)) if value is not None else None


class LessonCreate(_LessonFields):
    module_id: uuid.UUID
    title: ShortText
    video_url: str | None = None
    video_minutes: float | None = Field(default=None, ge=0, le=1440,
                                        description="null = unknown length (estimated as 10)")
    has_practice: bool = True
    objectives: list[Objective] = Field(default_factory=list, max_length=20)
    description: str = Field(default="", max_length=5000)
    topics: list[TopicName] = Field(default_factory=list, max_length=20,
                                    description="Topic names; created in the course if new")
    prerequisite_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)
    position: int | None = Field(default=None, ge=0, description="Omit to add at the end")
    locked: bool = Field(default=True, description="Manual lessons are user content (FR-1.8)")


class LessonUpdate(_LessonFields, PatchModel):
    nullable: ClassVar[frozenset[str]] = frozenset({"video_url", "video_minutes"})

    # Content (editing any of these locks the lesson unless `locked` is also sent, FR-1.8)
    title: ShortText | None = None
    video_url: str | None = None
    video_minutes: float | None = Field(default=None, ge=0, le=1440)
    has_practice: bool | None = None
    objectives: list[Objective] | None = Field(default=None, max_length=20)
    description: str | None = Field(default=None, max_length=5000)
    topics: list[TopicName] | None = Field(default=None, max_length=20)
    prerequisite_ids: list[uuid.UUID] | None = Field(default=None, max_length=50)
    # Structure (FR-1.7): reorder within a module, or move to another module
    module_id: uuid.UUID | None = None
    position: int | None = Field(default=None, ge=0)
    remove_broken_prerequisites: bool = Field(
        default=False,
        description="If a move breaks prerequisite order: false → 409 warning, "
                    "true → keep the new order and remove the broken links")
    locked: bool | None = None
    # Learner's own progress (also allowed on a tutor's shared course)
    status: LessonStatus | None = None
    suggested_skip: bool | None = Field(
        default=None, description="FR-1.5: false rejects a Suggested skip (accept = skipped)")

    CONTENT: ClassVar[frozenset[str]] = frozenset({
        "title", "video_url", "video_minutes", "has_practice", "objectives", "description",
        "topics", "prerequisite_ids"})
    STRUCTURE: ClassVar[frozenset[str]] = frozenset({"module_id", "position"})

    def changes(self) -> dict:
        return {k: v for k, v in super().changes().items() if k != "remove_broken_prerequisites"}


class LessonOut(BaseModel):
    id: uuid.UUID
    course_id: uuid.UUID
    module_id: uuid.UUID
    title: str
    video_url: str | None
    video_minutes: float | None
    duration_minutes: float
    duration_unknown: bool
    has_practice: bool
    objectives: list[str]
    description: str
    topics: list[str]
    prerequisite_ids: list[uuid.UUID]
    position: int
    path_position: int
    locked: bool
    sample: bool
    # this user's progress
    status: LessonStatus
    previous_status: LessonStatus | None = Field(
        default=None, description="While skipped: the status to restore when you un-skip")
    suggested_skip: bool
    completed_at: datetime | None


class ModuleOut(BaseModel):
    id: uuid.UUID
    title: str
    position: int
    locked: bool
    total_minutes: float = Field(description="Estimated minutes of the lessons you haven't "
                                 "skipped (US-14)")
    lessons: list[LessonOut]


class LatestImport(BaseModel):
    """Your most recent import of this course, so a page refresh can resume its progress."""

    task_id: uuid.UUID
    kind: Literal["playlist", "videos"]
    state: Literal["queued", "running", "succeeded", "failed"] = Field(
        description="queued/running: poll GET /api/tasks/{task_id}; failed includes interrupted")
    error: str | None
    error_code: str | None
    links: list[str] = Field(description="What was imported (to offer Try again)")
    started_at: datetime
    finished_at: datetime | None


class CourseDetail(CourseSummary):
    plan_id: uuid.UUID | None = Field(description="The plan that schedules this course: its "
                                      "own plan or your combined plan (at most one)")
    plan_needs_recalculation: bool = Field(
        default=False, description="FR-5.6: this course changed since your plan (or combined "
        "plan) was made, e.g. a new level; ask to recalculate")
    latest_import: LatestImport | None = Field(
        default=None, description="Your most recent import of this course (owner only)")
    modules: list[ModuleOut]
