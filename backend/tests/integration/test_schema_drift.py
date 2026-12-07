"""scripts.schema_drift: finds tables the app doesn't define (e.g. Neon's sample
`playing_with_neon`) and shows names, columns and counts only, never row contents."""

import asyncio

from sqlalchemy import create_engine, text

from alembic import command
from app.core.config import get_settings
from scripts import schema_drift
from tests.integration.test_migrations import alembic_config


def test_reports_an_extra_table_without_its_rows(tmp_path, monkeypatch, capsys):
    db = tmp_path / "drift.db"
    url = f"sqlite+aiosqlite:///{db}"
    command.upgrade(alembic_config(url), "head")
    monkeypatch.setenv("DATABASE_URL", url)
    get_settings.cache_clear()
    try:
        asyncio.run(schema_drift.main())
        clean = capsys.readouterr().out
        assert "tables not defined by the app: 0" in clean and "app tables missing: none" in clean

        with create_engine(f"sqlite:///{db}").begin() as conn:
            conn.execute(text("CREATE TABLE playing_with_neon (id INTEGER PRIMARY KEY, "
                              "name TEXT NOT NULL, value REAL)"))
            conn.execute(text("INSERT INTO playing_with_neon (name, value) "
                              "VALUES ('secret-row-content', 0.5)"))
            conn.execute(text("DROP TABLE course_members"))
        asyncio.run(schema_drift.main())
        out = capsys.readouterr().out
    finally:
        get_settings.cache_clear()
    assert "tables not defined by the app: 1" in out
    assert "playing_with_neon: 1 rows; columns: id INTEGER, name TEXT, value REAL" in out
    assert "app tables missing: ['course_members']" in out
    assert "secret-row-content" not in out
