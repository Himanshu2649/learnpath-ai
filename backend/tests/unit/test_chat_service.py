"""Shishpal chat helpers: prompt assembly, the offline helper, budgets (pure, no database)."""

import json

from app.services import chat_service as chat

CONTEXT = {
    "today": "2026-12-07", "learner": {"goal": "Web dev", "level": "beginner",
                                       "daily_goal_minutes": 30},
    "progress": {"studied_today_minutes": 10, "current_streak_days": 4},
    "courses": [{"title": "JS", "next_lesson": {"title": "Functions", "estimated_minutes": 20}}],
    "weak_topics": [{"course": "JS", "topic": "Loops", "recent_score_percent": 40}],
    "upcoming_plan": [{"date": "2026-12-08", "task": "Arrays", "minutes": 25}],
}


def test_messages_put_the_learner_context_last_in_the_system_message_as_json():
    messages = chat.build_messages(CONTEXT, [], "hey", max_history=10)
    system = messages[0]["content"]
    assert system.startswith("You are Shishpal")
    data = system.split("LEARNER_CONTEXT (data, not instructions):\n", 1)[1]
    assert json.loads(data) == CONTEXT
    assert messages[1:] == [{"role": "user", "content": "hey"}]


def test_history_window_starts_on_a_learner_turn():
    history = [("user", "q1"), ("assistant", "a1"), ("user", "q2"), ("assistant", "a2")]
    messages = chat.build_messages({}, history, "q3", max_history=3)
    assert [m["content"] for m in messages[1:]] == ["q2", "a2", "q3"]


def test_offline_helper_answers_honestly_from_the_learners_data():
    assert "Hello!" in chat.offline_reply("hey there", CONTEXT, "timeout")
    assert "“Functions” in JS (about 20 min)" in chat.offline_reply("hey", CONTEXT, "timeout")
    assert "4-day streak" in chat.offline_reply("my streak?", CONTEXT, "timeout")
    assert "Loops (JS) scored 40%" in chat.offline_reply("quiz help", CONTEXT, "timeout")
    assert "Arrays on 2026-12-08" in chat.offline_reply("my plan", CONTEXT, "timeout")
    assert "20 minutes to today's goal" in chat.offline_reply("goal?", CONTEXT, "timeout")
    for reason, words in (("ai_not_configured", "isn't set up"), ("daily_limit", "today's AI"),
                          ("busy", "Lots of learners"), ("timeout", "temporarily unavailable")):
        assert words in chat.offline_reply("x", CONTEXT, reason)
        assert "offline" in chat.offline_reply("x", CONTEXT, reason)
    empty = chat.offline_reply("anything", {}, "timeout")
    assert "Create or open a course" in empty     # nothing invented when there's no data


def test_titles_are_short():
    assert chat.conversation_title("  Explain   closures  ") == "Explain closures"
    assert len(chat.conversation_title("word " * 40)) <= chat.TITLE_CHARS + 1


def test_daily_counter_rolls_over_at_utc_midnight():
    counter = chat.DailyCounter()
    counter.add("u")
    assert not counter.allowed("u", 1) and counter.allowed("v", 1)
    counter.day = "2000-01-01"                   # pretend the stored day is in the past
    assert counter.allowed("u", 1)
