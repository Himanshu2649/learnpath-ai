"""Apply path ordering to loaded ORM objects (the database side of services/path_structure).

Positions are always renumbered 0, 1, 2, ... after a change, so there are never gaps or ties
and the stored order is exactly the order the user sees.
"""

import uuid

from app.core.errors import Conflict
from app.models import Course, LearningPathNode, Lesson
from app.services.path_structure import prerequisite_violations, remove_violations


def ordered_lessons(course: Course) -> list[Lesson]:
    """Path order = module order, then lesson order inside each module."""
    return [lesson for m in course.modules for lesson in m.lessons]


def renumber(course: Course) -> None:
    for i, module in enumerate(course.modules):
        module.position = i
        for j, lesson in enumerate(module.lessons):
            lesson.position = j
    for k, lesson in enumerate(ordered_lessons(course)):
        if lesson.path_node is None:
            lesson.path_node = LearningPathNode(course_id=course.id, prerequisite_lesson_ids=[])
        lesson.path_node.path_position = k


def prerequisites_of(lesson: Lesson) -> list[str]:
    return list(lesson.path_node.prerequisite_lesson_ids) if lesson.path_node else []


def enforce_prerequisite_order(course: Course, *, remove_broken: bool) -> None:
    """After a reorder or move: warn (409) or, if confirmed, remove the broken links."""
    lessons = ordered_lessons(course)
    order = [str(lesson.id) for lesson in lessons]
    prereqs = {str(lesson.id): prerequisites_of(lesson) for lesson in lessons}
    violations = prerequisite_violations(order, prereqs)
    if not violations:
        return
    if not remove_broken:
        titles = {str(lesson.id): lesson.title for lesson in lessons}
        raise Conflict(
            "This order puts a lesson before one of its prerequisites. Send the same request "
            "with remove_broken_prerequisites=true to keep it and remove those links.",
            code="prerequisite_order",
            details=[{"lesson_id": v.lesson_id, "lesson_title": titles.get(v.lesson_id),
                      "prerequisite_id": v.prerequisite_id,
                      "prerequisite_title": titles.get(v.prerequisite_id)} for v in violations],
        )
    fixed = remove_violations(prereqs, violations)
    for lesson in lessons:
        if lesson.path_node is not None:
            lesson.path_node.prerequisite_lesson_ids = fixed[str(lesson.id)]


def forget_lessons(course: Course, removed: set[uuid.UUID]) -> None:
    """Drop deleted lessons from everyone else's prerequisite lists."""
    gone = {str(i) for i in removed}
    for lesson in ordered_lessons(course):
        node = lesson.path_node
        if node and any(p in gone for p in node.prerequisite_lesson_ids):
            node.prerequisite_lesson_ids = [p for p in node.prerequisite_lesson_ids
                                            if p not in gone]
