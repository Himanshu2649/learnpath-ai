import uuid

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, JSONType, Timestamps, UUIDPrimaryKey, enum_column
from app.models.enums import ImportStatus, values


class Playlist(UUIDPrimaryKey, Timestamps, Base):
    """PRD §11 `playlists`: associated with a course and source URL; tracks import status."""

    __tablename__ = "playlists"
    __table_args__ = (
        # At most one import running per course: a second one fails at the database, even if
        # two requests arrive at the same moment.
        sa.Index("uq_playlists_one_active_import", "course_id", unique=True,
                 postgresql_where=sa.text("import_status IN ('pending', 'processing')"),
                 sqlite_where=sa.text("import_status IN ('pending', 'processing')")),
    )

    course_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("courses.id", ondelete="CASCADE"), index=True
    )
    source_url: Mapped[str] = mapped_column(sa.String(500))
    title: Mapped[str] = mapped_column(sa.String(200), default="")
    import_status: Mapped[str] = mapped_column(
        enum_column(*values(ImportStatus), name="import_status"), default=ImportStatus.PENDING
    )
    error: Mapped[str | None] = mapped_column(sa.Text)
    # Imported videos [{video_id, title, url, minutes}] and what was skipped [{position,
    # video_id, title, reason}]; regeneration rebuilds the path from `videos`. Migration 0005.
    task_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("background_tasks.id", ondelete="SET NULL"))
    videos: Mapped[list[dict]] = mapped_column(JSONType, default=list, server_default="[]")
    skipped: Mapped[list[dict]] = mapped_column(JSONType, default=list, server_default="[]")
