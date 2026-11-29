"""Topic names → Topic rows, shared by lesson editing and path generation."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Topic


async def course_topics(session: AsyncSession, course_id: uuid.UUID) -> dict[str, Topic]:
    return {t.name.casefold(): t for t in await session.scalars(
        select(Topic).where(Topic.course_id == course_id))}


async def resolve_topics(session: AsyncSession, course_id: uuid.UUID, names: list[str],
                         cache: dict[str, Topic] | None = None) -> list[Topic]:
    """Topic names → Topic rows in this course, reusing existing ones case-insensitively
    ("html" reuses "HTML") and creating the rest. Topics are shared by F2 concepts and F4
    questions, so one spelling per topic matters.

    Pass `cache` (from course_topics) when resolving many lessons in one request: topics
    created earlier in the request aren't saved yet, so a fresh query wouldn't find them.
    """
    existing = cache if cache is not None else await course_topics(session, course_id)
    topics = []
    for name in names:
        topic = existing.get(name.casefold())
        if topic is None:
            topic = Topic(course_id=course_id, name=name)
            session.add(topic)
            existing[name.casefold()] = topic
        topics.append(topic)
    return topics
