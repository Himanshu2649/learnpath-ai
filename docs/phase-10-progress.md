# Phase 10 progress checklist — frontend ↔ backend integration

Kept current while working so a session can resume safely after an interruption. Each subphase
stops for review. Nothing is merged into `main` or deployed; GitHub Pages stays on the demo.

## Ground rules (from the request)
- Keep the existing design, layout, navigation, animations and responsive behaviour.
- `VITE_API_URL` unset → today's standalone demo (localStorage), unchanged.
- Connected mode: the database is the source of truth; a failed write is shown, never saved
  to localStorage instead.
- No secrets in frontend code or `VITE_*` variables. No new runtime dependencies.

## Findings before starting
- The frontend is Bootstrap 5 + plain ES modules + Vite (core PRD track). There is **no React
  dashboard** in the repository (React is the PRD's optional extended track), so there is
  nothing React to preserve and none will be built without a separate decision.
- No frontend lint tool is configured (`package.json` has `test` and `build` only).
- Baseline: `npm test` 55/55 pass; `npm run build` succeeds (pre-existing chunk-size warning
  from three.js).

## Phase 9 hand-off
- [x] Phase 9 committed `df5d012` on `feature/backend`, pushed; `main` untouched (`77f97c7`)
- [x] GitHub Actions run 46296511113 on `df5d012`: test, docker, compose all green

## Phase 10A — API client and environment configuration
- [x] `src/api/config.js` — mode (demo / connected) from `VITE_API_URL`
- [x] `src/api/errors.js` — `ApiError`, kinds for 401/403/404/409/422/429/502/network/timeout
- [x] `src/api/client.js` — fetch wrapper: base URL, JSON, bearer token hook, timeouts,
      cancellation, error parsing, no automatic retries of writes
- [x] `src/api/mappers.js` — backend ↔ frontend field names (§6 of the integration plan)
- [x] `.env.example` (frontend) documenting `VITE_API_URL` only
- [x] Unit tests (fake fetch) + live tests against a real local FastAPI on a throwaway DB (6/6)
- [x] Secret scan of `src/` and the production build
- [x] `npm test` 81/81, `npm run build` OK; no existing frontend file changed (demo identical)
- [x] Report delivered — WAITING for approval before 10B (10A not committed)

## Later subphases (not started)
- [ ] 10B Authentication and profile
- [ ] 10C Courses and learning paths (F1)
- [ ] 10D Smart notes (F2)
- [ ] 10E Progress and streaks (F3)
- [ ] 10F Quizzes and weak topics (F4)
- [ ] 10G Study planner (F5)
- [ ] 10H localStorage migration
- [ ] 10I Integration testing

## How to test 10A yourself
1. Frontend unit tests (no server): `npm test` → 81 pass (the 6 live tests are skipped).
2. Start a throwaway backend (separate database, mock AI, random secret) in one terminal:
   ```bash
   cd backend
   export DATABASE_URL=sqlite+aiosqlite:///./phase10-try.db AI_PROVIDER=mock \
          JWT_SECRET=$(python3 -c "import secrets;print(secrets.token_urlsafe(48))") \
          CORS_ORIGINS=http://localhost:5173
   uv run alembic upgrade head && uv run uvicorn app.main:app --port 8010
   ```
3. In another terminal, from the repository root:
   `LEARNPATH_LIVE_API=http://localhost:8010 node --test tests/api-live.test.js` → 6 pass.
4. Try a failure yourself: stop the backend (Ctrl-C) and run step 3 again → the health test
   fails with kind `network`, exactly what the app will show as "We couldn't reach…".
5. Delete `backend/phase10-try.db` afterwards (it's git-ignored anyway).
6. Demo mode: `npm run dev` with no `.env.local` → the app is exactly as before.
