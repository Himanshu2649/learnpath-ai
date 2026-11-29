// Phase 10C live check: courses, paths and imports through the frontend's course service
// against a REAL local FastAPI started by backend/scripts/live_test_server.py (YouTube replaced
// by fixed test data, mock AI, throwaway database). Skipped unless LEARNPATH_LIVE_API is set.
//
//   LEARNPATH_LIVE_API=http://localhost:8010 node --test tests/courses-live.test.js
import test from 'node:test';
import assert from 'node:assert/strict';
import { createSessionStore } from '../src/api/session.js';
import { createAuthService } from '../src/api/auth.js';
import { createCourseService } from '../src/api/courses.js';
import { KINDS } from '../src/api/errors.js';
import { validateState } from '../src/domain.js';
import { createSeed } from '../src/data.js';

const BASE = process.env.LEARNPATH_LIVE_API;
const skip = !BASE && 'set LEARNPATH_LIVE_API (backend/scripts/live_test_server.py) to run';
const run = `${Date.now()}-${Math.random().toString(16).slice(2, 8)}`;
const PASSWORD = 'correct-horse-battery';
const FAST = { first: 50, factor: 1.5, max: 200, giveUpAfter: 30_000 };
const PLAYLIST = 'https://www.youtube.com/playlist?list=PLlivetestplaylist01';

function tab() {
  const data = new Map();
  return { getItem: k => data.get(k) ?? null, setItem: (k, v) => data.set(k, String(v)), removeItem: k => data.delete(k) };
}
async function account(name) {
  const storage = tab();
  const session = createSessionStore({ storage });
  const auth = createAuthService({ baseUrl: BASE, session });
  await auth.register({ name, email: `${name.toLowerCase()}-${run}@example.com`, password: PASSWORD });
  return { auth, session, storage, courses: createCourseService(auth) };
}
const lessonsOf = course => course.modules.flatMap(m => m.lessons);
const valid = courses => validateState({ ...createSeed(), courses });

let asha, ben;

test('Course create, list, edit, colour and persistence after a refresh', { skip }, async () => {
  asha = await account('Asha');
  const a = await asha.courses.create({ title: 'JavaScript Live', subject: 'Web development', description: 'A live test course', difficulty: 'Beginner' });
  const b = await asha.courses.create({ title: 'Python Live', subject: 'Python', description: 'Second course', difficulty: 'Advanced' });
  const c = await asha.courses.create({ title: 'Design Live', subject: 'Design', description: 'Third', difficulty: 'Intermediate', color: 'peach' });
  assert.deepEqual([a.color, b.color, c.color], ['sage', 'lavender', 'peach']);   // frontend rule + chosen
  const edited = await asha.courses.update(a.id, { title: 'JavaScript Live (edited)', difficulty: 'Intermediate', color: 'lavender' });
  assert.deepEqual([edited.title, edited.difficulty, edited.color], ['JavaScript Live (edited)', 'Intermediate', 'lavender']);
  const refreshed = createCourseService(createAuthService({ baseUrl: BASE, session: createSessionStore({ storage: asha.storage }) }));
  const all = await refreshed.loadAll();                               // a page refresh
  assert.deepEqual(all.map(x => [x.title, x.color]), [['JavaScript Live (edited)', 'lavender'], ['Python Live', 'lavender'], ['Design Live', 'peach']]);
  assert.ok(valid(all));
  await asha.courses.remove(c.id);
  assert.equal((await asha.courses.loadAll()).length, 2);
});

test('Path generation (mock AI → rule-based fallback), confirmation and locked regeneration', { skip }, async () => {
  const [course] = await asha.courses.loadAll();
  const first = await asha.courses.generatePath(course.id, { level: 'Beginner', knownTopics: ['Variables'] });
  assert.equal(first.source, 'rule');                                 // AI not configured in this run
  assert.ok(first.course.modules.length >= 1 && lessonsOf(first.course).length >= 2);
  assert.ok(lessonsOf(first.course).some(l => l.suggestedSkip));      // FR-1.5 known topic
  assert.ok(valid([first.course]));
  await assert.rejects(asha.courses.generatePath(course.id), err => err.kind === KINDS.CONFLICT && err.code === 'confirmation_required');
  const module = first.course.modules[0];
  await asha.courses.updateModule(module.id, { locked: true });
  await assert.rejects(asha.courses.regenerateModule(module.id), err => err.kind === KINDS.CONFLICT);
  const again = await asha.courses.generatePath(course.id, { confirm: true });
  assert.equal(again.summary.kept_locked >= 1, true);                 // the locked module survived
  assert.ok(again.course.modules.some(m => m.id === module.id && m.locked));
});

test('Modules and lessons: add, manual Vimeo lesson, edit (locks), reorder, delete', { skip }, async () => {
  const [course] = await asha.courses.loadAll();
  const module = await asha.courses.addModule(course.id, 'My own module');
  assert.equal(module.locked, true);                                  // hand-made → locked (FR-1.8)
  const vimeo = await asha.courses.addLesson(course.id, { module_id: module.id, title: 'On Vimeo', video_url: 'https://vimeo.com/76979871', video_minutes: 12, topics: ['Practice'] });
  assert.equal(vimeo.video_url, 'https://vimeo.com/76979871');
  assert.ok(vimeo.duration_minutes > 12);                             // server-side estimate
  const second = await asha.courses.addLesson(course.id, { module_id: module.id, title: 'Second', topics: ['Practice'] });
  assert.equal(second.duration_unknown, true);
  const edited = await asha.courses.updateLesson(vimeo.id, { title: 'On Vimeo (edited)' });
  assert.equal(edited.locked, true);
  await asha.courses.updateLesson(second.id, { position: 0 });
  let detail = await asha.courses.get(course.id);
  const mine = detail.modules.find(m => m.id === module.id);
  assert.deepEqual(mine.lessons.map(l => l.title), ['Second', 'On Vimeo (edited)']);
  await asha.courses.removeLesson(second.id);
  await asha.courses.removeModule(module.id);
  detail = await asha.courses.get(course.id);
  assert.equal(detail.modules.some(m => m.id === module.id), false);
  await assert.rejects(asha.courses.addLesson(course.id, { module_id: detail.modules[0].id, title: 'Bad', video_url: 'javascript:alert(1)', topics: ['T'] }),
    err => err.kind === KINDS.VALIDATION && typeof err.fieldErrors.video_url === 'string');
});

test('Playlist import: background task polled to the end, real titles and lengths, skips reported', { skip }, async () => {
  const course = await asha.courses.create({ title: 'From a playlist', subject: 'Web', description: 'Imported', difficulty: 'Beginner' });
  const started = await asha.courses.importPlaylist(course.id, PLAYLIST);
  const states = [];
  const task = await asha.courses.pollTask(started.task_id, { onUpdate: t => states.push(t.state), timing: FAST });
  assert.equal(task.state, 'succeeded', JSON.stringify(task));
  assert.equal(task.result.imported, 4);
  assert.deepEqual(task.result.skipped.map(s => [s.position, s.reason]), [[3, 'private']]);
  const detail = await asha.courses.get(course.id);
  const lessons = lessonsOf(detail);
  assert.deepEqual(lessons.map(l => l.title), ['Variables and types', 'Functions', 'Arrays', 'Bonus without length']);
  assert.deepEqual(lessons.map(l => l.videoMinutes), [10, 15, 12, 10]);
  assert.equal(lessons[3].unknownDuration, true);
  assert.ok(states.at(-1) === 'succeeded');
});

test('Individual YouTube video import, invalid links and a private playlist', { skip }, async () => {
  const course = await asha.courses.create({ title: 'Single videos', subject: 'Web', description: 'Videos', difficulty: 'Beginner' });
  const started = await asha.courses.importLinks(course.id, ['https://www.youtube.com/watch?v=W6NZfCO5SIk', 'https://youtu.be/rfscVS0vtbw']);
  const task = await asha.courses.pollTask(started.task_id, { timing: FAST });
  assert.equal(task.state, 'succeeded');
  assert.deepEqual(lessonsOf(await asha.courses.get(course.id)).map(l => [l.title, l.videoMinutes]),
    [['JavaScript Tutorial for Beginners', 48], ['Learn Python - Full Course', 267]]);
  await assert.rejects(asha.courses.importLinks(course.id, ['https://example.com/video.mp4'], true),
    err => err.kind === KINDS.VALIDATION && err.details[0].type === 'invalid_video_url');
  await assert.rejects(asha.courses.importLinks(course.id, ['https://vimeo.com/76979871'], true),
    err => err.kind === KINDS.VALIDATION && err.details[0].type === 'title_required');
  await assert.rejects(asha.courses.importPlaylist(course.id, 'https://example.com/playlist?list=PL1', true),
    err => err.kind === KINDS.VALIDATION);
  const priv = await asha.courses.importPlaylist(course.id, 'https://www.youtube.com/playlist?list=PLlivetestprivatelist', true);
  const failed = await asha.courses.pollTask(priv.task_id, { timing: FAST });
  assert.deepEqual([failed.state, failed.result.error_code], ['failed', 'playlist_unavailable']);
});

test('The AI/import limit (10 per minute per user) reaches the UI as a wait message', { skip }, async () => {
  const dan = await account('Dan');
  const course = await dan.courses.create({ title: 'One too many', subject: 'Web', description: 'Limit', difficulty: 'Beginner' });
  let limited = null;
  for (let i = 1; i <= 11 && !limited; i++) {
    try { await dan.courses.generatePath(course.id, { confirm: true }); } catch (error) { limited = { error, at: i }; }
  }
  assert.ok(limited, 'expected a 429 within 11 generations');
  assert.equal(limited.at, 11);                                        // exactly 10 allowed
  assert.equal(limited.error.kind, KINDS.RATE_LIMITED);
  assert.ok(limited.error.retryAfter > 0);
  assert.match(limited.error.userMessage, /^Please wait \d+ seconds and try again\.$/);
});

test('A second import while one runs is refused and points at the running task', { skip }, async () => {
  const cara = await account('Cara');                                  // its own per-user limit
  const course = await cara.courses.create({ title: 'Slow import', subject: 'Web', description: 'Slow', difficulty: 'Beginner' });
  const first = await cara.courses.importPlaylist(course.id, 'https://www.youtube.com/playlist?list=PLlivetestslowimport');
  await assert.rejects(cara.courses.importPlaylist(course.id, 'https://www.youtube.com/playlist?list=PLlivetestslowimport', true),
    err => err.code === 'import_in_progress' && err.details.task_id === first.task_id);
  const done = await cara.courses.pollTask(first.task_id, { timing: FAST });
  assert.equal(done.state, 'succeeded');
});

test('Account isolation: another learner can’t see, change or import into your course', { skip }, async () => {
  ben = await account('Ben');
  const [mine] = await asha.courses.loadAll();
  assert.deepEqual(await ben.courses.loadAll(), []);
  await assert.rejects(ben.courses.get(mine.id), err => err.kind === KINDS.NOT_FOUND);
  await assert.rejects(ben.courses.update(mine.id, { title: 'Hijacked' }), err => err.kind === KINDS.NOT_FOUND);
  await assert.rejects(ben.courses.remove(mine.id), err => err.kind === KINDS.NOT_FOUND);
  await assert.rejects(ben.courses.importPlaylist(mine.id, PLAYLIST, true), err => err.kind === KINDS.NOT_FOUND);
  await assert.rejects(ben.courses.updateLesson(lessonsOf(mine)[0].id, { title: 'x' }), err => err.kind === KINDS.NOT_FOUND);
});

test('Logout during an active import stops polling; the import still finishes on the server', { skip }, async () => {
  const course = await ben.courses.create({ title: 'Logout mid-import', subject: 'Web', description: 'x', difficulty: 'Beginner' });
  const started = await ben.courses.importPlaylist(course.id, 'https://www.youtube.com/playlist?list=PLlivetestslowimport');
  const polling = ben.courses.pollTask(started.task_id, { timing: FAST });
  ben.auth.logout();
  await assert.rejects(polling, err => err.kind === KINDS.ABORTED);
  await ben.auth.login({ email: `ben-${run}@example.com`, password: PASSWORD });
  const later = await createCourseService(ben.auth).pollTask(started.task_id, { timing: FAST });
  assert.equal(later.state, 'succeeded');
});

test('After a page refresh the running import is found again, a duplicate is refused, and it finishes', { skip }, async () => {
  const eve = await account('Eve');
  const course = await eve.courses.create({ title: 'Refresh mid-import', subject: 'Web', description: 'x', difficulty: 'Beginner' });
  const started = await eve.courses.importPlaylist(course.id, 'https://www.youtube.com/playlist?list=PLlivetestslowimport');
  // A page refresh: new in-memory state, same tab storage (session), nothing remembered about the task.
  const reloaded = createCourseService(createAuthService({ baseUrl: BASE, session: createSessionStore({ storage: eve.storage }) }));
  const after = await reloaded.get(course.id);
  assert.equal(after.latestImport.taskId, started.task_id);
  assert.ok(['queued', 'running'].includes(after.latestImport.state), after.latestImport.state);
  assert.deepEqual(after.latestImport.links, ['https://www.youtube.com/playlist?list=PLlivetestslowimport']);
  await assert.rejects(reloaded.importPlaylist(course.id, 'https://www.youtube.com/playlist?list=PLlivetestslowimport', true),
    err => err.code === 'import_in_progress' && err.details.task_id === started.task_id);
  const done = await reloaded.pollTask(after.latestImport.taskId, { timing: FAST });
  assert.equal(done.state, 'succeeded');
  const finished = await reloaded.get(course.id);
  assert.deepEqual([finished.latestImport.state, finished.pathSource], ['succeeded', 'playlist']);
  assert.equal(lessonsOf(finished).length, 2);
});

test('The recorded path source survives a refresh (rule-based here: mock AI)', { skip }, async () => {
  const fay = await account('Fay');
  const course = await fay.courses.create({ title: 'Source check', subject: 'Python', description: 'x', difficulty: 'Beginner' });
  assert.equal((await fay.courses.get(course.id)).pathSource, null);
  await fay.courses.generatePath(course.id, { useAi: true });
  const reloaded = createCourseService(createAuthService({ baseUrl: BASE, session: createSessionStore({ storage: fay.storage }) }));
  const after = await reloaded.get(course.id);
  assert.deepEqual([after.pathSource, after.pathFallbackReason], ['template', 'ai_not_configured']);   // never "ai" without Groq
});
