import datetime as dt

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, Timestamps, UUIDPrimaryKey, enum_column
from app.models.enums import Role, values


class User(UUIDPrimaryKey, Timestamps, Base):
    """PRD §11 `users`: a learner or tutor in the extended version."""

    __tablename__ = "users"

    name: Mapped[str] = mapped_column(sa.String(120))
    email: Mapped[str] = mapped_column(sa.String(254), unique=True, index=True)
    hashed_password: Mapped[str] = mapped_column(sa.String(255))  # never the raw password
    role: Mapped[str] = mapped_column(enum_column(*values(Role), name="role"), default=Role.LEARNER)
    # PRD §11: streak and active-day calculations must use the user's stored time zone.
    timezone: Mapped[str] = mapped_column(sa.String(64), default="UTC")
    is_active: Mapped[bool] = mapped_column(sa.Boolean, default=True)
    # Set when the password changes (reset): access tokens issued before it stop working.
    password_changed_at: Mapped[dt.datetime | None] = mapped_column(
        sa.DateTime(timezone=True), default=None)

    profile: Mapped["LearnerProfile"] = relationship(  # noqa: F821
        back_populates="user", uselist=False, cascade="all, delete-orphan"
    )
