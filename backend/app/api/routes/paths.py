"""F1 endpoints (PRD §15): rule-based path generation. No network calls, no AI.

    POST /api/courses/{course_id}/generate-path   whole path (FR-1.2–1.6, FR-1.9)
    POST /api/modules/{module_id}/regenerate      one module (FR-1.8)
    POST /api/lessons/{lesson_id}/regenerate      one lesson (FR-1.8)

All three run the same pure `generate_path()` (services/path_generator.py) over the current
path, then apply only the part that was asked for, just like the frontend.
"""

import uuid
from dataclasses import dataclass

from fastapi import APIRouter, Depends
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.client import JSONProvider, get_ai_provider
from app.ai.generation import Outcome, ai_or_fallback
from app.api.access import get_course, get_lesson, get_module, progress_by_lesson
from app.api.lesson_status import progress_row
from app.api.planning import plan_state
from app.api.presenters import all_lesson_ids, course_detail, lesson_out, module_out
from app.api.structure import (
    enforce_prerequisite_order,
    forget_lessons,
    ordered_lessons,
    prerequisites_of,
    renumber,
)
from app.api.topics import course_topics, resolve_topics
from app.core.deps import CurrentUser, SessionDep
from app.core.errors import Conflict
from app.core.rate_limit import GenerationUser
from app.core.time import local_today
from app.models import (
    Course,
    LearnerProfile,
    LearningPathNode,
    Lesson,
    LessonProgress,
    Module,
    Playlist,
    User,
)
from app.models.enums import ImportStatus, LessonStatus
from app.schemas.path import (
    GeneratePathRequest,
    GeneratePathResponse,
    GenerationSummary,
    RegenerateLessonResponse,
    RegenerateModuleResponse,
    SuggestedPaceOut,
)
from app.services import progress_service as ps
from app.services.path_generator import (
    OldLesson,
    OldModule,
    PathLesson,
    PathModule,
    estimate_duration,
    generate_path,
    parse_ai_template,
    recommended_prerequisites,
    subject_key,
    suggested_pace,
)
from app.services.playlist_service import (
    PlaylistVideo,
    module_sizes,
    parse_ai_grouping,
    parse_ai_titles,
    template_from_videos,
)

router = APIRouter(prefix="/api")

# Playlist grouping (B7). Up to AI_GROUPING_MAX_VIDEOS the AI chooses module sizes in one call;
# above that the server splits the videos evenly and the AI only names the modules, in batches of
# TITLE_BATCH_MODULES (100 videos → 13 modules → 1 call). All or nothing: if any call fails, the
# whole playlist keeps the rule-based "Part N" grouping and the reason is recorded.
AI_GROUPING_MAX_VIDEOS = 40
TITLE_BATCH_MODULES = 15
MAX_TITLE_BATCHES = 4


async def _name_rule_modules(provider: JSONProvider, videos: list[PlaylistVideo],
                             playlist_title: str, about: dict, rule: dict) -> Outcome:
    sizes = module_sizes(len(videos))
    if len(sizes) > TITLE_BATCH_MODULES * MAX_TITLE_BATCHES:
        return Outcome(rule, "sample", "playlist_too_large")
    chunks, start = [], 0
    for size in sizes:
        chunks.append(videos[start:start + size])
        start += size
    groups: list[dict] = []
    model = None
    for first in range(0, len(chunks), TITLE_BATCH_MODULES):
        batch = chunks[first:first + TITLE_BATCH_MODULES]
        batch_sizes = [len(chunk) for chunk in batch]
        outcome = await ai_or_fallback(
            provider, task="playlist_titles",
            data={**about, "playlist_title": playlist_title,
                  "modules": [{"index": i, "videos": [v.title[:120] for v in chunk]}
                              for i, chunk in enumerate(batch)]},
            parse=lambda data, s=batch_sizes: parse_ai_titles(data, s),
            fallback=lambda: None)
        if outcome.source != "ai":
            return Outcome(rule, "sample", outcome.fallback_reason)
        groups.extend(outcome.value)
        model = outcome.model
    return Outcome(template_from_videos(videos, playlist_title, groups), "ai", None, model)


def old_structure(course: Course) -> list[OldModule]:
    """The current path, as the pure generator sees it."""
    return [OldModule(id=str(m.id), title=m.title, locked=m.locked, lessons=tuple(
        OldLesson(id=str(x.id), title=x.title, video_url=x.video_url, locked=x.locked,
                  prerequisites=tuple(prerequisites_of(x))) for x in m.lessons))
            for m in course.modules]


async def _profile(session: AsyncSession, user: User) -> LearnerProfile | None:
    return await session.scalar(select(LearnerProfile).where(LearnerProfile.user_id == user.id))


async def _fresh(session: AsyncSession, user: User, course: Course,
                 known: list[str] | None = None) -> list[PathModule]:
    """Regenerate over the current path, from the course's saved AI outline if it has one."""
    if known is None:
        profile = await _profile(session, user)
        known = profile.known_topics if profile else []
    return generate_path(subject_key(course.subject, course.title), course.level, known,
                         old_structure(course), template=course.path_template)


@dataclass
class _Counts:
    created: int = 0
    updated: int = 0
    kept_locked: int = 0
    completion_kept: int = 0


async def _apply_lesson(session: AsyncSession, course: Course, spec: PathLesson,
                        existing: Lesson | None, reset: set[uuid.UUID],
                        counts: _Counts, topics: dict) -> Lesson:
    """`sample` stays true only for sample-template lessons, which have pre-written notes."""
    """Create or refresh one lesson row from a generated lesson (kept lessons untouched)."""
    if spec.kept and existing is not None:
        counts.kept_locked += 1
        return existing
    lesson = existing or Lesson(id=uuid.UUID(spec.id), course_id=course.id)
    if existing is None:
        # Give the new lesson its path node now. If autoflush saves the lesson before
        # renumber() runs, an unset relationship would need a lazy load, which async forbids.
        lesson.path_node = LearningPathNode(course_id=course.id, prerequisite_lesson_ids=[])
        counts.created += 1
    else:
        counts.updated += 1
        if spec.keep_status:
            counts.completion_kept += 1
        else:
            reset.add(lesson.id)    # FR-1.9: different video → completion doesn't carry over
    lesson.title, lesson.video_url, lesson.video_minutes = (spec.title, spec.video_url,
                                                            spec.video_minutes)
    lesson.duration_minutes, lesson.duration_unknown = spec.minutes, spec.duration_unknown
    lesson.has_practice, lesson.objectives, lesson.description = True, spec.objectives, ""
    lesson.locked, lesson.sample = False, course.path_template is None
    lesson.topics = await resolve_topics(session, course.id, spec.topics, topics)
    return lesson


async def _finish(session: AsyncSession, user: User, course: Course,
                  specs: dict[uuid.UUID, PathLesson], reset: set[uuid.UUID],
                  removed: set[uuid.UUID]) -> None:
    """Shared last steps: reset changed lessons' progress, renumber, link prerequisites,
    and record this learner's skip suggestions."""
    if reset:   # every learner's progress on a lesson whose video changed
        await session.execute(delete(LessonProgress).where(LessonProgress.lesson_id.in_(reset)))
    renumber(course)
    for lesson in ordered_lessons(course):
        if lesson.id in specs:
            lesson.path_node.prerequisite_lesson_ids = list(specs[lesson.id].prerequisites)
    forget_lessons(course, removed)
    # Kept (locked) lessons keep their own links, which may now point backwards; drop those.
    enforce_prerequisite_order(course, remove_broken=True)
    # FR-1.5: suggest skipping lessons whose topics you already know (you confirm or reject).
    progress = await progress_by_lesson(session, user.id, list(specs))
    for lesson_id, spec in specs.items():
        if spec.kept:
            continue
        row = progress.get(lesson_id)
        skipped = row is not None and lesson_id not in reset and row.status == LessonStatus.SKIPPED
        if spec.suggested_skip and not skipped:
            lesson = next(x for x in ordered_lessons(course) if x.id == lesson_id)
            row = row if row is not None and lesson_id not in reset else await progress_row(
                session, user, lesson)
            row.suggested_skip = True
        elif row is not None and lesson_id not in reset:
            row.suggested_skip = False


@dataclass(frozen=True)
class TemplateChoice:
    template: dict | None      # None = the sample template for the course subject
    source: str                # "ai" or "rule"
    label: str                 # javascript | design | python | general | playlist | ai
    reason: str | None         # fallback_reason


def record_path_source(course: Course, choice: TemplateChoice) -> None:
    """Remember where the path came from, so the frontend can say so after a refresh. Only
    what actually happened: an AI result is "ai"; anything else is the rule-based outcome,
    with the fallback reason when AI was wanted but not used."""
    playlist = choice.label == "playlist" or (choice.template or {}).get("playlist") is True
    if choice.source == "ai":
        course.path_source = "playlist_ai" if playlist else "ai"
    else:
        course.path_source = "playlist" if playlist else "template"
    course.path_fallback_reason = choice.reason


async def latest_playlist(session: AsyncSession, course: Course) -> Playlist | None:
    return await session.scalar(
        select(Playlist).where(Playlist.course_id == course.id,
                               Playlist.import_status == ImportStatus.COMPLETED)
        .order_by(Playlist.created_at.desc()).limit(1))


async def choose_template(session: AsyncSession, user: User, course: Course, known: list[str],
                          provider: JSONProvider | None, use_ai: bool | None) -> TemplateChoice:
    """Which template builds the path (F1 extended):

    - course with an imported playlist → its own videos, grouped by the AI or split evenly;
    - otherwise → an AI-designed outline, or the sample template for the subject.
    `use_ai=None` means auto: AI whenever Groq is configured, rules otherwise.
    """
    want_ai = (provider is not None) if use_ai is None else use_ai
    playlist = await latest_playlist(session, course)
    videos = [PlaylistVideo(**v) for v in playlist.videos] if playlist else []
    rule = (template_from_videos(videos, playlist.title) if playlist else None)
    rule_label = "playlist" if playlist else subject_key(course.subject, course.title)
    if not want_ai:
        return TemplateChoice(rule, "rule", rule_label, None)
    if provider is None:
        return TemplateChoice(rule, "rule", rule_label, "ai_not_configured")

    profile = await _profile(session, user)
    about = {"course_title": course.title, "subject": course.subject,
             "description": course.description,
             "learner_goal": profile.goal if profile else "", "learner_level": course.level,
             "known_topics": known}
    if playlist and len(videos) > AI_GROUPING_MAX_VIDEOS:
        outcome = await _name_rule_modules(provider, videos, playlist.title, about, rule)
    elif playlist:
        outcome = await ai_or_fallback(
            provider, task="playlist_path",
            data={**about, "playlist_title": playlist.title,
                  "videos": [{"index": i, "title": v.title, "minutes": v.minutes}
                             for i, v in enumerate(videos)]},
            parse=lambda data: template_from_videos(videos, playlist.title,
                                                    *parse_ai_grouping(data, videos)),
            fallback=lambda: rule)
    else:
        outcome = await ai_or_fallback(provider, task="path", data=about,
                                       parse=parse_ai_template, fallback=lambda: None)
    if outcome.source == "ai":
        return TemplateChoice(outcome.value, "ai", "ai", None)
    return TemplateChoice(rule, "rule", rule_label, outcome.fallback_reason)


def set_course_prerequisites(course: Course, choice: TemplateChoice) -> None:
    """FR-1.4 course-level prerequisites: the AI's, the sample template's, or (for a playlist
    split by rules) whatever the course already had."""
    if choice.source == "ai":
        course.prerequisites = choice.template["prerequisites"]
    elif choice.template is None:
        course.prerequisites = recommended_prerequisites(subject_key(course.subject,
                                                                     course.title))


async def apply_path(session: AsyncSession, user: User, course: Course,
                     generated: list[PathModule]) -> tuple[_Counts, set[uuid.UUID]]:
    """Write a generated path into the course (shared by generate-path and playlist import).
    Returns the counts and the IDs of lessons that are gone."""
    old_modules = {m.id: m for m in course.modules}
    old_lessons = {x.id: x for x in ordered_lessons(course)}
    counts, reset, specs = _Counts(), set(), {}
    topics = await course_topics(session, course.id)
    new_modules = []
    # no_autoflush: don't let a query save half-built rows while the new path is assembled.
    with session.no_autoflush:
        for spec in generated:
            module = old_modules.get(uuid.UUID(spec.id)) or Module(
                id=uuid.UUID(spec.id), course_id=course.id, lessons=[])
            if not spec.kept:
                module.title, module.locked = spec.title, False
            lessons = []
            for lesson_spec in spec.lessons:
                lesson_id = uuid.UUID(lesson_spec.id)
                lessons.append(await _apply_lesson(session, course, lesson_spec,
                                                   old_lessons.get(lesson_id), reset, counts,
                                                   topics))
                specs[lesson_id] = lesson_spec
            module.lessons = lessons
            new_modules.append(module)
        course.modules = new_modules      # modules/lessons left out are deleted (orphans)
    removed = set(old_lessons) - set(specs)
    await _finish(session, user, course, specs, reset, removed)
    return counts, removed


@router.post("/courses/{course_id}/generate-path", response_model=GeneratePathResponse)
async def generate_course_path(course_id: uuid.UUID, body: GeneratePathRequest,
                               user: GenerationUser, session: SessionDep,
                               provider: JSONProvider | None = Depends(get_ai_provider),
                               ) -> GeneratePathResponse:
    course, access = await get_course(session, user, course_id, write=True, structure=True)
    existing_lessons = ordered_lessons(course)
    if existing_lessons and not body.confirm:
        # FR-1.9: regenerating the whole path asks for confirmation first.
        raise Conflict("This course already has a path. Send confirm=true to regenerate it; "
                       "locked items and completion matched by video URL are kept.",
                       code="confirmation_required", details={
                           "lessons": len(existing_lessons),
                           "locked_lessons": sum(x.locked for x in existing_lessons),
                           "locked_modules": sum(m.locked for m in course.modules)})
    if body.level is not None and body.level != course.level:
        course.level = body.level
        for lesson in existing_lessons:   # keep every duration consistent with the level
            estimate = estimate_duration(lesson.video_minutes, course.level, lesson.has_practice)
            lesson.duration_minutes, lesson.duration_unknown = estimate.minutes, estimate.unknown

    profile = await _profile(session, user)
    known = body.known_topics if body.known_topics is not None else (
        profile.known_topics if profile else [])
    choice = await choose_template(session, user, course, known, provider, body.use_ai)
    generated = generate_path(subject_key(course.subject, course.title), course.level, known,
                              old_structure(course), template=choice.template)
    course.path_template = choice.template
    record_path_source(course, choice)
    counts, removed = await apply_path(session, user, course, generated)
    set_course_prerequisites(course, choice)
    await session.commit()

    progress = await progress_by_lesson(session, user.id, all_lesson_ids(course))
    states = [ps.LessonState(status=progress[x.id].status if x.id in progress
                             else LessonStatus.NOT_STARTED, minutes=x.duration_minutes)
              for x in ordered_lessons(course)]
    pace = suggested_pace(ps.remaining(states), profile.weekly_minutes if profile else 0,
                          local_today(user.timezone))
    plan_id, plan_stale = await plan_state(session, user, course)
    return GeneratePathResponse(
        course=course_detail(course, access, progress, plan_id, plan_stale),
        template=choice.label, source=choice.source, fallback_reason=choice.reason,
        recommended_prerequisites=course.prerequisites,
        suggested_pace=SuggestedPaceOut(**vars(pace)),
        summary=GenerationSummary(**vars(counts), removed=len(removed)),
        plan_needs_recalculation=plan_stale)


@router.post("/modules/{module_id}/regenerate", response_model=RegenerateModuleResponse)
async def regenerate_module(module_id: uuid.UUID, user: CurrentUser,
                            session: SessionDep) -> RegenerateModuleResponse:
    """Refresh one module from the template. Locked modules must be unlocked first; locked
    lessons inside it are kept (FR-1.8)."""
    course, module = await get_module(session, user, module_id, write=True)
    if module.locked:
        raise Conflict("Unlock this module before regenerating it", code="locked")
    replacement = next((m for m in await _fresh(session, user, course)
                        if m.id == str(module.id)), None)
    if replacement is None:
        # Not a template module (e.g. added by hand): just re-estimate its unlocked lessons.
        for lesson in module.lessons:
            if not lesson.locked:
                estimate = estimate_duration(lesson.video_minutes, course.level,
                                             lesson.has_practice)
                lesson.duration_minutes = estimate.minutes
                lesson.duration_unknown = estimate.unknown
        specs, reset, removed = {}, set(), set()
    else:
        others = {x.id for m in course.modules if m is not module for x in m.lessons}
        current = {x.id: x for x in module.lessons}
        counts, reset, specs, lessons = _Counts(), set(), {}, []
        topics = await course_topics(session, course.id)
        with session.no_autoflush:
            for spec in replacement.lessons:
                lesson_id = uuid.UUID(spec.id)
                if lesson_id in others:   # matched a lesson in another module: leave it there
                    continue
                lessons.append(await _apply_lesson(session, course, spec,
                                                   current.get(lesson_id), reset, counts,
                                                   topics))
                specs[lesson_id] = spec
            module.title = replacement.title
            module.lessons = lessons
        removed = set(current) - set(specs)
    await _finish(session, user, course, specs, reset, removed)
    await session.commit()
    progress = await progress_by_lesson(session, user.id, [x.id for x in module.lessons])
    return RegenerateModuleResponse(
        module=module_out(module, progress),
        plan_needs_recalculation=(await plan_state(session, user, course))[1])


@router.post("/lessons/{lesson_id}/regenerate", response_model=RegenerateLessonResponse)
async def regenerate_lesson(lesson_id: uuid.UUID, user: CurrentUser,
                            session: SessionDep) -> RegenerateLessonResponse:
    """Refresh one lesson's content from the template, keeping its place and prerequisites.
    Locked lessons must be unlocked first (FR-1.8)."""
    course, lesson, _ = await get_lesson(session, user, lesson_id, write=True)
    if lesson.locked:
        raise Conflict("Unlock this lesson before regenerating it", code="locked")
    spec = next((x for m in await _fresh(session, user, course) for x in m.lessons
                 if x.id == str(lesson.id) and not x.kept), None)
    reset: set[uuid.UUID] = set()
    if spec is not None:
        keep_links = prerequisites_of(lesson)
        await _apply_lesson(session, course, spec, lesson, reset, _Counts(),
                            await course_topics(session, course.id))
        spec.prerequisites = keep_links
        await _finish(session, user, course, {lesson.id: spec}, reset, set())
    else:
        # Not a template lesson: refresh objectives and the estimate only (like the frontend).
        topic = lesson.topics[0].name if lesson.topics else "this topic"
        lesson.objectives = [f"Explain {lesson.title.lower()}",
                             f"Apply {topic} in a practical example"]
        estimate = estimate_duration(lesson.video_minutes, course.level, lesson.has_practice)
        lesson.duration_minutes, lesson.duration_unknown = estimate.minutes, estimate.unknown
    await session.commit()
    progress = (await progress_by_lesson(session, user.id, [lesson.id])).get(lesson.id)
    return RegenerateLessonResponse(
        lesson=lesson_out(lesson, progress),
        plan_needs_recalculation=(await plan_state(session, user, course))[1])
