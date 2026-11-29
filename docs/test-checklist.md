# QA test checklist — LearnPath AI (Learning Atlas)

Audit date: 2026-11-28 · Scope: PRD v0.3 §6, §7 (F1–F5), §12, §13 · Source audited: `src/` as uploaded.

## How this was tested

- **Unit tests:** `tests/domain.test.js` and `tests/storage.test.js` were run through an in-browser runner that stands in for `node:test` and `node:assert`. Result: **41 / 41 pass** (38 existing + 3 new regression tests). You still need to run `npm test` under Node to confirm.
- **Interaction audit:** a scripted harness loaded the real modules (`domain → data → store → components → views → app`) with in-memory storage. It drove every route, button (`data-action`) and form through real DOM clicks and submit events, then checked both the DOM and `state`. About 90 checks in total.
- **Responsive sweep:** 15 views × 320/375/768/1440 px in fixed-width frames, using Bootstrap 5.3.3 and `styles.css`. Each frame checked `scrollWidth ≤ clientWidth` and that the modal fits. Result: **60 / 60 have no horizontal overflow** (evidence: `screenshots/qa-responsive-sweep.png`).
- **Not done here:** Playwright/Lighthouse, a manual keyboard pass, a `vite build`, and git commits. See "Remaining" below.

## Bug report

| # | Page / element | Expected | Actual (before fix) | Severity | Status |
|---|---|---|---|---|---|
| 1 | Learning path → **Regenerate whole path**, goal wizard re-build, lesson/module regenerate. Affects any course outside the JS, design or Python templates that has a course video URL | Regeneration keeps one stable ID per lesson | Every new lesson matched the *first* old lesson with the same URL. A 9-lesson path ended up with **1 unique ID**. Completing, deleting, locking and planning then affected all 9 lessons at once, and the planner produced duplicate tasks | **Blocker** | Fixed (`domain.generatePath`) + test |
| 2 | Study planner → Reschedule / recalculate | No duplicate tasks | Duplicate tasks appeared for courses hit by #1 | Major (caused by #1) | Fixed by #1 |
| 3 | Dashboard → "Your current explorations" | A newly created course appears on the dashboard | Always `courses.slice(0,3)`, so the 4th and later courses never appeared | Minor | Fixed (`views.dashboard`). The seed (≤3 courses) still renders exactly as before. With more courses, the "continue" course comes first, then the newest |
| 4 | Lesson/planner → **Skip** when no plan has been generated | Skipping only updates progress | `setSkipped` silently generated a whole study plan | Minor | Fixed (`domain.setSkipped`) + test |
| 5 | Progress → **Delete study log** | Removes that log's own history entry | Removed the first "session" history entry with the same date and course. With two logs on one day, it could remove the wrong entry | Minor | Fixed. `logSession` now links `history.sessionId`; older data falls back to matching date + course + title. Test added |

No calculation bugs were found in progress %, streaks, scoring, topic classification, estimates or planner packing. The existing tests already cover the PRD rules for these, and all of them passed again.

## Part 1 — Interaction audit

### Dashboard / Overview
- [x] Create a course → form opens, validation works (empty → 3 field errors; bad URL rejected), saves and opens course details, appears on the dashboard *(after fix #3)* and in My courses
- [x] Sidebar nav: all 6 items plus Settings route correctly; `aria-current` set on the active item
- [x] Continue learning → opens `nextLesson()` of the first course that has one
- [x] Course cards → open course details; card % equals `progress()`
- [x] Search/filters → "No courses match your search." with Clear filters; status filter count correct
- [x] "On your horizon" / "Open study planner" → `#/planner`
- [x] Daily goal edit: 5 rejected ("Use a value of at least 10."); 45 saved and the ring updates immediately
- [x] Shishpal companion card: adaptive 3D/PNG (see README "Shishpal companion"). Unit tests in `tests/shishpal.test.js`. Profiles, slow/offline network, no WebGL, load failure and retry, reduced motion, hidden tab, off-screen pause, and dispose-and-restore were verified in headless Chrome

### Course create/edit
- [x] Required title/subject/description and secure YouTube/Vimeo URL validated with specific messages
- [x] Edit form pre-fills; save persists to storage
- [x] Changing the level re-estimates unlocked lessons (e.g. 20 → 16 min Beginner → Advanced) and offers a recalculation
- [x] Delete → confirm dialog; removes the course's lessons, sessions, history, attempts, plan tasks and revisions; resets the planner course filter; other pages still render

### Learning path (F1)
- [x] Goal wizard (3 steps): short objective rejected; past target date rejected; known topics, level and weekly time saved
- [x] Generate → 3 modules / 9 lessons in ~70 ms with minutes, objectives and prerequisites
- [x] Known topics → "Suggested skip" markers (never auto-skipped); accepting updates remaining time
- [x] Add / edit / remove lesson and module; up/down buttons; drag-and-drop handler present
- [x] Prerequisite-order warning shown; Cancel restores the original order
- [x] Lock/unlock; a locked item refuses regeneration; module regenerate works
- [x] Whole-path regenerate asks for confirmation, keeps completion (by URL) and now keeps unique IDs *(fix #1)*

### Lesson view (F2)
- [x] Video link opens in a new tab (https only)
- [x] Notes: summary, key concepts, takeaways, revision notes, practice tasks
- [x] Edit notes → "Edited" badge; persists after reload
- [x] Regenerating edited notes asks for confirmation; previous version kept; Undo restores it once (button then disappears)
- [x] No-transcript lesson → both fallbacks present (write your own notes / lower-confidence sample from title)
- [x] Timer start/pause/stop; under 1 minute → "Session under 1 minute discarded."; 2.5 min session saved
- [x] Manual time log add and delete
- [x] Mark complete → status persists, matching plan tasks set to `done`, today counts as active
- [x] Take lesson quiz → lesson-scoped practice starts

### Progress (F3)
- [x] Completion, completed/remaining, today/week/all-time study time, daily goal, current and longest streak, 7-day chart **with table alternative**, recent history
- [x] Goal change updates immediately and persists
- [x] Streak rules (10 min / lesson / quiz; gap resets current, keeps longest): unit tests pass

### Quizzes (F4)
- [x] Bank questions have ≥2 options and a valid answer index
- [x] Unanswered → confirm dialog first; then scored as correct ÷ total (3 of 10 → 30%); per-question explanations on results
- [x] Double submission blocked (same draft ID can't be stored twice; draft cleared)
- [x] Topic labels Weak <60 / Needs review 60–79 / Strong ≥80 / "Not enough data" <3 answered (unit tests + UI)
- [x] Weak topics → focused practice and "Add revision to plan" (creates a `Revise:` task after the source lesson)
- [x] Adaptive mix and difficulty shift: unit tests pass
- [x] Attempt history persists after reload

### Study planner (F5)
- [x] Deadline before start rejected; all-zero week rejected
- [x] Generate respects lesson order and prerequisites (no task before its prerequisite)
- [x] Today and Week views; tasks link to lessons
- [x] Past planned task becomes **Missed**; Reschedule leaves no missed tasks, no duplicates, no losses
- [x] "I already know this" skip removes the task and drops the lesson from the % denominator (38% → 42%); reversible
- [x] Recalculation keeps completed tasks (unit tests)
- [x] Infeasible deadline → "At risk", shortfall and finish date, with three options: increase daily time / extend deadline / skip known content
- [x] Completing a lesson anywhere marks its task Done
- [x] Health banner shows completed vs planned minutes

### Settings
- [x] Name, level, daily goal, weekly hours and show-practice-tasks persist. Hiding practice tasks removes them from the lesson view. ("View preference" is not a PRD requirement.)

## Part 2 — Persistence & data integrity
- [x] A fresh store instance loading saved storage produces state identical to the live state
- [x] Storage writes use try/catch; a simulated quota error shows the storage banner and an error toast, never a success toast; Retry saves
- [x] Deleting a course leaves no orphans; dashboard, planner, progress and quizzes render
- [x] v1/flat legacy migration: unit test passes

## Part 3 — UI states (PRD §12)
- [x] Empty: dashboard ("Your learning journey starts here."), planner, progress and quizzes each have their own empty state
- [x] Error + retry: view-level "A little detour." with "Try this view again"; storage error with Retry/Export
- [x] Success toasts; validation errors with highlighted fields and an error summary
- [x] No transcript; Not enough data; Plan at risk; Missed tasks with Reschedule; Timer running (persistent banner + `beforeunload` warning); No search results; Storage error
- [~] Loading/Importing/Generating: simulated and synchronous (boot state "Opening your learning atlas…"). The PRD allows this for the core demo

## Part 4 — Responsive & accessibility
- [x] 320 / 375 / 768 / 1440: no horizontal scroll on any of the 15 views, including the open mobile menu and the modal
- [x] Planner week grid collapses to one column at ≤575 px
- [x] Up/down buttons as the drag alternative; native buttons and radios throughout
- [x] One `h1` per page, no skipped heading levels, no unnamed buttons/links, no unlabeled inputs (scripted check on 9 views)
- [x] Visible focus via a global `:focus-visible` outline, including quiz answer options; mobile menu traps Tab and closes on Esc
- [x] Topic status uses text labels, not color alone
- [ ] Manual keyboard tab-through and screen-reader pass still to do in a real browser

## Remaining
- Run `npm test` and `npm run build` under Node, and the Playwright scripts in `tests/browser-*.js`.
- Commits weren't made in this environment. Suggested messages:
  - `fix(path): keep lesson IDs unique when regenerated lessons share a video URL`
  - `fix(dashboard): show newly created courses in current explorations`
  - `fix(planner): don't create a plan when skipping without one`
  - `fix(progress): delete the history entry that belongs to the removed study log`
- Fresh phone and laptop screenshots per screen were not regenerated. Existing screenshots still match the UI, because the fixes don't change any layout.
