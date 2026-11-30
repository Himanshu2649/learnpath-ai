"""Transcript helpers + cache, the AI path outline rules, and the rate limiter."""

from datetime import timedelta

import pytest
from sqlalchemy import select

from app.core.rate_limit import SlidingWindowLimiter
from app.core.time import now_utc
from app.models import Transcript
from app.models.enums import TranscriptStatus
from app.services import transcript_service
from app.services.path_generator import generate_path, parse_ai_template
from app.services.transcript_service import (
    TranscriptMissing,
    clean_transcript,
    get_transcript,
    youtube_video_id,
)

# The autouse `transcripts` fixture swaps the fetcher out; keep the real one for its own tests.
REAL_FETCH = transcript_service.fetch_transcript_text
VIDEO = "abcdefghijk"
URL = f"https://www.youtube.com/watch?v={VIDEO}"


@pytest.mark.parametrize("url, expected", [
    (URL + "&t=600s", VIDEO), (f"https://youtu.be/{VIDEO}?si=x", VIDEO),
    (f"https://m.youtube.com/watch?v={VIDEO}", VIDEO),
    (f"https://www.youtube.com/embed/{VIDEO}", VIDEO),
    (f"https://youtube.com/shorts/{VIDEO}", VIDEO),
    ("https://vimeo.com/123", None), ("https://www.youtube.com/watch?v=tooshort", None),
    ("https://www.youtube.com/playlist?list=PL1", None), (None, None), ("", None),
])
def test_youtube_video_id(url, expected):
    assert youtube_video_id(url) == expected


def test_clean_transcript_collapses_and_truncates_at_a_word():
    assert clean_transcript("a\x00b  \n c", 100) == "a b c"
    assert clean_transcript("alpha beta gamma", 12) == "alpha beta"


async def test_transcripts_are_fetched_once_and_cached(session, transcripts):
    transcripts[VIDEO] = "Hello   world"
    first = await get_transcript(session, URL)
    await session.commit()
    transcripts[VIDEO] = "CHANGED"            # a second fetch would see this
    second = await get_transcript(session, URL)
    assert (first.status, first.text) == ("available", "Hello world")
    assert second.text == "Hello world"


@pytest.mark.parametrize("missing, status", [
    (TranscriptMissing(TranscriptStatus.DISABLED, "TranscriptsDisabled"), "disabled"),
    (TranscriptMissing(TranscriptStatus.UNAVAILABLE, "NoTranscriptFound"), "unavailable"),
    (TranscriptMissing(TranscriptStatus.ERROR, "IpBlocked"), "error"),
])
async def test_missing_transcripts_are_handled(session, transcripts, missing, status):
    transcripts[VIDEO] = missing
    result = await get_transcript(session, URL)
    assert (result.status, result.text) == (status, None)


async def test_failed_fetch_is_retried_after_an_hour(session, transcripts):
    transcripts[VIDEO] = TranscriptMissing(TranscriptStatus.ERROR, "IpBlocked")
    await get_transcript(session, URL)
    await session.commit()
    transcripts[VIDEO] = "Now it works"
    assert (await get_transcript(session, URL)).status == "error"    # still cached
    row = await session.scalar(select(Transcript).where(Transcript.video_id == VIDEO))
    row.fetched_at = now_utc() - timedelta(hours=2)
    await session.commit()
    assert (await get_transcript(session, URL)).text == "Now it works"


async def test_slow_fetch_times_out(session, monkeypatch):
    import time

    from app.core.config import get_settings
    from app.services import transcript_service

    monkeypatch.setattr(transcript_service, "fetch_transcript_text",
                        lambda video_id: time.sleep(0.5) or "late")
    monkeypatch.setattr(get_settings(), "transcript_timeout_seconds", 0.05)
    assert (await get_transcript(session, URL)).status == "error"


async def test_non_youtube_links_are_not_fetched(session):
    assert (await get_transcript(session, "https://vimeo.com/1")).status == "unavailable"


def test_empty_transcript_counts_as_unavailable():
    assert clean_transcript("   \n ", 100) == ""


def outline(**extra):
    return {"modules": [{"title": "Basics", "topics": ["Knives", "knives"],
                         "lessons": ["Hold a knife", "Chop an onion"]},
                        {"title": "Heat", "topics": ["Heat"], "lessons": ["Sear", "Simmer"]}],
            "prerequisites": ["A kitchen"], **extra}


def test_ai_outline_becomes_a_template_that_keeps_every_rule():
    template = parse_ai_template(outline())
    assert template["modules"][0]["topics"] == ["Knives"]      # case-insensitive de-duplication
    modules = generate_path("general", "intermediate", ["heat"], template=template)
    lessons = [x for m in modules for x in m.lessons]
    assert [x.title for x in lessons] == ["Hold a knife", "Chop an onion", "Sear", "Simmer"]
    assert [x.minutes for x in lessons] == [17.5, 20.0, 17.5, 20.0]   # FR-1.3 rules still apply
    assert [x.suggested_skip for x in lessons] == [False, False, True, True]
    assert lessons[1].prerequisites == [lessons[0].id]


@pytest.mark.parametrize("modules, problem", [
    ([{"title": "M", "topics": ["T"], "lessons": ["Same", "same"]}], "duplicate lesson title"),
    ([{"title": "M", "topics": ["T"], "lessons": ["One"]}], "needs 2-8 lessons"),
    ([{"title": "M", "topics": ["\x00"], "lessons": ["One", "Two"]}], "has no topics"),
])
def test_ai_outline_rule_violations(modules, problem):
    with pytest.raises(ValueError, match=problem):
        parse_ai_template({"modules": modules, "prerequisites": []})


def test_sliding_window_limiter():
    limiter = SlidingWindowLimiter()
    assert [limiter.hit("u", 2, now=t) for t in (0, 1)] == [0, 0]
    assert limiter.hit("u", 2, now=2) == pytest.approx(58)      # wait until the 1st call expires
    assert limiter.hit("other", 2, now=2) == 0                  # per user
    assert limiter.hit("u", 2, now=60.5) == 0                   # window moved on


@pytest.mark.parametrize("error_name, status", [
    ("TranscriptsDisabled", "disabled"), ("NoTranscriptFound", "unavailable"),
    ("VideoUnavailable", "unavailable"), ("RequestBlocked", "error"),
])
def test_real_fetcher_maps_library_errors(monkeypatch, error_name, status):
    """The real fetch_transcript_text with youtube-transcript-api's own exception classes."""
    import youtube_transcript_api
    from youtube_transcript_api import _errors

    error_class = getattr(_errors, error_name)
    args = (VIDEO, ["en"], None) if error_name == "NoTranscriptFound" else (VIDEO,)

    class FakeApi:
        def fetch(self, video_id, languages):
            raise error_class(*args)

    monkeypatch.setattr(youtube_transcript_api, "YouTubeTranscriptApi", FakeApi)
    with pytest.raises(TranscriptMissing) as missing:
        REAL_FETCH(VIDEO)
    assert missing.value.status == status and missing.value.detail == error_name


def test_real_fetcher_joins_snippets(monkeypatch):
    import youtube_transcript_api

    class Snippet:
        def __init__(self, text):
            self.text = text

    class FakeApi:
        def fetch(self, video_id, languages):
            assert languages[0] == "en"
            return [Snippet("Hello"), Snippet("world")]

    monkeypatch.setattr(youtube_transcript_api, "YouTubeTranscriptApi", FakeApi)
    assert REAL_FETCH(VIDEO) == "Hello world"


async def test_whitespace_only_transcript_is_unavailable(session, transcripts):
    transcripts[VIDEO] = "   "
    result = await get_transcript(session, URL)
    assert (result.status, result.text) == ("unavailable", None)


def test_sliding_window_wait_record_clear_and_memory_bound(monkeypatch):
    limiter = SlidingWindowLimiter()
    for t in (0, 10, 20):
        limiter.record("k", window=100, now=t)
    assert limiter.wait("k", 3, window=100, now=30) == pytest.approx(70)   # oldest at 0
    assert limiter.wait("k", 2, window=100, now=30) == pytest.approx(80)   # 2nd newest at 10
    assert limiter.wait("k", 4, window=100, now=30) == 0
    assert limiter.wait("k", 1, window=100, now=200) == 0
    assert "k" not in limiter._calls                       # expired keys are dropped
    limiter.record("k", window=100, now=0)
    limiter.clear("k")
    assert limiter.wait("k", 1, window=100, now=1) == 0
    monkeypatch.setattr(SlidingWindowLimiter, "MAX_KEYS", 10)
    for i in range(25):
        limiter.record(f"ip{i}", window=1000, now=i)
    assert len(limiter._calls) <= 10                       # attacker-chosen keys stay bounded
    assert "ip24" in limiter._calls and "ip0" not in limiter._calls


async def test_two_learners_fetching_a_new_video_at_once_both_succeed(transcripts, monkeypatch):
    """Regression (Phase 10G): the transcript cache is shared and `video_id` is UNIQUE. Two
    requests for a video nobody has fetched yet both miss the cache; the second one's insert used
    to fail (IntegrityError → 500). Both must succeed, and the cache keeps one row."""
    import asyncio
    import time

    from app.db.session import SessionLocal

    transcripts[VIDEO] = "Shared words"
    fetch = transcript_service.fetch_transcript_text            # the fixture's fake fetcher
    monkeypatch.setattr(transcript_service, "fetch_transcript_text",
                        lambda video_id: time.sleep(0.2) or fetch(video_id))   # both miss first

    async def learner():
        async with SessionLocal() as s:
            result = await get_transcript(s, URL)
            await s.commit()
            return result

    first, second = await asyncio.gather(learner(), learner())
    expected = ("available", "Shared words")
    assert (first.status, first.text) == (second.status, second.text) == expected
    async with SessionLocal() as s:
        rows = (await s.scalars(select(Transcript).where(Transcript.video_id == VIDEO))).all()
    assert [(r.status, r.text) for r in rows] == [("available", "Shared words")]
