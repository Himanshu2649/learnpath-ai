# Full database restore rehearsal (isolated Neon branch)

Goal: prove that LearnPath can be brought back from a backup, and measure how long it takes,
**without touching staging**. Everything happens on a new, throwaway Neon branch made from the
backup, with the app running **on your computer** (mock AI, email off). Staging's database,
Render, Cloudflare and the backup branch itself are never written to.

Status: **prepared 2026-12-07, not yet run.** Needs your Neon dashboard (steps 1 and 8) and the
connection string, which only you handle.

| What | Value |
|---|---|
| Backup to restore | Neon branch `backup-pre-0011-2026-12-07` (staging as of 2026-12-07, revision `0010`) |
| Rehearsal branch | `restore-rehearsal-2026-12-07` (created from the backup, deleted at the end) |
| App | current `feature/backend` code, run locally on port 8077, `AI_PROVIDER=mock`, `EMAIL_PROVIDER=none` |
| Cost | none (Neon free plan: one extra branch for under an hour) |

Use the **direct** connection string (connection pooling off), rewritten for the app:
`postgresql+asyncpg://ROLE:PASSWORD@HOST/learnpath?ssl=require` (`docs/deployment.md` Step 2).
Paste it only into `read -s`; never into a file, chat or command line.

## Steps

**1. Restore (Neon dashboard).** Write down the time (T0). Neon → project `learnpath-staging` →
**Branches → Create branch** → name `restore-rehearsal-2026-12-07` → parent
**`backup-pre-0011-2026-12-07`** → **Current point in time (head)** → Create. Copy its direct
connection string.

**2. The restored data equals the backup** (read-only on both):
```bash
cd backend
SECRET=$(python3 -c "import secrets;print(secrets.token_urlsafe(48))")
read -s DB_URL          # the BACKUP branch's URL
DATABASE_URL="$DB_URL" JWT_SECRET="$SECRET" AI_PROVIDER=mock uv run python -m scripts.verify_restore > /tmp/rr-backup.txt
read -s DB_URL          # the REHEARSAL branch's URL
DATABASE_URL="$DB_URL" JWT_SECRET="$SECRET" AI_PROVIDER=mock uv run python -m scripts.verify_restore > /tmp/rr-restored.txt
diff /tmp/rr-backup.txt /tmp/rr-restored.txt && echo IDENTICAL
```
Expected: `IDENTICAL`, `alembic_version: 0010`. Keep `DB_URL` = rehearsal URL from here on.

**3. Bring the restored database to the current code** (rehearsal branch only):
```bash
DATABASE_URL="$DB_URL" JWT_SECRET="$SECRET" AI_PROVIDER=mock uv run alembic upgrade head
DATABASE_URL="$DB_URL" JWT_SECRET="$SECRET" AI_PROVIDER=mock uv run alembic current        # 0011 (head)
DATABASE_URL="$DB_URL" JWT_SECRET="$SECRET" AI_PROVIDER=mock uv run python -m scripts.schema_drift
DATABASE_URL="$DB_URL" JWT_SECRET="$SECRET" AI_PROVIDER=mock uv run python -m scripts.verify_restore > /tmp/rr-upgraded.txt
diff /tmp/rr-restored.txt /tmp/rr-upgraded.txt
```
Expected diff: only `alembic_version 0010 → 0011` and `course_members` from `missing` to a
number. Every other count unchanged. `schema_drift`: no missing app tables.

**4. Run the app against the restored database** (local only; leave it running):
```bash
DATABASE_URL="$DB_URL" JWT_SECRET="$SECRET" AI_PROVIDER=mock EMAIL_PROVIDER=none \
  ENVIRONMENT=development CORS_ORIGINS=http://localhost:5173 API_DOCS=false \
  uv run uvicorn app.main:app --host 127.0.0.1 --port 8077
```
Write down the time the log says `Application startup complete` (T1). **Restore time = T1 − T0.**

**5. Tell Claude "rehearsal app is running".** Claude then runs, against
`http://127.0.0.1:8077` only (no AI calls):
- `/api/health`;
- a new throwaway account: sign up, log in, create a course with a lesson, complete it, read
  progress, download data, delete the account (all writes land in the rehearsal branch);
- invite-code endpoints answer (join with an unknown code → 404);
- a fresh `verify_restore` run: the restored rows are all still there (the throwaway account
  added and removed its own rows only).

Existing staging users can't sign in here with their old sessions, because this rehearsal uses a
new `JWT_SECRET`. That's expected. In a real restore you'd keep Render's `JWT_SECRET`.

**6. Optional: Neon point-in-time restore.** Repeat step 1 with parent = the staging branch at a
time before 2026-12-07's migration (Neon → Create branch → *Specific date and time*). If Neon
refuses the time, your plan's restore window is shorter than that: write the window down
(it's needed for the privacy policy's retention section).

**7. Stop.** `Ctrl-C` the app, then `unset DB_URL SECRET`; delete `/tmp/rr-*.txt`.

**8. Clean up (Neon dashboard).** Delete branch `restore-rehearsal-2026-12-07` (and the step 6
branch, if any). This removes only the rehearsal copy: staging and the backup branch stay.

## Record (fill in)

| Item | Result |
|---|---|
| Step 2 restored = backup | |
| Step 3 upgrade `0010 → 0011` | |
| Step 5 app checks | |
| Restore time (T1 − T0) | |
| Neon restore window (step 6) | |

## In a real incident (not part of the rehearsal)

1. Stop writes: Render → *Suspend* the service (the site shows "server unreachable").
2. Make the restored branch as in steps 1–3 (from the newest backup branch, or a point in time
   just before the problem).
3. Point Render's `DATABASE_URL` at the restored branch (keep `JWT_SECRET`), *Save, rebuild and
   deploy*, then *Resume*.
4. Check `/api/health`, sign in with a test account, and run `scripts.verify_restore`.
5. Keep the damaged branch until you no longer need it for investigation, then delete it.
