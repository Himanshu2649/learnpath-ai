# LearnPath AI · Learning Atlas

LearnPath AI (PST_PD_168) turns playlists and learning goals into structured learning paths, with notes, quizzes, progress tracking and study planning (features F1–F5 of PRD v0.3). The frontend is built with HTML5, custom CSS, JavaScript ES modules, Bootstrap 5, and Vite. It runs on its own, with no backend required (**demo mode**). Built with `VITE_API_URL`, the same frontend runs in **connected mode** against the **FastAPI + PostgreSQL backend** in [`backend/`](backend/), which adds accounts, real playlist import and Groq AI: see [Backend (extended track)](#backend-extended-track) below and [docs/deployment.md](docs/deployment.md).

## Live deployments

| Environment | URL | What it is |
|---|---|---|
| Public demo | **https://learnpathai.pages.dev/** | Cloudflare Pages, demo mode (sample data in your browser, no accounts, no AI) |
| Staging app (connected) | https://learnpath-ai.pages.dev/ | Cloudflare Pages, built from `feature/backend` with `VITE_API_URL` pointing at the staging API |
| Staging API | https://learnpath-api-staging.onrender.com/api/health | Render (free tier, so the first request after it has been idle can take up to a minute), Neon PostgreSQL |
| Production app and API | not deployed | The plan is in [docs/production-plan.md](docs/production-plan.md) |

Staging is for testing. Its data can be reset, so don't keep real study data there.

## Run locally

Requires Node.js 20.19+ or 22.12+.

```bash
npm install
npm run dev -- --port 5173
```

Open **http://localhost:5173/**.

```bash
npm test            # Pure business-rule and storage tests
npm run build      # Production frontend in dist/
npm run preview    # Preview the production build, normally port 4173
```

## What works

- Editorial “Learning Atlas” interface with responsive navigation, locally bundled fonts, custom course graphics, accessible dialogs, and reduced-motion support.
- Dashboard, course collection/search/filter, create/edit course forms, course details, resource preview, goal wizard, learning paths, lesson workspace, analytics, quizzes/results, planner, and settings.
- **F1:** subject-based sample paths, level-dependent duration estimates, topic skip suggestions requiring confirmation, prerequisites, module/lesson CRUD, drag-and-drop and up/down reordering, movement between modules, locks, and sample regeneration. Reorders that break prerequisites can be cancelled or accepted with the affected links removed. Completion is preserved when regenerated video URLs match.
- **F2:** sample transcripts and editable summaries, concepts, takeaways, safe Markdown revision notes, and practice tasks. Edited-note replacement requires confirmation with one undo. Manual lessons have explicit no-transcript and lower-confidence sample fallbacks.
- **F3:** completion, skipped counts, remaining estimates, timer start/pause/stop, manual time logs/deletion, course filtering, daily goal, current/longest streaks, seven-day chart/table, and recent activity.
- **F4:** real sample MCQ/true-false banks for JavaScript, design, Python, and learning strategies; adaptive sample selection/difficulty; lesson/module/topic practice; scoring, explanations, topic labels, revision links/tasks, attempt history, and per-course/per-quiz score trends. Unanswered submissions require confirmation; attempts cannot be submitted twice.
- **F5:** weekday availability, start/deadline validation, whole-lesson scheduling, prerequisite order, long-session flags, Today/Week views, plan health, deadline shortfall/remedies, reversible skips, missed-task rescheduling, and recalculation preserving completed tasks.
- Persistent local data, cross-tab synchronization, JSON export, legacy-data migration, corrupt/quota-error recovery, empty/not-found states, inline validation, and demo reset.
- **Connected mode only:** accounts (log in / sign up), server-side courses, notes, progress, quizzes and plans; real playlist import; Groq AI with labelled fallbacks; notes from **your own transcript** (paste it, or load an `.srt` / `.vtt` / `.txt` caption file); **Download my data** and **Delete my account** in Settings; a [privacy notice](docs/privacy.md) at `#/privacy`; one-time import of the demo's browser data into an account.

## Shishpal companion (adaptive 3D)

The dashboard's **Meet Shishpal** card shows the companion as a 3D model on devices and connections that can handle it, and as the PNG illustration everywhere else. Its nudges are rule-based and use your saved progress (streak, missed tasks, daily goal, weak topics).

**Chat.** Signed in to an account, Shishpal is a real conversational AI (Groq): the dashboard card and the full chat page (`#/shishpal`) send your message to `POST /api/chat/messages`, and the reply uses your own learning data. When AI is unavailable or over its limits, a rule-based offline helper answers and is labelled “Offline tip · not AI”. The standalone demo has no AI: its replies are rule-based tips and are labelled so. Design, limits and privacy: [`docs/shishpal.md`](docs/shishpal.md).

- **Assets:** `public/shishpal/shishpal.png` is the illustration, which is always rendered first and stays as the fallback. There are three optimized models: `shishpal-high.glb` (2.5 MB, full 195k triangles, 2048 px WebP), `shishpal-balanced.glb` (1.6 MB, 131k triangles, 1024 px), and `shishpal-low.glb` (0.8 MB, 57k triangles, 512 px). All three use Meshopt compression and quantization. They are generated from the untouched 15 MB original with `npm run optimize:shishpal`, which defaults to `../../assets/shishpal.glb`. You can pass a different path after `--`.
- **Device profile** (`src/shishpal/capabilities.js`): a score combines CPU threads, device memory, WebGL 2, max texture size and framebuffer size. Unknown values count as average. Software or major-performance-caveat WebGL forces *low*, ≤2 GB RAM or ≤2 threads forces *low*, phones are capped at *balanced*, and no WebGL means PNG only.
- **Network policy:** offline → PNG, with no requests. Save-Data, 2g or a downlink under 1 Mbps → PNG plus a **View in 3D** button. 3g or an unsupported API → the model loads when the card is on screen. Fast 4g → the model loads 600 px before the card is reached.
- **Runtime** (`src/shishpal/renderer.js`, `governor.js`): three.js is lazily imported as a separate chunk, so devices that never get 3D never download it. Rendering pauses when the card is off-screen, the tab is hidden, or the visitor leaves the dashboard, and GPU resources are disposed after 30 s away. The GLB bytes are kept, so returning never downloads the model again. An FPS governor steps quality down after three slow 2-second windows. It steps back up only after a longer healthy run and never above the device profile, with cooldowns that double after each bounce. Reduced motion renders a still pose on demand only.
- **QA overrides:** `?shishpal=high|balanced|low|png|manual|offline|fail` before the `#`, for example `/?shishpal=low#/dashboard`. `window.__shishpal()` reports the profile, the policy, the reasons, and renderer statistics.

## Key rules from the PRD

- Study estimate: video minutes × **1.5 / 1.25 / 1.1** for beginner/intermediate/advanced, plus **5 minutes** when practice tasks exist. Unknown video length uses 10 minutes and is identified.
- Completion: completed ÷ (total − skipped), rounded. Zero eligible lessons display 0%.
- Default daily goal **30 minutes**, allowed range **10–240**.
- Active day: **at least 10 study minutes**, or one lesson completion, or one quiz attempt. Streaks use local calendar dates and may end yesterday. Timer sessions under one minute are discarded.
- Topics use the **last three attempts containing that topic**. At least **three answered questions** are needed. Weak **<60%**, Needs review **60–79%**, Strong **≥80%**; classification uses accuracy before display rounding.
- Planner packs whole tasks into available days. A task exceeding every day's capacity is scheduled alone and flagged Long session. Tasks after the deadline produce an At risk warning. The daily goal does not silently limit the separately entered planner availability.

## Data and implementation

`src/domain.js` contains pure calculations; `src/data.js` contains sample templates, transcripts, notes, and question banks. `src/store.js` safely persists the schema. Reusable rendering helpers are in `src/components.js`; screens in `src/views.js`; routing, forms, and interactions in `src/app.js`; styles and tokens in `src/styles.css`.

The versioned **`learnpath:atlas:v3`** localStorage key stores courses/modules/lessons/notes, preferences/profile, sessions, activity, attempts, revision requests, planner/tasks, unfinished quiz/goal drafts, and timer recovery state. Percentages, streaks, topic classifications, and plan health are derived. Older flat lesson data and the initial `learnpath-atlas-v1` format can be migrated; legacy keys are retained. Storage failures are surfaced without success notifications. Export data before clearing browser storage.

## Verification

- **Frontend:** `npm test` runs 275 unit, view and service tests (no server needed). 94 more **live API tests** run against a real local backend with fake YouTube data and a fake AI (no network, no cost); they skip themselves unless their environment variables are set. See `.github/workflows/frontend-ci.yml` (job `live-api`) for the exact commands. **Backend:** 1172 pytest tests (see [Testing](#testing)). See [docs/test-checklist.md](docs/test-checklist.md) for the interaction audit.
- Playwright MCP exercised the complete creation → goal → path → notes → lesson completion → quiz → revision → study-plan journey, including persistence after reload.
- Verified 320px, 390px, 768px, and 1440px layouts across 15 route types, plus mobile navigation and reduced motion; no horizontal overflow or JavaScript page errors in these checks.
- Edge checks cover prerequisite reorder choices, skip/restore, no-transcript notes, unsupported URLs, unanswered quizzes, duplicate submission prevention, at-risk/missed plans, timer logging, corrupt storage, and demo reset.
- Chrome DevTools Lighthouse snapshot: **100 accessibility / 100 best practices / 100 SEO** for the dashboard and planner. This is automated evidence for those views, not a claim of comprehensive WCAG certification.
- Browser scenarios are saved in `tests/browser-smoke.js` and `tests/browser-edges.js`. Run them using Playwright MCP's `browser_run_code_unsafe` with the file path while the dev server runs. They use isolated browser contexts. Unit tests do not require Playwright.
- Screenshots: [desktop dashboard](docs/screenshots/dashboard-desktop.png), [mobile dashboard](docs/screenshots/dashboard-mobile.png), [path builder](docs/screenshots/path-builder-desktop.png), [lesson workspace](docs/screenshots/lesson-mobile.png), [study planner](docs/screenshots/planner-desktop.png).

## Deliberate limits

In demo mode, all curriculum, summaries, transcripts, and question generation use labelled samples. Unknown subjects use a general study-strategies template/bank. Adaptive proportions are approximate when a scoped sample bank has too few matching questions. Markdown supports a safe subset (headings, bold, inline code, lists); raw HTML is never executed.

**Demo mode** (the default, no `VITE_API_URL`) has no real playlist ingestion, transcript extraction, AI API, accounts or cloud sync: everything stays in this browser. **Connected mode** (Phase 10, build with `VITE_API_URL` set) uses the FastAPI backend below for accounts, real playlist import and transcripts, Groq AI with labelled fallbacks, and server-side progress, quizzes and plans; demo data can be imported once into an account. Staging is deployed; production is not, and the public demo site stays on demo mode. Optional calendar/PDF exports, reminders, streak freezes and extended-track integrations are not implemented. **Password reset** is built (forgot/reset screens and `POST /api/auth/forgot-password` / `reset-password`, with email through Resend), but staging runs with `EMAIL_PROVIDER=none`, so there the app says reset isn't available; see [docs/password-reset.md](docs/password-reset.md). **Tutor sharing with invite codes** (connected mode only) lets a tutor share a course and learners join it with a code. An operator grants the tutor role from the command line, and the tutor side has not yet been checked on staging; see [docs/tutor-sharing.md](docs/tutor-sharing.md). Export: the demo saves its workspace JSON; connected mode downloads everything stored for the account.

## Authors

- Himanshu Rai ([@Himanshu2649](https://github.com/Himanshu2649))
- Muskan Yadav ([@muskan28-afk](https://github.com/muskan28-afk))

---

## Backend (extended track)

A FastAPI + PostgreSQL REST API for features F1–F5 of PRD v0.3, with JWT login and learner/tutor roles. It can generate learning paths, notes and quizzes with Groq (an OpenAI-compatible AI service). Every generation is checked against a schema, and when AI isn't available or fails, the backend falls back to the same rules and sample content as the frontend. The frontend above still runs without it, and uses it in connected mode (built with `VITE_API_URL`; the integration history is in [docs/frontend-integration-plan.md](docs/frontend-integration-plan.md) and [docs/phase-10-progress.md](docs/phase-10-progress.md)).

| | |
|---|---|
| Language / framework | Python 3.12, FastAPI, Pydantic v2, async SQLAlchemy 2, Alembic |
| Database | PostgreSQL 16 (SQLite works for quick local runs and tests) |
| Auth | JWT bearer tokens (PyJWT), Argon2id password hashing, learner/tutor roles |
| AI | Groq via the `openai` SDK, plus our own JSON-schema and rule validation. Mock mode needs no key |
| External data | `youtube-transcript-api` (transcripts) and `yt-dlp` (playlist video lists) |
| Tooling | uv (dependencies and lockfile), pytest, ruff, Docker, Docker Compose, GitHub Actions |

### Architecture

```mermaid
flowchart LR
    FE["Frontend<br/>(Vite app or Swagger UI)"] -- "HTTPS + Bearer JWT" --> API

    subgraph Backend ["FastAPI backend (backend/app)"]
        API["api/routes<br/>auth · courses · lessons · paths · notes<br/>progress · quizzes · planner · playlists · tasks"]
        DEPS["core<br/>JWT auth · roles · ownership (api/access.py)<br/>rate limit · errors · log redaction"]
        SVC["services (pure rules)<br/>durations · prerequisites · path generator<br/>progress · streaks · scoring · topics · planner"]
        AI["ai<br/>Groq client · prompts · JSON schemas<br/>validate → else fallback"]
        WORK["workers<br/>playlist import (background task)"]
        API --> DEPS
        API --> SVC
        API --> AI
        API -- "202 + task id" --> WORK
        WORK --> SVC
        WORK --> AI
    end

    API <--> DB[("PostgreSQL<br/>21 tables, Alembic migrations")]
    WORK <--> DB
    AI -- "chat/completions (JSON mode)" --> GROQ["Groq API"]
    API -- "transcripts" --> YT["YouTube<br/>(transcripts · playlists)"]
    WORK -- "playlist video list (yt-dlp)" --> YT
```

What each layer does, and why they're separate:
- **Routes** load and save data, check access and translate HTTP. They contain no business rules.
- **Services** are pure functions, with no database, network or clock: for example `estimate_duration`, `streaks`, `score_quiz`, `topic_performance`, `schedule` and `generate_path`. That makes them easy to unit-test and to compare one-to-one with `src/domain.js`. The parity fixtures do exactly that, by running the real frontend functions in Node.
- **AI** is never trusted on its own:
  1. Groq is asked for JSON.
  2. The answer is checked against `app/ai/output_schemas/*.json` and then against the PRD rules (e.g. "summary is 80–150 words").
  3. If any check fails, the rule-based or sample result is used, with a `fallback_reason`.
- **Background tasks** (playlist import) return `202 Accepted` with a task ID straight away; you poll `GET /api/tasks/{id}` for the result.

### Folder structure

```
backend/
├── app/
│   ├── main.py              # FastAPI app, CORS, error handlers, router registration
│   ├── core/                # config (pydantic-settings), security (JWT), deps, errors,
│   │                        #   logging + redaction, rate limit, local-date helpers
│   ├── db/                  # async engine/session, Base + shared column types
│   ├── models/              # 21 SQLAlchemy models (one file each) + enums
│   ├── schemas/             # Pydantic request/response models
│   ├── api/
│   │   ├── routes/          # auth, profile, courses, lessons, paths, playlists, tasks,
│   │   │                    #   notes, progress, quizzes, planner
│   │   ├── access.py        # ownership + sharing rules for every course/module/lesson
│   │   ├── openapi_meta.py  # Swagger tag/summary/description/errors for every endpoint
│   │   └── …                # presenters, path structure, planning glue, lesson status
│   ├── services/            # pure business rules (100 % test coverage)
│   ├── ai/                  # Groq client, generation flow, prompts/, output_schemas/
│   ├── workers/             # playlist import background job
│   └── data/                # sample paths, notes and question banks (exported from src/)
├── alembic/versions/        # 0001 initial … 0006 colours, combined plans, local import
├── scripts/                 # seed_demo, ai_check, benchmark, generate_parity_fixtures.mjs
├── tests/                   # unit/, integration/, fixtures/ (parity.json), conftest.py
├── Dockerfile · .dockerignore · pyproject.toml · uv.lock · alembic.ini · .env.example
docker-compose.yml           # (repo root) db · migrate · backend · optional frontend, db-test
.github/workflows/backend-ci.yml
```

### Database

Every primary key is a UUID. The main relationships:
- **Accounts:** `users` 1─1 `learner_profiles`, and `users` 1─* `courses`.
- **Course content:** `courses` 1─* `modules` 1─* `lessons`.
  - `learning_path_nodes`: each lesson's position in the path and its prerequisites.
  - `topics` *─* `lessons` (through `lesson_topics`).
- **Per learner:** `lesson_progress` (status per user and lesson), `lesson_notes` (one per user per lesson, with one undo), `study_sessions` and `activity_events`.
- **Quizzes:** `quizzes` 1─* `quiz_questions`, each tagged with a topic. `quiz_attempts` 1─* `quiz_attempt_answers`.
- **Planner:** `study_plans` (one per user per course) 1─* `plan_tasks`.
- **Imports:** `playlists`, `transcripts` (cached per video) and `background_tasks`.

The database itself enforces the PRD rules too, through CHECK, UNIQUE and foreign-key constraints:
- **Ranges:** daily goal 10–240, sessions 1–1440 minutes, plan deadline on or after its start.
- **No duplicates:** one attempt per `submission_key`, and one running import per course.
- **Deletes:** deleting a course cascades to everything inside it but keeps study history.

### Run locally with uv (no Docker)

You need Python 3.12 (uv installs it if missing) and [uv](https://docs.astral.sh/uv/).

```bash
cd backend
uv sync                                   # install from uv.lock (+ dev tools)
cp .env.example .env                      # then edit: set JWT_SECRET, optionally GROQ_API_KEY
#   for a database-free start use DATABASE_URL=sqlite+aiosqlite:///./dev.db
uv run alembic upgrade head               # create / update the tables
uv run python -m scripts.seed_demo        # optional demo: demo@example.com / learnpath-demo
uv run uvicorn app.main:app --reload      # http://localhost:8000/docs
```

### Run with Docker Compose

You need Docker Desktop, or Docker Engine with Compose v2.24 or newer.

```bash
cp backend/.env.example backend/.env      # set JWT_SECRET (and GROQ_API_KEY if you have one)
docker compose up --build                 # PostgreSQL → migrations → API on :8000
docker compose exec backend python -m scripts.seed_demo   # optional demo data
docker compose --profile frontend up      # also the Vite frontend on :5173
docker compose logs -f backend            # follow the API logs
docker compose down                       # stop (the database volume is kept)
docker compose down -v                    # stop and DELETE the database volume
```

What Compose starts:
1. **`db`** (PostgreSQL 16) stores its files in the named volume `pgdata`, so they survive restarts.
2. **`migrate`** runs `alembic upgrade head` once, after `db` is healthy, then exits.
3. **`backend`** starts only after the migrations succeed.

Inside Compose, the backend reaches the database at host **`db`**: each service is reachable by its name on a private Docker network. Compose sets `DATABASE_URL` for you; the rest of the settings come from `backend/.env`.

**The image itself** (`backend/Dockerfile`):
- A two-stage build on `python:3.12-slim`; dependencies come from `uv.lock` with `--frozen --no-dev`.
- It runs as a non-root user and defaults to `ENVIRONMENT=production`.
- It has a built-in health check on `/api/health`.
- It never contains `.env`, tests, local databases or caches; `.dockerignore` keeps them out.

### Database migrations (Alembic)

```bash
uv run alembic upgrade head                          # apply all migrations
uv run alembic current                               # which revision the database is at
uv run alembic revision --autogenerate -m "message"  # after changing a model, then review the file
uv run alembic check                                 # models and migrations agree (CI runs this)
uv run alembic downgrade -1                          # undo the last migration
```

### Environment variables

All of these are read by `app/core/config.py` and listed in `backend/.env.example`. A test keeps the two in sync.

| Variable | Default | Required | Notes |
|---|---|---|---|
| `ENVIRONMENT` | `development` | | `production` refuses SQLite, `CORS_ORIGINS=*`, and plain-http origins other than localhost |
| `API_DOCS` | empty | | `/docs`, `/redoc`, `/openapi.json`. Empty = on, except with `ENVIRONMENT=production`; `true`/`false` override |
| `LOG_LEVEL` | `INFO` | | SQL statements and parameters are never logged, even at `DEBUG` |
| `DATABASE_URL` | local PostgreSQL | ✓ (prod) | Must use an async driver: `postgresql+asyncpg://…` or `sqlite+aiosqlite:///…` |
| `JWT_SECRET` | — | **✓** | At least 32 characters; the `.env.example` placeholder is refused |
| `JWT_ALGORITHM` | `HS256` | | |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `60` | | 5–1440 |
| `CORS_ORIGINS` | `http://localhost:5173` | | Comma-separated frontend origins |
| `AI_PROVIDER` | `groq` | | `groq` (used only when a key is set) or `mock` |
| `GROQ_API_KEY` | empty | | Empty means mock mode. Keep it only in `backend/.env` |
| `GROQ_MODEL` | `openai/gpt-oss-120b` | | Any chat model your Groq key can use |
| `GROQ_BASE_URL` | `https://api.groq.com/openai/v1` | | |
| `AI_TIMEOUT_SECONDS` / `AI_MAX_RETRIES` / `AI_MAX_OUTPUT_TOKENS` | `30` / `2` / `2048` | | Retries cover timeouts, 429 and 5xx |
| `AI_RATE_LIMIT_PER_MINUTE` | `10` | | Per user, for generation and import endpoints |
| `EMAIL_PROVIDER` | `none` | | `none` = password reset unavailable; `console` = mock delivery (development only; refused in production); `resend` = real email through Resend. See `docs/password-reset.md` |
| `RESEND_API_KEY` | | `resend` | Resend key with sending access. Server only, secret |
| `EMAIL_TIMEOUT_SECONDS` | `10` | | Timeout of one call to Resend |
| `EMAIL_FROM` | `LearnPath AI <no-reply@localhost>` | | Sender shown in emails |
| `FRONTEND_URL` | `http://localhost:5173` | | Base of reset links (`/#/reset-password?token=…`) |
| `MOCK_EMAIL_DIR` | *(empty)* | | `console` only: also write each mock email as a `.txt` file here |
| `PASSWORD_RESET_TOKEN_MINUTES` | `30` | | Reset link lifetime |
| `PASSWORD_RESET_MAX_PER_IP` | `5` | | Reset requests per client IP per window |
| `PASSWORD_RESET_MAX_PER_EMAIL` | `3` | | Reset emails per address per window (silent cap) |
| `PASSWORD_RESET_WINDOW_SECONDS` | `3600` | | Window for the two limits above |
| `CHAT_MODEL` | *(empty)* | | Shishpal chat model; empty = `GROQ_MODEL` |
| `CHAT_MAX_INPUT_CHARS` | `2000` | | Longest chat message accepted |
| `CHAT_MAX_OUTPUT_TOKENS` | `1024` | | Longest reply requested from the model |
| `CHAT_HISTORY_MESSAGES` | `12` | | Earlier turns sent with each message |
| `CHAT_RATE_LIMIT_PER_MINUTE` | `6` | | Chat messages per user per minute |
| `CHAT_DAILY_LIMIT_PER_USER` | `100` | | AI chat replies per user per UTC day (then offline helper) |
| `CHAT_DAILY_GLOBAL_LIMIT` | `1000` | | AI chat replies per UTC day for the whole server (cost cap) |
| `CHAT_MAX_CONCURRENT` | `4` | | Chat AI calls at once per server process |
| `CHAT_MAX_CONVERSATIONS` | `50` | | Conversations kept per user (oldest deleted) |
| `LOGIN_MAX_FAILURES_PER_ACCOUNT_IP` / `LOGIN_MAX_FAILURES_PER_IP` / `LOGIN_WINDOW_SECONDS` | `5` / `20` / `900` | | Failed logins (and wrong passwords when deleting an account) per client IP + email, and per client IP |
| `REGISTER_MAX_PER_IP` / `REGISTER_WINDOW_SECONDS` | `10` / `3600` | | Sign-up attempts per client IP; every attempt counts |
| `TRUSTED_PROXY_HOPS` | `0` | | How many proxies you control append to `X-Forwarded-For`. `0` ignores the header. Set it only after measuring (docs/deployment.md, "Client IPs behind Render"); otherwise all visitors share the proxy's IP and its login/sign-up limits |
| `FORWARDED_ALLOW_IPS` | `127.0.0.1` | | uvicorn's own setting; never `*` in production (the app refuses to start) |
| `TRANSCRIPT_TIMEOUT_SECONDS` / `TRANSCRIPT_MAX_CHARS` | `15` / `12000` | | |
| `PLAYLIST_MAX_VIDEOS` / `PLAYLIST_TIMEOUT_SECONDS` | `100` / `30` | | |
| `YOUTUBE_API_KEY` | empty | | Optional YouTube Data API v3 key (server only) for single-video titles and lengths when yt-dlp is blocked |
| `YOUTUBE_DAILY_UNIT_BUDGET` | `2000` | | YouTube API units this process may spend per UTC day (free quota 10,000) |
| `TASK_STALE_MINUTES` | `30` | | An unfinished background task is reported as interrupted after this |
| `TEST_DATABASE_URL` | SQLite temp file | | Tests only. Point it at an **empty** PostgreSQL test database, because tests drop and recreate tables there |
| `POSTGRES_PASSWORD` | `learnpath` | | Docker Compose only |

**CORS and your deployed frontend.** Browsers only let a page call an API on another origin if that API allows the page's origin. When the frontend is connected, add its exact deployed origin (for example `https://<user>.github.io`) to `CORS_ORIGINS` and restart the backend. Tokens travel in the `Authorization` header, not in cookies, so credentials mode stays off.

### Groq AI and mock mode

| `backend/.env` | What runs |
|---|---|
| `AI_PROVIDER=groq` + `GROQ_API_KEY=gsk_…` | Groq generation (paths, notes, quizzes, playlist grouping) |
| `AI_PROVIDER=groq`, no key, or `AI_PROVIDER=mock` | **Mock mode**: no network calls; the rule-based generator and the frontend's sample notes and question banks |

Check your setup without ever printing the key: `uv run python -m scripts.ai_check --ping`.

Responses say where content came from: `source` (`ai`, `sample` or `rule`) and `fallback_reason` (`timeout`, `schema_mismatch`, `rule_violation`, …). Transcripts and titles are sent to the model as JSON *data*, never as instructions. The logs record only the task, model, latency, tokens and outcome.

### API, Swagger and authentication

- **Swagger UI:** http://localhost:8000/docs. **ReDoc:** http://localhost:8000/redoc. **OpenAPI JSON:** `/openapi.json`.
- Endpoints are grouped by feature: Auth, Courses, F1-Paths, F2-Notes, F3-Progress, F4-Quizzes, F5-Planner and Meta.
- The full request and response contracts are in [docs/api-contracts.md](docs/api-contracts.md); a test checks that every documented endpoint exists and every endpoint is documented.

**Logging in:**
1. Call `POST /api/auth/register` or `POST /api/auth/login`; the response contains an `access_token`.
2. Send it as `Authorization: Bearer <token>`. In Swagger, click **Authorize** and paste it.
3. Tokens expire after `ACCESS_TOKEN_EXPIRE_MINUTES`; log in again after that.

**Who can do what:**
- Every sign-up is a **learner**; the API never lets a caller choose a role. An operator grants or removes the tutor role from the command line: `uv run python -m scripts.set_role someone@example.com tutor` (or `learner`), with the target environment's `DATABASE_URL`.
- You can always read and change your own courses.
- A tutor's shared course is read-only for learners, who track only their own progress in it.
- Anything else answers `404`, so the API never confirms that an item exists.

Every error has the same shape: `{"error": {"code", "message", "details"}}`.

| Area | Endpoints |
|---|---|
| Auth | `POST /api/auth/register`, `POST /api/auth/login`, `GET`/`PUT /api/me/profile`, `POST /api/me/import-local-data` (one-time), `GET /api/me/export`, `DELETE /api/me` (needs the password) |
| Courses | `GET`/`POST /api/courses`, `GET`/`PATCH`/`DELETE /api/courses/{id}`, `POST /api/courses/{id}/modules`, `PATCH`/`DELETE /api/modules/{id}`, `POST /api/courses/{id}/lessons`, `PATCH`/`DELETE /api/lessons/{id}` |
| F1 Paths | `POST /api/courses/{id}/generate-path`, `POST /api/modules/{id}/regenerate`, `POST /api/lessons/{id}/regenerate`, `POST /api/courses/{id}/import-playlist`, `POST /api/courses/{id}/import-videos`, `GET /api/tasks/{id}` |
| F2 Notes | `GET`/`PATCH /api/lessons/{id}/notes`, `POST /api/lessons/{id}/generate-notes` |
| F3 Progress | `POST`/`GET /api/study-sessions`, `DELETE /api/study-sessions/{id}`, `GET /api/progress/summary`, `GET /api/progress/activity` |
| F4 Quizzes | `GET /api/quizzes/{id}`, `POST`/`GET /api/quizzes/{id}/attempts`, `GET /api/courses/{id}/topic-performance`, `POST /api/lessons/{id}/generate-quiz`, `POST /api/courses/{id}/adaptive-quiz`, `GET /api/courses/{id}/recommendations` |
| F5 Planner | `POST /api/courses/{id}/study-plan`, `POST /api/study-plans` (combined), `GET /api/study-plans`, `GET /api/study-plans/{id}`, `PATCH /api/plan-tasks/{id}`, `POST /api/study-plans/{id}/reschedule-missed`, `POST /api/study-plans/{id}/revision-tasks` |
| Password reset | `POST /api/auth/forgot-password`, `POST /api/auth/reset-password` |
| Sharing | `GET /api/courses/{id}/sharing`, `POST /api/courses/{id}/sharing/new-code`, `POST /api/courses/join`, `DELETE /api/courses/{id}/membership` |
| Shishpal chat | `POST /api/chat/messages`, `GET`/`DELETE /api/chat/conversations`, `GET`/`DELETE /api/chat/conversations/{id}`, `POST /api/chat/conversations/{id}/retry` |
| Meta | `GET /api/health` |

### Testing

```bash
cd backend
uv run ruff check .                                   # lint
uv run pytest                                         # whole suite (SQLite, no network)
uv run pytest --cov=app --cov-report=term-missing     # with coverage (PRD target ≥ 85 %)
uv run coverage report --include="app/services/*"     # business-rule coverage
uv run pytest tests/unit                              # fast rule tests only
node scripts/generate_parity_fixtures.mjs             # after changing src/domain.js
```

**Testing on PostgreSQL.** Use an empty test database, never your development database, because the tests drop and recreate every table:

```bash
docker compose --profile test up -d db-test           # throwaway PostgreSQL on 127.0.0.1:5433
TEST_DATABASE_URL="postgresql+asyncpg://learnpath:learnpath@localhost:5433/learnpath_test" uv run pytest
docker compose --profile test down
```

Some things the test suite guarantees:
- **No real network:** a guard blocks internet access, so tests never call Groq or YouTube and cost nothing.
- **Security:** every endpoint is checked for missing tokens (401) and for other users' data (404).
- **Frontend parity:** shared fixtures compare the Python rules with the frontend's own functions.
- **Speed:** the PRD's 50-lesson responsiveness target is checked. `scripts/benchmark.py` measures endpoint latency against a running server (PRD target: under 150 ms).

**CI** (`.github/workflows/backend-ci.yml`) runs on pushes and pull requests that touch the backend:
1. Ruff.
2. Alembic upgrade, check, downgrade and upgrade on a fresh PostgreSQL 16.
3. The full suite on PostgreSQL, failing below 85 % total or 85 % service coverage.
4. The suite on SQLite.
5. A Docker build that migrates and starts the image in production mode, and checks it runs as non-root without secrets.

CI always runs in mock AI mode, so it never needs or uses a Groq key.

### Troubleshooting

| Symptom | Fix |
|---|---|
| `JWT_SECRET … Field required` or `still the placeholder` | Set a real `JWT_SECRET` in `backend/.env` |
| `Unsafe production settings: …` | `ENVIRONMENT=production` needs PostgreSQL, explicit https CORS origins (localhost allowed) |
| `ping failed: upstream_404` from `ai_check` | Your key can't use that model. Run `ai_check`, then set `GROQ_MODEL` to a model listed in your Groq console |
| `ping failed: auth_failed` | Wrong or revoked `GROQ_API_KEY` |
| Generation returns `source: "sample"` | Read `fallback_reason`. `null` means mock mode (no key); anything else is the reason the AI result wasn't used |
| `409 no_transcript` | No transcript could be fetched. Paste one or load a caption file (`transcript_text`), write notes manually, or resend with `from_title_and_description: true` |
| Playlist import task `failed` | Read `result.error_code`: `playlist_unavailable` (private or missing), `timeout`, `fetch_failed` (YouTube blocked or changed; update yt-dlp) |
| Browser shows a CORS error | Add the page's exact origin to `CORS_ORIGINS` and restart |
| `connection refused` to PostgreSQL | Start it (`docker compose up -d db`) and check `DATABASE_URL`: host `db` inside Compose, `localhost` from your Mac |
| `alembic check` reports differences | A model changed without a migration: `alembic revision --autogenerate -m "…"` |

### Known limitations

- **One server process.** The rate limiters (AI generation, failed logins and sign-ups) and background imports live in memory in that process; with several workers each would count separately, and a restart forgets the counters. Running several workers needs a shared store such as Redis (a PRD stretch goal), so the image runs one worker. If the server restarts mid-import, that import is reported as `failed` with `"Interrupted"` and can simply be started again.
- **Playlist import scrapes YouTube** with yt-dlp, with no official API key. A YouTube change can break it until yt-dlp is updated, and private playlists aren't supported.
- **Transcripts** are fetched only for YouTube videos that have captions, and YouTube blocks these requests from cloud hosts such as Render. Learners can paste the transcript or load an `.srt` / `.vtt` file instead; otherwise the no-transcript fallbacks apply.
- **Reverse proxies:** set `TRUSTED_PROXY_HOPS` to the number of proxies you control (measure it first; see docs/deployment.md), otherwise every request appears to come from the proxy and shares one login and sign-up limit.
- **No password reset or email** yet: a learner who forgets their password cannot recover the account. See [docs/phase-a-progress.md](docs/phase-a-progress.md) for the proposal.
