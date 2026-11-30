"""Time zone names browsers really send must validate on every host, not only on this machine.

Chrome reports India as the legacy name "Asia/Calcutta". Debian-based images (python:*-slim,
our Dockerfile) ship a system tz database without such aliases, so the deployed API rejected
registration while macOS accepted it. The `tzdata` package supplies the full IANA database; these
tests hide the system database (PYTHONTZPATH="") so they fail without it, on any host.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[2]
NAMES = ["Asia/Calcutta", "Asia/Kolkata", "UTC", "America/New_York", "Europe/London"]
INVALID = ["Mars/Base", "Not/AZone", "Asia/Calcuta", "../etc/passwd", ""]

PROBE = """
import json, sys
from zoneinfo import ZoneInfo, available_timezones
import zoneinfo
from pydantic import ValidationError
from app.schemas.auth import RegisterRequest
from app.schemas.profile import ProfileUpdate
names, invalid = json.loads(sys.argv[1]), json.loads(sys.argv[2])
base = {"name": "A", "email": "a@example.com", "password": "long-enough-pw"}
profile = {"goal": "Build websites", "level": "beginner", "known_topics": [], "weekly_minutes": 300,
           "availability": {d: 60 for d in ("mon", "tue", "wed", "thu", "fri", "sat", "sun")},
           "target_date": None, "daily_goal_minutes": 30, "show_practice_tasks": True}
def ok(model, **kw):
    try: model(**kw); return True
    except ValidationError: return False
print(json.dumps({
    "tzpath": list(zoneinfo.TZPATH),
    "available": {n: n in available_timezones() for n in names},
    "loads": {n: ZoneInfo(n).key == n for n in names},
    "register": {n: ok(RegisterRequest, **base, timezone=n) for n in names + invalid},
    "profile": {n: ok(ProfileUpdate, **profile, timezone=n) for n in names + invalid},
    "profile_control": ok(ProfileUpdate, **profile),
}))
"""


@pytest.fixture(scope="module")
def without_system_tzdata():
    env = {**os.environ, "PYTHONTZPATH": ""}          # no /usr/share/zoneinfo: package data only
    run = subprocess.run([sys.executable, "-c", PROBE, json.dumps(NAMES), json.dumps(INVALID)],
                         cwd=BACKEND, env=env, capture_output=True, text=True, timeout=60)
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


def test_the_system_database_is_really_hidden_and_the_profile_body_is_valid(without_system_tzdata):
    assert without_system_tzdata["tzpath"] == []
    assert without_system_tzdata["profile_control"]     # so a rejection below is about the zone


@pytest.mark.parametrize("name", NAMES)
def test_browser_zones_are_known_and_load_without_a_system_database(without_system_tzdata, name):
    assert without_system_tzdata["available"][name]
    assert without_system_tzdata["loads"][name]
    assert without_system_tzdata["register"][name]
    assert without_system_tzdata["profile"][name]


@pytest.mark.parametrize("name", INVALID)
def test_unknown_time_zones_are_still_rejected(without_system_tzdata, name):
    assert without_system_tzdata["register"][name] is False
    assert without_system_tzdata["profile"][name] is False
