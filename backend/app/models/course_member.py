import uuid

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Timestamps, UUIDPrimaryKey


class CourseMember(UUIDPrimaryKey, Timestamps, Base):
    """A learner who joined a tutor's shared course with its invite code (tutor sharing,
    Option B). Read access needs this row AND the course still being shared; the row survives
    "stop sharing", so sharing again restores access. Deleted with the course or the learner."""

    __tablename__ = "course_members"
    __table_args__ = (sa.UniqueConstraint("course_id", "user_id"),)

    course_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("courses.id", ondelete="CASCADE"),
                                                 index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(sa.ForeignKey("users.id", ondelete="CASCADE"),
                                               index=True)
