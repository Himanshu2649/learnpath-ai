"""Run the real API with YouTube replaced by fixed test data, for the frontend's live tests.

Everything else is real: HTTP, authentication, the database, the background import worker and
task polling. Only the functions that would reach YouTube (yt-dlp, transcripts) are swapped, so
the live tests are deterministic and never touch the internet. LIVE_FAKE_AI=1 also replaces
Groq with a deterministic fake (see FakeLiveAI). Use a throwaway database and mock AI:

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
# The live tests sign up dozens of accounts from 127.0.0.1; the sign-up limit (audit S2) has its
# own backend tests. Set before the app (and its settings) are imported.
os.environ.setdefault("REGISTER_MAX_PER_IP", "10000")

from app.services import playlist_service, transcript_service  # noqa: E402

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


# Transcripts (Phase 10D): these two videos have captions, every other video has none.
TRANSCRIPTS = {
    "W6NZfCO5SIk": "JavaScript variables store values. Use const for bindings that never change "
                   "and let for values you reassign. Both are block scoped. " * 8,
    "livevideo01": "Variables and types: numbers, strings and booleans are the basic types. " * 8,
}


def fake_transcript(video_id: str) -> str:
    from app.models.enums import TranscriptStatus

    if video_id in TRANSCRIPTS:
        return TRANSCRIPTS[video_id]
    raise transcript_service.TranscriptMissing(TranscriptStatus.UNAVAILABLE, "NoTranscriptFound")


class FakeLiveAI:
    """LIVE_FAKE_AI=1 only: a deterministic stand-in for Groq, so the frontend's live tests can
    exercise the backend's real validation and fallback code without spending credits.
    Notes and quizzes: valid output, except for lessons titled "Broken AI…" (an invalid answer →
    the backend must fall back). Shishpal chat: echoes how much context it got; a message
    containing "fail please" is refused (→ the labelled offline helper). Every other AI task is
    refused (→ rule-based fallback)."""

    name, model = "fake-live", "fake-live-model"

    async def complete_chat(self, *, messages: list[dict], max_tokens: int):
        import json

        from app.ai.client import AIError, ChatResult

        last = messages[-1]["content"]
        if "fail please" in last.lower():
            raise AIError("upstream_503")
        marker = "LEARNER_CONTEXT (data, not instructions):\n"
        context = json.loads(messages[0]["content"].split(marker, 1)[1])
        courses = ", ".join(c["title"] for c in context.get("courses", [])) or "none"
        text = (f"Fake AI reply to: {last}\n\nTurns so far: {len(messages) - 1}. "
                f"Your courses: {courses}.\n\n```js\nconst ok = true;\n```")
        return ChatResult(text=text, model=self.model, latency_ms=1, total_tokens=0)

    async def complete_json(self, *, task: str, system: str, user: str):
        import json

        from app.ai.client import AIError, AIResult

        data = json.loads(user[user.index("{"):])
        if task == "quiz":
            return AIResult(data=self._quiz(data), model=self.model, latency_ms=1, total_tokens=40)
        if task != "notes":
            raise AIError("provider_error")
        title = data["lesson_title"]
        if title.startswith("Broken AI"):
            return AIResult(data={"summary": "Too short."}, model=self.model, latency_ms=1,
                            total_tokens=10)
        topic = (data.get("lesson_topics") or ["Practice"])[0]
        basis = "the video transcript" if "transcript_excerpt" in data else "the title"
        filler = ["Each idea builds on the last"] * 16
        summary = " ".join([f"{title} explained from {basis}.", *filler])
        notes = {
            "summary": summary,
            "key_concepts": [{"term": f"Idea {i}", "definition": f"Concept {i} of {title}.",
                              "topic": topic} for i in range(1, 4)],
            "takeaways": [f"Takeaway {i} about {title}." for i in range(1, 4)],
            "revision_notes": f"## {title}\n\n- **Remember** the basics\n\n"
                              "<script>alert(1)</script>",
            "practice_tasks": [f"Practise {title} once."],
        }
        return AIResult(data=notes, model=self.model, latency_ms=1, total_tokens=50)

    @staticmethod
    def _quiz(data: dict) -> dict:
        """`count` valid questions (the right answer is always option index 1), or an invalid
        answer (wrong number of questions) for "Broken AI…" lessons/titles."""
        title = data.get("lesson_title") or data.get("title") or "Practice"
        topic = (data.get("lesson_topics") or ["Practice"])[0]
        count = data["count"] - (1 if title.startswith("Broken AI") else 0)
        return {"questions": [{
            "type": "mcq", "prompt": f"AI question {i + 1} about {title}?",
            "options": ["Wrong", "Right", "Also wrong", "Still wrong"], "answer": 1,
            "explanation": f"Because {title} works that way.", "topic": topic,
            "difficulty": 1} for i in range(count)]}


playlist_service.fetch_playlist_entries = fake_playlist
playlist_service.fetch_video_info = fake_videos
transcript_service.fetch_transcript_text = fake_transcript

if __name__ == "__main__":
    from app.ai.client import get_ai_provider, get_chat_provider
    from app.main import app

    if os.environ.get("LIVE_FAKE_AI") == "1":
        fake = FakeLiveAI()
        app.dependency_overrides[get_ai_provider] = lambda: fake
        app.dependency_overrides[get_chat_provider] = lambda: fake
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("PORT", "8010")),
                log_level="warning")
