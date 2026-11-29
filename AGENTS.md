# LearnPath AI (PST_PD_168) — Codex instructions

## Source of truth
Read `docs/reference/LearnPath-AI-PRD-v0.3.pdf` and `docs/reference/learnpath_prd_extracted.txt` before implementing features or business rules. If they conflict, follow the PDF. Never invent PRD requirements.

## Immediate goal
Deliver a distinctive, responsive, genuinely functional **frontend-only** four-week core demonstration quickly. Prioritize an end-to-end experience, then complete all core features. Do not delay for extensive research or multiple concept approvals.

## Scope
- F1: rule-based sample learning paths with learner goals, known-topic skips, editable modules and lessons, prerequisites, preservation of locked edits.
- F2: sample notes and summaries, editable and persistent; no-transcript fallback.
- F3: course progress, study timer/manual logs, study time, goals, streaks and seven-day activity.
- F4: real client-side question scoring, topic-wise classification, weak-topic revision recommendations, attempt history.
- F5: deterministic daily/weekly scheduling, availability/deadline validation, skipped lessons, rescheduling and recalculation without losing completed tasks.
- Course CRUD and all core user journeys; loading, empty, error and validation states; responsive layouts.
- Use localStorage, seeded realistic sample data and pure functions for business rules. No real AI claims.

## Explicit exclusions for now
No backend, FastAPI, PostgreSQL, real authentication, live YouTube playlist ingestion, transcript extraction, AI APIs, payment integrations or server infrastructure.

## Tech
Respect the PRD core frontend requirement: HTML, CSS, JavaScript, Bootstrap 5. Vite, ES modules and Vitest are acceptable development conveniences. Heavily customize Bootstrap's appearance to avoid template-like UI. Discuss any shift to a different stack rather than changing silently.

## Design
Original editorial learning workspace (working concept: "Learning Atlas"). Strong hierarchy and typography, restrained palette, purposeful animation and exceptional mobile usability. Avoid generic AI dashboard aesthetics, dead buttons, meaningless chart tiles, ungrounded claims and excessive gradients/glassmorphism.

## Verification
Use Playwright and Chrome DevTools MCP where available to verify visible behavior and responsive layout at 320px, 390px, 768px, and 1440px. Test pure calculation functions against PRD definitions. Confirm no errors, persistence across refresh, accessibility and reduced-motion behavior. If a tool is unavailable, keep building and report the limitation.

## Work habits
Proceed in small working phases and build immediately. Never claim untested features work. Keep an honest list of completed, partial and missing capabilities. Preserve working existing code when possible. Do not push or deploy without explicit approval. Run the frontend development server and report the localhost URL.
