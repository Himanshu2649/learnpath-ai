"""Learner-provided transcripts: .srt / .vtt / pasted text → plain text (app/services/captions)."""

from app.services.captions import MIN_WORDS, caption_text, looks_like_captions, transcript_problem

SRT = """1
00:00:01,000 --> 00:00:04,000
Hello and welcome to the course.

2
00:00:04,500 --> 00:00:07,250
Today we learn about <i>variables</i> &amp; types.

3
00:00:07,250 --> 00:00:09,000
Today we learn about <i>variables</i> &amp; types.
"""

VTT = """﻿WEBVTT - lesson one
Kind: captions

NOTE This is a comment
that spans two lines

STYLE
::cue { color: yellow }

intro
00:00.000 --> 00:02.500 align:start position:10%
<v Asha>Variables store values.</v>

00:02.500 --> 00:05.000
<c.yellow>Use</c> <00:00:03.000>const by default.
"""


def test_srt_drops_numbers_timing_tags_and_repeated_lines():
    assert caption_text(SRT) == ("Hello and welcome to the course.\n"
                                 "Today we learn about variables & types.")


def test_vtt_drops_header_blocks_identifiers_settings_and_inline_tags():
    assert caption_text(VTT) == "Variables store values.\nUse const by default."


def test_windows_line_endings_and_detection():
    assert caption_text(SRT.replace("\n", "\r\n")).startswith("Hello and welcome")
    assert looks_like_captions(SRT) and looks_like_captions(VTT)
    assert not looks_like_captions("Just a pasted paragraph about loops.")


def test_pasted_youtube_panel_text_loses_its_time_stamps():
    pasted = "0:00\nHello everyone\n0:05\nloops repeat work\n1:02:03 the end"
    assert caption_text(pasted) == "Hello everyone\nloops repeat work\nthe end"


def test_plain_text_keeps_numbers_that_are_content():
    text = "In 2024 there were 3 releases.\n42"
    assert caption_text(text) == text


def test_markup_in_captions_stays_text_never_html():
    out = caption_text("1\n00:00:01,000 --> 00:00:02,000\n<script>alert(1)</script>Hi &lt;b&gt;")
    assert "<script>" not in out and out.endswith("Hi <b>")   # unescaped later: sent as JSON data


def test_minimum_length():
    assert transcript_problem(" ".join(["word"] * MIN_WORDS)) == ""
    assert transcript_problem("too short") == (
        f"The transcript has 2 words; at least {MIN_WORDS} are needed for notes.")
