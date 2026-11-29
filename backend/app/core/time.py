"""Local-date helpers. Streaks, active days and "today" always use the learner's stored time
zone (PRD §11, FR-3.5), never the server's clock zone."""

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo


def now_utc() -> datetime:
    return datetime.now(UTC)


def as_utc(value: datetime) -> datetime:
    """Treat a naive datetime as UTC. (SQLite returns stored UTC timestamps without a zone.)"""
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def sortable_timestamp(value: datetime) -> str:
    """Fixed-width UTC text, so sorting the strings sorts the times (always has microseconds;
    isoformat() drops them when they're zero, which breaks text ordering)."""
    return as_utc(value).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def local_today(timezone: str, now: datetime | None = None) -> date:
    """The learner's current calendar date, e.g. 23:30 UTC is already 'tomorrow' in Kolkata."""
    return (now or now_utc()).astimezone(ZoneInfo(timezone)).date()
