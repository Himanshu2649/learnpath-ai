# Phase 10 progress checklist — frontend ↔ backend integration

Kept current while working so a session can resume safely after an interruption. Each subphase
stops for review. Nothing is merged into `main` or deployed; GitHub Pages stays on the demo.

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

## Later subphases (not started)
- [ ] 10F Quizzes and weak topics (F4)
- [ ] 10G Study planner (F5)
- [ ] 10H localStorage migration
- [ ] 10I Integration testing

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
- [ ] Real browser check of 10B–10E (no browser automation in these sessions)
- [ ] Real Groq: path generation (10C) and notes (10D) — controlled smoke tests documented above
- [ ] Real YouTube: playlist + single-video import and transcripts (10C/10D smoke tests)
- [ ] GitHub Actions + Docker on the commits after `df5d012` (not pushed yet), incl. the
      `FORWARDED_ALLOW_IPS` Dockerfile change
- [ ] Docker locally (not available on this Mac); Compose `frontend` / `db-test` profiles
