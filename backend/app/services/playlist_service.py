"""YouTube playlist import (PRD §15: "Validate playlist URLs and restrict processing to supported
sources"). Pure rules + one network function.

Library: yt-dlp in "flat" mode. It reads the playlist page and returns each video's ID, title and
(usually) duration without downloading anything and without an API key.
Limits, honestly:
- It scrapes YouTube's public pages (no official API), so a YouTube change can break it until
  yt-dlp is updated (`uv lock --upgrade-package yt-dlp`).
- Only public and unlisted playlists work; private ones need a login we don't have.
- Durations are sometimes missing; those lessons get the "unknown length" estimate (FR-1.3).
- YouTube may rate-limit or block a server's IP; the import then fails with a clear error.
- We read at most PLAYLIST_MAX_VIDEOS videos (default 100).
The official YouTube Data API v3 would be more stable but needs a separate Google API key.
"""

import logging
import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from urllib.parse import parse_qs, urlparse

from app.services.notes_generator import clean_text

logger = logging.getLogger("learnpath.youtube")

_LIST_ID = re.compile(r"^[A-Za-z0-9_-]{10,64}$")
_VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com",
                 "youtu.be"}
UNAVAILABLE_TITLES = {"[private video]": "private", "[deleted video]": "deleted",
                      "[unavailable video]": "unavailable"}
UNAVAILABLE_STATES = {"private": "private", "needs_auth": "private",
                      "subscriber_only": "members_only", "premium_only": "premium_only"}
MAX_LESSONS_PER_MODULE = 8   # FR-1.2


class InvalidPlaylistUrl(ValueError):
    pass


def playlist_id(url: str) -> str:
    """A supported YouTube playlist link → its list ID, or InvalidPlaylistUrl.

    Accepts youtube.com/playlist?list=…, watch?v=…&list=… and youtu.be/…?list=…, over https.
    Rejects other sites and YouTube "Mix" lists (IDs starting with RD), which are generated
    on the fly and never end.
    """
    parsed = urlparse(url.strip())
    if parsed.scheme != "https" or (parsed.hostname or "").lower() not in YOUTUBE_HOSTS:
        raise InvalidPlaylistUrl("Only https YouTube playlist links are supported")
    list_id = parse_qs(parsed.query).get("list", [""])[0]
    if not _LIST_ID.match(list_id):
        raise InvalidPlaylistUrl("The link has no valid YouTube playlist ID (list=…)")
    if list_id.startswith("RD"):
        raise InvalidPlaylistUrl("YouTube Mix playlists can't be imported")
    return list_id


def canonical_url(list_id: str) -> str:
    return f"https://www.youtube.com/playlist?list={list_id}"


@dataclass(frozen=True)
class PlaylistVideo:
    video_id: str
    title: str
    url: str
    minutes: float | None   # None = unknown length


@dataclass(frozen=True)
class SkippedVideo:
    position: int           # 1-based position in the playlist
    video_id: str | None
    title: str
    reason: str             # private, deleted, unavailable, members_only, upcoming, ...


@dataclass(frozen=True)
class PlaylistContents:
    title: str
    videos: list[PlaylistVideo]
    skipped: list[SkippedVideo]


def sort_entries(raw_title: str, entries: Sequence[dict]) -> PlaylistContents:
    """yt-dlp's flat entries → importable videos + what was skipped and why."""
    videos, skipped, seen = [], [], set()
    for position, entry in enumerate(entries, start=1):
        entry = entry or {}
        video_id = entry.get("id")
        title = " ".join(clean_text(str(entry.get("title") or "")).split())[:200]
        reason = (UNAVAILABLE_TITLES.get(title.casefold())
                  or UNAVAILABLE_STATES.get(entry.get("availability") or "")
                  or ("upcoming" if entry.get("live_status") == "is_upcoming" else None)
                  or ("live" if entry.get("live_status") == "is_live" else None))
        if reason is None and (not isinstance(video_id, str) or not _VIDEO_ID.match(video_id)):
            reason = "unavailable"
        if reason is None and video_id in seen:
            reason = "duplicate"
        if reason is not None:
            skipped.append(SkippedVideo(position, video_id if isinstance(video_id, str) else None,
                                        title or "(no title)", reason))
            continue
        seen.add(video_id)
        duration = entry.get("duration")
        minutes = round(duration / 60, 2) if isinstance(duration, int | float) and duration > 0 \
            else None
        videos.append(PlaylistVideo(video_id, title or f"Video {position}",
                                    f"https://www.youtube.com/watch?v={video_id}", minutes))
    title = " ".join(clean_text(raw_title or "").split())[:200]
    return PlaylistContents(title or "Imported playlist", videos, skipped)


def module_sizes(count: int) -> list[int]:
    """Split `count` lessons, in order, into as few modules as possible with at most 8 each and
    sizes as even as possible (17 → 6, 6, 5), so every module has 2–8 lessons (FR-1.2) whenever
    there are at least 2 videos."""
    if count <= 0:
        return []
    modules = math.ceil(count / MAX_LESSONS_PER_MODULE)
    base, extra = divmod(count, modules)
    return [base + 1 if i < extra else base for i in range(modules)]


def template_from_videos(videos: Sequence[PlaylistVideo], playlist_title: str,
                         groups: Sequence[dict] | None = None,
                         prerequisites: Sequence[str] = ()) -> dict:
    """A generate_path() template whose lessons are the playlist's videos.

    `groups` (from the AI) are [{"title", "topics", "count"}] in playlist order; without them the
    videos are split evenly into "Part 1", "Part 2", ... with the playlist title as topic.
    """
    if groups is None:
        sizes = module_sizes(len(videos))
        topic = playlist_title[:60] or "Practice"
        groups = [{"title": f"Part {i + 1}" if len(sizes) > 1 else playlist_title[:100],
                   "topics": [topic], "count": size} for i, size in enumerate(sizes)]
    modules, start = [], 0
    for group in groups:
        chunk = videos[start:start + group["count"]]
        start += group["count"]
        modules.append({"title": group["title"], "topics": list(group["topics"]),
                        "lessons": [{"title": v.title, "video_url": v.url,
                                     "video_minutes": v.minutes} for v in chunk]})
    return {"video": None, "modules": modules, "prerequisites": list(prerequisites),
            "playlist": True}


def parse_ai_grouping(data: dict, videos: Sequence[PlaylistVideo]) -> tuple[list[dict], list[str]]:
    """AI "playlist_path" output → module groups, or ValueError. The AI only chooses module SIZES,
    titles and topics; the server applies the sizes to the videos in playlist order, so a video
    can't be moved, lost or used twice: the sizes must add up to exactly the number of videos."""
    groups, problems, total = [], [], 0
    for index, module in enumerate(data["modules"]):
        size = module["size"]
        total += size
        if len(videos) >= 2 and not 2 <= size <= MAX_LESSONS_PER_MODULE:
            problems.append(f"module {index + 1} needs 2-8 videos")
        groups.append({"title": clean_text(module["title"]) or f"Part {index + 1}",
                       "topics": _topics(module["topics"]), "count": size})
    if total != len(videos):
        problems.append(f"covers {total} of {len(videos)} videos")
    if problems:
        raise ValueError("; ".join(problems))
    return groups, [clean_text(p) for p in data["prerequisites"]]


def parse_ai_titles(data: dict, sizes: Sequence[int]) -> list[dict]:
    """AI "playlist_titles" output (names for modules the server already split) → groups with the
    given sizes, or ValueError when the AI didn't name exactly one module per input module."""
    modules = data["modules"]
    if len(modules) != len(sizes):
        raise ValueError(f"names {len(modules)} of {len(sizes)} modules")
    return [{"title": clean_text(m["title"]) or f"Part {i + 1}", "topics": _topics(m["topics"]),
             "count": size} for i, (m, size) in enumerate(zip(modules, sizes, strict=True))]


def _topics(raw: Sequence[str]) -> list[str]:
    topics: list[str] = []
    for topic in (clean_text(t) for t in raw):
        if topic and topic.casefold() not in {t.casefold() for t in topics}:
            topics.append(topic)
    return topics or ["Practice"]


def fetch_playlist_entries(list_id: str, max_videos: int, timeout: float) -> tuple[str, list]:
    """Blocking yt-dlp call (no downloads). Tests replace this function."""
    import yt_dlp

    options = {"extract_flat": "in_playlist", "skip_download": True, "quiet": True,
               "no_warnings": True, "playlistend": max_videos, "socket_timeout": timeout,
               "noplaylist": False}
    with yt_dlp.YoutubeDL(options) as client:
        info = client.extract_info(canonical_url(list_id), download=False)
    return info.get("title") or "", list(info.get("entries") or [])[:max_videos]


# ---------- Individual videos (Phase 9): YouTube links, and Vimeo links with a manual title ----

_VIMEO_ID = re.compile(r"^[0-9]{6,12}$")
VIMEO_HOSTS = {"vimeo.com", "www.vimeo.com", "player.vimeo.com"}


class InvalidVideoUrl(ValueError):
    pass


@dataclass(frozen=True)
class VideoLink:
    provider: str           # "youtube" | "vimeo"
    video_id: str
    url: str                # canonical, so completion matched by video URL keeps working


def video_link(url: str) -> VideoLink:
    """A single supported video link → its canonical form, or InvalidVideoUrl.

    YouTube: watch?v=…, youtu.be/…, /embed/…, /shorts/…, /live/… (a list= is ignored: this is one
    video). Vimeo: vimeo.com/<id> or player.vimeo.com/video/<id>. https only.
    """
    from app.services.transcript_service import youtube_video_id

    parsed = urlparse(url.strip())
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https":
        raise InvalidVideoUrl("Use an https video link")
    if host in YOUTUBE_HOSTS or host == "www.youtube-nocookie.com":
        video_id = youtube_video_id(url.strip())
        if video_id is None:
            raise InvalidVideoUrl("The link has no valid YouTube video ID")
        return VideoLink("youtube", video_id, f"https://www.youtube.com/watch?v={video_id}")
    if host in VIMEO_HOSTS:
        parts = parsed.path.strip("/").split("/")
        candidate = parts[1] if host == "player.vimeo.com" and parts[0] == "video" \
            and len(parts) > 1 else parts[0]
        if not _VIMEO_ID.match(candidate):
            raise InvalidVideoUrl("The link has no valid Vimeo video ID")
        return VideoLink("vimeo", candidate, f"https://vimeo.com/{candidate}")
    raise InvalidVideoUrl("Only YouTube and Vimeo video links are supported")


def merge_videos(requested: Sequence[dict], fetched: dict[str, dict | str]) -> PlaylistContents:
    """Requested videos [{provider, video_id, url, title, minutes}] + YouTube metadata
    (`fetched[video_id]` = yt-dlp info, or a skip reason string) → importable videos.

    The learner's own title/minutes win. A YouTube video whose metadata couldn't be read is still
    imported if the learner gave a title (unknown length → FR-1.3 estimate); otherwise skipped
    with the reason. Vimeo isn't fetched: the schema requires a title for it.
    """
    videos, skipped = [], []
    for position, item in enumerate(requested, start=1):
        info = fetched.get(item["video_id"]) if item["provider"] == "youtube" else None
        title = item.get("title")
        minutes = item.get("minutes")
        if isinstance(info, dict):
            title = title or " ".join(clean_text(str(info.get("title") or "")).split())[:200]
            duration = info.get("duration")
            if minutes is None and isinstance(duration, int | float) and duration > 0:
                minutes = round(duration / 60, 2)
        elif isinstance(info, str) and not title:
            skipped.append(SkippedVideo(position, item["video_id"], item["url"], info))
            continue
        videos.append(PlaylistVideo(item["video_id"], title or f"Video {position}",
                                    item["url"], minutes))
    return PlaylistContents("", videos, skipped)


def fetch_video_info(video_ids: Sequence[str], timeout: float) -> dict[str, dict | str]:
    """Single-video metadata (title, length). With YOUTUBE_API_KEY the official Data API is
    tried first (B6); when it can't be used (no key, budget, quota, network) yt-dlp reads the
    watch pages as before. Each failure becomes a skip reason, never a failed import."""
    from app.core.config import get_settings
    from app.services import youtube_api

    settings = get_settings()
    if settings.youtube_api_key:
        found = youtube_api.fetch_videos(video_ids, settings.youtube_api_key.get_secret_value(),
                                         timeout, settings.youtube_daily_unit_budget)
        if found is not None:
            return found
    return _fetch_video_info_yt_dlp(video_ids, timeout)


def _yt_dlp_failure(text: str) -> str:
    """A fixed category for the log (never the message): confirms or rules out the suspected
    cloud-address block (B6) the next time a single-video import fails on the server."""
    if "not a bot" in text or "sign in to confirm" in text:
        return "youtube_bot_check"
    if "private" in text:
        return "private"
    if "unavailable" in text or "not available" in text:
        return "unavailable"
    if "429" in text or "too many requests" in text:
        return "rate_limited"
    return "other"


def _fetch_video_info_yt_dlp(video_ids: Sequence[str], timeout: float) -> dict[str, dict | str]:
    """Blocking yt-dlp metadata reads for single YouTube videos (no downloads)."""
    import yt_dlp

    options = {"skip_download": True, "quiet": True, "no_warnings": True,
               "socket_timeout": timeout, "noplaylist": True}
    found: dict[str, dict | str] = {}
    with yt_dlp.YoutubeDL(options) as client:
        for video_id in video_ids:
            try:
                info = client.extract_info(f"https://www.youtube.com/watch?v={video_id}",
                                           download=False, process=False)
                found[video_id] = {"title": info.get("title"), "duration": info.get("duration")}
            except Exception as exc:
                text = str(exc).lower()
                logger.warning("yt-dlp video read failed: category=%s", _yt_dlp_failure(text))
                found[video_id] = "private" if "private" in text else "unavailable"
    return found
