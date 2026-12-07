# LearnPath AI API contracts

PRD PST_PD_168 v0.3, §15 ("document request and response schemas, validation rules, error formats,
and authentication requirements in docs/api-contracts.md"). This file grows phase by phase;
the live, always-current version is the Swagger UI at `http://localhost:8000/docs`.

| Phase | Endpoints documented |
|---|---|
| 1 | Conventions, errors, auth (`/api/auth/register`, `/api/auth/login`), `/api/health` |
| 2 | Profile, courses, modules, lessons (incl. access rules) |
| 3 | Study sessions, progress summary & activity (F3); quizzes, attempts, topic performance (F4) |
| 4 | Learning paths (F1 generate/regenerate), study planner (F5); lesson `suggested_skip` |
| 5 | AI generation (Groq / mock), notes (F2), quiz generation + recommendations (F4), AI path outlines (F1) |
| 6 | Playlist import, background tasks, `use_ai` auto mode, Swagger tags and error responses |
| 7 | Course `completion_percent`/`status` + `?status=`, module `total_minutes`, course `plan_id`; topic practice uses generated questions too |
| 8 | No endpoint changes. Deployment, Docker and environment variables are documented in the README |

---

## Conventions

- **Swagger groups** endpoints by feature tag: Auth, Courses, F1-Paths, F2-Notes, F3-Progress,
  F4-Quizzes, F5-Planner (plus Meta). Every endpoint shows its summary, description, success
  model and the error responses it can return, all in the error format below.

- **Base URL:** `http://localhost:8000` in development (`uv run uvicorn …` or `docker compose up`). All endpoints start with `/api`. Browsers may call it only from origins listed in `CORS_ORIGINS`.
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
- **Roles (RBAC):** `learner` (every sign-up) and `tutor`. A caller can never choose a role:
  an operator grants `tutor` with `uv run python -m scripts.set_role <email> tutor` (audit S1).
  Each endpoint lists who may call it.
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
| 409 | `conflict`, `email_taken`, `prerequisite_order`, `prerequisites_incomplete`, `lesson_skipped`, `unanswered_questions`, `already_submitted`, `confirmation_required`, `locked`, `plan_not_possible`, `revision_exists`, `source_lesson_incomplete`, `no_transcript`, `nothing_to_undo`, `import_in_progress` | Duplicate resource, double submission, or a state rule (see each endpoint) |
| 422 | `validation_error` | Body or query failed validation; `details` lists each problem |
| 429 | `rate_limited` | Too many generation requests (`details.retry_after_seconds`) |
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
| `timezone` | string | Optional IANA zone, default `"UTC"` (used for streaks, FR-3.5) |

```json
{ "name": "Asha", "email": "asha@example.com", "password": "correct-horse-battery",
  "timezone": "Asia/Kolkata" }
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

Every account is created as a `learner`; sending `role` (or any unknown field) is a
`422 validation_error`.

**Rate limit:** `REGISTER_MAX_PER_IP` attempts (default 10) per client IP per
`REGISTER_WINDOW_SECONDS` (default 3600); every attempt counts, successful or not. Over the
limit: `429 rate_limited` with `Retry-After`, checked before any password hashing.

**Errors:** `409 email_taken` (case-insensitive), `422 validation_error`, `429 rate_limited`.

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

**Failed-login limits (Phase 10B).** Only failed attempts count, in a sliding window of
`LOGIN_WINDOW_SECONDS` (900):

| Key | Default limit | Stops |
|---|---|---|
| client IP + lower-cased email | `LOGIN_MAX_FAILURES_PER_ACCOUNT_IP` = 5 | guessing one account's password |
| client IP | `LOGIN_MAX_FAILURES_PER_IP` = 20 | one machine trying many accounts |

Over a limit → **`429 rate_limited`** "Too many login attempts. Please wait and try again.",
`details.retry_after_seconds` and a `Retry-After` header; no password check is done. A success
clears that IP + email counter. There's deliberately **no account-wide limit** (it would let
anyone lock any user out), and unknown emails count exactly like wrong passwords, so a 429
reveals nothing about which accounts exist. The client IP is the connection's address;
`X-Forwarded-For` is honoured only from proxies in `FORWARDED_ALLOW_IPS` (the image trusts only
127.0.0.1). Counters are in memory: one worker, reset on restart (see README).

---

## Access rules for courses, modules and lessons

Enforced on the server for every endpoint below (`app/api/access.py`):

| Caller | Read | Edit content (course, modules, lessons) | Change own lesson `status` |
|---|---|---|---|
| Course owner (learner or tutor) | ✅ | ✅ | ✅ |
| A **member** (joined with the invite code) while the tutor shares it (`is_shared: true`) | ✅ (`access: "shared"`) | `403 forbidden` | ✅ (own progress only) |
| Anyone else | `404 not_found` | `404 not_found` | `404 not_found` |

- Only users with role `tutor` can set `is_shared: true` (`403` otherwise). Turning it on gives
  the course an invite code; turning it off removes the code and hides the course from members
  (memberships are kept, so turning it on again restores access with a **new** code).
- Tutor sharing works with invite codes (Option B): see [Sharing](#sharing-invite-codes) and
  `docs/tutor-sharing.md`.
- Unrelated courses return `404`, not `403`, so their IDs can't be confirmed to exist.
- Lesson progress (`status`, `completed_at`, `suggested_skip`) is **per learner**: two learners in
  a shared course each see their own.

## Locking (FR-1.8)

Items with `locked: true` are kept when the path is regenerated (Phase 4).

- Manually created modules and lessons start **locked** (they are user content).
- Editing a module `title`, or any lesson content field, **locks** it automatically.
- Reordering or moving does **not** lock.
- Sending `locked` explicitly always wins, e.g. `{"title": "New", "locked": false}`.

---

## Profile

### `POST /api/auth/forgot-password` (Phase 4)
Public. **Body:** `{ "email": "…" }`. Design: `docs/password-reset.md`.

**Response `202`:** `{ "message": "If an account exists for that email, we've sent a link…" }`,
identical for known and unknown emails. For a known, active account a single-use link
`<FRONTEND_URL>/#/reset-password?token=…` is emailed (valid `PASSWORD_RESET_TOKEN_MINUTES`, 30).
A new link replaces the previous one.

**Errors:**
- `503 password_reset_unavailable` when no email provider is set up (`EMAIL_PROVIDER=none`, the
  default; same answer for every email);
- `422`;
- `429 rate_limited` after `PASSWORD_RESET_MAX_PER_IP` requests per window.

Over `PASSWORD_RESET_MAX_PER_EMAIL` per address the answer stays `202`, but no email is sent.

### `POST /api/auth/reset-password` (Phase 4)
Public. **Body:** `{ "token": "…", "password": "8–128 chars" }`.

**Response `200`:** `TokenResponse`. The new password is set, every earlier access token stops
working (tokens carry a password version, `pwv`), and this browser is signed in. A "password
changed" email follows.

**Errors:**
- `400 invalid_reset_token` (unknown, used, replaced or expired; one message for all);
- `422`;
- `429 rate_limited`.

### `GET /api/me/profile`
**Auth:** any logged-in user (always their own profile; there is no ID in the URL).

**Response `200`:** `ProfileOut`

```json
{
  "goal": "Build interactive websites",
  "level": "beginner",
  "known_topics": ["HTML"],
  "weekly_minutes": 300,
  "availability": { "mon": 60, "tue": 60, "wed": 60, "thu": 60, "fri": 60, "sat": 0, "sun": 0 },
  "target_date": null,
  "daily_goal_minutes": 30,
  "show_practice_tasks": true,
  "timezone": "UTC",
  "updated_at": "2026-11-29T10:15:00Z"
}
```

### `PUT /api/me/profile`
**Auth:** any logged-in user. **Replaces the whole profile** (FR-1.1 goal form, FR-3.4 daily
goal, FR-2.5 practice-task preference). Send every field; only `timezone` is optional.

| Field | Type | Rules |
|---|---|---|
| `goal` | string | ≤ 500 chars |
| `level` | `beginner` \| `intermediate` \| `advanced` | |
| `known_topics` | string[] | ≤ 50; each 1–120 chars; case-insensitive duplicates removed |
| `weekly_minutes` | int | 0–10080 |
| `availability` | object | All seven keys `mon`…`sun` required, each 0–1440 |
| `target_date` | date \| null | A **new** date can't be before today in the learner's time zone (`type: "date_in_past"`); an unchanged stored date is accepted |
| `daily_goal_minutes` | int | 10–240 (PRD F3) |
| `show_practice_tasks` | bool | |
| `timezone` | string | Optional IANA zone; used for "today", streaks, active days |
| `name` | string | Optional (Phase 9): your display name, 1–120 chars after trimming; blank → `422`. Omit to keep it |

**Response `200`:** `ProfileOut` (now includes `name`). **Errors:** `401`, `422`.

### `POST /api/me/import-local-data` (Phase 9)
**Auth:** any logged-in user. **Optional and one-time:** moves the frontend's browser data (the
JSON its "Export data" button downloads, i.e. the `learnpath:atlas:v3` localStorage value) into
your account.

| Field | Type | Rules |
|---|---|---|
| `data` | object | The export, unchanged. Checked like the frontend's `validateState()` (version 3, settings, lists…) → else `422 invalid_export` with one detail per problem (`loc: ["body","data","settings","dailyGoal"]`). ≤ 5 MB, ≤ 50 courses, ≤ 300 lessons per course, ≤ 5000 sessions/history items, ≤ 2000 attempts |
| `dry_run` | bool | `true`: validate and count only. Nothing is saved and the import stays available |
| `import_settings` | bool | Default `true` (unchanged behaviour). **Phase 10H:** `false` keeps this account's profile settings (name, daily goal, availability, level, weekly hours, goal, known topics) and imports only the learning data; the response's `settings_updated` says which happened |

Imported: profile settings (name, daily goal, availability — JavaScript day `"0"` = Sunday —,
level, weekly hours, goal, known topics), courses with their colour, modules, lessons (status,
completion date, locks, durations, topics, prerequisites within the course, notes), study
sessions (each with its history event), lesson / quiz / plan history, and quiz attempts (each
becomes a quiz with its own questions and is **re-scored by the backend**, so topic performance
works). Browser IDs only link records inside the export; everything gets new server IDs, owned by
you, never shared. Unsafe links (`javascript:` …) and unknown values are dropped or defaulted.
**Not imported (reported in `skipped`):** plan tasks, revisions and planner settings (build a new
plan), a running timer, unfinished quiz/goal drafts, course goals, the sample transcripts;
sessions in the future or under 1 minute; attempts whose questions can't be read.

**Existing account data is never changed or removed:** imported courses, sessions, notes, history and attempts are *added* with new IDs; only the profile settings can be replaced, and only with `import_settings: true`.

**Frontend (Phase 10H):** `src/local-data.js` reads the browser copy (or a chosen export file) as untrusted data; `src/import-actions.js` sends `dry_run: true` for the preview, then the import after an explicit confirmation with `import_settings` from an unticked-by-default box.

**All or nothing:** one database transaction; any failure saves nothing and the import can be
retried. **Response `200`:**
```json
{ "dry_run": false,
  "imported": { "courses": 3, "modules": 12, "lessons": 29, "notes": 29, "sessions": 4,
                "history_events": 7, "quiz_attempts": 2 },
  "skipped": [{ "what": "plan", "count": 22, "reason": "study plan tasks: build a new plan with POST /api/study-plans" }],
  "course_ids": ["…", "…", "…"], "settings_updated": true }
```
**Errors:** `401`, `409 already_imported` (a database unique index enforces once per learner,
even for simultaneous requests), `422`.

---

## Your account's data (Phase A)

### `GET /api/me/export`
**Auth:** any logged-in user; always the user in the token (no ID in the URL).

Everything stored for your account as one JSON document, sent as a download
(`Content-Disposition: attachment; filename="learnpath-export-YYYY-MM-DD.json"`,
`Cache-Control: no-store`):

| Key | Contents |
|---|---|
| `format`, `version`, `exported_at` | `"learnpath-account-export"`, `1`, UTC time |
| `account` | `id`, `name`, `email`, `role`, `timezone`, `created_at`, `updated_at` (**never** the password hash) |
| `profile` | Your learner profile (or `null`) |
| `courses`, `modules`, `lessons`, `topics`, `lesson_topics`, `learning_path`, `playlists` | Courses **you own** and everything in them |
| `quizzes`, `quiz_questions` | Quizzes you generated (any course you can read) |
| `quiz_attempts`, `quiz_answers` | Your attempts |
| `notes`, `progress`, `study_plans`, `study_plan_courses`, `plan_tasks`, `study_sessions`, `activity` | Yours only |
| `background_tasks` | `id`, `kind`, `state`, timestamps (no internal results or errors) |
| `chat_conversations`, `chat_messages` | Your Shishpal conversations and their messages |
| `course_memberships` | Shared courses you joined with an invite code (course ID and date only; the course is the tutor's) |

Other learners' data never appears, not even their notes or progress in a course you shared.

**Errors:** `401`.

### `DELETE /api/me`
**Auth:** any logged-in user. **Body:** `{ "password": "<your current password>" }` (1–128
chars; unknown fields → `422`).

Deletes the account and everything that belongs to it in one transaction (every user table
references `users.id` with `ON DELETE CASCADE`). If you owned shared courses, other learners'
notes, progress and attempts in those courses are deleted with them. The shared transcript
cache (no personal data) is kept. Existing tokens stop working at once (`401`); the email can
sign up again as a new account.

**Response `204`** (no body).

**Errors:** `401`; `422` with `loc: ["body","password"]`, `type: "wrong_password"`;
`429 rate_limited` with `Retry-After`: wrong passwords count towards the same per-IP+account
and per-IP limits as failed logins (`LOGIN_MAX_FAILURES_*`), checked before any password work.

## Shishpal chat (Phase 1)

Shishpal is the AI learning companion. Every route acts only on **your** conversations; another
user's conversation answers `404`. Design, prompt, limits and privacy: `docs/shishpal.md`.

`ChatMessageOut`: `{id, role: "user"|"assistant", content, source: "ai"|"fallback"|null,
model, fallback_reason, created_at}`. `source: "fallback"` means the **offline helper**
(rule-based, not AI) answered; `fallback_reason` says why: `ai_not_configured`, `daily_limit`,
`busy`, `timeout`, `rate_limited`, `auth_failed`, `unreachable`, `empty`, `truncated`,
`context_too_long`, `upstream_<status>`. `ConversationOut`: `{id, title, created_at,
updated_at}`.

### `POST /api/chat/messages`
**Auth:** any user. **Body:** `{ "content": "…", "conversation_id"?: uuid, "lesson_id"?: uuid }`
(unknown fields → `422`). Omit `conversation_id` to start a new conversation (titled from the
first message; beyond `CHAT_MAX_CONVERSATIONS` the least recently used one is deleted).
`lesson_id` is the lesson you have open: used as context only if you can read it, otherwise
ignored.

The server sends the model: the system prompt, a JSON summary of **your own** learning data
(courses, progress, next lessons, weak topics, streak, today's minutes, upcoming plan, the open
lesson and your notes summary for it; never name, email or IDs), the last
`CHAT_HISTORY_MESSAGES` turns (offline-helper replies are not sent), and your message.

**Response `201`:** `{conversation: ConversationOut, message: ChatMessageOut, reply:
ChatMessageOut}`. AI problems never fail the request: the offline helper answers instead.

**Errors:** `401`; `404 conversation_not_found`; `409 reply_in_progress` (one reply at a time
per user); `422` (empty, or longer than `CHAT_MAX_INPUT_CHARS`, at `loc ["body","content"]`);
`429 rate_limited` (`CHAT_RATE_LIMIT_PER_MINUTE`, with `Retry-After`).

### `POST /api/chat/conversations/{conversation_id}/retry`
**Body:** `{ "lesson_id"?: uuid }`. Replaces the last reply with a new attempt, only when it was an
offline-helper reply. **Response `200`:** like `POST /api/chat/messages`. **Errors:** `401`,
`404`, `409 nothing_to_retry` / `reply_in_progress`, `429`.

### `GET /api/chat/conversations`
Your conversations, most recently used first: `ConversationOut[]`.

### `GET /api/chat/conversations/{conversation_id}`
`ConversationOut` + `messages: ChatMessageOut[]` (oldest first). **Errors:** `401`, `404`.

### `DELETE /api/chat/conversations/{conversation_id}`
Delete one of your conversations. **Response `204`.** **Errors:** `401`, `404`.

### `DELETE /api/chat/conversations`
Delete all of your conversations. **Response `204`.** **Errors:** `401`.

## Courses

### `GET /api/courses`
**Auth:** logged in. Lists courses **you own** plus courses **tutors have shared**, newest
change first.

| Query | Type | Meaning |
|---|---|---|
| `q` | string ≤ 100 | Case-insensitive search in title and description (`%`, `_` are literal) |
| `level` | level | Exact level |
| `subject` | string ≤ 120 | Exact subject, case-insensitive |
| `status` | `not-started` \| `in-progress` \| `completed` | **Your** derived status (Phase 7) |

**Response `200`:** `CourseSummary[]`

```json
[{
  "id": "…", "owner_id": "…", "title": "JavaScript Foundations", "subject": "Web development",
  "description": "Learn JS from scratch", "level": "beginner",
  "prerequisites": ["Basic HTML"], "is_shared": false, "access": "owner",
  "module_count": 4, "lesson_count": 12,
  "completion_percent": 25, "status": "in-progress",
  "created_at": "2026-11-29T10:15:00Z", "updated_at": "2026-11-29T10:20:00Z"
}]
```
`completion_percent` and `status` are **yours** (US-01): completed ÷ (total − skipped), and the
derived course status (PRD §11). A tutor and each learner see their own values.

### `POST /api/courses`
**Auth:** logged in (learner or tutor).

| Field | Type | Rules |
|---|---|---|
| `title` | string | Required, 1–200 |
| `subject` | string | ≤ 120, default `""` |
| `description` | string | ≤ 5000, default `""` |
| `level` | level | Default `beginner` (sets the paceFactor for durations) |
| `prerequisites` | string[] | Course-level prerequisites (FR-1.4), ≤ 20, deduplicated |
| `is_shared` | bool | Default `false`; `true` requires role `tutor` |
| `color` | `sage` \| `lavender` \| `peach` \| null | Phase 9 card colour. Omitted → the frontend's rule: palette[number of your courses % 3]. Anything else → `422` (it becomes a CSS class). Also accepted by `PATCH` |

**Response `201`:** `CourseDetail` (a `CourseSummary` plus `modules: []`). `CourseSummary` now
includes `color`; `CourseDetail` adds `plan_needs_recalculation` (FR-5.6, see the planner).

**Path source (Phase 10C, migration 0007).** `CourseSummary` also has `path_source`:
`ai` (AI-designed outline), `template` (rule-based sample template), `playlist` (imported videos
split in order), `playlist_ai` (imported videos grouped by AI), or `null` (no path yet, or built
before this was recorded: never guessed). `path_fallback_reason` says why AI wasn't used when it
was wanted (`schema_mismatch`, `rule_violation`, `timeout`, `rate_limited`, `ai_not_configured`, …);
`null` when AI was used or not requested. Set by `generate-path` and by imports; module/lesson
regeneration keeps it.

**Latest import (Phase 10C).** `GET /api/courses/{id}` adds `latest_import`: your most recent
playlist/video import of the course, so a refreshed page can resume its progress:
`{task_id, kind: "playlist"|"videos", state: "queued"|"running"|"succeeded"|"failed", error,
error_code, links, started_at, finished_at}` (`null` if none). A job still running after
`TASK_STALE_MINUTES` is reported `failed` / `"Interrupted"`. Only imports **you** started are
shown (a tutor's import of a shared course isn't visible to learners).
**Errors:** `403` (non-tutor sharing), `422`.

### `GET /api/courses/{course_id}`
**Auth:** owner or shared. **Response `200`:** `CourseDetail`, with modules in order and each
module's lessons in order, showing **your** lesson status:

```json
{
  "...CourseSummary fields": "…",
  "plan_id": null,
  "modules": [{
    "id": "…", "title": "The foundations", "position": 0, "locked": false,
    "total_minutes": 70.5,
    "lessons": [{
      "id": "…", "course_id": "…", "module_id": "…", "title": "Variables & data types",
      "video_url": "https://www.youtube.com/watch?v=…", "video_minutes": 12,
      "duration_minutes": 23.0, "duration_unknown": false, "has_practice": true,
      "objectives": ["Explain variables"], "description": "",
      "topics": ["Variables"], "prerequisite_ids": ["…"],
      "position": 1, "path_position": 1, "locked": false, "sample": false,
      "status": "completed", "suggested_skip": false,
      "completed_at": "2026-11-29T10:15:00Z"
    }]
  }]
}
```

- `plan_id`: your study plan for this course (`null` if none), so a reloaded client can open it.
- `total_minutes` (US-14): estimated minutes of the module's lessons you haven't skipped.
- `position` is the lesson's place in its module; `path_position` is its place in the whole
  course (module order, then lesson order). Both are renumbered `0, 1, 2, …` after every change.
- `duration_minutes` = `videoMinutes × paceFactor + practiceMinutes` (FR-1.3); paceFactor 1.5 /
  1.25 / 1.1 for beginner / intermediate / advanced; +5 when `has_practice`; unknown length → 10
  video minutes with `duration_unknown: true`. Rounded to 2 decimals.

**Errors:** `404`.

### `PATCH /api/courses/{course_id}`
**Auth:** owner. Send only the fields to change (same rules as `POST`; `null` is not allowed).
Changing `level` recalculates every lesson's `duration_minutes`.

**Response `200`:** `CourseDetail`. **Errors:** `403` (shared course, or non-tutor sharing),
`404`, `422`.

### `DELETE /api/courses/{course_id}`
**Auth:** owner. Deletes the course and its modules, lessons, topics, notes, quizzes, attempts
and plans. Study sessions are kept (their `course_id` becomes `null`) so study-time history
and streaks don't change.

**Response `204`** (no body). **Errors:** `403`, `404`.

---

## Sharing (invite codes)

Option B tutor sharing (`docs/tutor-sharing.md`). Codes are 12 characters from
`ABCDEFGHJKMNPQRSTVWXYZ23456789`, shown as `XXXX-XXXX-XXXX`; typed codes ignore case, spaces
and dashes.

### `GET /api/courses/{course_id}/sharing`
**Auth:** owner (members get `403`, others `404`).

**Response `200`:** `{"is_shared": true, "invite_code": "ABCD-EFGH-JKMN", "member_count": 3}`.
`invite_code` is `null` while sharing is off. Members are counted, never named.
**Errors:** `403`, `404`.

### `POST /api/courses/{course_id}/sharing/new-code`
**Auth:** owner. Replaces the code: the old one stops working at once; members keep access.

**Response `200`:** the same shape as `GET …/sharing`. **Errors:** `403`, `404`,
`409 not_shared` (turn sharing on first).

### `POST /api/courses/join`
**Auth:** any signed-in user. **Body:** `{"code": "abcd efgh jkmn"}` (4–40 characters).

**Response `200`:** `{"course_id": "…", "title": "…", "already_member": false}`. Joining again,
or "joining" your own course, answers `already_member: true`.
**Errors:** `404 invite_not_found` (unknown, replaced or unshared code: all the same),
`422`, `429 rate_limited` (`JOIN_MAX_PER_USER` tries per `JOIN_WINDOW_SECONDS`, default 20/hour).

### `DELETE /api/courses/{course_id}/membership`
**Auth:** a member. Leaves the course; your progress, notes and attempts are kept, so joining
again brings them back. A study plan stops scheduling it (like a course that stops being shared).

**Response `204`.** **Errors:** `404 not_a_member`, `409 owner_cannot_leave`.

---

## Modules

### `POST /api/courses/{course_id}/modules`
**Auth:** owner.

| Field | Type | Rules |
|---|---|---|
| `title` | string | Required, 1–200 |
| `position` | int ≥ 0 | Optional; omit to add at the end; larger than the count → end |

**Response `201`:** `ModuleOut` (`{id, title, position, locked: true, lessons: []}`).
**Errors:** `403`, `404`, `422`.

### `PATCH /api/modules/{module_id}`
**Auth:** owner. Rename, lock/unlock, or reorder (FR-1.7).

| Field | Type | Rules |
|---|---|---|
| `title` | string | 1–200; locks the module unless `locked` is also sent |
| `locked` | bool | |
| `position` | int ≥ 0 | New place among the course's modules |
| `remove_broken_prerequisites` | bool | Default `false`; see below |

**Prerequisite rule (PRD F1):** if the new order puts a lesson before one of its prerequisites,
the API responds **`409 prerequisite_order`** and saves nothing ("undo"). `details` lists every
broken link:

```json
{ "error": { "code": "prerequisite_order", "message": "This order puts a lesson before …",
  "details": [{ "lesson_id": "…", "lesson_title": "Loops",
                "prerequisite_id": "…", "prerequisite_title": "Variables" }] } }
```

Repeat the request with `"remove_broken_prerequisites": true` to keep the new order; exactly
those links are removed.

**Response `200`:** `ModuleOut`. **Errors:** `403`, `404`, `409`, `422`.

### `DELETE /api/modules/{module_id}`
*Added for FR-1.7 ("remove lessons and modules"); not in the PRD §15 table.*
**Auth:** owner. Deletes the module and its lessons; other lessons' prerequisite links to them
are removed; positions are renumbered.

**Response `204`.** **Errors:** `403`, `404`.

---

## Lessons

### `POST /api/courses/{course_id}/lessons`
**Auth:** owner.

| Field | Type | Rules |
|---|---|---|
| `module_id` | UUID | Required; must be a module of this course (`422 module_not_found`) |
| `title` | string | Required, 1–200 |
| `video_url` | string \| null | `http`/`https` only, ≤ 500 (blocks `javascript:` etc.) |
| `video_minutes` | number \| null | 0–1440; `null` = unknown |
| `has_practice` | bool | Default `true` (+5 practice minutes) |
| `objectives` | string[] | ≤ 20, each 1–300 |
| `description` | string | ≤ 5000 |
| `topics` | string[] | ≤ 20 names; reuses the course's existing topics case-insensitively, creates new ones |
| `prerequisite_ids` | UUID[] | ≤ 50; see the rules under `PATCH` |
| `position` | int ≥ 0 | Optional; omit to add at the end of the module |
| `locked` | bool | Default `true` |

**Response `201`:** `LessonOut`. **Errors:** `403`, `404`, `422`.

### `PATCH /api/lessons/{lesson_id}`
**Auth:** owner for everything; on a **shared** course, other users may send **only** `status`
(anything else → `403`). Send only what you want to change. Changes are applied in this order:

1. **Structure (FR-1.7):** `position` (within the module) and/or `module_id` (move to another
   module of the same course, optionally at `position`).
2. **Content:** `title`, `video_url`*, `video_minutes`*, `has_practice`, `objectives`,
   `description`, `topics`, `prerequisite_ids` (*may be `null`). Changing `video_minutes` or
   `has_practice` recalculates the duration. Any content change **locks** the lesson.
3. **`locked`:** explicit value always wins.
4. **Prerequisite order:** after a move, same `409 prerequisite_order` /
   `remove_broken_prerequisites` behaviour as module reordering.
5. **`status`** (this learner's own progress): `not-started` \| `in-progress` \| `completed` \|
   `skipped`.
6. **`suggested_skip`** (own progress, FR-1.5): send `false` to *reject* a Suggested skip.
   Accepting one = `status: "skipped"`.

**`prerequisite_ids` rules (FR-1.4):** each must be another lesson of this course that comes
earlier in the path. Errors are `422` with `details[0].type` = `self_prerequisite`,
`unknown_lesson`, or `prerequisite_after_lesson`.

**Status rules:**

| Change | Rule |
|---|---|
| → `completed` | Every prerequisite must be `completed` or `skipped` for you, else `409 prerequisites_incomplete` (`details` = pending lesson IDs). A skipped lesson must be un-skipped first (`409 lesson_skipped`). Records `completed_at`, adds a `lesson_completed` activity event (F3 history and active day, learner's local date), and marks matching plan tasks `done` (FR-5.7). Repeating it changes nothing. |
| → `skipped` | "Skip — I already know this" (FR-5.5); reversible by sending any other status. Skipped lessons are excluded from completion %. If you have a study plan for the course, it is **re-planned from today** (done tasks kept); un-skipping re-plans too. |
| `completed` → other | Clears `completed_at`. |

While a lesson is skipped, `LessonOut.previous_status` (Phase 10E) is the status to send to un-skip it (null otherwise).

**Response `200`:** `LessonOut` (with your status). **Errors:** `403`, `404`, `409`, `422`.

### `DELETE /api/lessons/{lesson_id}`
*Added for FR-1.7; not in the PRD §15 table.* **Auth:** owner. Other lessons' prerequisite
links to it are removed; positions are renumbered.

**Response `204`.** **Errors:** `403`, `404`.

---

## Local dates and rounding (F3, F4)

- **"Today"** is always the learner's local date from their profile time zone
  (`PUT /api/me/profile` → `timezone`), never the server's. This drives active days, streaks,
  the daily goal, "this week", and the date stored on completions and quiz attempts (FR-3.5).
- **Rounding matches the frontend's `Math.round`**: halves round *up* (12.5 % → 13 %). Topic
  scores keep one decimal (66.7). Plain Python `round()` would give 12.

---

## Study sessions (F3)

### `POST /api/study-sessions`
**Auth:** logged in. Logs time from the study timer (FR-3.1) or by hand (FR-3.2).

| Field | Type | Rules |
|---|---|---|
| `date` | date | Your local date; a future date → `422 date_in_future` |
| `minutes` | number | **under 1 minute → `422 session_too_short`** (FR-3.1 "discarded"); over 1440 → `422` |
| `source` | `"timer"` \| `"manual"` | |
| `lesson_id` | UUID \| null | Must be a lesson you can read; sets `course_id` automatically |
| `course_id` | UUID \| null | Must be a course you can read; must match the lesson's (`422 course_mismatch`) |
| `submission_key` | UUID \| null | Optional idempotency key (Phase 10E, migration 0008): one per session, reused for retries. The same key again → **`200`** with the session already saved (nothing added); the same key with different content → `409 submission_key_reused`. Keys are per learner; omitting it keeps the old behaviour |

**Response `201`** (saved now) or **`200`** (a retry of a session already saved): `StudySessionOut`
```json
{ "id": "…", "date": "2026-11-29", "minutes": 25, "source": "timer",
  "course_id": "…", "lesson_id": "…", "created_at": "2026-11-29T10:15:00Z" }
```
Also adds a `session_logged` history event titled like the frontend: `"25 min study session"`.
**Errors:** `404` (lesson/course not readable), `422`.

### `GET /api/study-sessions?course_id=&limit=50`
*Not in the PRD §15 table; FR-3.2 needs a list to choose a mistaken log from.*
**Auth:** logged in; **only your own** sessions, newest date first. `limit` 1–200.
**Response `200`:** `StudySessionOut[]`.

### `DELETE /api/study-sessions/{session_id}`
**Auth:** the session's owner (anyone else gets `404`). Also removes its history event, so
totals, active days and history all update (FR-3.2). **Response `204`.**

---

## Progress (F3)

### `GET /api/progress/summary?course_id=`
**Auth:** logged in. All metrics from PRD F3 "Metrics and rules", derived from stored data on
every request (nothing cached), for **all your courses** or **one course** (FR-3.3).

"All your courses" = courses you own, plus tutor-shared courses you've started (have any lesson
progress in). With `course_id`, the course must be readable (`404` otherwise).

**Response `200`:** `ProgressSummary`
```json
{
  "course_id": null,
  "today": "2026-11-29",
  "completion_percent": 50,
  "lessons": { "total": 4, "completed": 2, "remaining": 2, "skipped": 0 },
  "estimated_total_minutes": 80,
  "estimated_remaining_minutes": 40,
  "study_minutes": { "today": 15, "week": 35, "all_time": 120 },
  "daily_goal": { "goal_minutes": 30, "today_minutes": 15, "percent": 50.0,
                  "minutes_left": 15, "reached": false },
  "streak": { "current": 2, "longest": 5, "today_active": true,
              "message": "Keep showing up for yourself." },
  "courses": [{ "course_id": "…", "title": "JavaScript Foundations", "completion_percent": 50,
                "status": "in-progress",
                "lessons": { "total": 4, "completed": 2, "remaining": 2, "skipped": 0 },
                "estimated_remaining_minutes": 40 }]
}
```

| Field | Rule (PRD F3) |
|---|---|
| `completion_percent` | completed ÷ (total − skipped) × 100, JS-rounded; across several courses it is over *all* their lessons, not an average |
| `lessons.remaining` | not-started + in-progress; skipped counted separately |
| `estimated_remaining_minutes` | sum of durations of non-skipped, incomplete lessons |
| `study_minutes.week` | last 7 days including today (rolling, like the frontend) |
| `daily_goal` | today's minutes **across all courses** ÷ goal (the goal is personal); `percent` capped at 100; `minutes_left` rounded up |
| `streak.current` | consecutive active days ending today, or yesterday if today isn't active yet |
| `streak.longest` | longest run of consecutive active days |
| `streak.message` | `"Keep showing up for yourself."`, or `"New streak started — keep going!"` when `current` is 0 (FR-3.6) |
| active day | ≥ 10 study minutes (sessions add up), **or** a completed lesson, **or** a quiz attempt |
| `courses[].status` | derived: 100 % → `completed`; any completed/in-progress lesson → `in-progress`; else `not-started` |

With `course_id`, the study minutes and streak use only that course's sessions, completions and
attempts (sessions without a course don't count); the daily goal still uses all courses.

### `GET /api/progress/activity?days=7&course_id=`
**Auth:** logged in. `days` 1–90 (default 7).

**Response `200`:** `ActivityOut`
```json
{
  "days": [{ "date": "2026-11-23", "minutes": 0 }, …, { "date": "2026-11-29", "minutes": 15 }],
  "recent": [{ "id": "…", "type": "lesson_completed", "title": "Variables & data types",
               "course_id": "…", "ref_id": "…", "local_date": "2026-11-29",
               "created_at": "2026-11-29T10:15:00Z" }]
}
```
- `days`: study minutes per local day, **oldest → today**, including zero days (weekly chart + accessible table), each with `active` (Phase 10E): the PRD's active day (≥ 10 minutes, a completed lesson or a quiz attempt), the same set the streak uses.
- `recent`: your **last 10** events, newest first. `type` is `lesson_completed`,
  `quiz_submitted` (title `"<quiz title> · 60%"`), `session_logged`, or `plan_rescheduled`
  (Phase 4). `ref_id` points at the lesson, attempt, session or plan.

---

## Quizzes and attempts (F4)

Quiz *generation* (`/generate-quiz`, `/adaptive-quiz`) and `/recommendations` arrive in
Phase 5. Until then, `uv run python -m scripts.seed_demo` creates a demo quiz.

**Who can see a quiz:** you must be able to read its course **and** the quiz must be yours or
the course owner's. So learners can take a tutor's quizzes in a shared course, but a learner's
own practice quizzes stay private. Everyone else gets `404`.

### `GET /api/quizzes/{quiz_id}`
**Response `200`:** `QuizOut`. Questions come **without** `correct_answer` or `explanation`
(they're revealed after submitting, FR-4.2).
```json
{
  "id": "…", "course_id": "…", "title": "JavaScript · Mixed practice", "scope": "adaptive",
  "lesson_id": null, "module_id": null, "topic_id": null, "difficulty": 1, "source": "sample",
  "created_at": "2026-11-29T10:00:00Z",
  "questions": [{ "id": "…", "position": 0, "type": "mcq",
                  "prompt": "Which declaration creates a block-scoped variable that can be reassigned?",
                  "options": ["const", "let", "var", "static"],
                  "topic_id": "…", "topic": "Variables", "difficulty": 1 }]
}
```
`type` is `mcq`, `true-false` (options `["True", "False"]`), or `short-answer` (extended).

### `POST /api/quizzes/{quiz_id}/attempts`
**Request:** `AttemptSubmit`

| Field | Type | Rules |
|---|---|---|
| `submission_key` | UUID | Generate one when the quiz opens and resend it on retries |
| `answers` | object | `question_id → answer`. **mcq / true-false:** the option **index** as a JSON number (`1`, not `"1"` or `true`; out-of-range → `422 invalid_answer`). **short-answer:** text ≤ 500, compared ignoring case and extra spaces. Missing, `null`, or blank = unanswered. Unknown question IDs → `422 unknown_question`. |
| `allow_unanswered` | bool | Default `false` |

```json
{ "submission_key": "6f1c…", "answers": { "<question-id>": 1, "<question-id>": 0 },
  "allow_unanswered": false }
```

**Rules:**
- **Unanswered (FR-4.9):** with `allow_unanswered: false`, any unanswered question →
  `409 unanswered_questions`, `details` = their IDs. Resend with `true` to submit; they count
  as incorrect.
- **Double submission (FR-4.9):** a `submission_key` already used → `409 already_submitted`,
  `details: {"attempt_id": "…"}`. Enforced by a database `UNIQUE` constraint, so even
  simultaneous requests create only one attempt.
- **Score (FR-4.2):** correct ÷ total × 100, JS-rounded.
- Records a `quiz_submitted` history event and makes today an active day (F3).

**Response `201`:** `AttemptResult`
```json
{
  "id": "…", "quiz_id": "…", "quiz_title": "JavaScript · Mixed practice",
  "score": 60, "correct": 6, "total": 10, "difficulty": 1,
  "completed_at": "2026-11-29T10:20:00Z",
  "topic_results": [{ "topic_id": "…", "topic": "DOM", "correct": 0, "total": 2, "answered": 2 }],
  "review": [{ "question_id": "…", "prompt": "…", "type": "mcq", "options": ["…"],
               "selected": "0", "correct_answer": "1", "is_correct": false,
               "explanation": "let is block-scoped and allows reassignment…",
               "topic": "Variables" }],
  "topic_performance": [{ "topic_id": "…", "topic": "Variables", "correct": 2, "total": 3,
                          "answered": 3, "score": 66.7, "status": "needs-review",
                          "label": "Needs review" }]
}
```
`selected` and `correct_answer` are text: an option index such as `"1"`, or the short answer.
`topic_performance` is your updated labels for the whole course (same as the endpoint below).

**Errors:** `404`, `409`, `422`.

### `GET /api/quiz-attempts/{attempt_id}` (Phase 10F)
**Auth:** the attempt's owner (`404` for anyone else, or if the quiz's course is no longer
readable). **Response `200`:** `AttemptResult`, exactly as the submission returned it (score,
review with correct answers and explanations, topic results, your current topic labels) plus
`course_id`. Used to show the results again after a refresh, and to recover after a retried
submission answered `409 already_submitted` (its `details.attempt_id`), so a timeout never
creates a second attempt. `AttemptResult` from the submission also includes `course_id`.

### `GET /api/quizzes/{quiz_id}/attempts`
**Auth:** as `GET /api/quizzes/{id}`. **Only your own** attempts.

**Response `200`:** `AttemptHistory`
```json
{ "attempts": [{ "id": "…", "quiz_id": "…", "quiz_title": "…", "score": 0, "correct": 0,
                 "total": 2, "difficulty": 1, "completed_at": "…" }],
  "trend": [50, 100, 0] }
```
`attempts` is newest first; `trend` is the scores oldest → newest for the per-quiz chart
(FR-4.7). The frontend provides the chart's text alternative.

---

## Topic performance (F4)

### `GET /api/courses/{course_id}/topic-performance`
**Auth:** owner or shared (you only ever see **your own** attempts).

**Response `200`:** `CourseTopicPerformance`
```json
{
  "course_id": "…",
  "topics": [{ "topic_id": "…", "topic": "DOM", "correct": 1, "total": 4, "answered": 4,
               "score": 25.0, "status": "weak", "label": "Weak" }],
  "score_trend": [{ "id": "…", "quiz_id": "…", "quiz_title": "…", "score": 50, "correct": 1,
                    "total": 2, "difficulty": 1, "completed_at": "…" }]
}
```

| Rule | |
|---|---|
| Accuracy (FR-4.3) | correct ÷ total over your **last 3 attempts that included the topic**; unanswered count as incorrect; `score` has one decimal |
| Labels (FR-4.4) | `weak` < 60 %, `needs-review` 60–79.9 %, `strong` ≥ 80 % (unrounded accuracy) |
| Not enough data | fewer than **3 answered** questions on the topic across those attempts → `not-enough-data` |
| Order | topics in order of your most recent attempt that included them (same as the frontend) |
| `score_trend` | every attempt in the course, oldest → newest (per-course trend, FR-4.7) |

---

## Learning paths (F1)

Rule-based, from the sample templates in `backend/app/data/sample_paths.json` (ported from
`src/domain.js` and checked against the real `generatePath()`). No network calls, no AI.

**Template:** chosen from the course `subject` + `title`, like the frontend's `subjectKey()`:
`javascript` (javascript / web development / frontend), `design` (design / ux / ui), `python`
(python / data science), else `general` (no videos).

**Every generated lesson:**

| Field | Rule |
|---|---|
| `video_url` | template video + `&t=<slot × 600>s` (general: none) |
| `video_minutes` | 10, 12, 15 repeating within each module |
| `duration_minutes` | `videoMinutes × paceFactor + 5` (FR-1.3), course level |
| `topics` | the module's template topics |
| `objectives` | `"Explain <title> in your own words"`, `"Apply <topic> in a practical example"` |
| `prerequisite_ids` | the previous lesson in the path (FR-1.4) |
| `suggested_skip` (yours) | `true` when **every** topic is in your known topics (FR-1.5) |
| `locked` / `sample` | `false` / `true` |

**Regeneration rules (FR-1.8, FR-1.9), same as the frontend:**
- A **locked module** is kept exactly as it was.
- A **locked lesson** is kept exactly as it was, in its old module and position.
- Old modules **beyond the template** are kept only if they're locked or hold locked lessons.
- Other lessons are matched to old ones by **video URL** (or by position when there's no video).
  A matched lesson keeps its **ID** (so notes, plan tasks and history stay attached).
  **Completion is kept only if the video URL is the same**; otherwise every learner's progress on
  that lesson resets to not-started.
- Old lessons and modules that aren't matched or kept are deleted.
- Kept lessons keep their own prerequisites; any that would now point backwards are removed.

### `POST /api/courses/{course_id}/generate-path`
**Auth:** course owner.

| Field | Type | Rules |
|---|---|---|
| `confirm` | bool | Default `false`. If the course already has lessons → **`409 confirmation_required`** with `details: {lessons, locked_lessons, locked_modules}`; resend with `true` (FR-1.9) |
| `level` | level \| null | Default: course level. If sent, **updates the course level** and re-estimates every lesson |
| `known_topics` | string[] \| null | Default: your profile's `known_topics` |
| `use_ai` | bool \| null | Default `null` = **auto**: use the AI when Groq is configured, rules otherwise. `true` = ask for AI (`fallback_reason: "ai_not_configured"` in mock mode). `false` = rules only. See **AI path outlines** and **Playlist import** below |

**Response `200`:** `GeneratePathResponse`
```json
{
  "course": { "...CourseDetail": "with the new modules and lessons, showing your status" },
  "template": "javascript",
  "source": "rule",
  "fallback_reason": null,
  "recommended_prerequisites": ["Basic HTML & CSS", "Comfort with a code editor"],
  "suggested_pace": { "weekly_minutes": 300, "weeks": 1, "estimated_finish_date": "2026-12-06" },
  "summary": { "created": 0, "updated": 12, "kept_locked": 1, "completion_kept": 11, "removed": 0 },
  "plan_needs_recalculation": true
}
```
- `course.prerequisites` is set to `recommended_prerequisites` (as the frontend does).
- `suggested_pace` (FR-1.6): `weeks = max(1, ceil(your remaining minutes ÷ weekly_minutes))`;
  `null` weeks when your weekly time is 0. Use `POST /api/courses/{id}/study-plan` to plan it.
- `plan_needs_recalculation`: you have a plan for this course; recalculate it (FR-5.6).

**Errors:** `403` (shared course), `404`, `409 confirmation_required`, `422`.

### `POST /api/modules/{module_id}/regenerate`
**Auth:** course owner. No body. A **locked** module → **`409 locked`** (unlock it first).
Refreshes the module's title and unlocked lessons from its template module; locked lessons in it
are kept. Lessons you moved to another module stay there. A module that isn't from the template
(added by hand) only has its unlocked lessons re-estimated.

**Response `200`:** `{ "module": ModuleOut, "plan_needs_recalculation": bool }`.

### `POST /api/lessons/{lesson_id}/regenerate`
**Auth:** course owner. No body. A **locked** lesson → **`409 locked`**.
Refreshes the lesson's content from the template (title, video, duration, topics, objectives)
but **keeps its place and prerequisites**. Completion is kept only if the video URL is unchanged.
A lesson that isn't from the template gets fresh objectives
(`"Explain <title>"`, `"Apply <first topic> in a practical example"`) and a fresh estimate.

**Response `200`:** `{ "lesson": LessonOut, "plan_needs_recalculation": bool }`.

---

## Study planner (F5)

Pure scheduling in `backend/app/services/planner_service.py`, checked against the frontend's
`schedule()` / `planHealth()` / `validatePlan()`.

**Algorithm (PRD F5):**
1. Queue the remaining lessons (not completed, not skipped, no done task) **in path order**; each
   revision task goes **right after** the first lesson tagged with its topic (15 min).
2. From the start date (or today, if later), put each task on the first day it fits: the day has
   minutes and `already planned + task ≤ capacity`. Days only move forward.
3. A task longer than the **biggest** day's capacity goes **alone** on the next empty available
   day, with `long_session: true` ("Long session").
4. A lesson is never placed before its prerequisites (the next task is the first one whose
   prerequisites are all placed).
5. If any task lands after the deadline the plan is **At risk**, with `shortfall_minutes` = those
   tasks' minutes and the three options.

**Keeping completed work:** every re-plan (recalculate, reschedule missed, skip/un-skip, add a
revision) keeps all **done** and **skipped** tasks unchanged (done ones still use their day's
minutes) and rebuilds the rest from **today**. So nothing completed is lost and no lesson appears
twice. Missed tasks are moved forward, exactly like the frontend's `recalc()`.

**Health (FR-5.8):** `at-risk` (open tasks after the deadline) › `behind` (an open task on a past
day) › `on-track`. **This week** is Monday–Sunday, excluding skipped tasks.

**Missed (FR-5.4):** a `planned` task whose day has ended becomes `missed` the next time the plan
is read or re-planned.

**Frontend (Phase 10G):** `src/api/planner.js` uses every endpoint below; see
`frontend-integration-plan.md` §5e. No contract changed in 10G.

### `POST /api/courses/{course_id}/study-plan`
**Auth:** anyone who can read the course (learners can plan a tutor's shared course). One plan
per learner per course: the first call creates it, later calls **recalculate** it (FR-5.6).
`409 course_in_other_plan` if your combined plan already schedules the course.

| Field | Type | Rules |
|---|---|---|
| `start_date` | date | |
| `deadline` | date | Before `start_date` → `422 invalid_plan` "The deadline must be on or after the start date." |
| `availability` | object \| null | `mon`…`sun`, each 0–1440. Default: your profile's. All zero → `422` "Add study time to at least one weekday." |

**Response `200`:** `PlanOut`
```json
{
  "id": "…", "course_id": "…", "course_ids": ["…"], "combined": false, "course_mode": "course",
  "start_date": "2026-11-30", "deadline": "2026-12-13",
  "availability": { "mon": 60, "tue": 60, "wed": 60, "thu": 60, "fri": 60, "sat": 0, "sun": 0 },
  "today": "2026-11-29",
  "health": "on-track", "health_label": "On track", "shortfall_minutes": 0,
  "finish_date": "2026-12-04",
  "at_risk_options": null,
  "this_week": { "start": "2026-11-23", "end": "2026-11-29", "planned_minutes": 0, "done_minutes": 0 },
  "generated_at": "2026-11-29T10:00:00Z",
  "needs_recalculation": false, "recalculation_reasons": [],
  "view": "all",
  "tasks": [{ "id": "…", "course_id": "…", "date": "2026-11-30", "lesson_id": "…",
              "revision_topic_id": null,
              "title": "Meet JavaScript", "planned_minutes": 30, "status": "planned",
              "long_session": false }]
}
```
When `health` is `at-risk`:
```json
"at_risk_options": { "increase_daily_time": 13, "extend_deadline": "2026-12-11",
                     "skip_content_minutes": 90 }
```
- `increase_daily_time`: extra minutes per study day left before the deadline that would cover
  the shortfall (`null` if no study days are left).
- `extend_deadline`: the date the current plan finishes.
- `skip_content_minutes`: minutes of lessons to skip.

Adds a `plan_rescheduled` history event ("Study plan generated" / "Future study plan
recalculated"). **Errors:** `404`, `409 plan_not_possible` (prerequisite cycle in stored data),
`422`.

### Plan membership (Phase 9)
Which courses a plan schedules is **stored** in `study_plan_courses` (`plan_id`, `course_id`,
`user_id`, `position`): one row for a single-course plan, several rows in queue order for a
combined plan. `UNIQUE (user_id, course_id)` means **a course is in at most one of your plans**,
so no lesson is ever planned twice and two plans never spend the same day on it (enforced by the
database, even for simultaneous requests). Deleting a course deletes its rows and tasks
(`ON DELETE CASCADE`). Existing plans were given their row by migration 0006 (backfill).
`course_mode`: `course` (single), `selected` or `all` (combined).

### `POST /api/study-plans` — combined plan (Phase 9)
**Auth:** any logged-in user. Like the frontend planner's **"all courses"**: several courses
share **one daily capacity**. They're queued **course by course** (each course's remaining
lessons in path order, prerequisites respected within the course), and the queue goes through
the same `schedule()` as a course plan, so a day can hold the end of one course and the start of
the next. One combined plan per learner: the first call creates it, later calls recalculate it,
keeping every done and skipped task.

| Field | Type | Rules |
|---|---|---|
| `start_date`, `deadline`, `availability` | | As for a course plan |
| `course_ids` | UUID[] \| null | 1–20 courses **in queue order** (`course_mode: "selected"`); each must be readable by you (else `404`), no repeats (`422`). `null` = **all eligible** (`"all"`): your own courses plus tutor-shared ones you've started, oldest first (the frontend's order) |
| `move_existing_plans` | bool | Default `false`. A course that already has its own plan → `409 course_in_other_plan`, `details.courses: [{course_id, plan_id}]` (in `all` mode it's left out instead and listed in `excluded_course_ids`). `true` → that plan's **done and skipped tasks move** into the combined plan (same rows), the old plan is removed, and a history event is added. Lesson progress, sessions and history are never touched |

**Response `200`:** `PlanOut` (`course_id: null`, `combined: true`, `course_mode`, `course_ids`,
each task's `course_id`) + `moved_plan_ids` + `excluded_course_ids`. **Errors:** `404`,
`409 course_in_other_plan` / `conflict` (simultaneous change), `422 invalid_plan` /
`no_courses`.

`POST /api/courses/{course_id}/study-plan` for a course your combined plan schedules →
`409 course_in_other_plan` (recalculate the combined plan without it, or delete it, first).

**Changes to the courses, handled safely:**
- *New course* — an `all` plan reports `needs_recalculation` with `new_courses`; it joins on the
  next recalculation (never silently). A `selected` plan is unaffected.
- *Course deleted* — its rows and tasks go (cascade); the combined plan is re-planned, or removed
  if no course is left. This also applies to learners' plans when a tutor deletes a shared course.
- *Course no longer shared* — it's left out of the plan (its tasks can't be changed: `404`) but
  keeps its stored place, so sharing it again brings it back.
- *Lesson skipped/un-skipped, level changed* — FR-5.5 re-plans; FR-5.6 flags, as for course plans.

Everything else works the same for combined plans: `GET`, `PATCH /api/plan-tasks/{id}`,
`reschedule-missed`, and `revision-tasks` (a topic of any included course).

### `GET /api/study-plans`
**Auth:** any logged-in user. Your plans, newest first: `[{id, course_id, course_ids,
combined, course_mode, start_date, deadline, health, health_label, finish_date,
generated_at}]`. `course_ids` is the stored membership in queue order.

### `DELETE /api/study-plans/{plan_id}`
**Auth:** the plan's learner (`404` otherwise). Removes the plan, its tasks and its membership,
freeing its courses for another plan. Lesson progress, study sessions, quiz results and history
are kept. **Response `204`.**

### Plan recalculation flag (FR-5.6, Phase 9)
`PlanOut` has `needs_recalculation` and `recalculation_reasons`; `CourseDetail` and the
generate/regenerate responses have `plan_needs_recalculation` (your course plan, or your
combined plan if it includes the course). Reasons:
- `durations_changed` — an open task's minutes differ from the lesson's current estimate
  (e.g. the **course level changed**, which changes every paceFactor);
- `new_lessons` — a remaining lesson has no task;
- `lessons_finished` — an open task is for a lesson now completed or skipped;
- `new_courses` — (`all` plans) an eligible course isn't in the plan yet.
Done and skipped tasks and revision tasks never count. The client asks the learner, then
recalculates by sending the plan settings again (as the frontend's `promptRecalculation()` does).

### `GET /api/study-plans/{plan_id}?view=all|day|week&date=`
**Auth:** the plan's learner only (`404` for anyone else).
`view=day` → tasks on `date` (default today) — the **Today** view. `view=week` → tasks in the
Monday–Sunday week containing `date` — the **7-column** view (FR-5.2). Health and `this_week`
always describe the whole plan and the current week. **Response `200`:** `PlanOut`.

### `PATCH /api/plan-tasks/{task_id}`
**Auth:** the plan's learner. Body `{"status": "done" | "skipped"}`.

| Task | `done` | `skipped` |
|---|---|---|
| Lesson task | Completes the lesson (same rules as `PATCH /api/lessons/{id}`: prerequisites must be done → else `409 prerequisites_incomplete`); the task becomes `done` (FR-5.7) | Skips the lesson (FR-5.5) and re-plans; reversible from the lesson |
| Revision task | Source lesson must be completed or skipped, else `409 source_lesson_incomplete` | The revision is dropped |

**Response `200`:** `PlanOut` (whole plan, after any re-plan).

### `POST /api/study-plans/{plan_id}/reschedule-missed`
**Auth:** the plan's learner. No body. Marks ended tasks missed, then re-plans from today (FR-5.4).
**Response `200`:** `PlanOut` + `"rescheduled": <number of missed tasks moved>`. Adds a
`"<n> missed task(s) rescheduled"` history event when `n > 0`.

### `POST /api/study-plans/{plan_id}/revision-tasks`
**Auth:** the plan's learner. Body `{"topic_id": "…"}` (FR-4.8 "Add revision to plan").
Adds a 15-minute `"Revise: <topic>"` task right after the first lesson (in path order) tagged with
the topic, then re-plans. **Response `201`:** `PlanOut`.
**Errors:** `409 revision_exists` (already pending), `422 unknown_topic` (not this course's),
`422 no_lesson_for_topic`.

---

## AI generation (Phase 5)

### Providers and switching

| `.env` | What runs |
|---|---|
| `AI_PROVIDER=groq` + `GROQ_API_KEY=gsk_…` | **Groq** (OpenAI-compatible API) with `GROQ_MODEL` (default `openai/gpt-oss-120b`) |
| `AI_PROVIDER=groq`, no key | **Mock mode** (automatic) |
| `AI_PROVIDER=mock` | **Mock mode**: no network calls; rule-based generator, the frontend's sample notes and question banks |

Check what's active without printing the key: `uv run python -m scripts.ai_check` (add
`--ping` for one tiny real call).

### How every AI response is handled

```
ask Groq (JSON mode, timeout AI_TIMEOUT_SECONDS, AI_MAX_RETRIES retries on timeout/429/5xx)
  → JSON Schema check  (backend/app/ai/output_schemas/{notes,quiz,path}.json)
  → PRD rule check     (e.g. summary 80–150 words, 4 distinct MCQ options)
  → use it ("source": "ai")
any failure → the rule-based / sample result ("source": "sample"/"rule") + "fallback_reason"
```

`fallback_reason` values: `timeout`, `rate_limited` (Groq's), `auth_failed`, `unreachable`,
`upstream_<status>`, `truncated`, `invalid_json`, `schema_mismatch`, `rule_violation`,
`ai_not_configured` (asked for AI in mock mode). `null` means the AI result was used, or mock
mode where no AI was expected.

**Untrusted input:** transcript text, titles and descriptions are sent to the model as JSON data
with an instruction to treat them as data, never as part of the instructions. **Logs** record
task, model, latency, token count and outcome only, never prompts, generated text or the key.

**Rate limit:** generation endpoints (`generate-notes`, `generate-quiz`, `adaptive-quiz`,
`generate-path`) allow `AI_RATE_LIMIT_PER_MINUTE` (default 10) calls per user per minute →
`429 rate_limited` with `details.retry_after_seconds`.

### Transcripts

Fetched with `youtube-transcript-api` for YouTube links only (English first), cached per video in
`transcripts`. `transcript_status`: `available`, `unavailable` (no captions, private, removed,
not YouTube), `disabled` (captions turned off), `error` (network or YouTube blocking; retried
after an hour). At most `TRANSCRIPT_MAX_CHARS` characters are sent to the AI.

---

## Lesson notes (F2)

Notes are **per learner**: on a tutor's shared course each learner has their own.

### `GET /api/lessons/{lesson_id}/notes`
**Auth:** anyone who can read the lesson. **Response `200`:** `NotesOut`
```json
{
  "lesson_id": "…",
  "summary": "Variables give a name to values…",
  "key_concepts": [{ "term": "Binding", "definition": "A named connection to a value…",
                     "topic_id": "…", "topic": "Variables" }],
  "takeaways": ["…", "…", "…"],
  "revision_notes": "## Variables\n\n- …",
  "revision_notes_html": "<h2>Variables</h2>\n<ul>\n<li>…</li>\n</ul>\n",
  "practice_tasks": ["…"],
  "show_practice_tasks": true,
  "source": "ai", "low_confidence": false,
  "is_edited": false, "generated_at": "…", "edited_at": null,
  "version": 2, "can_undo": true
}
```
- `revision_notes_html` is rendered from the Markdown with raw HTML disabled and then
  sanitized (allow-listed tags; `http`/`https`/`mailto` links only). Insert it as-is.
- `key_concepts[].topic_id` links concepts to the course topics F4 uses (FR-2.9).
- `show_practice_tasks` is your profile preference (FR-2.5); tasks are always returned.

**Errors:** `404 notes_not_found` (none yet), `404` (lesson not readable).

### `POST /api/lessons/{lesson_id}/generate-notes`
**Auth:** anyone who can read the lesson. **Rate-limited.**

| Field | Type | Rules |
|---|---|---|
| `section` | `all` \| `summary` \| `key_concepts` \| `takeaways` \| `revision_notes` \| `practice_tasks` | Default `all`. A single section needs existing notes (`422 no_notes`) and replaces only that section (FR-2.7) |
| `confirm` | bool | Required when your notes are edited → else `409 confirmation_required` |
| `from_title_and_description` | bool | FR-2.8 fallback when there's no transcript |
| `transcript_text` | string \| null | Optional, ≤ 1,000,000 chars. A transcript you provide: pasted text or the contents of an `.srt` / `.vtt` caption file. Used **instead of** fetching from YouTube. The server removes WebVTT headers, NOTE/STYLE/REGION blocks, cue numbers and identifiers, timing lines, inline tags and leading time stamps, then cleans it like a YouTube transcript (capped at `TRANSCRIPT_MAX_CHARS`). Fewer than 50 words after parsing → `422` with `type: "transcript_too_short"` at `loc: ["body","transcript_text"]`, before any AI call. **Never stored** in the shared transcript cache |

**Where the content comes from:**

| Lesson | Result |
|---|---|
| `transcript_text` given (and long enough) | AI notes from that transcript, full confidence (`transcript_source: "provided"`); mock mode or AI failure → sample notes |
| Transcript available | AI notes from the transcript (`source: "ai"`); mock mode or AI failure → sample notes |
| Template (sample) lesson, no transcript | The frontend's pre-written sample notes (`source: "sample"`) |
| Other lesson, no transcript | **`409 no_transcript`**, `details: {"transcript_status": …}`: write notes manually (`PATCH`) or resend with `from_title_and_description: true` → AI notes from title/description/objectives, **`low_confidence: true`** |

**AI notes must meet FR-2.1–2.5:** summary 80–150 words; 3–8 key concepts with 1–2 sentence
definitions; 3–5 takeaways; Markdown revision notes; 0–3 practice tasks. Concepts are tagged
with one of the lesson's topics (unknown topic → the lesson's first topic).

Replacing existing notes keeps the previous version for **one Undo**.

**Response `200`:** `NotesOut` + `"transcript_status"`, `"transcript_source"` (`"youtube"`,
`"provided"` or `null` when no transcript was used), `"fallback_reason"`, `"model"`.

### `PATCH /api/lessons/{lesson_id}/notes`
**Auth:** anyone who can read the lesson (edits only your own notes). Either:
- **Edit** (FR-2.6): any of `summary` (≤ 3000), `key_concepts` (≤ 20 × `{term, definition,
  topic?}`), `takeaways` (≤ 20), `revision_notes` (≤ 20000), `practice_tasks` (≤ 10). Creates
  hand-written notes (`source: "manual"`) if there are none. Sets `is_edited: true` (Edited
  badge) and `edited_at`.
- **Undo** (FR-2.7): `{"restore_previous": true}` restores the version before the last
  regeneration, once → afterwards `can_undo: false`; nothing to restore → `409 nothing_to_undo`.

**Response `200`:** `NotesOut`. **Errors:** `404`, `409`, `422` (empty body, both kinds at once).

---

## Quiz generation (F4)

All generated quizzes are saved and taken with the Phase 3 endpoints (`GET /api/quizzes/{id}`,
`POST /api/quizzes/{id}/attempts`). **Difficulty** (FR-4.6): 1 for your first quiz in the course,
then +1 after an attempt ≥ 80 %, −1 after one < 50 % (between 1 and 3).

### `POST /api/lessons/{lesson_id}/generate-quiz`
**Auth:** anyone who can read the lesson. **Rate-limited.** Body `{"count": 3–10}` (default 5).

The AI writes questions from **your notes** for the lesson, or its **transcript** if you have no
notes. With neither, in mock mode, or on any AI failure, questions come from the **sample bank**
for the lesson's topics (the frontend's lesson quiz). AI questions must have exactly `count`
questions; MCQs need 4 distinct options; true/false options are exactly `["True", "False"]`.

**Response `201`:** `QuizOut` (`scope: "lesson"`, title `"<lesson> · Practice"`) +
`fallback_reason`. **Errors:** `404`, `422 no_questions` (no bank questions for these topics).

### `POST /api/courses/{course_id}/adaptive-quiz`
**Auth:** anyone who can read the course. **Rate-limited.** The adaptive mix is always selected
like the frontend's `selectQuestions()`. **Topic and module quizzes are AI-written (FR-4.1,
Phase 9)** when Groq is configured and you have notes or a cached transcript for at least one
lesson in scope (≤ 8 lessons, bundle capped at `TRANSCRIPT_MAX_CHARS`); transcripts are never
fetched here. Same validation as lesson quizzes; any failure falls back to the selection below
with `fallback_reason` (`rule_violation`, `schema_mismatch`, `rate_limited`, …). Unknown AI topic
labels are tagged to the scope's topic, as for lesson quizzes.

| Field | Type | Meaning |
|---|---|---|
| *(nothing)* | | **Adaptive mix** (FR-4.6): ~50 % Weak/Needs-review topics, ~30 % your 3 most recently completed lessons' topics, the rest mixed; questions nearest the target difficulty first |
| `topic_id` | UUID | **Focused practice** on one topic (FR-4.5) |
| `module_id` | UUID | **Module quiz** (FR-4.1) |
| `count` | 3–10 | Default 10 |
| `use_ai` | bool \| null | Topic/module only. `null` = AI when possible; `false` = selection only; `true` without Groq → selection + `fallback_reason: "ai_not_configured"` |

Send at most one of `topic_id` / `module_id`. The questions come from the sample bank first, then
from questions already generated for this course (yours or the owner's, no repeats), so AI and
playlist courses also get topic practice. Titles: `"<course> · Mixed practice"`,
`"<topic> · Focused practice"`, `"<module> · Practice"`.

**Response `201`:** `QuizOut` (`source: "ai"` or `"sample"`) + `fallback_reason`. **Errors:**
`404`, `422 unknown_topic` / `module_not_found` / `no_questions`.

### `GET /api/courses/{course_id}/recommendations`
**Auth:** anyone who can read the course (based on **your** attempts). FR-4.5, for each **Weak**
topic (same rule as the frontend):
```json
{ "course_id": "…", "recommendations": [{
    "topic_id": "…", "topic": "DOM", "score": 25.0,
    "revision_lessons": [{ "lesson_id": "…", "title": "The document object model", "has_notes": true }],
    "practice_quiz": { "method": "POST", "path": "/api/courses/…/adaptive-quiz", "body": { "topic_id": "…" } },
    "add_to_plan": { "method": "POST", "path": "/api/study-plans/…/revision-tasks", "body": { "topic_id": "…" } }
}]}
```
`revision_lessons` are the lessons tagged with the topic, in path order. `add_to_plan` is `null`
until you have a study plan for the course (FR-4.8).

---

## AI path outlines (F1 extended)

`POST /api/courses/{course_id}/generate-path` with `use_ai` auto (default, Groq configured)
or `true`: the AI proposes the
**outline only** (2–6 modules, each with 1–3 topics and 2–8 unique lesson titles, plus up to 5
course prerequisites), from the course title/subject/description, your goal, level and known
topics. The outline then goes through the **same generator** as the sample templates, so
durations, objectives, prerequisite chaining, skip suggestions, locks and completion-by-URL all
apply unchanged. AI lessons have no videos and `sample: false` (they get AI notes, not the
pre-written samples).

The outline is saved on the course, so `POST /api/modules/{id}/regenerate` and
`/lessons/{id}/regenerate` keep using it. Generating with `use_ai: false` returns to the
sample template. On any failure: the sample template, `source: "rule"` and a `fallback_reason`.

**Courses with an imported playlist** never use the sample template: `generate-path` rebuilds the
path from the playlist's own videos (`template: "playlist"`), grouped by the AI when it's used,
otherwise split evenly. Lessons keep their IDs because they're matched by video URL.

---

## Playlist import (F1, Phase 6)

**Library:** `yt-dlp` in flat mode reads a public playlist's video IDs, titles and durations
without downloading anything and without an API key. Limits: it scrapes YouTube's public pages
(a YouTube change can break it until yt-dlp is updated), private playlists can't be read,
durations are sometimes missing (→ unknown-length estimate), YouTube can rate-limit the server,
and at most `PLAYLIST_MAX_VIDEOS` (default 100) videos are read.

### `POST /api/courses/{course_id}/import-playlist`
**Auth:** course owner. **Rate-limited.**

| Field | Type | Rules |
|---|---|---|
| `url` | string | `https` YouTube playlist link: `youtube.com/playlist?list=…`, `watch?v=…&list=…` or `youtu.be/…?list=…` (`www.`, `m.`, `music.` too). Anything else, or a YouTube Mix (`list=RD…`) → `422 invalid_playlist_url` |
| `confirm` | bool | Required when the course already has lessons (`409 confirmation_required`): the playlist rebuilds the path; locked items and completion matched by video URL are kept |

Only one import per course runs at a time: another one → **`409 import_in_progress`**,
`details: {"task_id": …}` (enforced by a database unique index, so simultaneous requests can't
both start). An import still unfinished after `TASK_STALE_MINUTES` (default 30) counts as
interrupted and no longer blocks.

**Response `202`:**
```json
{ "task_id": "…", "playlist_id": "…", "status_url": "/api/tasks/…" }
```

**What the background job does:**
1. Reads the playlist. Videos that are **private, deleted, unavailable, members-only, upcoming,
   live or duplicated** are skipped and reported; everything else is imported.
2. Builds the path from the videos, in playlist order: with Groq, the AI chooses module
   boundaries, titles and topics (it must use every video once, in order, 2–8 per module);
   otherwise (or if the AI result fails validation) the videos are split evenly into modules of
   at most 8 ("Part 1", "Part 2", …; one module named after the playlist if it fits).
3. Runs the same generator as `generate-path`: durations from the real video lengths
   (FR-1.3), prerequisites chained (FR-1.4), skip suggestions from your known topics (FR-1.5),
   locked items kept, completion kept for videos already in the course (FR-1.9).

### `POST /api/courses/{course_id}/import-videos` (Phase 9)
**Auth:** course owner. **Rate-limited.** Individual videos (the goal wizard's "my video links")
become the course's lessons, in the given order, **through the same background job as a
playlist** (same 202 + polling, one import per course, `confirm`, AI grouping or even split,
locks and completion by URL kept). Task `kind`: `import_videos`.

| Field | Type | Rules |
|---|---|---|
| `videos` | `[{url, title?, minutes?}]` | 1–50. `url`: https YouTube video (`watch?v=`, `youtu.be/`, `/shorts/`, `/embed/`, `/live/`; a `list=` is ignored) or Vimeo (`vimeo.com/<id>`, `player.vimeo.com/video/<id>`); else `422 invalid_video_url`. The same video twice → `422 duplicate_video`. Vimeo needs `title` (`422 title_required`): its details aren't fetched. `title` 1–200, `minutes` > 0 and ≤ 600 |
| `confirm` | bool | As for playlists |

Links are stored in canonical form (`https://www.youtube.com/watch?v=<id>`,
`https://vimeo.com/<id>`) so completion matching by video URL works. YouTube titles/lengths you
didn't give are read with yt-dlp; a video that can't be read is still imported if you gave a
title (unknown length → FR-1.3 estimate), otherwise skipped with its reason (`private`,
`unavailable`, `timeout`…). No importable video → task fails `no_available_videos`.
**Response `202`:** as for `import-playlist`. Hand-made Vimeo lessons also work through
`POST /api/courses/{course_id}/lessons` (any https link plus `video_minutes`).

### `GET /api/tasks/{task_id}`
**Auth:** the task's owner only (`404` otherwise). Poll until `state` is `succeeded` or `failed`.

**Response `200`:** `TaskOut`
```json
{
  "id": "…", "kind": "import_playlist", "state": "succeeded",
  "result": {
    "playlist_id": "…", "course_id": "…", "title": "Python Tutorials",
    "imported": 10, "modules": 2, "source": "rule", "fallback_reason": null,
    "skipped": [{ "position": 10, "video_id": "…", "title": "[Private video]", "reason": "private" }],
    "summary": { "created": 10, "updated": 0, "kept_locked": 0, "completion_kept": 0, "removed": 0 }
  },
  "error": null, "created_at": "…", "finished_at": "…"
}
```
`state`: `queued` → `running` → `succeeded` | `failed`. On failure `error` is a readable message
and `result.error_code` one of `playlist_unavailable` (doesn't exist or isn't public),
`no_available_videos`, `timeout`, `fetch_failed`, `import_failed`; nothing is half-imported. A
task that stopped without finishing (for example, a server restart) is reported as `failed` with
`error: "Interrupted"`.
