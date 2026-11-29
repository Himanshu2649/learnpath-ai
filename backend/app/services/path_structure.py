"""Pure ordering and prerequisite rules for a learning path (FR-1.4, FR-1.7, F1 rules).

PRD rule: "A lesson cannot be placed before one of its prerequisites. Reordering that breaks
this shows a warning and lets the user either keep the order (the prerequisite link is removed)
or undo." These functions find and fix such breaks; the API decides when to warn.
They match `prerequisiteViolations` / `removeBrokenPrerequisites` in src/domain.js.
"""

from collections.abc import Hashable, Sequence
from dataclasses import dataclass
from typing import TypeVar

T = TypeVar("T")
K = TypeVar("K", bound=Hashable)


def move(items: Sequence[T], item: T, index: int | None) -> list[T]:
    """Return a new list with `item` moved to `index` (None or past the end → last)."""
    result = [x for x in items if x is not item]
    position = len(result) if index is None else min(index, len(result))
    result.insert(position, item)
    return result


@dataclass(frozen=True)
class Violation:
    lesson_id: Hashable
    prerequisite_id: Hashable


def prerequisite_violations(order: Sequence[K],
                            prerequisites: dict[K, Sequence[K]]) -> list[Violation]:
    """Every (lesson, prerequisite) pair where the prerequisite is missing from the path or
    is not strictly earlier than the lesson."""
    position = {lesson_id: i for i, lesson_id in enumerate(order)}
    return [
        Violation(lesson_id, prereq)
        for i, lesson_id in enumerate(order)
        for prereq in prerequisites.get(lesson_id, ())
        if prereq not in position or position[prereq] >= i
    ]


def remove_violations(prerequisites: dict[K, Sequence[K]],
                      violations: Sequence[Violation]) -> dict[K, list[K]]:
    """Keep the new order: drop exactly the broken links, keep every other link."""
    broken = {(v.lesson_id, v.prerequisite_id) for v in violations}
    return {lesson_id: [p for p in prereqs if (lesson_id, p) not in broken]
            for lesson_id, prereqs in prerequisites.items()}


def wire_prerequisites(order: Sequence[K]) -> dict[K, list[K]]:
    """Chain a path: each lesson's prerequisite is the lesson before it.
    Mirrors `wirePrerequisites` in src/domain.js (the generator's default linking, FR-1.4)."""
    return {lesson_id: ([order[i - 1]] if i else []) for i, lesson_id in enumerate(order)}
