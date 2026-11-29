"""F4 quiz scoring as a pure function. Mirrors `scoreQuiz(bank, answers)` in src/domain.js.

FR-4.2: score = correct ÷ total. FR-4.9: unanswered questions count as incorrect.
Per-topic results record answered questions separately, because FR-4.4's "at least 3 answered
questions" threshold counts answered questions, while accuracy counts all of them.
"""

from collections.abc import Hashable, Mapping, Sequence
from dataclasses import dataclass, field

from app.services.rules import js_round


@dataclass(frozen=True)
class Question:
    id: Hashable
    topic: Hashable | None   # topic key (a topic ID in the backend, a name in the frontend)
    answer: str              # correct answer, as text: "2" for option index 2, or a word


@dataclass
class TopicTally:
    correct: int = 0
    total: int = 0
    answered: int = 0


@dataclass(frozen=True)
class ReviewItem:
    question_id: Hashable
    selected: str | None
    is_correct: bool


@dataclass(frozen=True)
class QuizScore:
    score: int                       # percent, JS-rounded
    correct: int
    total: int
    topics: dict[Hashable, TopicTally] = field(default_factory=dict)
    review: list[ReviewItem] = field(default_factory=list)


def normalize_answer(value: str) -> str:
    """Option indexes compare as-is; short answers ignore case and surrounding spaces."""
    return " ".join(value.split()).casefold()


def score_quiz(questions: Sequence[Question], answers: Mapping[Hashable, str | None]) -> QuizScore:
    correct = 0
    topics: dict[Hashable, TopicTally] = {}
    review = []
    for question in questions:
        selected = answers.get(question.id)
        is_correct = selected is not None and (
            normalize_answer(selected) == normalize_answer(question.answer))
        correct += is_correct
        if question.topic is not None:
            tally = topics.setdefault(question.topic, TopicTally())
            tally.total += 1
            tally.answered += selected is not None
            tally.correct += is_correct
        review.append(ReviewItem(question.id, selected, is_correct))
    total = len(questions)
    score = js_round(correct / total * 100) if total else 0
    return QuizScore(score=score, correct=correct, total=total, topics=topics, review=review)
