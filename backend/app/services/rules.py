"""Shared rule constants and helpers. Mirrors `RULES` at the top of src/domain.js."""

import math
from types import MappingProxyType

# Same numbers as the frontend's
#   RULES = { weak: 60, strong: 80, minimumTopicAnswers: 3, activeDayMinutes: 10,
#             minimumSessionMinutes: 1 }
RULES = MappingProxyType({
    "weak": 60,                     # FR-4.4: Weak < 60 %
    "strong": 80,                   # FR-4.4: Strong ≥ 80 %, Needs review in between
    "minimum_topic_answers": 3,     # FR-4.4: fewer answered questions → "Not enough data"
    "active_day_minutes": 10,       # F3: an active day has ≥ 10 study minutes (or a lesson/quiz)
    "minimum_session_minutes": 1,   # FR-3.1: shorter sessions are discarded
})


def js_round(value: float) -> int:
    """JavaScript's Math.round: halves round *up* (12.5 → 13, -2.5 → -2).

    Python's built-in round() rounds halves to the nearest *even* number (12.5 → 12), which
    would make e.g. a 1-of-8 quiz score 12 % here but 13 % in the frontend.
    """
    floor = math.floor(value)
    return floor + 1 if value - floor >= 0.5 else floor


def js_round_1(value: float) -> float:
    """Math.round(value * 10) / 10 (one decimal place, JavaScript style)."""
    return js_round(value * 10) / 10


def format_number(value: float) -> str:
    """How a JS template string prints a number: 15.0 → "15", 15.5 → "15.5"."""
    return str(int(value)) if float(value).is_integer() else str(value)
