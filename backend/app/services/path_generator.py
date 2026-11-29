"""F1 learning path rules. Phase 2 needs only the duration estimate; the rule-based generator
is added in Phase 4.

Everything in services/ is a *pure function*: plain values in, plain values out, no database,
no HTTP, no clock. That's why the PRD rules live here and not in the routes:
- each rule can be tested with one line (`estimate_duration(12, "beginner") == ...`),
- the same rule is reused by every route that needs it (create, edit, change of course level),
- it's easy to compare line by line with the JavaScript version in the frontend.
"""

from dataclasses import dataclass

# FR-1.3 / F1 business rules
PACE_FACTORS = {"beginner": 1.5, "intermediate": 1.25, "advanced": 1.1}
PRACTICE_MINUTES = 5
UNKNOWN_VIDEO_MINUTES = 10


@dataclass(frozen=True)
class DurationEstimate:
    minutes: float
    unknown: bool  # True when the video length wasn't known (PRD: "mark the estimate as unknown")


def estimate_duration(video_minutes: float | None, level: str,
                      has_practice: bool = True) -> DurationEstimate:
    """durationMinutes = videoMinutes × paceFactor + practiceMinutes.

    Matches the frontend's `estimate()` in src/domain.js:
    - unknown length → 10 video minutes, so the estimate is 10 × paceFactor (+5 with practice).
      Like the frontend's `Number(v) || 10`, a length of 0 also counts as unknown.
    - an unrecognised level falls back to the beginner factor (1.5).
    Rounded to 2 decimals to drop float noise (e.g. 15 × 1.1 = 16.500000000000004).
    """
    unknown = not video_minutes
    video = UNKNOWN_VIDEO_MINUTES if unknown else float(video_minutes)
    pace = PACE_FACTORS.get(level, PACE_FACTORS["beginner"])
    practice = PRACTICE_MINUTES if has_practice else 0
    return DurationEstimate(minutes=round(video * pace + practice, 2), unknown=unknown)
