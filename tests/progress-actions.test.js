// Phase 10E: timer, study sessions, lesson status and server metrics — with a fake clock, a fake
// progress service and stand-in UI helpers (no browser, no server).
import test from 'node:test';
import assert from 'node:assert/strict';
import { createProgressActions, timerSeconds } from '../src/progress-actions.js';
import { metricsFor, clearMetrics, serverStreak, DASH } from '../src/server-metrics.js';
import { ApiError, KINDS } from '../src/api/errors.js';

let now = 1_000_000;
Date.now = () => now;                                  // a deterministic clock for every test
const advance = seconds => { now += seconds * 1000; };

function memoryStorage() {
  const data = new Map();
  return { data, getItem: k => data.get(k) ?? null, setItem: (k, v) => data.set(k, String(v)), removeItem: k => data.delete(k) };
}

function harness(service = {}, { hash = 'lesson/c1/l1' } = {}) {
  globalThis.sessionStorage = memoryStorage();
  clearMetrics();
  const lesson = { id: 'l1', title: 'L1', status: 'not-started', previousStatus: null };
  const course = { id: 'c1', modules: [{ id: 'm1', lessons: [lesson] }] };
  const state = { timer: null, courses: [course], settings: {} };
  const V = { ui: {}, getCourse: () => course };
  const log = { toasts: [], renders: 0, dialogs: [], refreshed: 0, closed: 0, hash, sent: [] };
  const progress = {
    logSession: async s => { log.sent.push(s); return { id: 's1', ...s }; },
    setLessonStatus: async (id, status) => { log.sent.push({ id, status }); return {}; },
    summary: async () => ({ streak: { current: 1, longest: 3, message: 'Keep showing up for yourself.' } }),
    activity: async () => ({ days: [], recent: [] }), sessions: async () => [],
    ...service,
  };
  const auth = { session: { user: { id: 'u1', timezone: 'UTC' } } };
  const actions = createProgressActions({
    state, V, progress, auth, toast: (m, e = false) => log.toasts.push([m, e]), render: () => { log.renders++; },
    route: () => ({ parts: log.hash.split('/') }), confirmDialog: (t, x, action, label) => log.dialogs.push({ t, action, label }),
    closeModal: () => { log.closed++; }, localDate: () => '2026-11-30', refreshCourse: async () => { log.refreshed++; },
  });
  return { actions, state, V, log, lesson, course };
}
const btn = () => ({ disabled: false, isConnected: true, setAttribute() {}, removeAttribute() {}, dataset: {} });

// ---------- timer ----------

test('Elapsed time = banked seconds + time since the last resume; paused time never counts', () => {
  const t = { elapsed: 0, running: true, startedAt: now };
  advance(90);
  assert.equal(timerSeconds(t), 90);
  const paused = { elapsed: timerSeconds(t), running: false, startedAt: t.startedAt };
  advance(600);                                        // ten minutes away: paused
  assert.equal(timerSeconds(paused), 90);
  assert.equal(timerSeconds(null), 0);
});

test('Start → pause → resume → stop saves only the studied minutes, once, with an idempotency key', async () => {
  const { actions, state, log, course, lesson } = harness();
  await actions.actions['timer-start'](btn(), { c: course, l: lesson });
  assert.deepEqual(log.sent[0], { id: 'l1', status: 'in-progress' });   // opening the timer = in progress
  advance(10 * 60);
  actions.actions['timer-pause']();
  advance(30 * 60);                                    // a long break: not counted
  actions.actions['timer-resume']();
  advance(5 * 60);
  await actions.actions['timer-stop']();
  const saved = log.sent.at(-1);
  assert.equal(saved.minutes, 15);
  assert.deepEqual([saved.source, saved.lessonId, saved.date], ['timer', 'l1', '2026-11-30']);
  assert.match(saved.key, /^[0-9a-f-]{36}$/);
  assert.equal(state.timer, null);
  assert.match(log.toasts.at(-1)[0], /15 min of focused study saved/);
});

test('Under one minute is discarded without a request (FR-3.1)', async () => {
  const { actions, state, log, course, lesson } = harness();
  lesson.status = 'in-progress';
  await actions.actions['timer-start'](btn(), { c: course, l: lesson });
  advance(40);
  await actions.actions['timer-stop']();
  assert.equal(log.sent.length, 0);
  assert.equal(state.timer, null);
  assert.deepEqual(log.toasts.at(-1), ['Session under 1 minute discarded.', false]);
});

test('A failed save keeps the session; Try again resends the SAME key (no double count)', async () => {
  const keys = [];
  const answers = [new ApiError({ kind: KINDS.TIMEOUT }), null];
  const { actions, V, log, course, lesson } = harness({ logSession: async s => { keys.push(s.key); const a = answers.shift(); if (a) throw a; return { id: 's1' }; } });
  lesson.status = 'in-progress';
  await actions.actions['timer-start'](btn(), { c: course, l: lesson });
  advance(20 * 60);
  await actions.actions['timer-stop']();
  assert.equal(V.ui.unsavedSession.body.minutes, 20);
  assert.match(log.toasts.at(-1)[0], /isn’t saved yet/);
  assert.ok(globalThis.sessionStorage.data.get('learnpath:unsaved-session:u1'));   // survives a refresh
  await actions.actions['study-retry'](btn());
  assert.equal(keys.length, 2);
  assert.equal(keys[0], keys[1]);                      // the server stores it at most once
  assert.equal(V.ui.unsavedSession, null);
  assert.equal(globalThis.sessionStorage.data.has('learnpath:unsaved-session:u1'), false);
});

test('Rapid clicks while saving send one request', async () => {
  let release, calls = 0;
  const { actions, V, log } = harness({ logSession: () => { calls++; return new Promise(r => { release = r; }); } });
  V.ui.unsavedSession = { key: 'k1', body: { date: '2026-11-30', minutes: 12, source: 'timer', lessonId: 'l1' } };
  const first = actions.actions['study-retry'](btn());
  await actions.actions['study-retry'](btn());
  assert.equal(calls, 1);
  release({ id: 's1' });
  await first;
  assert.equal(log.toasts.filter(t => /already being saved/.test(t[0])).length, 0);   // guarded by `once`
});

test('A refresh restores the timer paused, counting time only up to the page closing', async () => {
  const { actions, state, course, lesson } = harness();
  lesson.status = 'in-progress';
  await actions.actions['timer-start'](btn(), { c: course, l: lesson });
  advance(7 * 60);
  actions.freeze();                                    // pagehide: the tab is refreshed or closed
  advance(60 * 60);                                    // an hour later the page is opened again
  state.timer = null;
  actions.restore();
  assert.equal(state.timer.running, false);
  assert.equal(Math.round(timerSeconds(state.timer)), 7 * 60);
});

test('A timer lost without a clean exit counts only up to its last checkpoint', async () => {
  const { actions, state, course, lesson } = harness();
  lesson.status = 'in-progress';
  await actions.actions['timer-start'](btn(), { c: course, l: lesson });
  advance(30); actions.checkpoint();                   // every 30 s
  advance(30); actions.checkpoint();
  advance(25);                                         // then the tab dies (no pagehide)
  state.timer = null;
  actions.restore();
  assert.equal(Math.round(timerSeconds(state.timer)), 60);   // never more than was checkpointed
});

test('Logout drops the account’s timer and numbers from memory', () => {
  const { actions, state, V } = harness();
  state.timer = { elapsed: 120, running: false, startedAt: now };
  V.ui.unsavedSession = { key: 'k' };
  actions.reset();
  assert.deepEqual([state.timer, V.ui.unsavedSession, metricsFor(null)], [null, null, null]);
});

// ---------- lesson status ----------

test('Completing twice sends one request; prerequisites and skipped lessons get clear messages', async () => {
  const answers = [null, new ApiError({ kind: KINDS.CONFLICT, status: 409, code: 'prerequisites_incomplete', message: 'x' })];
  const { actions, log, course, lesson } = harness({ setLessonStatus: async (id, status) => { log.sent.push(status); const a = answers.shift(); if (a) throw a; } });
  await actions.actions['lesson-complete'](btn(), { c: course, l: lesson });
  assert.deepEqual(log.sent, ['completed']);
  assert.equal(log.refreshed, 1);                       // the course is re-read from the server
  lesson.status = 'completed';
  await actions.actions['lesson-complete'](btn(), { c: course, l: lesson });
  assert.deepEqual(log.sent, ['completed']);           // already completed: nothing sent
  lesson.status = 'not-started';
  await actions.actions['lesson-complete'](btn(), { c: course, l: lesson });
  assert.deepEqual(log.toasts.at(-1), ['Complete or skip the prerequisites first.', true]);
});

test('Completing a lesson with its timer running saves the time first', async () => {
  const { actions, log, course, lesson } = harness();
  lesson.status = 'in-progress';
  await actions.actions['timer-start'](btn(), { c: course, l: lesson });
  advance(12 * 60);
  await actions.actions['lesson-complete'](btn(), { c: course, l: lesson });
  assert.deepEqual(log.sent.map(x => x.status || `session ${x.minutes}`), ['session 12', 'completed']);
});

test('Skipping remembers nothing locally: un-skipping restores the server’s previous status', async () => {
  const { actions, log, course, lesson } = harness();
  await actions.actions['lesson-skip'](btn(), { c: course, l: lesson });
  assert.equal(log.sent.at(-1).status, 'skipped');
  lesson.status = 'skipped'; lesson.previousStatus = 'in-progress';   // as the server reports it
  await actions.actions['lesson-skip'](btn(), { c: course, l: lesson });
  assert.equal(log.sent.at(-1).status, 'in-progress');
});

// ---------- server metrics ----------

test('Metrics load per scope; an older answer can’t replace a newer one', async () => {
  const releases = [];
  const { actions } = harness({ summary: () => new Promise(r => releases.push(r)) });
  const first = actions.loadMetrics(null);
  const second = actions.loadMetrics(null);
  releases[1]({ streak: { current: 5, longest: 5, message: 'new' } });
  releases[0]({ streak: { current: 1, longest: 1, message: 'old' } });
  await Promise.all([first, second]);
  assert.equal(metricsFor(null).summary.streak.current, 5);
});

test('Until loaded, streaks show "—", never an invented 0', async () => {
  harness();
  assert.deepEqual([serverStreak(null).current, serverStreak(null).longest], [DASH, DASH]);
  const { actions } = harness({ summary: async () => ({ streak: { current: 2, longest: 4, message: 'Keep showing up for yourself.' } }),
    activity: async () => ({ days: [{ date: '2026-11-29', minutes: 15, active: true }, { date: '2026-11-30', minutes: 0, active: false }], recent: [] }) });
  await actions.loadMetrics(null);
  const s = serverStreak(null);
  assert.deepEqual([s.current, s.longest, [...s.dates]], [2, 4, ['2026-11-29']]);
});

test('Manual log uses one key per form, so a resubmit after a failure can’t duplicate it', async () => {
  const keys = [];
  const answers = [new ApiError({ kind: KINDS.NETWORK }), null];
  const { actions, log } = harness({ logSession: async s => { keys.push(s.key); const a = answers.shift(); if (a) throw a; return { id: 's' }; } });
  const form = { dataset: {} };
  const values = { 'session-date': '2026-11-30', 'session-minutes': '25', 'session-course': '', 'session-lesson': '' };
  await actions.manualLog(form, values);
  assert.equal(log.closed, 0);                          // failed: the dialog stays open
  await actions.manualLog(form, values);
  assert.equal(keys[0], keys[1]);
  assert.equal(log.closed, 1);
});
