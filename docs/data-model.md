# Data model

The backend stores everything in PostgreSQL 16 (SQLite for quick local runs and tests) through
async SQLAlchemy 2 models in `backend/app/models/`. Alembic migrations in
`backend/alembic/versions/` (`0001`–`0010`) create the schema; CI checks that the models and
migrations agree (`alembic check`). The frontend's **demo mode** keeps its own copy of the same
concepts in one localStorage document (`learnpath:atlas:v3`, `src/store.js`).

## Shape

```
users ─1:1─ learner_profiles
  │
  ├─< courses (owner_id) ─< modules ─< lessons ─1:1─ learning_path_nodes
  │      │                               │
  │      ├─< topics >──── lesson_topics ─┘          (many-to-many)
  │      ├─< playlists                              (imports; one active per course)
  │      └─< quizzes (created_by = a user) ─< quiz_questions
  │
  ├─< lesson_notes      (one per user per lesson)
  ├─< lesson_progress   (one per user per lesson)
  ├─< quiz_attempts ─< quiz_attempt_answers
  ├─< study_plans ─< plan_tasks          (a course plan, or one combined plan)
  │        └─< study_plan_courses        (the courses in a combined plan)
  ├─< study_sessions    (course / lesson SET NULL when those are deleted)
  ├─< activity_events
  ├─< background_tasks  (playlist imports, the one-time browser-data import)
  ├─< chat_conversations ─< chat_messages   (Shishpal; docs/shishpal.md)
  ├─< course_members >── courses            (tutor sharing, invite codes; docs/tutor-sharing.md)
  └─< password_reset_tokens   (hashed, single-use; docs/password-reset.md)

transcripts             (shared cache by YouTube video_id; no user, no personal data)
```

## Rules that matter

- **Ownership.** A course belongs to its `owner_id`. Notes, progress, attempts, plans, sessions
  and activity belong to a `user_id` even inside someone else's (shared) course, so every
  learner's work stays separate. Access checks live in `backend/app/api/access.py`.
- **Deletion cascades.** Every user-owned row references `users.id` (directly or through its
  parent) with `ON DELETE CASCADE`, which is what makes `DELETE /api/me` remove an account
  completely in one statement. Deleting a course removes its content and everyone's notes and
  progress in it; study sessions and activity events are kept with their course/lesson link
  cleared (`SET NULL`), so the logged minutes stay in the learner's history.
- **Idempotency.** Quiz attempts and study sessions carry a client `submission_key`, unique per
  user, so a retried request can't count twice.
- **Enumerations** are stored as strings with CHECK constraints (portable between PostgreSQL
  and SQLite), listed in the reference below.
- **Shared transcript cache.** `transcripts` is global, keyed by `video_id`. It only ever holds
  what YouTube returned. Transcripts a learner pastes or uploads are never written here.
- **Timestamps** are stored in UTC; local dates (streaks, plans, sessions) use the user's
  `timezone` and are stored as `DATE` columns where the PRD defines a local day.

## Table reference

Generated from the models by `backend/scripts/data_model_doc.py`; a unit test fails when it is
out of date. UUID columns appear as `CHAR(32)` (the portable type; native `UUID` on
PostgreSQL), JSON as `JSON` (`JSONB` on PostgreSQL).

<!-- generated: scripts/data_model_doc.py -->
### `activity_events`

| Column | Type | Null | Notes |
|---|---|---|---|
| `user_id` | CHAR(32) | no | → `users.id` ON DELETE CASCADE |
| `course_id` | CHAR(32) | yes | → `courses.id` ON DELETE SET NULL |
| `type` | VARCHAR(32) | no |  |
| `ref_id` | CHAR(32) | yes |  |
| `title` | VARCHAR(200) | no |  |
| `local_date` | DATE | no |  |
| `id` | CHAR(32) | no | PK |
| `created_at` | DATETIME | no |  |
| `updated_at` | DATETIME | no |  |

Constraints: `ck_activity_events_activity_type` check `activity_events.type IN ('lesson_completed', 'quiz_submitted', 'session_logged', 'plan_rescheduled')`

### `background_tasks`

| Column | Type | Null | Notes |
|---|---|---|---|
| `user_id` | CHAR(32) | no | → `users.id` ON DELETE CASCADE; indexed |
| `kind` | VARCHAR(64) | no |  |
| `state` | VARCHAR(32) | no |  |
| `result` | JSON | yes |  |
| `error` | TEXT | yes |  |
| `finished_at` | DATETIME | yes |  |
| `id` | CHAR(32) | no | PK |
| `created_at` | DATETIME | no |  |
| `updated_at` | DATETIME | no |  |

Constraints: `ck_background_tasks_task_state` check `background_tasks.state IN ('queued', 'running', 'succeeded', 'failed')`; unique index `uq_background_tasks_one_local_import` (user_id)

### `chat_conversations`

| Column | Type | Null | Notes |
|---|---|---|---|
| `user_id` | CHAR(32) | no | → `users.id` ON DELETE CASCADE |
| `title` | VARCHAR(120) | no |  |
| `id` | CHAR(32) | no | PK |
| `created_at` | DATETIME | no |  |
| `updated_at` | DATETIME | no |  |

### `chat_messages`

| Column | Type | Null | Notes |
|---|---|---|---|
| `conversation_id` | CHAR(32) | no | → `chat_conversations.id` ON DELETE CASCADE |
| `role` | VARCHAR(32) | no |  |
| `content` | TEXT | no |  |
| `source` | VARCHAR(32) | yes |  |
| `model` | VARCHAR(120) | yes |  |
| `fallback_reason` | VARCHAR(40) | yes |  |
| `id` | CHAR(32) | no | PK |
| `created_at` | DATETIME | no |  |
| `updated_at` | DATETIME | no |  |

Constraints: `ck_chat_messages_chat_role` check `chat_messages.role IN ('user', 'assistant')`; `ck_chat_messages_chat_source` check `chat_messages.source IN ('ai', 'fallback')`

### `course_members`

| Column | Type | Null | Notes |
|---|---|---|---|
| `course_id` | CHAR(32) | no | → `courses.id` ON DELETE CASCADE; indexed |
| `user_id` | CHAR(32) | no | → `users.id` ON DELETE CASCADE; indexed |
| `id` | CHAR(32) | no | PK |
| `created_at` | DATETIME | no |  |
| `updated_at` | DATETIME | no |  |

Constraints: `uq_course_members_course_id` unique (course_id, user_id)

### `courses`

| Column | Type | Null | Notes |
|---|---|---|---|
| `owner_id` | CHAR(32) | no | → `users.id` ON DELETE CASCADE; indexed |
| `title` | VARCHAR(200) | no |  |
| `subject` | VARCHAR(120) | no |  |
| `description` | TEXT | no |  |
| `level` | VARCHAR(32) | no |  |
| `prerequisites` | JSON | no |  |
| `is_shared` | BOOLEAN | no |  |
| `invite_code` | VARCHAR(16) | yes | unique |
| `color` | VARCHAR(20) | yes |  |
| `path_template` | JSON | yes |  |
| `path_source` | VARCHAR(16) | yes |  |
| `path_fallback_reason` | VARCHAR(40) | yes |  |
| `id` | CHAR(32) | no | PK |
| `created_at` | DATETIME | no |  |
| `updated_at` | DATETIME | no |  |

Constraints: `ck_courses_level` check `courses.level IN ('beginner', 'intermediate', 'advanced')`; `uq_courses_invite_code` unique (invite_code)

### `learner_profiles`

| Column | Type | Null | Notes |
|---|---|---|---|
| `user_id` | CHAR(32) | no | → `users.id` ON DELETE CASCADE; unique |
| `goal` | TEXT | no |  |
| `level` | VARCHAR(32) | no |  |
| `known_topics` | JSON | no |  |
| `weekly_minutes` | INTEGER | no |  |
| `availability` | JSON | no |  |
| `target_date` | DATE | yes |  |
| `daily_goal_minutes` | INTEGER | no |  |
| `show_practice_tasks` | BOOLEAN | no |  |
| `id` | CHAR(32) | no | PK |
| `created_at` | DATETIME | no |  |
| `updated_at` | DATETIME | no |  |

Constraints: `ck_learner_profiles_daily_goal_range` check `daily_goal_minutes BETWEEN 10 AND 240`; `ck_learner_profiles_level` check `learner_profiles.level IN ('beginner', 'intermediate', 'advanced')`; `ck_learner_profiles_weekly_minutes_positive` check `weekly_minutes >= 0`; `uq_learner_profiles_user_id` unique (user_id)

### `learning_path_nodes`

| Column | Type | Null | Notes |
|---|---|---|---|
| `course_id` | CHAR(32) | no | → `courses.id` ON DELETE CASCADE; indexed |
| `lesson_id` | CHAR(32) | no | → `lessons.id` ON DELETE CASCADE; unique |
| `path_position` | INTEGER | no |  |
| `prerequisite_lesson_ids` | JSON | no |  |
| `id` | CHAR(32) | no | PK |
| `created_at` | DATETIME | no |  |
| `updated_at` | DATETIME | no |  |

Constraints: `uq_learning_path_nodes_lesson_id` unique (lesson_id)

### `lesson_notes`

| Column | Type | Null | Notes |
|---|---|---|---|
| `lesson_id` | CHAR(32) | no | → `lessons.id` ON DELETE CASCADE; indexed |
| `user_id` | CHAR(32) | no | → `users.id` ON DELETE CASCADE; indexed |
| `summary` | TEXT | no |  |
| `key_concepts` | JSON | no |  |
| `takeaways` | JSON | no |  |
| `revision_notes` | TEXT | no |  |
| `practice_tasks` | JSON | no |  |
| `source` | VARCHAR(32) | no |  |
| `low_confidence` | BOOLEAN | no |  |
| `generated_at` | DATETIME | yes |  |
| `edited_at` | DATETIME | yes |  |
| `is_edited` | BOOLEAN | no |  |
| `version` | INTEGER | no |  |
| `previous_version` | JSON | yes |  |
| `id` | CHAR(32) | no | PK |
| `created_at` | DATETIME | no |  |
| `updated_at` | DATETIME | no |  |

Constraints: `ck_lesson_notes_notes_source` check `lesson_notes.source IN ('sample', 'ai', 'manual')`; `uq_lesson_notes_owner` unique (lesson_id, user_id)

### `lesson_progress`

| Column | Type | Null | Notes |
|---|---|---|---|
| `user_id` | CHAR(32) | no | → `users.id` ON DELETE CASCADE; indexed |
| `lesson_id` | CHAR(32) | no | → `lessons.id` ON DELETE CASCADE; indexed |
| `status` | VARCHAR(32) | no |  |
| `previous_status` | VARCHAR(32) | yes |  |
| `suggested_skip` | BOOLEAN | no |  |
| `completed_at` | DATETIME | yes |  |
| `completed_on` | DATE | yes |  |
| `id` | CHAR(32) | no | PK |
| `created_at` | DATETIME | no |  |
| `updated_at` | DATETIME | no |  |

Constraints: `ck_lesson_progress_lesson_status` check `lesson_progress.status IN ('not-started', 'in-progress', 'completed', 'skipped')`; `uq_lesson_progress_user` unique (user_id, lesson_id)

### `lesson_topics`

| Column | Type | Null | Notes |
|---|---|---|---|
| `lesson_id` | CHAR(32) | no | PK; → `lessons.id` ON DELETE CASCADE |
| `topic_id` | CHAR(32) | no | PK; → `topics.id` ON DELETE CASCADE; indexed |

### `lessons`

| Column | Type | Null | Notes |
|---|---|---|---|
| `course_id` | CHAR(32) | no | → `courses.id` ON DELETE CASCADE; indexed |
| `module_id` | CHAR(32) | no | → `modules.id` ON DELETE CASCADE; indexed |
| `title` | VARCHAR(200) | no |  |
| `video_url` | VARCHAR(500) | yes |  |
| `video_minutes` | FLOAT | yes |  |
| `duration_minutes` | FLOAT | no |  |
| `duration_unknown` | BOOLEAN | no |  |
| `has_practice` | BOOLEAN | no |  |
| `objectives` | JSON | no |  |
| `description` | TEXT | no |  |
| `position` | INTEGER | no |  |
| `locked` | BOOLEAN | no |  |
| `sample` | BOOLEAN | no |  |
| `id` | CHAR(32) | no | PK |
| `created_at` | DATETIME | no |  |
| `updated_at` | DATETIME | no |  |

Constraints: `ck_lessons_duration_minutes` check `duration_minutes >= 0`; `ck_lessons_video_minutes` check `video_minutes IS NULL OR video_minutes >= 0`

### `modules`

| Column | Type | Null | Notes |
|---|---|---|---|
| `course_id` | CHAR(32) | no | → `courses.id` ON DELETE CASCADE; indexed |
| `title` | VARCHAR(200) | no |  |
| `position` | INTEGER | no |  |
| `locked` | BOOLEAN | no |  |
| `id` | CHAR(32) | no | PK |
| `created_at` | DATETIME | no |  |
| `updated_at` | DATETIME | no |  |

### `password_reset_tokens`

| Column | Type | Null | Notes |
|---|---|---|---|
| `user_id` | CHAR(32) | no | → `users.id` ON DELETE CASCADE; indexed |
| `token_hash` | VARCHAR(64) | no | unique |
| `expires_at` | DATETIME | no |  |
| `used_at` | DATETIME | yes |  |
| `id` | CHAR(32) | no | PK |
| `created_at` | DATETIME | no |  |
| `updated_at` | DATETIME | no |  |

Constraints: `uq_password_reset_tokens_token_hash` unique (token_hash)

### `plan_tasks`

| Column | Type | Null | Notes |
|---|---|---|---|
| `plan_id` | CHAR(32) | no | → `study_plans.id` ON DELETE CASCADE |
| `date` | DATE | no |  |
| `lesson_id` | CHAR(32) | yes | → `lessons.id` ON DELETE CASCADE |
| `revision_topic_id` | CHAR(32) | yes | → `topics.id` ON DELETE CASCADE |
| `title` | VARCHAR(200) | no |  |
| `planned_minutes` | FLOAT | no |  |
| `status` | VARCHAR(32) | no |  |
| `long_session` | BOOLEAN | no |  |
| `position` | INTEGER | no |  |
| `id` | CHAR(32) | no | PK |
| `created_at` | DATETIME | no |  |
| `updated_at` | DATETIME | no |  |

Constraints: `ck_plan_tasks_has_target` check `lesson_id IS NOT NULL OR revision_topic_id IS NOT NULL`; `ck_plan_tasks_plan_task_status` check `plan_tasks.status IN ('planned', 'done', 'missed', 'skipped')`; `ck_plan_tasks_planned_minutes_positive` check `planned_minutes > 0`

### `playlists`

| Column | Type | Null | Notes |
|---|---|---|---|
| `course_id` | CHAR(32) | no | → `courses.id` ON DELETE CASCADE; indexed |
| `source_url` | VARCHAR(500) | no |  |
| `title` | VARCHAR(200) | no |  |
| `import_status` | VARCHAR(32) | no |  |
| `error` | TEXT | yes |  |
| `task_id` | CHAR(32) | yes | → `background_tasks.id` ON DELETE SET NULL |
| `videos` | JSON | no |  |
| `skipped` | JSON | no |  |
| `id` | CHAR(32) | no | PK |
| `created_at` | DATETIME | no |  |
| `updated_at` | DATETIME | no |  |

Constraints: `ck_playlists_import_status` check `playlists.import_status IN ('pending', 'processing', 'completed', 'failed')`; unique index `uq_playlists_one_active_import` (course_id)

### `quiz_attempt_answers`

| Column | Type | Null | Notes |
|---|---|---|---|
| `attempt_id` | CHAR(32) | no | → `quiz_attempts.id` ON DELETE CASCADE; indexed |
| `question_id` | CHAR(32) | no | → `quiz_questions.id` ON DELETE CASCADE |
| `topic_id` | CHAR(32) | yes | → `topics.id` ON DELETE SET NULL; indexed |
| `selected` | VARCHAR(500) | yes |  |
| `is_correct` | BOOLEAN | no |  |
| `id` | CHAR(32) | no | PK |

### `quiz_attempts`

| Column | Type | Null | Notes |
|---|---|---|---|
| `quiz_id` | CHAR(32) | no | → `quizzes.id` ON DELETE CASCADE; indexed |
| `user_id` | CHAR(32) | no | → `users.id` ON DELETE CASCADE |
| `course_id` | CHAR(32) | no | → `courses.id` ON DELETE CASCADE; indexed |
| `submission_key` | CHAR(32) | no |  |
| `score` | INTEGER | no |  |
| `correct` | INTEGER | no |  |
| `total` | INTEGER | no |  |
| `difficulty` | INTEGER | no |  |
| `topic_results` | JSON | no |  |
| `completed_at` | DATETIME | no |  |
| `local_date` | DATE | no |  |
| `id` | CHAR(32) | no | PK |
| `created_at` | DATETIME | no |  |
| `updated_at` | DATETIME | no |  |

Constraints: `ck_quiz_attempts_score_range` check `score BETWEEN 0 AND 100`; `uq_quiz_attempts_submission` unique (user_id, submission_key)

### `quiz_questions`

| Column | Type | Null | Notes |
|---|---|---|---|
| `quiz_id` | CHAR(32) | no | → `quizzes.id` ON DELETE CASCADE; indexed |
| `position` | INTEGER | no |  |
| `type` | VARCHAR(32) | no |  |
| `prompt` | TEXT | no |  |
| `options` | JSON | no |  |
| `correct_answer` | VARCHAR(500) | no |  |
| `explanation` | TEXT | no |  |
| `topic_id` | CHAR(32) | yes | → `topics.id` ON DELETE SET NULL; indexed |
| `difficulty` | INTEGER | no |  |
| `source_lesson_id` | CHAR(32) | yes | → `lessons.id` ON DELETE SET NULL |
| `id` | CHAR(32) | no | PK |
| `created_at` | DATETIME | no |  |
| `updated_at` | DATETIME | no |  |

Constraints: `ck_quiz_questions_difficulty_range` check `difficulty BETWEEN 1 AND 3`; `ck_quiz_questions_question_type` check `quiz_questions.type IN ('mcq', 'true-false', 'short-answer')`

### `quizzes`

| Column | Type | Null | Notes |
|---|---|---|---|
| `course_id` | CHAR(32) | no | → `courses.id` ON DELETE CASCADE; indexed |
| `created_by` | CHAR(32) | no | → `users.id` ON DELETE CASCADE |
| `scope` | VARCHAR(32) | no |  |
| `lesson_id` | CHAR(32) | yes | → `lessons.id` ON DELETE SET NULL |
| `module_id` | CHAR(32) | yes | → `modules.id` ON DELETE SET NULL |
| `topic_id` | CHAR(32) | yes | → `topics.id` ON DELETE SET NULL |
| `title` | VARCHAR(200) | no |  |
| `difficulty` | INTEGER | no |  |
| `source` | VARCHAR(32) | no |  |
| `id` | CHAR(32) | no | PK |
| `created_at` | DATETIME | no |  |
| `updated_at` | DATETIME | no |  |

Constraints: `ck_quizzes_difficulty_range` check `difficulty BETWEEN 1 AND 3`; `ck_quizzes_quiz_scope` check `quizzes.scope IN ('lesson', 'module', 'topic', 'adaptive')`; `ck_quizzes_quiz_source` check `quizzes.source IN ('sample', 'ai', 'manual')`

### `study_plan_courses`

| Column | Type | Null | Notes |
|---|---|---|---|
| `plan_id` | CHAR(32) | no | → `study_plans.id` ON DELETE CASCADE; indexed |
| `course_id` | CHAR(32) | no | → `courses.id` ON DELETE CASCADE; indexed |
| `user_id` | CHAR(32) | no | → `users.id` ON DELETE CASCADE |
| `position` | INTEGER | no |  |
| `id` | CHAR(32) | no | PK |
| `created_at` | DATETIME | no |  |
| `updated_at` | DATETIME | no |  |

Constraints: `uq_study_plan_courses_user_course` unique (user_id, course_id)

### `study_plans`

| Column | Type | Null | Notes |
|---|---|---|---|
| `user_id` | CHAR(32) | no | → `users.id` ON DELETE CASCADE |
| `course_id` | CHAR(32) | yes | → `courses.id` ON DELETE CASCADE; indexed |
| `course_mode` | VARCHAR(16) | no |  |
| `start_date` | DATE | no |  |
| `deadline` | DATE | no |  |
| `availability` | JSON | no |  |
| `health` | VARCHAR(32) | no |  |
| `shortfall_minutes` | FLOAT | no |  |
| `finish_date` | DATE | yes |  |
| `generated_at` | DATETIME | no |  |
| `id` | CHAR(32) | no | PK |
| `created_at` | DATETIME | no |  |
| `updated_at` | DATETIME | no |  |

Constraints: `ck_study_plans_deadline_after_start` check `deadline >= start_date`; `ck_study_plans_plan_health` check `study_plans.health IN ('on-track', 'at-risk', 'behind')`; `uq_study_plans_user_course` unique (user_id, course_id); unique index `uq_study_plans_one_combined` (user_id)

### `study_sessions`

| Column | Type | Null | Notes |
|---|---|---|---|
| `user_id` | CHAR(32) | no | → `users.id` ON DELETE CASCADE |
| `course_id` | CHAR(32) | yes | → `courses.id` ON DELETE SET NULL; indexed |
| `lesson_id` | CHAR(32) | yes | → `lessons.id` ON DELETE SET NULL |
| `date` | DATE | no |  |
| `minutes` | FLOAT | no |  |
| `source` | VARCHAR(32) | no |  |
| `submission_key` | CHAR(32) | yes |  |
| `id` | CHAR(32) | no | PK |
| `created_at` | DATETIME | no |  |
| `updated_at` | DATETIME | no |  |

Constraints: `ck_study_sessions_minutes_range` check `minutes >= 1 AND minutes <= 1440`; `ck_study_sessions_session_source` check `study_sessions.source IN ('timer', 'manual')`; `uq_study_sessions_submission` unique (user_id, submission_key)

### `topics`

| Column | Type | Null | Notes |
|---|---|---|---|
| `course_id` | CHAR(32) | no | → `courses.id` ON DELETE CASCADE; indexed |
| `name` | VARCHAR(120) | no |  |
| `id` | CHAR(32) | no | PK |
| `created_at` | DATETIME | no |  |
| `updated_at` | DATETIME | no |  |

Constraints: `uq_topics_course_name` unique (course_id, name)

### `transcripts`

| Column | Type | Null | Notes |
|---|---|---|---|
| `video_id` | VARCHAR(64) | no | unique; indexed |
| `language` | VARCHAR(16) | yes |  |
| `text` | TEXT | yes |  |
| `status` | VARCHAR(32) | no |  |
| `error` | TEXT | yes |  |
| `fetched_at` | DATETIME | no |  |
| `id` | CHAR(32) | no | PK |
| `created_at` | DATETIME | no |  |
| `updated_at` | DATETIME | no |  |

Constraints: `ck_transcripts_transcript_status` check `transcripts.status IN ('available', 'unavailable', 'disabled', 'error')`; unique index `ix_transcripts_video_id` (video_id)

### `users`

| Column | Type | Null | Notes |
|---|---|---|---|
| `name` | VARCHAR(120) | no |  |
| `email` | VARCHAR(254) | no | unique; indexed |
| `hashed_password` | VARCHAR(255) | no |  |
| `role` | VARCHAR(32) | no |  |
| `timezone` | VARCHAR(64) | no |  |
| `is_active` | BOOLEAN | no |  |
| `password_changed_at` | DATETIME | yes |  |
| `id` | CHAR(32) | no | PK |
| `created_at` | DATETIME | no |  |
| `updated_at` | DATETIME | no |  |

Constraints: `ck_users_role` check `users.role IN ('learner', 'tutor')`; unique index `ix_users_email` (email)
<!-- /generated -->
