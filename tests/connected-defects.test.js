// Deployment Step 12: three connected-mode defects found on the staging site, kept fixed.
//  1. After a quiz, the Overview couldn't open ("A little detour"): the companion ran the demo's
//     topic maths on a server attempt, which had no `topics`.
//  2. Saved notes showed "No notes yet" after the course was re-read (e.g. completing a lesson).
//  3. The new-course page said "Frontend demo · Your data stays in this browser." when connected.
import test from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { toFrontendAttempt } from '../src/api/quizzes.js';
import { topicPerformance } from '../src/domain.js';
import { createCourseActions } from '../src/course-actions.js';
import { createNotesActions } from '../src/notes-actions.js';

const ROOT = fileURLToPath(new URL('..', import.meta.url));
// The attempt the API returns (AttemptResult), as on staging: 1/4 Variables, 0/2 Functions.
const serverAttempt = {
  id: 'a1', quiz_id: 'q1', quiz_title: 'Lesson quiz', course_id: 'c1', score: 17, correct: 1, total: 6,
  difficulty: 2, completed_at: '2026-12-01T03:00:00Z',
  topic_results: [{ topic_id: 't1', topic: 'Variables', correct: 1, total: 4, answered: 4 },
    { topic_id: 't2', topic: 'Functions', correct: 0, total: 2, answered: 2 }],
  review: [{ question_id: 'x', prompt: 'P?', type: 'mcq', options: ['a', 'b'], selected: 0, correct_answer: 1, is_correct: false, explanation: '', topic: 'Variables' }],
  topic_performance: [],
};

function render(script, connected) {
  const env = { ...process.env };
  if (connected) env.VITE_API_URL = 'http://localhost:8000'; else delete env.VITE_API_URL;
  const run = spawnSync(process.execPath, ['--input-type=module', '-e', `
    globalThis.window = globalThis; globalThis.localStorage = { getItem: () => null, setItem() {}, removeItem() {} };
    const V = await import('./src/views.js'); const { state } = await import('./src/store.js');
    const { toFrontendAttempt } = await import('./src/api/quizzes.js');
    V.ui.connected = ${connected};
    ${script}`], { cwd: ROOT, env, encoding: 'utf8' });
  assert.equal(run.status, 0, run.stderr);
  return { out: run.stdout, err: run.stderr };
}

// ---------- 1. Overview after a quiz ----------
test('A server attempt carries per-topic counts in the shape the frontend uses', () => {
  const a = toFrontendAttempt(serverAttempt);
  assert.deepEqual(a.topics, { Variables: { correct: 1, total: 4, answered: 4 }, Functions: { correct: 0, total: 2, answered: 2 } });
  assert.deepEqual(topicPerformance([a], 'c1').map(t => [t.topic, t.status]), [['Variables', 'Weak'], ['Functions', 'Not enough data']]);
  assert.deepEqual(toFrontendAttempt({ ...serverAttempt, topic_results: undefined }).topics, {});
});

test('topicPerformance never throws on an attempt without topic counts; demo attempts are unchanged', () => {
  const demo = { courseId: 'c1', completedAt: '2026-11-30', topics: { Loops: { correct: 3, total: 3, answered: 3 } } };
  assert.deepEqual(topicPerformance([{ courseId: 'c1', completedAt: '2026-12-01' }, demo], 'c1').map(t => [t.topic, t.status]), [['Loops', 'Strong']]);
  assert.deepEqual(topicPerformance([demo], 'c1').map(t => [t.topic, t.score, t.status]), [['Loops', 100, 'Strong']]);
});

test('Connected Overview opens after a quiz (the companion reads the server attempt)', () => {
  const { out } = render(`
    V.ui.account = { email: 'a@example.com', role: 'learner' };
    state.courses = [{ id: 'c1', title: 'JS', color: 'sage', modules: [{ id: 'm1', title: 'M', lessons: [{ id: 'l1', title: 'L', status: 'completed', topicIds: ['Variables'], prerequisites: [], minutes: 10 }] }] }];
    state.attempts = [toFrontendAttempt(${JSON.stringify(serverAttempt)})];
    console.log(V.dashboard());`, true);
  assert.match(out, /shishpal-bubble/);                 // the companion card rendered
  assert.doesNotMatch(out, /A little detour/);
});

// ---------- 2. Notes survive a re-read course ----------
const lesson = (id, notes) => ({ id, title: id, locked: false, topicIds: ['T'], prerequisites: [], status: 'not-started', notes });
const course = notes => ({ id: 'c1', title: 'c1', difficulty: 'Beginner', modules: [{ id: 'm1', lessons: [lesson('l1', notes), lesson('l2', null)] }] });

function courseHarness(server) {
  const state = { courses: [course({ summary: 'My edited notes', version: 2 })], settings: {} };
  const V = { ui: {}, getCourse: id => state.courses.find(c => c.id === id) };
  const actions = createCourseActions({ state, V, auth: {}, courses: server, toast() {}, render() {}, navigate() {}, confirmDialog() {},
    closeModal() {}, busy() {}, showApiError() {}, validation() {}, applyAccount() {}, route: () => ({ parts: ['lesson', 'c1', 'l1'] }), e: String });
  return { actions, state };
}

test('Re-reading a course (e.g. after completing a lesson) keeps the notes already loaded', async () => {
  const fromServer = () => { const c = course(null); c.modules[0].lessons[0].status = 'completed'; return c; };   // the mapper sends notes: null
  const one = courseHarness({ get: async () => fromServer() });
  await one.actions.refresh('c1');
  const [l1, l2] = one.state.courses[0].modules[0].lessons;
  assert.deepEqual([l1.status, l1.notes?.summary, l2.notes], ['completed', 'My edited notes', null]);
  const all = courseHarness({ loadAll: async () => [fromServer()] });
  await all.actions.loadWorkspace();
  assert.equal(all.state.courses[0].modules[0].lessons[0].notes?.summary, 'My edited notes');
});

test('A lesson marked "ready" whose notes are missing loads them again instead of showing "No notes yet"', async () => {
  const l1 = lesson('l1', null), c = { id: 'c1', modules: [{ id: 'm1', lessons: [l1] }] };
  const V = { ui: { notes: { l1: { status: 'ready' } } }, getCourse: () => c };
  let gets = 0;
  const actions = createNotesActions({ V, notes: { get: async () => { gets++; return { summary: 'From the server', version: 2 }; } },
    toast() {}, render() {}, confirmDialog() {}, closeModal() {}, busy() {}, showApiError() {}, route: () => ({ parts: ['lesson', 'c1', 'l1'] }) });
  await actions.onRoute();
  assert.deepEqual([gets, l1.notes.summary, V.ui.notes.l1.status], [1, 'From the server', 'ready']);
  await actions.onRoute();                               // loaded and present: not fetched again
  assert.equal(gets, 1);
});

// ---------- 3. Storage wording on the new-course page ----------
test('The new-course page tells the truth about where data is stored', () => {
  const connected = render('console.log(V.courseForm());', true).out;
  assert.match(connected, /Saved to your account on the LearnPath server\./);
  assert.doesNotMatch(connected, /Frontend demo|stays in this browser/);
  const demo = render('console.log(V.courseForm());', false).out;
  assert.match(demo, /Frontend demo · Your data stays in this browser\./);
  assert.doesNotMatch(demo, /Saved to your account on the LearnPath server/);
});
