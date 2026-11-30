// Phase 10H: the one-time move of demo-mode browser data into an account.
//   POST /api/me/import-local-data  {data, dry_run, import_settings}
// dry_run: the server checks and counts, saves nothing. A real import is one transaction (all or
// nothing) and happens at most once per account (a database unique index), so a retry after a
// network failure can never import twice: it answers 409 already_imported instead.
// Account-guarded like every other call: cancelled on logout, late answers dropped.

import { LONG_TIMEOUT_MS } from './client.js';

export function createLocalImportService(auth) {
  const { client } = auth;
  const send = body => auth.forCurrentAccount(signal => client.post('/api/me/import-local-data', body, { signal, timeout: LONG_TIMEOUT_MS }));
  return {
    preview: data => send({ data, dry_run: true }),
    run: (data, { importSettings = false } = {}) => send({ data, dry_run: false, import_settings: importSettings }),
  };
}
