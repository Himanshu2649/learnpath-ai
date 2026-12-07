# Password reset (Phase 4)

Status: **feature-complete; real delivery through Resend is built** (`EMAIL_PROVIDER=resend`,
approved 2026-12-07, free tier). Staging keeps `EMAIL_PROVIDER=none`, and the app says honestly
that reset isn't available, until the Resend account, sending domain and Render variables below
are set up (manual steps, [Resend setup](#resend-setup-manual)).

## Flow

1. **Log in → "Forgot your password?"** (`#/forgot-password`). The learner enters an email, which
   calls `POST /api/auth/forgot-password`.
2. The answer is always the same `202` message, whether or not the account exists.
3. For an existing, active account the server:
   - creates `secrets.token_urlsafe(32)` (256 bits);
   - stores only its **SHA-256** in `password_reset_tokens`, with `expires_at` = now +
     `PASSWORD_RESET_TOKEN_MINUTES` (30);
   - marks earlier unused links as used, so one link is live at a time;
   - emails `<FRONTEND_URL>/#/reset-password?token=…`.
   The token sits in the URL **fragment**, which browsers never send to servers or in `Referer`.
4. **`#/reset-password`.** The page reads the token, then removes it from the address bar and
   history (`history.replaceState`). The learner types the new password twice, which calls
   `POST /api/auth/reset-password`.
5. The server checks the token: it must be known, unused, not expired, and belong to an active
   user. Otherwise one generic `400 invalid_reset_token`. On success it:
   - stores the new Argon2id hash;
   - sets `users.password_changed_at`;
   - marks the user's links used;
   - emails "your password was changed";
   - returns a new token, so this tab is signed in.
6. **Every other session is signed out.** Access tokens carry `pwv`, the millisecond stamp of
   the last password change. `get_current_user` refuses a token whose `pwv` doesn't match.
   Tokens issued before this feature have no `pwv` and count as 0, which matches users who never
   reset.

## Abuse controls

| Control | Default | Behaviour |
|---|---|---|
| `PASSWORD_RESET_MAX_PER_IP` | 5 / hour | `forgot-password` requests per client IP → `429` |
| ×4 of that | 20 / hour | `reset-password` attempts per client IP → `429` |
| `PASSWORD_RESET_MAX_PER_EMAIL` | 3 / hour | emails per address; over it the answer stays `202` but nothing is sent (no enumeration, no mail-bombing) |

Unknown and known emails get identical answers. The only difference is a little database work
for known accounts, which is sent after the response, as a background task.

## Email delivery

`app/services/email.py`:
- **`EMAIL_PROVIDER=none`** (default): `forgot-password` answers
  `503 password_reset_unavailable` for every email, and the page says reset isn't available yet.
- **`EMAIL_PROVIDER=console`** is the **mock**, for development and tests: messages go to an
  in-memory outbox (tests read it).
  - In development they're also logged, with tokens redacted by the log filter.
  - With `MOCK_EMAIL_DIR`, each message is also written as a `.txt` file (a local mail drop), so a
    developer can open the link.
  - Refused at startup when `ENVIRONMENT=production`.
- **`EMAIL_PROVIDER=resend`**: real delivery, `POST https://api.resend.com/emails`, plain text.
  - Retries only `429` and `5xx` (and network errors) after 1, 2 and 4 s, all under **one
    `Idempotency-Key`**, so a retry can never deliver a second email. Other `4xx` (bad key,
    unverified domain) are not retried.
  - A failure is logged as `email NOT sent provider=resend … HTTP 403 validation_error` and never
    raised: sending runs after the response, and the answer stays the same `202`.
  - Logs never contain the key (`re_…` is redacted), the recipient, the body or Resend's
    error message (which could echo them): only status and error name.
  - Startup refuses `resend` without `RESEND_API_KEY`, with a `localhost` `EMAIL_FROM`, or with
    a non-https `FRONTEND_URL`. The startup log line shows
    `email provider=resend (the Resend key is present)`: presence only.

## Resend setup (manual)

Free plan (checked 2026-12-07 on resend.com): **3,000 emails / month, 100 / day** (UTC day),
up to 3 verified domains, 10 requests / second. No card needed. Reset traffic is far below this;
the app's own limit is 3 reset emails per address per hour.

1. **Account.** Sign up at resend.com (Free plan). Turn on two-factor authentication.
2. **Sending domain (needs a domain whose DNS you control).** `pages.dev` and `onrender.com`
   can't be verified: they belong to Cloudflare and Render. Use a domain you already own, ideally
   a subdomain such as `mail.<your-domain>`. Buying one is a cost: not done without your approval.
   - Resend → **Domains → Add domain** → `mail.<your-domain>`; region closest to your users.
   - Add the DNS records Resend shows (an **MX** and an **SPF TXT** on `send.mail.<your-domain>`,
     and the **DKIM TXT** `resend._domainkey.mail.<your-domain>`) at your DNS host, exactly as
     shown. Optional but recommended: a DMARC TXT `_dmarc.<your-domain>` = `v=DMARC1; p=none;`.
   - Click **Verify**; wait until the domain shows *Verified*.
   - *Testing only, without a domain:* `EMAIL_FROM=LearnPath AI <onboarding@resend.dev>` works,
     but Resend then delivers **only to your own Resend account address**. Fine for one staging
     check; not for learners.
3. **API key.** Resend → **API Keys → Create** → name `learnpath-staging`, permission
   **Sending access**, domain: the one above. Copy it once into your password manager.
   Never into the repository, chat, or a frontend variable.
4. **Render** (service `learnpath-api-staging` → Environment), then *Save, rebuild and deploy*:

   | Variable | Value |
   |---|---|
   | `EMAIL_PROVIDER` | `resend` |
   | `RESEND_API_KEY` | the key (secret) |
   | `EMAIL_FROM` | `LearnPath AI <no-reply@mail.<your-domain>>` |
   | `FRONTEND_URL` | `https://learnpath-ai.pages.dev` |

5. **Check.** Render → Logs: the startup line ends `email provider=resend (the Resend key is
   present)`. Then on the site: *Forgot your password?* with your own account → the email
   arrives → the link opens the reset page → the new password works and other sessions are
   signed out. Resend → **Emails** shows the delivery. A wrong setup shows in Render's log as
   `email NOT sent … HTTP 403 validation_error`.
6. **Rollback:** set `EMAIL_PROVIDER=none` (reset becomes "unavailable" again).

Cloudflare Pages needs no change: the browser never talks to Resend.

## Data

- `password_reset_tokens` (migration `0010`): `user_id` (cascade), `token_hash` (unique),
  `expires_at`, `used_at`.
- `users.password_changed_at` (nullable).
- The migration is additive, so code before `0010` runs on a `0010` database.
- Tokens are deleted with the account. They're not part of the data export: they're
  credentials, and useless once used or expired.

## Tests

- **Backend:** `tests/integration/test_password_reset.py` (11): flow, enumeration, hashing,
  replacement, expiry, single use, limits, sessions signed out, cascade, no link in logs, mail
  drop, production refuses the mock. `tests/unit/test_email_resend.py`: the exact Resend request,
  retries under one idempotency key, no retry on 4xx, nothing secret in logs, startup checks,
  key redaction (no network: `httpx.MockTransport`).
- **Frontend:** `tests/password-reset.test.js` (service and views).
- **Browser:** the full flow in headless Chrome against a local API with the mock mail drop
  (2026-12-07).
