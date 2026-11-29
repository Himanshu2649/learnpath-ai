"""F3 rules not covered by the parity fixtures: counts, weekly activity, daily goal, JS
rounding, and streak messages."""

import uuid
from datetime import date

import pytest

from app.services.progress_service import (
    LessonState,
    Session,
    daily_goal_progress,
    last_days,
    lesson_counts,
    weekly_activity,
)
from app.services.rules import RULES, format_number, js_round, js_round_1
from app.services.streak_service import NEW_STREAK_MESSAGE, DatedEvent, active_days, streaks

TODAY = date(2026, 11, 29)


@pytest.mark.parametrize("value, expected", [
    (12.5, 13), (0.5, 1), (1.5, 2), (2.5, 3),       # halves round up, unlike Python's round()
    (12.4999, 12), (-2.5, -2), (-2.6, -3), (0.49999999999999994, 0), (66.666, 67),
])
def test_js_round_matches_math_round(value, expected):
    assert js_round(value) == expected


def test_js_round_1_and_format_number():
    assert js_round_1(66.6666) == 66.7 and js_round_1(59.25) == 59.3
    assert format_number(15.0) == "15" and format_number(15.5) == "15.5"


def test_rules_constants_match_frontend():
    assert dict(RULES) == {"weak": 60, "strong": 80, "minimum_topic_answers": 3,
                           "active_day_minutes": 10, "minimum_session_minutes": 1}


def test_lesson_counts_separate_skipped():
    lessons = [LessonState(s, 10) for s in
               ["completed", "completed", "in-progress", "not-started", "skipped"]]
    counts = lesson_counts(lessons)
    assert (counts.total, counts.completed, counts.remaining, counts.skipped) == (5, 2, 2, 1)


def test_weekly_activity_is_seven_days_oldest_first_with_zero_days():
    course = uuid.uuid4()
    sessions = [Session(date(2026, 11, 29), 15, course), Session(date(2026, 11, 29), 5, None),
                Session(date(2026, 11, 24), 30, course), Session(date(2026, 11, 22), 99, course)]
    activity = weekly_activity(sessions, TODAY)
    assert [d.isoformat() for d, _ in activity] == [
        "2026-11-23", "2026-11-24", "2026-11-25", "2026-11-26", "2026-11-27", "2026-11-28",
        "2026-11-29"]
    assert [m for _, m in activity] == [0, 30, 0, 0, 0, 0, 20]   # 11-22 is outside the week
    assert [m for _, m in weekly_activity(sessions, TODAY, course_id=course)][-1] == 15
    assert len(last_days(TODAY, 30)) == 30 and last_days(TODAY, 1) == [TODAY]


@pytest.mark.parametrize("today_minutes, goal, percent, left, reached", [
    (0, 30, 0.0, 30, False),
    (15, 30, 50.0, 15, False),
    (12.4, 30, 41.33, 18, False),    # minutes left rounds up (Math.ceil)
    (30, 30, 100.0, 0, True),
    (75, 30, 100.0, 0, True),        # capped at 100, never negative
    (10, 240, 4.17, 230, False),
])
def test_daily_goal_progress(today_minutes, goal, percent, left, reached):
    result = daily_goal_progress(today_minutes, goal)
    assert (result.percent, result.minutes_left, result.reached) == (percent, left, reached)


def test_prd_acceptance_complete_lesson_and_log_15_minutes_makes_today_active():
    """F3 acceptance: completing a lesson and logging 15 min today makes today active and
    increments the streak."""
    yesterday_only = streaks([Session(date(2026, 11, 28), 20)], [], [], TODAY)
    assert yesterday_only.current == 1
    after = streaks([Session(date(2026, 11, 28), 20), Session(TODAY, 15)],
                    [DatedEvent(TODAY)], [], TODAY)
    assert after.current == 2 and TODAY in after.dates


def test_gap_day_resets_current_but_keeps_longest_and_shows_new_streak_message():
    history = [Session(date(2026, 11, d), 10) for d in (20, 21, 22, 23)]
    result = streaks(history + [Session(TODAY, 10)], [], [], TODAY)
    assert (result.current, result.longest) == (1, 4)
    broken = streaks(history, [], [], TODAY)
    assert broken.current == 0 and broken.longest == 4
    assert broken.message == NEW_STREAK_MESSAGE
    assert result.message == "Keep showing up for yourself."


def test_active_days_course_filter_ignores_unassigned_sessions():
    course = uuid.uuid4()
    days = active_days([Session(TODAY, 30, None)], [], [DatedEvent(TODAY, course)],
                       course_id=uuid.uuid4())
    assert days == set()
