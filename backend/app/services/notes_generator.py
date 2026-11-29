"""F2 lesson notes: the PRD rules for generated notes, the sample-notes fallback, and the
pieces the AI path needs (pure functions; the AI call itself is in app/ai/generation.py).

PRD F2 rules for generated notes:
    FR-2.1 summary of 80–150 words
    FR-2.2 3–8 key concepts, each defined in one or two sentences
    FR-2.3 3–5 takeaways
    FR-2.4 revision notes in Markdown (rendered sanitized; services/markdown_render.py)
    FR-2.5 optionally 1–3 practice tasks
    FR-2.9 key concepts tagged with topic IDs (here: one of the lesson's topics)
"""

import json
import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

SAMPLE_NOTES = json.loads((Path(__file__).parents[1] / "data" / "sample_notes.json").read_text())
SECTIONS = ("summary", "key_concepts", "takeaways", "revision_notes", "practice_tasks")
SUMMARY_WORDS = (80, 150)
_SENTENCE_END = re.compile(r"[.!?](?=\s+[A-Z0-9\"'(]|\s*$)")


@dataclass(frozen=True)
class Concept:
    term: str
    definition: str
    topic: str | None


@dataclass(frozen=True)
class NotesContent:
    summary: str
    key_concepts: list[Concept] = field(default_factory=list)
    takeaways: list[str] = field(default_factory=list)
    revision_notes: str = ""
    practice_tasks: list[str] = field(default_factory=list)


def clean_text(value: str) -> str:
    """Drop control characters (keeping newlines and tabs) and trim. Used on everything that
    comes from the AI or a user before it is stored."""
    return "".join(ch for ch in value if ch in "\n\t" or unicodedata.category(ch)[0] != "C"
                   ).strip()


def word_count(text: str) -> int:
    """Same counting as the frontend (split on whitespace)."""
    return len(text.split())


def sentence_count(text: str) -> int:
    """Sentences ending in . ! or ? followed by a capital, digit, quote or the end.
    Abbreviations like "e.g. a list" don't count as an extra sentence."""
    return max(1, len(_SENTENCE_END.findall(text.strip())))


def match_topic(name: str, lesson_topics: Sequence[str]) -> str | None:
    """Tag a concept with one of the lesson's topics (case-insensitive); fall back to the
    lesson's first topic so every concept stays linked to F4 (FR-2.9)."""
    for topic in lesson_topics:
        if topic.casefold() == name.strip().casefold():
            return topic
    return lesson_topics[0] if lesson_topics else None


def parse_ai_notes(data: dict, lesson_topics: Sequence[str]) -> NotesContent:
    """Schema-valid AI output → NotesContent, or ValueError naming the broken PRD rules."""
    summary = clean_text(data["summary"])
    concepts = [Concept(term=clean_text(c["term"]), definition=clean_text(c["definition"]),
                        topic=match_topic(c["topic"], lesson_topics))
                for c in data["key_concepts"]]
    notes = NotesContent(summary=summary, key_concepts=concepts,
                         takeaways=[clean_text(t) for t in data["takeaways"]],
                         revision_notes=clean_text(data["revision_notes"]),
                         practice_tasks=[clean_text(t) for t in data["practice_tasks"]])
    problems = rule_problems(notes)
    if problems:
        raise ValueError("; ".join(problems))
    return notes


def rule_problems(notes: NotesContent) -> list[str]:
    problems = []
    words = word_count(notes.summary)
    if not SUMMARY_WORDS[0] <= words <= SUMMARY_WORDS[1]:
        problems.append(f"summary has {words} words (needs 80-150)")
    if not 3 <= len(notes.key_concepts) <= 8:
        problems.append("needs 3-8 key concepts")
    long_definitions = sum(1 for c in notes.key_concepts if sentence_count(c.definition) > 2)
    if long_definitions:
        problems.append(f"{long_definitions} definition(s) longer than two sentences")
    if len({c.term.casefold() for c in notes.key_concepts}) != len(notes.key_concepts):
        problems.append("duplicate key concept terms")
    if not 3 <= len(notes.takeaways) <= 5:
        problems.append("needs 3-5 takeaways")
    if len(notes.practice_tasks) > 3:
        problems.append("at most 3 practice tasks")
    if not notes.revision_notes:
        problems.append("revision notes are empty")
    return problems


def sample_notes(lesson_topics: Sequence[str], subject: str) -> NotesContent:
    """The frontend's sampleNotes(): pre-written notes for the lesson's first topic (Practice
    if unknown), with the Python variant for Functions. Every concept is tagged with that topic.
    """
    first = lesson_topics[0] if lesson_topics else "Practice"
    if subject == "python" and first == "Functions":
        base = SAMPLE_NOTES["pythonFunctions"]
    else:
        base = SAMPLE_NOTES["byTopic"].get(first, SAMPLE_NOTES["byTopic"]["Practice"])
    tag = lesson_topics[0] if lesson_topics else None
    return NotesContent(
        summary=base["summary"],
        key_concepts=[Concept(c["term"], c["definition"], tag) for c in base["keyConcepts"]],
        takeaways=list(base["takeaways"]), revision_notes=base["revisionNotes"],
        practice_tasks=list(base["practiceTasks"]))


def ai_input(title: str, objectives: Sequence[str], topics: Sequence[str], level: str,
             transcript: str | None, description: str = "") -> dict:
    """The data sent to the AI. A transcript when we have one; otherwise only the title,
    description and objectives (the FR-2.8 lower-confidence path)."""
    data = {"lesson_title": title, "objectives": list(objectives), "lesson_topics": list(topics),
            "learner_level": level}
    if transcript:
        data["transcript_excerpt"] = transcript
    else:
        data["description"] = description
        data["note"] = "No transcript is available. Write general notes from the title, " \
                       "description and objectives only."
    return data


def replace_section(current: NotesContent, fresh: NotesContent, section: str) -> NotesContent:
    """FR-2.7 regenerate a single section: keep everything else as it is."""
    if section == "all":
        return fresh
    return NotesContent(**{name: getattr(fresh if name == section else current, name)
                           for name in SECTIONS})
