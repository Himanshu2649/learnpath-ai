// Phase 10I: the PRD's user journeys end to end, through the frontend's own service layer (the
// same code the pages call) against a REAL local FastAPI started by
// backend/scripts/live_test_server.py with LIVE_FAKE_AI=1 (fake YouTube + transcripts, a
// deterministic fake AI instead of Groq, a throwaway database). Not a browser test.
//
//   LEARNPATH_LIVE_JOURNEY_API=http://localhost:8012 node --test tests/journeys-live.test.js
import test from 'node:test';
import assert from 'node:assert/strict';
import { createSessionStore, SESSION_KEY } from '../src/api/session.js';
import { createAuthService } from '../src/api/auth.js';
import { createCourseService } from '../src/api/courses.js';
import { createNotesService } from '../src/api/notes.js';
import { createProgressService, newSubmissionKey } from '../src/api/progress.js';
import { createQuizService } from '../src/api/quizzes.js';
import { createPlannerService } from '../src/api/planner.js';
import { createLocalImportService } from '../src/api/local-import.js';
import { createImportActions } from '../src/import-actions.js';
import { createSeed } from '../src/data.js';
import { KINDS } from '../src/api/errors.js';

const BASE = process.env.LEARNPATH_LIVE_JOURNEY_API;
const skip = !BASE && 'set LEARNPATH_LIVE_JOURNEY_API (live_test_server.py with LIVE_FAKE_AI=1) to run';
const run = `${Date.now()}-${Math.random().toString(16).slice(2, 8)}`;
const PASSWORD = 'correct-horse-battery';
const VIDEO = 'https://www.youtube.com/watch?v=W6NZfCO5SIk';
const every = m => Object.fromEntries([0, 1, 2, 3, 4, 5, 6].map(d => [d, m]));
const day = (date, n) => { const d = new Date(`${date}T12:00:00Z`); d.setUTCDate(d.getUTCDate() + n); return d.toISOString().slice(0, 10); };

function tab(entries = {}) {
  const data = new Map(Object.entries(entries));
  return { data, getItem: k => data.get(k) ?? null, setItem: (k, v) => data.set(k, String(v)), removeItem: k => data.delete(k) };
}
function services(storage) {
  const auth = createAuthService({ baseUrl: BASE, session: createSessionStore({ storage }) });
  return { auth, storage, courses: createCourseService(auth), notes: createNotesService(auth), progress: createProgressService(auth),
    quizzes: createQuizService(auth), planner: createPlannerService(auth), imports: createLocalImportService(auth) };
}
async function learner(name) {
  const s = services(tab());
  s.email = `${name.toLowerCase()}-${run}@example.com`;
  await s.auth.register({ name, email: s.email, password: PASSWORD });
  await s.auth.updateProfile({ timezone: 'UTC' });
  return s;
}
const all = (draft, pick) => Object.fromEntries(draft.questions.map((q, i) => [q.id, pick(q, i)]));

let A, course, lesson, today, attempt, topicId;

test('Journey A — new learner: register → course → path → lesson → notes → timer → complete → quiz → dashboard', { skip }, async () => {
  A = await learner('Asha');
  course = await A.courses.create({ title: 'JavaScript Journey', subject: 'Web development', description: 'Learn JavaScript step by step', difficulty: 'Beginner' });
  const path = await A.courses.generatePath(course.id, { confirm: true });
  const lessons = path.course.modules.flatMap(m => m.lessons);
  assert.ok(path.course.modules.length >= 1 && lessons.length >= 2, 'a path with modules and lessons');
  assert.ok(['ai', 'template'].includes(path.course.pathSource));
  lesson = await A.courses.addLesson(course.id, { module_id: path.course.modules[0].id, title: 'Variables with video', video_url: VIDEO, video_minutes: 12, topics: ['Variables'] });
  const notes = await A.notes.generate(lesson.id);
  assert.deepEqual([notes.source, notes.transcriptStatus], ['ai', 'available']);
  today = (await A.progress.summary()).today;
  await A.progress.setLessonStatus(lesson.id, 'in-progress');
  await A.progress.logSession({ date: today, minutes: 25, source: 'timer', lessonId: lesson.id, key: newSubmissionKey() });
  await A.progress.setLessonStatus(lesson.id, 'completed');
  const { draft } = await A.quizzes.lessonQuiz(lesson.id, 4);
  attempt = await A.quizzes.submit({ ...draft, answers: all(draft, (q, i) => (i === 0 ? 1 : 0)) });   // 1 of 4: Weak
  topicId = draft.questions[0].topicId;
  const s = await A.progress.summary();
  assert.deepEqual([s.lessons.completed, s.study_minutes.today, s.streak.current], [1, 25, 1]);
  assert.equal(attempt.score, 25);
});

test('Journey B — returning learner: refresh restores everything; notes, history, weak topic, practice persist', { skip }, async () => {
  const B = services(A.storage);                                    // a page refresh: same tab storage
  assert.equal((await B.auth.restore()).user.email, A.email);
  const restored = await B.courses.get(course.id);
  assert.equal(restored.modules.flatMap(m => m.lessons).find(l => l.id === lesson.id).status, 'completed');
  assert.equal((await B.notes.get(lesson.id)).source, 'ai');
  assert.equal((await B.quizzes.attempt(attempt.id)).score, 25);
  const perf = await B.quizzes.performance(course.id);
  assert.deepEqual(perf.topics.map(t => [t.topic, t.status]), [['Variables', 'weak']]);
  const recs = (await B.quizzes.recommendations(course.id)).recommendations;
  assert.equal(recs[0].topic_id, topicId);
  const practice = await B.quizzes.practice(course.id, { topicId, count: 4 });
  await B.quizzes.submit({ ...practice.draft, answers: all(practice.draft, () => 1) });
  assert.equal((await B.progress.summary()).lessons.completed, 1);   // unchanged by refresh
});

test('Journey C — study planning: two courses, one shared daily capacity, done / skip / recalculate / revision', { skip }, async () => {
  const css = await A.courses.create({ title: 'CSS Journey', subject: 'Web development', description: 'Style the web', difficulty: 'Beginner' });
  const m = await A.courses.addModule(css.id, 'Basics');
  for (const t of ['Selectors', 'Box model', 'Flexbox']) await A.courses.addLesson(css.id, { module_id: m.id, title: t, video_minutes: 15, topics: ['Layout'] });
  let plan = await A.planner.saveCombined({ startDate: today, deadline: day(today, 30), availability: every(60) });
  assert.deepEqual([plan.combined, plan.mode, plan.courseIds.length], [true, 'all', 2]);
  const perDay = {};
  for (const t of plan.tasks.filter(x => x.status !== 'skipped')) perDay[t.date] = (perDay[t.date] || 0) + t.minutes;
  assert.ok(Object.entries(perDay).every(([d, n]) => n <= 60 || plan.tasks.some(t => t.date === d && t.longSession)));
  const open = plan.tasks.filter(t => t.status === 'planned' && t.lessonId);
  plan = await A.planner.setTask(open[0].id, 'done');
  plan = await A.planner.setTask(open[1].id, 'skipped');
  plan = await A.planner.saveCombined({ startDate: today, deadline: day(today, 30), availability: every(30) });
  assert.equal(plan.tasks.find(t => t.id === open[0].id).status, 'done');            // kept through recalculation
  plan = await A.planner.addRevision(plan.id, topicId);
  assert.ok(plan.tasks.some(t => t.revisionTopicId === topicId && t.title === 'Revise: Variables'));
});

test('Journey D — demo migration: the demo’s own data, exported, previewed, confirmed, imported once', { skip }, async () => {
  const D = await learner('Dana');
  const exported = JSON.stringify(createSeed());                     // what demo mode saves / exports
  const V = { ui: {} }, confirms = [];
  const ui = createImportActions({ V, imports: D.imports, auth: D.auth, storage: tab(), sessionStore: tab(),
    toast() {}, render() {}, confirmDialog: (t, x, action) => confirms.push(action), refresh: async () => {} });
  await ui.loadFile({ size: exported.length, text: async () => exported });
  const preview = V.ui.localImport.preview;
  assert.deepEqual([preview.imported.courses, preview.imported.sessions >= 1, preview.skipped.some(x => x.what === 'plan')], [3, true, true]);
  ui.actions['import-confirm'](); await confirms.at(-1)();
  assert.equal(V.ui.localImport.phase, 'done');
  const titles = (await D.courses.loadAll()).map(c => c.title).sort();
  assert.deepEqual(titles, ['JavaScript Essentials', 'Python, from the Ground Up', 'The Art of UI Design']);
  assert.ok((await D.progress.summary()).lessons.completed >= 7);    // the demo's 5 + 2 completed lessons
  await ui.run();
  assert.deepEqual([V.ui.localImport.phase, (await D.courses.loadAll()).length], ['already', 3]);
});

test('Journey E — account isolation across every kind of data', { skip }, async () => {
  const E = await learner('Eve');
  const [mine] = await A.planner.list();
  const session = (await A.progress.sessions())[0];
  const nf = err => err.kind === KINDS.NOT_FOUND;
  await assert.rejects(E.courses.get(course.id), nf);
  await assert.rejects(E.courses.updateLesson(lesson.id, { title: 'Hacked' }), nf);
  await assert.rejects(E.notes.get(lesson.id), nf);
  await assert.rejects(E.quizzes.attempt(attempt.id), nf);
  await assert.rejects(E.quizzes.performance(course.id), nf);
  await assert.rejects(E.progress.summary(course.id), nf);
  await assert.rejects(E.progress.deleteSession(session.id), nf);
  await assert.rejects(E.planner.get(mine.id), nf);
  await assert.rejects(E.progress.setLessonStatus(lesson.id, 'completed'), nf);
  assert.deepEqual([await E.courses.loadAll(), await E.planner.list(), await E.progress.sessions()], [[], [], []]);
  assert.equal((await A.courses.get(course.id)).modules.flatMap(m => m.lessons).find(l => l.id === lesson.id).title, 'Variables with video');
});

test('Journey F — failure recovery: honest errors and no lost or doubled data', { skip }, async () => {
  const before = await A.progress.summary();
  const down = services(tab());
  await assert.rejects(createCourseService(createAuthService({ baseUrl: 'http://127.0.0.1:9', session: createSessionStore({ storage: tab() }) })).loadAll(), err => err.kind === KINDS.NETWORK);
  await assert.rejects(A.auth.forCurrentAccount(signal => A.auth.client.get('/api/courses', { signal, timeout: 1 })), err => err.kind === KINDS.TIMEOUT);
  const forged = tab({ [SESSION_KEY]: JSON.stringify({ token: 'a.b.c', expiresAt: Date.now() + 3_600_000, user: { id: 'x', name: 'x', email: 'x@example.com' } }) });
  await assert.rejects(services(forged).courses.loadAll(), err => err.kind === KINDS.UNAUTHORIZED);
  assert.equal(forged.getItem(SESSION_KEY), null);                     // the rejected session is forgotten
  await assert.rejects(A.courses.create({ title: '', subject: '', description: '', difficulty: 'Beginner' }), err => err.kind === KINDS.VALIDATION);
  const key = newSubmissionKey(), body = { date: today, minutes: 10, source: 'manual', key };
  const first = await A.progress.logSession(body);
  assert.equal((await A.progress.logSession(body)).id, first.id);      // a duplicate request: same row
  const { draft } = await A.quizzes.lessonQuiz(lesson.id, 3);
  const once = await A.quizzes.submit({ ...draft, answers: all(draft, () => 1) });
  await assert.rejects(A.quizzes.submit({ ...draft, answers: all(draft, () => 1) }), err => err.code === 'already_submitted' && err.details.attempt_id === once.id);
  const pending = A.progress.summary();
  A.auth.logout();                                                     // a stale response after logout
  await assert.rejects(pending, err => err.kind === KINDS.ABORTED);
  const again = services(tab());
  await again.auth.login({ email: A.email, password: PASSWORD });
  const after = await again.progress.summary();
  assert.equal(after.lessons.completed, before.lessons.completed);    // confirmed data intact
  assert.equal(after.study_minutes.all_time, before.study_minutes.all_time + 10);
  assert.ok(down);
});
