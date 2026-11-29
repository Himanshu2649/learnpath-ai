"""F1 generator rules beyond the parity fixtures."""

from datetime import date

import pytest

from app.services.path_generator import (
    SAMPLE_PATHS,
    OldLesson,
    OldModule,
    generate_path,
    suggested_pace,
)
from app.services.path_structure import prerequisite_violations, wire_prerequisites

KEYS = list(SAMPLE_PATHS["subjects"])


def test_wire_prerequisites_chains_the_path():
    assert wire_prerequisites(["a", "b", "c"]) == {"a": [], "b": ["a"], "c": ["b"]}
    assert wire_prerequisites([]) == {}


@pytest.mark.parametrize("key", KEYS)
@pytest.mark.parametrize("level", ["beginner", "intermediate", "advanced"])
def test_every_template_meets_fr_1_2_and_fr_1_4(key, level):
    modules = generate_path(key, level)
    assert modules
    assert all(2 <= len(m.lessons) <= 8 for m in modules)          # FR-1.2: 2–8 per module
    order = [x.id for m in modules for x in m.lessons]
    prereqs = {x.id: x.prerequisites for m in modules for x in m.lessons}
    assert prerequisite_violations(order, prereqs) == []          # FR-1.4, prerequisites first
    assert all(x.minutes > 0 and not x.duration_unknown for m in modules for x in m.lessons)


def test_resources_override_template_videos():
    modules = generate_path("general", "beginner", resources=["https://youtu.be/one", ""])
    videos = [x.video_url for m in modules for x in m.lessons]
    assert videos[0] == "https://youtu.be/one" and videos[1] is None


def test_known_topics_need_every_lesson_topic():
    modules = generate_path("design", "beginner", known_topics=["hierarchy"])
    assert not any(x.suggested_skip for m in modules for x in m.lessons)  # Accessibility unknown
    modules = generate_path("design", "beginner", known_topics=["Hierarchy", " accessibility "])
    assert [x.suggested_skip for x in modules[0].lessons] == [True, True, True]
    assert not any(x.suggested_skip for x in modules[1].lessons)


def test_shared_video_is_claimed_once():
    """Two old lessons on the same video: each can be matched by only one new lesson."""
    video = SAMPLE_PATHS["subjects"]["javascript"]["video"] + "&t=0s"
    old = [OldModule("M0", "Old", False, (OldLesson("a", "A", video, False),
                                          OldLesson("b", "B", video, False)))]
    modules = generate_path("javascript", "beginner", old_modules=old)
    ids = [x.id for m in modules for x in m.lessons]
    assert ids.count("a") == 1 and "b" not in ids


@pytest.mark.parametrize("remaining, weekly, weeks", [(0, 300, 1), (300, 300, 1), (301, 300, 2),
                                                      (900, 120, 8)])
def test_suggested_pace(remaining, weekly, weeks):
    pace = suggested_pace(remaining, weekly, date(2026, 11, 30))
    assert pace.weeks == weeks
    assert (pace.estimated_finish_date - date(2026, 11, 30)).days == 7 * weeks


def test_suggested_pace_without_weekly_time():
    pace = suggested_pace(300, 0, date(2026, 11, 30))
    assert (pace.weeks, pace.estimated_finish_date) == (None, None)


def test_template_topic_order_restores_the_frontends_topic_order():
    from app.services.path_generator import template_topic_order

    # design module 0 lists ["Hierarchy", "Accessibility"]; stored order is lost (sorted)
    assert template_topic_order(None, "design", 0, ["Accessibility", "Hierarchy"]) == [
        "Hierarchy", "Accessibility"]
    # python module 1 lists ["Functions", "Types"]
    assert template_topic_order(None, "python", 1, ["Types", "Functions"]) == [
        "Functions", "Types"]
    # hand-tagged lesson that doesn't match its module, or a module past the template
    assert template_topic_order(None, "design", 0, ["Zeta", "Alpha"]) == ["Alpha", "Zeta"]
    assert template_topic_order(None, "design", 9, ["B", "A"]) == ["A", "B"]
    custom = {"modules": [{"topics": ["Setup", "Strings"]}]}
    assert template_topic_order(custom, "general", 0, ["strings", "setup"]) == ["setup",
                                                                                 "strings"]
