"""F5 rules beyond the parity fixtures."""

from datetime import date, timedelta

import pytest

from app.models.enums import PlanHealth, PlanTaskStatus
from app.services.planner_service import (
    HEALTH_LABELS,
    PlanLesson,
    Task,
    at_risk_options,
    capacity,
    mark_missed,
    plan_health,
    schedule,
    validate_plan,
    week_of,
    week_summary,
)

MONDAY = date(2026, 11, 30)
WEEKDAYS_60 = {"mon": 60, "tue": 60, "wed": 60, "thu": 60, "fri": 60, "sat": 0, "sun": 0}


def lessons(n, minutes=30):
    return [PlanLesson(id=f"L{i}", title=f"L{i}", minutes=minutes, status="not-started",
                       prerequisites=(f"L{i - 1}",) if i > 1 else ()) for i in range(1, n + 1)]


def test_capacity_uses_weekday_names():
    assert MONDAY.weekday() == 0
    assert capacity(WEEKDAYS_60, MONDAY) == 60
    assert capacity(WEEKDAYS_60, MONDAY + timedelta(days=5)) == 0   # Saturday
    assert capacity({}, MONDAY) == 0


def test_prd_acceptance_weekdays_only_and_on_track():
    """10 lessons × 30 min, 60 min Mon–Fri, two-week deadline → weekdays only, On track."""
    result = schedule(lessons(10), [], [], WEEKDAYS_60, MONDAY, MONDAY + timedelta(days=13),
                      MONDAY)
    assert result.health == PlanHealth.ON_TRACK and result.shortfall == 0
    assert all(t.date.weekday() < 5 for t in result.tasks)
    per_day = {}
    for task in result.tasks:
        per_day[task.date] = per_day.get(task.date, 0) + task.minutes
    assert set(per_day.values()) == {60}                 # every day filled exactly to capacity
    assert result.finish_date == MONDAY + timedelta(days=4)


def test_prd_acceptance_reschedule_missed_monday_no_duplicates_or_losses():
    first = schedule(lessons(10), [], [], WEEKDAYS_60, MONDAY, MONDAY + timedelta(days=13),
                     MONDAY).tasks
    missed = mark_missed(first, MONDAY + timedelta(days=1))
    assert [t.status for t in missed[:2]] == ["missed", "missed"]
    again = schedule(lessons(10), [], missed, WEEKDAYS_60, MONDAY, MONDAY + timedelta(days=13),
                     MONDAY + timedelta(days=1))
    ids = [t.lesson_id for t in again.kept + again.tasks]
    assert sorted(ids) == sorted(f"L{i}" for i in range(1, 11))     # each lesson exactly once
    assert min(t.date for t in again.tasks) == MONDAY + timedelta(days=1)  # from today
    assert again.tasks[0].lesson_id == "L1"                          # missed work comes first


def test_long_session_is_alone_and_blocks_the_rest_of_its_day():
    result = schedule([PlanLesson("A", "A", 90, "not-started"), PlanLesson("B", "B", 10,
                                                                           "not-started")],
                      [], [], {"mon": 60, "tue": 60}, MONDAY, MONDAY + timedelta(days=7), MONDAY)
    long, short = result.tasks
    assert (long.long_session, long.date) == (True, MONDAY)
    assert (short.long_session, short.date) == (False, MONDAY + timedelta(days=1))


def test_long_session_waits_for_an_empty_day():
    result = schedule([PlanLesson("A", "A", 10, "not-started"),
                       PlanLesson("B", "B", 90, "not-started")],
                      [], [], {"mon": 60, "tue": 60}, MONDAY, MONDAY + timedelta(days=7), MONDAY)
    assert [t.date for t in result.tasks] == [MONDAY, MONDAY + timedelta(days=1)]


def test_mark_missed_only_touches_planned_past_tasks():
    tasks = [Task(MONDAY, "A", None, "A", 30, PlanTaskStatus.PLANNED),
             Task(MONDAY, "B", None, "B", 30, PlanTaskStatus.DONE),
             Task(MONDAY + timedelta(days=1), "C", None, "C", 30, PlanTaskStatus.PLANNED)]
    assert [t.status for t in mark_missed(tasks, MONDAY + timedelta(days=1))] == [
        "missed", "done", "planned"]


def test_week_of_and_week_summary_monday_to_sunday_without_skipped():
    wednesday = MONDAY + timedelta(days=2)
    assert week_of(wednesday)[0] == MONDAY and week_of(wednesday)[-1].weekday() == 6
    tasks = [Task(MONDAY, "A", None, "A", 30, "done"), Task(MONDAY, "B", None, "B", 20, "planned"),
             Task(MONDAY, "C", None, "C", 15, "skipped"),
             Task(MONDAY + timedelta(days=7), "D", None, "D", 99, "planned")]
    summary = week_summary(tasks, wednesday)
    assert (summary.start, summary.end) == (MONDAY, MONDAY + timedelta(days=6))
    assert (summary.planned_minutes, summary.done_minutes) == (50, 30)


def test_at_risk_options_give_numbers_for_all_three_choices():
    options = at_risk_options(shortfall=90, finish_date=MONDAY + timedelta(days=11),
                              availability=WEEKDAYS_60, start=MONDAY,
                              deadline=MONDAY + timedelta(days=8), today=MONDAY)
    # Mon 30 Nov – Tue 8 Dec has 7 weekdays → 90 extra minutes ÷ 7 days, rounded up
    assert options.extra_minutes_per_study_day == 13
    assert options.suggested_deadline == MONDAY + timedelta(days=11)
    assert options.minutes_to_skip == 90
    no_days = at_risk_options(30, MONDAY, {"sat": 60}, MONDAY, MONDAY + timedelta(days=1), MONDAY)
    assert no_days.extra_minutes_per_study_day is None


def test_plan_health_on_empty_plan_and_labels():
    health = plan_health([], MONDAY, MONDAY)
    assert (health.health, health.shortfall, health.finish_date) == (PlanHealth.ON_TRACK, 0,
                                                                     MONDAY)
    assert HEALTH_LABELS[PlanHealth.AT_RISK] == "At risk" and health.label == "On track"


@pytest.mark.parametrize("availability", [{**WEEKDAYS_60, "mon": -1}, {**WEEKDAYS_60, "mon": "x"}])
def test_validate_plan_rejects_bad_minutes(availability):
    assert validate_plan(MONDAY, MONDAY, availability).startswith("Daily availability")


def test_validate_plan_requires_both_dates():
    assert validate_plan(None, MONDAY, WEEKDAYS_60) == "Choose a start date and a deadline."


# ---------- FR-5.6 staleness ----------

def test_plan_staleness_reasons():
    from app.services.planner_service import plan_staleness

    lessons = [PlanLesson("A", "A", 30, "not-started"), PlanLesson("B", "B", 45, "not-started"),
               PlanLesson("C", "C", 20, "completed")]
    fresh = [Task(MONDAY, "A", None, "A", 30), Task(MONDAY, "B", None, "B", 45)]
    assert plan_staleness(lessons, fresh) == []                      # up to date
    assert plan_staleness(lessons, [fresh[0], Task(MONDAY, "B", None, "B", 30)]) == [
        "durations_changed"]                                         # e.g. new course level
    assert plan_staleness(lessons, [fresh[0]]) == ["new_lessons"]    # B has no task
    done_c = [*fresh, Task(MONDAY, "C", None, "C", 20)]
    assert plan_staleness(lessons, done_c) == ["lessons_finished"]   # open task, C completed
    kept = [*fresh, Task(MONDAY, "C", None, "C", 20, status="done")]
    assert plan_staleness(lessons, kept) == []                       # done work is fine
    revision = [*fresh, Task(MONDAY, "A", "topic", "Revise", 15)]
    assert plan_staleness(lessons, revision) == []                   # revisions don't count
