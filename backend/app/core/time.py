"""Local-date helpers. Streaks, active days and "today" always use the learner's stored time
zone (PRD §11, FR-3.5), never the server's clock zone."""

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo


def now_utc() -> datetime:
    return datetime.now(UTC)


def local_today(timezone: str, now: datetime | None = None) -> date:
    """The learner's current calendar date, e.g. 23:30 UTC is already 'tomorrow' in Kolkata."""
    return (now or now_utc()).astimezone(ZoneInfo(timezone)).date()
