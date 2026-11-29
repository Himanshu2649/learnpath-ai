"""F4 generation rules: adaptive selection parity, difficulty, AI question rules, banks."""

import json
from pathlib import Path

import pytest

from app.services.quiz_generator import (
    PastAttempt,
    QuizLesson,
    bank_for,
    next_difficulty,
    parse_ai_questions,
    select_questions,
)

FIXTURES = json.loads((Path(__file__).parents[1] / "fixtures" / "parity.json").read_text())


@pytest.mark.parametrize("case", FIXTURES["selectCases"],
                         ids=[c["name"] for c in FIXTURES["selectCases"]])
def test_select_questions_matches_frontend(case):
    lessons = [QuizLesson(id=x["id"], module_id=m["id"], topics=tuple(x["topicIds"]),
                          status=x["status"], completed_at=x.get("completedAt") or "")
               for m in case["course"]["modules"] for x in m["lessons"]]
    attempts = [PastAttempt(completed_at=a["completedAt"], score=a["score"],
                            difficulty=a["difficulty"], topics=a["topics"])
                for a in case["attempts"]]
    scope = case["scope"]
    picked = select_questions(bank_for("javascript"), lessons, attempts,
                              topic=scope.get("topic"), lesson_id=scope.get("lessonId"),
                              module_id=scope.get("moduleId"), count=case["count"])
    assert [{"id": q.id, "difficulty": q.difficulty, "sourceLessonId": q.source_lesson_id}
            for q in picked] == case["result"]


@pytest.mark.parametrize("history, expected", [
    ([], 1),
    ([("2026-11-28", 80, 1)], 2), ([("2026-11-28", 95, 3)], 3),      # ≥ 80 → harder (max 3)
    ([("2026-11-28", 49, 2)], 1), ([("2026-11-28", 10, 1)], 1),      # < 50 → easier (min 1)
    ([("2026-11-28", 60, 2)], 2),
    ([("2026-11-27", 90, 1), ("2026-11-28", 40, 2)], 1),              # the latest attempt counts
])
def test_next_difficulty(history, expected):
    attempts = [PastAttempt(day, score, difficulty, {}) for day, score, difficulty in history]
    assert next_difficulty(attempts) == expected


def test_banks_match_the_frontend_and_unknown_subject_uses_general():
    assert [len(bank_for(k)) for k in ("javascript", "design", "python", "general")] == [
        22, 12, 12, 4]
    assert bank_for("cooking") == bank_for("general")
    assert {q.type for q in bank_for("javascript")} == {"mcq", "true-false"}


def question(**extra):
    return {"type": "mcq", "prompt": "Which keyword?", "options": ["let", "var", "const", "def"],
            "answer": 0, "explanation": "let.", "topic": "variables", "difficulty": 2, **extra}


def test_valid_ai_questions_are_parsed_and_tagged():
    parsed = parse_ai_questions({"questions": [question(), question(
        type="true-false", prompt="Is it?", options=["true", "FALSE"], answer=1)]},
        ["Variables"], 2)
    assert [q.topic for q in parsed] == ["Variables", "Variables"]
    assert parsed[1].options == ("True", "False")     # normalized


@pytest.mark.parametrize("questions, count, problem", [
    ([question(options=["a", "b", "c"])], 1, "4 distinct options"),
    ([question(options=["a", "A", "b", "c"])], 1, "4 distinct options"),
    ([question(type="true-false", options=["Yes", "No"])], 1, "True, False"),
    ([question(type="true-false", options=["True", "False"], answer=2)], 1, "out of range"),
    ([question()], 2, "asked for 2 questions, got 1"),
    ([question(), question()], 2, "duplicate questions"),
])
def test_ai_question_rule_violations(questions, count, problem):
    with pytest.raises(ValueError, match=problem):
        parse_ai_questions({"questions": questions}, ["Variables"], count)


def test_scope_material_prefers_notes_skips_empty_and_caps_size():
    from app.services.quiz_generator import MAX_SCOPE_LESSONS, scope_material

    notes = {"summary": "s", "takeaways": ["t"], "key_concepts": []}
    material = scope_material([("A", notes, "transcript A"), ("B", None, None),
                               ("C", None, "transcript C")], max_chars=10_000)
    assert material == [{"lesson_title": "A", "notes": notes},
                        {"lesson_title": "C", "transcript_excerpt": "transcript C"}]
    assert scope_material([("A", None, None)], 10_000) == []
    big = scope_material([(f"L{i}", None, "x" * 3000) for i in range(5)], max_chars=7000)
    assert sum(len(str(m)) for m in big) <= 7000 and len(big) == 3     # last one trimmed
    many = scope_material([(f"L{i}", notes, None) for i in range(20)], 100_000)
    assert len(many) == MAX_SCOPE_LESSONS
