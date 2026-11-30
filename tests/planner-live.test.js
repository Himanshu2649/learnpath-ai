// Phase 10G live check: individual and combined study plans through the frontend's planner service
// against a REAL local FastAPI (backend/scripts/live_test_server.py, mock AI, throwaway database).
// Skipped unless LEARNPATH_LIVE_API is set.
//
//   LEARNPATH_LIVE_API=http://localhost:8011 node --test tests/planner-live.test.js
import test from 'node:test';
import assert from 'node:assert/strict';
import { createSessionStore } from '../src/api/session.js';
import { createAuthService } from '../src/api/auth.js';
import { createCourseService } from '../src/api/courses.js';
import { createPlannerService } from '../src/api/planner.js';
import { createQuizService } from '../src/api/quizzes.js';
import { createProgressService } from '../src/api/progress.js';
import { KINDS } from '../src/api/errors.js';

const BASE = process.env.LEARNPATH_LIVE_API;
const skip = !BASE && 'set LEARNPATH_LIVE_API (backend/scripts/live_test_server.py) to run';
const run = `${Date.now()}-${Math.random().toString(16).slice(2, 8)}`;
const PASSWORD = 'correct-horse-battery';
const every = minutes => Object.fromEntries([0, 1, 2, 3, 4, 5, 6].map(d => [d, minutes]));
const day = (date, offset) => { const d = new Date(`${date}T12:00:00Z`); d.setUTCDate(d.getUTCDate() + offset); return d.toISOString().slice(0, 10); };

function tab() {
  const data = new Map();
  return { getItem: k => data.get(k) ?? null, setItem: (k, v) => data.set(k, String(v)), removeItem: k => data.delete(k) };
}
async function account(name) {
  const storage = tab();
  const auth = createAuthService({ baseUrl: BASE, session: createSessionStore({ storage }) });
  await auth.register({ name, email: `${name.toLowerCase()}-${run}@example.com`, password: PASSWORD });
  await auth.updateProfile({ timezone: 'UTC' });
  return { auth, storage, courses: createCourseService(auth), planner: createPlannerService(auth), quizzes: createQuizService(auth), progress: createProgressService(auth) };
}
async function course(who, title, lessons) {
  const c = await who.courses.create({ title, subject: 'Web development', description: 'F5 live test', difficulty: 'Beginner' });
  const m = await who.courses.addModule(c.id, 'Module');
  const ids = [];
  for (const name of lessons) ids.push((await who.courses.addLesson(c.id, { module_id: m.id, title: name, video_minutes: 20, topics: ['Variables'] })).id);
  return { ...c, lessonIds: ids };
}
const open = plan => plan.tasks.filter(t => !['done', 'skipped'].includes(t.status));
function perDay(plan) {
  const days = {};
  for (const t of plan.tasks.filter(x => x.status !== 'skipped')) days[t.date] = (days[t.date] || 0) + t.minutes;
  return days;
}

let asha, today, js, css, single;

test('A new account: no plans; a combined plan with no courses is refused', { skip }, async () => {
  asha = await account('Asha');
  today = (await asha.progress.summary()).today;
  assert.deepEqual(await asha.planner.list(), []);
  await assert.rejects(asha.planner.saveCombined({ startDate: today, deadline: day(today, 13), availability: every(60) }),
    err => err.kind === KINDS.VALIDATION && err.details[0].type === 'no_courses');
});

test('Invalid settings are refused with the server’s message: deadline before start, a week without time', { skip }, async () => {
  js = await course(asha, 'JavaScript Planner Live', ['One', 'Two', 'Three', 'Four']);
  await assert.rejects(asha.planner.saveCourse(js.id, { startDate: today, deadline: day(today, -1), availability: every(60) }),
    err => err.kind === KINDS.VALIDATION && err.message === 'The deadline must be on or after the start date.');
  await assert.rejects(asha.planner.saveCourse(js.id, { startDate: today, deadline: day(today, 7), availability: every(0) }),
    err => err.kind === KINDS.VALIDATION && /at least one weekday/.test(err.message));
  assert.deepEqual(await asha.planner.list(), []);                      // nothing half-saved
});

test('An individual plan: every remaining lesson once, in path order, within each day’s capacity', { skip }, async () => {
  single = await asha.planner.saveCourse(js.id, { startDate: today, deadline: day(today, 13), availability: every(60) });
  assert.deepEqual([single.combined, single.mode, single.courseIds, single.health, single.healthLabel], [false, 'course', [js.id], 'on-track', 'On track']);
  assert.deepEqual(single.tasks.map(t => t.lessonId), js.lessonIds);    // path order, no duplicates
  const dates = single.tasks.map(t => t.date);
  assert.deepEqual(dates, [...dates].sort());                           // days only move forward
  assert.ok(Object.values(perDay(single)).every(m => m <= 60) || single.tasks.some(t => t.longSession));
  assert.equal(single.today, today);
  const again = await asha.planner.get(single.id);                       // a refresh shows the same plan
  assert.deepEqual(again.tasks.map(t => [t.id, t.date]), single.tasks.map(t => [t.id, t.date]));
});

test('Not enough time: At risk with the server’s shortfall and options; a long lesson is a Long session', { skip }, async () => {
  const tight = await asha.planner.saveCourse(js.id, { startDate: today, deadline: today, availability: every(5) });
  assert.equal(tight.health, 'at-risk');
  assert.ok(tight.shortfall > 0);
  assert.ok(tight.atRiskOptions && tight.atRiskOptions.skip_content_minutes > 0);
  assert.ok(tight.tasks.every(t => t.longSession));                     // each lesson > 5 min a day
  single = await asha.planner.saveCourse(js.id, { startDate: today, deadline: day(today, 13), availability: every(60) });
  assert.equal(single.health, 'on-track');
});

test('Done and skipped tasks change the lessons; recalculation keeps them; no lesson is planned twice', { skip }, async () => {
  const [first, second] = single.tasks;
  let plan = await asha.planner.setTask(first.id, 'done');
  assert.equal(plan.tasks.find(t => t.id === first.id).status, 'done');
  plan = await asha.planner.setTask(second.id, 'skipped');
  const detail = await asha.courses.get(js.id);
  assert.deepEqual(detail.modules[0].lessons.slice(0, 2).map(l => l.status), ['completed', 'skipped']);   // FR-5.7 / FR-5.5
  assert.ok(!open(plan).some(t => t.lessonId === second.lessonId));     // skipped lesson leaves the plan
  for (const minutes of [30, 30, 90]) {                                  // repeated recalculation
    plan = await asha.planner.saveCourse(js.id, { startDate: today, deadline: day(today, 13), availability: every(minutes) });
    const done = plan.tasks.find(t => t.id === first.id);
    assert.deepEqual([done.status, done.date], ['done', first.date]);    // completed work kept as it was
    const lessons = plan.tasks.filter(t => t.status !== 'skipped').map(t => t.lessonId);
    assert.equal(new Set(lessons).size, lessons.length);
  }
  const rescheduled = await asha.planner.rescheduleMissed(plan.id);      // nothing missed yet today
  assert.equal(rescheduled.rescheduled, 0);
});

test('Add revision to plan: a dated 15-minute task right after its source lesson, never twice', { skip }, async () => {
  const quiz = await asha.quizzes.lessonQuiz(js.lessonIds[2], 3);       // its questions carry the topic id
  const topicId = quiz.draft.questions.find(q => q.topic === 'Variables').topicId;
  const plan = await asha.planner.addRevision(single.id, topicId);
  const revision = plan.tasks.find(t => t.revisionTopicId === topicId);
  assert.deepEqual([revision.title, revision.minutes], ['Revise: Variables', 15]);
  const source = plan.tasks.find(t => t.lessonId === revision.lessonId && !t.revisionTopicId);
  assert.ok(source.date <= revision.date);
  await assert.rejects(asha.planner.addRevision(single.id, topicId), err => err.code === 'revision_exists');
});

test('Combined plan: an individual plan is left out (and reported) until you choose to move it in', { skip }, async () => {
  css = await course(asha, 'CSS Planner Live', ['Selectors', 'Box model', 'Flexbox']);
  const settings = { startDate: today, deadline: day(today, 20), availability: every(60) };
  let all = await asha.planner.saveCombined(settings);
  assert.deepEqual([all.combined, all.mode, all.courseIds, all.excludedCourseIds], [true, 'all', [css.id], [js.id]]);
  await assert.rejects(asha.planner.saveCombined(settings, { courseIds: [js.id, css.id] }),
    err => err.code === 'course_in_other_plan' && err.details.courses[0].plan_id === single.id);
  const before = (await asha.planner.get(single.id)).tasks.filter(t => ['done', 'skipped'].includes(t.status)).map(t => t.id).sort();
  all = await asha.planner.saveCombined(settings, { moveExisting: true });
  assert.deepEqual([all.movedPlanIds, all.courseIds.sort()], [[single.id], [js.id, css.id].sort()]);
  const kept = all.tasks.filter(t => ['done', 'skipped'].includes(t.status)).map(t => t.id).sort();
  assert.deepEqual(kept, before);                                       // the same rows moved in
  assert.deepEqual((await asha.planner.list()).map(p => p.id), [all.id]);
  await assert.rejects(asha.planner.get(single.id), err => err.kind === KINDS.NOT_FOUND);
  await assert.rejects(asha.planner.saveCourse(js.id, settings), err => err.code === 'course_in_other_plan');
});

test('Combined plan: the courses share one daily capacity', { skip }, async () => {
  const [plan] = await asha.planner.list();
  const full = await asha.planner.saveCombined({ startDate: today, deadline: day(today, 20), availability: every(45) });
  assert.equal(full.id, plan.id);                                       // one combined plan, recalculated
  const used = perDay({ tasks: open(full) });
  for (const [date, minutes] of Object.entries(used)) {
    const long = open(full).some(t => t.date === date && t.longSession);
    assert.ok(minutes <= 45 || long, `${date}: ${minutes} min`);
  }
  assert.ok(new Set(open(full).map(t => t.courseId)).size === 2);
});

test('A new course is detected (needs recalculation); recalculating brings it in', { skip }, async () => {
  const html = await course(asha, 'HTML Planner Live', ['Tags']);
  let [summary] = await asha.planner.list();
  let plan = await asha.planner.get(summary.id);
  assert.equal(plan.needsRecalculation, true);
  assert.ok(plan.reasons.includes('new_courses'));
  plan = await asha.planner.saveCombined({ startDate: plan.startDate, deadline: plan.deadline, availability: plan.availability });
  assert.ok(plan.courseIds.includes(html.id));
  assert.equal(plan.needsRecalculation, false);
  await asha.courses.remove(html.id);                                    // a deleted course leaves the plan
  [summary] = await asha.planner.list();
  plan = await asha.planner.get(summary.id);
  assert.ok(!plan.courseIds.includes(html.id) && !plan.tasks.some(t => t.courseId === html.id));
});

test('Selected courses keep their order; the learner’s time zone decides “today”', { skip }, async () => {
  const ben = await account('Bea');
  const a = await course(ben, 'A course', ['A1']), b = await course(ben, 'B course', ['B1']);
  const plan = await ben.planner.saveCombined({ startDate: day(today, -3), deadline: day(today, 9), availability: every(60) }, { courseIds: [b.id, a.id] });
  assert.deepEqual([plan.mode, plan.courseIds], ['selected', [b.id, a.id]]);
  assert.ok(plan.tasks.every(t => t.date >= plan.today));               // a past start date plans from today
  await ben.auth.updateProfile({ timezone: 'Pacific/Kiritimati' });     // UTC+14
  const local = new Intl.DateTimeFormat('en-CA', { timeZone: 'Pacific/Kiritimati' }).format(new Date());
  assert.equal((await ben.planner.get(plan.id)).today, local);
});

test('Removing a plan keeps lesson progress and study history', { skip }, async () => {
  const [summary] = await asha.planner.list();
  await asha.planner.remove(summary.id);
  assert.deepEqual(await asha.planner.list(), []);
  const detail = await asha.courses.get(js.id);
  assert.equal(detail.modules[0].lessons[0].status, 'completed');
  assert.ok((await asha.progress.activity()).recent.some(e => e.type === 'lesson_completed'));
  await assert.rejects(asha.planner.remove(summary.id), err => err.kind === KINDS.NOT_FOUND);
});

test('Simultaneous builds of the same plan end with exactly one plan', { skip }, async () => {
  const settings = { startDate: today, deadline: day(today, 13), availability: every(60) };
  const results = await Promise.allSettled([asha.planner.saveCourse(css.id, settings), asha.planner.saveCourse(css.id, settings)]);
  assert.ok(results.some(r => r.status === 'fulfilled'));
  for (const r of results.filter(x => x.status === 'rejected')) assert.equal(r.reason.code, 'conflict');
  assert.equal((await asha.planner.list()).filter(p => p.course_ids.includes(css.id)).length, 1);
});

test('Account isolation: another learner can’t read, change or remove your plan', { skip }, async () => {
  const eve = await account('Eve');
  const [mine] = await asha.planner.list();
  const plan = await asha.planner.get(mine.id);
  assert.deepEqual(await eve.planner.list(), []);
  await assert.rejects(eve.planner.get(mine.id), err => err.kind === KINDS.NOT_FOUND);
  await assert.rejects(eve.planner.setTask(plan.tasks[0].id, 'done'), err => err.kind === KINDS.NOT_FOUND);
  await assert.rejects(eve.planner.rescheduleMissed(mine.id), err => err.kind === KINDS.NOT_FOUND);
  await assert.rejects(eve.planner.remove(mine.id), err => err.kind === KINDS.NOT_FOUND);
  await assert.rejects(eve.planner.saveCourse(css.id, { startDate: today, deadline: day(today, 7), availability: every(60) }), err => err.kind === KINDS.NOT_FOUND);
  assert.equal((await asha.planner.get(mine.id)).tasks.length, plan.tasks.length);
});

test('Logout cancels a planner request; backend down is a clear error', { skip }, async () => {
  const pending = asha.planner.list();
  asha.auth.logout();
  await assert.rejects(pending, err => err.kind === KINDS.ABORTED);
  const down = createPlannerService(createAuthService({ baseUrl: 'http://127.0.0.1:9', session: createSessionStore({ storage: tab() }) }));
  await assert.rejects(down.list(), err => err.kind === KINDS.NETWORK);
});
