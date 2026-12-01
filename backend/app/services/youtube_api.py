"""YouTube Data API v3 for single-video metadata (production blocker B6).

On Render, yt-dlp's full watch-page reads for single videos failed (suspected: YouTube's checks on
cloud addresses) while playlist imports kept working. The official API returns the same title and
length for public videos. It does NOT give transcripts of other people's videos (captions.download
needs the video owner's permission), so transcripts are unchanged.

Quota: `videos.list` costs 1 unit per request for up to 50 ids (the free daily quota is 10,000
units by default — check your Google Cloud console). A per-process daily budget
(YOUTUBE_DAILY_UNIT_BUDGET) and a "quota exceeded" stop keep the app well inside it; when the API
can't be used the caller falls back to yt-dlp.

The key is sent in the X-Goog-Api-Key header, never in the URL, so request logs can't contain it.
"""

import datetime as dt
import logging
import re
import threading
from collections.abc import Sequence

import httpx

API_URL = "https://www.googleapis.com/youtube/v3/videos"
BATCH = 50                         # the API's maximum ids per videos.list request
logger = logging.getLogger("learnpath.youtube")


class QuotaGuard:
    """Units spent today (UTC) in this process; stops at the budget or after quotaExceeded."""

    def __init__(self, today=lambda: dt.datetime.now(dt.UTC).date()):
        self._today, self._lock = today, threading.Lock()
        self._day, self._used, self._blocked_day = None, 0, None

    def take(self, budget: int) -> bool:
        with self._lock:
            day = self._today()
            if day != self._day:
                self._day, self._used = day, 0
            if self._blocked_day == day or self._used >= budget:
                return False
            self._used += 1
            return True

    def exhausted(self) -> None:
        with self._lock:
            self._blocked_day = self._today()

    @property
    def used(self) -> int:
        return self._used


quota = QuotaGuard()


def iso_seconds(value: str | None) -> float | None:
    """ISO 8601 duration (PT1H2M3S, P1DT2H) → seconds; P0D (live/upcoming) or junk → None."""
    match = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", value or "")
    if not match:
        return None
    days, hours, minutes, seconds = (int(x or 0) for x in match.groups())
    total = ((days * 24 + hours) * 60 + minutes) * 60 + seconds
    return total or None


def fetch_videos(video_ids: Sequence[str], key: str, timeout: float, budget: int,
                 transport: httpx.BaseTransport | None = None) -> dict[str, dict | str] | None:
    """{id: {"title", "duration"} | "unavailable"} for every id, or None when the API can't be
    used right now (budget, quota, bad key, network): then the caller uses yt-dlp instead."""
    found: dict[str, dict | str] = {}
    ids = list(dict.fromkeys(video_ids))
    returned = 0
    with httpx.Client(timeout=timeout, transport=transport,
                      headers={"X-Goog-Api-Key": key, "Accept": "application/json"}) as client:
        for start in range(0, len(ids), BATCH):
            batch = ids[start:start + BATCH]
            if not quota.take(budget):
                logger.warning("youtube api skipped: daily budget used (%d units)", quota.used)
                return None
            try:
                response = client.get(API_URL, params={
                    "part": "snippet,contentDetails", "id": ",".join(batch),
                    "fields": "items(id,snippet(title),contentDetails(duration))"})
            except httpx.HTTPError as exc:
                logger.warning("youtube api unreachable: %s", type(exc).__name__)
                return None
            if response.status_code != 200:
                reason = _reason(response)
                if reason in {"quotaExceeded", "dailyLimitExceeded", "rateLimitExceeded"}:
                    quota.exhausted()
                logger.warning("youtube api status=%d reason=%s", response.status_code, reason)
                return None
            items = {item.get("id"): item for item in response.json().get("items", [])}
            returned += len(items)
            for video_id in batch:
                item = items.get(video_id)
                if item is None:                   # private, deleted or never existed
                    found[video_id] = "unavailable"
                    continue
                found[video_id] = {"title": (item.get("snippet") or {}).get("title"),
                                   "duration": iso_seconds((item.get("contentDetails") or {})
                                                           .get("duration"))}
    # requested vs returned: a gap means YouTube didn't list those IDs (private, deleted, or a
    # request/parsing problem) — the log alone then shows which side to look at.
    logger.info("youtube api ok: requested=%d returned=%d units_today=%d",
                len(ids), returned, quota.used)
    return found


def _reason(response: httpx.Response) -> str:
    """Google's error reason (e.g. quotaExceeded, keyInvalid), a fixed word; never the message."""
    try:
        errors = response.json()["error"]["errors"]
        reason = str(errors[0].get("reason", "-"))
    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
        return "-"
    return reason if re.fullmatch(r"[A-Za-z0-9_.-]{1,60}", reason) else "-"
