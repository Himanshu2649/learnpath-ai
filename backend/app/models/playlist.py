import uuid

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Timestamps, UUIDPrimaryKey, enum_column
from app.models.enums import ImportStatus, values


class Playlist(UUIDPrimaryKey, Timestamps, Base):
    """PRD §11 `playlists`: associated with a course and source URL; tracks import status."""

    __tablename__ = "playlists"

    course_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("courses.id", ondelete="CASCADE"), index=True
    )
    source_url: Mapped[str] = mapped_column(sa.String(500))
    title: Mapped[str] = mapped_column(sa.String(200), default="")
    import_status: Mapped[str] = mapped_column(
        enum_column(*values(ImportStatus), name="import_status"), default=ImportStatus.PENDING
    )
    error: Mapped[str | None] = mapped_column(sa.Text)
