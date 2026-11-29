import uuid

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class LessonTopic(Base):
    """PRD §11 `lesson_topics`: the many-to-many link between lessons and topics.

    The composite primary key (lesson_id, topic_id) makes duplicate tags impossible.
    """

    __tablename__ = "lesson_topics"

    lesson_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("lessons.id", ondelete="CASCADE"), primary_key=True
    )
    topic_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("topics.id", ondelete="CASCADE"), primary_key=True, index=True
    )
