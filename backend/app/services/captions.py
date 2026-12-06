"""Transcripts the learner provides: pasted text or a caption file (.srt / .vtt). Pure functions.

Why: YouTube blocks transcript requests from cloud servers (production blocker B6), so on the
deployed backend AI notes could only use a lesson's title and description. A learner who has
the transcript (copied from YouTube's "Show transcript", or a caption file) can now give it to
the notes generator directly, for full-confidence notes.

The text is UNTRUSTED like any transcript: after parsing it goes through the same
`clean_transcript()` as YouTube's (control characters dropped, length capped) and is sent to the
AI as JSON data, never as instructions. It is never stored in the shared per-video transcript
cache, so one learner's text can't reach another learner's notes.

Formats:
- SubRip (.srt): numbered cues, "00:00:01,000 --> 00:00:04,000" timing lines, text.
- WebVTT (.vtt): "WEBVTT" header, optional NOTE / STYLE / REGION blocks, optional cue
  identifiers, "00:01.000 --> 00:04.000 align:start" timing lines with settings, and inline tags
  such as <v Speaker>, <c.yellow>, <i> and karaoke timestamps <00:00:01.500>.
- Anything else is treated as plain text (a pasted transcript).
YouTube's automatic captions repeat each line in the next cue; consecutive duplicates are kept
once.
"""

import html
import re

_TIMING = re.compile(
    r"^\s*(?:\d{1,2}:)?\d{1,2}:\d{2}[.,]\d{1,3}\s*-->\s*(?:\d{1,2}:)?\d{1,2}:\d{2}[.,]\d{1,3}.*$")
_CUE_NUMBER = re.compile(r"^\s*\d+\s*$")
_TAG = re.compile(r"<[^>]{0,200}>")
_VTT_BLOCK = re.compile(r"^(NOTE|STYLE|REGION)(\s|$)")
# Pasted YouTube transcripts often start lines with a time stamp: "0:05 hello" / "1:02:03 text".
_LEADING_STAMP = re.compile(r"^\s*(?:\d{1,2}:)?\d{1,2}:\d{2}\s+")
_BARE_STAMP = re.compile(r"^\s*(?:\d{1,2}:)?\d{1,2}:\d{2}\s*$")

# A transcript shorter than this can't support 80–150-word notes (FR-2.1) from its content.
MIN_WORDS = 50


def looks_like_captions(text: str) -> bool:
    head = text.lstrip("﻿ \t\r\n")[:20]
    return head.startswith("WEBVTT") or any(_TIMING.match(line) for line in text.splitlines()[:40])


def caption_text(text: str) -> str:
    """SRT / WebVTT / pasted transcript → plain spoken text, one line per caption line."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").lstrip("﻿")
    captions = looks_like_captions(text)
    lines: list[str] = []
    skip_block = False
    raw_lines = text.split("\n")
    for index, raw in enumerate(raw_lines):
        line = raw.strip()
        if not line:
            skip_block = False                    # blocks end at a blank line
            continue
        if skip_block:
            continue
        if captions:
            if _TIMING.match(line):
                continue
            if line.startswith("WEBVTT") or _VTT_BLOCK.match(line):   # header metadata too
                skip_block = True
                continue
            following = raw_lines[index + 1] if index + 1 < len(raw_lines) else ""
            if _CUE_NUMBER.match(line) or _TIMING.match(following):
                continue                          # SRT cue number / WebVTT cue identifier
        elif _BARE_STAMP.match(line):
            continue                              # "0:05" on its own line (YouTube panel copy)
        line = _LEADING_STAMP.sub("", line)
        line = html.unescape(_TAG.sub("", line)).strip()
        if line and (not lines or lines[-1] != line):
            lines.append(line)
    return "\n".join(lines)


def transcript_problem(text: str) -> str:
    """'' when the parsed transcript is usable, else a reason (FR-2.1 needs enough content)."""
    words = len(text.split())
    if words < MIN_WORDS:
        return f"The transcript has {words} words; at least {MIN_WORDS} are needed for notes."
    return ""
