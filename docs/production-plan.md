# Production deployment plan (draft for approval; nothing created)

Status 2026-12-01: staging is deployed and verified (`docs/deployment.md`, "Staging verification
record"). This plan covers production. **No production resource exists, `main` is unchanged, and
nothing here is approved yet.** Free-tier options come first; anything paid is marked **(paid —
needs approval)**. Provider limits and prices that weren't checked in this project are marked
**(verify)**: they change, and the dashboards are authoritative.

Explicitly **pending** (carried from staging, not resolved by this plan):
- **Render memory verification** — Render's Memory/CPU graphs were blank for 24 h.
- **Live rollback rehearsal** — "Ready, not rehearsed": a confirmed rollback did not change the
  live services (see `docs/deployment.md`, Step 15).
- **Render Auto-Deploy confirmation** — not visible to us; possibly switched off by the rollback
  attempt.

---

## 1. Production blockers (must be resolved or consciously accepted before launch)

| # | Blocker | Evidence | Recommended solution (free first) |
|---|---|---|---|
| B1 | **Cold start vs. browser timeout.** A free Render instance sleeps after ~15 min idle; the first request then took 28.3 s, but ordinary browser requests time out after 20 s ("taking longer than expected"). | Staging Step 12 (28.3 s); Step 11b (registration timed out after idle; retry safe). | Free: on app load, call `/api/health` with a long timeout and show a "waking the server" state before login/register; raise the auth request timeout to ~60 s. Paid alternative: Render Starter (no sleep) **(paid — needs approval)**. |
| B2 | **Rollback not proven live.** | Step 15 attempt. | Rehearse again on staging with an observable check (served bundle name + `/api/health` shape must change). Prefer "redeploy a specific commit" over the dashboard Rollback button if Rollback keeps not taking effect. Do not launch until one rollback is observed working. |
| B3 | **Memory headroom unknown** on the 512 MB instance. | Graphs blank; local measurement only (154 MB app; +2.7 MB with the Groq client — a local figure, not Render's). | Free: add process memory (RSS) to the existing safe startup log line and to the AI call log line (numbers only), then read Render Logs after a realistic session. Re-check the Metrics page. |
| B4 | **Auto-Deploy state unknown.** | Not visible via API. | Confirm in Render → Settings before relying on push-to-deploy; production should deploy from `main` only. |
| B5 | **Production client IP not measured.** | Staging measured `TRUSTED_PROXY_HOPS=1` (Cloudflare → Render). | Repeat the measurement on the production service (`docs/deployment.md`, "Client IPs behind Render") before setting it; keep `0` until then. |
| B6 | **YouTube from Render:** single-video import and transcripts fail; playlists work. | `docs/deployment.md` §7 (confirmed); cause suspected. | See §11. Free: YouTube Data API v3 for single-video metadata (free quota, needs a free API key); keep the title/description AI notes and add "paste transcript". Decide whether to launch with the limitation documented. |
| B7 | **AI grouping rejected for a 100-video playlist** (fallback worked). | `upstream_400`; AI grouping never verified with real Groq at any size. | See §12: low reasoning effort + compact output + batching/cap; verify with ≤ 2 Groq calls after approval. |
| B8 | **Merge to `main` side effects.** The repository's GitHub Pages site deploys from `main`. | `docs/deployment.md` provider notes. | Before merging: confirm what deploys from `main` (GitHub Pages; any Cloudflare project); keep `learnpathai.pages.dev` untouched. |
| B9 | **No frontend CI.** Only Backend CI exists (runs for `backend/**`). | `.github/workflows/backend-ci.yml`. | Add a free GitHub Actions job: `npm ci`, `npm test`, `npm run build` for demo and connected builds, plus the CSP `_headers` generation. |
| B10 | **`/docs` and `/openapi.json` are public.** | Staging Step 14. | Decide: keep (it's an API without secrets) or disable in production with a setting. |

### Blocker status (implemented 2026-12-01; deployed to staging in `8dd392f`; verified as below)

| # | Status | What changed | Still open |
|---|---|---|---|
| B9 | **Done locally** | `.github/workflows/frontend-ci.yml`: unit tests; demo build (no API, no secrets); connected build with the exact Pages command and CSP checks; the 87 live API tests against throwaway local backends (fake AI, SQLite). Its first local run found a real stale assertion (`tests/api-live.test.js` expected the pre-`6f04455` health body) — fixed. | First run on GitHub after push. |
| B1 | **Done locally** | The app pings `/api/health` (90 s) as soon as it opens; login/register wait 60 s (was 20 s); after 8 s the button says "Waking the server…" with an explanatory toast; one auth request at a time; a registration whose answer was lost is retried safely (409 + same email → login with the same password; never reveals more than before). Browser-checked with a 25 s delayed answer and a lost answer. | Real cold start on staging after deploy. |
| B3 | **Done locally** | Startup line and every AI log line carry `rss_mb`/`peak_mb`; a `memory peak_mb=…` line appears only when the peak grew ≥ 16 MB (checked at most every 10 s). Numbers only. | **Render memory verification stays pending**: read these lines in Render's logs after a realistic session. Local numbers are not Render's. |
| B7 | **Done locally (mocked)** | Groq's error code/type is logged (never the message or generation); playlist tasks use low reasoning effort (gpt-oss only); up to 40 videos the AI returns module **sizes** (validated: sum = video count, 2–8 each, so order is kept and nothing lost or duplicated); above 40 the server splits evenly and the AI only names modules in batches of 15 (100 videos → 1 call), all-or-nothing fallback; > 60 modules → rule split (`playlist_too_large`). | Cause of the original 400 still **unconfirmed**; verify with ≤ 2 real Groq calls after deploy (one small, one 100-video import). |
| B6 | **Done locally (mocked)** | Optional `YOUTUBE_API_KEY`: single videos via the official Data API (`videos.list`, 50 ids per unit, key in the `X-Goog-Api-Key` header, never the URL), daily budget `YOUTUBE_DAILY_UNIT_BUDGET` (default 2,000 of the free 10,000), stop after `quotaExceeded` until the next UTC day, fallback to yt-dlp; yt-dlp failures now log a fixed category (`youtube_bot_check`, …) to confirm or rule out the suspected block; Google keys added to log redaction. **Transcripts are unchanged**: the Data API can't download captions of other people's videos. | You create the key (below); verify on staging after deploy. Transcripts on Render remain a limitation (title/description notes; "paste transcript" not built). |

Tests after these changes: backend 1,012/1,012 (ruff clean); frontend 244 + 87 live; the new
workflow's four jobs pass in a local run from a clean export (incl. a planted-secret negative test).

**Staging verification of the blockers (2026-12-01, `8dd392f` live; 1 Groq call):**

| # | Result on staging |
|---|---|
| B9 | Backend CI run 46646690343: all jobs green. Frontend CI run 46646690774: all four jobs' tests passed (unit, demo build, connected build + CSP, 87/87 live API tests), but the run is marked failed by the **post-job cleanup of `astral-sh/setup-uv`** (cache save, default settings). Fix prepared: same setup-uv settings as Backend CI (pinned version, `cache-dependency-glob: backend/uv.lock`) — not pushed yet. |
| B1 | **Verified on a real cold start** (backend idle > 5 h): the app's wake-up `/api/health` left at 1.1 s and answered after 28 s; a registration submitted at 2.1 s completed after 30 s (the old 20 s limit would have failed it), "Waking the server…" and the explanatory toast were shown, dashboard reached at 33.8 s. |
| B3 | Startup and AI lines carry `rss_mb`/`peak_mb` on Render; the highest `peak_mb` observed in Render's logs after the 100-video import and a cold-start session was **213 MB of 512 MB** (≈ 42 %). This is the first actual Render figure; keep watching it under real use. |
| B7 | **Verified with real Groq (1 call):** the same 100-video playlist that Groq rejected with HTTP 400 before now imports with `path_source: playlist_ai`, no fallback: 100 lessons (100 distinct), 13 modules (9 × 8, 4 × 7, server split), AI module titles in one batched `playlist_titles` call. The original 400's cause remains unconfirmed (the request changed). |
| B6 | **Verified on staging (2026-12-02, 1 Groq call).** With a new key restricted to YouTube Data API v3 (in Render and, for debugging, in the git-ignored `backend/.env`): 2 real videos + 1 invalid ID → task `succeeded`, 2 lessons with the API's titles and lengths (48.28 and 206.72 min), the invalid ID skipped as `unavailable`; AI grouping with the compact size format (`path_source: playlist_ai`, no fallback) — B7's small-playlist path verified too; read back after a fresh login (persisted in Neon); in the browser the course says "From your videos · grouped by AI" and the lesson's video opens in a new tab. **Root cause of the earlier failures:** the key Render had then — confirmed `403 accessNotConfigured` (API not enabled for that key's project); the later "ok" readings with no videos stayed unexplained because the log line only counted requested IDs. The code was proven correct against the real API (exact deployed request: HTTP 200, both videos, correct parsing; full local pipeline: 2 lessons). The local key first tried was not a Google API key (27 characters, Google `API_KEY_INVALID`). Changes from the debugging (not yet deployed): the log line now says `requested=… returned=…`; tests blank `YOUTUBE_API_KEY` so they never call Google even with a local key. |
| B10 | **Done (`228feb4`, `2c85adc`).** Production: docs off by default (tested); local: on. **Staging: docs off — accepted known difference**: `API_DOCS=true` never reached the process (startup line `api docs off (API_DOCS=unset, …)` after re-adding and redeploying); no staging-specific workaround. Spaces in `API_DOCS` are trimmed (they used to stop startup). |
| B2 / rollback | **Rehearsed 2026-12-03.** `/api/health` `commit` (`228feb4`) made it observable: Render Rollback, Render "Deploy a specific commit" (incl. `a2d9a00`, whose code has no `commit` field — code-level proof) and Cloudflare rollback were all confirmed in the dashboards but **had no live effect**; pushes always deploy. Recommended rollback: forward `git revert` + push (Auto-Deploy On, confirmed). Data, login, CSP and CORS unaffected; no-AI regression 11/11 after roll-forward. **B4 resolved:** Auto-Deploy confirmed On before and after. |
| — | Existing features without AI, live browser: 11/11 (register, manual module + lesson, 65 s timer, complete, bank quiz, Overview after quiz, plan, logout/login persistence, no console/CSP errors, no AI or YouTube requests). |


### Creating the restricted YouTube Data API key (you, in Google Cloud; free)
1. console.cloud.google.com → create a project, e.g. `learnpath-staging` (no billing needed for
   the default quota).
2. APIs & Services → Library → **YouTube Data API v3** → Enable.
3. APIs & Services → Credentials → Create credentials → **API key**.
4. Edit the key: name `learnpath-staging-youtube`; **API restrictions → Restrict key → only
   "YouTube Data API v3"** (required). Application restrictions: if Render shows static outbound
   IP addresses for the service, restrict to those; otherwise leave "None" (the API restriction
   still limits a leaked key to read-only public YouTube data and your quota).
5. Optional safety cap: APIs & Services → YouTube Data API v3 → Quotas → lower "Queries per day".
6. Render → learnpath-api-staging → Environment → add `YOUTUBE_API_KEY` (paste; one save) → Save,
   rebuild and deploy — only after the code is deployed. Never put it in the frontend, Cloudflare
   or the repository. Check: Render Logs startup line says "(the YouTube key is present)".
7. A separate key per environment (staging/production) so each can be revoked alone.

Non-blocking, recorded: the toast keeps its last message at `opacity:0` (reachable by screen
readers in browse mode); decorative numerals are `aria-hidden` and still flagged by axe; staging
notes are lower-confidence without transcripts.

---

## 2. Environments

| | Demo | Staging | Production |
|---|---|---|---|
| Frontend | `learnpathai.pages.dev` (unchanged, localStorage only) | `learnpath-ai.pages.dev` (Cloudflare Pages, branch `feature/backend`) | new Pages project, e.g. `learnpathai-app` → `learnpathai-app.pages.dev`, branch `main` |
| Backend | — | `learnpath-api-staging` (Render free) | new Render service, e.g. `learnpath-api`, branch `main` |
| Database | — | Neon project (staging) | **separate** Neon project (production) |
| Groq | — | key `learnpath-staging` | separate key `learnpath-production` (separate organisation if limits must not be shared — see §5) |
| `JWT_SECRET` | — | staging secret | different, new production secret |

Never point production at the staging database or reuse staging secrets. Staging data (synthetic
`qa-…@example.com` accounts) stays in staging.

## 3. Cloudflare Pages (frontend)

- New project from the GitHub repository, production branch `main`, preview branches **None**.
- Build command (same as staging): `test -n "$API_ORIGIN" && npm ci && npm run build && sed "s#https://API.EXAMPLE#${API_ORIGIN}#" deploy/cloudflare-pages/connected/_headers > dist/_headers`;
  output `dist`; variables `VITE_API_URL`, `API_ORIGIN` (both = production API origin),
  `NODE_VERSION=22`. **No secrets** in Pages: everything in the bundle is public.
- After deploy: CSP present with the production API origin in `connect-src`, no `API.EXAMPLE`,
  HTTP → HTTPS, `/assets/*` immutable (Step 10 checks).
- Free tier: build count per month limited **(verify)**; static bandwidth not the constraint.

## 4. Render (backend)

- New Docker web service, root directory `backend`, branch `main`, health check `/api/health`,
  region near the database (Frankfurt), Auto-Deploy on commit (confirm — B4).
- Environment: `ENVIRONMENT=production`, `DATABASE_URL` (production Neon, direct connection,
  `postgresql+asyncpg://…?ssl=require`), `JWT_SECRET` (new), `CORS_ORIGINS` (production Pages
  origin only), `AI_PROVIDER`, `GROQ_API_KEY`, `TRUSTED_PROXY_HOPS=0` until measured (B5),
  `PORT=8000`, `LOG_LEVEL=INFO`. Leave `FORWARDED_ALLOW_IPS` unset (production refuses `*`).
- One instance (in-memory login and AI rate limits; restarts and sleeps reset them).
- Free tier: sleeps after idle, cold start ~28 s, 512 MB, limited monthly instance hours shared
  across the workspace **(verify)**. Two always-awake free services (staging + production) may
  exceed the free hours — another reason not to run an uptime pinger on both.
- Paid option: Starter instance, no sleep **(paid — needs approval)**.

## 5. Groq (AI): limits and cost control

- Model `openai/gpt-oss-120b`; per call: 30 s timeout, up to 2 retries (timeouts, 429, 5xx),
  2,048 output tokens; per user: 10 AI calls per minute (server-side).
- Free plan: requests and tokens per minute/day are capped per organisation **(verify current
  numbers)**; when exceeded, users get labelled fallbacks (`rate_limited`), not charges. Keys in
  the same organisation share these limits, so staging tests can consume production's budget —
  use a separate organisation for production if that matters.
- Paid usage tier: per token **(paid — needs approval)**; earlier estimate ≈ 0.005 USD per four
  generations (path, notes, two quizzes) at the prices noted in `docs/deployment.md` §7
  **(verify)**.
- Controls: keep `AI_RATE_LIMIT_PER_MINUTE`; `/api/health` → `"ai"` shows the active provider;
  rollback = `AI_PROVIDER=mock` (verified mechanism); revoke/replace keys in the Groq console.

## 6. Secrets and configuration

- Secrets only in Render's environment (and a local `.env` that is never committed):
  `DATABASE_URL`, `JWT_SECRET`, `GROQ_API_KEY`. Cloudflare and GitHub need none.
- Generate `JWT_SECRET` freshly for production (`python -c "import secrets; print(secrets.token_urlsafe(48))"`).
- Changing a Render variable = one deploy; save related changes together (each restart clears the
  in-memory counters).
- After any change: `/api/health` (`"ai"`) and the startup line `ai provider active=…` (presence
  only) confirm what the process sees.
- The app logs no secrets (redaction filter + tests); Render log search for `eyJ`, `password`,
  `postgresql://`, `gsk_` found none on staging.

## 7. CORS, authentication and security

- `CORS_ORIGINS` = the production Pages origin only (https; production refuses `*` and http).
- JWT in `sessionStorage` (per tab), 60-minute expiry; login limits 5 failures per client and
  account, 20 per client, 15-minute window; correct client IP needs B5.
- CSP from `deploy/cloudflare-pages/connected/_headers`; security headers verified on staging.
- Account isolation verified on staging (Step 13): 9 reads and 21 writes against another account → 404.
- Decide B10 (`/docs`).

## 8. Database: migrations, backups, recovery

- Production Neon project; run `uv run alembic upgrade head` from your computer with the direct
  connection string before the first backend start (as Step 3 on staging).
- Before every later migration: a `pg_dump` to your own machine (not to GitHub: this repository
  is public, and workflow artifacts of public repositories are not a safe place for user data).
- Neon's restore window on the free plan is limited **(verify the hours shown in the console)**;
  every migration has a tested downgrade (CI).
- Recovery order: restore Neon (branch/restore) → redeploy the matching backend commit → run
  Steps 6, 10 and 11 checks.

## 9. GitHub branch and merge strategy

- `main` = production. `feature/backend` = staging until the merge; afterwards keep a `staging`
  branch (or keep `feature/backend`) for the staging services.
- Merge via a pull request `feature/backend` → `main` **only with your approval**, after: green
  Backend CI, the new frontend CI (B9), and B8 checked.
- Never force-push or rewrite `main`; tag releases (`v1.0.0`) so rollbacks can name a commit.

## 10. Monitoring, health checks, alerts

- Render health check `/api/health` (deploys must pass it); `"ai"` field for the AI provider.
- `/api/health` doesn't touch the database: check Neon → Monitoring, or a logged-in request.
- Alerts: Render deploy-failure email (enabled on staging), Cloudflare Pages build notifications
  (enable), GitHub Actions failure emails.
- No uptime pinger on free instances by default (keeps them awake, uses free hours); if wanted,
  only for production and after checking the hours **(verify)**.
- Logs: Render Logs (metadata only: `ai task=… outcome=… latency_ms=… tokens=…`).

## 11. YouTube: single videos and transcripts (B6)

Confirmed: playlists import from Render; single videos and transcripts fail there but work locally.
Suspected cause: YouTube's automated-traffic checks on cloud addresses (full watch-page extraction
and transcript requests), not the app's code.

| Option | Covers | Cost | Notes |
|---|---|---|---|
| **YouTube Data API v3** `videos.list` for single-video title + duration | single-video import | free daily quota **(verify)**; needs a free Google Cloud API key (a new secret on Render) | Official API, not blocked like page scraping. **Recommended** for single videos; keep yt-dlp as fallback. |
| oEmbed (`youtube.com/oembed`) | title only (no duration) | free, no key | Fallback: lesson with "unknown length" (already supported). |
| Manual title/length entry | single videos | free | Already possible via the lesson editor. |
| **"Paste transcript"** in the notes panel | transcripts | free | Reliable; AI notes from pasted text (full confidence). **Recommended.** |
| Title/description AI notes (exists) | transcripts | Groq call | Already live, labelled lower confidence. |
| Data API captions | transcripts | — | Requires the video owner's authorisation: not usable for other people's videos. |
| Proxy/residential IPs for transcripts | transcripts | **(paid — needs approval)** | Possible ToS concerns; not recommended now. |

## 12. Reliable AI grouping for large playlists (B7)

Today the AI must list every video position (e.g. 100) plus titles and topics within 2,048
output tokens, which the reasoning model also spends on reasoning. Proposed (code change, needs
approval; each step keeps today's fallback):
1. **Lower reasoning effort** for structured tasks (Groq's gpt-oss supports a reasoning-effort
   setting **(verify parameter)**) and log Groq's error *code* (not content) so failures are
   diagnosable.
2. **Compact output:** the AI returns only module sizes (e.g. `[8,7,8,…]`) plus titles/topics,
   not every index; the server validates (sum = number of videos, 2–8 each).
3. **Cap and batch:** up to ~40 videos in one call; larger playlists → rule-based boundaries
   (8 per module) and **one** AI call that only names the modules; or batches of ~24 videos,
   spaced for the per-minute token limit.
4. Verify on staging with ≤ 2 Groq calls (one 10-video playlist, one 100-video playlist).

## 13. Free-tier limits and estimated costs

| Service | Free tier (verify current limits) | Paid option (needs approval) |
|---|---|---|
| Cloudflare Pages | static hosting, monthly build limit | not needed |
| Render | sleeps after idle (~28 s cold start), 512 MB, monthly instance hours per workspace | Starter: no sleep, a few USD per month per service |
| Neon | small storage, compute suspends after idle, short restore window | paid plans add storage/longer restore |
| Groq | rate-limited free plan, no charges | per-token billing; ≈ 0.005 USD per 4 generations (earlier estimate) |
| YouTube Data API | free daily quota | not needed at this scale |
| GitHub Actions | free for public repositories | not needed |

Baseline: **0 USD/month** on free tiers, with cold starts, rate-limited AI and limited restore.
Most valuable first paid item, if any: an always-on backend instance (removes B1's cold start).

## 14. Rollback procedures (production)

- Frontend: Cloudflare Pages → Deployments → roll back; **confirm** the served bundle name changed.
- Backend: Render → redeploy the previous commit (or Rollback); **confirm** via `/api/health`
  shape/version and a logged-in request. Check Auto-Deploy afterwards.
- AI: `AI_PROVIDER=mock` → redeploy → `"ai":"mock"`.
- Database: restore (Neon) or `alembic downgrade` after a `pg_dump`.
- After any rollback: Steps 6, 10, 11 checks. (Live rollback is still **pending** — B2.)

## 15. Final production launch checklist

Before creating resources
- [ ] Approve this plan, the paid items (if any), and the merge strategy
- [ ] Resolve or accept B1–B10; rollback rehearsal observed working on staging (B2)
- [ ] Render memory checked (B3); Auto-Deploy confirmed (B4)
- [ ] Frontend CI added and green (B9); Backend CI green

Create and configure
- [ ] Production Neon project; migrations at head; `pg_dump` taken
- [ ] Production Render service with new secrets; `/api/health` → `{"status":"ok","ai":…}`
- [ ] Production Pages project from `main`; CSP and headers checked
- [ ] `CORS_ORIGINS` = production origin; measure and set `TRUSTED_PROXY_HOPS` (B5)
- [ ] Groq production key (separate org if needed); `"ai":"groq"` confirmed without a call

Verify (same as staging)
- [ ] Steps 6, 10, 11 (UI journey), 12 (persistence incl. idle), 13 (isolation), 14 (monitoring)
- [ ] Rollback observed working once in production (frontend and backend)
- [ ] Demo `learnpathai.pages.dev` unchanged

Launch and after
- [ ] Alerts on (Render, Cloudflare, GitHub); first-week log review (errors, `rate_limited`, memory)
- [ ] Document the production record in `docs/deployment.md`
