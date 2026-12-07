# LearnPath AI — master completion plan (source of truth)

Last updated: 2026-12-07 · branch `feature/backend` · staging runs `653bfef` (tutor sharing with
invite codes; Neon at migration `0011`).

This file tracks every phase of the completion directive. Status words are used strictly:
**feature-complete** (built + automated tests) · **staging-verified** (exercised on staging) ·
**production-ready** (all blockers closed) · **production-deployed** (live in production).
Nothing is production-ready or production-deployed today.

Detailed evidence lives in: `docs/FINAL_PROJECT_AUDIT.md` (2026-12-06 audit; per-requirement PRD
matrix in §3), `docs/phase-a-progress.md` (Phase A), `docs/deployment.md` (staging, rollback),
`docs/production-plan.md`.

---

## Phase 0 — Recovery and audit ✅

**Recovered state.** Git clean on `feature/backend`, in sync with `origin`. Phase A (audit fixes)
complete and pushed: S1/S2 security, transcript paste/upload, server export, account deletion,
privacy notice, accessible lists, dependency audit, docs, live `git revert` rollback rehearsal.
The handbook task is stopped (not resumed). `docs/FINAL_PROJECT_AUDIT.md` was untracked; now
committed as the baseline.

**Three different things called "LearnPath":**

| Artefact | Where | What it is |
|---|---|---|
| HTML design prototypes | `../../Atlas Sidebar.dc.html`, `../../Learning Atlas v2.dc.html` (outside the repo) | Static design studies. Not deployed, not maintained, not the app |
| Demo app | `learnpathai.pages.dev` (no `VITE_API_URL`) | The real frontend running on localStorage sample data; no accounts, no AI |
| Connected app | `learnpath-ai.pages.dev` → Render API → Neon (staging) | The real product: accounts, server data, Groq AI |

**Tools available in this session:** shell, git (push works; `gh` is not authenticated, CI is read
through the public GitHub API), uv/pytest/ruff, node/npm/vite, curl to staging. No Playwright
installed locally and no browser-automation MCP connected → **browser walkthroughs and
screenshots need you (or a browser tool) — recorded as a gap, never claimed.**

### Feature-completion matrix (summary; per-FR rows in the audit §3, updated here)

| Area | Status | Evidence / files | Missing / next |
|---|---|---|---|
| F1 paths, modules, lessons, CRUD, reorder, prerequisites | Complete and verified (automated + staging) | `paths.py`, `path_structure.py`, `domain.js`; backend + live tests | Visual prerequisite graph (good-to-have) |
| F1 YouTube single video / playlist / 100-video playlist | Staging-verified (B6 videos, B7) | `playlist_service.py`, `youtube_api.py` | Cancellation not supported (by design); re-verify in Phase 3 |
| F2 AI notes from YouTube transcript | Partial: blocked on Render (YouTube refuses cloud IPs) | `transcript_service.py` | External limitation; fallbacks below |
| F2 notes from pasted / uploaded `.srt`/`.vtt` | Feature-complete; not staging-verified by hand | `captions.py`, `notes-actions.js` | Transcript preview, persistence (Phase 3) |
| F2 title/description fallback, manual notes, edit/undo | Complete and verified | `notes.py` | — |
| F2 revision-note lists | Complete (semantic `<ul>`) | `components.js` | Screen-reader check (manual) |
| F3 timer, sessions, streaks, goals, analytics | Complete and verified | `progress_service.py`, `streak_service.py` | — |
| F4 quizzes, scoring, topic performance, adaptive | Complete and verified (short-answer ❌, extended only) | `quiz_generator.py`, `scoring_service.py` | Short-answer questions (deferred unless you want them) |
| F5 planner, reschedule, revision tasks | Complete and verified | `planner_service.py` | `.ics` export (good-to-have) |
| Auth: register, login, logout, JWT, Argon2id | Complete and verified | `auth.py`, `security.py` | Password reset: **Resend sender built** (approved free tier); staging stays `EMAIL_PROVIDER=none` until your Resend account, domain and Render variables exist (`docs/password-reset.md`) |
| Account export / deletion / privacy notice | Feature-complete; staging endpoints verified | `account.py`, `auth-views.js` | Privacy wording decisions; browser walkthrough |
| Tutor sharing | **Option B (invite codes) deployed to staging** (`653bfef`, migration `0011`). Learner side staging-verified; tutor side automated only. Documented in `docs/tutor-sharing.md` | `routes/sharing.py`, `access.py`, `sharing-actions.js`, `scripts/set_role.py` | Tutor-side staging check (needs an operator `set_role`) |
| **Shishpal companion** | **Feature-complete (local), not staging-verified.** Connected mode: real AI chat (Groq) with personal context, stored conversations, labelled offline helper, limits. Demo: rule-based tips, labelled, greetings fixed | `docs/shishpal.md`; backend `routes/chat.py`, `services/chat_*.py`; frontend `src/shishpal/chat.js` | Push to staging + real-Groq check (needs approval); browser walkthrough |
| Security S1/S2 | Resolved | Phase A | S3 enumeration decision; global AI budget (Phase 1 adds one for chat) |
| Backups / restore | Backup branch + count comparison done (2026-12-07); full restore rehearsal **prepared**, not run | `docs/restore-rehearsal.md`, `scripts/verify_restore.py`, `scripts/schema_drift.py` | You run steps 1–4 (Neon dashboard + URL); Claude runs step 5 |
| Rollback | Verified live on staging 2026-12-07 (`git revert`, 63 s / 47 s) | `deployment.md` | Security headers + test-course persistence re-check during next rehearsal |
| Production | Not created | `production-plan.md` | Phase 13, needs your approval and dashboards |

---

## Phase status

| Phase | Status | Next action |
|---|---|---|
| 0 Recovery + audit | ✅ Done | — |
| 1 Shishpal conversational AI | ✅ **Staging-verified** 2026-12-07 (headless Chrome on the deployed site; 6 of 10 approved Groq calls; 4 UI bugs found and fixed) | — (remaining 4 calls kept in reserve) |
| 2 Core learning features | ✅ Re-verified: backend 1137 / frontend 272 / live 94; every view opened in headless Chrome, no page errors | — |
| 3 YouTube + transcripts | ✅ Paste/upload with preview (text shown before generating), not persisted by design; encoding detection added | — |
| 4 Auth/accounts/security | ✅ Deployed: migration `0010` on Neon; staging answers reset requests with an honest 503 `password_reset_unavailable` (`EMAIL_PROVIDER=none`); deletion staging-verified 2026-12-07. **Resend sender built** (approved) | Your Resend account + verified domain + Render variables; then one real reset on staging |
| 5 Data integrity, export, backups | ◐ Export done; backup branch verified; restore rehearsal prepared (`docs/restore-rehearsal.md`) | Run the rehearsal (your Neon steps) |
| 6 Tutor sharing | ◐ Option B (invite codes) **deployed to staging** 2026-12-07 (`653bfef`, `0011`); learner side staging-verified; `docs/tutor-sharing.md` written; delete dialog warns when members lose data | Tutor-side staging check after an operator `set_role` |
| 7 UI/UX/a11y | ✅ axe-core WCAG 2.1 AA on 33 view×width runs: 0 violations (1 documented decorative exception); no overflow at 390 px | VoiceOver / physical phone check is manual (steps in the final report) |
| 8 Performance | ✅ Measured: sign-in DCL ~0.5 s; 3D chunk lazy; bundle sizes recorded | Cold start PF-1 accepted (paid always-on needs approval) |
| 9 QA | ✅ Sequential suites after each change; npm audit 0, pip-audit clean | — |
| 10 Blockers B1–B10 | ◐ B2 rollback done | B5, B8 need production / your approval |
| 11 Documentation | Ongoing | `docs/tutor-sharing.md`, `docs/restore-rehearsal.md`, Resend setup in `docs/password-reset.md`; **privacy policy draft for your review** (`docs/privacy-policy-draft.md`) |
| 12 Staging release | ◐ Phase 1, Phase 4 and tutor sharing released; `653bfef` CI green, Render + Pages serving it | Tutor-side check of invite codes |
| 13 Production prep | ⏳ | Needs your approval |
| 14 Final audit | ⏳ | — |

## Approvals needed from you (collected; work continues meanwhile)

1. **Real Groq test budget** for Shishpal verification (proposal: ≤ 50 chat calls on staging,
   roughly 0.01–0.05 USD at current gpt-oss-120b prices; please confirm).
2. **Push / deploy to staging** for each new release (the previous push approval covered Phase A
   only).
3. Password-reset email provider + sending domain; tutor-sharing option; privacy wording;
   S3 decision (all in `docs/phase-a-progress.md`).
4. Disposable Neon branch for the restore rehearsal (dashboard action, guided step by step).

## Completion run 2 (2026-12-07): Resend, docs, grammar, restore prep

Built and tested (not yet live where it needs your configuration):
- **Password-reset email through Resend** (`EMAIL_PROVIDER=resend`): one HTTPS call per email,
  retries only 429/5xx/network under one `Idempotency-Key` (no double send), no secrets or
  recipients in logs, `re_…` keys redacted, startup refuses an incomplete setup. 12 new tests,
  no network. Staging stays `none` until you configure Resend (`docs/password-reset.md`).
  Free plan checked 2026-12-07: 3,000/month, 100/day, 3 domains, 10 req/s.
- **"1 lessons" fixed** everywhere: 22 count + noun texts in 6 files now use `plural()`
  (`src/plural.js`); a test fails if the old pattern returns.
- **Deleting a shared course** now tells the tutor how many learners lose their progress, notes
  and quiz results in it (cascade); test added.
- **`docs/tutor-sharing.md`** (rules, codes, API, frontend, migration, deletion, tests).
- **Privacy policy draft** for your review (`docs/privacy-policy-draft.md`); live notice unchanged.
- **Cloudflare analytics stays off**: no beacon in the live HTML or bundle; the CSP would block it.
- **`scripts.schema_drift`** (read-only): lists tables the app doesn't define (e.g. Neon's
  `playing_with_neon`) with columns and counts only; test added.
- **Restore rehearsal prepared** (`docs/restore-rehearsal.md`): isolated branch from
  `backup-pre-0011-2026-12-07`, app run locally, staging untouched.

Tests: backend **1172** (ruff clean, `-W error`), frontend **369** incl. 94 live, 0 skipped;
`vite build` ✅.

## Staging release: tutor sharing with invite codes (2026-12-07, `653bfef`)

Order followed (migrate before deploy, as for `0009`/`0010`):
1. You made Neon branch `backup-pre-0011-2026-12-07`; `scripts.verify_restore` on staging and the
   backup: **identical** (`0010`).
2. You ran `alembic upgrade 0011` on staging → `0011 (head)`; row counts re-checked; shared courses
   without an invite code: **0**.
3. Pushed `653bfef` (fast-forward from `4aca667`, no force; no attribution trailer).
4. CI: Frontend ✅, Backend ✅ (lint, migrations upgrade → check → downgrade → upgrade and the
   full suite on PostgreSQL 16, Docker image, Compose stack).
5. Render `/api/health` → `{"status":"ok","ai":"groq","commit":"653bfef"}`; Cloudflare Pages
   serves a bundle containing the sharing calls (`sharing/new-code`, `courses/join`, `/membership`).

Pre-push tests (local, sequential): backend ruff clean, **pytest 1160 passed** (`-W error`);
frontend **366 passed, 0 skipped** (272 unit + 94 live against two local backends); `vite build` ✅.
Migration chain `0009 → 0010 → 0011 (head)`, single head; upgrade/check/downgrade/upgrade on
scratch SQLite ✅.

**Staging API smoke test** (throwaway accounts only, 1 real Groq call): **42/42**. Health/commit;
CORS (Pages allowed, other origin refused); register/login/wrong password/no token/tampered token;
profile update; course → module → lessons → complete → study session → progress summary;
learner cannot create or switch on a shared course (403); owner reads sharing status; unknown
code 404 `invite_not_found`; malformed code 422; join without login 401; owner can't "leave" 409;
non-member leave 404; another learner can't read the course; forgot-password 503
`password_reset_unavailable`; bogus reset token 400; export; chat list, **one real Groq reply**
(`source: ai`, gpt-oss-120b: "You've completed **1 lesson** so far – the 'Variables' lesson"),
history stored, isolation, delete; account deletion (wrong password 422 field error, right
password 204, then login 401). Groq calls for Shishpal verification: **7 of 10 approved used**.

**Headless Chrome on `https://learnpath-ai.pages.dev`** (fresh profile, throwaway learner): **15/15**.
Login → dashboard; "Join with a code" opens the dialog and shows the server's message for an
unknown code; course page renders; no share control for a learner; Shishpal page opens; progress
shows 1 completed; 390 px: no sideways scroll; forgot-password states reset is unavailable; no page
errors; the browser contacted only the Pages site and the API.

**Not verified on staging yet:** the tutor side (share → code → learner joins → reads → leaves,
new code invalidates the old one). Sign-ups are always learners; the tutor role needs
`python -m scripts.set_role <email> tutor` with the Neon URL (operator only). Covered by
`tests/integration/test_invite_codes.py` and the migration backfill test.

**Observations:**
- `docs/tutor-sharing.md` is referenced from 9 places but does not exist.
- Neon's SQL editor ran its default sample statements on staging (reported by you). If a
  `playing_with_neon` table exists, the app and `verify_restore` ignore it, but
  `alembic check` against staging would report it (no `include_object` filter in `env.py`).
  Not deleted: waits for your decision.
- Small text bug: "1 lessons behind you" / "1 lessons complete" (no singular) on the dashboard.

## Staging release of Phase 1 (2026-12-07)

Approved: push to `feature/backend`; at most 10 real Groq chat calls within the free tier.

Pre-push checks (done):
- clean working tree, branch `feature/backend`, 3 commits ahead of origin, none behind;
- outgoing diff scanned for keys and connection strings: none;
- production build scanned with CI's pattern: clean; no Groq key, endpoint or `groq` setting in
  `src/` or `dist/` (the key stays on the backend; the browser only calls `/api/chat/*`);
- migration `0009` is additive, with VARCHAR + CHECK enums (no Postgres enum types). CI applies
  upgrade → check → downgrade → upgrade on PostgreSQL 16.

**Deploy-order blocker:** Render does not run migrations. They are run by hand with the Neon URL
(`docs/deployment.md` Step 3), and staging is at `0008`. The new code needs `0009`: without it,
chat and `GET /api/me/export` (which now reads the chat tables) would fail. Code before `0009`
runs unchanged on a `0009` database. So the order is:
1. Neon branch backup;
2. `alembic upgrade head` (you, with the Neon URL);
3. push;
4. verify.

Browser tooling: no Playwright or Chrome MCP in the project. Google Chrome is installed, and
`playwright-core` (driver only, kept in a scratch folder outside the repo) drives it headless with
a fresh profile. Verified against `https://learnpath-ai.pages.dev`.

VS Code Problems:
- `Import "pytest" could not be resolved` (Pylance) is an **editor configuration** issue. The
  workspace is opened at the parent folder, so Pylance used an interpreter without the project's
  packages; `pytest` is installed in `backend/.venv`.
- Fixed with a workspace `.vscode/settings.json` outside the repo that points to
  `backend/.venv/bin/python`.
- `"frozen_clock" is not accessed` is a hint for a pytest fixture used for its side effect: not a
  defect.

## Phase 1 staging verification (2026-12-07)

Order followed:
1. You ran migration `0009` on Neon, after a backup branch.
2. Pushed `7282f16`.
3. CI: both workflows green; the backend job runs the migrations on PostgreSQL 16.
4. Render `/api/health` reported `commit 7282f16`, `ai groq`.
5. Cloudflare served the new bundle.

**Real browser.** Headless Chrome (fresh profile) on `https://learnpath-ai.pages.dev` with
throwaway accounts whose learning data was created without AI. Checked:
- the character (3D/PNG) is unchanged;
- dashboard card and full page;
- desktop and 390 px phone;
- typing indicator;
- send failure with "Try again" (intercepted 503);
- labelled offline reply with "Try AI again" (intercepted);
- history after reload;
- copy;
- Enter / Shift+Enter;
- new conversation;
- the browser contacts only the Pages site and the API: the Groq key and endpoint never reach it.

**Real Groq calls: 6 of 10 approved** (gpt-oss-120b, all `source: ai`, no fallbacks):

| # | Message | Result |
|---|---|---|
| 1 | "hey" | Natural greeting, offered help with the next JS lesson |
| 2 | "Can you explain JavaScript closures simply?" | Correct explanation, analogy, valid code block |
| 3 | "I still don't get it. Can you show me a tiny counter example?" | Used the conversation: smaller counter example, step by step |
| 4 | "What should I study next, based on my progress?" | Named the real next lesson "Operators & expressions", 28 min |
| 5 | "How many lessons have I finished…?" (card) | Reply not captured by the script (page reloaded first); stored server-side |
| 6 | Same question, new account: 3 done, 35 min today | "You've finished **3 lessons** … studied **35 minutes** today": exact |

**Bugs found by the browser checks and fixed** (`e06bfe2`, `c005ed0`):
- the conversation list never loaded (a `//` comment swallowed the call);
- a new learner with no courses had no way to reach the chat (sidebar entry added);
- a double focus ring, and a placeholder clipped on phones;
- sideways scrolling on phones with code replies;
- threads opened at the oldest message.

Rate limits, provider failures and budgets are covered by mocked tests only, as approved.

## Phase 4: password reset (2026-12-07, commit `0c6b18c`, not pushed)

Built with mock email delivery (`docs/password-reset.md`). Tests:
- backend 1137;
- frontend 271;
- live 94;
- the full flow in headless Chrome against a local API with the mock mail drop.

**Needs migration `0010` before it is pushed:** the token check reads
`users.password_changed_at`. Staging keeps `EMAIL_PROVIDER=none`, so the reset page will say
honestly that reset isn't available until a provider is approved.

## Phase 1 design (Shishpal)

See `docs/shishpal.md`. Commits: backend `3f7e95e`, frontend and docs in the following commit.
