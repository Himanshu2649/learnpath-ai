"""Read-only check of a restored database (Phase 5 restore rehearsal).

Prints the Alembic version and the row count of every table, nothing else: no names, emails or
content. Run it against the ORIGINAL and the RESTORED database (e.g. a Neon branch made from a
backup) and compare the two outputs.

    cd backend
    read -s DB_URL     # postgresql+asyncpg://…?ssl=require  (not echoed, not in history)
    SECRET=$(python3 -c "import secrets;print(secrets.token_urlsafe(48))")
    DATABASE_URL="$DB_URL" JWT_SECRET="$SECRET" AI_PROVIDER=mock \\
      uv run python -m scripts.verify_restore
    unset DB_URL

It only runs SELECT statements, inside a READ ONLY transaction on PostgreSQL.
"""

import asyncio

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import create_async_engine

import app.models  # noqa: F401  (registers every table)
from app.core.config import get_settings
from app.db.base import Base


async def main() -> None:
    engine = create_async_engine(get_settings().database_url)
    try:
        async with engine.connect() as conn:
            if conn.dialect.name == "postgresql":
                await conn.execute(text("SET TRANSACTION READ ONLY"))
            version = (await conn.execute(text("SELECT version_num FROM alembic_version"))).scalar()
            print(f"alembic_version: {version}")
            for table in sorted(Base.metadata.tables.values(), key=lambda t: t.name):
                try:
                    count = (await conn.execute(select(func.count()).select_from(table))).scalar()
                except Exception as exc:  # a table newer than this database's schema
                    count = f"missing ({type(exc).__name__})"
                    await conn.rollback()
                print(f"{table.name}: {count}")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
