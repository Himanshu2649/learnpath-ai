# Phase A progress (production readiness)

Branch `feature/backend`. Started 2026-12-06 from the audit in `docs/FINAL_PROJECT_AUDIT.md`.
All Phase A commits are pushed to `feature/backend` and deployed to staging (2026-12-07). Nothing is
merged into `main`; production does not exist yet.

## Checklist

| # | Task | Status | Commit | Verification |
|---|---|---|---|---|
| 1 | Critical security: S1 self-assigned tutor role, S2 unthrottled sign-up | ✅ Done | `8354049` | Backend 1045 passed; 6 new tests (role refused with 422, sign-ups limited per IP before hashing, operator script) |
| 2 | Notes from your own transcript: paste, `.srt`, `.vtt` (B6 fallback) | ✅ Done | `bcc114d` | 7 parser unit tests, 4 route tests (no shared-cache write, 50-word minimum, edit confirmation), 4 frontend tests, 1 live test |
| 3 | Connected-mode export of real server data | ✅ Done | `b5c20c5` | `GET /api/me/export`; tests: contents, no password hash, no other learner's data, 401; live test |
| 4 | Account deletion + privacy notice | ✅ Done (wording to review) | `b5c20c5` | `DELETE /api/me` with password; cascade verified table by table; wrong-password limit (429); live test. `#/privacy` + `docs/privacy.md` |
| 5 | Accessibility: revision-note lists | ✅ Done | `0499f2d` | Real `<ul role="list"><li>`; escaping test kept |
| 6 | Password reset: investigate, propose a free email provider | 📝 Proposal below; **needs your decision** | — | — |
| 7 | Tutor sharing options and security implications | 📝 Options below; **needs your decision** | — | — |
| 8 | Dependency vulnerabilities | ✅ Done | `d49aeae` | `npm audit` 0 (was 1 critical, 4 moderate, all dev-only); CLI verified on a copy; backend pip-audit clean |
| 9 | Technical documentation + README | ✅ Done | `bf3abdb` | `docs/architecture.md`, `docs/data-model.md` (generated, drift test), `docs/algorithms.md`; README refreshed |
| 10 | Rehearse the `git revert` rollback on staging | ✅ Done | `ac936a7` → `c246779` | Revert live in 63 s, restore in 47 s, checked by `/api/health` commit, bundle hash and the endpoint (401 → 404 → 401); details in `docs/deployment.md` |

## Latest test results (local, sequential)

| Suite | Result |
|---|---|
| Backend `pytest` (SQLite) + Ruff | 1068 passed, lint clean |
| Frontend `npm test` | 256 passed, 0 failed (88 live tests skip without a server) |
| Live API, plain backend (port 8010) | 65 passed (api 6, auth 12, courses 11, import 12, planner 14, progress 10) |
| Live API, fake-AI backend (port 8012) | 24 passed (notes 10, quiz 8, journeys 6) |
| `vite build` | OK |
| `npm audit` / pip-audit | 0 / no known vulnerabilities |

Live tests ran against throwaway SQLite databases with `AI_PROVIDER=mock`: no Groq calls, no
YouTube, no staging or production data touched.

## Not verified yet (honest gaps)

- **No real-browser walkthrough** of the new screens (transcript dialog, Download / Delete in
  Settings, `#/privacy`). They're covered by unit and live API tests, not by clicking through.
  This needs the Playwright MCP scenarios (`tests/browser-smoke.js`) or a manual check on
  staging after the next push.
- **Screen reader (VoiceOver) and physical-phone checks** (audit items 15 / a11y) still need a
  person with the device.

## Blockers and decisions waiting for you

1. **Task 6, password reset:** choose an email provider and a sending domain (below).
2. **Task 7, tutor sharing:** choose a sharing model (below).
3. **Privacy notice wording** (`docs/privacy.md`, "Open decisions"): contact address,
   retention of backups and provider logs, confirm Cloudflare Web Analytics is off, legal
   review before public launch.
4. **S3, account enumeration:** sign-up answers `409 email_taken`, which tells a stranger an
   address has an account. Now rate-limited (10 per IP per hour), which makes bulk probing slow.
   Options: (a) accept it explicitly (common for small apps); (b) after email exists (Task 6),
   switch to "check your inbox" for every sign-up. Recommendation: (a) now, (b) with Task 6.
5. **Daily global AI budget:** the per-user AI limit doesn't cap total Groq spend. Proposal:
   `AI_DAILY_CALL_BUDGET` per process per UTC day (like `YOUTUBE_DAILY_UNIT_BUDGET`); over it,
   generation falls back to the labelled sample/rule output. Not built yet (changes behaviour
   for everyone; your call).
6. **B5, production client IP:** measure `TRUSTED_PROXY_HOPS` on the production service before
   launch; with the wrong value the login and sign-up limits are shared by every visitor.

---

## Task 6 — Password reset: findings and proposal

**Today:** there is no reset and no email at all. A learner who forgets their password can't
get back in, and nobody can help them (there is no operator tool for passwords either).

**What a safe reset needs** (about 1–1.5 days once a provider is chosen):
- `POST /api/auth/forgot-password {email}` → always the same `202` answer, whether or not the
  account exists (no enumeration); limited per IP and per email.
- A single-use token: 32 random bytes, only its SHA-256 stored (new table + migration
  `password_reset_tokens`), expires after 30 minutes, previous tokens revoked.
- The link points to the frontend, with the token in the **fragment**
  (`https://…/#/reset-password?token=…`), so it never reaches server logs or `Referer` headers.
- `POST /api/auth/reset-password {token, password}` → new Argon2id hash; **existing JWTs are
  invalidated** (add `password_changed_at` to users and reject tokens issued earlier).
- A notification email "your password was changed" afterwards.

**Free email providers** (from documentation as of mid-2026; **check each pricing page before
choosing**, these change):

| Provider | Free allowance | Notes |
|---|---|---|
| **Resend** | ~3,000 emails/month, 100/day | Simple HTTPS API, good docs; needs a verified domain |
| **Brevo** (ex-Sendinblue) | ~300 emails/day | HTTPS API and SMTP; adds Brevo branding on some plans |
| **Mailjet** | ~6,000/month, 200/day | HTTPS API and SMTP |
| Amazon SES | free only in limited cases, then ~0.10 USD / 1,000 | Cheapest at scale; AWS account and sandbox approval needed |

**Recommendation: Resend** (enough free volume for resets, simplest integration: one HTTPS
call, no new SDK dependency needed beyond `httpx`). Brevo is the fallback.

**What I need from you before building it:** (1) the provider; (2) **a domain you control** for
sending. `pages.dev` and `onrender.com` addresses can't be verified as senders, so reset emails
need SPF/DKIM records on your own domain (e.g. `mail.<your-domain>`); (3) you create the
provider account and put the API key into Render's environment yourself (I never handle it).
Until then, reset is not available.

## Task 7 — Tutor sharing: options and security implications

**Today:** an operator makes someone a tutor (`scripts.set_role`). A tutor can mark a course
`is_shared`, and then **every** user sees it in their course list, read-only, and tracks their
own notes, progress and quizzes in it. Deleting the tutor's account or the course deletes the
learners' work in it (cascade). There is no sharing screen in the frontend.

| | A. Keep "publish to everyone" | B. Invite link / class code | C. Share with named learners by email |
|---|---|---|---|
| What it is | Today's model, plus a Share toggle in the UI | Tutor creates a code/link; learners who open it join the course | Tutor types learners' emails |
| Who sees a course | All users | Only learners who joined | Only listed learners |
| Work needed | Small (UI toggle) | Medium: `course_members` table + migration, join/leave/revoke endpoints, list filter | Medium + email (Task 6) |
| Abuse risk | Any tutor's content is shown to everyone; needs moderation; tutor role must stay operator-only | Codes must be long random, revocable, optionally expiring; a leaked code exposes one course (read-only) | Reveals whether an email has an account unless the answer is generic; needs email |
| Learner data | Lost if the tutor deletes the course or account | Same, unless combined with "copy" | Same |
| Privacy | A tutor sees no learner data (true today for all options; any tutor analytics would be a new, consented feature) | Tutor could see who joined (member list): decide whether to show it | Tutor knows the learners' emails by definition |

**Recommendation: B (invite link / class code)** with the operator-granted tutor role kept. It
matches how classes actually share material, doesn't expose content to every user, and needs
no email. One extra decision either way: when a shared course disappears, should learners keep
their notes and progress? If yes, add "Copy to my courses" on joining (learner gets their own
copy; no cascade loss) instead of a live link.
