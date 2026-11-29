"""F1 duration rule (FR-1.3). Expected values are what src/domain.js `estimate()` returns."""

import pytest

from app.services.path_generator import PACE_FACTORS, estimate_duration


@pytest.mark.parametrize("video, level, practice, expected", [
    (10, "beginner", True, 20.0),        # 10 × 1.5 + 5
    (12, "intermediate", True, 20.0),    # 12 × 1.25 + 5
    (15, "advanced", True, 21.5),        # 15 × 1.1 + 5 (float noise rounded away)
    (20, "beginner", False, 30.0),       # no practice tasks → +0
    (7.5, "intermediate", True, 14.38),  # fractional minutes, 2-decimal rounding
])
def test_known_length(video, level, practice, expected):
    estimate = estimate_duration(video, level, practice)
    assert estimate.minutes == expected and estimate.unknown is False


@pytest.mark.parametrize("video", [None, 0])
@pytest.mark.parametrize("level, expected", [("beginner", 20.0), ("intermediate", 17.5),
                                             ("advanced", 16.0)])
def test_unknown_length_uses_10_video_minutes_and_is_flagged(video, level, expected):
    estimate = estimate_duration(video, level)
    assert estimate.minutes == expected and estimate.unknown is True


def test_unrecognised_level_falls_back_to_beginner_pace():
    assert estimate_duration(10, "expert").minutes == 20.0


def test_pace_factors_match_prd():
    assert PACE_FACTORS == {"beginner": 1.5, "intermediate": 1.25, "advanced": 1.1}
