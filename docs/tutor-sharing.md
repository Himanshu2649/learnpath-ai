# Tutor sharing with invite codes (Option B)

Status: **deployed to staging** (`653bfef`, migration `0011`, 2026-12-07). Learner side
staging-verified; tutor side covered by automated tests (staging check pending an operator
`set_role`). The option comparison (A: no sharing at launch / B: invite codes) is in
`docs/phase-a-progress.md`; B was chosen.

## In one paragraph

A **tutor** can share a course they own. Sharing gives the course an **invite code**. A learner
who types that code becomes a **member**: the course appears in their list, they can read all
of it and track **their own** progress, notes, quizzes and plans in it, but can't change its
content. Nobody else can see it. Before this change a shared course was visible to *every*
learner (audit BUG-1 / S1); that is gone.

## Who can do what

| Who | See the course | Change content | Own progress, notes, quizzes, plans | Sharing settings |
|---|---|---|---|---|
| Owner (tutor or learner) | ✅ | ✅ | ✅ | tutor only |
| Member, while the course is shared | ✅ | ❌ `403` | ✅ | ❌ `403` |
| Member, while sharing is off | ❌ `404` | ❌ | ❌ (kept, comes back when shared again) | ❌ |
| Anyone else | ❌ `404` | ❌ `404` | ❌ | ❌ `404` |

`404` (not `403`) for strangers, so a course ID can't be confirmed to exist. Rules live in
`backend/app/api/access.py` (`readable_by`, `get_course`) and apply to every course, module,
lesson, notes, quiz, progress and planner endpoint. Joined courses count as "your courses" for
the progress summary, combined study plans and Shishpal's context (`my_course_ids`).

**Roles.** Every sign-up is a learner. The tutor role is granted only by an operator with
database access: `python -m scripts.set_role <email> tutor` (`backend/scripts/set_role.py`).
A learner who tries to share gets `403 Only tutors can share a course with learners`.

## Invite codes

- 12 characters from `ABCDEFGHJKMNPQRSTVWXYZ23456789` (no look-alikes 0/O, 1/I/L, U):
  about 59 bits. Shown as `XXXX-XXXX-XXXX` (`backend/app/services/invite_codes.py`).
- Typed codes are normalised: case, spaces and dashes don't matter.
- Stored in `courses.invite_code` (unique, null when not shared).
- **Sharing on** → a fresh code. **New code** → the old one stops working at once; existing
  members keep access. **Sharing off** → the code is removed (a later "on" makes a new one);
  members are kept but lose access until sharing is on again.
- **Guessing:** `POST /api/courses/join` allows `JOIN_MAX_PER_USER` (20) attempts per learner per
  `JOIN_WINDOW_SECONDS` (1 h), then `429`. Unknown, replaced and unshared codes all get the same
  `404 invite_not_found`.

## API

| Method | Path | Who | Result |
|---|---|---|---|
| `POST` | `/api/courses` with `"is_shared": true` | tutor | course created with a code |
| `PATCH` | `/api/courses/{id}` `{"is_shared": true\|false}` | tutor owner | sharing on (new code) / off (code removed) |
| `GET` | `/api/courses/{id}/sharing` | owner | `{is_shared, invite_code: "XXXX-XXXX-XXXX"\|null, member_count}` |
| `POST` | `/api/courses/{id}/sharing/new-code` | owner | new code; `409 not_shared` if sharing is off |
| `POST` | `/api/courses/join` `{"code": "…"}` | any signed-in user | `{course_id, title, already_member}`; `404 invite_not_found`; `429` over the limit; the owner gets `already_member: true` |
| `DELETE` | `/api/courses/{id}/membership` | member | `204`; `409 owner_cannot_leave` for the owner; `404 not_a_member` |

Full contracts: `docs/api-contracts.md` → *Sharing (invite codes)*.

**Privacy by design:** the tutor sees only the **number** of members, never their names, emails,
progress, notes, quiz results or conversations.

## Frontend (connected mode only)

- **Owner's course page** (`src/views.js` `sharingPanel`, `src/sharing-actions.js`): "Share with
  learners"; while shared, the code with **Copy**, the member count, **New code** and
  **Stop sharing** (both confirm first).
- **Course list:** **Join with a code** opens a dialog; the server's message is shown for an
  unknown code or the rate limit.
- **Member's course page:** a read-only notice and **Leave course** (confirms; progress kept).
- The demo (no backend) has no sharing.

## Data and migration `0011`

- New table `course_members (id, course_id → courses ON DELETE CASCADE, user_id → users ON
  DELETE CASCADE, created_at, updated_at, UNIQUE(course_id, user_id))`, indexed on both keys.
- New column `courses.invite_code VARCHAR(16) NULL UNIQUE`.
- **Backfill, so nobody lost access:** every course already shared got a code, and every learner
  who had used it (lesson progress, or a study plan containing it) became a member. Owners are
  never members of their own course.
- Additive: code from before `0011` runs on a `0011` database. `downgrade` drops the table and
  column (memberships and codes are lost; sharing becomes global again with the old code).
- Applied to staging Neon on 2026-12-07 after backup branch `backup-pre-0011-2026-12-07`;
  shared courses without a code afterwards: 0.

## Deletion and export

- Deleting the **course** deletes its memberships, and with its lessons the members' progress,
  notes, quiz attempts and planned tasks in it (cascade). Study-time logs are kept, unlinked.
  When the course has members, the tutor's delete dialog says how many learners lose their
  progress, notes and quiz results in it.
- Deleting a **learner account** deletes their memberships.
- **Download my data** includes `course_memberships`.

## Tests

- `backend/tests/integration/test_invite_codes.py`: share/join/leave, normalisation, new code,
  stop sharing, limits, member read-only, owner rules, isolation.
- `backend/tests/integration/test_migrations.py::test_0011_keeps_learners_of_shared_courses_as_members`.
- Course, lesson, notes, quiz, progress, planner and security-matrix tests use `join()` from
  `backend/tests/conftest.py` for members.
- Staging (2026-12-07): learner-side API checks and a headless-Chrome join-dialog check passed;
  the tutor-side staging run is recorded in `docs/master-completion-plan.md` once done.
