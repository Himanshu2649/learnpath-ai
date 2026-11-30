# Phase 10 progress checklist — frontend ↔ backend integration

Kept current while working so a session can resume safely after an interruption. Each subphase
stops for review. Nothing is merged into `main` or deployed; the Cloudflare Pages demo (learnpathai.pages.dev) stays as it is.

## Ground rules (from the request)
- Keep the existing design, layout, navigation, animations and responsive behaviour.
- `VITE_API_URL` unset → today's standalone demo (localStorage), unchanged.
- Connected mode: the database is the source of truth; a failed write is shown, never saved
  to localStorage instead.
- No secrets in frontend code or `VITE_*` variables. No new runtime dependencies.

## Findings before starting
- The frontend is Bootstrap 5 + plain ES modules + Vite (core PRD track). There is **no React
  dashboard** in the repository (React is the PRD's optional extended track), so there is
  nothing React to preserve and none will be built without a separate decision.
- No frontend lint tool is configured (`package.json` has `test` and `build` only).
- Baseline: `npm test` 55/55 pass; `npm run build` succeeds (pre-existing chunk-size warning
  from three.js).

## Phase 9 hand-off
- [x] Phase 9 committed `df5d012` on `feature/backend`, pushed; `main` untouched (`77f97c7`)
- [x] GitHub Actions run 46296511113 on `df5d012`: test, docker, compose all green

## Phase 10A — API client and environment configuration
- [x] `src/api/config.js` — mode (demo / connected) from `VITE_API_URL`
- [x] `src/api/errors.js` — `ApiError`, kinds for 401/403/404/409/422/429/502/network/timeout
- [x] `src/api/client.js` — fetch wrapper: base URL, JSON, bearer token hook, timeouts,
      cancellation, error parsing, no automatic retries of writes
- [x] `src/api/mappers.js` — backend ↔ frontend field names (§6 of the integration plan)
- [x] `.env.example` (frontend) documenting `VITE_API_URL` only
- [x] Unit tests (fake fetch) + live tests against a real local FastAPI on a throwaway DB (6/6)
- [x] Secret scan of `src/` and the production build
- [x] `npm test` 81/81, `npm run build` OK; no existing frontend file changed (demo identical)
- [x] Approved; committed `8497690` (not pushed)

## Phase 10B — Authentication and profile
- [x] Finding: the frontend had no login/register UI; screens built from existing helpers/classes
- [x] `src/api/session.js` — token in memory + sessionStorage, expiry margin, epochs, abort on logout
- [x] `src/api/auth.js` — register/login/restore/profile GET+PUT, late-response guard, `formErrors`
- [x] Client fix: 401 ends the session only when a token was sent; server errors win over abort
- [x] `src/store.js` — connected mode: empty workspace, never reads/writes the demo localStorage
- [x] `src/auth-views.js` + 3 lines of CSS; Settings side panel → account panel (connected only)
- [x] `src/app.js` — route guard, boot/restore, unreachable screen, logout, expiry timer, Settings
      and daily goal through the API, not-yet-connected actions refused with a message
- [x] Tests: `npm test` 101 (95 pass, 6 live skipped); live 16/16; backend auth/profile 170 pass
- [x] Builds: demo (no backend URL inside) and connected; both secret-free
- [ ] Browser check of the real UI (no browser automation in this session) — manual steps below
- [x] Approved subject to: login rate limiting (backend) — LoginGuard per IP+email (5/15 min) and
      per IP (20/15 min), no account-wide lockout, 429 + Retry-After, FORWARDED_ALLOW_IPS fix in
      the Dockerfile; tests `test_login_rate_limit.py` (8) + limiter unit test + live 429 test
- [x] Committed separately: backend rate limiting `f6ee662`, then 10B (see git log); then 10C

## Phase 10C — Courses and learning paths (F1)
- [x] Backend rate limiting committed `f6ee662`; 10B committed `61904a1` (10C kept out of both)
- [x] `src/api/courses.js` — courses/modules/lessons CRUD, generate/regenerate, imports, task
      polling (1 s ×1.5 → 5 s, stops on view close/logout/account switch, 10 min give-up)
- [x] `src/course-actions.js` — connected handlers for every F1 button and form; re-read the
      course after each change; double-submit protection; prerequisite-order dialog; import
      status with resume when you return to the import screen
- [x] `src/app.js` wiring (workspace loaded after login/restore, stop polling on logout) and
      connected-only wording in `src/views.js` (no "sample only" claims in connected mode)
- [x] Course order kept as creation order (API lists most-recently-changed first)
- [x] `backend/scripts/live_test_server.py` — real API with YouTube replaced by fixed data
- [x] Tests: `npm test` 145 (119 pass, 26 live skipped); live 26/26 (10A 6, 10B 11, 10C 9)
- [x] Builds: demo + connected, secret-free (bundle 171.6 → 191.8 kB)
- [ ] Browser check of the real UI (no browser automation in this session) — manual steps below
- [x] Approved subject to two improvements, both done:
      A. path source persisted (`courses.path_source` / `path_fallback_reason`, migration 0007;
         NULL = unknown, never guessed) and shown as a badge after refresh
      B. import recovery: `CourseDetail.latest_import`; the import screen reconnects to a running
         import after a refresh (same polling), shows finished/failed/interrupted quietly
- [x] Verified: backend 874 PostgreSQL (99.42 %) + 874 SQLite (99.55 %), 0007 round-trip on both;
      `npm test` 153 (127 pass, 26 live skipped); live 28/28; builds secret-free. Committed 10C (see git log)

## Phase 10D — Smart Notes (F2)
- [x] 10C committed `a080966`
- [x] `src/api/notes.js` — GET / generate / PATCH / undo; server HTML not used (escape-first
      `markdown()` renders), sections mapped, loads cancellable per lesson
- [x] `src/notes-actions.js` — load on lesson open (cancelled on switch), one generation per
      lesson, confirmation before replacing edits (client-side and on 409), no-transcript state
      with reason, lower-confidence opt-in, undo once, editor saves with stale-response guard,
      unsaved drafts kept (and a leave-page warning)
- [x] Views: honest origin labels (AI from transcript / AI from title & description / sample /
      yours), loading / none / no-transcript / error / generating states; demo text unchanged
- [x] Live launcher: fixed transcripts always; `LIVE_FAKE_AI=1` deterministic fake AI
- [x] Tests: `npm test` 187 (150 pass, 37 live skipped); live 37/37; backend notes 63 pass
- [x] Builds secret-free (bundle 202.7 kB)
- [ ] Browser check (no browser automation) — checklist below
- [x] Approved; committed 10D (see git log)

## Phase 10E — Progress, timer and streaks (F3)
- [x] 10D committed `b9a97ed`
- [x] Approved design: study-session `submission_key` (migration 0008, same pattern as quiz attempts)
- [x] Backend: idempotent POST /api/study-sessions (200 on replay, 409 reused key, race-safe),
      `activity.days[].active`, `LessonOut.previous_status`; tests incl. race, DST, midnight
- [x] Frontend: `progress.js`, `progress-actions.js` (drift-free timer, pause, checkpoint/freeze,
      idempotent saves, unsaved banner, complete/skip/un-skip, manual log, delete), server
      metrics in dashboard / progress / top-bar streak / goal ring / chart / history
- [x] Tests: `npm test` 215 (168 pass, 47 live skipped); live 38/38 (progress 10)
- [x] Builds secret-free (bundle 213.3 kB)
- [x] Final backend run (after all 10E changes): PostgreSQL 883 passed (99.40 %), SQLite 883 passed
      (99.53 %), services 100 % on both, Ruff clean; 0008 upgrade/check/downgrade/upgrade on PostgreSQL
      (and SQLite). One existing test (`test_today_follows_the_learners_time_zone`) needed its
      exact-match expectation updated for the new `active` field — not a weakening
- [x] Bugs found by the new tests and fixed: race on the same key → 500 (rollback expired `user`,
      re-reading it autoflushed the refused row; fixed by reading the id first and expunging the
      row); metrics stale-guard shared across scopes; `session-retry` action name clash
- [ ] Browser check (no browser automation) — checklist below
- [x] Approved; committed 10E (see git log)

## Phase 10F — Quizzes and weak topics (F4)
- [x] 10E committed `6fd15e9`
- [x] Backend gap closed: `GET /api/quiz-attempts/{id}` (owner only; same result as the
      submission, + `course_id`; results after refresh and 409 already_submitted recovery);
      completed_at normalised to UTC; tests incl. security matrix (218 pass)
- [x] Frontend: `quizzes.js`, `quiz-actions.js`, connected hub / quiz / results / topic table /
      recommendations; draft kept for the tab; server-only scoring and labels
- [x] Live launcher: fake AI also answers quiz requests (valid / invalid for "Broken AI…")
- [x] Tests: `npm test` 240 (185 pass, 55 live skipped); live 55/55 (quiz 8, notes 9, 10A–E 38)
- [x] Builds secret-free (bundle 224.3 kB)
- [x] Full backend regression: PostgreSQL 16 892 passed (99.32%), SQLite 892 passed (99.45%),
      services 100%, Ruff clean (run sequentially after the recovery below)
- [ ] Browser check (no browser automation) — checklist below
- [x] Report delivered; approved 2026-11-30 and committed as "feat(frontend): phase 10F quizzes, attempt history and topic recommendations"

## Phase 10G — Study planner (F5)
- [x] 10F committed `4f20704`
- [x] Read PRD F5 / Journey 6 / US-24–27, api-contracts (planner), Phase 9 planner + membership
- [x] **No backend or database change needed**: every endpoint, rule and error code already
      exists (Phase 5–9). The frontend only sends settings and shows the server's plans.
      (Separately, verification found and fixed a transcript-cache race in
      `transcript_service.py`: one backend file, no schema change. See "10G verification".)
- [x] `src/api/planner.js`: list / get / course plan / combined plan (all or selected, move
      existing plans) / delete / task done-skipped / reschedule missed / add revision; mappers
      (`toFrontendPlan`, `toFrontendTask`, `toPlanBody`; Sunday = 0 ↔ `sun`)
- [x] `src/planner-actions.js`: loads every plan on entering the planner or dashboard; one
      request per action; stale-load guard (a change bumps the ticket); course_in_other_plan →
      "move into combined plan?" dialog (never silent); conflict → reload; 404 → reload;
      lesson + dashboard refresh after a task changes
- [x] Views: connected planner (same layout and classes): server health / shortfall / three
      options with the server's numbers / this week / Today in the learner's zone / missed +
      reschedule / recalculation reasons / excluded courses + move / course checklist for the
      combined plan / "Remove this plan"; dashboard "On your horizon" says "Loading" until the
      server answers; recommendations' "Add revision to plan" uses the server's `add_to_plan`
- [x] app.js: no browser `tickDay()` in connected mode (the server marks missed tasks)
- [x] Tests: `planner-actions` 12, `planner-view` 9, live `planner-live` 14
- [x] Results: see "10G verification" below
- [ ] Browser check (no browser automation) — checklist below
- [x] Transcript-cache race found by the notes live failure: fixed and covered (see below)
- [x] Report delivered; approved 2026-11-30 and committed as "feat(frontend): phase 10G study planner and revision integration"

## Phase 10H — Moving demo data into an account
- [x] 10G committed `44c06e9` (includes the transcript-cache race fix)
- [x] Read PRD §localStorage, api-contracts `import-local-data`, Phase 9 route + service
- [x] Supported by the existing backend: profile settings, courses (colour), modules, lessons
      (status, completion date, locks, durations, topics, prerequisites, notes), study sessions,
      history, quiz attempts (re-scored). **Not supported, reported in `skipped`:** plan tasks,
      revisions, planner settings, running timer, drafts, course goals, sample transcripts.
      The UI says so ("Build a new study plan in the planner"); nothing is invented.
- [x] **Approved API change (additive, no schema change):** `import_settings` (default `true`,
      the old behaviour). `false` keeps the account's profile; the UI box is unticked by default.
- [x] Frontend: `src/local-data.js` (read-only, untrusted parsing; v3 + older keys through the
      demo's `migrateLegacy`; 5 MB check), `src/api/local-import.js`, `src/import-actions.js`
      (offer → dry-run preview → confirm dialog → import; single-flight; per-account guard;
      timeout → safe retry; `409 already_imported` = already done; 422 → problems listed;
      refresh courses / profile / progress / quizzes / plans; remove browser copy only on confirm)
- [x] Views: Settings "FROM DEMO MODE" panel (connected only), dashboard offer + "Not now"
- [x] Tests: backend +3 (`test_local_import.py`: settings kept, existing data untouched,
      simultaneous imports); frontend `import-actions` 12, `import-view` 6, live `import-live` 11
- [x] Results: see "10H verification"
- [ ] Browser check (no browser automation) — checklist below
- [x] Final check: + live test of the exported-file path from another origin (empty storage →
      file → dry run → confirm → import → repeat = already imported, still 3 courses): 12/12 × 3
- [x] Report delivered; approved 2026-11-30 and committed as "feat(frontend): phase 10H local workspace data migration"

## Phase 10I — Integration, QA and release readiness
- [x] 10H committed `56b7fa4` (after a live test of the exported-file path from another origin)
- [x] Journeys A–F automated: `tests/journeys-live.test.js` (6/6, real FastAPI + fake AI)
- [x] **Real browser** (headless Chrome over DevTools, `scripts/browser-check/`): 27 + 19 checks
      pass, no console errors; screenshots in `docs/screenshots/phase-10i/`
- [x] Fixed (Low): logged-out pages sent 3 progress requests (401) each time → `routeLoaded()`
      loads server data only with a session (`src/app.js`)
- [x] Fixed (Low): import preview showed API-style reasons → learner wording (`src/views.js`),
      view test for the fallback
- [x] Security audit, dependency audits, migrations round-trip on both databases
- [x] Measured: N+1 in `plan_courses()` (29 → 264 statements per course detail at 50 courses
      with a combined plan): **documented with a proposed fix, not applied (needs approval)**
- [x] Full results, matrix, findings, deployment plan: **`docs/release-readiness.md`**
- [x] README "Deliberate limits" no longer says there is no backend (demo vs connected mode)
- [x] Hardening: **M1 fixed** (`readable_courses()` batch, same access rule; regression test;
      50-course course detail 264 → 19 statements); **CSP** prepared and verified in Chrome
      (`deploy/cloudflare-pages/`, 69 browser checks, no violations, not deployed); **CI**
      migration check fixed (0006 → newest); **real YouTube** verified; final regression
      897/897 on both databases — details in `docs/release-readiness.md` and `docs/deployment.md`
- [x] Pushed `feature/backend` (13 commits, `4f98502`); **GitHub Actions run 46467522191: all 3
      jobs green** (tests on PostgreSQL + SQLite, Docker image, Compose)
- [x] Real Groq (4 requests): path AI ✓, lesson quiz AI ✓, topic practice AI ✓ (relevance weak),
      notes → rule_violation fallback (rule unknown); ~7.5k tokens, < 0.005 USD
- [x] Real YouTube: playlist + single-video import, unavailable video, malformed playlist,
      transcripts, persistence after restart ✓
- [x] Found: uvicorn access-log lines crashed the redaction filter → fixed locally with 3 tests,
      900/900 on both databases; old-vs-new differential redaction test: never weaker —
      committed as "fix(backend): keep uvicorn access-log records formattable while redacting secrets"
- [ ] Pre-existing redaction gaps (bare JWT, database-URL password, Argon2 salt/hash after the
      first comma): proposed fix, **awaiting approval**
- [x] Logging fix pushed (`afba895`); Groq notes diagnosis: 2 runs, both AI notes passed every
      rule → the earlier failure was occasional, not systematic (failing rule unknown)
- [x] Release audit: production guard, JWT, Docker, builds, CSP limits, demo untouched
- [x] Found: `FORWARDED_ALLOW_IPS=*` would let callers forge their IP (login limits bypass) —
      guide corrected (leave unset for staging); **production client-IP decision pending approval**
- [x] Docs committed `a88b65a` (not pushed)
- [x] Hardening committed (`250f77b`, `e2b9182`, `d19706e`): safe client IP (`TRUSTED_PROXY_HOPS`, internal-
      network boundary, production refuses `FORWARDED_ALLOW_IPS=*`); the three redaction gaps
      fixed; metadata-only AI validation diagnostics — 949/949 on PostgreSQL and SQLite
- [x] Cross-browser: Chromium 150, Firefox 131, WebKit 18 — 34/34 each (desktop + mobile size),
      CSP enforced; axe: no critical, pre-existing contrast/landmark issues reported, not changed
- [ ] Real Safari, a physical phone, VoiceOver; accessibility fixes (need approval); measure
      `TRUSTED_PROXY_HOPS` on staging
- [ ] Still pending: Docker locally, Safari, Firefox, a real phone, a screen reader, AI notes
      passing the rules, deployment
- [x] Report delivered; approved 2026-11-30 and committed as "feat(qa): phase 10I journeys, browser checks and release readiness"

## Later subphases (not started)

## How to test 10A yourself
1. Frontend unit tests (no server): `npm test` → 81 pass (the 6 live tests are skipped).
2. Start a throwaway backend (separate database, mock AI, random secret) in one terminal:
   ```bash
   cd backend
   export DATABASE_URL=sqlite+aiosqlite:///./phase10-try.db AI_PROVIDER=mock \
          JWT_SECRET=$(python3 -c "import secrets;print(secrets.token_urlsafe(48))") \
          CORS_ORIGINS=http://localhost:5173
   uv run alembic upgrade head && uv run uvicorn app.main:app --port 8010
   ```
3. In another terminal, from the repository root:
   `LEARNPATH_LIVE_API=http://localhost:8010 node --test tests/api-live.test.js` → 6 pass.
4. Try a failure yourself: stop the backend (Ctrl-C) and run step 3 again → the health test
   fails with kind `network`, exactly what the app will show as "We couldn't reach…".
5. Delete `backend/phase10-try.db` afterwards (it's git-ignored anyway).
6. Demo mode: `npm run dev` with no `.env.local` → the app is exactly as before.

## How to test 10B yourself (real UI)
1. Terminal 1 — throwaway backend (as in 10A, port 8010, `CORS_ORIGINS=http://localhost:5173`).
2. Terminal 2 — `echo 'VITE_API_URL=http://localhost:8010' > .env.local && npm run dev`
   (Vite reads `.env.local` at start; it's git-ignored).
3. Open http://localhost:5173 → you're sent to **Log in**. Try: empty submit (inline errors),
   **Create an account**, then the same email again (“already exists”), a wrong password.
4. After login: the sidebar shows your name and “Saved to your account”; the pill says “Your
   account”. Settings → change name, level, daily goal → **Save** → refresh the page: still
   there. Dashboard → daily goal → change → refresh: still there.
5. Try a course action (e.g. Create course → save): “This part isn't connected to your account
   yet. Nothing was changed.” (10C connects it).
6. Settings → **Log out** → back at Log in; browser back button can't reach your pages.
7. Log in as a second account in the same tab: none of the first account's data appears.
8. Stop the backend and refresh: “A little detour … couldn't reach your learning workspace”
   with **Try again** — never the demo data. Start it again → Try again → you're back.
9. Expiry: DevTools → Application → Session Storage → edit `learnpath:session` and change one
   character of the token → refresh → “Your session has ended. Please log in again.”
10. Demo: `rm .env.local && npm run dev` → the original sample workspace, unchanged.

## How to test 10C yourself (real UI)
1. Terminal 1 — the live test server (real API, fake YouTube, mock AI, throwaway database):
   ```bash
   cd backend
   export DATABASE_URL=sqlite+aiosqlite:///./phase10c-try.db AI_PROVIDER=mock \
          JWT_SECRET=$(python3 -c "import secrets;print(secrets.token_urlsafe(48))") CORS_ORIGINS=http://localhost:5173
   uv run alembic upgrade head && uv run python scripts/live_test_server.py
   ```
2. Terminal 2 — `echo 'VITE_API_URL=http://localhost:8010' > .env.local && npm run dev`
3. Register, then **Create a course** (title ≥ 3 chars, description ≥ 10). Refresh → still there,
   with its colour. Edit it, change the level. Delete a second course (confirmation first).
4. Course page → **Set learning goal** → finish the wizard → a path is built (rule-based with
   mock AI; the toast says so). Lock a module, then **Regenerate** it → “Unlock this item…”.
5. Add a module and a lesson with `https://vimeo.com/76979871` and 12 minutes → duration shown.
   Move lessons up/down; move one before its prerequisite → the “keep order / undo” dialog.
6. **Import** with `https://www.youtube.com/playlist?list=PLlivetestplaylist01` → “Processing…”,
   then “Import complete”: 4 videos, 1 private skipped. Try `https://example.com/x` (inline
   error) and `…?list=PLlivetestprivatelist` (“doesn’t exist or isn’t public”, Try again).
7. `…?list=PLlivetestslowimport` → leave the page during “Processing…”, come back → it resumes.
8. Log out during a slow import, log in as another account → none of the first one’s courses.
9. Stop the backend and click anything that saves → a clear error, nothing changes.
10. Real Groq (optional, uses credits): start the normal backend with your `backend/.env`
    instead of the live test server, regenerate one path, and check the toast says “designed
    by AI”. Imports then use real YouTube.
11. Demo: `rm .env.local && npm run dev` → the original workspace.

## 10C manual browser checklist (5 minutes)
- [ ] Log in → dashboard and course cards look exactly as before (colours, spacing, sidebar)
- [ ] Create a course → it appears; refresh → still there with the same colour
- [ ] Goal wizard → path built; the course page badge says “Sample curriculum” (mock AI)
- [ ] Edit a lesson → lock icon; move a module up/down; delete a lesson (confirmation first)
- [ ] Import `…?list=PLlivetestslowimport` → “Processing…” → **refresh the page** → the import
      screen shows “Processing…” again and then “Import complete” (no duplicate import)
- [ ] Course page badge now says “From your videos”; refresh → unchanged
- [ ] Narrow the window to phone width → layout as before; menu works
- [ ] Log out during an import → no errors; log in as someone else → their own courses only

## Controlled real Groq + YouTube smoke test (optional, spends a few Groq tokens)
1. Use a **throwaway** database and your real `backend/.env` (it has `GROQ_API_KEY`):
   `cd backend && DATABASE_URL=sqlite+aiosqlite:///./smoke.db uv run alembic upgrade head &&
    DATABASE_URL=sqlite+aiosqlite:///./smoke.db uv run uvicorn app.main:app --port 8010`
2. `echo 'VITE_API_URL=http://localhost:8010' > .env.local && npm run dev`, register.
3. Create one course, run the goal wizard once (one AI call). The badge must say
   **“AI-designed path”** only if Groq answered validly; otherwise “· AI unavailable” and the
   reason is in `GET /api/courses/{id}` → `path_fallback_reason`.
4. Import one small public playlist (≤ 10 videos) → real titles/lengths; the badge says
   “From your videos · grouped by AI” or “From your videos” (+ reason) — never guessed.
5. Stop the server; delete `backend/smoke.db`. Check the Groq console for the token count.

## 10D manual browser checklist
- [ ] Open a lesson with a YouTube video → “Opening your notes…” → “No notes yet.” (first time)
- [ ] **Generate notes** → “Generating your notes…” (button disabled) → notes appear; footer
      says where they came from; refresh → same notes
- [ ] A Vimeo / no-video lesson → **Generate** → “No transcript available.” with the reason →
      **Generate from title & description** → badge “AI · from title & description”
- [ ] **Edit notes** → change the summary → Save → “Edited”; refresh → kept
- [ ] Regenerate a section → “Replace your edited notes?” → Cancel (nothing changes) → again →
      Replace → only that section changes → **Undo last regeneration** → your edit is back
- [ ] Open the editor, type, close without saving → “kept until you save”; reopen → text back
- [ ] Stop the backend → Save → error shown, dialog stays open with your text
- [ ] Revision notes containing `<script>` show as text (as the fake AI writes in live tests)
- [ ] Phone width: notes readable; headings and lists intact

## Controlled real Groq notes smoke test (optional, ~1 Groq call)
With the smoke backend from 10C (real `backend/.env`, throwaway database): add a lesson with a
captioned public YouTube video, **Generate notes** once. Footer “Generated by AI from the video
transcript” = Groq answered and passed validation; “Sample notes · not generated from this
video” + a toast naming the reason = fallback (the API response's `fallback_reason` and `model`
say which). Delete `smoke.db` afterwards.

## 10E manual browser checklist
- [ ] New account → Progress: zeros and “New streak started — keep going!”; chart all empty
- [ ] Open a lesson → Start timer → wait 2 min → Pause → wait → Resume → 1 min → Stop → toast
      “3 min … saved”; Progress → today 3 min; refresh → same
- [ ] Start a timer, refresh the page mid-session → the banner shows it **paused** with the time so far
- [ ] Stop the backend, stop a timer → “isn’t saved yet” banner → start the backend → Try again
      → saved once (today’s minutes don’t double)
- [ ] Complete a lesson → course % and dashboard update; click again → no change
- [ ] Skip / restore a lesson → completion % excludes it, then includes it again
- [ ] Log time manually for yesterday → streak 2; delete the log → streak back
- [ ] Settings → daily goal 60 → the ring and “minutes left” change at once
- [ ] Log out with a timer open → “Save your focus session first?”
- [ ] Phone width: dashboard, progress cards and chart as before

## Pending real-world verification (carry forward until deployment)
- [x] Real browser check in headless Chrome (Phase 10I, 46 checks); still pending: Safari, Firefox, a real phone, a screen reader
- [ ] Real Groq: path generation (10C), notes (10D) and quizzes (10F) — controlled smoke tests documented above
- [ ] Real YouTube: playlist + single-video import and transcripts (10C/10D smoke tests)
- [ ] GitHub Actions + Docker on the commits after `df5d012` (not pushed yet), incl. the
      `FORWARDED_ALLOW_IPS` Dockerfile change
- [ ] Docker locally (not available on this Mac); Compose `frontend` / `db-test` profiles

## 10F manual browser checklist
- [ ] Quizzes page, new account → “Loading…” then empty history, no labels, no recommendations
- [ ] Start mixed practice → “chosen from your course’s question bank”; answer some → refresh
      → the quiz and your answers are still there
- [ ] Submit with one open → “A few answers are still open” → Cancel → nothing sent → Submit anyway
- [ ] Results: server score, unanswered count, correct answers + explanations; refresh → same
- [ ] Stop the backend → Submit → “aren’t submitted yet”, answers kept → restart → Submit → one attempt
- [ ] Get a topic Weak (answer it wrongly 4 times) → recommendation card with its lessons and
      “Practise <topic>” → practise well → label improves, card disappears
- [ ] A lesson with notes → lesson practice → (with Groq) “written by AI”; without → “question bank”
- [ ] Phone width: question cards and results as before

Real Groq quiz check (optional, ~1 call): with the smoke backend, generate one lesson quiz for a
lesson that has notes → the toast says “written by AI…”; otherwise the response's `source` and
`fallback_reason` say why not.

## 10F recovery: PostgreSQL failure and two matrix errors (2026-11-30)

**What happened.** The first full regression was stopped by Claude Code because the Mac was
critically low on memory. Before the stop, PostgreSQL showed 888 passed, 1 failed, 2 errors, and
SQLite never ran.

**1. `test_an_attempt_reads_back_exactly_as_it_was_submitted` (a real bug)**
- Reproduced alone on PostgreSQL. `completed_at` was identical in both responses
  (`…26.636791Z`). The only difference was the **order** of `topic_results` and
  `topic_performance`:
  - submit returned Variables, Functions, Arrays, DOM (question order, from the Python dict)
  - the read-back returned Functions, Arrays, DOM, Variables
- Root cause: `quiz_attempts.topic_results` is a JSON column, which is **JSONB on PostgreSQL**.
  JSONB does not keep object key order (it sorts keys by length, then bytes), while SQLite stores
  the text as written. So any list built by iterating the stored dict changed order on PostgreSQL
  once the row was re-read. This affected the attempt read-back, `topic-performance`,
  recommendations and the adaptive history, not just the new endpoint.
- Fix (`backend/app/api/routes/quizzes.py`):
  - `_topic_order()`: one grouped query (min question position per attempt and topic)
  - `_ordered_topics()`: reorders a stored dict by that order
  - `_course_attempts()` now returns `(attempt, title, ordered_topics)`, with `QuizAttempt.id`
    added as a final tiebreak in `ORDER BY`
  - every caller uses the ordered topics
  - no schema or migration change; scoring and labels are unchanged
- Regression test: `test_topic_order_follows_the_questions_on_every_database`. With the pre-fix
  code restored, it **fails on PostgreSQL and passes on SQLite**. With the fix, it passes on both.

**2. Security-matrix ERRORs (study-plan stranger case; attempt-endpoint owner case)**
- Each case alone on PostgreSQL passes. The whole matrix run 3 times in a row: 121/121 each time.
- PostgreSQL server log: only the constraint violations the tests provoke on purpose. No FATAL,
  out-of-memory, deadlock, terminated connection or cancelled statement.
- Conclusion: **not reproducible, and no application or fixture defect found.** They coincided
  with the memory-pressure window that killed the run, but the original tracebacks were not
  captured (the output was filtered to summary lines), so the exact cause can't be proven. The
  PostgreSQL log (213 KB) has no trace of it. Recorded as environmental and unconfirmed. Both cases pass in
  both full runs since.

**Verification after the fix (sequential):**
- Targeted: quizzes, generation, security matrix, planner, progress, local import, migrations,
  docs and quiz rules: 322 passed on PostgreSQL, 322 passed on SQLite
- Full: PostgreSQL 892 passed in 3:58 (99.32%); SQLite 892 passed in 4:01 (99.45%); 0 failed,
  0 errors, 0 skipped; services 100%; Ruff clean
- Frontend: `npm test` 240 (185 pass, 55 live skipped); live quiz 8 + notes 9 = 17/17 re-run after
  the fix; 10A–10E live 38/38 (run earlier in 10F, against code not affected by the fix)

## 10G verification (2026-11-30, run sequentially)
- Targeted backend (planner, planner rules, security matrix, progress, quizzes): 216 passed on
  PostgreSQL 16, 216 passed on SQLite
- Full backend: PostgreSQL 892 passed in 3:37 (99.32%); SQLite 892 passed in 4:00 (99.45%);
  0 failed, 0 errors, 0 skipped; services 100%; Ruff clean. (No backend code changed in 10G.)
- `npm test`: 275 tests, 206 pass, 0 fail, 69 live tests skipped (they need a server)
- Live: 10A–10E + planner 52/52 on one server; quiz + notes 17 on the fake-AI server
- **Live failure investigated (Part 1 of the 10H request): a real backend race, fixed.**
  - The failing test: `notes-live` "AI notes from the transcript", seen once with 16/17 when
    the quiz and notes suites ran in parallel. It did not reproduce in 3 solo + 4 combined
    reruns, so I wrote a targeted reproduction instead of guessing.
  - Reproduction: two learners, a lesson each on the same *never-fetched* video, lesson
    quizzes fired at the same moment, 20 rounds → **20/20 rounds had a 500**. Server log:
    `IntegrityError: UNIQUE constraint failed: transcripts.video_id`.
  - Root cause: `transcript_service.get_transcript` read the shared cache, fetched, then
    inserted a row. Two requests for a new video both missed the cache and both inserted, and
    the second insert broke the UNIQUE `video_id` (unhandled → 500). Both live suites fetch
    `W6NZfCO5SIk` first while running in parallel, so the window was hit only sometimes.
    It was not caused by memory, fixtures or 10G code.
  - Fix (`backend/app/services/transcript_service.py`, no schema change): a new video is
    cached with `INSERT … ON CONFLICT (video_id) DO NOTHING` (PostgreSQL and SQLite dialect
    inserts). The first request's row wins, and the second carries on with the transcript it
    fetched. Updating an existing row (retry after a failure) is unchanged.
  - Regression test `test_two_learners_fetching_a_new_video_at_once_both_succeed`: two real
    sessions run concurrently. **Before the fix: failed on PostgreSQL (UniqueViolation) and
    SQLite (UNIQUE constraint)**; after: passes on both (3 rounds each, 32/32 in the file).
  - After the fix: reproduction 0/20 failures, 0 server errors; quiz + notes together 17/17 on
    5 runs on one server and on 4 fresh servers (cold cache each time), 0 server errors.
- **Final verification after the fix (sequential):** targeted transcript / notes / generation /
  quizzes / planner / security matrix 253/253 on PostgreSQL and SQLite; full backend
  **PostgreSQL 893 passed** in 3:25 (99.32%), **SQLite 893 passed** in 3:52 (99.45%), 0 failed,
  0 errors, 0 skipped, services 100%, Ruff clean; `npm test` 275 (206 pass, 0 fail, 69 live
  skipped); live 10A–10E + planner 52/52 (0 server errors)
- Builds: demo and connected, 241.0 / 241.1 kB, no secrets in either bundle

## 10G manual browser checklist
- [ ] Planner, new account with courses → "Loading your study plan…" then "blank canvas"
- [ ] Plan for one course: 60 min Mon–Fri, two weeks → On track; Week view shows weekdays only
- [ ] Deadline before the start → the server's message on the form; nothing saved
- [ ] 5 min a day, deadline today → At risk, shortfall, "+N a day", "to <date>", skip minutes;
      Long session labels
- [ ] Complete a task → the lesson shows Completed; skip a task → the lesson shows Skipped and
      leaves the plan; refresh → the same plan
- [ ] Plan for All courses with a course that has its own plan → it's listed as keeping its plan;
      "Move into this plan" → confirm → its completed tasks appear in the combined plan
- [ ] Choose that course in "Plan for" → its tasks only, "part of your all-courses plan", Build
      disabled
- [ ] Add a new course → planner shows "you have a new course…" → Recalculate → it's included
- [ ] Practice: get a topic Weak → "Add revision to plan" → "Revise: <topic>" (15 min) appears
      after its lesson; again → "already in your plan"
- [ ] Remove this plan → confirm → plan gone; lessons and progress still there
- [ ] Dashboard "On your horizon" lists today's server tasks
- [ ] Stop the backend → planner shows "couldn't be loaded" + Try again; log in as another
      account → none of the first account's plan appears
- [ ] Phone width: availability panel, week grid and task cards as before

## 10H verification (2026-11-30, run sequentially)
- Targeted backend (local import, security matrix, docs, auth, profile): 209 passed on
  PostgreSQL 16, 209 passed on SQLite
- Full backend: **PostgreSQL 896 passed** in 3:24 (99.38%); **SQLite 896 passed** in 3:54
  (99.51%); 0 failed, 0 errors, 0 skipped; services 100%; `local_import.py` route 99%; Ruff clean
- `npm test`: 304 tests, 224 pass, 0 fail, 80 live tests skipped (they need a server)
- Live, fresh servers, full logs kept: plain server 63/63 (10A–10E, planner, import), fake-AI
  server 17/17 (quiz, notes), 0 server tracebacks
- Builds: demo 253.0 kB, connected 253.1 kB, no secrets in either bundle

## 10H manual browser checklist
- [ ] In the demo build (no `VITE_API_URL`), change something so the browser has demo data
- [ ] Open the connected build **on the same origin** (localStorage is per origin), log in →
      dashboard "We found learning data from demo mode…" → "Not now" hides it for this tab
- [ ] Settings → "FROM DEMO MODE" shows what was found → "Check what will be imported" →
      the server's counts, "What won't be imported" (plan tasks…), both settings side by side
- [ ] Cancel → nothing saved (courses unchanged)
- [ ] Import with the box unticked → confirm → courses / lessons / notes / sessions / attempts
      appear; profile name and daily goal unchanged; the dashboard and progress update
- [ ] Refresh → the panel says "already in your account"; no duplicates
- [ ] "Remove the browser copy" → confirm → the demo build starts fresh; still logged in
- [ ] Different origin (e.g. the Cloudflare Pages demo → local app): Export workspace JSON in the demo,
      then "Or choose an exported file" → same preview
- [ ] Edit the file to `"version": 2` → "older version… Nothing will be sent"
- [ ] Stop the backend during the import → "Trying again is safe" → restart → Try again → one copy
- [ ] Log in as a second account → no offer of the first account's data once it was removed;
      if the browser copy is still there, the second account can import its own copy
- [ ] Phone width: the panel fits as the other Settings panels do
