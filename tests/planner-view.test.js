// Phase 10G: in connected mode the planner, dashboard and recommendations show the SERVER's plan
// (health, shortfall, options, missed tasks, recalculation reasons, today in the learner's zone);
// demo mode still renders its own planner.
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
    const { toFrontendPlan } = await import('./src/api/planner.js');
    V.ui.connected = ${connected};
    const course = (id, title) => ({ id, title, subject: 'Web', description: '', difficulty: 'Beginner', color: 'sage', prerequisites: [], goal: null,
      modules: [{ id: 'm-' + id, title: 'M', locked: false, lessons: [{ id: 'l-' + id, title: 'Lesson ' + title, status: 'not-started', minutes: 30, videoMinutes: 20, topicIds: ['DOM'], prerequisites: [], objectives: [], notes: null }] }] });
    if (${connected}) state.courses = [course('c1', 'JS'), course('c2', 'CSS')];
    const task = (id, cid, date, status, extra = {}) => ({ id, course_id: cid, date, lesson_id: 'l-' + cid, revision_topic_id: null, title: 'Task ' + id, planned_minutes: 30, status, long_session: false, ...extra });
    const plan = over => toFrontendPlan({ id: 'p9', course_id: null, course_ids: ['c1', 'c2'], combined: true, course_mode: 'all', start_date: '2026-11-23', deadline: '2026-12-02',
      availability: { mon: 60, tue: 60, wed: 60, thu: 60, fri: 60, sat: 0, sun: 0 }, today: '2026-11-30', health: 'on-track', health_label: 'On track', shortfall_minutes: 0,
      finish_date: '2026-12-01', at_risk_options: null, this_week: { start: '2026-11-30', end: '2026-12-06', planned_minutes: 90, done_minutes: 30 },
      generated_at: '2026-11-30T09:00:00Z', needs_recalculation: false, recalculation_reasons: [], view: 'all',
      tasks: [task('a', 'c1', '2026-11-27', 'missed'), task('b', 'c1', '2026-11-30', 'done'), task('c', 'c2', '2026-11-30', 'planned', { long_session: true })], ...over });
    ${script}`], { cwd: ROOT, env, encoding: 'utf8' });
  assert.equal(run.status, 0, run.stderr);
  return run.stdout;
}
const text = html => html.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ');

test('Demo mode still renders its own planner (no account wording, no course checklist)', () => {
  const html = render('console.log(V.plannerView());', false);
  assert.match(html, /id="planner-form"/);
  assert.doesNotMatch(html, /Courses in this plan|Loading your study plan|Remove this plan/);
});

test('Connected, before the server answers: “Loading”, never the demo’s local plan', () => {
  const html = render(`state.plan = [{ id: 'local', courseId: 'c1', date: '2026-11-30', title: 'LOCAL', minutes: 5, status: 'planned' }];
    V.ui.planner = { status: 'loading', plans: [] }; console.log(V.plannerView());`);
  assert.match(text(html), /Loading your study plan/);
  assert.doesNotMatch(html, /LOCAL|YOUR PLAN IS/);
});

test('An on-track combined plan: the server’s week numbers, Today in the learner’s zone, missed + reschedule', () => {
  const html = render(`V.ui.planner = { status: 'ready', plans: [plan({})], excluded: [] }; V.ui.plannerView = 'today'; console.log(V.plannerView());`);
  const t = text(html);
  assert.match(t, /YOUR PLAN IS ON TRACK/);
  assert.match(t, /30 min completed of 1h 30m planned this week|30m completed of 1h 30m planned this week/);
  assert.match(t, /Monday, November 30/);                              // the server's "today"
  assert.match(html, /Task b/); assert.match(html, /Task c/); assert.match(t, /Long session/);
  assert.match(t, /1 missed task\. A fresh start is always an option/);
  assert.match(html, /data-action="planner-reschedule"/);
  assert.match(t, /Courses in this plan/);
  assert.match(html, /name="plan-courses" value="c1"[^>]*checked/);
  assert.match(html, /data-action="planner-delete"/);
});

test('At risk: the server’s shortfall, finish date and the three options with its numbers', () => {
  const html = render(`V.ui.planner = { status: 'ready', plans: [plan({ health: 'at-risk', health_label: 'At risk', shortfall_minutes: 90, finish_date: '2026-12-04',
    at_risk_options: { increase_daily_time: 15, extend_deadline: '2026-12-04', skip_content_minutes: 90 } })], excluded: [] }; console.log(V.plannerView());`);
  const t = text(html);
  assert.match(t, /YOUR PLAN IS AT RISK/);
  assert.match(t, /1h 30m of study falls after your deadline\. Estimated finish: Dec 4/);
  assert.match(t, /Increase daily time \(\+15m a day\)|Increase daily time \(\+15 min a day\)/);
  assert.match(t, /Extend deadline \(to Dec 4\)/);
  assert.match(t, /Skip known content \(1h 30m\)/);
});

test('New course / changed lessons: the reasons and a Recalculate button; excluded courses offer a move', () => {
  const html = render(`V.ui.planner = { status: 'ready', plans: [plan({ needs_recalculation: true, recalculation_reasons: ['new_courses'] })], excluded: ['c3'] }; console.log(V.plannerView());`);
  const t = text(html);
  assert.match(t, /Your courses changed since this plan was made: you have a new course that isn’t in this plan yet/);
  assert.match(t, /1 course keeps its own plan, so it isn’t in this one/);
  assert.match(html, /data-action="planner-move"/);
});

test('A course inside the combined plan: its tasks only, and it can’t get a second plan here', () => {
  const html = render(`V.ui.planner = { status: 'ready', plans: [plan({})], excluded: [] }; V.ui.plannerView = 'today';
    console.log(V.plannerView(new URLSearchParams('course=c2')));`);
  const t = text(html);
  assert.match(html, /Task c/); assert.doesNotMatch(html, /Task b/);
  assert.match(t, /This course is part of your all-courses plan/);
  assert.match(html, /<button type="submit" class="btn btn-primary w-100" disabled>/);
  assert.doesNotMatch(html, /data-action="planner-delete"/);
});

test('No plan yet, no courses, nothing left, and the backend unreachable', () => {
  const none = text(render(`V.ui.planner = { status: 'ready', plans: [], excluded: [] }; console.log(V.plannerView());`));
  assert.match(none, /Your calendar is a blank canvas\. Tell us when you can study and we’ll build one plan for your courses/);
  const empty = text(render(`state.courses = []; V.ui.planner = { status: 'ready', plans: [], excluded: [] }; console.log(V.plannerView());`));
  assert.match(empty, /A plan starts with a direction/);
  const done = text(render(`V.ui.planner = { status: 'ready', plans: [plan({ tasks: [] })], excluded: [] }; console.log(V.plannerView());`));
  assert.match(done, /Nothing left to schedule/);
  const down = render(`V.ui.planner = { status: 'error', plans: [], error: 'We can’t reach LearnPath right now.' }; console.log(V.plannerView());`);
  assert.match(text(down), /Your study plan couldn’t be loaded\. We can’t reach LearnPath right now\./);
  assert.match(down, /data-action="planner-retry"/);
});

test('Recommendations: “Add revision to plan” names the server’s plan; without a plan, a hint', () => {
  const rec = add => `V.ui.quizData = { c1: { status: 'ready', recommendations: [{ topic_id: 't1', topic: 'DOM', score: 25, revision_lessons: [], practice_quiz: {}, add_to_plan: ${add} }] } };`;
  const html = render(`${rec("{ method: 'POST', path: '/api/study-plans/p9/revision-tasks', body: { topic_id: 't1' } }")} console.log(V.recommendations('c1'));`);
  assert.match(html, /data-action="revision-add"[^>]*data-topic-id="t1" data-plan="p9"/);
  const none = render(`${rec('null')} console.log(V.recommendations('c1'));`);
  assert.doesNotMatch(none, /revision-add/);
  assert.match(text(none), /Build a study plan for this course to add revision to it/);
});

test('Dashboard “On your horizon”: loading until the plan arrives, then the server’s tasks for today', () => {
  const loading = text(render(`V.ui.planner = { status: 'loading', plans: [] }; console.log(V.dashboard());`));
  assert.match(loading, /Loading your plan…/);
  const ready = render(`V.ui.planner = { status: 'ready', plans: [plan({})], excluded: [] }; state.plan = V.ui.planner.plans[0].tasks;
    V.ui.metrics = { all: { summary: null } }; console.log(V.dashboard());`);
  assert.doesNotMatch(text(ready), /Loading your plan…/);
});
