// Phase 10H: reading demo data as untrusted input, and the preview → confirm → import flow with
// every failure path — fake import service, stand-in UI helpers, no browser, no server.
import test from 'node:test';
import assert from 'node:assert/strict';
import { parseExport, readBrowserData, describe, BROWSER_KEYS, MAX_BYTES } from '../src/local-data.js';
import { createImportActions } from '../src/import-actions.js';
import { ApiError, KINDS } from '../src/api/errors.js';
import { SESSION_KEY } from '../src/api/session.js';

const EXPORT = { version: 3, settings: { name: 'Alex', dailyGoal: 30, weeklyHours: 5, level: 'Beginner', availability: { 0: 0, 1: 60 } },
  courses: [{ id: 'c1', title: 'JavaScript', modules: [{ id: 'm1', title: 'M', lessons: [{ id: 'l1', title: 'One', minutes: 20, topicIds: ['Vars'], prerequisites: [] }] }] }],
  sessions: [{ date: '2026-11-01', minutes: 20 }], history: [], attempts: [], plan: [], revisions: [], planner: {} };
const PREVIEW = { dry_run: true, imported: { courses: 1, modules: 1, lessons: 1, notes: 0, sessions: 1, history_events: 1, quiz_attempts: 0 },
  skipped: [{ what: 'planner', count: 1, reason: 'build a new plan' }], course_ids: [], settings_updated: false };
const RESULT = { ...PREVIEW, dry_run: false, course_ids: ['s1'] };

function memory(entries = {}) {
  const data = new Map(Object.entries(entries));
  return { data, getItem: k => data.get(k) ?? null, setItem: (k, v) => data.set(k, String(v)), removeItem: k => data.delete(k) };
}
function harness(service = {}, storage = memory({ 'learnpath:atlas:v3': JSON.stringify(EXPORT), [SESSION_KEY]: 'TOKEN-NEVER-READ' })) {
  const V = { ui: {} };
  const log = { toasts: [], dialogs: [], renders: 0, refreshed: [], sent: [] };
  const auth = { session: { user: { id: 'u1' } } };
  const imports = {
    preview: async data => { log.sent.push(['preview', data]); return PREVIEW; },
    run: async (data, opts) => { log.sent.push(['run', opts]); return RESULT; },
    ...service,
  };
  const sessionStore = memory();
  const actions = createImportActions({ V, imports, auth, storage, sessionStore, toast: (m, e = false) => log.toasts.push([m, e]),
    render: () => { log.renders++; }, confirmDialog: (t, x, action, label) => log.dialogs.push({ t, x, action, label }),
    refresh: async settings => { log.refreshed.push(settings); }, migrateLegacy: old => ({ ...EXPORT, courses: old.courses }) });
  return { actions, V, log, auth, storage, sessionStore };
}

test('Untrusted text: empty, broken JSON, wrong shape, old version, too large → refused before sending', () => {
  assert.equal(parseExport('').status, 'invalid');
  assert.match(parseExport('{not json').problem, /isn’t valid JSON/);
  assert.equal(parseExport('[1,2]').status, 'invalid');
  assert.match(parseExport(JSON.stringify({ ...EXPORT, version: 2 })).problem, /older version/);
  assert.match(parseExport('x'.repeat(MAX_BYTES + 1)).problem, /larger than 5 MB/);
  assert.equal(parseExport(JSON.stringify({ ...EXPORT, courses: [], sessions: [] })).status, 'empty');
  assert.equal(parseExport(JSON.stringify(EXPORT)).status, 'ready');
});

test('Reading the browser: none, blocked storage, current data, older data (via the demo’s migrateLegacy), corrupted older data', () => {
  assert.equal(readBrowserData(memory()).status, 'none');
  assert.equal(readBrowserData({ getItem() { throw new Error('blocked'); } }).status, 'none');
  assert.equal(readBrowserData(memory({ 'learnpath:atlas:v3': JSON.stringify(EXPORT) })).status, 'ready');
  const legacy = readBrowserData(memory({ 'learnpath-atlas-v1': JSON.stringify({ courses: [{ title: 'Old' }] }) }), old => ({ ...EXPORT, courses: old.courses }));
  assert.deepEqual([legacy.status, legacy.legacy, legacy.data.courses[0].title], ['ready', true, 'Old']);
  assert.equal(readBrowserData(memory({ 'learnpath:courses': '{broken' }), x => x).status, 'invalid');
  assert.equal(BROWSER_KEYS.includes(SESSION_KEY), false);           // never reads or removes the login
});

test('Describing hostile data never throws; titles are cut, odd values ignored', () => {
  const d = describe({ courses: [{ title: 'x'.repeat(500) }, { title: 42, modules: 'nope' }, null], settings: { name: { evil: 1 }, dailyGoal: 'lots' } });
  assert.deepEqual([d.titles[0].length, d.titles[1], d.counts.courses, d.counts.lessons, d.settings.name, d.settings.dailyGoal], [200, 'Untitled course', 3, 0, '', null]);
});

test('Detection only reads: it offers the import, sends nothing; “Not now” hides the offer for this session', async () => {
  const { actions, V, log } = harness();
  actions.detect();
  assert.deepEqual([V.ui.importOffer, V.ui.localImport.found, V.ui.localImport.summary.counts.courses, log.sent.length], [true, 'ready', 1, 0]);
  await actions.actions['import-dismiss']();
  actions.detect();
  assert.equal(V.ui.importOffer, false);
});

test('Preview (dry run) → confirm dialog → import; settings are kept unless ticked; Cancel sends nothing more', async () => {
  const { actions, V, log } = harness();
  actions.detect();
  await actions.actions['import-preview']();
  assert.deepEqual([V.ui.localImport.phase, log.sent.length, log.sent[0][0]], ['preview', 1, 'preview']);
  actions.actions['import-confirm']();
  assert.match(log.dialogs.at(-1).x, /Your existing courses and history stay as they are\. Your profile settings are kept\./);
  assert.equal(log.sent.length, 1);                                // the dialog alone sends nothing
  actions.setImportSettings(true);
  actions.actions['import-confirm']();
  assert.match(log.dialogs.at(-1).x, /profile settings will be replaced/);
  await log.dialogs.at(-1).action();
  assert.deepEqual(log.sent.at(-1), ['run', { importSettings: true }]);
  assert.deepEqual([V.ui.localImport.phase, V.ui.importOffer, log.refreshed], ['done', false, [false]]);
});

test('Double click: one preview request while one is running', async () => {
  let release, calls = 0;
  const { actions, log } = harness({ preview: () => { calls++; return new Promise(r => { release = r; }); } });
  actions.detect();
  const first = actions.actions['import-preview']();
  await actions.actions['import-preview']();
  release(PREVIEW); await first;
  assert.equal(calls, 1);
  assert.match(log.toasts[0][0], /already being checked/);
});

test('Network failure during the import → a safe retry; the retry finds it already imported → no duplicate', async () => {
  const answers = [new ApiError({ kind: KINDS.TIMEOUT, message: 'x' }), new ApiError({ kind: KINDS.CONFLICT, status: 409, code: 'already_imported', message: 'x' })];
  const { actions, V, log } = harness({ run: async () => { throw answers.shift(); } });
  actions.detect();
  await actions.actions['import-preview']();
  await actions.run();
  assert.equal(V.ui.localImport.phase, 'retry');
  assert.match(V.ui.localImport.error, /Trying again is safe/);
  await actions.actions['import-retry']();
  await new Promise(r => setTimeout(r, 0));
  assert.deepEqual([V.ui.localImport.phase, log.refreshed], ['already', [false]]);
});

test('The server refuses the data (422): its problems are listed and nothing is saved', async () => {
  const { actions, V } = harness({ preview: async () => { throw new ApiError({ kind: KINDS.VALIDATION, status: 422, message: 'This isn’t a LearnPath browser export',
    details: [{ loc: ['body', 'data', 'settings', 'dailyGoal'], msg: 'must be 10–240', type: 'invalid_export' }] }); } });
  actions.detect();
  await actions.actions['import-preview']();
  assert.deepEqual([V.ui.localImport.phase, V.ui.localImport.details], ['invalid', ['settings.dailyGoal: must be 10–240']]);
});

test('Account switch while the preview is on its way: the late answer is dropped', async () => {
  let release;
  const { actions, V, auth } = harness({ preview: () => new Promise(r => { release = r; }) });
  actions.detect();
  const pending = actions.actions['import-preview']();
  auth.session.user = { id: 'u2' };                                // logged out, someone else in
  release(PREVIEW); await pending;
  assert.notEqual(V.ui.localImport.phase, 'preview');
});

test('The browser copy is removed only after an explicit confirm, and only the demo keys', async () => {
  const { actions, log, storage } = harness();
  actions.detect();
  await actions.actions['import-preview']();
  await actions.run();
  actions.actions['import-remove-local']();
  assert.ok(storage.data.has('learnpath:atlas:v3'));               // Cancel = kept
  log.dialogs.at(-1).action();
  assert.deepEqual([...storage.data.keys()], [SESSION_KEY]);
});

test('A chosen file: too large is refused; a good one is checked (dry run) straight away', async () => {
  const { actions, V, log } = harness({}, memory());
  await actions.loadFile({ size: MAX_BYTES + 1, text: async () => '' });
  assert.equal(V.ui.localImport.found, 'invalid');
  await actions.loadFile({ size: 100, text: async () => JSON.stringify(EXPORT) });
  assert.deepEqual([V.ui.localImport.source, V.ui.localImport.phase, log.sent.length], ['file', 'preview', 1]);
});

test('Cancelled requests stay silent; logout forgets the data and the preview', async () => {
  const { actions, V, log } = harness({ preview: async () => { throw new ApiError({ kind: KINDS.ABORTED, message: 'x' }); } });
  actions.detect();
  await actions.actions['import-preview']();
  assert.equal(log.toasts.length, 0);
  actions.reset();
  assert.deepEqual([V.ui.localImport.phase, V.ui.localImport.summary, V.ui.importOffer], ['idle', null, false]);
});
