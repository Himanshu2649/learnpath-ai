"""F4 topic accuracy and classification as pure functions. Mirrors `topicPerformance(attempts,
courseId)` in src/domain.js (the caller filters attempts to one course first).

FR-4.3: topic accuracy uses the learner's last 3 attempts that included the topic.
FR-4.4: Weak < 60 %, Needs review 60–79 %, Strong ≥ 80 %; fewer than 3 answered questions on a
topic → "Not enough data". Thresholds compare the *unrounded* accuracy, like the frontend.
"""

from collections.abc import Hashable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum

from app.services.rules import RULES, js_round_1

RECENT_ATTEMPTS = 3


class TopicStatus(StrEnum):
    WEAK = "weak"
    NEEDS_REVIEW = "needs-review"
    STRONG = "strong"
    NOT_ENOUGH_DATA = "not-enough-data"


LABELS = {  # the exact labels the frontend shows
    TopicStatus.WEAK: "Weak",
    TopicStatus.NEEDS_REVIEW: "Needs review",
    TopicStatus.STRONG: "Strong",
    TopicStatus.NOT_ENOUGH_DATA: "Not enough data",
}


@dataclass(frozen=True)
class AttemptTopics:
    completed_at: str   # ISO 8601 timestamp; sorted as text, like the frontend's localeCompare
    topics: Mapping[Hashable, Mapping[str, int]]   # {topic: {correct, total, answered}}


@dataclass(frozen=True)
class TopicPerformance:
    topic: Hashable
    correct: int
    total: int
    answered: int
    score: float          # accuracy %, one decimal
    status: TopicStatus

    @property
    def label(self) -> str:
        return LABELS[self.status]


def classify(accuracy: float, answered: int) -> TopicStatus:
    if answered < RULES["minimum_topic_answers"]:
        return TopicStatus.NOT_ENOUGH_DATA
    if accuracy < RULES["weak"]:
        return TopicStatus.WEAK
    if accuracy < RULES["strong"]:
        return TopicStatus.NEEDS_REVIEW
    return TopicStatus.STRONG


def topic_performance(attempts: Sequence[AttemptTopics]) -> list[TopicPerformance]:
    # Newest first. sorted() is stable, so equal timestamps keep their original order,
    # exactly like the frontend's Array.sort with localeCompare.
    newest_first = sorted(attempts, key=lambda a: a.completed_at, reverse=True)
    names = list(dict.fromkeys(topic for a in newest_first for topic in a.topics))

    results = []
    for topic in names:
        recent = [a for a in newest_first if topic in a.topics][:RECENT_ATTEMPTS]
        correct = sum(a.topics[topic]["correct"] for a in recent)
        total = sum(a.topics[topic]["total"] for a in recent)
        answered = sum(a.topics[topic].get("answered", a.topics[topic]["total"]) for a in recent)
        accuracy = correct / total * 100 if total else 0.0
        results.append(TopicPerformance(topic=topic, correct=correct, total=total,
                                        answered=answered, score=js_round_1(accuracy),
                                        status=classify(accuracy, answered)))
    return results
