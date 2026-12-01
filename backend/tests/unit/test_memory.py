"""B3: memory numbers in the logs — numbers only, cheap, and only when the peak grows."""
import logging
import re

import httpx
import pytest

from app.ai.client import GroqProvider
from app.core.config import Settings
from app.core.memory import PeakWatcher, describe, snapshot

KEY = "gsk_" + "Mq7" * 16


def test_snapshot_and_description_are_numbers_only():
    current, peak = snapshot()
    assert peak and peak > 0 and (current is None or current > 0)
    assert re.fullmatch(r"rss_mb=(\d+|n/a) peak_mb=\d+", describe())


def test_watcher_reports_only_growth_and_only_every_interval():
    clock, reads = [0.0], iter([(100, 120), (101, 125), (140, 150), (139, 150), (170, 171)])
    w = PeakWatcher(step_mb=16, interval=10, read=lambda: next(reads), clock=lambda: clock[0])
    assert w.check() == "memory peak_mb=120 rss_mb=100"      # first look reports the baseline
    clock[0] = 5
    assert w.check() is None   # too soon: not even read
    clock[0] = 10
    assert w.check() is None                   # 125 < 120 + 16
    clock[0] = 20
    assert w.check() == "memory peak_mb=150 rss_mb=140"
    clock[0] = 30
    assert w.check() is None                   # unchanged
    clock[0] = 40
    assert w.check() == "memory peak_mb=171 rss_mb=170"


async def test_requests_log_memory_only_when_the_peak_grows(client, caplog, monkeypatch):
    from app import main
    values = iter([(100, 200)] + [(100, 200)] * 5 + [(150, 260)])
    watch = PeakWatcher(step_mb=16, interval=0, read=lambda: next(values))
    monkeypatch.setattr(main, "memory_watch", watch)
    with caplog.at_level(logging.INFO, logger="learnpath"):
        for _ in range(7):
            assert (await client.get("/api/health")).status_code == 200
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("memory ")]
    assert lines == ["memory peak_mb=200 rss_mb=100", "memory peak_mb=260 rss_mb=150"]


def test_ai_log_lines_carry_memory_never_the_key(caplog):
    body = {"id": "x", "object": "chat.completion", "created": 0, "model": "m",
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": "{\"ok\": true}"}}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}}
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=body))
    provider = GroqProvider(Settings(_env_file=None, jwt_secret="x" * 40, groq_api_key=KEY),
                            http_client=httpx.AsyncClient(transport=transport))
    import asyncio
    with caplog.at_level(logging.INFO, logger="learnpath.ai"):
        asyncio.run(provider.complete_json(task="ping", system="s", user="u"))
    line = next(r.getMessage() for r in caplog.records if r.name == "learnpath.ai")
    assert "outcome=ok" in line and re.search(r"rss_mb=(\d+|n/a) peak_mb=\d+", line)
    assert KEY not in caplog.text and "Mq7" not in caplog.text


@pytest.mark.parametrize("reason_status", [401, 500])
def test_failed_ai_calls_log_memory_too(caplog, reason_status):
    transport = httpx.MockTransport(
        lambda request: httpx.Response(reason_status, json={"error": {}}))
    provider = GroqProvider(Settings(_env_file=None, jwt_secret="x" * 40, groq_api_key=KEY,
                                     ai_max_retries=0),
                            http_client=httpx.AsyncClient(transport=transport))
    import asyncio

    from app.ai.client import AIError
    with caplog.at_level(logging.INFO, logger="learnpath.ai"), pytest.raises(AIError):
        asyncio.run(provider.complete_json(task="ping", system="s", user="u"))
    assert re.search(r"outcome=\S+( error_code=\S+)? latency_ms=\d+ rss_mb=(\d+|n/a) peak_mb=\d+",
                     caplog.text)
    assert KEY not in caplog.text
