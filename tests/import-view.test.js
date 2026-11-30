// Phase 10H: the import panel (Settings) and the dashboard offer, in connected mode only. The
// preview shows the SERVER's dry-run counts; anything from the browser data is shown as text.
import test from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const ROOT = fileURLToPath(new URL('..', import.meta.url));
function render(script, connected = true) {
  const env = { ...process.env };
  if (connected) env.VITE_API_URL = 'http://localhost:8000'; else delete env.VITE_API_URL;
  const run = spawnSync(process.execPath, ['--input-type=module', '-e', `
    globalThis.window = globalThis; globalThis.localStorage = { getItem: () => null, setItem() {}, removeItem() {} };
    const V = await import('./src/views.js'); const { state } = await import('./src/store.js');
    V.ui.connected = ${connected};
    if (${connected}) { V.ui.account = { email: 'a@example.com', role: 'learner' }; state.settings = { ...state.settings, name: 'Server Sam', dailyGoal: 45, weeklyHours: 6, level: 'Intermediate' }; }
    const summary = { titles: ['<img src=x onerror=alert(1)>JS', 'CSS'], counts: { courses: 2, lessons: 9, sessions: 4, attempts: 1 },
      settings: { name: 'Browser Alex', dailyGoal: 30, weeklyHours: 5, level: 'Beginner' } };
    const preview = { dry_run: true, imported: { courses: 2, modules: 3, lessons: 9, notes: 2, sessions: 4, history_events: 5, quiz_attempts: 1 },
      skipped: [{ what: 'plan', count: 12, reason: 'study plan tasks: build a new plan <b>now</b>' }], course_ids: [], settings_updated: false };
    ${script}`], { cwd: ROOT, env, encoding: 'utf8' });
  assert.equal(run.status, 0, run.stderr);
  return run.stdout;
}
const text = html => html.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ');

test('Demo mode: Settings keeps its local-data panel; no import panel, no dashboard offer', () => {
  const html = render(`V.ui.importOffer = true; console.log(V.settingsView() + V.dashboard());`, false);
  assert.match(html, /export-data/);
  assert.doesNotMatch(html, /FROM DEMO MODE|Review import/);
});

test('Found in this browser: what was found (titles as text), a preview button, nothing saved yet', () => {
  const html = render(`V.ui.localImport = { phase: 'idle', found: 'ready', source: 'browser', summary }; console.log(V.settingsView());`);
  assert.match(text(html), /Saved in this browser: 2 courses, 9 lessons, 4 study sessions, 1 quiz attempts/);
  assert.match(html, /&lt;img src=x onerror=alert\(1\)&gt;JS/);
  assert.doesNotMatch(html, /<img src=x/);
  assert.match(html, /data-action="import-preview"/);
  assert.match(text(html), /Nothing is saved until you confirm/);
  assert.match(html, /id="import-file"/);
});

test('Preview: the server’s counts, what won’t be imported and why, both settings, an unticked box', () => {
  const html = render(`V.ui.localImport = { phase: 'preview', found: 'ready', source: 'browser', summary, preview, importSettings: false }; console.log(V.settingsView());`);
  const t = text(html);
  assert.match(t, /2 courses 3 modules 9 lessons 2 lesson notes 4 study sessions 5 history events 1 quiz attempts/);
  assert.match(t, /12 study plan tasks: build a new plan in the study planner/);   // learner wording, no API path
  assert.doesNotMatch(t, /POST \/api|study plan tasks: study plan tasks/);
  assert.doesNotMatch(html, /<b>now<\/b>/);
  assert.match(t, /In this browser: Browser Alex · 30 min a day · 5 h a week · Beginner/);
  assert.match(t, /In your account: Server Sam · 45 min a day · 6 h a week · Intermediate/);
  assert.match(html, /<input type="checkbox" id="import-settings" >/);
  assert.match(t, /Your existing courses, notes, sessions and history stay exactly as they are/);
  assert.match(html, /data-action="import-confirm"/); assert.match(html, /data-action="import-cancel"/);
});

test('An unknown skip category shows the server’s own reason, as text', () => {
  const html = render(`V.ui.localImport = { phase: 'preview', found: 'ready', source: 'file', summary, preview: { ...preview, skipped: [{ what: 'mystery', count: 2, reason: 'new <b>reason</b>' }] } }; console.log(V.settingsView());`);
  assert.match(html, /2 mystery: new &lt;b&gt;reason&lt;\/b&gt;/);
});

test('In progress, retry, refused, done, already imported', () => {
  assert.match(text(render(`V.ui.localImport = { phase: 'importing', found: 'ready' }; console.log(V.settingsView());`)), /Importing into your account… please keep this page open/);
  const retry = render(`V.ui.localImport = { phase: 'retry', found: 'ready', error: 'We couldn’t confirm the import. Trying again is safe: your data can only be imported once, never twice.' }; console.log(V.settingsView());`);
  assert.match(text(retry), /Trying again is safe/); assert.match(retry, /data-action="import-retry"/);
  const bad = text(render(`V.ui.localImport = { phase: 'invalid', found: 'ready', error: 'This isn’t a LearnPath browser export', details: ['settings.dailyGoal: must be 10–240'] }; console.log(V.settingsView());`));
  assert.match(bad, /This isn’t a LearnPath browser export Nothing was saved\./); assert.match(bad, /settings\.dailyGoal: must be 10–240/);
  const done = render(`V.ui.localImport = { phase: 'done', found: 'ready', result: { ...preview, dry_run: false } }; console.log(V.settingsView());`);
  assert.match(text(done), /Your browser data is now in your account/);
  assert.match(text(done), /Not imported: 12 study plan tasks\. Build a new study plan in the planner\./);
  assert.match(done, /data-action="import-remove-local"/);
  const again = text(render(`V.ui.localImport = { phase: 'already', found: 'ready' }; console.log(V.settingsView());`));
  assert.match(again, /already in your account\. Nothing was imported twice/);
});

test('Nothing found / unreadable / empty: honest messages and the file option', () => {
  assert.match(text(render(`V.ui.localImport = { phase: 'idle', found: 'none' }; console.log(V.settingsView());`)), /No demo-mode learning data was found in this browser/);
  assert.match(text(render(`V.ui.localImport = { phase: 'idle', found: 'invalid', problem: 'The data isn’t valid JSON, so it can’t be read.' }; console.log(V.settingsView());`)), /can’t be read\. Nothing will be sent/);
  assert.match(text(render(`V.ui.localImport = { phase: 'idle', found: 'empty' }; console.log(V.settingsView());`)), /has no courses, sessions or quiz attempts to import/);
});

test('Dashboard offer: shown when data was found, links to the panel, can be dismissed', () => {
  const html = render(`V.ui.importOffer = true; console.log(V.dashboard());`);
  assert.match(text(html), /We found learning data from demo mode in this browser/);
  assert.match(html, /href="#\/settings\?section=import"/);
  assert.match(html, /data-action="import-dismiss"/);
  assert.doesNotMatch(render(`V.ui.importOffer = false; console.log(V.dashboard());`), /from demo mode in this browser/);
});
