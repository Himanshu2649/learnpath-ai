"""F1 learning path rules: the duration estimate (FR-1.3) and the rule-based sample path
generator (FR-1.2, FR-1.4, FR-1.5, FR-1.8, FR-1.9). No network calls, no AI.

Everything in services/ is a *pure function*: plain values in, plain values out, no database,
no HTTP, no clock. That's why the PRD rules live here and not in the routes:
- each rule can be tested with one line (`estimate_duration(12, "beginner") == ...`),
- the same rule is reused by every route that needs it (create, edit, change of course level),
- it's easy to compare line by line with the JavaScript version in the frontend.
"""

import json
import math
import re
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from app.services.notes_generator import clean_text
from app.services.path_structure import wire_prerequisites

# FR-1.3 / F1 business rules
PACE_FACTORS = {"beginner": 1.5, "intermediate": 1.25, "advanced": 1.1}
PRACTICE_MINUTES = 5
UNKNOWN_VIDEO_MINUTES = 10


@dataclass(frozen=True)
class DurationEstimate:
    minutes: float
    unknown: bool  # True when the video length wasn't known (PRD: "mark the estimate as unknown")


def estimate_duration(video_minutes: float | None, level: str,
                      has_practice: bool = True) -> DurationEstimate:
    """durationMinutes = videoMinutes × paceFactor + practiceMinutes.

    Matches the frontend's `estimate()` in src/domain.js:
    - unknown length → 10 video minutes, so the estimate is 10 × paceFactor (+5 with practice).
      Like the frontend's `Number(v) || 10`, a length of 0 also counts as unknown.
    - an unrecognised level falls back to the beginner factor (1.5).
    Rounded to 2 decimals to drop float noise (e.g. 15 × 1.1 = 16.500000000000004).
    """
    unknown = not video_minutes
    video = UNKNOWN_VIDEO_MINUTES if unknown else float(video_minutes)
    pace = PACE_FACTORS.get(level, PACE_FACTORS["beginner"])
    practice = PRACTICE_MINUTES if has_practice else 0
    return DurationEstimate(minutes=round(video * pace + practice, 2), unknown=unknown)


# ---------------------------------------------------------------------------------------------
# Rule-based sample path generator. Mirrors subjectKey / recommendedPrerequisites /
# generatePath in src/domain.js; the templates are in app/data/sample_paths.json.
# ---------------------------------------------------------------------------------------------

SAMPLE_PATHS = json.loads((Path(__file__).parents[1] / "data" / "sample_paths.json").read_text())


def subject_key(subject: str, title: str) -> str:
    """Pick a template from the course subject and title (frontend subjectKey())."""
    text = f"{subject} {title}".lower()
    for key in SAMPLE_PATHS["order"]:
        if re.search(SAMPLE_PATHS["subjects"][key]["match"], text):
            return key
    return "general"


def recommended_prerequisites(key: str) -> list[str]:
    """Course-level prerequisites for the template (FR-1.4)."""
    return list(SAMPLE_PATHS["subjects"][key]["prerequisites"])


@dataclass(frozen=True)
class OldLesson:
    """A lesson already in the course, as the generator needs to see it."""

    id: str
    title: str
    video_url: str | None
    locked: bool
    prerequisites: tuple[str, ...] = ()


@dataclass(frozen=True)
class OldModule:
    id: str
    title: str
    locked: bool
    lessons: tuple[OldLesson, ...] = ()


@dataclass
class PathLesson:
    id: str
    kept: bool                  # a locked lesson, kept exactly as it was (FR-1.8)
    title: str
    video_url: str | None
    keep_status: bool           # FR-1.9: same video URL as before → completion is kept
    prerequisites: list[str] = field(default_factory=list)
    # The fields below are only meaningful for generated (not kept) lessons.
    video_minutes: float | None = None
    minutes: float = 0.0
    duration_unknown: bool = False
    topics: list[str] = field(default_factory=list)
    objectives: list[str] = field(default_factory=list)
    suggested_skip: bool = False   # FR-1.5: every topic is one the learner already knows


@dataclass
class PathModule:
    id: str
    kept: bool                  # a locked module, kept exactly as it was
    title: str
    lessons: list[PathLesson] = field(default_factory=list)


def _keep_lesson(old: OldLesson) -> PathLesson:
    return PathLesson(id=old.id, kept=True, title=old.title, video_url=old.video_url,
                      keep_status=True, prerequisites=list(old.prerequisites))


def _keep_module(old: OldModule) -> PathModule:
    return PathModule(id=old.id, kept=True, title=old.title,
                      lessons=[_keep_lesson(lesson) for lesson in old.lessons])


def _new_id() -> str:
    return str(uuid.uuid4())


def generate_path(key: str, level: str, known_topics: Sequence[str] = (),
                  old_modules: Sequence[OldModule] = (), resources: Sequence[str] = (),
                  new_id: Callable[[], str] = _new_id,
                  template: dict | None = None) -> list[PathModule]:
    """Build (or rebuild) a course path from the sample template for `key`.

    `old_modules` is the current path (empty for a new course). `resources` are optional video
    URLs per lesson slot (from an imported playlist, Phase 6). `template` replaces the sample
    template, e.g. an AI-designed outline from `parse_ai_template`; every other rule (durations,
    locks, completion by video URL, prerequisites, skip suggestions) applies unchanged.
    """
    template = template or SAMPLE_PATHS["subjects"][key]
    known = {topic.strip().casefold() for topic in known_topics if topic.strip()}
    old = [lesson for module in old_modules for lesson in module.lessons]
    claimed: set[str] = set()
    minutes_cycle = SAMPLE_PATHS["lesson_video_minutes"]

    modules: list[PathModule] = []
    for index, spec in enumerate(template["modules"]):
        previous = old_modules[index] if index < len(old_modules) else None
        if previous is not None and previous.locked:
            modules.append(_keep_module(previous))
            continue
        lessons = []
        for i, item in enumerate(spec["lessons"]):
            # A lesson is a title (sample/AI templates) or a video entry (imported playlists).
            entry = item if isinstance(item, dict) else None
            title = entry["title"] if entry else item
            slot = index * 3 + i       # the frontend numbers slots as if modules had 3 lessons
            if entry is not None:
                video = entry.get("video_url")
            elif slot < len(resources) and resources[slot]:
                video = resources[slot]
            elif template["video"]:
                video = f"{template['video']}&t={slot * SAMPLE_PATHS['seconds_per_lesson_offset']}s"
            else:
                video = None
            # Match an old lesson: by video URL, or by position when there's no video. Each old
            # lesson can be matched once (several lessons may share one course video).
            positional = previous.lessons[i] if previous and i < len(previous.lessons) else None
            if video:
                existing = next((o for o in old if o.video_url == video and o.id not in claimed),
                                None)
            else:
                existing = positional if positional and positional.id not in claimed else None
            if existing is not None:
                claimed.add(existing.id)
                if existing.locked:
                    lessons.append(_keep_lesson(existing))
                    continue
            topics = list(spec["topics"]) or ["Practice"]
            video_minutes = (entry.get("video_minutes") if entry
                             else minutes_cycle[i % len(minutes_cycle)])
            estimate = estimate_duration(video_minutes, level)
            lessons.append(PathLesson(
                id=existing.id if existing else new_id(), kept=False, title=title,
                video_url=video, keep_status=existing is not None and existing.video_url == video,
                video_minutes=video_minutes, minutes=estimate.minutes,
                duration_unknown=estimate.unknown, topics=topics,
                objectives=[f"Explain {title.lower()} in your own words",
                            f"Apply {topics[0].lower()} in a practical example"],
                suggested_skip=all(t.casefold() in known for t in topics)))
        modules.append(PathModule(id=previous.id if previous else new_id(), kept=False,
                                  title=spec["title"], lessons=lessons))

    # Keep old modules beyond the template if they're locked or hold locked lessons.
    for module in old_modules[len(template["modules"]):]:
        if module.locked or any(lesson.locked for lesson in module.lessons):
            modules.append(_keep_module(module))
    # Put every locked lesson back where it was: its old module index and position.
    locked_ids = {lesson.id for lesson in old if lesson.locked}
    for module in modules:
        module.lessons = [lesson for lesson in module.lessons if lesson.id not in locked_ids]
    for index, module in enumerate(old_modules):
        target = modules[min(index, len(modules) - 1)]
        for position, lesson in enumerate(module.lessons):
            if lesson.locked:
                target.lessons.insert(min(position, len(target.lessons)), _keep_lesson(lesson))

    # Default prerequisite chain (each lesson after the previous one); locked items keep theirs.
    chain = wire_prerequisites([lesson.id for module in modules for lesson in module.lessons])
    by_old_id = {lesson.id: lesson for lesson in old}
    for index, module in enumerate(modules):
        if index < len(old_modules) and old_modules[index].locked:
            modules[index] = _keep_module(old_modules[index])
            continue
        for lesson in module.lessons:
            original = by_old_id.get(lesson.id)
            lesson.prerequisites = (list(original.prerequisites)
                                    if original is not None and original.locked
                                    else chain[lesson.id])
    return modules


@dataclass(frozen=True)
class SuggestedPace:
    weekly_minutes: int
    weeks: int | None               # None when no weekly time is set
    estimated_finish_date: date | None


def suggested_pace(remaining_minutes: float, weekly_minutes: int, today: date) -> SuggestedPace:
    """FR-1.6: pace from remaining duration and weekly time. Same formula as the frontend's
    courseDetail(): weeks = max(1, ceil(remaining ÷ weekly minutes))."""
    if weekly_minutes <= 0:
        return SuggestedPace(weekly_minutes, None, None)
    weeks = max(1, math.ceil(remaining_minutes / weekly_minutes))
    return SuggestedPace(weekly_minutes, weeks, today + timedelta(weeks=weeks))


def parse_ai_template(data: dict) -> dict:
    """Schema-valid AI path outline → a template for generate_path(), or ValueError.

    The AI only proposes structure (modules, topics, lesson titles). Durations, objectives,
    prerequisites and locks still come from the rules above, so an AI path can't skip them.
    """
    modules, titles, problems = [], set(), []
    for index, raw in enumerate(data["modules"]):
        lessons = [clean_text(title) for title in raw["lessons"]]
        if not 2 <= len(lessons) <= 8:                      # FR-1.2
            problems.append(f"module {index + 1} needs 2-8 lessons")
        for title in lessons:
            if title.casefold() in titles:
                problems.append(f"duplicate lesson title in module {index + 1}")
            titles.add(title.casefold())
        topics = []
        for topic in (clean_text(t) for t in raw["topics"]):    # one spelling per topic
            if topic and topic.casefold() not in {x.casefold() for x in topics}:
                topics.append(topic)
        if not topics:
            problems.append(f"module {index + 1} has no topics")
        modules.append({"title": clean_text(raw["title"]), "topics": topics, "lessons": lessons})
    if problems:
        raise ValueError("; ".join(problems))
    return {"video": None, "modules": modules,
            "prerequisites": [clean_text(p) for p in data["prerequisites"]]}


def template_topic_order(template: dict | None, key: str, module_index: int,
                         topics: Sequence[str]) -> list[str]:
    """A lesson's topics in the order its template module lists them (the frontend's
    topicIds order, where topicIds[0] picks sample notes). Topics are stored without order, so
    lessons that don't match their template module keep alphabetical order."""
    template = template or SAMPLE_PATHS["subjects"][key]
    modules = template["modules"]
    if 0 <= module_index < len(modules):
        wanted = list(modules[module_index]["topics"])
        if {t.casefold() for t in wanted} == {t.casefold() for t in topics}:
            by_name = {t.casefold(): t for t in topics}
            return [by_name[t.casefold()] for t in wanted]
    return sorted(topics)
