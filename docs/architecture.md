# Architecture

```
Browser ─────────────────────────────────────────────────────────────────────────────
  Vite-built static site (Cloudflare Pages)
  ├─ demo mode       (no VITE_API_URL)  → everything in localStorage `learnpath:atlas:v3`
  └─ connected mode  (VITE_API_URL set) → JSON over HTTPS, JWT in this tab's sessionStorage
                                │
FastAPI backend (Docker on Render, one uvicorn worker)
  ├─ api/routes/*        HTTP layer: validation (Pydantic, extra="forbid"), access checks
  ├─ services/*          pure rules (mirrors src/domain.js), transcripts, playlists, captions
  ├─ ai/*                Groq client, prompts, schema + rule checks, labelled fallbacks
  ├─ workers/*           background imports (in-process tasks, status in background_tasks)
  └─ core/*              settings, security (JWT, Argon2id), errors, rate limits, logging
                                │
PostgreSQL 16 (Neon) ── async SQLAlchemy 2, Alembic migrations
External: Groq (AI, optional) · YouTube (yt-dlp, youtube-transcript-api, Data API v3)
```

## Frontend (`src/`)
- **No framework.** ES modules, Bootstrap 5 for layout, custom CSS (`src/styles.css`).
  `src/app.js` is the hash router (`route()` / `render()`), form handling and the one click
  handler (`data-action` → handler). Views (`views.js`, `auth-views.js`) return HTML strings
  built with helpers in `components.js`, which escape every value (`e()`).
- **Business rules** are pure functions in `src/domain.js`; `src/data.js` holds the sample
  templates, notes and question banks; `src/store.js` persists the demo workspace.
- **Connected mode** adds `src/api/*` (fetch client with timeouts, one GET retry, typed
  `ApiError`s with friendly messages; one service per feature; mappers between the server's
  snake_case and the views' shapes) and one `*-actions.js` per feature with that feature's
  connected-mode handlers. Every authenticated request runs through `forCurrentAccount`, so an
  answer meant for a previous account (logout, account switch) never reaches the screen.
- **Shishpal** (`src/shishpal/`): a rule-based companion; three.js is lazy-loaded only on
  devices and connections that can afford the 3D model.

## Backend (`backend/app/`)
- **Request flow:** route → `CurrentUser` dependency (decodes the JWT and re-reads the user on
  every request, so deletion/deactivation/role changes apply at once) → access helper
  (`api/access.py`: owner, or a tutor-shared course read-only; anything else is 404) →
  services → one transaction, committed by the route.
- **Errors** always have the shape `{"error": {"code", "message", "details"}}`
  (`core/errors.py`); unexpected exceptions become a logged `500 internal_error` without
  details.
- **Rate limits** (`core/rate_limit.py`, in memory, one process): AI generation per user,
  failed logins per IP+account and per IP, sign-ups per IP. Client IPs behind proxies come from
  `X-Forwarded-For` only for `TRUSTED_PROXY_HOPS` hops.
- **AI** (`ai/generation.py`): see [algorithms.md](algorithms.md#ai-generation-pipeline). Mock
  mode (no key) never calls the network.
- **Transcripts:** fetched from YouTube once per video into a shared cache (`transcripts`), or
  provided by the learner for one generation (never cached).
- **Background work:** playlist imports run as in-process tasks (`workers/playlist_import.py`);
  `GET /api/tasks/{id}` reads their state; a task unfinished after `TASK_STALE_MINUTES` is
  reported as interrupted. The one-time browser-data import runs inside its request (one
  transaction) and records a `background_tasks` row so it can only happen once.
- **OpenAPI:** every route has metadata in `api/openapi_meta.py` (the app refuses to start
  without it); `docs/api-contracts.md` is checked against the routes by a test.

## Security model (summary)
Passwords: Argon2id. Tokens: HS256 JWT, 60 min default, `Authorization` header only (no cookies,
so no CSRF). Every query is scoped to the token's user; other users' items answer 404. Untrusted
text (titles, transcripts, AI output) is escaped by the views and sent to the AI only as JSON
data. `ENVIRONMENT=production` refuses SQLite, `CORS_ORIGINS=*`, http origins other than
localhost and `FORWARDED_ALLOW_IPS=*`. Sign-ups are always learners; tutors are made by an operator.

## Deployment and operations
See [deployment.md](deployment.md) (staging on Cloudflare Pages + Render + Neon; production
not yet deployed) and [production-plan.md](production-plan.md). CI:
`.github/workflows/backend-ci.yml` (Ruff, migrations on PostgreSQL, tests with ≥ 85 %
coverage, Docker image) and `frontend-ci.yml` (unit tests, build, CSP check, live API tests
against a throwaway local backend). Rollback: a forward `git revert` + push (dashboard
rollbacks were shown to have no live effect; see deployment.md).

## Related documents
[data-model.md](data-model.md) · [algorithms.md](algorithms.md) ·
[api-contracts.md](api-contracts.md) · [privacy.md](privacy.md) ·
[prd-traceability.md](prd-traceability.md) · [release-readiness.md](release-readiness.md)
