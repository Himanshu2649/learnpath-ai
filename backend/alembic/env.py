"""Alembic migration environment (async).

Alembic compares `Base.metadata` (what the models say the tables should be) with the real
database and writes migration scripts in alembic/versions/. This file tells it:
- where the models are (`target_metadata`), and
- which database to use (DATABASE_URL from app settings, never a URL hard-coded in alembic.ini).
"""

import asyncio
from logging.config import fileConfig

from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

import app.models  # noqa: F401  (registers every table on Base.metadata)
from alembic import context
from app.core.config import get_settings
from app.db.base import Base

config = context.config
# A caller (e.g. the migration test) may pass its own URL; otherwise use the app's settings.
config.set_main_option("sqlalchemy.url",
                       config.attributes.get("database_url") or get_settings().database_url)
# Logging setup from alembic.ini only when run from the command line (not from the app/tests).
if config.config_file_name is not None and "database_url" not in config.attributes:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata


def _configure(connection: Connection | None = None, **kwargs) -> None:
    url = config.get_main_option("sqlalchemy.url") or ""
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,                         # detect column type changes too
        render_as_batch=url.startswith("sqlite"),  # SQLite can't ALTER most things in place
        **kwargs,
    )


def run_migrations_offline() -> None:
    """`alembic upgrade head --sql`: print the SQL instead of running it."""
    _configure(url=config.get_main_option("sqlalchemy.url"), literal_binds=True,
               dialect_opts={"paramstyle": "named"})
    with context.begin_transaction():
        context.run_migrations()


def _run_sync(connection: Connection) -> None:
    _configure(connection)
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    engine = async_engine_from_config(config.get_section(config.config_ini_section, {}),
                                      prefix="sqlalchemy.")
    async with engine.connect() as connection:
        # Alembic itself is synchronous; run_sync runs it on the async connection.
        await connection.run_sync(_run_sync)
    await engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
