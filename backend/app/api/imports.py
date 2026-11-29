"""The latest playlist / video import of a course, for recovering its progress after a page
refresh (Phase 10C). Read-only: the import itself is in routes/playlists.py and the worker."""

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.time import as_utc, now_utc
from app.models import BackgroundTask, Course, Playlist, User
from app.models.enums import TaskState
from app.schemas.course import LatestImport

ACTIVE = (TaskState.QUEUED, TaskState.RUNNING)


def is_interrupted(task: BackgroundTask) -> bool:
    """Same rule as GET /api/tasks/{id}: still "running" long after it started = interrupted
    (e.g. the server restarted)."""
    stale = timedelta(minutes=get_settings().task_stale_minutes)
    return task.state in ACTIVE and now_utc() - as_utc(task.created_at) > stale


async def latest_import(session: AsyncSession, user: User, course: Course) -> LatestImport | None:
    """The course's most recent import that YOU started (a tutor's import of a shared course
    isn't shown to learners: its task is the tutor's)."""
    row = (await session.execute(
        select(Playlist, BackgroundTask)
        .join(BackgroundTask, BackgroundTask.id == Playlist.task_id)
        .where(Playlist.course_id == course.id, BackgroundTask.user_id == user.id)
        .order_by(Playlist.created_at.desc(), Playlist.id.desc()).limit(1))).first()
    if row is None:
        return None
    playlist, task = row
    result = task.result or {}
    requested = result.get("requested") or []
    kind = "videos" if task.kind == "import_videos" else "playlist"
    links = [v["url"] for v in requested if isinstance(v, dict) and v.get("url")] \
        if kind == "videos" else [playlist.source_url]
    state, error = task.state, task.error
    if is_interrupted(task):
        state, error = TaskState.FAILED, "Interrupted"
    return LatestImport(task_id=task.id, kind=kind, state=state, error=error,
                        error_code=result.get("error_code"), links=links,
                        started_at=task.created_at, finished_at=task.finished_at)

