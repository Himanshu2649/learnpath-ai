"""B6: single-video metadata through the YouTube Data API, quota-aware, key never exposed."""
import datetime as dt
import logging

import httpx
import pytest

from app.core.config import Settings, get_settings
from app.core.logging import redact
from app.services import playlist_service, youtube_api

KEY = "AIza" + "Sy" + "K" * 33          # the shape of a Google API key; fake
# conftest replaces fetch_video_info in every test; keep the real one (as test_playlist_rules does)
REAL_FETCH_VIDEO_INFO = playlist_service.fetch_video_info


@pytest.fixture(autouse=True)
def fresh_quota(monkeypatch):
    days = {"today": dt.date(2026, 12, 1)}
    guard = youtube_api.QuotaGuard(today=lambda: days["today"])
    monkeypatch.setattr(youtube_api, "quota", guard)
    return days


def api(handler):
    return httpx.MockTransport(handler)


def items(*specs):
    return {"items": [{"id": i, "snippet": {"title": t}, "contentDetails": {"duration": d}}
                      for i, t, d in specs]}


def test_titles_and_lengths_come_back_missing_ids_are_unavailable():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json=items(("W6NZfCO5SIk", "JavaScript Tutorial", "PT48M17S"),
                                              ("live0000000", "Live now", "P0D")))
    found = youtube_api.fetch_videos(["W6NZfCO5SIk", "live0000000", "aaaaaaaaaaa"], KEY, 5, 100,
                                     transport=api(handler))
    assert found == {"W6NZfCO5SIk": {"title": "JavaScript Tutorial", "duration": 2897},
                     "live0000000": {"title": "Live now", "duration": None},
                     "aaaaaaaaaaa": "unavailable"}
    request = seen[0]
    assert request.headers["X-Goog-Api-Key"] == KEY                  # header only…
    assert KEY not in str(request.url) and "key=" not in str(request.url)   # …never in the URL
    assert request.url.params["id"] == "W6NZfCO5SIk,live0000000,aaaaaaaaaaa"


def test_fifty_ids_per_request_one_unit_each():
    sizes = []

    def handler(request):
        ids = request.url.params["id"].split(",")
        sizes.append(len(ids))
        return httpx.Response(200, json=items(*[(i, f"T {i}", "PT1M") for i in ids]))
    ids = [f"vid{i:08d}" for i in range(120)]
    found = youtube_api.fetch_videos(ids, KEY, 5, 100, transport=api(handler))
    assert sizes == [50, 50, 20] and youtube_api.quota.used == 3 and len(found) == 120


def test_the_daily_budget_stops_the_api_and_lets_the_caller_fall_back(fresh_quota):
    handler = lambda request: httpx.Response(200, json=items())       # noqa: E731
    assert youtube_api.fetch_videos(["a" * 11], KEY, 5, 2, transport=api(handler)) is not None
    assert youtube_api.fetch_videos(["b" * 11], KEY, 5, 2, transport=api(handler)) is not None
    assert youtube_api.fetch_videos(["c" * 11], KEY, 5, 2, transport=api(handler)) is None
    fresh_quota["today"] = dt.date(2026, 12, 2)                       # a new UTC day
    assert youtube_api.fetch_videos(["d" * 11], KEY, 5, 2, transport=api(handler)) is not None


def test_quota_exceeded_stops_all_requests_until_the_next_day(fresh_quota):
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(403, json={"error": {"errors": [{"reason": "quotaExceeded"}],
                                                   "message": "quota for project 123 exceeded"}})
    assert youtube_api.fetch_videos(["a" * 11], KEY, 5, 100, transport=api(handler)) is None
    assert youtube_api.fetch_videos(["a" * 11], KEY, 5, 100, transport=api(handler)) is None
    assert len(calls) == 1                                            # no second request today
    fresh_quota["today"] = dt.date(2026, 12, 2)
    youtube_api.fetch_videos(["a" * 11], KEY, 5, 100, transport=api(handler))
    assert len(calls) == 2


@pytest.mark.parametrize("response", [
    httpx.Response(400, json={"error": {"errors": [{"reason": "keyInvalid"}]}}),
    httpx.Response(500, text="oops"),
])
def test_other_errors_fall_back_and_log_only_the_reason(response, caplog):
    with caplog.at_level(logging.INFO):
        assert youtube_api.fetch_videos(["a" * 11], KEY, 5, 100,
                                        transport=api(lambda r: response)) is None
    assert KEY not in caplog.text and "oops" not in caplog.text


def test_network_failure_falls_back(caplog):
    def handler(request):
        raise httpx.ConnectError("boom", request=request)
    with caplog.at_level(logging.INFO):
        assert youtube_api.fetch_videos(["a" * 11], KEY, 5, 100, transport=api(handler)) is None
    assert "youtube api unreachable: ConnectError" in caplog.text and KEY not in caplog.text


def test_successful_requests_never_log_the_key(caplog):
    handler = lambda request: httpx.Response(200, json=items(("a" * 11, "T", "PT1M")))  # noqa: E731
    with caplog.at_level(logging.DEBUG):
        youtube_api.fetch_videos(["a" * 11], KEY, 5, 100, transport=api(handler))
    assert KEY not in caplog.text


@pytest.mark.parametrize("value, seconds", [
    ("PT48M17S", 2897), ("PT1H", 3600), ("P1DT2H", 93600), ("PT0S", None), ("P0D", None),
    ("", None), (None, None), ("garbage", None)])
def test_iso_durations(value, seconds):
    assert youtube_api.iso_seconds(value) == seconds


def test_fetch_video_info_uses_the_api_when_a_key_is_set_else_yt_dlp(monkeypatch):
    calls = []
    monkeypatch.setattr(youtube_api, "fetch_videos",
                        lambda ids, key, timeout, budget: calls.append(("api", key)) or
                        {i: {"title": "T", "duration": 60} for i in ids})
    monkeypatch.setattr(playlist_service, "_fetch_video_info_yt_dlp",
                        lambda ids, timeout: calls.append(("yt-dlp", None)) or {})
    settings = get_settings()
    monkeypatch.setattr(settings, "youtube_api_key", None)
    REAL_FETCH_VIDEO_INFO(["a" * 11], 5)
    from pydantic import SecretStr
    monkeypatch.setattr(settings, "youtube_api_key", SecretStr(KEY))
    assert REAL_FETCH_VIDEO_INFO(["a" * 11], 5)["a" * 11]["title"] == "T"
    monkeypatch.setattr(youtube_api, "fetch_videos", lambda *a: calls.append(("api", "none")))
    REAL_FETCH_VIDEO_INFO(["a" * 11], 5)                              # API unusable → yt-dlp
    assert calls == [("yt-dlp", None), ("api", KEY), ("api", "none"), ("yt-dlp", None)]


@pytest.mark.parametrize("message, category", [
    ("ERROR: [youtube] x: Sign in to confirm you're not a bot", "youtube_bot_check"),
    ("ERROR: Private video", "private"), ("Video unavailable", "unavailable"),
    ("HTTP Error 429: Too Many Requests", "rate_limited"), ("something else", "other")])
def test_yt_dlp_failures_are_logged_as_fixed_categories(message, category):
    assert playlist_service._yt_dlp_failure(message.lower()) == category


def test_google_keys_are_redacted_and_the_startup_line_shows_presence_only(monkeypatch):
    assert KEY not in redact(f"request with key {KEY} failed")
    monkeypatch.setenv("YOUTUBE_API_KEY", KEY)
    line = Settings(_env_file=None, jwt_secret="x" * 40).ai_diagnostics()
    assert "(the YouTube key is present)" in line and KEY not in line
    monkeypatch.setenv("YOUTUBE_API_KEY", "  ")
    again = Settings(_env_file=None, jwt_secret="x" * 40).ai_diagnostics()
    assert "(the YouTube key is missing)" in again


def test_the_ok_line_says_how_many_videos_youtube_returned(caplog):
    handler = lambda request: httpx.Response(200, json=items(("a" * 11, "T", "PT1M")))  # noqa: E731
    with caplog.at_level(logging.INFO, logger="learnpath.youtube"):
        youtube_api.fetch_videos(["a" * 11, "b" * 11], KEY, 5, 100, transport=api(handler))
    assert "youtube api ok: requested=2 returned=1 units_today=1" in caplog.text
