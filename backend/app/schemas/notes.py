"""Schemas for F2 lesson notes."""

import datetime as dt
import uuid
from typing import ClassVar, Literal

from pydantic import BaseModel, Field, model_validator

from app.models.enums import NotesSource, TranscriptStatus
from app.schemas.common import StrictModel
from app.schemas.course import PatchModel

Section = Literal["all", "summary", "key_concepts", "takeaways", "revision_notes",
                  "practice_tasks"]


class ConceptOut(BaseModel):
    term: str
    definition: str
    topic_id: uuid.UUID | None
    topic: str | None


class NotesOut(BaseModel):
    lesson_id: uuid.UUID
    summary: str
    key_concepts: list[ConceptOut]
    takeaways: list[str]
    revision_notes: str = Field(description="Markdown, as stored")
    revision_notes_html: str = Field(description="Sanitized HTML, safe to insert (FR-2.4)")
    practice_tasks: list[str]
    show_practice_tasks: bool = Field(description="Your FR-2.5 preference from the profile")
    source: NotesSource
    low_confidence: bool = Field(description="FR-2.8: made from title/description only")
    is_edited: bool = Field(description="Show the Edited badge (FR-2.6)")
    generated_at: dt.datetime | None
    edited_at: dt.datetime | None
    version: int
    can_undo: bool = Field(description="A previous version can be restored once (FR-2.7)")


class GenerateNotesRequest(StrictModel):
    section: Section = Field(default="all", description="FR-2.7: the whole note or one section")
    confirm: bool = Field(default=False, description="Required to replace edited notes")
    from_title_and_description: bool = Field(
        default=False, description="FR-2.8 fallback when there's no transcript (lower "
                                   "confidence, labelled)")
    transcript_text: str | None = Field(
        default=None, max_length=1_000_000,
        description="A transcript the learner provides: pasted text or the contents of an .srt / "
                    ".vtt caption file (timing lines and tags are removed on the server). Used "
                    "instead of fetching from YouTube, for full-confidence notes; never shared "
                    "with other learners. Needs at least 50 words after parsing.")


class GeneratedNotes(NotesOut):
    transcript_status: TranscriptStatus
    transcript_source: Literal["youtube", "provided"] | None = Field(
        default=None, description="Where the transcript came from, when one was used")
    fallback_reason: str | None = Field(
        description="Why AI output wasn't used (timeout, schema_mismatch, ...); null if it "
                    "was, or in mock mode")
    model: str | None


class ConceptIn(StrictModel):
    term: str = Field(min_length=1, max_length=120)
    definition: str = Field(min_length=1, max_length=1000)
    topic: str | None = Field(default=None, max_length=120,
                              description="One of the lesson's topics; default the first")


class NotesUpdate(PatchModel):
    """FR-2.6: edit any field (creates hand-written notes if there are none yet).
    Or send only {"restore_previous": true} to undo the last regeneration (FR-2.7)."""

    summary: str | None = Field(default=None, max_length=3000)
    key_concepts: list[ConceptIn] | None = Field(default=None, max_length=20)
    takeaways: list[str] | None = Field(default=None, max_length=20)
    revision_notes: str | None = Field(default=None, max_length=20000)
    practice_tasks: list[str] | None = Field(default=None, max_length=10)
    restore_previous: bool = False

    CONTENT: ClassVar[tuple[str, ...]] = ("summary", "key_concepts", "takeaways",
                                          "revision_notes", "practice_tasks")

    @model_validator(mode="after")
    def _one_kind(self):
        edits = self.model_fields_set & set(self.CONTENT)
        if self.restore_previous and edits:
            raise ValueError("Send either restore_previous or edits, not both")
        if not self.restore_previous and not edits:
            raise ValueError("Nothing to change")
        for name in ("takeaways", "practice_tasks"):
            items = getattr(self, name)
            if items and any(not item.strip() or len(item) > 1000 for item in items):
                raise ValueError(f"{name}: each item must be 1-1000 characters")
        return self
