// Phase 10G: plan mapping, loading, building / recalculating (individual and combined), following
// tasks, rescheduling, revisions and removal — fake planner service, stand-in UI helpers.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createPlannerActions, reasonText } from '../src/planner-actions.js';
import { toFrontendPlan, toPlanBody } from '../src/api/planner.js';
import { ApiError, KINDS } from '../src/api/errors.js';

const WEEK = { mon: 60, tue: 60, wed: 60, thu: 60, fri: 60, sat: 0, sun: 0 };
const plan = (over = {}) => ({
  id: 'p1', course_id: 'c1', course_ids: ['c1'], combined: false, course_mode: 'course', start_date: '2026-11-30', deadline: '2026-12-13',
  availability: WEEK, today: '2026-11-30', health: 'on-track', health_label: 'On track', shortfall_minutes: 0, finish_date: '2026-12-04',
  at_risk_options: null, this_week: { start: '2026-11-30', end: '2026-12-06', planned_minutes: 60, done_minutes: 0 },
  generated_at: '2026-11-30T10:00:00Z', needs_recalculation: false, recalculation_reasons: [], view: 'all',
  tasks: [{ id: 't1', course_id: 'c1', date: '2026-11-30', lesson_id: 'l1', revision_topic_id: null, title: 'Meet JS', planned_minutes: 30, status: 'planned', long_session: false },
    { id: 't2', course_id: 'c1', date: '2026-12-01', lesson_id: 'l2', revision_topic_id: null, title: 'Variables', planned_minutes: 30, status: 'planned', long_session: false }],
  ...over });
const combined = (over = {}) => plan({ id: 'p9', course_id: null, course_ids: ['c1', 'c2'], combined: true, course_mode: 'all', ...over });

function harness(service = {}) {
  const state = { plan: [], courses: [{ id: 'c1' }, { id: 'c2' }] };
  const V = { ui: {} };
  const log = { toasts: [], dialogs: [], renders: 0, busy: [], formErrors: [], refreshed: [], changed: 0 };
  const calls = [];
  const planner = {
    list: async () => [{ id: 'p1' }],
    get: async id => toFrontendPlan(plan({ id })),
    saveCourse: async (courseId, settings) => { calls.push(['course', courseId, settings]); return toFrontendPlan(plan()); },
    saveCombined: async (settings, opts) => { calls.push(['combined', settings, opts]); return toFrontendPlan(combined()); },
    remove: async id => { calls.push(['remove', id]); },
    setTask: async (id, status) => { calls.push(['task', id, status]); return toFrontendPlan(plan({ tasks: plan().tasks.map(t => (t.id === id ? { ...t, status: status === 'done' ? 'done' : 'skipped' } : t)) })); },
    rescheduleMissed: async id => { calls.push(['reschedule', id]); return toFrontendPlan({ ...plan(), rescheduled: 2 }); },
    addRevision: async (id, topic) => { calls.push(['revision', id, topic]); return toFrontendPlan(plan()); },
    ...service,
  };
  const actions = createPlannerActions({ state, V, planner,
    toast: (m, e = false) => log.toasts.push([m, e]), render: () => { log.renders++; },
    confirmDialog: (t, x, action, label) => log.dialogs.push({ t, x, action, label }),
    busy: (form, on) => log.busy.push(on), showApiError: (form, error) => log.formErrors.push(error.message),
    refreshCourse: async id => { log.refreshed.push(id); }, onChange: () => { log.changed++; } });
  return { actions, state, V, log, calls };
}
const btn = (data = {}) => ({ disabled: false, isConnected: true, setAttribute() {}, removeAttribute() {}, dataset: data });
const settings = { startDate: '2026-11-30', deadline: '2026-12-13', availability: { 0: 0, 1: 60, 2: 60, 3: 60, 4: 60, 5: 60, 6: 0 } };

test('Server plan → the planner view’s plan; settings → the API body (Sunday = 0 ↔ "sun")', () => {
  const p = toFrontendPlan(plan({ health: 'at-risk', health_label: 'At risk', at_risk_options: { increase_daily_time: 13, extend_deadline: '2026-12-20', skip_content_minutes: 90 } }));
  assert.deepEqual([p.healthLabel, p.availability[1], p.availability[0], p.atRiskOptions.increase_daily_time], ['At risk', 60, 0, 13]);
  assert.deepEqual(p.tasks[0], { id: 't1', courseId: 'c1', date: '2026-11-30', lessonId: 'l1', revisionTopicId: null, title: 'Meet JS', minutes: 30, status: 'planned', longSession: false });
  assert.deepEqual(toPlanBody(settings), { start_date: '2026-11-30', deadline: '2026-12-13', availability: WEEK });
  assert.equal(reasonText(['new_courses', 'durations_changed']), 'you have a new course that isn’t in this plan yet; lesson times changed (for example your level)');
});

test('Loading reads every plan from the server; the dashboard’s tasks are the server’s tasks', async () => {
  const { actions, state, V } = harness({ list: async () => [{ id: 'p1' }, { id: 'p9' }],
    get: async id => toFrontendPlan(id === 'p9' ? combined({ course_ids: ['c2'], tasks: [{ ...plan().tasks[0], id: 't9', course_id: 'c2' }] }) : plan()) });
  await actions.load();
  assert.equal(V.ui.planner.status, 'ready');
  assert.deepEqual(state.plan.map(t => t.id).sort(), ['t1', 't2', 't9']);
  assert.equal(actions.planFor('all').id, 'p9');
  assert.equal(actions.planFor('c1').id, 'p1');
});

test('A slow load can’t overwrite a newer change (stale-response guard)', async () => {
  let release;
  const { actions, V } = harness({ list: () => new Promise(r => { release = r; }) });
  const loading = actions.load();
  await actions.save(null, { selection: 'c1', settings });            // finishes first
  release([]);                                                          // the old load says "no plans"
  await loading;
  assert.deepEqual(V.ui.planner.plans.map(p => p.id), ['p1']);
});

test('Building: a course plan, or a combined plan for every course (null) or chosen ones', async () => {
  const { actions, calls, log, V } = harness({ saveCombined: async (s, o) => { calls.push(['combined', s, o]); return toFrontendPlan(combined({ excluded_course_ids: ['c3'] })); } });
  await actions.save({}, { selection: 'c1', settings });
  await actions.save({}, { selection: 'all', settings });
  await actions.save({}, { selection: 'all', settings, courseIds: ['c2'] });
  assert.deepEqual(calls.map(c => c[0] === 'course' ? [c[0], c[1]] : [c[0], c[2].courseIds, c[2].moveExisting]),
    [['course', 'c1'], ['combined', null, false], ['combined', ['c2'], false]]);
  assert.deepEqual(V.ui.planner.excluded, ['c3']);                     // offered "Move into this plan"
  assert.deepEqual(log.busy, [true, false, true, false, true, false]);
});

test('A course that has its own plan: combined asks to move it (never silently); a single plan explains', async () => {
  const conflict = new ApiError({ kind: KINDS.CONFLICT, status: 409, code: 'course_in_other_plan', message: 'x', details: { courses: [{ course_id: 'c1', plan_id: 'p1' }] } });
  let first = true;
  const h = harness({ saveCombined: async (s, o) => { h.calls.push(['combined', o]); if (first) { first = false; throw conflict; } return toFrontendPlan(combined({ moved_plan_ids: ['p1'] })); } });
  await h.actions.save({}, { selection: 'all', settings, courseIds: ['c1', 'c2'] });
  assert.equal(h.log.dialogs.at(-1).label, 'Move into combined plan');
  assert.equal(h.calls.length, 1);                                     // Cancel = nothing more sent
  await h.log.dialogs.at(-1).action();
  assert.deepEqual(h.calls.at(-1), ['combined', { courseIds: ['c1', 'c2'], moveExisting: true }]);
  assert.match(h.log.toasts.at(-1)[0], /One course plan was moved in with its completed work/);
  const single = harness({ saveCourse: async () => { throw conflict; } });
  await single.actions.save({}, { selection: 'c1', settings });
  assert.equal(single.log.dialogs.length, 0);
  assert.match(single.log.toasts.at(-1)[0], /part of your all-courses plan/);
});

test('Invalid dates / a week with no time: the server’s message is shown on the form', async () => {
  const { actions, log } = harness({ saveCourse: async () => { throw new ApiError({ kind: KINDS.VALIDATION, status: 422, code: 'validation_error', message: 'The deadline must be on or after the start date.' }); } });
  await actions.save({}, { selection: 'c1', settings });
  assert.deepEqual(log.formErrors, ['The deadline must be on or after the start date.']);
});

test('Completing a task: one request even on a double click; the lesson and dashboard refresh', async () => {
  let release;
  const { actions, log, calls, state } = harness();
  await actions.load();
  const slow = harness({ setTask: () => new Promise(r => { release = r; }) });
  await slow.actions.load();
  const first = slow.actions.actions['task-complete'](btn({ id: 't1' }));
  await slow.actions.actions['task-complete'](btn({ id: 't1' }));
  release(toFrontendPlan(plan()));
  await first;
  assert.equal(slow.log.toasts[0][0], 'Still working on your plan…');
  await actions.actions['task-complete'](btn({ id: 't1' }));
  assert.deepEqual(calls.at(-1), ['task', 't1', 'done']);
  assert.equal(state.plan.find(t => t.id === 't1').status, 'done');   // the server's answer
  assert.deepEqual([log.refreshed, log.changed], [['c1'], 1]);
});

test('A task the server refuses (prerequisites) keeps the plan as it was', async () => {
  const { actions, log, state } = harness({ setTask: async () => { throw new ApiError({ kind: KINDS.CONFLICT, status: 409, code: 'prerequisites_incomplete', message: 'Complete or skip its prerequisites first' }); } });
  await actions.load();
  await actions.actions['task-skip'](btn({ id: 't2' }));
  assert.deepEqual(log.toasts.at(-1), ['Complete or skip its prerequisites first', true]);
  assert.equal(state.plan.find(t => t.id === 't2').status, 'planned');
});

test('Reschedule missed, recalculate with the plan’s own settings, add a revision', async () => {
  const { actions, V, calls, log } = harness();
  await actions.load();
  V.ui.plannerSelection = 'c1';
  await actions.actions['planner-reschedule'](btn());
  assert.equal(log.toasts.at(-1)[0], '2 missed tasks rescheduled. A fresh start!');
  await actions.actions['planner-recalculate'](btn());
  assert.deepEqual(calls.at(-1), ['course', 'c1', { startDate: '2026-11-30', deadline: '2026-12-13', availability: toFrontendPlan(plan()).availability }]);
  await actions.actions['revision-add'](btn({ plan: 'p1', topicId: 'tp1' }));
  assert.deepEqual(calls.at(-1), ['revision', 'p1', 'tp1']);
  const again = harness({ addRevision: async () => { throw new ApiError({ kind: KINDS.CONFLICT, status: 409, code: 'revision_exists', message: 'x' }); } });
  await again.actions.actions['revision-add'](btn({ plan: 'p1', topicId: 'tp1' }));
  assert.deepEqual(again.log.toasts.at(-1), ['This revision is already in your plan.', false]);
});

test('Recalculating a combined plan keeps its mode: "all" sends null, "selected" its courses', async () => {
  const { actions, V, calls } = harness({ list: async () => [{ id: 'p9' }], get: async () => toFrontendPlan(combined({ course_mode: 'selected', course_ids: ['c2'] })) });
  await actions.load();
  V.ui.plannerSelection = 'all';
  await actions.actions['planner-recalculate'](btn());
  assert.deepEqual(calls.at(-1)[2], { courseIds: ['c2'] });
});

test('Removing a plan asks first; afterwards its tasks are gone and nothing else is touched', async () => {
  const { actions, V, state, log, calls } = harness();
  await actions.load();
  V.ui.plannerSelection = 'c1';
  await actions.actions['planner-delete'](btn());
  assert.equal(calls.length, 0);                                       // Cancel = nothing sent
  await log.dialogs.at(-1).action();
  assert.deepEqual([calls.at(-1), V.ui.planner.plans, state.plan], [['remove', 'p1'], [], []]);
  assert.match(log.dialogs[0].x, /Lesson progress, study time, quiz results and history are kept/);
});

test('Backend down: a clear error with a retry; logout clears plans; cancelled requests stay silent', async () => {
  const down = harness({ list: async () => { throw new ApiError({ kind: KINDS.NETWORK, message: 'x' }); } });
  await down.actions.load();
  assert.equal(down.V.ui.planner.status, 'error');
  const aborted = harness({ setTask: async () => { throw new ApiError({ kind: KINDS.ABORTED, message: 'x' }); } });
  await aborted.actions.load();
  await aborted.actions.actions['task-complete'](btn({ id: 't1' }));
  assert.equal(aborted.log.toasts.length, 0);
  const { actions, state, V } = harness();
  await actions.load();
  actions.reset();
  assert.deepEqual([state.plan, V.ui.planner.plans], [[], []]);
});
