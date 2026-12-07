# Deploying LearnPath AI (guide; staging deployed and verified 2026-12-01, production not deployed)

The public demo at **https://learnpathai.pages.dev/** (Cloudflare Pages, built **without**
`VITE_API_URL`) stays exactly as it is. The account-connected app is a **separate** Cloudflare
Pages project that talks to a separately hosted FastAPI backend and PostgreSQL database.

```
learnpathai.pages.dev          (public demo, unchanged, localStorage only)
learnpath-ai.pages.dev             ──►  staging API  ──►  staging PostgreSQL
learnpathai-app.pages.dev          ──►  production API ──►  production PostgreSQL
```
Keep staging and production fully separate: different databases, different `JWT_SECRET`,
different Groq keys if you can, different Pages projects. Test every change on staging first.

## 1. Hosting, accounts and costs

Chosen architecture: **Neon** (PostgreSQL 16) → **Render** (FastAPI from `backend/Dockerfile`) →
**Cloudflare Pages** (a new, separate project for the connected app) → **Groq** (AI).
Prices change; **every figure is an estimate to check on the provider's pricing page.**

| Part | Free tier (limits) | Always-on (estimate) |
|---|---|---|
| Cloudflare Pages | free for static sites | free |
| Render web service | 750 free instance-hours per workspace per month (one service all month); **spins down after 15 min idle, and the next request waits up to about a minute** while it starts; suspended until next month if the hours run out; no custom domain | from ~7 USD/month (Starter, 512 MB) |
| Neon PostgreSQL | free plan: 100 compute-hours and 1 GB storage per project per month; compute scales to zero after 5 min idle and wakes on the next query; no overage bills (it suspends instead) | Launch plan: usage-based (~0.106 USD per compute-hour, ~0.35 USD per GB-month), no minimum |
| Groq `openai/gpt-oss-120b` | free plan with rate limits may exist on your account (check) | ~0.15 USD per million input tokens, ~0.60–0.75 USD per million output tokens (third-party listings, Nov 2026; check Groq's own page) |

**Staging: about 0 USD** (all free tiers) plus Groq usage. **Small always-on production:**
roughly **7–30 USD/month** plus Groq. The smoke test in §7 costs about **half a US cent**.

Accounts: Cloudflare (you have it), GitHub (you have it), **Render**, **Neon**, Groq (you have
it). Use a password manager and turn on two-factor authentication. Never paste keys or
connection strings into code, commits, issues, chats or screenshots.

## 2. Staging deployment, step by step

Everything below is for **staging**; repeat later with new names and new secrets for
production. Nothing here touches `learnpathai.pages.dev`.

### Step 1 — Create the Neon database
1. In Neon: **New project** → name `learnpath-staging` → PostgreSQL **16** → a region close to
   your Render region (e.g. both in Frankfurt or both in Oregon).
2. Database name `learnpath`. Neon creates a role and shows a connection string.

### Step 2 — Prepare the connection string securely
1. In *Connect*, turn **connection pooling off** (use the **direct** host, without `-pooler`):
   the app keeps its own pool, and PgBouncer's transaction mode breaks asyncpg's prepared
   statements and Alembic migrations.
2. Neon shows `postgresql://ROLE:PASSWORD@HOST/learnpath?sslmode=require&channel_binding=require`.
   Rewrite it for the app's async driver:
   **`postgresql+asyncpg://ROLE:PASSWORD@HOST/learnpath?ssl=require`**
   (scheme `postgresql+asyncpg`; remove `sslmode` and `channel_binding`, which asyncpg doesn't
   accept; add `ssl=require`. Verified locally: SQLAlchemy passes `ssl=require` to asyncpg.)
3. Keep it only in your password manager and in Render's environment settings.

### Step 3 — Run the migrations (from your computer)
```bash
cd backend
read -s DB_URL            # paste the converted URL, press Enter (not echoed, not in history)
DATABASE_URL="$DB_URL" JWT_SECRET=$(python3 -c "import secrets;print(secrets.token_urlsafe(48))") \
  AI_PROVIDER=mock uv run alembic upgrade head
DATABASE_URL="$DB_URL" JWT_SECRET=$(python3 -c "import secrets;print(secrets.token_urlsafe(48))") \
  AI_PROVIDER=mock uv run alembic current      # → 0008 (head)
unset DB_URL
```
(The throwaway `JWT_SECRET` only satisfies the settings check; migrations don't use it.)
Before any later migration: back up first (Neon *branch* or `pg_dump`).

### Step 4 — Create the Render backend service
1. Render → **New → Web Service** → connect the GitHub repository → branch `feature/backend`
   (after you push it) or `main` later.
2. **Language/Runtime: Docker. Root directory: `backend`.** Dockerfile path: `./Dockerfile`.
   The image's own start command is used:
   `uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers` (leave the start command
   empty).
3. Instance type: Free (staging). One instance only (rate limits are in memory).
4. **Health check path: `/api/health`** (Settings → Health checks).

### Step 5 — Environment variables (Render → Environment)
| Variable | Staging value |
|---|---|
| `PORT` | `8000` (**required on Render**: its default is 10000, but the image listens on 8000) |
| `ENVIRONMENT` | `production` (same safety checks as production) |
| `DATABASE_URL` | the converted URL from Step 2 (secret) |
| `JWT_SECRET` | new random value: `python3 -c "import secrets;print(secrets.token_urlsafe(48))"` (secret) |
| `CORS_ORIGINS` | the staging Pages URL from Step 7, e.g. `https://learnpath-ai.pages.dev` (https, no trailing slash; several = comma-separated) |
| `AI_PROVIDER` | `mock` for the first deploy (no AI cost); `groq` after the smoke test |
| `GROQ_API_KEY` | your key (secret; only when `AI_PROVIDER=groq`) |
| `FORWARDED_ALLOW_IPS` | **leave unset** (the image uses `127.0.0.1`; production refuses `*`) |
| `TRUSTED_PROXY_HOPS` | `0` (the default) until measured; measured **`1`** on this staging (Cloudflare → Render) — see "Client IPs behind Render". Measure again for production |
| `API_DOCS` | production: leave unset → off (B10). Local development: on by default. **Staging: off — accepted known difference** (an `API_DOCS=true` entry never reached the process: startup line `API_DOCS=unset`; decided 2026-12-03 not to work around it) |
| optional | `ACCESS_TOKEN_EXPIRE_MINUTES` (60), `AI_RATE_LIMIT_PER_MINUTE` (10), `LOG_LEVEL` (INFO) |

On start the app refuses unsafe production settings (SQLite, `CORS_ORIGINS=*`, http origins,
the example secret) and Render shows the reason in the logs.

### Client IPs behind Render (how the login limits identify callers safely)
**The vulnerability (found in Phase 10I, fixed in code):** the login rate limits count failures
per client IP. `X-Forwarded-For` lists whatever the caller wrote **first** and each proxy's
appended address **last**. Render's proxy appends without removing the caller's text (community
reports; Render's docs don't describe it). uvicorn with `FORWARDED_ALLOW_IPS=*` uses the
**leftmost** entry — so a caller could invent a new IP for every attempt and never be limited.

**The fix (app code, `client_ip()` in `backend/app/core/rate_limit.py`):**
- `TRUSTED_PROXY_HOPS=0` (default): forwarded headers are ignored; the direct connection's
  address is used. Nothing to spoof — safe locally, in Docker and on Render.
- `TRUSTED_PROXY_HOPS=N`: the N-th entry **from the right** (what your own proxies wrote) is
  the client; anything further left is ignored. It is believed only when the direct connection
  comes from an internal network (10/8, 172.16/12, 192.168/16, 100.64/10, loopback, IPv6 ULA):
  a caller reaching the app straight from the internet can't use the header. Too few entries or
  a non-IP value → the direct address.
- Production refuses to start with `FORWARDED_ALLOW_IPS=*`.

**Before measuring:** leave both at their defaults. All visitors then share Render's proxy
address for the login limits — fine for a staging site you use alone.

**Measured on staging (2026-12-01): `TRUSTED_PROXY_HOPS=1`.** The `onrender.com` edge is
Cloudflare (`server: cloudflare`, `cf-ray`) in front of Render. With `LOG_LEVEL=DEBUG`, failed
logins carrying 0, 1 and 2 invented `X-Forwarded-For` entries arrived with **1, 2 and 3** entries,
peer on a private network **True**: exactly one entry is appended (Cloudflare documents that it
appends the visitor address) and the caller's text stays on the left. Verified after setting
`TRUSTED_PROXY_HOPS=1` (and `LOG_LEVEL` back to `INFO`; note that saving two variables one after
the other made two deploys, and each restart clears the in-memory counters):
- spoofing: 6 failed logins, each with different invented entries → the 6th is `429` (three runs);
- stable per client: the block held through 7 minutes without any request;
- independent clients: while this machine stayed blocked (polled every 15 s, never reset), a phone
  on mobile data got the normal "Incorrect email or password" for the same account.
`FORWARDED_ALLOW_IPS` stays unset.

**Limitations seen during the measurement (not resolved):** the counters live in the process's
memory, so every deploy or restart clears them (the first early reset was the second of two
deploys). A second early reset, about 7 minutes into a 15-minute window, stays **unexplained**:
no restart showed in Render's logs, this machine's public IPv4 was unchanged and the API has no
IPv6 address. A later 7-minute silent test and the 15-second poll did not reproduce it. Treat the
login limits as best-effort brute-force protection, not a guarantee; a shared store (e.g. Redis)
would make them survive restarts.

**Measuring N on staging (no addresses are ever logged):**
1. Render → Environment → `LOG_LEVEL=DEBUG` → Save and deploy.
2. Open the staging site in your browser and log in once (browsers send no `X-Forwarded-For`).
3. Render → Logs → find `client ip: K X-Forwarded-For entries, peer on a private network: True/False`.
4. If the peer is on a private network: `TRUSTED_PROXY_HOPS=K` (the number of entries your
   request arrived with). If it says `False`, keep `0` (the peer isn't an internal proxy).
5. Set `LOG_LEVEL=INFO` again and redeploy.
6. Check: a wrong password 6 times from your browser → the 6th answer is "Too many login
   attempts"; a phone on mobile data can still log in (a different client is counted separately).

**Limitations (infrastructure-dependent):** the safety of N > 0 relies on every proxy in front
appending honestly and on the app being reachable from outside only through them; other services
in your own Render private network could reach it directly. Counters are per process (one
instance only).

### Step 6 — Check the health endpoint
`curl -fsS https://<your-service>.onrender.com/api/health` → HTTP 200 (the first call after a
spin-down can take up to about a minute), body `{"status":"ok","ai":"groq"|"mock","commit":"<7-char hash>"}`:
`commit` comes from Render's `RENDER_GIT_COMMIT` (only a hex hash is ever shown; `unknown` locally or
if missing), so after a deploy or rollback it tells which commit is really running. Open
`https://<your-service>.onrender.com/docs` to see the API where `API_DOCS` allows it (staging).

### Step 7 — Create the separate Cloudflare Pages project
1. Cloudflare → Workers & Pages → **Create → Pages → Connect to Git** → this repository →
   project name `learnpathai-app-staging` (**not** the existing `learnpathai` project).
2. Production branch: the branch you pushed (e.g. `feature/backend`). Framework preset: None.
   Build output directory: `dist`.

### Step 8 — Configure `VITE_API_URL` (and the build)
Project → Settings → Environment variables (build):
- `VITE_API_URL` = `https://<your-service>.onrender.com` (no trailing slash, no path, no
  credentials: the app refuses those). This value is **public** in the JavaScript; it's only an
  address.
- `API_ORIGIN` = the same value (used only during the build, for the CSP; not bundled).
- `NODE_VERSION` = `22` (Vite 7 needs Node ≥ 20.19; Cloudflare's current build image already
  defaults to Node 22, so this just pins it).

Build command:
```bash
test -n "$API_ORIGIN" && npm ci && npm run build && sed "s#https://API.EXAMPLE#${API_ORIGIN}#" deploy/cloudflare-pages/connected/_headers > dist/_headers
```

### Step 9 — Configure CORS
Put the exact Pages URL from Step 7 (scheme + host, e.g. `https://learnpath-ai.pages.dev`)
in Render's `CORS_ORIGINS` and redeploy the backend. A mismatch shows as a CORS error in the
browser console on login.

### Step 10 — Check the CSP headers
`curl -sI https://learnpath-ai.pages.dev/ | grep -i content-security-policy` →
the policy with your API origin in `connect-src`. In the browser console: no "Refused to …"
messages. (Directive-by-directive explanation in §3.)

### Step 11 — Connected-mode smoke test (browser, DevTools open)
Register → dashboard → create a course → generate a path (labelled sample path while
`AI_PROVIDER=mock`) → open a lesson and its video link (new tab) → generate notes → run the
timer for over a minute → complete the lesson → take a quiz → see results and topic labels →
build an "All courses" plan → import an exported demo file in a fresh account (Settings).

### Step 11b — Switch from mock AI to real Groq (only after Steps 6–13 pass, and with approval)
1. Groq console → API Keys → create a key named `learnpath-staging` (a separate key per
   environment, so it can be revoked alone).
2. Render → your service → **Environment** → add `GROQ_API_KEY` (paste, it's stored as a secret),
   change `AI_PROVIDER` to `groq` → **Save, rebuild and deploy**.
3. Check, without spending a call: `curl https://<service>.onrender.com/api/health` →
   `{"status":"ok","ai":"groq"}`. If it says `"ai":"mock"`, Render → Logs → search `ai provider`:
   the startup line shows `AI_PROVIDER='…'`, whether the Groq key is present / missing / blank,
   and the names of GROQ variables the process received (never the key).
4. Generate one path, one set of notes and one quiz; each should say it was written by AI, or
   show a labelled fallback with its reason. Expected: < 1 US cent for these three.
5. **Rollback** (instant, no code change): Render → Environment → `AI_PROVIDER=mock` → Save,
   rebuild and deploy → `/api/health` shows `"ai":"mock"`; generated content already saved stays.
   If a key may have leaked: Groq console → API Keys → revoke it, create a new one, update Render.

**Result on staging (2026-12-01), 5 Groq calls in total** (free plan; model
`openai/gpt-oss-120b`):

| Check | Result |
|---|---|
| Key works | local `scripts.ai_check --ping`: ok, 979 ms, 313 tokens, schema valid |
| Learning path | `source ai`, badge "AI-designed path": 4 modules / 17 distinct lessons fitting the goal (variables → control flow → DOM → a to-do app with localStorage), 0 sample lessons |
| Notes | Render can't fetch YouTube transcripts (`transcript_status: error`, as warned in §7): the server answers `409 no_transcript` **before** any AI call; "Generate from title & description" → `source ai`, `low_confidence: true`, labelled "Generated by AI from the title and description · lower confidence" |
| Lesson quiz | `201`, `source ai`, 5 distinct questions (MCQ + true/false) on 3 topics, "written by AI from your lesson material"; submitted → graded and stored (20 %, per-topic results) |
| Module practice quiz | `201`, `source ai`, scope `module`, 5 distinct questions, 2.0 s |
| Mixed practice (course-wide) | question bank by design (AI writes only module/topic practice), labelled "question bank"; no AI call |
| Persistence | after reload the AI path, AI notes and attempt are identical on the server and the notes are on screen |
| Isolation | another account gets 404 for the course, AI notes, AI quiz and attempt |
| Browser | no app errors, CSP/CORS violations or failed requests; the only 4xx were the documented `409 no_transcript` and expected 404s |

Root cause of the first attempts staying in mock mode: the running process saw
`AI_PROVIDER='mock'` (the key was present); the value had not been changed on Render.
`/api/health` and the startup line (commit `6f04455`) now make this visible immediately.

Limitations: transcripts from Render are blocked, so staging notes are lower-confidence (from title
and description) unless a lesson's transcript can be fetched; worst case a generation can exceed
the browser's 90 s wait (30 s timeout × up to 3 attempts, plus 15 s for a transcript) — the browser
then reports a timeout although the server may still save the result; after a Render cold start
(≈ 28 s) the browser's 20 s limit for ordinary requests can show "taking longer than expected" —
trying again is safe (a timed-out registration did not create the account); memory: enabling Groq
adds ≈ 3 MB (measured locally: 154 MB app in mock mode, +2.7 MB after 30 Groq-sized calls), but
**Render memory verification is pending**: Render's memory graph was unavailable when checked, so the real figure on the 512 MB instance is unverified (Render → Metrics → Memory); the free plan's limits
return `rate_limited` fallbacks (labelled) rather than costs; counters for the per-user AI limit
(10 per minute) are in memory like the login limits.

### Step 12 — Persistent data
Refresh: still logged in, same data. Log out, log in again: same data. Wait until Render spins
down (15 min idle; Neon also pauses after 5 min) and open the site again: after the cold start, everything is still there
(it's in Neon, not in the container).

### Step 13 — Account isolation
Register a second account in a private window: no courses, plans or attempts of the first.
Opening a URL of the first account's course shows "not found".

### Step 14 — Monitoring
Render → Logs (requests and errors; secrets are redacted by the app) and Metrics; Neon →
Monitoring (connections, storage); Cloudflare Pages → Deployments (build logs). Optional: an
uptime monitor on `/api/health` (it also keeps a free instance awake while it runs).
`/api/health` is static: it shows the process answers, **not** that the database is reachable.
An uptime monitor on it won't notice a Neon outage; check Neon → Monitoring, or use a logged-in
request (e.g. `GET /api/courses`) when you need to know the database answers.

### Step 15 — Rolling back safely
- **Frontend:** Cloudflare Pages → Deployments → *Rollback* to the previous build.
- **Backend:** Render → Events/Deploys → *Rollback* to the previous deploy.
- **Database:** restore the Neon branch/backup you made before migrating; or, if a migration
  must be undone, `uv run alembic downgrade <previous revision>` (every migration downgrades;
  tested). Always back up first.
- Then run Steps 6, 10 and 11 again.

**Live rollback rehearsal on staging (2026-12-03, zero Groq calls): dashboard rollbacks did NOT
take effect; git pushes did.** Version signals: backend `/api/health` → `"commit"` (from
`RENDER_GIT_COMMIT`) plus code-level shape; frontend: the served bundle name. Start: backend
`2c85adc`, frontend `index-Byl5XX3E.js`, Auto-Deploy **On**; database head `0008` for every target
(no migrations between them); a dedicated test account and course.

| Step (each confirmed by you in the dashboard) | Dashboard said | Observed live (checked ≥ 2–7 min) |
|---|---|---|
| 1. Render → Events → **Rollback** to `8916caa` | rollback deploy Live | still `2c85adc`; the startup line still had the `2c85adc`-only "api docs …" part → **no effect** |
| 2. Render → Manual Deploy → **Deploy a specific commit** `8916caa` | Live | still `2c85adc` → no effect |
| 2b. Same, commit `a2d9a00` (its code has **no** `commit` field) | "Deploy live for a2d9a00" | the response still had `"commit":"2c85adc"`, which `a2d9a00` can't produce → **code-level proof** the old code didn't run |
| 3. Cloudflare → Deployments → **Rollback** to `0948054b` (`index-DGfZJ2dM.js`, pre-B1) | rolled back | still `index-Byl5XX3E.js` with the B1 code → no effect |
| 4. Roll forward: Render "Deploy latest commit" `2c85adc`; Cloudflare rollback to `1322ef46` (latest) | Live / current | `2c85adc`, `index-Byl5XX3E.js` (unchanged throughout) |
| 5. Auto-Deploy | still **On** | — |

Throughout: health ok, `"ai":"groq"`, login works, the test course persisted, CSP present with the
API origin, CORS 200; no-AI browser regression after roll-forward 11/11. Same service, same URL,
the only service for this repository (you confirmed). Cause not found (Render and Cloudflare
both affected, so likely how dashboard actions reach these projects — not visible to us).

**Reliable rollback path (proven by every deploy so far): a forward `git revert` pushed to the
deployed branch** — Auto-Deploy builds it and `/api/health` → `commit` / the bundle name confirm it
within about a minute; history stays intact (no force-push). Database: same rule as before (back
up, `alembic downgrade` only if a migration must be undone). Until a dashboard rollback is ever
observed working, treat the dashboard Rollback buttons as unverified.

**`git revert` rollback rehearsed live on staging (2026-12-07, Phase A task 10, zero Groq calls,
no data written; no migration involved, database head `0008` throughout):**

| Step | Pushed | Staging after | Evidence |
|---|---|---|---|
| 0. Before | — | `2c85adc`, `index-Byl5XX3E.js` | — |
| 1. Deploy Phase A | `bf3abdb` | `bf3abdb`, `index-CUD9jE2G.js` (~1 min) | `GET /api/me/export` without token → 401 (route exists); bundle contains "Download my data" |
| 2. Roll back: `git revert b5c20c5` (account export/delete) | `ac936a7` | `ac936a7`, `index-9K9pPMed.js` in **63 s** | export → **404**; bundle no longer contains the feature |
| 3. Roll forward: revert the revert | `c246779` | `c246779`, `index-CUD9jE2G.js` in **47 s** | export → 401; same bundle hash as step 1 (identical tree) |

CI passed on `c246779` (the runs for the two earlier pushes were cancelled when superseded).
**Result: the `git revert` + push rollback is verified on both Render and Cloudflare Pages.**
A rollback that crosses a migration still needs the database steps above, which were not part
of this rehearsal.

**Status on staging (2026-12-01): Ready, not rehearsed.** The live rollback rehearsal did **not**
pass and is not counted as verified.
- Ready: Cloudflare keeps every build at its own preview address (the `b6fcc92` build `76dbdb17…`
  still serves its old bundle `index-8fe3Kt4y.js`); CI checks that every migration downgrades;
  the Neon project shows a restore window; turning AI off (`AI_PROVIDER=mock`) is checked with
  `/api/health` → `"ai"`; data written before the attempt stayed readable.
- **Unresolved:** a rollback to `b6fcc92` was selected and confirmed twice in both dashboards, and
  both showed `b6fcc92` as current, but the live services kept serving the newest code for the
  whole check window (6 checks over ~2 minutes each time): `/api/health` still returned the `"ai"`
  field (exists only from `6f04455`) and the site still served `index-XrMir3OQ.js`. Cause not
  found. Before relying on a rollback, confirm it the same way: the served bundle name and the
  health response must change, not only the dashboard.
- If Render switched Auto-Deploy off during the attempt, switch it back on (Settings) or pushes
  won't deploy.

### Staging verification record (2026-12-01)
Staging: frontend `https://learnpath-ai.pages.dev` (Cloudflare Pages, branch `feature/backend`,
`NODE_VERSION=22`), backend `https://learnpath-api-staging.onrender.com` (Render free, Frankfurt,
Docker), Neon PostgreSQL (Frankfurt, migrations at `0008`), `AI_PROVIDER=mock` for Steps 6–14 (Groq since Step 11b),
`TRUSTED_PROXY_HOPS=1`. Browser checks: Playwright + Chrome, a browser reporting `Asia/Calcutta`.

| Step | Result |
|---|---|
| 6 Health | `200 {"status":"ok"}` (since `6f04455` also `"ai"`: `groq` or `mock`); warm ≈ 0.2–0.3 s; first request after 30 min idle 28.3 s (cold start) |
| 7–10 Pages, `VITE_API_URL`, CORS, CSP | CSP with the Render origin in `connect-src`, no `API.EXAMPLE`; CORS allows only the staging origin; bundle contains no secrets; HTTP → HTTPS |
| 11 Smoke test | 10/10 through the UI (register, course, sample path, video tab, sample notes, 75 s timer session, complete, quiz + Overview, "All courses" plan, demo export → import) |
| 12 Persistence | 8/8: reload, logout/login, fresh context, isolation, 30 min idle + cold start, console/network, fixed defects |
| 13 Isolation | 8/8: B sees nothing of A; A's URLs → "not found"; 9 reads and 21 writes on A's data → 404, A unchanged; reverse direction; no/forged token → 401 |
| Client IP | `TRUSTED_PROXY_HOPS=1` measured and verified: spoofing blocked, per-client limits; one unexplained early counter reset (see "Client IPs behind Render") |
| 14 Monitoring | see below |
| 15 Rollback | **Rehearsed 2026-12-03: dashboard rollbacks (Render Rollback, Render specific commit, Cloudflare rollback) had no live effect; git push deploys do** — use `git revert` + push (see Step 15) |
| 11b Real Groq | path, notes (title/description fallback), lesson quiz and module quiz written by AI; persisted and isolated; 5 Groq calls (see Step 11b) |

Defects found and fixed on the way: legacy time zone names such as `Asia/Calcutta` were rejected
by the slim image (`b6fcc92`, `tzdata`); in connected mode the Overview failed after a quiz, saved
notes showed "No notes yet" after a course reload, and the new-course page claimed browser-only
storage (`9ac546e`).

Step 14 checks from outside: health and frontend answer; a logged-in write and read-back reach
Neon; malformed JSON → the standard `422`, missing token → `401`, unknown route / wrong method →
`404` / `405`, no stack traces or file paths in any answer; a rejected password is not echoed;
failed logins → `429` after 5 per client and account. Log redaction is covered by the backend
tests. Dashboard-only (do these yourself): Render → Metrics (memory/CPU) and Logs (search for
`eyJ`, `password`, `postgresql://`: only `[REDACTED]` should appear); Neon → Monitoring
(storage, compute, connections) and the restore window of your plan; Render → Settings →
Notifications (deploy failures); Cloudflare Pages → Deployments. `/docs` and `/openapi.json` are
public on staging; decide before production whether to keep them. No uptime monitor is set up on
purpose: it would keep the free instance awake.

### Production-blocker verification on staging (2026-12-01, `8dd392f`)
Cold-start handling verified on a real cold start (registration succeeded after 30 s with the
"Waking the server…" state); 100-video playlist AI-grouped with one Groq call (13 named modules,
100 distinct lessons); Render memory peak 213 MB of 512 MB (first real figure, from the deployed process's `peak_mb` log lines); no-AI regression 11/11;
single-video import via the YouTube Data API verified on 2026-12-02 after a new key (2 lessons with
API titles and lengths, AI-grouped; the earlier `accessNotConfigured` came from the previous key's
project). Groq calls for the blocker checks: 2 in total. Details and open items: `docs/production-plan.md`, "Blocker status".

### Provider assumptions to verify yourself (they can change)
- Render: Docker root directory + `PORT` handling, free-tier spin-down time, health-check
  timeout (docs: 2xx/3xx within 5 s), rollback location in the dashboard.
- Neon: where the "direct vs pooled" switch is; free-plan storage and restore window.
- Cloudflare Pages: `NODE_VERSION` support in the build image; `_headers` in the output
  directory is applied. **Checked:** this GitHub repository has no Cloudflare Pages integration
  (no Cloudflare checks/deployments), so `learnpathai.pages.dev` is published another way (direct
  upload or another repository): confirm how in your Cloudflare dashboard. The repository's own
  GitHub Pages site deploys from `main`, so merging Phase 10 into `main` redeploys **that** site
  (still demo mode without `VITE_API_URL`, but new code).
- Groq: current price and your plan's rate limits for `openai/gpt-oss-120b`.

## 3. Content Security Policy

Files: `deploy/cloudflare-pages/demo/_headers` and `deploy/cloudflare-pages/connected/_headers`.
Verified in headless Chrome with the policy enforced: every screen of both builds, the 3D
companion at all three quality levels, no violations (Phase 10I hardening).

```
default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self';
style-src-attr 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self';
connect-src 'self' blob: https://API.EXAMPLE; manifest-src 'self'; frame-src 'none';
frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'none';
upgrade-insecure-requests
```

| Directive | In plain words | Why this value |
|---|---|---|
| `default-src 'none'` | Anything not listed below is blocked | Start closed, open only what the app uses |
| `script-src 'self' 'wasm-unsafe-eval'` | Run JavaScript only from our own site; allow compiling WebAssembly | The app's JS is bundled on our origin; the 3D models are meshopt-compressed and three.js decodes them with a small WebAssembly module. `'wasm-unsafe-eval'` allows only that; JavaScript `eval` stays blocked |
| `style-src 'self'` | Stylesheets only from our own site | Bootstrap and the app CSS are bundled |
| `style-src-attr 'unsafe-inline'` | Allow `style="…"` attributes in the page's HTML | A few templates set inline widths (progress bars, the companion); `<style>` blocks and outside stylesheets stay blocked |
| `img-src 'self' data: blob:` | Images from our site, inline `data:` images, and images the page creates | Bootstrap's form icons are `data:` SVGs; three.js turns model textures into `blob:` images on Safari / older Firefox |
| `font-src 'self'` | Fonts only from our site | DM Sans / Instrument Serif are self-hosted |
| `connect-src 'self' blob: https://API…` | Where the page may send requests | Our site (3D models), `blob:` (three.js reads its own textures), and the API. The demo has no API entry |
| `manifest-src 'self'` | Web app manifest only from our site | Future-proof; nothing else needed |
| `frame-src 'none'` | The page may not embed other sites | Lessons open YouTube/Vimeo **in a new tab** (`rel="noopener noreferrer"`); nothing is embedded. If embeds are ever added: `frame-src https://www.youtube-nocookie.com https://player.vimeo.com` |
| `frame-ancestors 'none'` | No other site may put this app in a frame | Stops click-jacking (with `X-Frame-Options: DENY` for old browsers) |
| `object-src 'none'` | No plugins (`<object>`, `<embed>`) | Not used; an old attack path |
| `base-uri 'none'` | A `<base>` tag can't redirect relative links | Not used |
| `form-action 'none'` | Forms can't be submitted to any URL | Every form is handled by JavaScript; if a script ever failed, a password could otherwise end up in a URL |
| `upgrade-insecure-requests` | Load http resources over https | Belt and braces in production (removed only for local http testing) |

Also sent: `X-Content-Type-Options: nosniff` (no guessing file types),
`Referrer-Policy: strict-origin-when-cross-origin` (other sites see only our domain),
`Permissions-Policy` (no camera, microphone, location, payment, USB), and long-term caching for
the hashed `/assets/*` files. Not supported by the policy: browsers without `'wasm-unsafe-eval'`
(Safari < 16) show the 2D companion picture instead of the 3D model (the app's own fallback).

## 4. Order of a deployment

1. Database (migrations) → 2. backend (env, health check green) → 3. `CORS_ORIGINS` = the
frontend URL → 4. frontend build with `VITE_API_URL` + `_headers` → 5. smoke tests (below).

## 5. Post-deployment checks (staging first)

- `curl -fsS https://<api>/api/health` → 200; `https://<api>/docs` loads.
- Response headers of the frontend include the CSP (`curl -sI https://<pages-url>/`).
- In the browser (DevTools console open, no red errors or CSP violations):
  register → log in → refresh → still logged in; create a course; generate a path; open a
  lesson and the video link; generate notes; run the timer for over a minute; take a quiz;
  build a plan; import an exported demo file in a fresh account; log out; a second account sees
  nothing of the first; the public demo still works.
- Real Groq and YouTube: §7.

## 6. Backups and rollback

- **Backups:** the provider's automatic backups (check the retention on your plan) and a manual
  `pg_dump "$DIRECT_URL" > backup-YYYYMMDD.sql` before each migration.
- **Frontend rollback:** Cloudflare Pages → Deployments → *Rollback* to the previous build.
- **Backend rollback:** Render → Deploys → redeploy the previous commit.
- **Database rollback:** prefer restoring the backup / Neon branch. If a migration must be
  undone: `uv run alembic downgrade <previous revision>` (tested: every migration downgrades).
- **Restore rehearsal** (isolated branch, app run locally, staging untouched) and the steps for
  a real incident: `docs/restore-rehearsal.md`. `scripts.schema_drift` (read-only) lists tables
  the app doesn't define and app tables that are missing.
- **Analytics:** Cloudflare Web Analytics stays **off** for both Pages projects (decision
  2026-12-07). The CSP (`script-src 'self'`, `connect-src` = the API) would also block its beacon.
- After any rollback, run the smoke tests again.

## 7. Real Groq and YouTube smoke tests (need your approval; Groq costs credits)

**Usage estimate** (default `AI_MAX_OUTPUT_TOKENS=2048`, transcripts cut to 12,000 characters):

| Step | Calls | Input tokens (approx.) | Output tokens (max) |
|---|---|---|---|
| `uv run python -m scripts.ai_check --ping` | 1 | < 300 | small |
| Generate a path for one course | 1 | ~1,000–2,000 | 2,048 |
| Generate notes for a captioned lesson | 1 | ~3,500 | 2,048 |
| Generate a lesson quiz | 1 | ~3,500 | 2,048 |
| **Total** | **4** | **~10,000** | **≤ ~6,200** |

**Expected cost:** ~10,000 × 0.15 USD/M + ~6,200 × 0.60–0.75 USD/M ≈ **0.005–0.006 USD** (about half
a US cent); with every call retried twice (`AI_MAX_RETRIES=2`), at most ≈ 0.02 USD. `gpt-oss-120b`
is a reasoning model: its reasoning tokens count as output and are capped by the same 2,048
limit, so a call can't exceed it. Prices: third-party listings (Nov 2026) — check Groq's page.

Steps (local, with your `backend/.env`, never printing the key):
1. `uv run python -m scripts.ai_check` → provider `groq`, key "set", model shown (no call).
2. `uv run python -m scripts.ai_check --ping` → `ping ok: model=… latency=…`.
3. Start the normal backend (`uv run uvicorn app.main:app`) and the connected frontend; make
   one course; **generate path** → the course shows the AI source (or a labelled fallback with
   `path_fallback_reason`); generate **notes** for a lesson with the video `W6NZfCO5SIk` → "AI
   notes"; generate a **lesson quiz** → toast "written by AI".
4. Fallback check without spending: set `AI_PROVIDER=mock` → the same actions say "sample /
   question bank"; invalid AI output is already covered by automated tests.

**YouTube** (no key; uses yt-dlp and youtube-transcript-api): already checked against the real
service in Phase 10I hardening: video metadata, a 38,881-character transcript, a non-existent
video (`unavailable`), a missing transcript (`TranscriptMissing`), a real playlist capped at 3
videos, and a malformed playlist ID (import job reports `fetch_failed`). To repeat in the app:
import a short public playlist and generate notes for one of its captioned videos. Keep it
small: YouTube may rate-limit or block repeated automated requests, especially from cloud IPs.

**YouTube on staging (Render, 2026-12-01; `AI_PROVIDER=groq`, `PLAYLIST_MAX_VIDEOS` default 100;
1 Groq call in total).** The same requests work from a local machine (Phase 10I).

| Request | Confirmed result | Groq calls |
|---|---|---|
| Single-video import (`W6NZfCO5SIk` + invalid `aaaaaaaaaaa`) | task `failed`, `no_available_videos` ("None of these videos can be imported."): the real video was rejected too | 0 (fails before grouping) |
| Transcript for a lesson video (Step 11b) | `transcript_status: error`; notes → `409 no_transcript` before any AI call; "Generate from title & description" works (lower confidence) | 0 for the refusal |
| Playlist import (freeCodeCamp uploads `UU8butISFwT-Wl7EV0hUK0BQ`) | task `succeeded`: 100 lessons (the cap), all with real titles, YouTube links and lengths, 100 distinct titles | — |
| AI grouping of that 100-video playlist | Groq answered **HTTP 400**; stored `path_fallback_reason: upstream_400`; the app fell back to rule-based grouping (13 modules "Part 1…13", up to 8 videos each), labelled "From your videos · AI unavailable" | 1 (rejected) |
| Non-YouTube link | `422` "Only https YouTube playlist links are supported" | 0 |
| Malformed playlist ID | task `failed`, `fetch_failed` ("Couldn't read the playlist from YouTube.") | 0 |

**Suspected causes (not confirmed; the server logs only outcome codes, and confirming would
need more requests or Groq calls):**
- Single videos and transcripts: YouTube treats requests from cloud/datacenter addresses as
  automated. Supporting evidence: the playlist uses yt-dlp's *flat* extraction (only the playlist
  page) and works, while single videos use a *full* watch-page extraction and transcripts use
  `youtube-transcript-api` — both fail on Render and work locally.
- Large-playlist grouping: the AI must return every video position (100 here) plus titles and
  topics within `AI_MAX_OUTPUT_TOKENS=2048`, which `gpt-oss-120b` also spends on reasoning; Groq's
  JSON mode answers 400 when it can't produce complete valid JSON. **AI grouping has not been
  verified with real Groq at any playlist size** (the Phase 10I YouTube check used mock AI; the
  real-Groq checks covered paths, notes and quizzes only), so a small-playlist success is not yet
  shown either.

The fallbacks behaved as designed in every case: nothing crashed, nothing half-imported, and the
labels say when AI or a transcript wasn't used. Solutions: `docs/production-plan.md`.

## 8. Docker and CI

Docker isn't installed on the development Mac, so the image hasn't been built locally since
Phase 8. On a machine with Docker:
```bash
docker compose up -d --build                       # db → migrate → backend
curl -fsS http://localhost:8000/api/health
docker compose exec -T db psql -U learnpath -d learnpath -tAc "SELECT version_num FROM alembic_version"   # 0008
docker compose exec backend id -u                  # not 0 (non-root)
docker compose run --rm backend sh -c 'test ! -e /app/.env && test ! -e /app/tests && echo clean'
docker compose down && docker compose up -d && curl -fsS http://localhost:8000/api/health   # data kept (volume)
docker compose down -v                             # clean up
```
GitHub Actions (`.github/workflows/backend-ci.yml`) runs the same checks (Ruff, migrations,
PostgreSQL + SQLite tests with coverage, Docker build, Compose) on the next push of
`feature/**` or `main` that touches the backend. The Compose job's migration check was fixed in
Phase 10I hardening (it expected `0006`; the project is at `0008`).
