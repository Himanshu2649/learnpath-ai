"""F2 notes rules, the sample fallback, and sanitized Markdown."""

import json
from pathlib import Path

import pytest

from app.services.markdown_render import render_markdown
from app.services.notes_generator import (
    NotesContent,
    ai_input,
    clean_text,
    match_topic,
    parse_ai_notes,
    replace_section,
    rule_problems,
    sample_notes,
    sentence_count,
    word_count,
)

SAMPLES = json.loads((Path(__file__).parents[2] / "app" / "data" / "sample_notes.json")
                     .read_text())


def ai_notes(words=100, concepts=3, takeaways=3, tasks=1, definition="A short definition."):
    return {"summary": " ".join(["word"] * words),
            "key_concepts": [{"term": f"Term {i}", "definition": definition, "topic": "dom"}
                             for i in range(concepts)],
            "takeaways": [f"Takeaway {i}." for i in range(takeaways)],
            "revision_notes": "## Revise\n\n- point", "practice_tasks": ["Try it."] * tasks}


def test_word_and_sentence_counting():
    assert word_count("  one two\nthree\tfour ") == 4
    assert sentence_count("One sentence.") == 1
    assert sentence_count("First. Second! Third?") == 3
    assert sentence_count("Use a list, e.g. an array of items.") == 1   # abbreviation
    assert sentence_count("no punctuation") == 1


@pytest.mark.parametrize("words", [80, 100, 150])
def test_summary_within_80_to_150_words_is_accepted(words):
    notes = parse_ai_notes(ai_notes(words=words), ["DOM", "Events"])
    assert word_count(notes.summary) == words
    assert {c.topic for c in notes.key_concepts} == {"DOM"}   # matched case-insensitively


@pytest.mark.parametrize("change, problem", [
    ({"words": 79}, "summary has 79 words"),
    ({"words": 151}, "summary has 151 words"),
    ({"definition": "One. Two. Three sentences here."}, "longer than two sentences"),
    ({"tasks": 4}, "at most 3 practice tasks"),
])
def test_prd_rule_violations_are_rejected(change, problem):
    with pytest.raises(ValueError, match=problem):
        parse_ai_notes(ai_notes(**change), ["DOM"])


def test_duplicate_terms_are_rejected():
    data = ai_notes()
    data["key_concepts"][1]["term"] = data["key_concepts"][0]["term"].upper()
    with pytest.raises(ValueError, match="duplicate key concept terms"):
        parse_ai_notes(data, ["DOM"])


def test_duplicate_terms_and_counts():
    notes = NotesContent(summary=" ".join(["w"] * 90), takeaways=["a", "b"], revision_notes="",
                         key_concepts=[])
    problems = rule_problems(notes)
    assert "needs 3-8 key concepts" in problems and "needs 3-5 takeaways" in problems
    assert "revision notes are empty" in problems


def test_unknown_topic_falls_back_to_the_first_lesson_topic():
    assert match_topic("Something else", ["Arrays", "DOM"]) == "Arrays"
    assert match_topic("anything", []) is None


@pytest.mark.parametrize("topics, subject, expected", [
    (["Variables"], "javascript", "Variables"),
    (["Functions"], "python", "pythonFunctions"),          # Python variant, like the frontend
    (["Functions"], "javascript", "Functions"),
    (["Unknown topic"], "general", "Practice"),
    ([], "general", "Practice"),
])
def test_sample_notes_mirror_the_frontend(topics, subject, expected):
    notes = sample_notes(topics, subject)
    source = SAMPLES[expected] if expected == "pythonFunctions" else SAMPLES["byTopic"][expected]
    assert notes.summary == source["summary"]
    assert [c.term for c in notes.key_concepts] == [c["term"] for c in source["keyConcepts"]]
    assert all(c.topic == (topics[0] if topics else None) for c in notes.key_concepts)
    assert rule_problems(notes) == []     # every sample note meets the F2 rules


def test_every_sample_note_meets_the_f2_rules():
    for name, base in [*SAMPLES["byTopic"].items(), ("python", SAMPLES["pythonFunctions"])]:
        assert 80 <= word_count(base["summary"]) <= 150, name
        assert 3 <= len(base["keyConcepts"]) <= 8 and 3 <= len(base["takeaways"]) <= 5, name


def test_replace_section_keeps_everything_else():
    old = sample_notes(["Variables"], "javascript")
    new = sample_notes(["DOM"], "javascript")
    mixed = replace_section(old, new, "takeaways")
    assert mixed.takeaways == new.takeaways and mixed.summary == old.summary
    assert replace_section(old, new, "all") == new


def test_ai_input_with_and_without_transcript():
    with_text = ai_input("Loops", ["Explain loops"], ["Loops"], "beginner", "transcript...")
    assert with_text["transcript_excerpt"] == "transcript..." and "description" not in with_text
    without = ai_input("Loops", [], ["Loops"], "beginner", None, "About loops")
    assert without["description"] == "About loops" and "No transcript" in without["note"]


def test_clean_text_removes_control_characters():
    assert clean_text("  a\x00b\x1bc\nd\te  ") == "abc\nd\te"


@pytest.mark.parametrize("markdown, forbidden", [
    ("<script>alert(1)</script>", "<script"),
    ("[click](javascript:alert(1))", 'href="javascript'),
    ('<img src=x onerror="alert(1)">', "<img"),
    ("[x](data:text/html;base64,PHNjcmlwdD4=)", 'href="data'),
])
def test_markdown_is_sanitized(markdown, forbidden):
    assert forbidden not in render_markdown(markdown)


def test_markdown_keeps_safe_formatting():
    html = render_markdown("## Heading\n\n- **bold** and `code`\n\n[docs](https://example.com)")
    assert "<h2>Heading</h2>" in html and "<strong>bold</strong>" in html
    assert '<a href="https://example.com" rel="noopener noreferrer">docs</a>' in html
