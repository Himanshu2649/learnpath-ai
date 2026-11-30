// Connected mode, Phase 10H: offering, previewing and running the one-time import of demo-mode
// browser data into the signed-in account. Nothing is sent until the learner asks for a preview,
// nothing is saved until they confirm, and the browser copy is only removed if they choose to.
//
// The server decides everything that matters (validation, what is imported or skipped, safe
// links, once per account, all or nothing); this module shows its answers honestly.

import { KINDS } from './api/errors.js';
import { BROWSER_KEYS, MAX_BYTES, describe, parseExport, readBrowserData } from './local-data.js';

const fresh = () => ({ phase: 'idle', found: 'none', source: null, summary: null, problem: '', preview: null, result: null, error: '', details: [], importSettings: false, removed: false });

export function createImportActions(deps) {
  const { V, imports, auth, storage, sessionStore, toast, render, confirmDialog, refresh, migrateLegacy } = deps;
  let data = null, busy = false;
  const ui = () => (V.ui.localImport ||= fresh());
  const userId = () => auth.session.user?.id;
  const markKey = () => `learnpath:import:${userId()}`;
  const mark = value => { try { sessionStore?.setItem(markKey(), value); } catch { /* blocked */ } };
  const marked = () => { try { return sessionStore?.getItem(markKey()); } catch { return null; } };

  function use(found, source) {
    const u = ui();
    data = found.status === 'invalid' ? null : found.data || null;
    Object.assign(u, { found: found.status, source, problem: found.problem || '', summary: data ? describe(data) : null,
      phase: 'idle', preview: null, result: null, error: '', details: [] });
  }

  // After login / refresh: look for demo data in this browser. Reads only; sends nothing.
  function detect() {
    use(readBrowserData(storage, migrateLegacy), 'browser');
    V.ui.importOffer = ui().found === 'ready' && !marked();
  }

  // A file the learner chose (the demo's "Export workspace JSON").
  async function loadFile(file) {
    if (!file) return;
    if (file.size > MAX_BYTES) { use({ status: 'invalid', problem: 'The file is larger than 5 MB, the most that can be imported.' }, 'file'); render(); return; }
    let text = '';
    try { text = await file.text(); } catch { use({ status: 'invalid', problem: 'The file couldn’t be read.' }, 'file'); render(); return; }
    use(parseExport(text), 'file');
    render();
    if (ui().found === 'ready') await preview();
  }

  // Each step remembers whose account it started for: an answer that arrives after a logout or
  // an account switch is dropped (the request itself is cancelled by the session epoch).
  async function guarded(phase, work) {
    if (busy) { toast('Your import is already being checked.'); return; }
    if (!data) return;
    const owner = userId();
    busy = true; ui().phase = phase; ui().error = ''; render();
    try { await work(owner); }
    catch (error) {
      if (error.kind === KINDS.ABORTED || userId() !== owner) return;
      failed(error, phase);
    } finally { busy = false; if (userId() === owner) render(); }
  }

  function failed(error, phase) {
    const u = ui();
    if (error.code === 'already_imported') { already(); return; }
    if (error.kind === KINDS.VALIDATION) {
      Object.assign(u, { phase: 'invalid', error: error.userMessage, details: (error.details || []).slice(0, 8).map(d => `${(d.loc || []).slice(2).join('.') || 'data'}: ${d.msg}`) });
      return;
    }
    // Network, timeout or server error. For the import itself we can't know whether it was
    // saved, but trying again is safe: the server imports once and answers "already imported".
    Object.assign(u, { phase: phase === 'importing' ? 'retry' : 'idle', error: phase === 'importing'
      ? 'We couldn’t confirm the import. Trying again is safe: your data can only be imported once, never twice.'
      : `The preview couldn’t be loaded. ${error.userMessage}` });
  }

  async function already() {
    mark('done'); V.ui.importOffer = false;
    Object.assign(ui(), { phase: 'already', error: '' });
    await refresh(false).catch(() => {});
  }

  const preview = () => guarded('previewing', async owner => {
    const result = await imports.preview(data);
    if (userId() !== owner) return;
    Object.assign(ui(), { phase: 'preview', preview: result });
  });

  function confirm() {
    const p = ui().preview;
    if (!p || busy) return;
    const n = p.imported?.courses || 0;
    confirmDialog('Import into your account?',
      `${n} ${n === 1 ? 'course' : 'courses'} and their lessons, notes, study sessions, history and quiz attempts will be added. Your existing courses and history stay as they are. ${ui().importSettings ? 'Your profile settings will be replaced by the browser’s.' : 'Your profile settings are kept.'} This can be done once per account.`,
      run, 'Import my data');
  }

  const run = () => guarded('importing', async owner => {
    const result = await imports.run(data, { importSettings: ui().importSettings });
    if (userId() !== owner) return;
    mark('done'); V.ui.importOffer = false;
    Object.assign(ui(), { phase: 'done', result });
    await refresh(result.settings_updated).catch(() => toast('Imported. Refresh the page to see everything.', true));
    toast('Your browser data is now in your account.');
  });

  function removeLocal() {
    confirmDialog('Remove the copy in this browser?',
      'Your imported data stays in your account. This only deletes the demo data saved in this browser, and can’t be undone. Export it first if you want a backup.',
      () => {
        try { BROWSER_KEYS.forEach(k => storage.removeItem(k)); } catch { toast('This browser didn’t allow removing it.', true); return; }
        ui().removed = true; ui().found = 'none'; data = null; render(); toast('The browser copy was removed.');
      }, 'Remove browser copy', true);
  }

  const actions = {
    'import-preview': () => preview(),
    'import-confirm': () => confirm(),
    'import-retry': () => run(),
    'import-cancel': () => { Object.assign(ui(), { phase: 'idle', preview: null, error: '', details: [] }); render(); },
    'import-dismiss': () => { mark('dismissed'); V.ui.importOffer = false; render(); },
    'import-remove-local': () => removeLocal(),
  };

  return {
    actions, detect, loadFile, preview, run,
    setImportSettings: on => { ui().importSettings = !!on; },
    reset: () => { data = null; busy = false; V.ui.localImport = fresh(); V.ui.importOffer = false; },
  };
}
