# Frontend → backend integration plan

Status: **plan only.** No frontend code has been changed. This was written from a read-only
review of `src/` (store.js, app.js, views.js, components.js, domain.js, data.js) and the
backend's real contracts (`docs/api-contracts.md`, Swagger at `/docs`).

## 1. How the frontend works today

| Concern | Today (frontend) | After integration |
|---|---|---|
| Persistence | One `state` object saved to `localStorage["learnpath:atlas:v3"]` by `save()` / `persist()` (≈ 40 calls in `app.js`) | Each action calls its API endpoint; the server is the source of truth |
| Sample data | `createSeed()` in `data.js` (courses, sessions, attempts, plan) | `POST /api/courses` + `generate-path`; demo account via `scripts/seed_demo.py` |
| Rules | `domain.js` (progress, streaks, scoring, topics, schedule, generatePath) | Same rules on the server (verified identical by parity tests); the frontend displays server results |
| Identity | `state.settings.name`, no login | Register / login, JWT in memory (see §4) |
| "Today" | Browser local date (`dateKey()`) | Learner's profile `timezone` (send `Intl.DateTimeFormat().resolvedOptions().timeZone` at register / profile save) |
| AI | None (sample notes, sample bank) | Groq when configured, same samples as fallback; responses carry `source` + `fallback_reason` |

## 2. Recommended approach

Add a small **API layer** without rewriting the UI:

1. `src/api/client.js`: a `fetch` wrapper that adds `Authorization: Bearer <token>`, sends
   JSON, parses the `{"error": {code, message, details}}` format, and throws a typed
   `ApiError(status, code, message, details)`.
2. `src/api/*.js`: one module per backend area (auth, courses, paths, notes, progress, quizzes,
   planner, tasks), each a thin function per endpoint.
3. `src/api/mappers.js`: convert backend snake_case responses into the shapes the views
   already use (table in §6), so `views.js` / `components.js` change as little as possible.
4. A feature flag (`VITE_API_URL`): if unset, keep today's localStorage mode, so the deployed
   GitHub demo keeps working unchanged until the backend is deployed.

## 3. Step-by-step order (each step shippable on its own)

| Step | Screens / actions in `app.js` | Endpoints |
|---|---|---|
| 1. Config + client | — | `GET /api/health` |
| 2. Auth | new login/register screen; sign-out in Settings | `POST /api/auth/register`, `/login` |
| 3. Profile & settings | `settings-form` (incl. the name field), `goal-edit`, goal wizard step 3 | `GET`/`PUT /api/me/profile` (optional `name`) |
| 3b. Move browser data (optional, once) | after the first login, if `localStorage['learnpath:atlas:v3']` exists: "Move your saved courses to your account?" | `POST /api/me/import-local-data` with `dry_run: true` (show `imported` + `skipped`), then without it; `409 already_imported` → hide the offer. Keep the local copy until the import succeeds |
| 4. Courses | dashboard, `course-form`, `course-delete`, search/filters (`course-filter`, `subject-filter`) | `GET /api/courses?q=&level=&subject=&status=`, `POST`/`PATCH`/`DELETE /api/courses/{id}`; card colour = `course.color` (omit on create: the server applies the same palette rule). After a level change, if `plan_needs_recalculation` → existing `promptRecalculation()` |
| 5. Path builder (F1) | `goal-form`, `path-regenerate`, `module-*`, `lesson-*` (add/edit/up/down/lock/delete/skip, `skip-reject`), `lesson-regenerate`, `module-regenerate` | `generate-path`, modules/lessons endpoints, `/regenerate`; reorder = `PATCH` with `position` / `module_id`; on `409 prerequisite_order` show the existing "keep order / undo" dialog and resend with `remove_broken_prerequisites: true` |
| 6. Playlist / video import | `import-form`; goal wizard "Use my video links" (`resources`) | playlist link → `POST /api/courses/{id}/import-playlist`; single video links (YouTube, or Vimeo with a title) → `POST /api/courses/{id}/import-videos` `{videos:[{url,title?,minutes?}]}`; both → poll `GET /api/tasks/{id}` (§5) |
| 7. Lesson + notes (F2) | lesson view, `notes-edit`, `notes-fallback`, `notes-regenerate`, `notes-undo` | `GET`/`PATCH /api/lessons/{id}/notes`, `POST …/generate-notes` (`409 no_transcript` → existing No-transcript panel; `409 confirmation_required` → existing confirm dialog, resend with `confirm: true`; undo = `PATCH {restore_previous: true}`) |
| 8. Timer + progress (F3) | `timer-*`, `manual-log`, `session-delete`, `lesson-complete`, progress view, dashboard tiles | `POST`/`GET`/`DELETE /api/study-sessions`, `PATCH /api/lessons/{id}` `{status}`, `GET /api/progress/summary?course_id=`, `/progress/activity?days=7` |
| 9. Quizzes (F4) | `quiz-start`, `quiz-topic`, `quiz-form` (submit), results, `trend-scope`, `revision-add` | `POST /api/lessons/{id}/generate-quiz` or `POST /api/courses/{id}/adaptive-quiz` (`{topic_id}` / `{module_id}`: AI-written when available; show the sample note when `fallback_reason` is set), `GET /api/quizzes/{id}`, `POST …/attempts` (generate `submission_key = crypto.randomUUID()` when the quiz opens; `409 unanswered_questions` → existing "submit anyway?" dialog with `allow_unanswered: true`), `GET …/attempts`, `GET …/topic-performance`, `GET …/recommendations` |
| 10. Planner (F5) | `planner-form`, `planner-recalculate`, `planner-reschedule`, `task-complete`, `task-skip`, `planner-today/week`, `week-prev/next`, `planner-focus-time`, `planner-extend` | planner `courseId: "all"` → `POST /api/study-plans` (combined, shared capacity); one course → `POST /api/courses/{id}/study-plan`; find plans after reload with `GET /api/study-plans`. A course is in at most one plan: on `409 course_in_other_plan` ask "Move this course's plan into All courses?" and resend with `move_existing_plans: true`; show `excluded_course_ids` as "planned separately"; `new_courses` in `recalculation_reasons` → the existing refresh prompt; `GET /api/study-plans/{id}?view=&date=` (each task has `course_id`; show `needs_recalculation` as the existing "Give your plan a refresh?" prompt), `PATCH /api/plan-tasks/{id}`, `…/reschedule-missed`, `…/revision-tasks` |
| 11. Clean-up | `demo-reset`, `export-data`, storage-error UI | Keep export as a client-side JSON download of API data; "reset" becomes "log out"/demo account |
| 12. CORS + deploy | — | Add the deployed origin to `CORS_ORIGINS` |

## 4. Authentication flow

> **Implemented in Phase 10B** (`src/api/session.js`, `src/api/auth.js`, `src/auth-views.js`,
> `src/app.js`): token in memory + sessionStorage (`learnpath:session`: token, expiry, public
> user record; never the password); restore on refresh by `GET /api/me/profile`; route guard
> (only `#/login` and `#/register` without a session, with `?next=` back to where you were);
> expiry timer + any rejected token → “Your session has ended”; logout/account switch clears
> the workspace, aborts requests and drops late responses (session epochs); a failed restore
> shows a retry screen, never demo data. Until 10C–10H, connected mode refuses the actions
> that aren't connected yet instead of changing data that would only live in the tab.

1. **Register / login:** the response is `{access_token, expires_in, user}`.
2. **Where the token lives:** keep it in memory, plus `sessionStorage` if staying logged in across a reload matters. Avoid `localStorage` for tokens, because any injected script could read it.
3. **Every request** sends `Authorization: Bearer <token>`.
4. **On `401`** (expired or invalid token): clear the token and show the login screen, keeping the current route so the user returns to it.
5. **Roles:** `user.role` is `learner` or `tutor`. Show "Share with learners" only to tutors. On a shared course (`access: "shared"`), hide every edit control and keep only progress actions.
6. **No refresh tokens yet:** a 60-minute token means logging in again after it expires. Show a friendly prompt.

## 5. Background task polling (playlist import)

> **Implemented in Phase 10C** (`src/api/courses.js` `pollTask`, `src/course-actions.js`): the
> same 1 s → ×1.5 → 5 s backoff; polling runs only while the import screen is open (resumes on
> return), stops on logout / account switch, ignores answers for another task or account, gives
> up after 10 minutes; `409 import_in_progress` joins the running task; failures show the
> reason and **Try again**. After success the course is re-read from the server.

```js
const { task_id, status_url } = await api.importPlaylist(courseId, url, { confirm });
let delay = 1000;
for (;;) {
  const task = await api.get(status_url);
  if (task.state === "succeeded") return showImportResult(task.result);   // imported, skipped[]
  if (task.state === "failed") return showImportError(task.error, task.result?.error_code);
  await sleep(delay);
  delay = Math.min(delay * 1.5, 5000);          // back off; stop polling when the view closes
}
```

- **While the import runs:** show "Processing your playlist…" (PRD §12) and disable the Import button.
- **Duplicate imports:** a second click while one is running gets `409 import_in_progress`, whose `details.task_id` can be polled instead.
- **After a server restart:** an interrupted task reports `failed` with error `"Interrupted"`. Offer "Try again".
- **When it's done:** reload `GET /api/courses/{id}` and show `result.skipped` (position, title, reason) in a "skipped videos" list.

## 5b. Smart Notes (implemented in Phase 10D)

`src/api/notes.js` + `src/notes-actions.js`: notes load when a lesson opens (cancelled when you
open another), `404 notes_not_found` = “No notes yet”; generation is one request per lesson at a
time; `409 confirmation_required` → the existing “Replace your edited notes?” dialog → resend with
`confirm`; `409 no_transcript` → the existing No-transcript panel with the reason and the
lower-confidence option; undo = `PATCH {restore_previous: true}` (one step, as the backend keeps
one previous version). Labels follow `source` + `low_confidence` only — sample fallback notes are
never shown as AI. Revision notes are rendered from Markdown by the existing escape-first
`markdown()`; the server's `revision_notes_html` is not inserted.

## 5c. Progress, timer and streaks (implemented in Phase 10E)

`src/api/progress.js` + `src/progress-actions.js` + `src/server-metrics.js`: every dashboard and
progress number comes from `GET /api/progress/summary` / `activity` (cached per scope, refreshed
after each change, "—" until loaded); the browser computes no F3 metric in connected mode. The
timer counts `elapsed + (now − startedAt)` (no drift), pauses bank time, a 30 s local checkpoint
and `pagehide` freeze keep a refreshed timer honest (restored paused), and saves send a
`submission_key` so a retry can't double-count; an unsaved session stays in a banner with
Try again / Discard. Completion and skip use `PATCH /api/lessons/{id}` (un-skip restores
`previous_status`).

## 5d. Quizzes and weak topics (implemented in Phase 10F)

`src/api/quizzes.js` + `src/quiz-actions.js`: lesson quizzes via `generate-quiz` (AI from notes /
transcript, else the bank), mixed practice via `adaptive-quiz` (always selected), module / topic
practice via `adaptive-quiz` (AI-written when notes or cached transcripts exist, else selected); the
quiz page says which. Questions arrive without answers. The open quiz (answers + its
`submission_key`) is kept for the tab; the server scores; a retry after a timeout answers
`409 already_submitted` → the app reads `GET /api/quiz-attempts/{id}` and shows it (no second
attempt). Topic labels, the score trend and recommendations come from `topic-performance` /
`recommendations` (no browser calculation); practice buttons carry the server's `topic_id`.
“Add revision to plan” appears only when the server offers `add_to_plan` (planner: 10G).

## 5e. Study planner (implemented in Phase 10G)

`src/api/planner.js` + `src/planner-actions.js`. On entering the planner or the dashboard the app
reads every plan (`GET /api/study-plans`, then each `GET /api/study-plans/{id}`); their tasks
feed the planner and "On your horizon". "Plan for" a course → `POST /courses/{id}/study-plan`;
"All courses" → `POST /study-plans` (`course_ids: null` when every course is ticked, else the
ticked ones in order). A course with its own plan is never moved silently: `excluded_course_ids`
or `409 course_in_other_plan` → a confirm dialog → `move_existing_plans: true`. Recalculate
resends the plan's own settings; task buttons → `PATCH /plan-tasks/{id}` (then the lesson and
dashboard refresh); "Reschedule missed" and "Add revision to plan" (the server's `add_to_plan`)
use their endpoints; "Remove this plan" → `DELETE`. Health, shortfall, options, missed tasks
and "today" are the server's; connected mode never runs the demo's `schedule()` or `tickDay()`.

## 5f. Moving demo data into an account (implemented in Phase 10H)

After login, `importUi.detect()` reads (only reads) `learnpath:atlas:v3`, or the older demo keys
converted with the demo's own `migrateLegacy()`. If there's learning data, the dashboard offers
"Review import", which leads to the Settings panel; a chosen export file works the same way.
"Check what will be imported" sends `dry_run: true` and shows the server's counts and
`skipped` reasons (plan tasks, revisions and planner settings aren't imported). The account's
settings are shown next to the browser's, with an unticked "Also replace my profile settings".
Confirm → `POST /api/me/import-local-data` (one transaction, once per account). A timeout shows
"try again"; a retry that finds it saved gets `409 already_imported`, which is shown as done.
On success, courses, profile (if replaced), progress, quizzes and plans reload. The browser copy
stays until the learner removes it (confirm dialog; demo keys only, never the login).

## 6. Data shape differences (frontend → backend)

| Frontend field | Backend field | Notes |
|---|---|---|
| `course.difficulty` (`"Beginner"`) | `course.level` (`"beginner"`) | lower-case enum |
| `course.color` | `color` | same palette values |
| `course.goal`, `course.resources`, `course.video` | — | goal lives in the **profile**; video links are imported as lessons (`import-videos`) |
| `lesson.video` | `video_url` | |
| `lesson.minutes` | `duration_minutes` | `duration_unknown` replaces `unknownDuration` |
| `lesson.topicIds` (names) | `topics` (names, sorted) | topic **IDs** appear in notes/quizzes (`topic_id`) |
| `lesson.prerequisites` | `prerequisite_ids` | |
| `lesson.status`, `completedAt`, `suggestedSkip` | `status`, `completed_at`, `suggested_skip` | **per user** on the server |
| `lesson.notes` (embedded) | separate `GET /api/lessons/{id}/notes` | `revisionNotes` → `revision_notes` (+ ready-made `revision_notes_html`); `keyConcepts` → `key_concepts`; `editedAt` → `edited_at` + `is_edited`; `previousVersion` → `can_undo` |
| `settings.dailyGoal` | `daily_goal_minutes` | |
| `settings.weeklyHours` | `weekly_minutes` | × 60 |
| `settings.availability` `{0: …, 6: …}` (Sun = 0) | `availability` `{"mon": …, "sun": …}` | map indexes to names |
| `settings.name` | `user.name` / profile `name` | change it with `PUT /api/me/profile` `{…, name}` |
| `settings.level`, `showPracticeTasks` | profile `level`, `show_practice_tasks` | |
| `sessions[]` | `GET /api/study-sessions` | `source` same values |
| `history[].type` `lesson` / `session` / `quiz` / `plan` | `lesson_completed` / `session_logged` / `quiz_submitted` / `plan_rescheduled` | `date` → `local_date` |
| `attempts[].topics` keyed by topic name | `topic_results[]` with `topic_id` + `topic` | |
| quiz `answer` index (number) | `correct_answer` (text) shown only after submitting | submit the index as a JSON number |
| `planner` `{startDate, deadline, courseId: "all"}` | combined plan (`POST /api/study-plans`, `combined: true`) | `courseId: <id>` → the course's own plan |
| `plan[].minutes`, `longSession` | `planned_minutes`, `long_session` | |
| health `"On track"` | `health: "on-track"`, `health_label: "On track"` | use the label |
| Derived values (progress %, streak, plan health) | returned by the server | stop recomputing locally; keep `domain.js` only for the offline demo mode |

## 7. Errors and loading states

Map backend responses onto the PRD §12 states the UI already has:

| Response | UI |
|---|---|
| request in flight | spinner / skeleton; disable the trigger button (Generating state) |
| `401` | login screen (Unauthorized) |
| `403` | "This shared course is read-only" toast |
| `404` | existing not-found view |
| `409 confirmation_required` | existing confirm dialog → resend with `confirm: true` |
| `409 prerequisite_order` | existing keep-order/undo dialog (list from `details`) |
| `409 no_transcript` | existing No-transcript panel (both fallback buttons) |
| `409 unanswered_questions` | existing "submit anyway?" dialog |
| `409 already_submitted` / `import_in_progress` | reuse the existing attempt / task (`details`) |
| `409 already_imported` | browser data was already moved: hide the import offer |
| `409 course_in_other_plan` | "This course has its own plan — move it into All courses?" → resend with `move_existing_plans: true` |
| `422 validation_error` | inline field errors from `details[].loc` + `msg` |
| `429 rate_limited` | "Please wait N seconds" from `details.retry_after_seconds` |
| `502` / network failure | Generation failed: offer retry or manual editing |
| `source: "sample"` + `fallback_reason` | small note "AI unavailable, showing sample content" |
| `low_confidence: true` | "Generated from title & description" label (already exists) |

## 8. Gaps found during the Phase 8 review — all resolved in Phase 9

| # | Gap | Resolution (Phase 9) |
|---|---|---|
| G1 | No endpoint to change the display name | ✅ optional `name` on `PUT /api/me/profile` |
| G2 | Frontend plans **all courses together** | ✅ combined plan `POST /api/study-plans` (shared daily capacity, course-by-course queue, stored membership, one plan per course, move with history); per-course plans unchanged |
| G3 | Individual video links and Vimeo | ✅ `POST /api/courses/{id}/import-videos` (YouTube metadata read; Vimeo with a title); hand-made Vimeo lessons via `POST /lessons` |
| G4 | Course `color` | ✅ `courses.color`, same palette and default rule |
| G5 | Migrating existing localStorage data | ✅ `POST /api/me/import-local-data` (dry run, one-time, all-or-nothing) |

Still client-side by design: the running timer, quiz/goal drafts, toasts and dialogs. Plan tasks
from the browser aren't imported; the learner builds a new plan (one click with the imported
planner dates).

## 9. Verification checklist for the integration phase

- [ ] With `VITE_API_URL` unset, the current demo behaves exactly as today (`npm test` passes).
- [ ] With it set, every PRD §19 core checklist item works against the API on phone and laptop widths.
- [ ] Refreshing any screen shows the same numbers (server-derived).
- [ ] Token expiry, 403/404, 409 dialogs, 422 field errors and 429 waits are all visible.
- [ ] Playlist import polling stops when leaving the view and resumes cleanly.
- [ ] The deployed origin is in `CORS_ORIGINS`; no API key or secret is in frontend code.
- [ ] Browser-data import: dry run shows counts and skipped items; the real import shows the same
      courses, colours, statuses, sessions and quiz history; a second try is refused; the local
      copy is only cleared after success.
- [ ] Combined planner ("all courses") and single-course planner both match today's screens.
