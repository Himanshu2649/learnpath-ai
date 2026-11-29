"""POST /api/courses/{course_id}/import-playlist (PRD §15 "Start playlist processing")."""

import uuid
from datetime import timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, status
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from app.ai.client import JSONProvider, get_ai_provider
from app.api.access import get_course
from app.api.structure import ordered_lessons
from app.core.config import get_settings
from app.core.deps import SessionDep
from app.core.errors import Conflict, Unprocessable
from app.core.rate_limit import GenerationUser
from app.core.time import now_utc
from app.models import BackgroundTask, Playlist
from app.models.enums import ImportStatus, TaskState
from app.schemas.tasks import ImportPlaylistRequest, ImportStarted
from app.services.playlist_service import InvalidPlaylistUrl, canonical_url, playlist_id
from app.workers.playlist_import import run_playlist_import

router = APIRouter(prefix="/api")
ACTIVE = (ImportStatus.PENDING, ImportStatus.PROCESSING)


@router.post("/courses/{course_id}/import-playlist", response_model=ImportStarted,
             status_code=status.HTTP_202_ACCEPTED)
async def import_playlist(course_id: uuid.UUID, body: ImportPlaylistRequest,
                          user: GenerationUser, session: SessionDep,
                          background: BackgroundTasks,
                          provider: JSONProvider | None = Depends(get_ai_provider),
                          ) -> ImportStarted:
    """Validate a YouTube playlist link and import its videos as the course's lessons, in the
    background. Poll the returned status_url (GET /api/tasks/{task_id})."""
    course, _ = await get_course(session, user, course_id, write=True, structure=True)
    try:
        list_id = playlist_id(body.url)
    except InvalidPlaylistUrl as exc:
        raise Unprocessable(str(exc), details=[{"loc": ["body", "url"], "msg": str(exc),
                                                "type": "invalid_playlist_url"}]) from None
    if ordered_lessons(course) and not body.confirm:
        raise Conflict("This course already has lessons. Send confirm=true to rebuild the path "
                       "from the playlist; locked items and completion matched by video URL "
                       "are kept.", code="confirmation_required")

    # An import that has been "running" far too long was interrupted (e.g. a restart).
    stale = now_utc() - timedelta(minutes=get_settings().task_stale_minutes)
    await session.execute(update(Playlist).where(
        Playlist.course_id == course.id, Playlist.import_status.in_(ACTIVE),
        Playlist.updated_at < stale).values(import_status=ImportStatus.FAILED,
                                            error="Interrupted"))
    running = await session.scalar(select(Playlist).where(
        Playlist.course_id == course.id, Playlist.import_status.in_(ACTIVE)))
    if running is not None:
        raise Conflict("An import is already running for this course",
                       code="import_in_progress", details={"task_id": str(running.task_id)})

    task = BackgroundTask(id=uuid.uuid4(), user_id=user.id, kind="import_playlist",
                          state=TaskState.QUEUED)
    playlist = Playlist(id=uuid.uuid4(), course_id=course.id, source_url=canonical_url(list_id),
                        import_status=ImportStatus.PENDING, task_id=task.id)
    task.result = {"playlist_id": str(playlist.id), "course_id": str(course.id)}
    session.add_all([task, playlist])
    try:
        await session.commit()
    except IntegrityError:   # another request started an import a moment ago
        await session.rollback()
        raise Conflict("An import is already running for this course",
                       code="import_in_progress") from None
    background.add_task(run_playlist_import, task.id, playlist.id, provider)
    return ImportStarted(task_id=task.id, playlist_id=playlist.id,
                         status_url=f"/api/tasks/{task.id}")
