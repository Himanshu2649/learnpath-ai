"""Background job: import a YouTube playlist (POST /api/courses/{id}/import-playlist) or a list of
individual YouTube/Vimeo videos (POST /api/courses/{id}/import-videos, task kind import_videos).

It runs with FastAPI's BackgroundTasks: the endpoint answers 202 straight away, then this
coroutine runs in the same process. It opens its own database session (the request's session
is already closed) and records progress on the `background_tasks` row that
GET /api/tasks/{task_id} reports.

Steps: fetch the playlist (yt-dlp, in a worker thread with a timeout) → keep available videos and
record skipped ones → build the path from those videos (AI grouping when Groq is configured,
otherwise an even split) through the same generator as generate-path (so locks and completion
matched by video URL are kept on re-import) → save.
"""

import asyncio
import logging
import uuid
from dataclasses import asdict

from sqlalchemy import select

from app.ai.client import JSONProvider
from app.api.access import get_course
from app.api.routes.paths import (
    apply_path,
    choose_template,
    old_structure,
    record_path_source,
    set_course_prerequisites,
)
from app.core.config import get_settings
from app.core.errors import ApiError
from app.core.time import now_utc
from app.db.session import SessionLocal
from app.models import BackgroundTask, LearnerProfile, Playlist, User
from app.models.enums import ImportStatus, TaskState
from app.services import playlist_service
from app.services.path_generator import generate_path, subject_key

logger = logging.getLogger("learnpath.workers")


class ImportFailed(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(code)
        self.code, self.message = code, message


async def _fetch(list_id: str) -> playlist_service.PlaylistContents:
    settings = get_settings()
    try:
        title, entries = await asyncio.wait_for(
            asyncio.to_thread(playlist_service.fetch_playlist_entries, list_id,
                              settings.playlist_max_videos, settings.playlist_timeout_seconds),
            timeout=settings.playlist_timeout_seconds * 4)
    except TimeoutError:
        raise ImportFailed("timeout", "YouTube took too long to answer. Try again later.") \
            from None
    except Exception as exc:   # yt-dlp raises DownloadError for missing/private playlists
        text = str(exc).lower()
        if any(word in text for word in ("does not exist", "private", "unavailable", "404")):
            raise ImportFailed("playlist_unavailable", "This playlist doesn't exist or isn't "
                               "public.") from None
        raise ImportFailed("fetch_failed", "Couldn't read the playlist from YouTube.") from None
    return playlist_service.sort_entries(title, entries)


async def _fetch_videos(requested: list[dict], course_title: str
                        ) -> playlist_service.PlaylistContents:
    """Individual videos: read YouTube titles/lengths the learner didn't give (one yt-dlp call
    per video, in a worker thread with an overall timeout); a video that can't be read is kept
    if it has a title, else skipped with the reason."""
    settings = get_settings()
    need = [v["video_id"] for v in requested
            if v["provider"] == "youtube" and (v["title"] is None or v["minutes"] is None)]
    fetched: dict = {}
    if need:
        try:
            fetched = await asyncio.wait_for(
                asyncio.to_thread(playlist_service.fetch_video_info, need,
                                  settings.playlist_timeout_seconds),
                timeout=settings.playlist_timeout_seconds * 4)
        except TimeoutError:
            fetched = dict.fromkeys(need, "timeout")
        except Exception:
            fetched = dict.fromkeys(need, "fetch_failed")
    contents = playlist_service.merge_videos(requested, fetched)
    return playlist_service.PlaylistContents(course_title[:200] or "Your videos",
                                             contents.videos, contents.skipped)


async def run_playlist_import(task_id: uuid.UUID, playlist_id: uuid.UUID,
                              provider: JSONProvider | None) -> None:
    """`provider` is resolved by the endpoint (via the get_ai_provider dependency), so the job
    uses exactly the AI setup the request saw."""
    async with SessionLocal() as session:
        task = await session.get(BackgroundTask, task_id)
        playlist = await session.get(Playlist, playlist_id)
        task.state, playlist.import_status = TaskState.RUNNING, ImportStatus.PROCESSING
        await session.commit()
        try:
            task.result = await _import(session, task, playlist, provider)
            task.state = TaskState.SUCCEEDED
        except (ImportFailed, ApiError) as failure:
            await session.rollback()
            code = getattr(failure, "code", "import_failed")
            await _fail(session, task_id, playlist_id, code, failure.message)
            return
        except Exception:
            logger.exception("playlist import task=%s crashed", task_id)
            await session.rollback()
            await _fail(session, task_id, playlist_id, "import_failed",
                        "Something went wrong while importing.")
            return
        task.finished_at = now_utc()
        await session.commit()
        logger.info("playlist import task=%s ok imported=%s skipped=%s", task_id,
                    task.result["imported"], len(task.result["skipped"]))


async def _fail(session, task_id: uuid.UUID, playlist_id: uuid.UUID, code: str,
                message: str) -> None:
    task = await session.get(BackgroundTask, task_id)
    playlist = await session.get(Playlist, playlist_id)
    task.state, task.error, task.finished_at = TaskState.FAILED, message, now_utc()
    task.result = {**(task.result or {}), "error_code": code}
    playlist.import_status, playlist.error = ImportStatus.FAILED, message
    await session.commit()
    logger.warning("playlist import task=%s failed code=%s", task_id, code)


async def _import(session, task: BackgroundTask, playlist: Playlist,
                  provider: JSONProvider | None) -> dict:
    user = await session.get(User, task.user_id)
    course, _ = await get_course(session, user, playlist.course_id, write=True, structure=True)
    if task.kind == "import_videos":
        contents = await _fetch_videos(task.result["requested"], course.title)
    else:
        contents = await _fetch(playlist_service.playlist_id(playlist.source_url))
    skipped = [asdict(item) for item in contents.skipped]
    if not contents.videos:
        raise ImportFailed("no_available_videos", "None of these videos can be imported.")

    playlist.title = contents.title
    playlist.videos = [asdict(video) for video in contents.videos]
    playlist.skipped = skipped
    playlist.import_status = ImportStatus.COMPLETED   # so choose_template() picks it up
    await session.flush()

    profile = await session.scalar(select(LearnerProfile).where(LearnerProfile.user_id == user.id))
    known = profile.known_topics if profile else []
    choice = await choose_template(session, user, course, known, provider, None)
    generated = generate_path(subject_key(course.subject, course.title), course.level, known,
                              old_structure(course), template=choice.template)
    course.path_template = choice.template
    record_path_source(course, choice)
    counts, removed = await apply_path(session, user, course, generated)
    set_course_prerequisites(course, choice)
    return {"playlist_id": str(playlist.id), "course_id": str(course.id),
            "title": contents.title, "imported": len(contents.videos), "skipped": skipped,
            "modules": len(course.modules), "source": choice.source,
            "fallback_reason": choice.reason,
            "summary": {**asdict(counts), "removed": len(removed)}}
