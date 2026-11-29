"""Create a demo learner with the sample JavaScript path and a 10-question quiz, for trying
the API in Swagger. Works in Docker too: docker compose exec backend python -m scripts.seed_demo

    cd backend
    uv run alembic upgrade head
    uv run python -m scripts.seed_demo

It goes through the real API in-process (no server needed), so every rule and validation runs
exactly as for a real client. Re-running it is safe: an existing demo account is left alone.
"""

import asyncio

from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.db.session import SessionLocal
from app.main import app
from app.models import User

EMAIL, PASSWORD = "demo@example.com", "learnpath-demo"   # example.com is reserved for demos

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
        # F1: the rule-based generator builds the 12-lesson JavaScript path (no AI).
        ok(await api.post(f"/api/courses/{course['id']}/generate-path", headers=headers,
                          json={"use_ai": False}))   # the sample path: no AI credits used
        # A 10-question practice quiz from the frontend's sample question bank.
        quiz = ok(await api.post(f"/api/courses/{course['id']}/adaptive-quiz", headers=headers,
                                 json={"count": 10}))

    print(f"Log in with {EMAIL} / {PASSWORD}")
    print(f"course_id = {course['id']}")
    print(f"quiz_id   = {quiz['id']}")


if __name__ == "__main__":
    asyncio.run(main())
