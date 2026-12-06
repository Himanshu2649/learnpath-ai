# LearnPath AI — master completion plan (source of truth)

Last updated: 2026-12-07 · branch `feature/backend` · staging runs `c246779` (code identical to
`b13c051`; docs-only commits don't redeploy Render).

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
| Auth: register, login, logout, JWT, Argon2id | Complete and verified | `auth.py`, `security.py` | Password reset ❌ (needs email decision) |
| Account export / deletion / privacy notice | Feature-complete; staging endpoints verified | `account.py`, `auth-views.js` | Privacy wording decisions; browser walkthrough |
| Tutor sharing | Partial: API only, global publish, operator-granted tutors | `courses.py`, `scripts/set_role.py` | **Product decision (Phase 6)** |
| **Shishpal companion** | **Feature-complete (local), not staging-verified.** Connected mode: real AI chat (Groq) with personal context, stored conversations, labelled offline helper, limits. Demo: rule-based tips, labelled, greetings fixed | `docs/shishpal.md`; backend `routes/chat.py`, `services/chat_*.py`; frontend `src/shishpal/chat.js` | Push to staging + real-Groq check (needs approval); browser walkthrough |
| Security S1/S2 | Resolved | Phase A | S3 enumeration decision; global AI budget (Phase 1 adds one for chat) |
| Backups / restore | Missing verified restore | `deployment.md` §6 | Phase 5 (needs a disposable Neon branch — your dashboard) |
| Rollback | Verified live on staging 2026-12-07 (`git revert`, 63 s / 47 s) | `deployment.md` | Security headers + test-course persistence re-check during next rehearsal |
| Production | Not created | `production-plan.md` | Phase 13, needs your approval and dashboards |

---

## Phase status

| Phase | Status | Next action |
|---|---|---|
| 0 Recovery + audit | ✅ Done | — |
| 1 Shishpal conversational AI | ✅ Feature-complete locally (backend 1124, frontend 267, live 65+29 passed; no real Groq calls) | Staging push + ≤ 50 real Groq calls, once approved |
| 2 Core learning features | ⏳ Re-verify after Phase 1 (audit found them complete) | Regression run + targeted fixes |
| 3 YouTube + transcripts | ◐ Paste/upload done | Preview, persistence, encoding tests |
| 4 Auth/accounts/security | ◐ Deletion/privacy done | Password reset with mocked email (activation needs approval) |
| 5 Data integrity, export, backups | ◐ Export done | Restore rehearsal on a disposable Neon branch (your action) |
| 6 Tutor sharing | ⏸ Waiting for decision | Option comparison delivered in `phase-a-progress.md` |
| 7 UI/UX/a11y | ◐ | Needs browser tooling for screenshots |
| 8 Performance | ⏳ | Re-measure memory after Shishpal |
| 9 QA | Ongoing | Sequential suites after each change |
| 10 Blockers B1–B10 | ◐ B2 rollback done | B5, B8 need production / your approval |
| 11 Documentation | Ongoing | `docs/shishpal.md` written; privacy notice + README updated for chat |
| 12 Staging release | ⏳ | **Push needs your approval** |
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

## Phase 1 design (Shishpal)

See `docs/shishpal.md`. Commits: backend `3f7e95e`, frontend and docs in the following commit.
