// Phase 10E: in connected mode the dashboard and progress page show the SERVER's numbers.
// The fixture's lessons would give different numbers if the browser calculated them, which
// proves nothing is calculated locally.
import test from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const ROOT = fileURLToPath(new URL('..', import.meta.url));
function render(script, connected) {
  const env = { ...process.env };
  if (connected) env.VITE_API_URL = 'http://localhost:8000'; else delete env.VITE_API_URL;
  const run = spawnSync(process.execPath, ['--input-type=module', '-e', `
    globalThis.window = globalThis; globalThis.localStorage = { getItem: () => null, setItem() {}, removeItem() {} };
    const V = await import('./src/views.js'); const { state } = await import('./src/store.js');
    const M = await import('./src/server-metrics.js'); const C = await import('./src/components.js');
    ${script}`], { cwd: ROOT, env, encoding: 'utf8' });
  assert.equal(run.status, 0, run.stderr);
  return run.stdout;
}
const COURSE = `state.courses = [{ id: 'c1', title: 'JS', subject: 'Web', description: '', difficulty: 'Beginner', color: 'sage', prerequisites: [], goal: null,
  modules: [{ id: 'm1', title: 'M', locked: false, lessons: [{ id: 'l1', title: 'A', status: 'completed', minutes: 20, videoMinutes: 10, topicIds: ['T'], prerequisites: [], objectives: [], notes: null },
                                                   { id: 'l2', title: 'B', status: 'not-started', minutes: 20, videoMinutes: 10, topicIds: ['T'], prerequisites: [], objectives: [], notes: null }] }] }];
  state.settings = { ...state.settings, name: 'Asha', dailyGoal: 30 };`;
const SERVER = `M.setMetrics(null, { status: 'ready',
  summary: { today: '2026-11-30', completion_percent: 73, lessons: { total: 12, completed: 8, remaining: 3, skipped: 1 }, estimated_remaining_minutes: 95,
    study_minutes: { today: 18, week: 140, all_time: 610 }, daily_goal: { goal_minutes: 45, today_minutes: 18, percent: 40, minutes_left: 27, reached: false },
    streak: { current: 6, longest: 9, today_active: true, message: 'Keep showing up for yourself.' },
    courses: [{ course_id: 'c1', title: 'JS', completion_percent: 73, status: 'in-progress', lessons: { total: 12, completed: 8, remaining: 3, skipped: 1 }, estimated_remaining_minutes: 95 }] },
  activity: { days: [{ date: '2026-11-29', minutes: 22, active: true }, { date: '2026-11-30', minutes: 18, active: true }], recent: [{ type: 'session_logged', title: '18 min study session', course_id: 'c1', local_date: '2026-11-30' }] },
  sessions: [{ id: 's1', date: '2026-11-30', minutes: 18, courseId: 'c1', lessonId: null, source: 'timer' }] });`;

test('Connected: the progress page shows the server’s numbers, not locally calculated ones', () => {
  const html = render(`${COURSE} ${SERVER} V.ui.progressCourse = 'all'; console.log(V.progressView());`, true);
  for (const expected of ['73<span>%', '8 completed · 3 remaining · 1 skipped', '10h 10m', '18 min today · 2h 20m this week',
    '1h 35m', '6<small> days', '9<small> days', '18 min study session', 'Timer + manual<']) {
    assert.ok(html.includes(expected), expected);
  }
  assert.ok(!html.includes('50<span>%'));                       // what the browser would have said
});

test('Connected: dashboard, daily goal ring and the streak strip use the server', () => {
  const html = render(`${COURSE} ${SERVER} console.log(V.dashboard()); console.log(C.dailyGoal());`, true);
  assert.ok(html.includes('<strong>8</strong><span>lessons completed'));
  assert.ok(html.includes('10h 10m') && html.includes('6-day learning streak'));
  assert.ok(html.includes('of 45 min') && html.includes('27 minutes'));   // the goal from the server
});

test('Connected, before the numbers arrive: "—" and loading text, never invented zeros', () => {
  const html = render(`${COURSE} V.ui.progressCourse = 'all'; console.log(V.progressView()); console.log(C.dailyGoal()); console.log(C.activityChart(null));`, true);
  assert.ok(html.includes('—<span>%') && html.includes('Loading your progress…'));
  assert.ok(html.includes('Loading today’s study time…') && html.includes('Loading your week…'));
  assert.ok(!html.includes('0<span>%'));
});

test('Demo mode is unchanged: computed from the browser’s own data, sample badge kept', () => {
  const html = render(`${COURSE} state.sessions = []; state.history = []; state.attempts = []; V.ui.progressCourse = 'all'; console.log(V.progressView());`, false);
  assert.ok(html.includes('50<span>%') && html.includes('1 completed · 1 remaining · 0 skipped') && html.includes('Timer + manual + sample'));
});
