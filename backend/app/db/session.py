"""Async engine and session factory.

The async pattern in one paragraph: a normal (sync) database call blocks the whole worker while
it waits for PostgreSQL. With `async`/`await`, the worker hands control back to the event loop
during that wait and serves other requests. FastAPI runs `async def` endpoints on that loop, so
every database call inside them must be awaited (`await session.execute(...)`), never blocking.
"""

from collections.abc import AsyncIterator

from sqlalchemy import event
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import get_settings


def build_engine(url: str) -> AsyncEngine:
    if not url.startswith("sqlite"):
        # pool_pre_ping: test each pooled connection before use, so a restarted database
        # produces a fresh connection instead of an error.
        return create_async_engine(url, pool_pre_ping=True, hide_parameters=True)

    # hide_parameters: SQL errors and logs show "[SQL parameters hidden]", never the values.
    engine = create_async_engine(url, connect_args={"check_same_thread": False},
                                 hide_parameters=True)

    @event.listens_for(engine.sync_engine, "connect")
    def _enable_sqlite_foreign_keys(dbapi_connection, _record) -> None:
        # SQLite ignores FOREIGN KEY / ON DELETE CASCADE unless this is set per connection.
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    return engine


engine: AsyncEngine = build_engine(get_settings().database_url)

# expire_on_commit=False keeps loaded attributes readable after commit, so a route can commit
# and then build its response from the same objects without an extra (lazy, sync) reload.
SessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def get_session() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency: one session per request, always closed afterwards.

    Routes call `await session.commit()` themselves; any exception rolls the transaction back.
    """
    async with SessionLocal() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
