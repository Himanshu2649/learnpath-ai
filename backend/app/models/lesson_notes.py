import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, JSONType, Timestamps, UUIDPrimaryKey, enum_column
from app.models.enums import NotesSource, values


class LessonNotes(UUIDPrimaryKey, Timestamps, Base):
    """PRD §11 `lesson_notes`: one per lesson per owner.

    F2 shape: summary (80–150 words), key_concepts [{term, definition, topicId}] (3–8),
    takeaways (3–5), revision_notes (sanitized Markdown), practice_tasks (0–3).
    `previous_version` holds one snapshot for the single Undo in FR-2.7.
    """

    __tablename__ = "lesson_notes"
    __table_args__ = (sa.UniqueConstraint("lesson_id", "user_id", name="uq_lesson_notes_owner"),)

    lesson_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("lessons.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    summary: Mapped[str] = mapped_column(sa.Text, default="")
    key_concepts: Mapped[list[dict]] = mapped_column(JSONType, default=list)
    takeaways: Mapped[list[str]] = mapped_column(JSONType, default=list)
    revision_notes: Mapped[str] = mapped_column(sa.Text, default="")
    practice_tasks: Mapped[list[str]] = mapped_column(JSONType, default=list)
    source: Mapped[str] = mapped_column(enum_column(*values(NotesSource), name="notes_source"))
    low_confidence: Mapped[bool] = mapped_column(sa.Boolean, default=False)  # FR-2.8 fallback
    generated_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    edited_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    is_edited: Mapped[bool] = mapped_column(sa.Boolean, default=False)  # FR-2.6 Edited badge
    version: Mapped[int] = mapped_column(sa.Integer, default=1)
    previous_version: Mapped[dict | None] = mapped_column(JSONType)
