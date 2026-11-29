"""Shared pytest fixtures.

Database choice:
- Default: a throwaway SQLite file, so `uv run pytest` works with no setup.
- Set TEST_DATABASE_URL=postgresql+asyncpg://... to run the same tests on PostgreSQL (CI does).

Environment variables are set *before* the app is imported, because app settings and the
engine are created at import time.
"""

import os
import tempfile
from collections.abc import AsyncIterator

_db_file = os.path.join(tempfile.mkdtemp(prefix="learnpath-test-"), "test.db")
os.environ["ENVIRONMENT"] = "test"
os.environ["JWT_SECRET"] = "test-secret-that-is-long-enough-for-hs256-signing"
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", f"sqlite+aiosqlite:///{_db_file}")

import pytest  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402

import app.models  # noqa: E402,F401
from app.db.base import Base  # noqa: E402
from app.db.session import SessionLocal, engine  # noqa: E402
from app.main import app as fastapi_app  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
async def _create_schema() -> AsyncIterator[None]:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield
    await engine.dispose()


@pytest.fixture(autouse=True)
async def _clean_tables() -> AsyncIterator[None]:
    """Empty every table after each test so tests never depend on each other."""
    yield
    async with engine.begin() as conn:
        for table in reversed(Base.metadata.sorted_tables):  # children before parents
            await conn.execute(table.delete())


@pytest.fixture
async def session():
    async with SessionLocal() as s:
        yield s


@pytest.fixture
def app():
    return fastapi_app


@pytest.fixture
async def client(app) -> AsyncIterator[AsyncClient]:
    # ASGITransport calls the app in-process: no server, no network, but the full HTTP stack.
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


@pytest.fixture
def register(client):
    """Factory: `token = await register(role="tutor")` creates a user and returns its token."""
    counter = {"n": 0}

    async def _register(role: str = "learner", **overrides) -> dict:
        counter["n"] += 1
        body = {"name": f"User {counter['n']}", "email": f"user{counter['n']}@example.com",
                "password": "correct-horse-battery", "role": role, **overrides}
        response = await client.post("/api/auth/register", json=body)
        assert response.status_code == 201, response.text
        data = response.json()
        return {**data, "headers": {"Authorization": f"Bearer {data['access_token']}"}}

    return _register
