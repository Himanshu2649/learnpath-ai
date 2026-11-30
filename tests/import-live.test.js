// Phase 10H live check: moving demo-mode browser data into an account through the frontend's
// reader + import service against a REAL local FastAPI (backend/scripts/live_test_server.py,
// mock AI, throwaway database). Skipped unless LEARNPATH_LIVE_API is set.
//
//   LEARNPATH_LIVE_API=http://localhost:8011 node --test tests/import-live.test.js
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createSessionStore } from '../src/api/session.js';
import { createAuthService } from '../src/api/auth.js';
import { createCourseService } from '../src/api/courses.js';
import { createLocalImportService } from '../src/api/local-import.js';
import { createProgressService } from '../src/api/progress.js';
import { createNotesService } from '../src/api/notes.js';
import { readBrowserData } from '../src/local-data.js';
import { KINDS } from '../src/api/errors.js';
import { createImportActions } from '../src/import-actions.js';

const BASE = process.env.LEARNPATH_LIVE_API;
const skip = !BASE && 'set LEARNPATH_LIVE_API (backend/scripts/live_test_server.py) to run';
const run = `${Date.now()}-${Math.random().toString(16).slice(2, 8)}`;
const PASSWORD = 'correct-horse-battery';
const EXPORT_TEXT = readFileSync(new URL('../backend/tests/fixtures/local_export.json', import.meta.url), 'utf8');
const fresh = () => JSON.parse(EXPORT_TEXT);

function tab(entries = {}) {
  const data = new Map(Object.entries(entries));
  return { data, getItem: k => data.get(k) ?? null, setItem: (k, v) => data.set(k, String(v)), removeItem: k => data.delete(k) };
}
async function account(name) {
  const storage = tab();
  const auth = createAuthService({ baseUrl: BASE, session: createSessionStore({ storage }) });
  const email = `${name.toLowerCase()}-${run}@example.com`;
  await auth.register({ name, email, password: PASSWORD });
  return { auth, email, courses: createCourseService(auth), imports: createLocalImportService(auth), progress: createProgressService(auth), notes: createNotesService(auth) };
}

let asha;

test('The browser copy is read as untrusted data; the dry run counts it and saves nothing', { skip }, async () => {
  asha = await account('Asha');
  const found = readBrowserData(tab({ 'learnpath:atlas:v3': EXPORT_TEXT }));
  assert.equal(found.status, 'ready');
  const preview = await asha.imports.preview(found.data);
  assert.equal(preview.dry_run, true);
  assert.deepEqual([preview.imported.courses, preview.imported.sessions, preview.imported.quiz_attempts], [3, 4, 2]);
  assert.ok(preview.skipped.some(x => x.what === 'plan' && x.count === 22));        // planner: honestly not imported
  assert.deepEqual(await asha.courses.loadAll(), []);
  assert.deepEqual(await asha.progress.sessions(), []);
});

test('A refused export (wrong version) lists the problem, saves nothing, and leaves the import available', { skip }, async () => {
  await assert.rejects(asha.imports.run({ ...fresh(), version: 2 }), err => err.kind === KINDS.VALIDATION
    && err.details[0].type === 'invalid_export' && err.details[0].loc.join('.') === 'body.data.version');
  assert.deepEqual(await asha.courses.loadAll(), []);
  assert.equal((await asha.imports.preview(fresh())).dry_run, true);                 // still available
});

test('Existing account data and settings are kept; only the learning data is added', { skip }, async () => {
  await asha.auth.updateProfile({ name: 'Asha Server', dailyGoal: 45 });
  const mine = await asha.courses.create({ title: 'Already in my account', subject: 'Maths', description: 'created on the server', difficulty: 'Beginner' });
  const before = (await asha.auth.loadProfile()).profile;
  const result = await asha.imports.run(fresh(), { importSettings: false });
  assert.deepEqual([result.dry_run, result.settings_updated, result.course_ids.length], [false, false, 3]);
  const after = (await asha.auth.loadProfile()).profile;
  assert.deepEqual(after, before);                                                  // name, goal, availability…
  const courses = await asha.courses.loadAll();
  assert.deepEqual(courses.map(c => c.title).sort(), ['Already in my account', 'JavaScript Essentials', 'Python, from the Ground Up', 'The Art of UI Design']);
  assert.equal((await asha.courses.get(mine.id)).description, 'created on the server');
  const summary = await asha.progress.summary();
  assert.ok(summary.lessons.completed >= 5 && summary.study_minutes.all_time === 120);   // 18 + 25 + 35 + 42
});

test('Only once per account: a second import or preview is refused as already imported', { skip }, async () => {
  await assert.rejects(asha.imports.run(fresh()), err => err.code === 'already_imported');
  await assert.rejects(asha.imports.preview(fresh()), err => err.code === 'already_imported');
  assert.equal((await asha.courses.loadAll()).length, 4);
});

test('Two clicks at the same moment: one import, the other is refused, no duplicate courses', { skip }, async () => {
  const ben = await account('Ben');
  const results = await Promise.allSettled([ben.imports.run(fresh()), ben.imports.run(fresh())]);
  assert.deepEqual(results.map(r => r.status).sort(), ['fulfilled', 'rejected']);
  assert.equal(results.find(r => r.status === 'rejected').reason.code, 'already_imported');
  assert.equal((await ben.courses.loadAll()).length, 3);
});

test('A timeout mid-import, then a retry: never two copies (the retry imports or says “already imported”)', { skip }, async () => {
  const cara = await account('Cara');
  await assert.rejects(cara.auth.forCurrentAccount(signal => cara.auth.client.post('/api/me/import-local-data',
    { data: fresh(), dry_run: false, import_settings: true }, { signal, timeout: 1 })), err => err.kind === KINDS.TIMEOUT);
  const retry = await cara.imports.run(fresh()).then(r => r.course_ids.length, err => err.code);
  assert.ok(retry === 3 || retry === 'already_imported', String(retry));
  assert.equal((await cara.courses.loadAll()).length, 3);
});

test('Logout during the import: the app drops it; logging back in shows all of it or none of it', { skip }, async () => {
  const dan = await account('Dan');
  const pending = dan.imports.run(fresh());
  dan.auth.logout();
  await assert.rejects(pending, err => err.kind === KINDS.ABORTED);
  await dan.auth.login({ email: dan.email, password: PASSWORD });
  const count = (await dan.courses.loadAll()).length;
  assert.ok(count === 0 || count === 3, `partial import: ${count}`);
});

test('Unsafe links are dropped; markup in notes is stored as text, never as page HTML', { skip }, async () => {
  const eve = await account('Eve');
  const data = fresh();
  const lesson = data.courses[0].modules[0].lessons[0];
  lesson.video = 'javascript:alert(1)';
  lesson.notes.summary = '<img src=x onerror="alert(1)"> Variables give a name to a value.';
  const result = await eve.imports.run(data);
  const detail = await eve.courses.get(result.course_ids[0]);
  const imported = detail.modules[0].lessons[0];
  assert.equal(imported.video || null, null);                                       // javascript: dropped
  assert.equal(detail.modules[0].lessons[1].video, 'https://www.youtube.com/watch?v=W6NZfCO5SIk&t=600s');   // safe links kept
  const notes = await eve.notes.get(imported.id);
  assert.equal(typeof notes.summary, 'string');
  globalThis.window = globalThis; globalThis.localStorage = { getItem: () => null, setItem() {}, removeItem() {} };
  const { markdown } = await import('../src/components.js');
  assert.doesNotMatch(markdown(notes.summary), /<img/);                               // the view escapes it
});

test('A large browser dataset (50 courses, 300 lessons, 1000 sessions) imports in one go; over the limit is refused', { skip }, async () => {
  const fay = await account('Fay');
  const data = fresh();
  const template = data.courses[0];
  data.courses = Array.from({ length: 50 }, (_, i) => ({ ...template, id: `c${i}`, title: `Course ${i + 1}`,
    modules: [{ ...template.modules[0], id: `m${i}`, lessons: Array.from({ length: 6 }, (_, j) => ({ ...template.modules[0].lessons[0], id: `l${i}-${j}`, title: `Lesson ${j + 1}`, prerequisites: [], notes: null })) }] }));
  data.sessions = Array.from({ length: 1000 }, (_, i) => ({ id: `s${i}`, date: '2026-01-10', minutes: 5, source: 'manual', courseId: 'c0' }));
  data.attempts = []; data.history = [];
  await assert.rejects(fay.imports.preview({ ...data, courses: [...data.courses, ...data.courses.slice(0, 1)] }), err => err.kind === KINDS.VALIDATION);
  const result = await fay.imports.run(data);
  assert.deepEqual([result.imported.courses, result.imported.lessons, result.imported.sessions], [50, 300, 1000]);
  assert.equal((await fay.courses.loadAll()).length, 50);
});

test('Account isolation: another learner sees none of the imported data', { skip }, async () => {
  const gus = await account('Gus');
  const ashaCourses = await asha.courses.loadAll();
  assert.deepEqual(await gus.courses.loadAll(), []);
  await assert.rejects(gus.courses.get(ashaCourses[0].id), err => err.kind === KINDS.NOT_FOUND);
  assert.equal((await gus.imports.preview(fresh())).dry_run, true);                 // once per learner, not global
});

test('Not logged in: the import is refused; backend down is a clear error', { skip }, async () => {
  const nobody = createLocalImportService(createAuthService({ baseUrl: BASE, session: createSessionStore({ storage: tab() }) }));
  await assert.rejects(nobody.run(fresh()), err => [KINDS.UNAUTHORIZED, KINDS.ABORTED].includes(err.kind));
  const down = createLocalImportService(createAuthService({ baseUrl: 'http://127.0.0.1:9', session: createSessionStore({ storage: tab() }) }));
  await assert.rejects(down.preview(fresh()), err => [KINDS.NETWORK, KINDS.UNAUTHORIZED, KINDS.ABORTED].includes(err.kind));
});

test('Another website origin: no browser copy here, the exported file goes through preview → confirm → import, once', { skip }, async () => {
  const hal = await account('Hal');
  const V = { ui: {} }, dialogs = [], refreshed = [];
  const ui = createImportActions({ V, imports: hal.imports, auth: hal.auth, storage: tab(), sessionStore: tab(),
    toast() {}, render() {}, confirmDialog: (t, x, action) => dialogs.push(action), refresh: async s => { refreshed.push(s); } });
  ui.detect();
  assert.deepEqual([V.ui.localImport.found, V.ui.importOffer], ['none', false]);    // different origin: nothing here
  await ui.loadFile({ size: EXPORT_TEXT.length, text: async () => EXPORT_TEXT });   // the demo's export file
  assert.deepEqual([V.ui.localImport.source, V.ui.localImport.phase, V.ui.localImport.preview.imported.courses], ['file', 'preview', 3]);
  assert.deepEqual(await hal.courses.loadAll(), []);                                // preview saved nothing
  ui.actions['import-confirm']();
  await dialogs.at(-1)();                                                           // the learner confirms
  assert.deepEqual([V.ui.localImport.phase, V.ui.localImport.result.settings_updated, refreshed], ['done', false, [false]]);
  assert.equal((await hal.courses.loadAll()).length, 3);
  await ui.run();                                                                   // a repeat click / retry
  assert.equal(V.ui.localImport.phase, 'already');
  assert.equal((await hal.courses.loadAll()).length, 3);                            // no duplicates
});
