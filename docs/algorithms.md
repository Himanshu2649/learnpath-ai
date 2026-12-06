# Algorithms and rules

Every PRD rule is implemented twice, as pure functions: in `src/domain.js` (demo mode, and
connected-mode display) and in `backend/app/services/` (the server's source of truth). Shared
fixtures generated from the JavaScript (`backend/scripts/generate_parity_fixtures.mjs`) are run
through the Python versions in the backend tests, so the two can't drift. Shared thresholds live
in `RULES` (`src/domain.js`) and `backend/app/services/rules.py`. Rounding always uses
JavaScript's `Math.round` (halves up; `rules.js_round` in Python, whose own `round()` would round
12.5 to 12).

| Rule | Frontend | Backend |
|---|---|---|
| Study estimate, completion, remaining time | `estimate`, `progress`, `remaining`, `duration` | `progress_service.py` |
| Active days and streaks | `streaks` | `streak_service.py` |
| Quiz score | `scoreQuiz` | `scoring_service.py` |
| Topic performance | `topicPerformance` | `topic_performance.py` |
| Adaptive question selection | `selectQuestions` | `quiz_generator.select_questions` |
| Learning-path order, prerequisites | `generatePath`, `prerequisiteViolations`, `removeBrokenPrerequisites` | `path_generator.py`, `path_structure.py` |
| Study planner | `validatePlan`, `schedule`, `planHealth` | `planner_service.py` |

## F1 — Paths and estimates
- **Estimate:** video minutes × **1.5** (beginner) / **1.25** (intermediate) / **1.1**
  (advanced), plus **5 minutes** when the lesson has practice tasks. Unknown video length counts
  as 10 minutes and is labelled.
- **Completion:** completed ÷ (total − skipped), rounded; zero eligible lessons → 0 %.
- **Prerequisites:** a lesson can't come before one of its prerequisites. A reorder that would
  break that is refused or, with confirmation, accepted with the broken links removed.

## F2 — Notes
- AI notes must pass FR-2.1–2.5: summary 80–150 words, 3–8 key concepts, 3–5 takeaways,
  Markdown revision notes, 0–3 practice tasks; concepts are tagged with one of the lesson's
  topics (unknown → the first).
- **Learner-provided transcripts** (`backend/app/services/captions.py`): `.srt` / `.vtt` /
  pasted text → plain text. WebVTT headers and NOTE/STYLE/REGION blocks, SRT cue numbers,
  WebVTT cue identifiers (a line directly before a timing line), timing lines (with cue
  settings), inline tags (`<v>`, `<c>`, `<i>`, karaoke times) and leading time stamps of
  pasted YouTube text are removed; entities are decoded; consecutive duplicate lines (YouTube's
  rolling captions) are kept once. The result is cleaned like a fetched transcript (control
  characters dropped, whitespace collapsed, cut at a word boundary to `TRANSCRIPT_MAX_CHARS`)
  and must have **≥ 50 words**.
- **Revision-note Markdown** (`markdown()` in `src/components.js`): every line is escaped first;
  then only `**bold**`, `` `code` ``, `#`/`##` headings and `-`/`*` list items become markup, and
  consecutive list items become one `<ul>`.

## F3 — Progress
- **Active day:** ≥ **10** study minutes, or a lesson completed, or a quiz attempted, on the
  learner's local calendar date (their stored time zone). Streaks may end yesterday.
- Timer sessions under **1 minute** are discarded. Daily goal default **30**, range **10–240**.

## F4 — Quizzes
- **Score** = correct ÷ total; unanswered counts as incorrect.
- **Topic status** from the **last three attempts containing the topic**, needing **≥ 3
  answered questions**: Weak **< 60 %**, Needs review **60–79 %**, Strong **≥ 80 %** (classified
  before display rounding).
- **Adaptive difficulty:** start at 1; after an attempt ≥ 80 % go one harder, < 50 % one easier
  (1–3).
- **Adaptive mix** (`select_questions`): questions sorted by closeness to the target difficulty,
  then ~**50 %** from weak/needs-review topics, ~**30 %** from the three most recently completed
  lessons' topics, the rest mixed review. Topic, lesson and module practice simply filter.

## F5 — Planner
- Validation: a start date, a deadline on or after it, 0–1,440 minutes per weekday and study
  time on at least one weekday.
- **Schedule:** remaining lessons in path order (each followed by its 15-minute revision tasks)
  are packed as **whole tasks** into each day's availability, never before a prerequisite. A
  task longer than any day is placed alone and flagged *Long session*. Done and skipped tasks
  are kept; a rebuild starts from today.
- **Health:** tasks after the deadline → *At risk*, with remedies computed from the shortfall:
  extra minutes per study day, a later deadline, or the minutes to skip. The daily goal never
  silently limits the planner's separately entered availability.

## AI generation pipeline
`backend/app/ai/generation.py` `ai_or_fallback(provider, task, data, parse, fallback)`:
1. No provider (mock mode, or no key) → the rule-based/sample result, `source: "sample"`.
2. Call the model with the task's system prompt (`backend/app/ai/prompts/*.md`) and the input
   as **JSON data** (titles, transcripts and goals are never treated as instructions).
3. Check the JSON against the task's schema, then the PRD rules (`parse`). Any failure, timeout
   or provider error → the fallback, with `fallback_reason` (`timeout`, `schema_mismatch`,
   `rule_violation`, …). The response always says which source was used.
