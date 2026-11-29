# LearnPath AI API contracts

PRD PST_PD_168 v0.3, §15 ("document request and response schemas, validation rules, error formats,
and authentication requirements in docs/api-contracts.md"). This file grows phase by phase;
the live, always-current version is the Swagger UI at `http://localhost:8000/docs`.

| Phase | Endpoints documented |
|---|---|
| 1 | Conventions, errors, auth (`/api/auth/register`, `/api/auth/login`), `/api/health` |
| 2–6 | *(added as each phase is built)* |

---

## Conventions

- **Base URL:** `http://localhost:8000` in development. All endpoints start with `/api`.
- **Format:** JSON request and response bodies (`Content-Type: application/json`).
- **IDs:** UUID strings, e.g. `"3f9c1c2e-6a8e-4a43-9a51-2b0f0d6f8e11"`.
- **Dates:** `YYYY-MM-DD` for calendar days (the learner's local date); ISO 8601 with time zone
  for timestamps, e.g. `"2026-11-29T10:15:00Z"`.
- **Unknown fields are rejected** on write endpoints (`extra="forbid"`), so a typo such as
  `"passwrd"` is an error instead of being silently ignored.

## Authentication

Protected endpoints need an access token from `/api/auth/register` or `/api/auth/login`:

```
Authorization: Bearer <access_token>
```

- Tokens are JWTs signed with HS256 and expire after `ACCESS_TOKEN_EXPIRE_MINUTES` (default 60).
- The server re-reads the user on every request, so deactivating a user or changing their role
  takes effect immediately.
- **Roles (RBAC):** `learner` (default) and `tutor`. Each endpoint lists who may call it.
  Ownership is always checked on the server; frontend state is never treated as proof.

## Error format

Every error response, whatever the status code, has the same shape:

```json
{ "error": { "code": "not_found", "message": "Course not found", "details": null } }
```

| Status | `code` | When |
|---|---|---|
| 400 | `bad_request` | Request is well-formed but not allowed in the current state |
| 401 | `unauthorized` | Missing, malformed, or expired token; wrong login credentials |
| 403 | `forbidden` | Logged in, but the role or ownership check failed |
| 404 | `not_found` | The resource doesn't exist *or* belongs to someone else (no existence leak) |
| 409 | `conflict`, `email_taken` | Duplicate resource, or double submission |
| 422 | `validation_error` | Body or query failed validation; `details` lists each problem |
| 429 | `rate_limited` | Too many costly AI/transcript requests |
| 500 | `internal_error` | Unexpected server error (details are logged, never returned) |
| 502 | `generation_failed` | AI or transcript service failed; use manual editing instead |

`validation_error` details are a list of `{loc, msg, type}`. Submitted values are **not** echoed
back, so a rejected password never appears in a response.

```json
{
  "error": {
    "code": "validation_error",
    "message": "Invalid request",
    "details": [
      { "loc": ["body", "password"], "msg": "String should have at least 8 characters",
        "type": "string_too_short" }
    ]
  }
}
```

---

## Meta

### `GET /api/health`
Public. Returns `200 {"status": "ok"}`.

---

## Auth

### `POST /api/auth/register`
Public. Creates a user **and** their learner profile (PRD defaults: level `beginner`,
daily goal 30 min, Mon–Fri 60 min availability), then returns a token so the user is logged in.

**Request**

| Field | Type | Rules |
|---|---|---|
| `name` | string | 1–120 chars, trimmed |
| `email` | string | Valid email; stored lowercase; unique |
| `password` | string | 8–128 chars; stored only as an Argon2id hash |
| `role` | `"learner"` \| `"tutor"` | Optional, default `"learner"` |
| `timezone` | string | Optional IANA zone, default `"UTC"` (used for streaks, FR-3.5) |

```json
{ "name": "Asha", "email": "asha@example.com", "password": "correct-horse-battery",
  "role": "learner", "timezone": "Asia/Kolkata" }
```

**Response `201`:** `TokenResponse`

```json
{
  "access_token": "eyJhbGciOiJIUzI1NiIs...",
  "token_type": "bearer",
  "expires_in": 3600,
  "user": { "id": "3f9c...", "name": "Asha", "email": "asha@example.com",
            "role": "learner", "timezone": "Asia/Kolkata" }
}
```

**Errors:** `409 email_taken` (case-insensitive), `422 validation_error`.

### `POST /api/auth/login`
Public.

**Request**

| Field | Type | Rules |
|---|---|---|
| `email` | string | Valid email (case-insensitive) |
| `password` | string | 1–128 chars |

**Response `200`:** `TokenResponse` (same shape as register).

**Errors:** `401 unauthorized` with message `"Incorrect email or password"`. The response and
timing are the same whether the email is unknown or the password is wrong, so the endpoint
can't be used to find out which emails have accounts.
