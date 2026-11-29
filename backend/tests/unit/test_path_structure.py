"""Pure ordering/prerequisite rules. Cases mirror prerequisiteViolations and
removeBrokenPrerequisites in src/domain.js."""

from app.services.path_structure import Violation, move, prerequisite_violations, remove_violations


def test_move_to_front_middle_end_and_past_end():
    items = ["a", "b", "c", "d"]
    assert move(items, "d", 0) == ["d", "a", "b", "c"]
    assert move(items, "a", 2) == ["b", "c", "a", "d"]
    assert move(items, "b", None) == ["a", "c", "d", "b"]
    assert move(items, "b", 99) == ["a", "c", "d", "b"]
    assert items == ["a", "b", "c", "d"]   # input is not mutated


def test_no_violations_when_prerequisites_come_first():
    assert prerequisite_violations(["a", "b", "c"], {"c": ["a", "b"], "b": ["a"]}) == []


def test_prerequisite_after_lesson_is_a_violation():
    assert prerequisite_violations(["c", "a"], {"c": ["a"]}) == [Violation("c", "a")]


def test_missing_and_self_prerequisites_are_violations():
    violations = prerequisite_violations(["a", "b"], {"b": ["gone", "b"]})
    assert violations == [Violation("b", "gone"), Violation("b", "b")]


def test_remove_violations_drops_only_broken_links():
    prereqs = {"c": ["a", "b"], "b": ["a"]}
    fixed = remove_violations(prereqs, [Violation("c", "b")])
    assert fixed == {"c": ["a"], "b": ["a"]}
    assert prereqs == {"c": ["a", "b"], "b": ["a"]}   # input is not mutated
