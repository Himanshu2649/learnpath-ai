"""F4 rules beyond the parity fixtures: short answers, untagged questions, review items, and
the exact classification thresholds."""

import pytest

from app.services.scoring_service import Question, normalize_answer, score_quiz
from app.services.topic_performance import (
    LABELS,
    AttemptTopics,
    TopicStatus,
    classify,
    topic_performance,
)


@pytest.mark.parametrize("accuracy, answered, status", [
    (100, 2, TopicStatus.NOT_ENOUGH_DATA),   # FR-4.4: fewer than 3 answered
    (0, 3, TopicStatus.WEAK),
    (59.99, 3, TopicStatus.WEAK),
    (60, 3, TopicStatus.NEEDS_REVIEW),        # 60–79 %
    (79.99, 10, TopicStatus.NEEDS_REVIEW),
    (80, 3, TopicStatus.STRONG),              # ≥ 80 %
    (100, 3, TopicStatus.STRONG),
])
def test_classification_thresholds(accuracy, answered, status):
    assert classify(accuracy, answered) == status


def test_labels_match_frontend_text():
    assert list(LABELS.values()) == ["Weak", "Needs review", "Strong", "Not enough data"]


def test_short_answers_ignore_case_and_spacing():
    assert normalize_answer("  Lexical   SCOPE ") == "lexical scope"
    questions = [Question("q1", "t", "lexical scope"), Question("q2", "t", "2")]
    result = score_quiz(questions, {"q1": "Lexical  Scope", "q2": "1"})
    assert (result.correct, result.score) == (1, 50)
    assert [(r.question_id, r.selected, r.is_correct) for r in result.review] == [
        ("q1", "Lexical  Scope", True), ("q2", "1", False)]


def test_untagged_questions_count_in_score_but_not_in_topics():
    result = score_quiz([Question("q1", None, "0"), Question("q2", "Arrays", "1")],
                        {"q1": "0", "q2": None})
    assert (result.score, result.correct, result.total) == (50, 1, 2)
    assert list(result.topics) == ["Arrays"]
    assert vars(result.topics["Arrays"]) == {"correct": 0, "total": 1, "answered": 0}


def test_prd_acceptance_weak_topic_one_of_four():
    """F4 acceptance: a topic answered correctly 1 of 4 times across recent attempts is Weak."""
    attempts = [AttemptTopics("2026-11-28T10:00:00Z", {"DOM": {"correct": 1, "total": 2,
                                                                "answered": 2}}),
                AttemptTopics("2026-11-29T10:00:00Z", {"DOM": {"correct": 0, "total": 2,
                                                                "answered": 2}})]
    [dom] = topic_performance(attempts)
    assert (dom.score, dom.status, dom.label) == (25.0, TopicStatus.WEAK, "Weak")


def test_topics_listed_newest_attempt_first_and_empty_input():
    attempts = [AttemptTopics("2026-11-01T00:00:00Z", {"Old": {"correct": 1, "total": 1}}),
                AttemptTopics("2026-11-02T00:00:00Z", {"New": {"correct": 1, "total": 1}})]
    assert [t.topic for t in topic_performance(attempts)] == ["New", "Old"]
    assert topic_performance([]) == []
