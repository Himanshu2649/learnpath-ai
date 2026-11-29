import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, JSONType, Timestamps, UUIDPrimaryKey, enum_column
from app.models.enums import TaskState, values


class BackgroundTask(UUIDPrimaryKey, Timestamps, Base):
    """Status record for long-running jobs (playlist import, AI generation).

    Not one of the PRD §11 tables, but GET /api/tasks/{task_id} ("Check background task status",
    PRD §15) needs somewhere to read status from that survives a server restart.
    """

    __tablename__ = "background_tasks"

    user_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(sa.String(64))  # e.g. "import_playlist", "generate_notes"
    state: Mapped[str] = mapped_column(
        enum_column(*values(TaskState), name="task_state"), default=TaskState.QUEUED
    )
    result: Mapped[dict | None] = mapped_column(JSONType)
    error: Mapped[str | None] = mapped_column(sa.Text)
    finished_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
