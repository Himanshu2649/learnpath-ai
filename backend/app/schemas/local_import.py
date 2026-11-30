"""Schemas for the one-time browser-data import (POST /api/me/import-local-data)."""

import uuid

from pydantic import BaseModel, Field

from app.schemas.common import StrictModel


class LocalImportRequest(StrictModel):
    data: dict = Field(description="The frontend's exported JSON (the localStorage value of "
                       "learnpath:atlas:v3), unchanged")
    dry_run: bool = Field(default=False, description="true: check and count only, save nothing "
                          "(and the one-time import stays available)")
    import_settings: bool = Field(default=True, description="false: keep this account's profile "
                                  "settings (name, daily goal, availability, level, weekly "
                                  "hours, goal, known topics) and import only the learning data")


class SkippedItem(BaseModel):
    what: str = Field(examples=["plan"])
    count: int
    reason: str


class LocalImportOut(BaseModel):
    dry_run: bool
    imported: dict[str, int] = Field(description="courses, modules, lessons, notes, sessions, "
                                     "history_events, quiz_attempts")
    skipped: list[SkippedItem] = Field(description="What wasn't imported, and why")
    course_ids: list[uuid.UUID] = Field(description="The new courses, in the export's order "
                                        "(empty on a dry run)")
    settings_updated: bool
