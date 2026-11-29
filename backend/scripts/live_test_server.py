"""Run the real API with YouTube replaced by fixed test data, for the frontend's live tests.

Everything else is real: HTTP, authentication, the database, the background import worker and
task polling. Only the two functions that would reach YouTube (yt-dlp) are swapped, so the live
tests are deterministic and never touch the internet. Use a throwaway database and mock AI:

    DATABASE_URL=sqlite+aiosqlite:///./live.db AI_PROVIDER=mock JWT_SECRET=<random> \\
      uv run alembic upgrade head
    DATABASE_URL=... AI_PROVIDER=mock JWT_SECRET=<random> uv run python scripts/live_test_server.py

Never use this for real data: imports from any other playlist fail as "doesn't exist".
"""

import os
import sys
import time
from pathlib import Path

import uvicorn

# `python scripts/x.py` puts scripts/ on the import path; the app lives one level up.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import playlist_service  # noqa: E402

PLAYLISTS = {
    # 5 videos: 4 importable (one without a length) and 1 private → skipped and reported.
    "PLlivetestplaylist01": ("Live Test Playlist", [
        {"id": "livevideo01", "title": "Variables and types", "duration": 600},
        {"id": "livevideo02", "title": "Functions", "duration": 900},
        {"id": "privatevid1", "title": "[Private video]", "duration": None},
        {"id": "livevideo03", "title": "Arrays", "duration": 720},
        {"id": "livevideo04", "title": "Bonus without length", "duration": None},
    ]),
    "PLlivetestslowimport": ("Slow Playlist", [
        {"id": "slowvideo01", "title": "Slow one", "duration": 300},
        {"id": "slowvideo02", "title": "Slow two", "duration": 300},
    ]),
}
VIDEOS = {
    "W6NZfCO5SIk": {"title": "JavaScript Tutorial for Beginners", "duration": 2880},
    "rfscVS0vtbw": {"title": "Learn Python - Full Course", "duration": 16020},
}


def fake_playlist(list_id: str, max_videos: int, timeout: float):
    if list_id == "PLlivetestprivatelist":
        raise RuntimeError("ERROR: This playlist is private")
    if list_id not in PLAYLISTS:
        raise RuntimeError("ERROR: The playlist does not exist.")
    if list_id == "PLlivetestslowimport":
        time.sleep(float(os.environ.get("LIVE_SLOW_IMPORT_SECONDS", "4")))   # in a worker thread
    title, entries = PLAYLISTS[list_id]
    return title, entries[:max_videos]


def fake_videos(video_ids, timeout: float):
    return {v: VIDEOS.get(v, "unavailable") for v in video_ids}


playlist_service.fetch_playlist_entries = fake_playlist
playlist_service.fetch_video_info = fake_videos

if __name__ == "__main__":
    from app.main import app

    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("PORT", "8010")),
                log_level="warning")
