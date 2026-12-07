"""Read-only check: tables in the database that LearnPath's models don't define (for example
Neon's SQL-editor sample `playing_with_neon`), and app tables that are missing.

Prints only table names, column names/types and row counts: never row contents.

    cd backend
    read -s DB_URL     # postgresql+asyncpg://…?ssl=require  (not echoed, not in history)
    SECRET=$(python3 -c "import secrets;print(secrets.token_urlsafe(48))")
    DATABASE_URL="$DB_URL" JWT_SECRET="$SECRET" AI_PROVIDER=mock \\
      uv run python -m scripts.schema_drift
    unset DB_URL SECRET

On PostgreSQL the whole session is set READ ONLY first, so it cannot change anything.
"""

import asyncio

from sqlalchemy import func, inspect, select, table, text
from sqlalchemy.ext.asyncio import create_async_engine

import app.models  # noqa: F401  (registers every table)
from app.core.config import get_settings
from app.db.base import Base

KNOWN = set(Base.metadata.tables) | {"alembic_version"}


def _describe(sync_conn) -> tuple[list[str], dict[str, list[str]]]:
    insp = inspect(sync_conn)
    names = sorted(insp.get_table_names())
    columns = {n: [f"{c['name']} {c['type']}" for c in insp.get_columns(n)]
               for n in names if n not in KNOWN}
    return names, columns


async def main() -> None:
    engine = create_async_engine(get_settings().database_url)
    try:
        async with engine.connect() as conn:
            if conn.dialect.name == "postgresql":
                await conn.execute(text("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY"))
                await conn.commit()
            version = (await conn.execute(text("SELECT version_num FROM alembic_version"))).scalar()
            names, extra_columns = await conn.run_sync(_describe)
            print(f"alembic_version: {version}")
            extra = [n for n in names if n not in KNOWN]
            missing = sorted(set(Base.metadata.tables) - set(names))
            print(f"tables not defined by the app: {len(extra)}")
            for name in extra:
                count = (await conn.execute(select(func.count()).select_from(table(name)))).scalar()
                print(f"  {name}: {count} rows; columns: {', '.join(extra_columns[name])}")
            print(f"app tables missing: {missing or 'none'}")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
