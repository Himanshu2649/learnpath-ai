# Password reset (Phase 4)

Status: **feature-complete with mock email delivery.** Real email needs an approved provider and
a sending domain (decision pending, see `docs/phase-a-progress.md` Task 6). Until then,
production and staging run with `EMAIL_PROVIDER=none`, and the app says honestly that reset isn't
available.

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
- **Real provider (not built, needs approval):** implement `send()` (one HTTPS call, e.g.
  Resend) and select it in `get_email_sender`. The key goes only into the host's environment.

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
  drop, production refuses the mock.
- **Frontend:** `tests/password-reset.test.js` (service and views).
- **Browser:** the full flow in headless Chrome against a local API with the mock mail drop
  (2026-12-07).
