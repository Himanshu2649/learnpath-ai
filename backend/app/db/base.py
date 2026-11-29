"""Declarative Base plus the shared column types every model uses.

Two portability helpers let the same models run on PostgreSQL (production, CI) and SQLite
(fast local unit/integration tests):
- `JSONType` is JSONB on PostgreSQL (indexable, PRD §11 "concepts (JSONB)") and JSON elsewhere.
- `sa.Uuid` stores native UUID on PostgreSQL and CHAR(32) on SQLite.
"""

import uuid
from datetime import UTC, datetime

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

JSONType = sa.JSON().with_variant(JSONB(), "postgresql")

# Predictable constraint names, so Alembic migrations can drop/alter constraints by name.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = sa.MetaData(naming_convention=NAMING_CONVENTION)


class UUIDPrimaryKey:
    """Mixin: a random UUID primary key (IDs cannot be guessed or enumerated, unlike 1, 2, 3...)."""

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True, default=uuid.uuid4)


def utcnow() -> datetime:
    return datetime.now(UTC)


class Timestamps:
    """Mixin: created_at / updated_at in UTC.

    Python fills the values (`default` / `onupdate`), so SQLAlchemy already knows them after a
    save. If only the database filled them, SQLAlchemy would mark the field "unknown until
    reloaded", and in async code an implicit reload raises `MissingGreenlet`.
    `server_default` stays as a fallback for rows inserted outside the app (e.g. raw SQL).
    """

    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), default=utcnow, server_default=sa.func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), default=utcnow, onupdate=utcnow,
        server_default=sa.func.now(), nullable=False,
    )


def enum_column(*values: str, name: str) -> sa.Enum:
    """A string column limited to fixed values, stored as VARCHAR + CHECK constraint.

    native_enum=False avoids PostgreSQL ENUM types, which need hand-written migrations to change.
    """
    return sa.Enum(*values, name=name, native_enum=False, create_constraint=True, length=32)
