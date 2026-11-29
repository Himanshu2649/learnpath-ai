from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Timestamps, UUIDPrimaryKey, enum_column
from app.models.enums import TranscriptStatus, values


class Transcript(UUIDPrimaryKey, Timestamps, Base):
    """PRD §11 `transcripts`: cached transcript text per video, with fetch status.

    Keyed by video ID (not lesson), so two lessons pointing at the same video share one fetch.
    The text is untrusted input (PRD §15) and is only ever passed to the AI as data.
    """

    __tablename__ = "transcripts"

    video_id: Mapped[str] = mapped_column(sa.String(64), unique=True, index=True)
    language: Mapped[str | None] = mapped_column(sa.String(16))
    text: Mapped[str | None] = mapped_column(sa.Text)
    status: Mapped[str] = mapped_column(
        enum_column(*values(TranscriptStatus), name="transcript_status")
    )
    error: Mapped[str | None] = mapped_column(sa.Text)
    fetched_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), server_default=sa.func.now()
    )
