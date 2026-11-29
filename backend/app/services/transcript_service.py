"""Transcripts for lesson videos (PRD §15: youtube-transcript-api; handle unavailable, disabled
or missing transcripts gracefully; treat transcript text as untrusted).

- Only YouTube links are fetched. Anything else is simply "unavailable".
- Results are cached per video in the `transcripts` table, so a video is fetched once. A failed
  fetch (network, YouTube blocking) is retried after an hour; "disabled" and "unavailable"
  are kept for a day.
- The library is synchronous (it uses `requests`), so it runs in a worker thread with a
  timeout, keeping the event loop free.
"""

import asyncio
import logging
import re
import unicodedata
from dataclasses import dataclass
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.time import as_utc, now_utc
from app.models import Transcript
from app.models.enums import TranscriptStatus

logger = logging.getLogger("learnpath.transcripts")
_VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
RETRY_AFTER = {TranscriptStatus.ERROR: timedelta(hours=1),
               TranscriptStatus.UNAVAILABLE: timedelta(days=1),
               TranscriptStatus.DISABLED: timedelta(days=1)}


class TranscriptMissing(Exception):
    def __init__(self, status: TranscriptStatus, detail: str = ""):
        super().__init__(status)
        self.status, self.detail = status, detail


@dataclass(frozen=True)
class TranscriptResult:
    status: TranscriptStatus
    text: str | None = None
    video_id: str | None = None


def youtube_video_id(url: str | None) -> str | None:
    """watch?v=, youtu.be/, /embed/, /shorts/ and /live/ links → the 11-character video ID."""
    if not url:
        return None
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower().removeprefix("www.").removeprefix("m.")
    candidate = None
    if host == "youtu.be":
        candidate = parsed.path.lstrip("/").split("/")[0]
    elif host in ("youtube.com", "youtube-nocookie.com", "music.youtube.com"):
        if parsed.path == "/watch":
            candidate = parse_qs(parsed.query).get("v", [None])[0]
        else:
            parts = parsed.path.strip("/").split("/")
            if len(parts) >= 2 and parts[0] in ("embed", "shorts", "live", "v"):
                candidate = parts[1]
    return candidate if candidate and _VIDEO_ID.match(candidate) else None


def clean_transcript(text: str, max_chars: int) -> str:
    """Untrusted text: drop control characters, collapse whitespace, cut to `max_chars` at a
    word boundary. (It's also sent to the AI as JSON data, never as instructions.)"""
    text = "".join(ch if unicodedata.category(ch)[0] != "C" else " " for ch in text)
    text = " ".join(text.split())
    if len(text) <= max_chars:
        return text
    return text[:max_chars].rsplit(" ", 1)[0]


def fetch_transcript_text(video_id: str) -> str:
    """Blocking fetch with youtube-transcript-api (English first). Tests replace this."""
    from youtube_transcript_api import YouTubeTranscriptApi
    from youtube_transcript_api import _errors as yt

    try:
        fetched = YouTubeTranscriptApi().fetch(video_id, languages=("en", "en-US", "en-GB"))
    except yt.TranscriptsDisabled as exc:
        raise TranscriptMissing(TranscriptStatus.DISABLED, type(exc).__name__) from None
    except (yt.NoTranscriptFound, yt.VideoUnavailable, yt.VideoUnplayable, yt.InvalidVideoId,
            yt.AgeRestricted) as exc:
        raise TranscriptMissing(TranscriptStatus.UNAVAILABLE, type(exc).__name__) from None
    except Exception as exc:   # blocked IPs, network errors, YouTube page changes...
        raise TranscriptMissing(TranscriptStatus.ERROR, type(exc).__name__) from None
    return " ".join(snippet.text for snippet in fetched)


async def get_transcript(session: AsyncSession, video_url: str | None) -> TranscriptResult:
    settings = get_settings()
    video_id = youtube_video_id(video_url)
    if video_id is None:
        return TranscriptResult(TranscriptStatus.UNAVAILABLE)

    cached = await session.scalar(select(Transcript).where(Transcript.video_id == video_id))
    if cached is not None:
        if cached.status == TranscriptStatus.AVAILABLE:
            return TranscriptResult(cached.status, cached.text, video_id)
        if now_utc() - as_utc(cached.fetched_at) < RETRY_AFTER[TranscriptStatus(cached.status)]:
            return TranscriptResult(TranscriptStatus(cached.status), None, video_id)

    try:
        raw = await asyncio.wait_for(asyncio.to_thread(fetch_transcript_text, video_id),
                                     timeout=settings.transcript_timeout_seconds)
        status, text, detail = TranscriptStatus.AVAILABLE, clean_transcript(
            raw, settings.transcript_max_chars), None
        if not text:
            status, text, detail = TranscriptStatus.UNAVAILABLE, None, "empty"
    except TranscriptMissing as missing:
        status, text, detail = missing.status, None, missing.detail
    except TimeoutError:
        status, text, detail = TranscriptStatus.ERROR, None, "timeout"
    logger.info("transcript video=%s status=%s detail=%s", video_id, status, detail)

    row = cached or Transcript(video_id=video_id)
    row.status, row.text, row.error, row.fetched_at = status, text, detail, now_utc()
    row.language = "en" if text else None
    session.add(row)
    return TranscriptResult(TranscriptStatus(status), text, video_id)
