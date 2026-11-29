# Phase 9 progress checklist

Kept up to date while working, so the session can resume safely after an interruption.
Last verified state is at the bottom of each item. Nothing here is committed until approved.

## Phase 8 hand-off
- [x] Phase 8 committed `cef0480` and pushed to `origin/feature/backend` (main untouched)
- [x] GitHub Actions run 46278996677 on `cef0480`: both jobs success (lint, migrations, PG tests, coverage, SQLite tests; Docker build + production start + non-root check). No CI fixes needed

## Phase 9 items
- [x] 1. FR-4.1 AI-written module/topic quizzes (adaptive-quiz use_ai; notes + cached transcripts; fallback = selection; tests in test_generation.py)
- [x] 2. FR-5.6 plan flagged for recalculation (pure `plan_staleness`; PlanOut.needs_recalculation + reasons; CourseDetail.plan_needs_recalculation; generate/regenerate flags now precise)
- [x] 3. Display name via `PUT /api/me/profile` (optional `name`; tests in test_profile.py)
- [x] 4. Combined plan (approved design): POST/GET /api/study-plans, course_id NULL + course_ids, one per learner (partial unique index), shared capacity, skip/revision/complete work across courses; tests in test_planner.py
- [x] 5. POST /api/courses/{id}/import-videos (YouTube + Vimeo w/ title; reuses playlist worker; tests test_video_imports.py) + manual Vimeo lessons tested
- [x] 6. Persistent course colours (courses.color, palette sage/lavender/peach, frontend cycling rule; migration 0006)
- [x] 7. POST /api/me/import-local-data (dry_run, one-time via partial unique index in 0006, all-or-nothing; pure mapper services/local_import.py; fixture from createSeed(); tests test_local_import.py ×2)

## Wrap-up
- [x] Tests for every item: 842 passed on SQLite and on PostgreSQL 16.2 (`-W error`)
- [x] Ruff clean; migrations upgrade/check/downgrade/upgrade on SQLite and PostgreSQL (downgrade with a combined plan present); dev.db migrated to 0006 (backup in scratchpad)
- [x] docs: api-contracts, prd-traceability, frontend-integration-plan, README
- [x] Final report delivered — WAITING for approval before committing Phase 9 (nothing committed)

## Phase 9b — combined-plan safeguards (approved: "Move with history")
- [x] Join table `study_plan_courses` (UNIQUE user+course) + `study_plans.course_mode`; 0006 rewritten (never committed/deployed), backfill for existing plans; dev.db downgraded with the old 0006 first (backup in scratchpad)
- [x] Routes: single plan refuses courses in the combined plan; combined: ownership per course, 409 / exclude / move_existing_plans; DELETE plan
- [x] Course deletion re-plans or removes affected combined plans; new courses flagged (`new_courses`); unshared courses hidden but kept
- [x] Migration bug found by the new backfill test (SQLite returns UUID text) and fixed
- [x] Tests: planner safeguards, migration backfill/downgrade
- [x] Docs: api-contracts, prd-traceability, frontend-integration-plan
- [x] Final: 854 passed on SQLite and PostgreSQL; PG backfill/uniqueness/downgrade verified with data; dev.db → 0006. WAITING for approval to commit

## Final verification before the Phase 9 commit (2026-11-30)
- [x] 0006 confirmed never committed/pushed/deployed (untracked; in no local or remote branch; backend never deployed)
- [x] Simultaneous-edit test added (`test_simultaneous_plan_edits_get_a_clean_409`, combined + single). It found a real bug: the unique violation surfaced at flush, outside the commit-only `try` → 500. Fixed with `_race_safe()` around the whole write
- [x] Compose job added to CI (`compose`: stack up, migrate exit 0 at 0006, health, register → full restart → login)
- [x] 856 passed on SQLite (99.54 %) and PostgreSQL 16.2 (99.40 %); services 100 %; Ruff clean; migrations round-trip on both
- [x] Staged files scanned: no .env/db/coverage files, no key patterns, no real .env values; frontend unchanged
- [x] Committed `df5d012`, pushed feature/backend only (main still `77f97c7`); GitHub Actions run 46296511113: test, docker and compose jobs all green
