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
# Never call a real AI service from tests, even if backend/.env holds a real GROQ_API_KEY:
# real environment variables win over .env values.
os.environ["AI_PROVIDER"] = "mock"
os.environ["GROQ_API_KEY"] = ""
# Same for YouTube: tests never call the real Data API, even with a key in backend/.env.
os.environ["YOUTUBE_API_KEY"] = ""
# Tests register many users from one in-process "IP"; the sign-up limit has its own tests.
os.environ["REGISTER_MAX_PER_IP"] = "10000"
# /api/health reports the running commit; tests see "unknown" unless a test sets it.
os.environ.pop("RENDER_GIT_COMMIT", None)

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
                "password": "correct-horse-battery", **overrides}
        response = await client.post("/api/auth/register", json=body)
        assert response.status_code == 201, response.text
        data = response.json()
        if role != "learner":
            # Sign-ups are always learners (audit S1); tutors are promoted by an operator,
            # exactly as scripts/set_role.py does. The next request re-reads the role.
            from app.models.enums import Role
            from scripts.set_role import set_role

            await set_role(data["user"]["email"], Role(role))
            data["user"]["role"] = role
        return {**data, "headers": {"Authorization": f"Bearer {data['access_token']}"}}

    return _register


@pytest.fixture
def build(client):
    """Factory: create a course with modules of lessons through the API.

    `ids = await build(user, {"M1": ["A", "B"]})` → {"course": id, "M1": id, "A": id, ...}.
    Each lesson has 10 video minutes (20 estimated minutes at beginner level)."""

    async def _build(user, modules: dict[str, list[str]], level="beginner", **course_extra):
        course = (await client.post("/api/courses", headers=user["headers"], json={
            "title": "Course", "level": level, **course_extra})).json()
        ids = {"course": course["id"]}
        for module_title, lessons in modules.items():
            module = (await client.post(f"/api/courses/{course['id']}/modules",
                                        json={"title": module_title},
                                        headers=user["headers"])).json()
            ids[module_title] = module["id"]
            for title in lessons:
                response = await client.post(f"/api/courses/{course['id']}/lessons",
                                             headers=user["headers"], json={
                                                 "module_id": module["id"], "title": title,
                                                 "video_minutes": 10})
                assert response.status_code == 201, response.text
                ids[title] = response.json()["id"]
        return ids

    return _build


# ---------- AI and transcripts: no network in tests ----------

class FakeProvider:
    """Scripted stand-in for GroqProvider. `responses[task]` is a dict to return, or an
    exception to raise. Records every call so tests can inspect what was sent."""

    name, model = "fake", "fake-model"

    def __init__(self):
        self.responses: dict = {}
        self.calls: list[dict] = []

    async def complete_json(self, *, task: str, system: str, user: str):
        from app.ai.client import AIResult

        self.calls.append({"task": task, "system": system, "user": user})
        response = self.responses.get(task)
        if callable(response):                    # an answer that depends on the request
            response = response(user)
        if isinstance(response, Exception):
            raise response
        if response is None:
            raise AssertionError(f"FakeProvider has no response for task {task!r}")
        return AIResult(data=response, model=self.model, latency_ms=1, total_tokens=10)

    async def complete_chat(self, *, messages: list, max_tokens: int):
        """Shishpal: `responses["chat"]` is text, a callable(messages) → text, or an exception."""
        from app.ai.client import ChatResult

        self.calls.append({"task": "chat", "messages": messages, "max_tokens": max_tokens})
        response = self.responses.get("chat")
        if callable(response):
            response = response(messages)
        if isinstance(response, Exception):
            raise response
        if response is None:
            raise AssertionError("FakeProvider has no response for task 'chat'")
        return ChatResult(text=response, model=self.model, latency_ms=1, total_tokens=10)


@pytest.fixture
def fake_ai(app):
    from app.ai.client import get_ai_provider, get_chat_provider

    provider = FakeProvider()
    app.dependency_overrides[get_ai_provider] = lambda: provider
    app.dependency_overrides[get_chat_provider] = lambda: provider
    yield provider
    app.dependency_overrides.pop(get_ai_provider, None)
    app.dependency_overrides.pop(get_chat_provider, None)


@pytest.fixture
def join(client):
    """Tutor sharing (Option B): `await join(tutor, course_id, learner, ...)` makes each learner
    a member with the course's invite code, as a learner would in the app."""

    async def _join(owner, course_id, *learners):
        sharing = (await client.get(f"/api/courses/{course_id}/sharing",
                                    headers=owner["headers"])).json()
        for learner in learners:
            response = await client.post("/api/courses/join", headers=learner["headers"],
                                         json={"code": sharing["invite_code"]})
            assert response.status_code == 200, response.text

    return _join


@pytest.fixture
def outbox(app):
    """Mock email delivery (EMAIL_PROVIDER=console's sender): returns the list of sent messages."""
    from app.services.email import ConsoleEmailSender, get_email_sender

    sender = ConsoleEmailSender()
    app.dependency_overrides[get_email_sender] = lambda: sender
    yield sender.outbox
    app.dependency_overrides.pop(get_email_sender, None)


@pytest.fixture(autouse=True)
def transcripts(monkeypatch):
    """Every video has no transcript unless a test adds one: `transcripts["abcdefghijk"] = ...`
    (text, or a TranscriptMissing to raise)."""
    from app.models.enums import TranscriptStatus
    from app.services import transcript_service

    known: dict = {}

    def fake_fetch(video_id: str) -> str:
        value = known.get(video_id, transcript_service.TranscriptMissing(
            TranscriptStatus.UNAVAILABLE, "NoTranscriptFound"))
        if isinstance(value, Exception):
            raise value
        return value

    monkeypatch.setattr(transcript_service, "fetch_transcript_text", fake_fetch)
    return known


@pytest.fixture(autouse=True)
def _reset_rate_limits():
    from app.core.rate_limit import limiter
    from app.services import chat_service

    limiter.reset()
    chat_service.reset_state()
    yield
    limiter.reset()
    chat_service.reset_state()


@pytest.fixture(autouse=True)
def playlists(monkeypatch):
    """No YouTube in tests: `playlists["PL…"] = ("Title", [entries])`, or an Exception to
    raise. Unknown playlists behave like a missing one."""
    from app.services import playlist_service

    known: dict = {}

    def fake_fetch(list_id: str, max_videos: int, timeout: float):
        value = known.get(list_id, Exception("ERROR: The playlist does not exist."))
        if isinstance(value, Exception):
            raise value
        title, entries = value
        return title, list(entries)[:max_videos]

    monkeypatch.setattr(playlist_service, "fetch_playlist_entries", fake_fetch)
    return known


@pytest.fixture(autouse=True)
def videos(monkeypatch):
    """No YouTube in tests: `videos["abcdefghijk"] = {"title", "duration"}`, or a skip reason
    string. Unknown videos come back "unavailable". Records the IDs asked for."""
    from app.services import playlist_service

    known: dict = {}
    known_calls: list = []

    def fake_info(video_ids, timeout):
        known_calls.append(list(video_ids))
        return {v: known.get(v, "unavailable") for v in video_ids}

    monkeypatch.setattr(playlist_service, "fetch_video_info", fake_info)
    known["__calls__"] = known_calls
    return known


@pytest.fixture(autouse=True)
def _no_internet(monkeypatch):
    """Tests must never reach Groq, YouTube or anything else on the internet: they'd cost API
    credits and fail whenever the network does. Local database sockets are still allowed."""
    import socket

    real_connect, real_connect_ex = socket.socket.connect, socket.socket.connect_ex
    local = {"127.0.0.1", "::1", "localhost"}

    def allowed(sock, address) -> bool:
        return sock.family == getattr(socket, "AF_UNIX", None) or (
            isinstance(address, tuple) and address[0] in local)

    def refuse(sock, address):
        sock.close()      # don't leave a half-made socket behind (ResourceWarning)
        raise RuntimeError(f"Tests must not use the network (tried {address!r})")

    def connect(sock, address):
        return real_connect(sock, address) if allowed(sock, address) else refuse(sock, address)

    def connect_ex(sock, address):
        return (real_connect_ex(sock, address) if allowed(sock, address)
                else refuse(sock, address))

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket.socket, "connect_ex", connect_ex)
