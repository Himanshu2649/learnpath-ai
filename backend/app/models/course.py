import uuid

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, JSONType, Timestamps, UUIDPrimaryKey, enum_column
from app.models.enums import Level, values


class Course(UUIDPrimaryKey, Timestamps, Base):
    """PRD §11 `courses`: belongs to a user or tutor.

    Access rule (RBAC): the owner can do everything. A tutor can share a course: it gets an
    invite code, and learners who join with the code (course_members) can read it and track
    their own progress in it, but not edit it. `is_shared` = sharing is on.
    """

    __tablename__ = "courses"

    owner_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(sa.String(200))
    subject: Mapped[str] = mapped_column(sa.String(120), default="")
    description: Mapped[str] = mapped_column(sa.Text, default="")
    level: Mapped[str] = mapped_column(enum_column(*values(Level), name="level"),
                                       default=Level.BEGINNER)
    # Course-level prerequisites, e.g. ["Basic HTML"] (FR-1.4)
    prerequisites: Mapped[list[str]] = mapped_column(JSONType, default=list)
    is_shared: Mapped[bool] = mapped_column(sa.Boolean, default=False)
    # The current invite code while shared (12 characters, no look-alikes); NULL when not
    # shared. A new code replaces the old one; members who already joined keep access.
    invite_code: Mapped[str | None] = mapped_column(sa.String(16), unique=True, default=None)
    # The frontend's card colour (sage / lavender / peach). Migration 0006.
    color: Mapped[str | None] = mapped_column(sa.String(20))
    # The AI-designed outline the path was built from (F1 extended), so regenerating a module or
    # lesson keeps using it; NULL = the sample template. Added in migration 0004.
    path_template: Mapped[dict | None] = mapped_column(JSONType)
    # Where the current path came from (migration 0007): "ai" (AI-designed outline), "template"
    # (rule-based sample template), "playlist" (imported videos split in order) or "playlist_ai"
    # (imported videos grouped by AI). NULL = unknown: paths built before 0007 aren't guessed.
    path_source: Mapped[str | None] = mapped_column(sa.String(16))
    # Why AI wasn't used although it was wanted (e.g. "schema_mismatch", "rate_limited").
    path_fallback_reason: Mapped[str | None] = mapped_column(sa.String(40))
    # Course status is *derived* from lesson progress per user (PRD §11), so it is not stored.

    modules: Mapped[list["Module"]] = relationship(  # noqa: F821
        back_populates="course", cascade="all, delete-orphan", order_by="Module.position"
    )
