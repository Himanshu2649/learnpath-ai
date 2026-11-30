# Release readiness (Phase 10I, 2026-11-30)

Branch `feature/backend` at `56b7fa4` (+ the uncommitted Phase 10I changes listed at the end).
`main` is `77f97c7`; the public demo is on Cloudflare Pages (https://learnpathai.pages.dev/),
unchanged. 9 local commits after `df5d012` are not pushed; nothing is merged or deployed.

> **Hardening update (later on 2026-11-30)** — see "Release hardening" at the end. M1 is fixed,
> a verified CSP is prepared (not deployed), the CI migration check is fixed, real YouTube is
> verified, and the final regression is 897/897 on both databases. Sections below that say
> otherwise describe the state before that update.

## Four different kinds of "done"

| Level | Status |
|---|---|
| **Implementation** | Complete for F1–F5, accounts, connected mode and demo-data import. Optional PRD items not built: calendar `.ics` export, reminders, streak freezes, the React track, a tutor-sharing UI (the backend supports it) |
| **Automated verification** | Passing: backend 896/896 on PostgreSQL 16 and on SQLite; frontend 225 tests pass, 0 fail; 87/87 live tests against a real FastAPI; 46/46 real-browser checks (headless Chrome) |
| **Real-world verification** | **Pending:** real Groq, real YouTube, Docker / Compose of the current commit, GitHub Actions of the commits after `df5d012`, other browsers (Safari, Firefox), a real phone, a screen reader |
| **Production readiness** | **Not yet:** never deployed; one measured performance issue (M1) to decide on; in-memory rate limits mean one backend instance (see below) |

## Feature verification matrix

Status: **V** = verified by automated tests with evidence; **V+B** = also exercised in a real
browser; **P** = partially verified (what is missing is named); **U** = unsupported by design.

| # | Feature | Status | Evidence |
|---|---|---|---|
| 1 | Registration | V+B | `test_auth.py`, `auth-live`, journey A; browser: register, validation, lands on dashboard |
| 2 | Login, logout, session expiry | V+B | `auth-live` (expired token, refresh restore), journey F (rejected token forgotten); browser: protected-route redirect, logout, refresh keeps session |
| 3 | Profile and settings | V (browser: page renders) | `test_profile.py`, `auth-live`; saving from the page not clicked in the browser |
| 4 | Dashboard | V+B | `progress-live`, journey A; browser: empty and populated dashboard, mobile/tablet layout |
| 5 | Course management | V+B | `courses-live`; browser: create with validation, list, delete → dialog → Cancel keeps it |
| 6 | Module and lesson management | V | `courses-live`, `test_courses.py`; not exercised in the browser |
| 7 | AI learning paths | P | `test_generation.py`, journey A (path built, source labelled); **real Groq pending** |
| 8 | YouTube playlist import | P | `courses-live` with a fake YouTube; **real YouTube pending** |
| 9 | Video lessons | V+B | link validation tests; browser: lesson page with video resource |
| 10 | AI Smart Notes | P | `notes-live` (fake AI: valid / invalid / no transcript), browser shows notes; **real Groq pending** |
| 11 | Notes editing, regeneration, undo | V | `notes-live`, `test_notes.py`; not exercised in the browser |
| 12 | Lesson progress | V+B | `progress-live`, journeys A/B; browser: task complete updates the lesson |
| 13 | Study timer and manual log | V | `progress-actions` tests, `progress-live` (idempotent sessions); timer not run in the browser |
| 14 | Streaks and analytics | V+B | `progress-live` (time zones, gaps); browser: streak and lesson counts on the dashboard |
| 15 | AI quiz generation | P | `quiz-live` (fake AI valid / invalid → bank); **real Groq pending** |
| 16 | Server quiz scoring | V+B | `quiz-live`, `test_quizzes.py`; browser: submit → server-scored results |
| 17 | Attempt history | V+B | `quiz-live`, journey B; browser: results survive a refresh |
| 18 | Weak-topic analysis | V+B | `quiz-live`, journey B; browser: Weak / Needs review labels |
| 19 | Recommendations | V | `quiz-live`, journey B, view tests; not clicked in the browser |
| 20 | Topic practice | V | `quiz-live`, journey B |
| 21 | Individual study plans | V | `planner-live` |
| 22 | Combined plans | V+B | `planner-live`, journey C; browser: built from the form, week view |
| 23 | Capacity and feasibility | V | `planner-live` (shared capacity, At risk + options), view tests |
| 24 | Task complete / skip | V+B | `planner-live`, journey C; browser: complete |
| 25 | Recalculation | V | `planner-live` (3× recalculation keeps done work), journey C |
| 26 | Revision tasks | V | `planner-live`, journey C |
| 27 | Browser (localStorage) migration | V | `import-actions`, `import-live`; same-origin detection not run in the browser |
| 28 | Exported-file migration | V+B | `import-live` (other origin), journey D (the demo's real seed); browser: file → preview → confirm → import |
| 29 | Demo mode | V+B | demo unit tests (`domain`, views in demo mode); browser: sample dashboard and planner without login |
| 30 | Connected mode | V+B | everything above |
| — | Planner data in the import | U | the backend doesn't import plan tasks / planner settings; the UI says so |
| — | Calendar export, reminders, streak freezes | U | optional PRD items, not built |

Requirement-level traceability (84 PRD rows) is in `prd-traceability.md`.

## End-to-end journeys (`tests/journeys-live.test.js`, 6/6)

Through the frontend's own service layer against a real FastAPI with fake AI (not a browser):
A new learner · B returning learner after a refresh · C combined planning · D demo migration from
the demo's real `createSeed()` export · E isolation across courses, lessons, notes, attempts,
progress, sessions and plans · F backend down, timeout, rejected token, invalid input, duplicate
session and quiz submissions, stale response after logout, with confirmed data intact.

## Test results (run one after another)

| Suite | Collected | Passed | Failed | Errors | Skipped | Time | Coverage |
|---|---|---|---|---|---|---|---|
| Backend, PostgreSQL 16 | 896 | 896 | 0 | 0 | 0 | 204.5 s | 99.38 % (services 100 %) |
| Backend, SQLite | 896 | 896 | 0 | 0 | 0 | 234.9 s | 99.51 % (services 100 %) |
| Security matrix alone (PG / SQLite) | 121 / 121 | 121 / 121 | 0 | 0 | 0 | 34 / 41 s | — |
| Frontend `npm test` | 312 | 225 | 0 | — | 87 (the live tests) | 6.4 s | not measured |
| Live, mock-AI server (10A–E, planner, import) | 64 | 64 | 0 | — | 0 | 26 s | — |
| Live, fake-AI server (quiz, notes, journeys) | 23 | 23 | 0 | — | 0 | 7 s | — |
| Real browser, two passes | 46 | 46 | 0 | — | 0 | a few minutes (not timed) | — |

- Ruff `check`: clean (the project's gate). `ruff format --check` would reformat 104 files: the
  project never adopted the formatter and CI doesn't run it, so this is informational.
- Migrations on fresh databases, PostgreSQL 16 and SQLite: `upgrade head` → `check` (no
  differences) → `downgrade base` → `upgrade head` → `0008 (head)`.
- Builds: demo JS 253.6 kB (84.9 kB gzip), CSS 331.2 kB (50.4 kB gzip); connected JS 253.7 kB.
  No secrets in either bundle; the API URL is present only in the connected build.
- Dependencies: `npm audit --omit=dev` 0; `pip-audit` (locked runtime) 0; 4 moderate dev-only
  advisories (`glob`/`minimatch` via `@gltf-transform/cli`).
- **Carried forward:** two security-matrix setup errors seen once in Phase 10F during memory
  pressure; never reproduced (121/121 in every run since); cause unconfirmed.

## Browser verification

Headless Chrome 150 driven over the DevTools Protocol by `scripts/browser-check/*.mjs` (no extra
packages), against the connected build on `localhost:5173`, a live backend with fake AI, and
the demo build on `localhost:4174`. Screenshots: `docs/screenshots/phase-10i/`.

- **Pass 1 (27 checks):** protected routes, registration and its validation, empty states,
  course form validation, create, refresh persistence, confirmation dialog + Cancel, keyboard
  Tab focus, offline error + Try again recovery, tablet (820 px) and mobile (390 px) without
  horizontal overflow, mobile menu + Escape, logout, account switch (no data leak), demo mode.
- **Pass 2 (19 checks):** demo export imported through the real file input (preview, unticked
  settings box, learner wording, confirm, done, settings kept), populated dashboard, plan built
  from the form, task completed, quiz started / answered / submitted, results after a refresh,
  lesson notes, mobile lesson and planner.
- Console: no errors or uncaught exceptions in either pass. Failed requests: only the deliberate
  ones (one 422 for a bad registration, two while offline).
- **Not covered:** Safari, Firefox, a real phone, touch gestures, a screen reader, the timer,
  notes editing, drag-and-drop ordering, the playlist import page.

To re-run: start `backend/scripts/live_test_server.py` (`LIVE_FAKE_AI=1`, `PORT=8012`,
`CORS_ORIGINS=http://localhost:5173`), build with `VITE_API_URL=http://localhost:8012`, serve with
`npx vite preview --outDir <dir> --port 5173 --strictPort`, start Chrome with
`--headless=new --remote-debugging-port=9222 --user-data-dir=<temp dir>`, then run the scripts.

## Security audit

No Critical or High findings.

| Sev. | Finding | Evidence / action |
|---|---|---|
| Medium | Rate limits (login brute force, AI) are in-memory, per process | Correct for one backend instance; several instances would each count separately. Deploy one instance, or move the counters to Redis later |
| Medium | The JWT is in `sessionStorage`, readable by any script on the page | Mitigated: every untrusted text is escaped (`e()`, `markdown()` escapes first), server-side sanitization, no `innerHTML` of raw server HTML. Add a Content-Security-Policy at the frontend host |
| Medium | No server-side logout / token revocation | Logout forgets the token in the tab; a copied token stays valid until it expires (60 min max). Acceptable for this scope; shorten the lifetime if needed |
| Low | Fixed in 10I: while logged out, every navigation sent 3 progress requests (401) | `routeLoaded()` in `src/app.js` now loads server data only with a session; the browser re-run shows no 401s |
| Low | Fixed in 10I: import preview showed API-style reasons ("POST /api/study-plans") | learner wording per category in `views.js`, server text as fallback (escaped) |
| Low | 4 moderate advisories in dev-only tooling | not shipped in the bundle |
| Info | `FORWARDED_ALLOW_IPS=127.0.0.1` Dockerfile hardening not yet run in a container | Docker / CI pending |

Verified: Argon2id hashing (`pwdlib`); JWT HS256 with a fixed algorithm list and required
`sub`/`exp`/`iat`, secret ≥ 32 characters, placeholder refused; production refuses SQLite, CORS
`*` and http origins; CORS without credentials and with explicit methods/headers; SQL only via the
ORM (static `text()` only in index predicates); ownership on every endpoint (security matrix,
404 for other people's data); unsafe URLs dropped (`javascript:` tested); idempotency keys for
quiz attempts and study sessions; one-transaction imports with a unique once-per-learner index;
secrets redacted from logs; stale responses dropped by session epochs.

## Performance and reliability

Measured with a throwaway script (not kept in the repo) that counts SQL statements per request against the real app on SQLite, for an account imported with 3 vs 50 courses (6 lessons each) and a combined plan; timings are from this 8 GB laptop under load and only indicative:

| Request | SQL statements (3 → 50 courses) | ms (3 → 50) |
|---|---|---|
| `GET /api/courses` | 3 → 3 | 23 → 13 |
| `GET /api/courses/{id}` with no plan | 9 → 9 | — |
| `GET /api/courses/{id}` with a combined plan | 29 → 264 | 75 → 517 |
| `GET /api/study-plans/{id}` | 22 → 257 | 43 → 509 |
| Recalculate combined plan | 29 → 264 | 64 → 537 |
| `GET /api/progress/summary` | 10 → 10 | 29 → 43 |
| `GET /api/progress/activity` | 5 → 5 | 21 → 27 |
| `GET /api/study-sessions` | 2 → 2 | 9 → 9 |
| `GET /api/study-plans` | 3 → 3 | 9 → 8 |
| Topic performance | 4 → 4 | 16 → 7 |

- **M1 (Medium, measured) — FIXED in the hardening update: N+1 in `plan_courses()`** (`backend/app/api/planning.py:92`): each
  course of a plan is loaded one by one (~5 statements each). It is reached from every course
  detail (`plan_needs_recalculation`) and plan read. Fine at 3–5 courses; at 50 it is ~0.5 s per
  request. **Proposed fix (not applied, needs approval):** load the plan's courses in one
  `select … where id in (…)` with the same readability rule and eager-loaded structure.
- **M2 (Low, measured): sign-in loads every course's detail** (`courses.loadAll()`: 1 + C
  requests in parallel). With M1 and 50 courses in a combined plan, that is ~13,000 statements
  per sign-in. Fixing M1 removes most of it.
- Dashboard visit after sign-in: 1 + P planner requests (P = number of plans), progress from cache.
- Bundle: JS 84.9 kB gzip, CSS 50.4 kB gzip; three.js is a separate lazy chunk.
- Theoretical, not measured: playlist imports run in-process (`BackgroundTasks`); a restart
  interrupts them and they're reported failed (`TASK_STALE_MINUTES`), never stuck. AI calls time
  out at 30 s with 2 retries (backend) and 90 s (browser). The connection pool uses
  `pool_pre_ping`. `GET /api/courses` isn't paginated (bounded by one learner's courses).
- Found and fixed in 10G verification: a transcript-cache race (500 on two simultaneous first
  fetches of a video) → `ON CONFLICT DO NOTHING`, with a regression test.
- Test runs need sequential execution on this 8 GB machine (memory pressure once stopped a run).

## External services (not run in this phase)

| Check | Status | How to do it |
|---|---|---|
| Real Groq | Pending (needs your approval: spends credits) | `backend/.env` with `AI_PROVIDER=groq` and your key; `uv run python -m scripts.ai_check --ping` (1 tiny call); then one path, one notes and one quiz generation in the app; confirm the "written by AI" labels |
| Real YouTube | Pending | With the normal backend (no live-test fakes): import a short public playlist; generate notes for a captioned video; confirm `transcript_status: available` |
| Docker / Compose | Pending (Docker isn't installed here) | `docker compose up --build`; `curl localhost:8000/api/health`; `docker compose exec backend id` (non-root); confirm migrations reach `0008` |
| GitHub Actions | Pending (last green: `cef0480` / `df5d012`) | Runs when you push `feature/backend`; it covers Ruff, migrations, PostgreSQL tests with ≥ 85 % coverage, the Docker build and Compose |

## Deployment plan (nothing deployed)

1. **Keep the public demo** on Cloudflare Pages (`learnpathai.pages.dev`) exactly as it is.
   (Full, current guide: `docs/deployment.md`.)
2. **PostgreSQL:** a managed PostgreSQL 16 (for example Neon, Supabase or the backend host's
   own). Enable daily backups; note the connection string as `postgresql+asyncpg://…`.
3. **Backend:** a container host that builds `backend/Dockerfile` (for example Render, Railway,
   Fly.io). One instance (in-memory rate limits). Environment, no values here:
   `ENVIRONMENT=production`, `DATABASE_URL`, `JWT_SECRET` (`python -c "import secrets;
   print(secrets.token_urlsafe(48))"`), `CORS_ORIGINS=https://<connected frontend origin>`,
   `AI_PROVIDER`, `GROQ_API_KEY`, optionally `GROQ_MODEL`, `ACCESS_TOKEN_EXPIRE_MINUTES`,
   `AI_RATE_LIMIT_PER_MINUTE`, `LOGIN_MAX_FAILURES_PER_*`, `LOG_LEVEL`, and
   `FORWARDED_ALLOW_IPS=<the host's proxy address>`. Secrets go in the host's secret store only.
4. **Migrate** before the first start: `alembic upgrade head` (the Compose `migrate` service does
   this; on a host, a release command). Take a `pg_dump` before every later migration.
5. **Health:** the host checks `GET /api/health`; the image has its own `HEALTHCHECK`.
6. **HTTPS** everywhere: production refuses http CORS origins; the host terminates TLS.
7. **Connected frontend:** build with `VITE_API_URL=https://<api origin>` and deploy to a
   *different* static site from the demo (for example Netlify, Vercel, Cloudflare Pages, or a
   second Pages site). Add a Content-Security-Policy if the host allows headers.
8. **Order:** database → backend (env, migrate, health) → CORS with the real frontend origin →
   frontend → smoke tests.
9. **Smoke tests:** health 200; register, log in, refresh; create a course and a path; import a
   playlist; generate notes; take a quiz; build a plan; import a demo export in a fresh account;
   a second account sees nothing of the first; the demo site still works.
10. **Logging:** the backend logs to stdout with secrets redacted; use the host's log viewer.
11. **Rollback:** redeploy the previous image (code). If a migration must be undone,
    `alembic downgrade <previous revision>` after a backup, or restore the `pg_dump`.
    The frontend: redeploy the previous build.
12. **Costs (estimates, check current pricing):** free tiers exist for static hosting, small
    containers and small PostgreSQL databases, with limits (sleeping instances, cold starts of
    several seconds, storage caps, short backup retention). Always-on paid starter tiers are
    typically a few to a few tens of USD per month per service. Groq is billed per token; this
    app's generation endpoints are rate-limited per user (10 per minute by default).

## Manual checklist still to do

- [ ] Real Groq smoke test (above), with your approval
- [ ] Real YouTube playlist import and transcript notes
- [ ] `docker compose up --build` on a machine with Docker
- [ ] Push to run GitHub Actions on the current commits (your decision)
- [ ] Safari and Firefox: the Phase 10 browser checklists in `phase-10-progress.md`
- [ ] A real phone: navigation, planner week view, quiz answering, timer
- [ ] Keyboard-only and screen-reader pass (VoiceOver): forms, dialogs, toasts
- [ ] Timer start / pause / stop and manual logs in the browser
- [ ] Notes edit / regenerate / undo and playlist import page in the browser

## Release hardening (after the Phase 10I report)

**M1 fixed** (`backend/app/api/access.py` `readable_courses()`, `backend/app/api/planning.py`
`plan_courses()`): a plan's courses are read in one query, with the same access rule as
`get_course` (yours, or shared), instead of one `get_course` per course. Regression test
`test_a_combined_plans_size_doesnt_multiply_database_work` failed before the fix on both
databases (24 → 54 statements for a course detail, 17 → 47 for a plan read, 2 → 8 courses) and
passes after (equal). Re-measured with 50 courses in a combined plan: course detail 264 → **19**
statements (517 → ~104 ms), plan read 257 → **12**, recalculation 264 → **19**; the counts no
longer depend on the number of courses. Targeted planner / security / course / import / quiz
tests: 258/258 on PostgreSQL and SQLite.

**CSP prepared and verified, not deployed:** `deploy/cloudflare-pages/{demo,connected}/_headers`,
explained in `docs/deployment.md`. Testing it changed the draft twice, on evidence: three.js
reads model textures from `blob:` (`connect-src`/`img-src blob:`) and decodes meshopt-compressed
models with WebAssembly (`'wasm-unsafe-eval'`, not `'unsafe-eval'`). With the final policy
enforced: 3D companion at all three quality levels 4/4, browser passes 27/27, 19/19 and a new
features pass 19/19 (same-browser import with confirmed removal, path generation, notes generate
+ edit + refresh, timer 18 → 19 minutes today, safe video link, weak-topic practice, offline quiz
keeps answers then submits once, mobile results). **69 checks, no console errors, no CSP
violations.** The live demo build has no `_headers`; nothing changed there.

**CI fix:** the Compose job asserted `alembic_version = 0006`; the project is at `0008`, so the
next push would have failed. It now compares with the newest migration file (dry-run: accepts
0008, rejects 0006; YAML parses). Not run on GitHub (nothing pushed).

**Real YouTube (no key, ~6 requests):** video metadata ✓, transcript of `W6NZfCO5SIk` (38,881
characters) ✓, non-existent video → `unavailable` ✓, missing transcript → `TranscriptMissing` ✓,
a real playlist capped at 3 videos ✓, malformed playlist → yt-dlp error, mapped by the import
job to `fetch_failed` ✓. **Real Groq: not called** (configured: `groq`, `openai/gpt-oss-120b`,
key set); smoke test and usage estimate in `docs/deployment.md` §7.

**Docker:** not available on this Mac (no docker/podman/colima/OrbStack) → exact commands in
`docs/deployment.md` §8; still pending.

**Final regression (sequential):**

| Suite | Collected | Passed | Failed | Errors | Skipped | Time | Coverage |
|---|---|---|---|---|---|---|---|
| Backend, PostgreSQL 16 | 897 | 897 | 0 | 0 | 0 | 251.7 s | 99.36 % (services 100 %) |
| Backend, SQLite | 897 | 897 | 0 | 0 | 0 | 245.4 s | 99.49 % (services 100 %) |
| Security matrix alone (PG / SQLite) | 121 / 121 | 121 / 121 | 0 | 0 | 0 | 37 / 41 s | — |
| Frontend `npm test` | 312 | 225 | 0 | — | 87 (live) | 6.6 s | not measured |
| Live, mock-AI server | 64 | 64 | 0 | — | 0 | 20 s | — |
| Live, fake-AI server (incl. journeys) | 23 | 23 | 0 | — | 0 | 5 s | — |
| Browser under CSP (4 runs) | 69 | 69 | 0 | — | 0 | not timed | — |

Ruff check clean; builds: demo JS 253.6 kB / CSS 331.2 kB, connected JS 253.7 kB; no secrets
in either bundle; the API URL only in the connected build.

## Push, CI and real-service verification (2026-11-30, newly executed)

Results above this section were measured earlier and are kept as they were.

**Push:** `feature/backend` pushed (fast-forward `df5d012..4f98502`, 13 commits); `main` untouched
(`77f97c7`). Pre-push scan of all 13 commits: no secrets, keys, `.env`, databases or tokens (only
the two `.env.example` templates). The repository has no Cloudflare Pages integration (no
Cloudflare checks or deployments on GitHub); its only deployment environment is `github-pages`
from `main`, so pushing a feature branch couldn't change either public site.

**GitHub Actions** — run [46467522191](https://github.com/Himanshu2649/learnpath-ai/actions/runs/46467522191)
on `4f98502`: **success**. Lint, migrations and tests (PostgreSQL) 189 s — Ruff ✓, migrations
upgrade/check/downgrade/upgrade ✓, PostgreSQL tests with coverage ≥ 85 % ✓ (99 s), services
coverage ✓, SQLite tests ✓ (63 s). Docker image 44 s — build ✓, migrate + start in production
mode + health ✓, non-root, no `.env`/tests ✓. Compose 57 s — stack up ✓, migrations at the newest
revision ✓ (the fixed check), data survives a full restart ✓. CI uses mock AI (no Groq).

**Real Groq** (approved cap: 4 requests incl. retries; `AI_MAX_RETRIES=0`, a request counter that
refused a 5th, transcript excerpt 3,000 characters, temporary database; key never printed):

| # | Request | Result | Latency | Tokens |
|---|---|---|---|---|
| 1 | Learning path | **AI** (`path_source=ai`): 4 modules of 4–5 lessons, sensible titles and durations | 2.4 s | 1,384 total |
| 2 | Smart Notes | Groq answered, but the output **broke a notes rule** → labelled sample notes (`fallback_reason=rule_violation`); which rule is unknown (the WARNING line was filtered out of the captured output) | 3.1 s | 2,653 total |
| 3 | Lesson quiz | **AI**: 3 relevant questions on variables (mcq / true-false / mcq) | 1.5 s | 1,389 total |
| 4 | Topic practice | **AI**, scope `topic`: 3 four-option questions; server scoring ✓; every correct answer a valid option with an explanation ✓; **relevance weak**: about the transcript excerpt (what JavaScript is), not variables specifically | 2.3 s | 1,233 in + 797 out (506 reasoning) |

Total **4 requests, 7,456 tokens**. Input/output split known only for #4 (a script error after
#3 lost the per-call usage of #1–3; totals come from the server log). Estimated cost
**≈ 0.0015–0.0049 USD** (bounds from 0.15 USD/M input and 0.60–0.75 USD/M output). Not verified:
AI notes passing the rules; topic relevance with the default 12,000-character excerpt.

**Real YouTube** (mock AI, `PLAYLIST_MAX_VIDEOS=3`, plain uvicorn — not the live-test fakes):
public playlist import (freeCodeCamp uploads) ✓ 3 lessons with real titles and durations in 4.2 s;
single-video import ✓ (real title, 48.28 min) with an unavailable video reported in `skipped`
(`reason: unavailable`) ✓; malformed playlist → task `failed`, "Couldn't read the playlist from
YouTube." (`fetch_failed`) ✓; non-YouTube URL → 422 "Only https YouTube playlist links are
supported" ✓; transcripts `available` for two real videos ✓; **after a server restart** both
imported courses still have all their lessons ✓. Missing-transcript handling was checked at the
service level only (non-existent video → `TranscriptMissing`).

**Defect found and fixed locally (uncommitted, awaiting approval):** under plain uvicorn (the
Docker image's command) every access-log line raised `--- Logging error ---` (25 tracebacks in
the YouTube run): the redaction filter set `record.args = None` on every record and uvicorn's
AccessFormatter unpacks `record.args`. Not seen before because the live-test server runs with
`log_level=warning` and CI only checks `/api/health`. Fix (`app/core/logging.py`): records
without secrets are left untouched; records with secrets are redacted per argument when the
result is provably clean, otherwise collapsed as before. 3 regression tests (two fail on the old
filter). End-to-end: 0 tracebacks, access lines back, `token=[REDACTED]` in a URL.
Before committing it, a differential test ran 10 representative records (uvicorn access
lines, Bearer headers, `password=` split across format and argument, JSON bodies, dict
arguments, keys) through the **old and new filter**: identical redacted text in every case, and
0 records where the new filter leaks anything the old one didn't. Logging/security tests
183/183 on PostgreSQL and SQLite.

**Pre-existing redaction gaps found while verifying (not introduced by the fix; not changed —
need approval):** `redact()` doesn't cover (1) a bare JWT with no `Bearer`/`token=` before it,
(2) the password inside a database URL (`postgresql://user:PASSWORD@host`), and (3) the full
Argon2 hash: the pattern stops at the first comma, so the salt/hash part after
`m=…,t=…,p=…` stays visible. No code path was found that logs a database URL or a bare JWT;
SQL parameters are hidden (`hide_parameters=True`) and SQLAlchemy logs only warnings, so the
exposure is low. Proposed fix: three more patterns in `app/core/logging.py` + tests.
After the fix: backend **900/900 on PostgreSQL 16 (222 s, 99.36 %)** and **900/900 on SQLite
(241 s, 99.49 %)**, services 100 %, Ruff clean; live 64/64 + 23/23 (0 server tracebacks);
`npm test` 225 pass, 0 fail, 87 live skipped.

**Still pending:** Docker locally (not installed; CI covered build/run/Compose), Safari, Firefox,
a real phone, a screen reader, AI notes passing the rules with real Groq, deployment itself. The
two Phase 10F security-matrix setup errors remain unreproduced with no confirmed cause.

## Logging fix, Groq notes diagnosis and release audit (2026-11-30, newly executed)

**Logging fix committed** as `afba895` and pushed (`4f98502..afba895`). Verified before
committing: the 3 regression tests (2 fail on the old filter), a differential test of 10 records
through the old and new filter (identical redacted text, 0 records weaker), logging/security
tests 183/183 on PostgreSQL and SQLite, full backend 900/900 on both, Ruff clean.
**CI for `afba895`** — run [46471924948](https://github.com/Himanshu2649/learnpath-ai/actions/runs/46471924948):
**success**. Lint, migrations and tests (PostgreSQL) 159 s: dependencies from the lockfile ✓,
Ruff ✓, migrations upgrade/check/downgrade/upgrade ✓, PostgreSQL tests with coverage ≥ 85 % ✓
(82 s), services coverage ✓, SQLite tests ✓ (53 s). Docker image 39 s: build ✓ (17 s), migrate +
start in production mode + health ✓, non-root, no `.env`/tests ✓. Compose 71 s: stack ✓,
migrations at the newest revision ✓, data survives a full restart ✓. Mock AI only.

**Groq notes diagnosis** (approved: 2 more requests; both used, cap enforced, no retries):

| Run | Transcript excerpt | Result | Groq time | Tokens (in + out, reasoning) | finish |
|---|---|---|---|---|---|
| 1 | 12,000 chars (default) | **AI notes, every rule passed**: summary 139 words, 3 concepts (1 sentence each), 3 takeaways, 2 tasks | 3.9 s | 3,077 + 1,577 (907) | stop |
| 2 | 3,000 chars (the failing run's setting) | **AI notes, every rule passed**: summary 113 words, 3 concepts, 4 takeaways | 4.1 s | 1,317 + 1,574 (1,041) | stop |

Both replies: valid JSON, no schema errors, not truncated (~1,575 of 2,048 output tokens). So
the earlier `rule_violation` was **not** systematic (not the prompt, JSON, schema, missing
fields, formatting or truncation): the same input passed on a second try. It was an occasional
content-rule miss; the model works near the limits (summary 139/150 words; concepts and
takeaways at the minimum of 3). **Which rule failed then is unknown**: that reply wasn't kept and
its WARNING line was filtered out of the captured output. The fallback (labelled sample notes,
reason recorded) worked as designed; no validation was loosened. Cost of the 2 runs
≈ 0.0026–0.0030 USD; all 6 Groq requests today: 15,001 tokens ≈ 0.004–0.008 USD.
Note: the test lesson ("Variables…") points at a 48-minute general JavaScript course, so the
notes are about JavaScript in general — a test-input mismatch, not a model fault.

**Release audit (verified today):**
- Production settings guard refuses SQLite, CORS `*`, http origins, short JWT secrets and the
  example secret; accepts a valid configuration. JWT HS256, 60-minute tokens.
- Dockerfile: non-root `app` user, port 8000, `HEALTHCHECK` on `/api/health`,
  `FORWARDED_ALLOW_IPS=127.0.0.1` by default.
- Builds: demo and connected (Render-style API URL) build; no secrets in either bundle. CSP
  `_headers`: longest line ~393 of 2,000 characters, 6 of 100 rules (Cloudflare limits).
- `main` untouched (`77f97c7`); no Cloudflare integration in this repository; the public demo
  wasn't touched.

**New finding (High for public production, fixed in the docs, not in code):** the guide
recommended `FORWARDED_ALLOW_IPS=*` on Render. uvicorn 0.55 then uses the **leftmost**
`X-Forwarded-For` entry, which the caller controls, and Render's proxy appends rather than
replaces (community reports). Demonstrated with uvicorn's own code: `*` returns a forged
address. With it, the login rate limits could be bypassed by faking a new IP per attempt.
`docs/deployment.md` now says to leave it unset for staging (safe; the limits are then shared
behind Render's proxy address). Production needs a decision: trust exactly Render's proxy range
once confirmed, or read Cloudflare's `CF-Connecting-IP` (code change, needs approval).

**Still open (not changed):** pre-existing redaction gaps (bare JWT, database-URL password,
Argon2 salt/hash after the first comma); the client-IP decision above; Docker locally;
Safari/Firefox/phone/screen reader; the two unexplained Phase 10F security-matrix setup errors
(no confirmed cause).

## Security hardening (2026-11-30, newly executed; committed as `250f77b` client IP, `e2b9182` redaction, `d19706e` AI diagnostics)

**1. Client IP / login rate limits (`app/core/rate_limit.py` `client_ip()`, `app/core/config.py`).**
Vulnerability: with `FORWARDED_ALLOW_IPS=*` (the guide's earlier advice) uvicorn uses the
leftmost `X-Forwarded-For` entry, which the caller writes; Render's proxy appends rather than
replaces (community reports — Render's docs don't document it). A caller could rotate forged IPs
and never hit the login limits. Fix: forwarded headers are ignored by default
(`TRUSTED_PROXY_HOPS=0`); with `N` the N-th entry from the right is used, only when the direct
peer is on an internal network (explicit list: 10/8, 172.16/12, 192.168/16, 100.64/10, loopback,
IPv6 ULA — Python's `is_private` was rejected because it also counts documentation ranges);
too few / non-IP entries fall back to the peer; production refuses `FORWARDED_ALLOW_IPS=*`; a
DEBUG line logs only the entry count and a private-peer yes/no for measuring N on staging. Tests:
`tests/unit/test_client_ip.py` (26), 3 rate-limit integration tests (rotating forged IP still
blocked; two clients behind one proxy counted separately; a direct caller can't use the header),
2 config tests. 13 of the new tests fail on the old code. A test caught a weakness in the first
draft (a direct caller could send one forged entry), which led to the internal-network boundary.

**2. Redaction gaps (`app/core/logging.py` `_PATTERNS`).** (a) bare JWTs (no `Bearer`/`token=`)
leaked whole; (b) `scheme://user:PASSWORD@host` passwords leaked (no pattern existed); (c) Argon2
hashes leaked their salt and hash after the first comma of `m=…,t=…,p=…`. Fix: three patterns
(full Argon2 form, URL userinfo password, `eyJ….….…` tokens). Tests: 7 new secret cases (bare JWT,
PostgreSQL and Redis URLs, Argon2 salt and hash, `JWT_SECRET=`, `GROQ_API_KEY=`, `DATABASE_URL=`),
a traceback test (exception messages), and 5 "leave ordinary text alone" cases (YouTube URLs,
localhost, a password-less socket URL, emails, access lines). All 7 secret cases + the traceback
test fail on the committed filter.

**3. AI validation diagnostics (`app/ai/generation.py`, `app/ai/validation.py`).** A rejected AI
answer now logs one WARNING with metadata only: fallback reason, stable rule ids (digits replaced,
e.g. `summary_has_n_words_needs_n_n`), model, latency, total tokens, response length, failing
field paths and missing field names. Never the generated text, prompt, transcript or user data;
schema and rules unchanged. Tests plant marker text in the AI reply and prove it never reaches
the logs. No Groq calls were made.

**Regression (newly executed, sequential):** backend **949/949 on PostgreSQL 16** (230.9 s,
99.37 %) and **949/949 on SQLite** (274.3 s, 99.50 %), 0 failed / errors / skipped; services
100 %; every changed file 100 %; Ruff clean; security matrix + targeted security 229/229 on both
(before the last 3 test additions); live 64/64 (mock AI) and 23/23 (fake AI), 0 server
tracebacks; `npm test` 312 (225 pass, 0 fail, 87 live skipped); demo + connected builds, no
secrets. Frontend code unchanged in this step.

**Cross-browser (newly executed; Playwright 1.48.2 in a scratch folder — current Playwright
refuses Firefox/WebKit on macOS 12):** Chromium (Chrome 150) **34/34**, Firefox **131.0 34/34**,
WebKit **18.0 34/34**, each at 1366×900 and 390×844, against the connected build with the CSP
enforced and a live backend (fake AI): keyboard-only registration (Tab order, Enter submits),
course, goal wizard → path, notes generate, notes dialog (focus moves inside; Escape closes and
returns focus to its button), notes edit, quiz by clicking answer cards, results, plan, refresh
persistence, logout, second account can't see the first account's course, no horizontal overflow.
App console errors: none (only the expected 404 "no notes yet"). Harness artefacts, verified:
the CSP blocked Playwright's own injected `<script>`/eval in all engines (proof it's enforced) and,
in WebKit, Playwright's screenshot styles (proved: page load clean, every screenshot call
refused). **WebKit 18 ≠ Safari** (same engine, not the Safari app); **390 px emulation ≠ a
physical phone**.

**Accessibility (axe-core 4.10, 18 page scans per engine, consistent across engines):** no
critical issues. Serious: `color-contrast` — sidebar nav text `#687160` on `#eef0e6` = 4.42:1
(AA needs 4.5:1), the 9 px "YOUR WORKSPACE" label `#727b6a` = 3.83:1; `nested-interactive` — the
results page's `.score-trend` has focusable children. Moderate: `landmark-unique` (sidebar
landmark without a label), `region` (one line of the auth screen outside a landmark). All are
pre-existing design/markup issues; **not changed** (UI changes need approval). Proposed: darken
the two greys slightly, label the sidebar landmark, give the trend chart a non-interactive role.

**Still open:** a real Safari, Firefox desktop app and a physical phone; a screen reader
(VoiceOver); Docker locally; measuring `TRUSTED_PROXY_HOPS` on staging; the accessibility fixes
above; the two Phase 10F security-matrix setup errors (unreproduced, cause unconfirmed).
