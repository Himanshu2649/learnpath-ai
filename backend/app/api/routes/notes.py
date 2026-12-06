"""F2 endpoints (PRD §15): lesson notes, one set per lesson per learner.

    GET   /api/lessons/{lesson_id}/notes            your notes (404 if none yet)
    POST  /api/lessons/{lesson_id}/generate-notes   generate or regenerate (all or a section)
    PATCH /api/lessons/{lesson_id}/notes            edit (FR-2.6) or undo (FR-2.7)

Where the content comes from:
    transcript available  → AI notes from the transcript (sample notes in mock mode or on any
                            AI failure). The learner may provide one (`transcript_text`: pasted
                            text or an .srt/.vtt file); otherwise YouTube's is fetched
    template lesson       → the frontend's pre-written sample notes (no transcript needed)
    otherwise             → 409 no_transcript (FR-2.8), unless from_title_and_description:
                            AI notes from title/description, labelled low confidence
"""

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.client import JSONProvider, get_ai_provider
from app.ai.generation import ai_or_fallback
from app.api.access import get_lesson
from app.core.config import get_settings
from app.core.deps import CurrentUser, SessionDep
from app.core.errors import Conflict, NotFound, Unprocessable
from app.core.rate_limit import GenerationUser
from app.core.time import now_utc
from app.models import Course, LearnerProfile, Lesson, LessonNotes, Topic, User
from app.models.enums import NotesSource, TranscriptStatus
from app.schemas.notes import (
    ConceptOut,
    GeneratedNotes,
    GenerateNotesRequest,
    NotesOut,
    NotesUpdate,
)
from app.services.captions import caption_text, transcript_problem
from app.services.markdown_render import render_markdown
from app.services.notes_generator import (
    Concept,
    NotesContent,
    ai_input,
    clean_text,
    match_topic,
    parse_ai_notes,
    replace_section,
    sample_notes,
)
from app.services.path_generator import subject_key, template_topic_order
from app.services.transcript_service import TranscriptResult, clean_transcript, get_transcript

router = APIRouter(prefix="/api")
ProviderDep = Depends(get_ai_provider)


def lesson_topic_names(course: Course, lesson: Lesson) -> list[str]:
    """The lesson's topics, first topic first (it picks the sample notes, like topicIds[0])."""
    module_index = next((i for i, m in enumerate(course.modules) if m.id == lesson.module_id), -1)
    return template_topic_order(course.path_template, subject_key(course.subject, course.title),
                                module_index, [t.name for t in lesson.topics])


async def _own_notes(session: AsyncSession, user: User, lesson: Lesson) -> LessonNotes | None:
    return await session.scalar(select(LessonNotes).where(
        LessonNotes.lesson_id == lesson.id, LessonNotes.user_id == user.id))


def _content(notes: LessonNotes) -> NotesContent:
    return NotesContent(
        summary=notes.summary,
        key_concepts=[Concept(c["term"], c["definition"], c.get("topic"))
                      for c in notes.key_concepts],
        takeaways=list(notes.takeaways), revision_notes=notes.revision_notes,
        practice_tasks=list(notes.practice_tasks))


def _store(notes: LessonNotes, content: NotesContent, topic_ids: dict[str, uuid.UUID]) -> None:
    notes.summary, notes.takeaways = content.summary, content.takeaways
    notes.revision_notes, notes.practice_tasks = content.revision_notes, content.practice_tasks
    # FR-2.9: concepts carry topic IDs, which F4 reuses for question tagging.
    notes.key_concepts = [{"term": c.term, "definition": c.definition, "topic": c.topic,
                           "topic_id": str(topic_ids[c.topic]) if c.topic in topic_ids else None}
                          for c in content.key_concepts]


def _snapshot(notes: LessonNotes) -> dict:
    """What Undo restores (FR-2.7): the full previous version, once."""
    return {"summary": notes.summary, "key_concepts": notes.key_concepts,
            "takeaways": notes.takeaways, "revision_notes": notes.revision_notes,
            "practice_tasks": notes.practice_tasks, "source": notes.source,
            "low_confidence": notes.low_confidence, "is_edited": notes.is_edited,
            "generated_at": notes.generated_at.isoformat() if notes.generated_at else None,
            "edited_at": notes.edited_at.isoformat() if notes.edited_at else None}


async def notes_out(session: AsyncSession, user: User, notes: LessonNotes) -> dict:
    show = await session.scalar(select(LearnerProfile.show_practice_tasks)
                                .where(LearnerProfile.user_id == user.id))
    return {
        "lesson_id": notes.lesson_id, "summary": notes.summary,
        "key_concepts": [ConceptOut(term=c["term"], definition=c["definition"],
                                    topic=c.get("topic"),
                                    topic_id=uuid.UUID(c["topic_id"]) if c.get("topic_id")
                                    else None) for c in notes.key_concepts],
        "takeaways": notes.takeaways, "revision_notes": notes.revision_notes,
        "revision_notes_html": render_markdown(notes.revision_notes),
        "practice_tasks": notes.practice_tasks,
        "show_practice_tasks": True if show is None else show, "source": notes.source,
        "low_confidence": notes.low_confidence, "is_edited": notes.is_edited,
        "generated_at": notes.generated_at, "edited_at": notes.edited_at,
        "version": notes.version, "can_undo": notes.previous_version is not None}


async def _topic_ids(session: AsyncSession, course: Course) -> dict[str, uuid.UUID]:
    rows = await session.execute(select(Topic.name, Topic.id).where(Topic.course_id == course.id))
    return dict(rows.all())


@router.get("/lessons/{lesson_id}/notes", response_model=NotesOut)
async def get_notes(lesson_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> NotesOut:
    _, lesson, _ = await get_lesson(session, user, lesson_id)
    notes = await _own_notes(session, user, lesson)
    if notes is None:
        raise NotFound("No notes for this lesson yet", code="notes_not_found")
    return NotesOut(**await notes_out(session, user, notes))


@router.post("/lessons/{lesson_id}/generate-notes", response_model=GeneratedNotes)
async def generate_notes(lesson_id: uuid.UUID, body: GenerateNotesRequest, user: GenerationUser,
                         session: SessionDep,
                         provider: JSONProvider | None = ProviderDep) -> GeneratedNotes:
    course, lesson, _ = await get_lesson(session, user, lesson_id)
    notes = await _own_notes(session, user, lesson)
    if body.section != "all" and notes is None:
        raise Unprocessable("Generate the whole note before a single section",
                            details=[{"loc": ["body", "section"], "msg": "No notes yet",
                                      "type": "no_notes"}])
    if notes is not None and notes.is_edited and not body.confirm:
        raise Conflict("These notes have your edits. Send confirm=true to replace them; the "
                       "current version is kept for one Undo.", code="confirmation_required")

    if body.transcript_text is not None:
        # The learner's own transcript (pasted, or an .srt/.vtt file): parsed and cleaned like
        # YouTube's, used for this generation only, never put in the shared transcript cache.
        text = clean_transcript(caption_text(body.transcript_text),
                                get_settings().transcript_max_chars)
        problem = transcript_problem(text)
        if problem:
            raise Unprocessable(problem, details=[{"loc": ["body", "transcript_text"],
                                                   "msg": problem, "type": "transcript_too_short"}])
        transcript, transcript_source = TranscriptResult(TranscriptStatus.AVAILABLE, text), \
            "provided"
    else:
        transcript = await get_transcript(session, lesson.video_url)
        transcript_source = "youtube" if transcript.status == TranscriptStatus.AVAILABLE else None
    has_transcript = transcript.status == TranscriptStatus.AVAILABLE
    low_confidence = False
    if not has_transcript and not lesson.sample:
        if not body.from_title_and_description:   # FR-2.8 "No transcript" state
            await session.commit()                  # keep the cached transcript status
            raise Conflict("No transcript is available for this lesson. Write notes manually "
                           "or send from_title_and_description=true (lower confidence).",
                           code="no_transcript",
                           details={"transcript_status": transcript.status})
        low_confidence = True
    # A template lesson without a transcript uses its pre-written sample notes (core demo).
    use_ai = provider if (has_transcript or low_confidence) else None

    topics = lesson_topic_names(course, lesson)
    outcome = await ai_or_fallback(
        use_ai, task="notes",
        data=ai_input(lesson.title, lesson.objectives, topics, course.level, transcript.text,
                      lesson.description),
        parse=lambda data: parse_ai_notes(data, topics),
        fallback=lambda: sample_notes(topics, subject_key(course.subject, course.title)))

    if notes is None:
        notes = LessonNotes(lesson_id=lesson.id, user_id=user.id, version=0,
                            source=NotesSource.SAMPLE)
        session.add(notes)
        current = outcome.value
    else:
        notes.previous_version = _snapshot(notes)     # one Undo (FR-2.7)
        current = _content(notes)
    _store(notes, replace_section(current, outcome.value, body.section),
           await _topic_ids(session, course))
    notes.source = NotesSource.AI if outcome.source == "ai" else NotesSource.SAMPLE
    notes.low_confidence = low_confidence
    notes.generated_at, notes.edited_at, notes.is_edited = now_utc(), None, False
    notes.version += 1
    await session.commit()
    return GeneratedNotes(**await notes_out(session, user, notes),
                          transcript_status=transcript.status,
                          transcript_source=transcript_source,
                          fallback_reason=outcome.fallback_reason, model=outcome.model)


@router.patch("/lessons/{lesson_id}/notes", response_model=NotesOut)
async def update_notes(lesson_id: uuid.UUID, body: NotesUpdate, user: CurrentUser,
                       session: SessionDep) -> NotesOut:
    course, lesson, _ = await get_lesson(session, user, lesson_id)
    notes = await _own_notes(session, user, lesson)

    if body.restore_previous:
        if notes is None or notes.previous_version is None:
            raise Conflict("There is no previous version to restore", code="nothing_to_undo")
        previous = notes.previous_version
        for field in ("summary", "key_concepts", "takeaways", "revision_notes",
                      "practice_tasks", "source", "low_confidence", "is_edited"):
            setattr(notes, field, previous[field])
        notes.generated_at = _parse_time(previous["generated_at"])
        notes.edited_at = _parse_time(previous["edited_at"])
        notes.previous_version = None            # Undo works once
        notes.version += 1
    else:
        if notes is None:                        # "Write notes manually" (FR-2.8)
            notes = LessonNotes(lesson_id=lesson.id, user_id=user.id, version=0,
                                source=NotesSource.MANUAL, summary="", key_concepts=[],
                                takeaways=[], revision_notes="", practice_tasks=[])
            session.add(notes)
        changes = body.changes()
        topics = lesson_topic_names(course, lesson)
        content = _content(notes)
        edited = NotesContent(
            summary=clean_text(changes.get("summary", content.summary)),
            key_concepts=[Concept(clean_text(c.term), clean_text(c.definition),
                                  match_topic(c.topic or "", topics))
                          for c in changes["key_concepts"]] if "key_concepts" in changes
            else content.key_concepts,
            takeaways=[clean_text(t) for t in changes.get("takeaways", content.takeaways)],
            revision_notes=clean_text(changes.get("revision_notes", content.revision_notes)),
            practice_tasks=[clean_text(t) for t in
                            changes.get("practice_tasks", content.practice_tasks)])
        _store(notes, edited, await _topic_ids(session, course))
        notes.is_edited, notes.edited_at = True, now_utc()   # FR-2.6 Edited badge
        notes.version += 1
    await session.commit()
    return NotesOut(**await notes_out(session, user, notes))


def _parse_time(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None
