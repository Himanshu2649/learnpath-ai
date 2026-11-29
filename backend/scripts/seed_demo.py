"""Create a demo learner with a JavaScript course and a 10-question quiz, for trying the API
in Swagger before quiz generation exists (Phase 5).

    cd backend
    uv run alembic upgrade head
    uv run python -m scripts.seed_demo

It goes through the real API in-process (no server needed), so every rule and validation runs
exactly as for a real client. Re-running it is safe: an existing demo account is left alone.
"""

import asyncio
import uuid

from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.db.session import SessionLocal
from app.main import app
from app.models import User
from tests.fixtures.factories import create_quiz

EMAIL, PASSWORD = "demo@example.com", "learnpath-demo"   # example.com is reserved for demos

# Module and lesson titles and topics from the frontend's JavaScript template (src/domain.js)
MODULES = [
    ("The foundations", [("Meet JavaScript", 10), ("Variables & data types", 12),
                         ("Operators & expressions", 15)], ["Variables"]),
    ("Think like a developer", [("Conditionals & logic", 10), ("Loops & iteration", 12),
                                ("Functions & scope", 15)], ["Functions"]),
    ("Work with data", [("Arrays & their methods", 10), ("Objects & destructuring", 12),
                        ("Working with JSON", 15)], ["Arrays"]),
    ("Bring it to life", [("The document object model", 10), ("Events & interaction", 12),
                          ("Build a habit tracker", 15)], ["DOM"]),
]


def ok(response) -> dict:
    """Stop with the API's own error message if a seeding call fails."""
    if response.status_code >= 400:
        raise SystemExit(f"{response.request.method} {response.request.url.path} failed "
                         f"({response.status_code}): {response.text}")
    return response.json()


async def main() -> None:
    async with SessionLocal() as session:
        if await session.scalar(select(User).where(User.email == EMAIL)):
            print(f"Demo account already exists. Log in with {EMAIL} / {PASSWORD}")
            return

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://seed") as api:
        auth = ok(await api.post("/api/auth/register", json={
            "name": "Demo Learner", "email": EMAIL, "password": PASSWORD}))
        headers = {"Authorization": f"Bearer {auth['access_token']}"}
        course = ok(await api.post("/api/courses", headers=headers, json={
            "title": "JavaScript Foundations", "subject": "Web development",
            "description": "From variables to the DOM.", "level": "beginner",
            "prerequisites": ["Basic HTML & CSS", "Comfort with a code editor"]}))
        previous = None
        for title, lessons, topics in MODULES:
            module = ok(await api.post(f"/api/courses/{course['id']}/modules", headers=headers,
                                       json={"title": title}))
            for lesson_title, minutes in lessons:
                lesson = ok(await api.post(
                    f"/api/courses/{course['id']}/lessons", headers=headers,
                    json={"module_id": module["id"], "title": lesson_title,
                          "video_minutes": minutes, "topics": topics,
                          "prerequisite_ids": [previous] if previous else []}))
                previous = lesson["id"]

    async with SessionLocal() as session:
        quiz = await create_quiz(session, uuid.UUID(course["id"]), uuid.UUID(auth["user"]["id"]),
                                 [f"js{i}" for i in range(1, 11)])
    print(f"Log in with {EMAIL} / {PASSWORD}")
    print(f"course_id = {course['id']}")
    print(f"quiz_id   = {quiz.id}")


if __name__ == "__main__":
    asyncio.run(main())
