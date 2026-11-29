"""F4 quiz generation: the sample question banks, adaptive selection (mirrors `selectQuestions`
in src/domain.js) and the rules for AI-written questions. Pure functions.

FR-4.1 lesson / module / topic quizzes; FR-4.6 adaptive selection: about 50 % weak or
needs-review topics, 30 % recent lessons, 20 % mixed review; raise difficulty after an attempt
≥ 80 %, lower it after one < 50 %.
"""

import json
from collections.abc import Hashable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from app.models.enums import QuestionType
from app.services.notes_generator import clean_text, match_topic
from app.services.rules import js_round
from app.services.topic_performance import AttemptTopics, TopicStatus, topic_performance

BANKS = json.loads((Path(__file__).parents[1] / "data" / "question_banks.json").read_text())
FRONTEND_TYPES = {"MCQ": QuestionType.MCQ, "True / False": QuestionType.TRUE_FALSE}
TRUE_FALSE = ["True", "False"]


@dataclass(frozen=True)
class BankQuestion:
    id: str
    topic: str
    prompt: str
    options: tuple[str, ...]
    answer: int
    explanation: str
    type: str
    difficulty: int | None = None
    source_lesson_id: Hashable | None = None


@dataclass(frozen=True)
class QuizLesson:
    id: Hashable
    module_id: Hashable
    topics: tuple[str, ...]
    status: str = "not-started"
    completed_at: str = ""          # sortable timestamp text ("" if not completed)


@dataclass(frozen=True)
class PastAttempt:
    completed_at: str
    score: int
    difficulty: int
    topics: dict                    # {topic name: {correct, total, answered}}


def bank_for(subject: str) -> list[BankQuestion]:
    """banks[subjectKey(course)] from the frontend."""
    return [BankQuestion(id=q["id"], topic=q["topic"], prompt=q["prompt"],
                         options=tuple(q["options"]), answer=q["answer"],
                         explanation=q["explanation"], type=FRONTEND_TYPES[q["type"]],
                         difficulty=q.get("difficulty"))
            for q in BANKS.get(subject, BANKS["general"])]


def next_difficulty(attempts: Sequence[PastAttempt]) -> int:
    """FR-4.6: start at 1; ≥ 80 % → one harder, < 50 % → one easier (between 1 and 3)."""
    if not attempts:
        return 1
    previous = max(attempts, key=lambda a: a.completed_at)
    current = previous.difficulty or 1
    if previous.score >= 80:
        return min(3, current + 1)
    if previous.score < 50:
        return max(1, current - 1)
    return current


def select_questions(bank: Sequence[BankQuestion], lessons: Sequence[QuizLesson],
                     attempts: Sequence[PastAttempt], *, topic: str | None = None,
                     lesson_id: Hashable | None = None, module_id: Hashable | None = None,
                     count: int = 10) -> list[BankQuestion]:
    """Mirror of selectQuestions(bank, course, attempts, scope, count). `lessons` are in path
    order; `attempts` are this learner's attempts in the course."""
    def source(q: BankQuestion):
        return next((lesson.id for lesson in lessons if q.topic in lesson.topics), None)

    pool = [replace(q, difficulty=q.difficulty or (i % 3) + 1, source_lesson_id=source(q))
            for i, q in enumerate(bank)]
    if topic is not None:                                   # FR-4.5 topic practice
        return [q for q in pool if q.topic == topic][:count]
    if lesson_id is not None or module_id is not None:      # FR-4.1 lesson / module
        chosen = [x for x in lessons if (x.id == lesson_id if lesson_id is not None
                                         else x.module_id == module_id)]
        topics = {t for x in chosen for t in x.topics}
        return [q for q in pool if q.topic in topics][:count]

    target = next_difficulty(attempts)
    pool.sort(key=lambda q: abs(q.difficulty - target))    # stable, like Array.sort
    weak = {t.topic for t in topic_performance(
        [AttemptTopics(a.completed_at, a.topics) for a in attempts])
        if t.status in (TopicStatus.WEAK, TopicStatus.NEEDS_REVIEW)}
    recent_lessons = sorted((x for x in lessons if x.status == "completed"),
                            key=lambda x: x.completed_at, reverse=True)[:3]
    recent = {t for x in recent_lessons for t in x.topics}

    selected: list[BankQuestion] = []

    def take(predicate, n: int) -> None:
        picked = {q.id for q in selected}
        selected.extend([q for q in pool if q.id not in picked and predicate(q)][:max(n, 0)])

    size = min(count, len(pool))
    take(lambda q: q.topic in weak, js_round(size * 0.5))     # ~50 % weak / needs review
    take(lambda q: q.topic in recent, js_round(size * 0.3))   # ~30 % recent lessons
    take(lambda q: True, size - len(selected))                # the rest: mixed review
    return selected


@dataclass(frozen=True)
class GeneratedQuestion:
    type: str
    prompt: str
    options: tuple[str, ...]
    answer: int
    explanation: str
    topic: str | None
    difficulty: int


def parse_ai_questions(data: dict, lesson_topics: Sequence[str],
                       count: int) -> list[GeneratedQuestion]:
    """Schema-valid AI output → questions, or ValueError naming the broken rules."""
    questions, problems = [], []
    for i, raw in enumerate(data["questions"]):
        options = tuple(clean_text(o) for o in raw["options"])
        if raw["type"] == "mcq":
            if len(options) != 4 or len({o.casefold() for o in options}) != 4:
                problems.append(f"question {i + 1}: mcq needs 4 distinct options")
        elif [o.casefold() for o in options] != ["true", "false"]:
            problems.append(f"question {i + 1}: true-false options must be True, False")
        else:
            options = tuple(TRUE_FALSE)
        if raw["answer"] >= len(options):
            problems.append(f"question {i + 1}: answer index out of range")
        questions.append(GeneratedQuestion(
            type=raw["type"], prompt=clean_text(raw["prompt"]), options=options,
            answer=raw["answer"], explanation=clean_text(raw["explanation"]),
            topic=match_topic(raw["topic"], lesson_topics), difficulty=raw["difficulty"]))
    if len(questions) != count:
        problems.append(f"asked for {count} questions, got {len(questions)}")
    if len({q.prompt.casefold() for q in questions}) != len(questions):
        problems.append("duplicate questions")
    if problems:
        raise ValueError("; ".join(problems))
    return questions


MAX_SCOPE_LESSONS = 8


def scope_material(lessons: Sequence[tuple[str, dict | None, str | None]],
                   max_chars: int) -> list[dict]:
    """FR-4.1 module/topic quizzes "from transcripts and notes": per lesson, its title and your
    notes (summary, concepts, takeaways) or, without notes, its transcript excerpt. Lessons with
    neither are left out; the whole bundle is capped at `max_chars` so a big module can't blow
    the AI request size. Returns [] when there's nothing to base questions on."""
    material, used = [], 0
    for title, notes, transcript in lessons[:MAX_SCOPE_LESSONS]:
        if notes:
            item = {"lesson_title": title, "notes": notes}
        elif transcript:
            item = {"lesson_title": title, "transcript_excerpt": transcript}
        else:
            continue
        size = len(str(item))
        if used + size > max_chars:
            if "transcript_excerpt" in item and max_chars - used > 500:
                item["transcript_excerpt"] = transcript[:max_chars - used - 200]
                material.append(item)
            break
        material.append(item)
        used += size
    return material
