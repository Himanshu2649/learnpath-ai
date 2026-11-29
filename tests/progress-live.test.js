// Phase 10E live check: lesson status, study sessions, streaks and the dashboard numbers through
// the frontend's progress service against a REAL local FastAPI (backend/scripts/live_test_server.py,
// mock AI, throwaway database). Skipped unless LEARNPATH_LIVE_API is set.
//
//   LEARNPATH_LIVE_API=http://localhost:8011 node --test tests/progress-live.test.js
import test from 'node:test';
import assert from 'node:assert/strict';
import { createSessionStore } from '../src/api/session.js';
import { createAuthService } from '../src/api/auth.js';
import { createCourseService } from '../src/api/courses.js';
import { createProgressService, newSubmissionKey } from '../src/api/progress.js';
import { KINDS } from '../src/api/errors.js';

const BASE = process.env.LEARNPATH_LIVE_API;
const skip = !BASE && 'set LEARNPATH_LIVE_API (backend/scripts/live_test_server.py) to run';
const run = `${Date.now()}-${Math.random().toString(16).slice(2, 8)}`;
const PASSWORD = 'correct-horse-battery';

function tab() {
  const data = new Map();
  return { getItem: k => data.get(k) ?? null, setItem: (k, v) => data.set(k, String(v)), removeItem: k => data.delete(k) };
}
async function account(name) {
  const storage = tab();
  const session = createSessionStore({ storage });
  const auth = createAuthService({ baseUrl: BASE, session });
  await auth.register({ name, email: `${name.toLowerCase()}-${run}@example.com`, password: PASSWORD });
  await auth.updateProfile({ timezone: 'UTC' });               // a known zone for date maths
  return { auth, session, storage, courses: createCourseService(auth), progress: createProgressService(auth) };
}
const day = (today, offset) => { const d = new Date(`${today}T12:00:00Z`); d.setUTCDate(d.getUTCDate() + offset); return d.toISOString().slice(0, 10); };

let asha, course, lessons, today;

test('An empty account: zeros the server calculated, no activity, a fresh-streak message', { skip }, async () => {
  asha = await account('Asha');
  const s = await asha.progress.summary();
  today = s.today;
  assert.deepEqual([s.completion_percent, s.lessons.total, s.study_minutes.all_time, s.streak.current, s.streak.longest],
    [0, 0, 0, 0, 0]);
  assert.equal(s.streak.message, 'New streak started — keep going!');
  const a = await asha.progress.activity();
  assert.equal(a.days.length, 7);
  assert.ok(a.days.every(d => d.minutes === 0 && d.active === false));
  assert.deepEqual(a.recent, []);
});

test('Completing a lesson: idempotent, updates course and module completion, makes today active', { skip }, async () => {
  course = await asha.courses.create({ title: 'Progress Live', subject: 'Web', description: 'F3 live test', difficulty: 'Beginner' });
  const module = await asha.courses.addModule(course.id, 'Module one');
  lessons = [];
  for (const title of ['One', 'Two', 'Three', 'Four']) {
    lessons.push(await asha.courses.addLesson(course.id, { module_id: module.id, title, video_minutes: 10, topics: ['T'] }));
  }
  await asha.progress.setLessonStatus(lessons[0].id, 'completed');
  await asha.progress.setLessonStatus(lessons[0].id, 'completed');        // a repeated click
  const s = await asha.progress.summary(course.id);
  assert.deepEqual([s.lessons.completed, s.completion_percent], [1, 25]);  // not 2 / 50
  assert.equal(s.streak.current, 1);                                       // a completion alone counts
  const recent = (await asha.progress.activity()).recent.filter(e => e.type === 'lesson_completed');
  assert.equal(recent.length, 1);                                          // one history event
  const detail = await asha.courses.get(course.id);
  assert.equal(detail.completionPercent, 25);
});

test('Skipping leaves completion %; un-skipping restores; completion can be reversed', { skip }, async () => {
  await asha.progress.setLessonStatus(lessons[1].id, 'in-progress');
  await asha.progress.setLessonStatus(lessons[1].id, 'skipped');
  let s = await asha.progress.summary(course.id);
  assert.deepEqual([s.lessons.skipped, s.completion_percent], [1, 33]);   // 1 ÷ (4 − 1)
  const lesson = (await asha.courses.get(course.id)).modules[0].lessons[1];
  assert.equal(lesson.previousStatus, 'in-progress');
  await asha.progress.setLessonStatus(lessons[1].id, lesson.previousStatus);
  s = await asha.progress.summary(course.id);
  assert.deepEqual([s.lessons.skipped, s.lessons.remaining], [0, 3]);
  await assert.rejects(asha.progress.setLessonStatus(lessons[3].id, 'skipped').then(() => asha.progress.setLessonStatus(lessons[3].id, 'completed')),
    err => err.code === 'lesson_skipped');
  await asha.progress.setLessonStatus(lessons[3].id, 'not-started');
});

test('Study sessions: saved once per key (a retry is 200, same row), invalid ones refused', { skip }, async () => {
  const key = newSubmissionKey();
  const body = { date: today, minutes: 12, source: 'timer', lessonId: lessons[0].id, key };
  const first = await asha.progress.logSession(body);
  const retry = await asha.progress.logSession(body);                      // e.g. after a timeout
  assert.equal(retry.id, first.id);
  const s = await asha.progress.summary();
  assert.equal(s.study_minutes.today, 12);                                 // not 24
  await assert.rejects(asha.progress.logSession({ ...body, minutes: 40 }), err => err.code === 'submission_key_reused');
  await assert.rejects(asha.progress.logSession({ date: today, minutes: 0.5, source: 'timer', key: newSubmissionKey() }),
    err => err.kind === KINDS.VALIDATION && err.details[0].type === 'session_too_short');
  await assert.rejects(asha.progress.logSession({ date: day(today, 2), minutes: 20, source: 'manual', key: newSubmissionKey() }),
    err => err.kind === KINDS.VALIDATION && err.details[0].type === 'date_in_future');
});

test('Streaks: consecutive days, several activities on one day count once, a gap resets', { skip }, async () => {
  const log = (offset, minutes) => asha.progress.logSession({ date: day(today, offset), minutes, source: 'manual', key: newSubmissionKey() });
  await log(-1, 15); await log(-2, 6); await log(-2, 6);                    // 6 + 6 = 12 ≥ 10: active
  await log(-4, 30);                                                       // −3 is a gap
  let s = await asha.progress.summary();
  assert.deepEqual([s.streak.current, s.streak.longest], [3, 3]);          // today, −1, −2
  const days = (await asha.progress.activity()).days;
  assert.deepEqual(days.slice(-5).map(d => [d.minutes, d.active]), [[30, true], [0, false], [12, true], [15, true], [12, true]]);
  await log(0, 20);                                                        // more today: still one day
  s = await asha.progress.summary();
  assert.deepEqual([s.streak.current, s.study_minutes.today], [3, 32]);
});

test('Daily goal: today across all courses ÷ goal, and a new goal applies at once', { skip }, async () => {
  let g = (await asha.progress.summary()).daily_goal;
  assert.deepEqual([g.goal_minutes, g.today_minutes, g.percent, g.reached], [30, 32, 100, true]);
  await asha.auth.updateProfile({ dailyGoal: 60 });
  g = (await asha.progress.summary()).daily_goal;
  assert.deepEqual([g.goal_minutes, g.percent, g.minutes_left, g.reached], [60, 53.33, 28, false]);
});

test('Time zones: "today" is the learner’s local day', { skip }, async () => {
  for (const zone of ['Pacific/Kiritimati', 'Pacific/Pago_Pago']) {       // UTC+14 and UTC−11
    await asha.auth.updateProfile({ timezone: zone });
    const local = new Intl.DateTimeFormat('en-CA', { timeZone: zone }).format(new Date());
    assert.equal((await asha.progress.summary()).today, local, zone);
  }
  await asha.auth.updateProfile({ timezone: 'UTC' });
});

test('Course filter and deleting a mistaken log update the numbers', { skip }, async () => {
  const scoped = await asha.progress.summary(course.id);
  assert.equal(scoped.study_minutes.all_time, 12);                         // only this course's session
  const sessions = await asha.progress.sessions();
  const mistaken = sessions.find(x => x.minutes === 30);
  await asha.progress.deleteSession(mistaken.id);
  const s = await asha.progress.summary();
  assert.equal(s.streak.longest, 3);                                       // the −4 day is gone
  await assert.rejects(asha.progress.deleteSession(mistaken.id), err => err.kind === KINDS.NOT_FOUND);
});

test('Account isolation: another learner sees none of it and can’t change it', { skip }, async () => {
  const ben = await account('Ben');
  const s = await ben.progress.summary();
  assert.deepEqual([s.study_minutes.all_time, s.lessons.total], [0, 0]);
  assert.deepEqual(await ben.progress.sessions(), []);
  await assert.rejects(ben.progress.setLessonStatus(lessons[2].id, 'completed'), err => err.kind === KINDS.NOT_FOUND);
  await assert.rejects(ben.progress.summary(course.id), err => err.kind === KINDS.NOT_FOUND);
  const mine = (await asha.progress.sessions())[0];
  await assert.rejects(ben.progress.deleteSession(mine.id), err => err.kind === KINDS.NOT_FOUND);
  await assert.rejects(ben.progress.logSession({ date: today, minutes: 10, source: 'manual', lessonId: lessons[2].id, key: newSubmissionKey() }),
    err => err.kind === KINDS.NOT_FOUND);
});

test('A refresh shows the same numbers; logout cancels; backend down is a clear error', { skip }, async () => {
  const before = await asha.progress.summary();
  const reloaded = createProgressService(createAuthService({ baseUrl: BASE, session: createSessionStore({ storage: asha.storage }) }));
  const after = await reloaded.summary();
  assert.deepEqual({ ...after }, { ...before });                           // derived from stored data
  const pending = asha.progress.summary();
  asha.auth.logout();
  await assert.rejects(pending, err => err.kind === KINDS.ABORTED);
  const down = createProgressService(createAuthService({ baseUrl: 'http://127.0.0.1:9', session: createSessionStore({ storage: tab() }) }));
  await assert.rejects(down.summary(), err => err.kind === KINDS.NETWORK);
});
