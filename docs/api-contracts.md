# LearnPath AI API contracts

PRD PST_PD_168 v0.3, §15 ("document request and response schemas, validation rules, error formats,
and authentication requirements in docs/api-contracts.md"). This file grows phase by phase;
the live, always-current version is the Swagger UI at `http://localhost:8000/docs`.

| Phase | Endpoints documented |
|---|---|
| 1 | Conventions, errors, auth (`/api/auth/register`, `/api/auth/login`), `/api/health` |
| 2 | Profile, courses, modules, lessons (incl. access rules) |
| 3–6 | *(added as each phase is built)* |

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
| 409 | `conflict`, `email_taken`, `prerequisite_order`, `prerequisites_incomplete`, `lesson_skipped` | Duplicate resource, double submission, or a state rule (see each endpoint) |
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

---

## Access rules for courses, modules and lessons

Enforced on the server for every endpoint below (`app/api/access.py`):

| Caller | Read | Edit content (course, modules, lessons) | Change own lesson `status` |
|---|---|---|---|
| Course owner (learner or tutor) | ✅ | ✅ | ✅ |
| Anyone, when a **tutor** has set `is_shared: true` | ✅ (`access: "shared"`) | `403 forbidden` | ✅ (own progress only) |
| Anyone else | `404 not_found` | `404 not_found` | `404 not_found` |

- Only users with role `tutor` can set `is_shared: true` (`403` otherwise).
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

**Response `200`:** `ProfileOut`. **Errors:** `401`, `422`.

---

## Courses

### `GET /api/courses`
**Auth:** logged in. Lists courses **you own** plus courses **tutors have shared**, newest
change first.

| Query | Type | Meaning |
|---|---|---|
| `q` | string ≤ 100 | Case-insensitive search in title and description (`%`, `_` are literal) |
| `level` | level | Exact level |
| `subject` | string ≤ 120 | Exact subject, case-insensitive |

**Response `200`:** `CourseSummary[]`

```json
[{
  "id": "…", "owner_id": "…", "title": "JavaScript Foundations", "subject": "Web development",
  "description": "Learn JS from scratch", "level": "beginner",
  "prerequisites": ["Basic HTML"], "is_shared": false, "access": "owner",
  "module_count": 4, "lesson_count": 12,
  "created_at": "2026-11-29T10:15:00Z", "updated_at": "2026-11-29T10:20:00Z"
}]
```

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

**Response `201`:** `CourseDetail` (a `CourseSummary` plus `modules: []`).
**Errors:** `403` (non-tutor sharing), `422`.

### `GET /api/courses/{course_id}`
**Auth:** owner or shared. **Response `200`:** `CourseDetail`, with modules in order and each
module's lessons in order, showing **your** lesson status:

```json
{
  "...CourseSummary fields": "…",
  "modules": [{
    "id": "…", "title": "The foundations", "position": 0, "locked": false,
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

**`prerequisite_ids` rules (FR-1.4):** each must be another lesson of this course that comes
earlier in the path. Errors are `422` with `details[0].type` = `self_prerequisite`,
`unknown_lesson`, or `prerequisite_after_lesson`.

**Status rules:**

| Change | Rule |
|---|---|
| → `completed` | Every prerequisite must be `completed` or `skipped` for you, else `409 prerequisites_incomplete` (`details` = pending lesson IDs). A skipped lesson must be un-skipped first (`409 lesson_skipped`). Records `completed_at`, adds a `lesson_completed` activity event (F3 history and active day, learner's local date), and marks matching plan tasks `done` (FR-5.7). Repeating it changes nothing. |
| → `skipped` | "Skip — I already know this" (FR-5.5); reversible by sending any other status. Skipped lessons are excluded from completion % (Phase 3). |
| `completed` → other | Clears `completed_at`. |

**Response `200`:** `LessonOut` (with your status). **Errors:** `403`, `404`, `409`, `422`.

### `DELETE /api/lessons/{lesson_id}`
*Added for FR-1.7; not in the PRD §15 table.* **Auth:** owner. Other lessons' prerequisite
links to it are removed; positions are renumbered.

**Response `204`.** **Errors:** `403`, `404`.
