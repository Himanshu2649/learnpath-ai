# LearnPath AI (Shishpal) — Final Project Audit

**Audit date:** 2026-12-07 · **Branch:** `feature/backend` @ `ed8d2af` (clean tree, up to date with
`origin/feature/backend`) · **`main`:** `77f97c7` (untouched; 288 files / ~45k lines behind) ·
**Staging live:** backend `2c85adc` (`/api/health` → `{"status":"ok","ai":"groq","commit":"2c85adc"}`).

**Scope:** audit only. No code, configuration, credentials, environment variables, database records
or Git history were changed. Nothing was committed, pushed, merged or deployed. **No Groq or
YouTube calls were made.** The only file written in the repository is this report.

### Evidence legend

| Tag | Meaning |
|---|---|
| **[RUN]** | Executed by this audit on 2026-12-07 (command and result given) |
| **[CODE]** | Read in the source by this audit (file:line given) |
| **[CI]** | GitHub Actions result read from the public API by this audit |
| **[LIVE]** | Read-only HTTP request to staging/demo by this audit |
| **[DOC]** | Claimed in project docs, *not* re-verified by this audit (dashboards, real Groq/YouTube runs, browsers) |
| **[ASSUMED]** | Inference; no direct evidence |

---

## 0. Update 2026-12-07 (master completion run; supersedes the matching rows below)

| Area | Was (2026-12-06) | Now | Evidence |
|---|---|---|---|
| Shishpal | Keyword rules, "hey" → lesson tip | **Conversational AI (Groq), staging-verified**: 6 real calls, accurate personal answers; labelled offline helper | `docs/shishpal.md`, `docs/master-completion-plan.md` |
| BUG-1 / S1, S2 | Self-assigned tutor; no sign-up limit | Resolved in Phase A | `docs/phase-a-progress.md` |
| BUG-2 | Markdown lists as paragraphs | Resolved | `src/components.js` |
| BUG-3 | Export of browser cache in connected mode | Resolved: `GET /api/me/export` (includes chats) | `backend/app/api/routes/account.py` |
| BUG-4 | README out of date | Resolved (README refreshed, env tables) | `README.md` |
| Password reset | Missing | **Feature-complete with mock email**: real email needs a provider decision; migration `0010` pending on Neon | `docs/password-reset.md` |
| Transcripts | Paste/upload | Plus encoding detection (UTF-8±BOM, UTF-16, Windows-1252) | `src/notes-actions.js` |
| Browser / E2E | Not re-run | **Headless Chrome** (playwright-core + installed Chrome): staging Shishpal flow; local pass over 14 signed-in views + 5 sign-in views at 1440/390 px | see below |
| Accessibility | — | axe-core WCAG 2.1 A/AA on 33 view×width runs: **0 violations** except the decorative, `aria-hidden` "01" numeral (contrast 1.72; WCAG 1.4.3 exempts decoration; kept for the visual identity) | `scratchpad` run, recorded in the plan |
| Layout | — | No horizontal overflow at 390 px on any view; one `h1` per view; no page errors | same |
| Dependencies | npm 0, pip-audit clean | Still npm 0, pip-audit "no known vulnerabilities" | 2026-12-07 |
| Performance | PF-1 cold start | Unchanged. Sign-in page DOMContentLoaded ~0.5 s on staging; 3D renderer chunk (168 kB gz) loads only where the character appears; main JS 94 kB gz, CSS 51 kB gz | measured 2026-12-07 |
| Tests | Backend 1,039 | Backend **1,137**, frontend **272**, live **94** passed | local, sequential |

Still open (needs you): a real email provider and domain; the tutor-sharing option (A or B); a
restore rehearsal on a disposable Neon branch; production creation (Phase 13: B5 measurement,
B8 and others); the privacy wording review; Cloudflare analytics confirmation.

## 0b. Update 2026-12-07, tutor-sharing release (supersedes matching rows in §0 and below)

Staging runs **`653bfef`**: `/api/health` → `{"status":"ok","ai":"groq","commit":"653bfef"}` [LIVE];
Neon staging at migration **`0011`** (run by you after backup branch `backup-pre-0011-2026-12-07`;
counts identical before; shared courses without a code: 0) [DOC].

| Area | Was | Now | Evidence |
|---|---|---|---|
| BUG-1 / S1 sharing scope | Shared courses visible to every learner | **Resolved:** visible only to learners who joined with the course's invite code (`course_members`); existing users of shared courses kept as members by the `0011` backfill | [RUN] 1160 backend tests incl. `test_invite_codes.py`, `test_migrations.py`; [LIVE] learner-side checks below |
| Tutor sharing | 💥 / ⏸ decision | **Option B deployed to staging.** Learner side staging-verified; **tutor side not yet exercised on staging** (needs an operator `set_role`) | [LIVE] 42/42 API smoke; [RUN] headless Chrome 15/15 |
| Password reset | Migration `0010` pending | `0010` applied; staging answers 503 `password_reset_unavailable` (`EMAIL_PROVIDER=none`) and the page says so | [LIVE] |
| Account deletion | Staging endpoints verified | Re-verified: wrong password → 422 field error; right → 204; login afterwards → 401 | [LIVE] |
| Shishpal | 6 real calls | +1 real call on `653bfef`: `source: ai`, correct personal answer ("1 lesson … Variables"); 7 of 10 approved calls used | [LIVE] |
| CI | — | Frontend ✅, Backend ✅ on `653bfef` (PostgreSQL 16 migrations + tests, Docker, Compose) | [CI] |
| Tests | Backend 1,137 / frontend 272 / live 94 | Backend **1,160**, frontend **366** (272 + 94 live), 0 skipped, ruff clean, build ✅ | [RUN] |
| Layout | — | 390 px: no sideways scroll on dashboard and courses; no page errors; browser contacts only Pages + API | [RUN] headless Chrome on the deployed site |

New findings: `docs/tutor-sharing.md` is referenced from 9 files but missing; "1 lessons" plural
text on the dashboard (minor); a possible `playing_with_neon` sample table on staging from the Neon
SQL editor (harmless to the app; would show up in `alembic check` against staging) [DOC, not
inspected: no database access by design].

Still open (needs you): tutor-side staging check of invite codes (operator `set_role`); a real
email provider and domain; a full restore rehearsal (app pointed at a restored branch; the
backup-branch count comparison is done); production creation (Phase 13: B5, B8 and others);
privacy wording review; Cloudflare analytics confirmation; the Neon sample table decision.

## 0c. Update 2026-12-07, completion run 2 (supersedes matching rows above)

| Area | Was | Now | Evidence |
|---|---|---|---|
| Password-reset email | Mock only | **Resend sender built** (approved, free tier); staging stays `EMAIL_PROVIDER=none` until your Resend account, verified domain and Render variables exist | [RUN] `tests/unit/test_email_resend.py` (MockTransport, no network); `docs/password-reset.md` |
| Tutor-sharing docs | `docs/tutor-sharing.md` missing (9 links) | Written from the code | `docs/tutor-sharing.md` |
| "1 lessons" text | Plural for every count | Fixed in 22 places; regression test | [RUN] `tests/plural.test.js` |
| Deleting a shared course | Dialog silent about members' data | Says how many learners lose progress, notes and quiz results | [RUN] `tests/course-actions.test.js` |
| Cloudflare analytics | To confirm | **Off** by decision; no beacon in live HTML/bundle; CSP blocks it | [LIVE] |
| Privacy | In-app notice, no policy | **Draft policy for your review**; live notice unchanged | `docs/privacy-policy-draft.md` |
| Restore | Never rehearsed | Rehearsal **prepared** on an isolated branch; read-only `scripts.schema_drift` added | `docs/restore-rehearsal.md` [RUN] drift test |
| Tests | 1,160 / 366 | Backend **1,172**, frontend **369** (incl. 94 live), 0 skipped | [RUN] |

Still open (needs you): tutor-side staging check (operator `set_role`); Neon sample-table
inspection (`scripts.schema_drift`) and decision; Resend account + sending domain + Render
variables; running the restore rehearsal; privacy-policy decisions and legal review;
production creation (Phase 13).

## 1. Executive summary

LearnPath AI is **feature-complete against almost all of the PRD v0.3 must-have and extended
requirements** and is unusually well tested: F1–F5 exist both as pure frontend functions (demo
mode) and as a FastAPI/PostgreSQL backend with ownership checks, JWT auth, schema-validated AI and
parity tests that compare Python rules against the JavaScript rules. The staging stack
(Cloudflare Pages + Render free + Neon + Groq) is live and healthy.

It is **not yet ready for real public users.** The audit found one new **critical authorization
flaw** and several account-lifecycle gaps that matter only once strangers can sign up:

1. **Any visitor can make themselves a "tutor" and push content into every user's dashboard**
   (verified by an in-process probe, §9 S1). `POST /api/auth/register` accepts `"role":"tutor"`,
   and a tutor's `is_shared` course is listed for *all* users.
2. **Registration is unthrottled and reveals whether an email exists** (30/30 rapid sign-ups
   accepted; `409 email_taken`), while each account gets its own 10 AI calls/min → the shared free
   Groq quota can be drained with throwaway accounts.
3. **No password reset, password change, account deletion or privacy notice** — needed for real
   users who give an email and study data.
4. **Production does not exist yet** (no prod Neon/Render/Pages, no prod secrets, B5 not measured,
   backups/restore never tested, `main` not merged).
5. **Transcripts do not work on the deployed backend** (YouTube blocks Render's IPs), and the
   agreed fallback "paste transcript / upload captions" was never built, so AI notes on staging are
   always the lower-confidence title/description variant.

| Measure | Result |
|---|---|
| PRD requirement completion (must-have + extended, 74 rows) | **91.2 %** |
| Including good-to-have items (81 rows) | **85.8 %** |
| Production release gates met | **5 of 16 (31 %)** |
| Pending tasks | **31** (P0: 7 · P1: 9 · P2: 10 · P3: 5) |
| Recommended next phase | **Phase A — Security & account hardening** (P0-1…P0-4), then Phase B — production environment |

---

## 2. Completion percentage — method

Every PRD row in §3 is scored:

| Status | Points |
|---|---|
| Fully implemented and verified | 1.0 |
| Implemented but unverified | 0.75 |
| Partially implemented | 0.5 |
| Not implemented / Broken | 0 |
| Deferred intentionally | excluded from the denominator |
| Cannot verify | 0.5 (and named) |

| Group | Rows | Points | % |
|---|---|---|---|
| F1 Learning paths | 10 | 9.75 | 97.5 |
| F2 Notes | 10 | 9.0 | 90.0 |
| F3 Progress & streaks | 8 | 8.0 | 100 |
| F4 Quizzes | 10 | 9.0 | 90.0 |
| F5 Planner | 10 | 10.0 | 100 |
| Core platform must-haves (dashboard, CRUD, states, responsive, repo, docs) | 11 | 9.5 | 86.4 |
| Extended platform (API, DB, auth, RBAC, YouTube, AI, Docker, CI…) | 15 | 12.25 | 81.7 |
| **Subtotal must + extended** | **74** | **67.5** | **91.2** |
| Good-to-have | 7 | 2.0 | 28.6 |
| **Total** | **81** | **69.5** | **85.8** |

Deferred (excluded): React + TypeScript frontend, Redis caching, instructional-design module,
spaced repetition, tutor aggregated analytics.

**Production-readiness gates** (§14) are scored separately because a feature can be complete and
still unsafe to launch: **5 / 16 met.**

---

## 3. PRD compliance matrix

Status: ✅ verified · 🟡 implemented, unverified · ◐ partial · ❌ not implemented · 💥 broken ·
⏸ deferred · ❓ cannot verify.

### F1 Personalized learning paths

| ID | Requirement | Status | Evidence |
|---|---|---|---|
| FR-1.1 | Goal form, validated, saved to profile | ✅ | `backend/app/api/routes/profile.py`; tests `integration/test_profile.py` [RUN] |
| FR-1.2 | Modules of 2–8 lessons | ✅ | `services/path_generator.py`, `playlist_service.py::module_sizes`; parity tests [RUN] |
| FR-1.3 | Duration = video × pace + practice; unknown → 10 & flagged | ✅ | `path_generator.py::estimate_duration`; `unit/test_duration.py` [RUN] |
| FR-1.4 | Prerequisites + course prerequisites | ✅ | `services/path_structure.py`; UI "After: …" in `src/views.js` [CODE] |
| FR-1.5 | Suggested skip, confirm/reject | ✅ | `generate_path` `suggested_skip`; `skip-reject` action in UI [CODE] |
| FR-1.6 | Suggested pace + Create study plan | ✅ | `path_generator.py::suggested_pace` [RUN] |
| FR-1.7 | Edit, reorder (drag + up/down), move, remove | 🟡 | Up/down, move (module select), remove verified by tests; **drag-and-drop never exercised in a browser** [DOC release-readiness "Not covered"] |
| FR-1.8 | Regenerate lesson/module/path; locks kept | ✅ | `api/routes/paths.py`; `test_locked_items_survive_*` [RUN] |
| FR-1.9 | Whole-path confirm; completion kept by video URL | ✅ | `test_regeneration_keeps_completion_by_video_url` [RUN] |
| Ext | AI path, schema-validated, fallback | ✅ | `ai/output_schemas/path.json`; real Groq path generation [DOC 2026-11-30, 1 call] |

### F2 Notes

| ID | Requirement | Status | Evidence |
|---|---|---|---|
| FR-2.1–2.3 | Summary 80–150 words, 3–8 concepts, 3–5 takeaways | ✅ | `services/notes_generator.py::rule_problems` [RUN]; real Groq passes rules 2/3 runs [DOC] |
| FR-2.4 | Markdown revision notes, sanitized | ◐ | Sanitized ✅ (`src/components.js:51` escapes first). **Lists render as `<p class="markdown-list">`, not `<ul><li>`**, so screen readers don't get "proper headings and lists" (PRD F2 acceptance) [CODE] |
| FR-2.5 | 0–3 practice tasks, preference | ✅ | `test_practice_task_preference_is_returned` [RUN] |
| FR-2.6 | Edit every field; Edited badge | ✅ | `PATCH /lessons/{id}/notes`; "Edited" in `views.js` [CODE/RUN] |
| FR-2.7 | Regenerate all/section, confirm, one undo | ✅ | `test_edits_need_confirmation_and_undo_works_once` [RUN] |
| FR-2.8 | No transcript → manual / from title & description | ✅ | `routes/notes.py:146` → `409 no_transcript`; UI "Write notes" / "Generate from title" [CODE] |
| FR-2.9 | Concepts tagged with topic IDs | ✅ | parity + integration tests [RUN] |
| Ext | AI notes from transcripts | ◐ | Works locally with real Groq [DOC]; **on Render every transcript fetch fails** (`transcript_status: error`) [DOC deployment §7] — deployed users never get transcript-based notes |
| Ext | Paste transcript / upload caption file (.vtt/.srt) | ❌ | No code in `src/` or `backend/app/` (grep for paste/caption/vtt/srt) [CODE]; listed as "not built" in `production-plan.md` §B6 |
| — | (counted in F2 rows above: 10) | | |

### F3 Progress, study time, streaks

| ID | Requirement | Status | Evidence |
|---|---|---|---|
| Metrics table | Completion %, counts, study time, remaining, goal, active day, streaks, 7-day, last 10 | ✅ | `services/progress_service.py`, `streak_service.py`; parity [RUN] |
| FR-3.1 | Timer start/pause/stop; < 1 min discarded | ✅ | tests [RUN]; browser timer 18→19 min [DOC] |
| FR-3.2 | Manual log + delete | ✅ | `test_list_and_delete_own_sessions_only` [RUN] |
| FR-3.3 | All courses / one course | ✅ | `/api/progress/summary?course_id=` [RUN] |
| FR-3.4 | Daily goal 10–240 | ✅ | schema + DB CHECK [RUN] |
| FR-3.5 | Local date, day boundary | ✅ | `core/time.py::local_today`; time-zone tests [RUN] |
| FR-3.6 | Non-punitive reset message | ✅ | "New streak started" in `views.js` [CODE] |
| Ext | Server-side sessions & analytics | ✅ | `routes/progress.py`, idempotent `submission_key` (0008) [RUN] |

### F4 Quizzes and weak topics

| ID | Requirement | Status | Evidence |
|---|---|---|---|
| FR-4.1 | Lesson/module/topic quizzes; AI (ext) | ✅ | `routes/quizzes.py`; real Groq lesson + topic quiz [DOC] |
| FR-4.2 | Score = correct ÷ total; explanations | ✅ | `services/scoring_service.py` [RUN] |
| FR-4.3 | Last 3 attempts per topic | ✅ | `services/topic_performance.py` [RUN] |
| FR-4.4 | Weak < 60, Needs review 60–79, Strong ≥ 80; < 3 → Not enough data | ✅ | `test_classification_thresholds` [RUN] |
| FR-4.5 | Revision lessons + practice quiz | ✅ | `recommendations` route [RUN] |
| FR-4.6 | 50/30/20 mix, difficulty ±1 | ✅ | `quiz_generator.select_questions` [RUN] |
| FR-4.7 | Attempt history + trend (text alt) | ✅ | `views.js:72` table alternative [CODE/RUN] |
| FR-4.8 | Add revision to plan | ✅ | `POST /study-plans/{id}/revision-tasks` [RUN] |
| FR-4.9 | No double submit; unanswered flagged | ✅ | UNIQUE `submission_key` [RUN] |
| Ext | Short-answer questions (extended only) | ❌ | Only an enum value (`models/enums.py:58`) and a schema comment (`schemas/quiz.py:45`); no generation, scoring or UI [CODE] |

### F5 Study planner

| ID | Requirement | Status | Evidence |
|---|---|---|---|
| Algorithm | Queue, capacity, long session, prerequisites, shortfall + 3 options | ✅ | `services/planner_service.py`; 14 parity scenarios [RUN] |
| FR-5.1 | Validate dates / non-zero week | ✅ | [RUN] |
| FR-5.2 | Today / week views | ✅ | [RUN] |
| FR-5.3 | Distribute lessons | ✅ | `test_prd_acceptance_weekdays_only_and_on_track` [RUN] |
| FR-5.4 | Missed + reschedule, no loss/dup | ✅ | [RUN] |
| FR-5.5 | Skip, reversible, excluded from % | ✅ | [RUN] |
| FR-5.6 | Recalculate keeps completed | ✅ | [RUN] |
| FR-5.7 | Completing a lesson marks task done | ✅ | [RUN] |
| FR-5.8 | Plan health + week planned vs done | ✅ | [RUN] |
| Ext | Server-side plans incl. revision tasks | ✅ | combined plans (migration 0006) [RUN] |

### Core platform must-haves (PRD §6, §12, §13, §16, §19)

| Requirement | Status | Evidence |
|---|---|---|
| Dashboard with course cards, today's plan, streak | ✅ | `views.js`; browser passes [DOC] |
| Course create/edit with validation | ✅ | `courses-live` [CI], `test_courses.py` [RUN] |
| Persistence after refresh (localStorage / PostgreSQL) | ✅ | storage tests [RUN]; Neon read-back after re-login [DOC] |
| Loading / empty / error / success / storage-error states | ✅ | `views.js`, `app.js` (`storage-retry`, `retry-view`) [CODE] |
| Search + status filter | ✅ | `#course-search`, `course-filter` [CODE]; `?q=&status=` API [RUN] |
| Responsive 320/375/768/1440 | 🟡 | 390/820/1366 checked in 3 engines [DOC]; **320 px and a physical phone not evidenced** |
| Accessibility (WCAG 2.2 AA) | 🟡 | axe issues fixed in `aa708a3` [DOC]; **no screen-reader pass** (VoiceOver pending) |
| Deployed demo | ✅ | `https://learnpathai.pages.dev` → 200 [LIVE] |
| README, screenshots, sample data | ◐ | Present, but README is stale: still says `FORWARDED_ALLOW_IPS` (now `TRUSTED_PROXY_HOPS`) and "Frontend integration is in progress" (`README.md:343-349`) [CODE] |
| Repository structure (§16) | ◐ | Missing: `docs/data-model.md`, `architecture.md`, `algorithms.md`, `adr/`, issue/PR templates, `CODEOWNERS`, `LICENSE`, `.editorconfig`, release tags; layout is `src/` + `backend/` instead of `core-demo/` + `frontend/` [CODE] |
| Mandatory core acceptance checklist (§19) | ✅ | All 14 items covered by tests/browser passes above |

### Extended platform

| Requirement | Status | Evidence |
|---|---|---|
| FastAPI REST (46 routes) | ✅ | `backend/app/api/routes/*` [CODE] |
| PostgreSQL schema + migrations | ✅ | 0001–0008; SQLite round-trip upgrade→check→downgrade→upgrade [RUN]; PostgreSQL 16 in CI [CI] |
| JWT authentication | ✅ | `core/security.py` (fixed algorithm list, required claims, type check) [CODE] |
| **RBAC** (tutor/learner) | 💥→◐ | Role is **self-selected at registration**; tutor sharing is global (§9 S1) [RUN probe] |
| Transcript extraction (youtube-transcript-api) | ◐ | Works locally [DOC]; fails from Render [DOC] |
| Playlist import incl. 100-video playlists | ✅ | Staging, real Groq grouping, 100 lessons/13 modules [DOC] |
| Single-video import | ✅ | YouTube Data API v3, verified on staging 2026-12-02 [DOC] |
| AI integration with JSON-schema validation | ✅ | `ai/validation.py`, `ai/generation.py`; prompt-injection test [RUN]. *Deviation:* PRD names OpenAI; Groq is used (documented choice) |
| Async background tasks | ✅ | In-process `BackgroundTasks`; stale tasks reported as failed [RUN]. Not durable across restarts |
| OpenAPI/Swagger | ✅ | Local on; production/staging off by design (B10) — `/docs` 404 on staging [LIVE] |
| Unit + integration tests, ≥ 85 % coverage | ✅ | see §11 [RUN] |
| Docker + Compose | ✅ | CI jobs green on `2c85adc` [CI]; Docker unavailable locally |
| Performance benchmark (< 150 ms, < 2 s path/plan) | 🟡 | `test_performance.py` [RUN]; latency benchmark last run in Phase 8 [DOC], not re-run |
| Deployment automation | ◐ | Staging auto-deploys on push; no production pipeline/environment |
| Paste transcript / caption upload | ❌ | (counted under F2) |

### Good-to-have

| Item | Status |
|---|---|
| CSV/PDF export | ◐ JSON export only; in connected mode it exports the local cache (`app.js` `export-data`), not server data |
| Search & filters | ✅ |
| Visual prerequisite graph | ◐ text "After: …" links, no graph |
| Duplicate a course | ❌ |
| `.ics` calendar export | ❌ |
| Browser reminders | ❌ |
| Streak freeze | ❌ |

---

## 4. Feature-by-feature status (user view)

| Feature | Demo mode | Connected (staging) | Notes |
|---|---|---|---|
| Register / login / logout | n/a | ✅ | 60 s cold-start handling (B1) |
| Password reset / change, delete account | n/a | ❌ | not in PRD but required for real users |
| Courses CRUD, modules, lessons | ✅ | ✅ | |
| AI learning path | rule-based ✅ | ✅ Groq | |
| YouTube playlist import | sample | ✅ | up to 100 videos |
| Single-video import | sample | ✅ | Data API key on Render |
| AI notes | sample ✅ | ◐ | title/description only on Render (no transcripts) |
| Notes edit / regenerate / undo | ✅ | ✅ | |
| Study timer, manual logs | ✅ | ✅ | |
| Progress, streaks, 7-day chart | ✅ | ✅ | |
| Quizzes (bank + AI), weak topics, recommendations | ✅ | ✅ | |
| Study planner (individual + combined) | ✅ | ✅ | |
| Demo → account data import | n/a | ✅ | plan tasks not imported (documented) |
| Tutor sharing | n/a | 💥 | no UI; API exploitable (S1) |
| 3D "Shishpal" companion | ✅ | ✅ | lazy chunk, reduced-motion aware |

---

## 5. Completed functionality

All F1–F5 business rules (frontend pure functions + backend services with 100 % service coverage
and frontend/backend parity fixtures), course/module/lesson CRUD, JWT auth with Argon2id, ownership
isolation (security matrix: every endpoint 401 without token, 404 for other users), schema-validated
Groq generation with labelled fallbacks, playlist + single-video import, combined study plans,
localStorage → account import, CSP and security headers on Cloudflare Pages [LIVE], log redaction,
safe client-IP resolution, memory diagnostics, docs switch (B10), frontend and backend CI with
Docker/Compose jobs [CI], staging deployment.

## 6. Partially completed functionality

| Item | What's missing |
|---|---|
| AI notes on the deployed backend | Transcripts blocked on Render; no paste/upload alternative |
| RBAC / tutor role | No tutor UI; role self-assignable; sharing is global |
| Markdown revision notes | Lists not semantic |
| Responsive / a11y verification | 320 px, physical phone, screen reader |
| Drag-and-drop reorder | Never browser-tested |
| Export | JSON only; connected export uses local cache |
| Rollback | Dashboard rollbacks had no effect; `git revert` path inferred from push-deploys, not rehearsed as an actual revert |
| Docs | README stale; PRD §16 docs absent |

## 7. Missing functionality

Paste transcript / caption-file upload · short-answer questions · password reset/change ·
account deletion & data export of server data · email verification · server-side logout/token
revocation · privacy policy / terms · duplicate course · `.ics` · reminders · streak freeze ·
CSV/PDF export · visual prerequisite graph · production environment.

## 8. Bugs and broken features

| # | Severity | Finding | Evidence | Fix |
|---|---|---|---|---|
| BUG-1 | **Critical** | Self-assigned tutor role + global sharing (see S1) | probe output §9 | see S1 |
| BUG-2 | Low | Markdown lists rendered as paragraphs | `src/components.js:51` | emit `<ul><li>` for consecutive `- ` lines (still escape first) |
| BUG-3 | Low | Connected-mode "Export workspace" exports the browser cache, not server data | `src/app.js` `case 'export-data'` | hide in connected mode or add a server export endpoint |
| BUG-4 | Low | README/known-limitations out of date | `README.md:343-349` | update to `TRUSTED_PROXY_HOPS`, Phase 10 complete |

No dead buttons were found: every `btn('<action>')` in `src/` has a handler in `app.js` or an
`*-actions.js` module [CODE, scripted cross-check]. Browser console errors were not re-checked by
this audit (no browser run); last evidence: 0 app
console errors in Chromium/Firefox/WebKit [DOC].

## 9. Security findings

| # | Sev. | Finding | Evidence | Recommended fix |
|---|---|---|---|---|
| **S1** | **Critical (P0)** | **Privilege escalation / content injection.** `RegisterRequest.role` defaults to learner but accepts `"tutor"` from any caller (`backend/app/schemas/auth.py:20`, used in `routes/auth.py:31`). Tutors may create `is_shared` courses (`routes/courses.py:39-41`), and `list_courses` returns *every* shared course to *every* user (`routes/courses.py:60`, `api/access.py:51`). | **[RUN] probe** (temp SQLite, mock AI): register `role=tutor` → 201 `tutor`; create shared course → 201; unrelated new learner's `GET /api/courses` → `['Injected shared course']`. A spammer could put phishing video links in every dashboard. | Remove `role` from the public register schema (always learner); grant tutor only by an admin path; scope sharing to explicit enrolment (e.g. invite code / `course_members` table) instead of "all users"; migrate existing staging tutors. Add tests. |
| **S2** | High (P0) | **Registration not rate-limited**; each account has its own AI limit, so the organisation-wide free Groq quota and Argon2 CPU/RAM on a 512 MB instance can be exhausted. | **[RUN]** 30/30 rapid registrations → 201; `routes/auth.py:24` has no `LoginGuard`/limiter. | Per-IP limit on `/register` (reuse `SlidingWindowLimiter`), plus a global daily AI budget; optional CAPTCHA/Turnstile (free). |
| **S3** | Medium (P1) | **Account enumeration** via `409 email_taken` on register, despite login's careful constant-time design. | **[RUN]** probe; `routes/auth.py:42` | Accept the trade-off explicitly, or move to email-verified sign-up that always answers the same. |
| **S4** | Medium (P1) | No password reset/change, no token revocation; 60-min JWT in `sessionStorage`. | `routes/auth.py`, `routes/profile.py` [CODE] | Change-password + reset (email provider needed — free tier, e.g. Resend/Brevo, **needs approval**); add a `token_version` column for logout-everywhere. |
| S5 | Medium | In-memory rate limits; lost on restart/sleep; single instance only. | `core/rate_limit.py` [CODE]; README | Accept for launch (one instance); Redis/Upstash free tier later. |
| S6 | Medium | Production client IP (`TRUSTED_PROXY_HOPS`) not measured (B5). | `production-plan.md` | Measure on the production service before enabling. |
| S7 | Low | API responses carry no HSTS / `X-Content-Type-Options`. | **[LIVE]** `curl -I …/api/health` | Small middleware; JSON-only API so low impact. |
| S8 | Low (dev-only) | `npm audit`: 1 critical (`cross-spawn`, Windows-only), 4 moderate, all via dev tool `@gltf-transform/cli`. Runtime: 0. | **[RUN]** `npm audit`, `npm audit --omit=dev` → 0 | Update/remove `@gltf-transform/cli` from devDependencies. |
| — | Pass | Backend runtime deps: **no known vulnerabilities** | **[RUN]** `pip-audit` on `uv export --frozen --no-dev` | — |
| — | Pass | No secrets in either bundle; `backend/.env` git-ignored and untracked; CSP + XFO + nosniff + Referrer + Permissions policies on staging Pages; `/docs` & `/openapi.json` 404 on staging; CORS without credentials | **[RUN]/[LIVE]** | — |

## 10. Performance issues

| # | Finding | Evidence | Recommendation |
|---|---|---|---|
| PF-1 | Render free cold start ~28 s (mitigated by B1 wake-up UX) | [DOC] staging | Accept, or paid always-on (approval) |
| PF-2 | `renderer` chunk 660 kB (168 kB gzip) + 3D models 0.8–2.4 MB | **[RUN]** `vite build` | Already lazy; fine. Keep low-quality model default on mobile |
| PF-3 | CSS 331 kB raw (≈ 50 kB gzip): full Bootstrap | **[RUN]** build | PurgeCSS-style trimming (P3) |
| PF-4 | Sign-in loads every course detail (1 + C requests) | [DOC] M2 | Use list data until a course is opened (P2) |
| PF-5 | `GET /api/courses` not paginated | `routes/courses.py:43` | Fine for one learner; add limit when sharing grows |
| PF-6 | Memory: peak 213 MB / 512 MB observed on Render | [DOC] B3 | Keep watching after launch |
| PF-7 | Imports run in the web process | `workers/playlist_import.py` | Accept; restart → reported failed |

## 11. Testing results (this audit, sequential, local macOS, 8 GB)

| Suite | Result |
|---|---|
| Backend `pytest` (SQLite, coverage) | **1,039 passed, 0 failed, 0 errors** in 381 s; coverage **99 %** total (4,974 statements, 31 missed); all 16 `app/services/*` modules **100 %** [RUN] |
| Ruff | **All checks passed** [RUN] |
| Alembic on a fresh SQLite: upgrade → check → downgrade base → upgrade | **pass, `0008 (head)`, "No new upgrade operations detected"** [RUN] |
| Frontend `npm test` | **331 tests: 244 pass, 0 fail, 87 skipped** (live tests skip without a server) [RUN] |
| Frontend live API tests (87) | **87/87 pass** — 64/64 against a throwaway plain backend (mock AI) + 23/23 against a fake-AI backend (notes, quiz, journeys); temp SQLite, no network [RUN] |
| Demo + connected `vite build` | **pass**, no secret-like strings in either bundle [RUN] |
| `npm audit --omit=dev` / `pip-audit` | **0 / 0** runtime vulnerabilities [RUN] |
| Backend CI on `2c85adc` (last code commit) | **success**: Lint+migrations+PostgreSQL tests, Docker image, Compose [CI] |
| Frontend CI on `2c85adc` | **success**: unit, demo build, connected build + CSP, live API tests [CI] |
| PostgreSQL locally | ❓ not available on this machine (no `psql`/Docker); covered by CI only |
| Browser / E2E | ❓ not re-run by this audit (no headless browser run); last: 34/34 × 3 engines [DOC] |
| Real Groq / YouTube | not run (no approval requested; audit only) |

## 12. Deployment status and blockers B1–B10

| # | Blocker | Status (verified how) |
|---|---|---|
| B1 | Cold start vs. browser timeout | **Resolved** — real cold start passed on staging [DOC] |
| B2 | Rollback proven live | **Partially resolved** — dashboard rollbacks (Render, Cloudflare) had *no effect*; `git revert` + push is the chosen path, but an actual revert was **not rehearsed**, only inferred from push-deploys [DOC deployment.md:286, 322] |
| B3 | Memory headroom | **Resolved** — 213/512 MB peak [DOC] |
| B4 | Auto-Deploy | **Resolved on staging** (On) [DOC]; production not created |
| B5 | Production client IP | **Open** — needs the production service |
| B6 | YouTube from Render | **Partially resolved** — single videos ✅ via Data API; **transcripts still fail**, paste/upload not built |
| B7 | Large-playlist AI grouping | **Resolved** — 100 videos, real Groq, 1 call [DOC] |
| B8 | Merge-to-`main` side effects (GitHub Pages from `main`) | **Open** |
| B9 | Frontend CI | **Resolved** — green on `2c85adc` [CI] |
| B10 | Public API docs | **Resolved** — off in production; 404 on staging [LIVE] |
| New | S1, S2 | **Open — P0** |

Other deployment items: production branch configuration — `main` is planned as production but
holds the old demo (B8) ❓; backup & recovery — `pg_dump` before migrations is documented, **no
restore has ever been tested**, Neon free restore window unverified ❓; staging health ✅ [LIVE];
Neon connectivity ✅ indirectly (staging serves logged-in data per [DOC]; this audit did not log in).

## 13. Technical debt

| # | Item | Where |
|---|---|---|
| TD-1 | Frontend written as very long one-line functions: `views.js` lines up to 4,522 chars (60 lines > 300), `app.js` up to 2,441 chars (48 lines > 300) | `src/views.js`, `src/app.js` [RUN awk] — hard to review/diff; refactor gradually, no visual change |
| TD-2 | HTML built by string templates + `innerHTML` (escaped via `e()`; correct today, fragile) | `src/app.js` (9 sinks) |
| TD-3 | Ruff format not adopted (104 files) | [DOC] |
| TD-4 | Dual implementations (JS demo + Python) kept in sync by parity fixtures | `scripts/generate_parity_fixtures.mjs` |
| TD-5 | `short-answer` enum with no implementation | `models/enums.py:58` |
| TD-6 | In-process rate limits & background tasks | `core/rate_limit.py`, `workers/` |
| TD-7 | Large repository artefacts (`video/` 19 MB, `.git` 34 MB) | repo root |
| TD-8 | Two unexplained security-matrix setup errors under memory pressure (Phase 10F) | [DOC] |

## 14. Production-readiness assessment

**Verdict: Not ready for real public users. Ready as a supervised demo/staging.**

| # | Gate | Met? |
|---|---|---|
| 1 | All automated tests green | ✅ (see §11) |
| 2 | CI green on the release commit | ✅ (`2c85adc`) |
| 3 | No open Critical/High security findings | ❌ S1, S2 |
| 4 | Account lifecycle: reset/change password, delete account | ❌ |
| 5 | Privacy notice / terms for stored personal data | ❌ |
| 6 | Production Neon / Render / Pages created with new secrets | ❌ |
| 7 | `TRUSTED_PROXY_HOPS` measured in production (B5) | ❌ |
| 8 | Backup + **tested** restore | ❌ |
| 9 | Rollback actually rehearsed (revert) | ❌ (partial) |
| 10 | Cold-start UX acceptable (B1) | ✅ |
| 11 | Memory headroom known (B3) | ✅ |
| 12 | Core AI flows work in the deployed environment | ◐ (notes without transcripts) ❌ |
| 13 | `main` merge strategy and B8 resolved | ❌ |
| 14 | Monitoring/alerts on (Render, Cloudflare, Actions) | ❓ partially (Render email on staging [DOC]) ❌ |
| 15 | Real phone + screen reader checked | ❌ |
| 16 | API docs exposure decided (B10) | ✅ |

**5 / 16 met.**

## 15. Prioritized remaining work

### P0 — Critical release blockers
| ID | Task | Effort | Depends on |
|---|---|---|---|
| P0-1 | Fix S1: no self-assigned role; restrict sharing to explicit enrolment; tests | 0.5–1 d | — |
| P0-2 | Fix S2: rate-limit `/register` per IP; global/day AI budget | 0.5 d | — |
| P0-3 | Password change + reset (needs an email provider — free tier, approval) | 1–2 d | provider choice |
| P0-4 | Account deletion (cascade) + privacy notice page | 0.5–1 d | — |
| P0-5 | Create production Neon/Render/Pages, new secrets, migrate, CORS, B5 measurement | 0.5 d + your dashboard time | P0-1…4 merged |
| P0-6 | Backup + restore rehearsal (Neon branch restore or `pg_dump` → fresh DB) | 0.5 d | P0-5 |
| P0-7 | Rehearse a real `git revert` rollback on staging; decide B8 (`main` / GitHub Pages) | 0.5 d | — |

### P1 — Essential functionality
| ID | Task | Effort |
|---|---|---|
| P1-1 | Paste transcript + `.vtt`/`.srt` upload → AI notes at full confidence | 1–1.5 d |
| P1-2 | S3 decision (enumeration) | 0.25 d |
| P1-3 | S4 token revocation (`token_version`) / logout-everywhere | 0.5 d |
| P1-4 | Semantic Markdown lists (FR-2.4) | 0.25 d |
| P1-5 | Physical phone + 320 px + VoiceOver pass | 0.5 d (you + me) |
| P1-6 | Drag-and-drop browser check | 0.25 d |
| P1-7 | Connected-mode export (server data) or hide button | 0.5 d |
| P1-8 | Monitoring/alerts on for production; first-week log review checklist | 0.25 d |
| P1-9 | README + known-limitations refresh; `docs/data-model.md`, `architecture.md`, `algorithms.md` | 0.5–1 d |

### P2 — Quality and reliability
P2-1 HSTS/nosniff on API · P2-2 sign-in loads all course details (PF-4) · P2-3 remove/upgrade
`@gltf-transform/cli` (S8) · P2-4 re-run latency benchmark on Neon · P2-5 investigate TD-8 ·
P2-6 refactor long one-line view functions (TD-1, no visual change) · P2-7 adopt `ruff format` ·
P2-8 issue/PR templates, CODEOWNERS, LICENSE, release tags · P2-9 short-answer: implement or remove
the enum · P2-10 pagination for course list.

### P3 — Optional enhancements
`.ics` export · CSV/PDF export · duplicate course · reminders/streak freeze · CSS trimming ·
visual prerequisite graph · Redis-backed limits · paid always-on backend (approval).

## 16. Recommended implementation phases

| Phase | Content | Est. |
|---|---|---|
| **A — Security & accounts** | P0-1, P0-2, P0-3, P0-4, P1-2, P1-3 | 3–5 days |
| **B — Production environment** | P0-5, P0-6, P0-7, P1-8, B5, B8, merge PR (your approval) | 1–2 days + your dashboard steps |
| **C — Transcripts & content** | P1-1, P1-4, P1-7 | 2 days |
| **D — Verification & docs** | P1-5, P1-6, P1-9, P2-4 | 1–2 days |
| **E — Quality** | remaining P2 | 2–3 days |
| **F — Enhancements** | P3 | as desired |

## 17. Effort and dependencies

Total to a responsible public launch (A + B + C + D): **≈ 7–11 working days**. Critical path:
A → B (production must start with the fixed auth model, otherwise staging/prod data would need a
role migration). C and D can run in parallel with B. An email provider choice blocks P0-3.

## 18. Manual actions required from you

1. Approve Phase A (code changes) and the email provider for password reset (free tier).
2. Decide the sharing model: remove tutor sharing for launch, or invite-code enrolment.
3. Create production resources in Neon, Render, Cloudflare Pages; generate a new `JWT_SECRET`,
   a separate Groq key (ideally separate org) and a separate YouTube key.
4. Confirm what deploys from `main` (GitHub Pages) before merging (B8); approve the merge PR.
5. Enable alerts (Render deploy failure, Cloudflare build, GitHub Actions emails).
6. Test on your physical phone and with VoiceOver.
7. Provide/approve privacy-notice wording (who stores what, how to delete).
8. Approve any real Groq/YouTube verification calls after changes.

## 19. Free-tier limitations and potential future costs

| Service | Free-tier limitation (verify current terms) | Potential cost |
|---|---|---|
| Render | Sleeps after ~15 min; ~28 s cold start; 512 MB; monthly hours shared across services | Starter ≈ a few USD/month/service (approval) |
| Neon | Small storage; compute suspends; short restore window | Paid plan for longer PITR |
| Groq | Org-wide request/token caps shared by all keys in the org | per-token; earlier estimate ≈ 0.005 USD per 4 generations |
| YouTube Data API | 10,000 units/day (app budget 2,000) | none at this scale |
| Cloudflare Pages | Monthly build limit | none |
| GitHub Actions | free for public repos | none |
| Email (for P0-3) | Free tiers ~100–3,000 mails/month (verify) | none at this scale |

## 20. Final release acceptance checklist

- [ ] S1 fixed and tested (no self-assigned roles; sharing scoped)
- [ ] S2 fixed (register throttled, AI budget)
- [ ] Password change/reset and account deletion work end to end
- [ ] Privacy notice published
- [ ] Backend tests green on PostgreSQL and SQLite; Ruff clean; frontend unit + live tests green
- [ ] Backend CI and Frontend CI green on the release commit
- [ ] Production Neon/Render/Pages created; new secrets; migrations at head; `pg_dump` taken
- [ ] Restore rehearsed once from backup
- [ ] `CORS_ORIGINS` = production origin; `TRUSTED_PROXY_HOPS` measured
- [ ] `/api/health` → ok, `ai` as intended, `commit` = release commit
- [ ] CSP/security headers present on production Pages
- [ ] Revert-based rollback rehearsed on staging
- [ ] Smoke test: register → course → path → playlist import → notes → quiz → plan → refresh → logout/login
- [ ] Second account sees none of the first's data; no injected shared courses
- [ ] Phone (real) + VoiceOver pass
- [ ] Alerts enabled; first-week log review scheduled
- [ ] Demo `learnpathai.pages.dev` unchanged
- [ ] `main` merged via PR with your approval; release tagged `v1.0.0`

---

### Appendix — commands run by this audit

`git status/branch/log`; `uv run pytest -q --cov=app` (SQLite, mock AI enforced by
`tests/conftest.py`); `uv run ruff check .`; `alembic upgrade/check/downgrade/upgrade` on a scratch
SQLite file; `npm test`; `vite build` (demo + connected) into a scratch folder; `npm audit`;
`pip-audit` on the frozen runtime export; read-only `curl` of staging `/api/health`, `/docs`,
`/openapi.json`, both Pages sites' headers; GitHub Actions public API for run/job results; an
in-process auth probe (temp SQLite, mock AI, no network) for S1–S3. Key names in `backend/.env`
were listed with values redacted; no value was printed.
