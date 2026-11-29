// Runs the frontend's own rule functions (src/domain.js) on fixed scenarios and saves the
// inputs + outputs as JSON. The Python unit tests load that file and require identical results,
// so the backend can't silently drift from the frontend.
//
//   node backend/scripts/generate_parity_fixtures.mjs      (from the repo root)
//
// Re-run it whenever src/domain.js changes, then commit the updated fixtures.
import { writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import * as D from '../../src/domain.js';
import { banks, sampleNotes } from '../../src/data.js';

const here = dirname(fileURLToPath(import.meta.url));
const out = join(here, '..', 'tests', 'fixtures');
const course = (statuses, minutes = 20) =>
  ({ modules: [{ lessons: statuses.map((status, i) => ({ id: `l${i}`, status, minutes: Array.isArray(minutes) ? minutes[i] : minutes })) }] });

// ---------- F3 progress ----------
const progressCases = [
  ['empty course', []],
  ['nothing started', ['not-started', 'not-started']],
  ['one of eight done (12.5% rounds half up)', ['completed', ...Array(7).fill('not-started')]],
  ['skipped excluded', ['completed', 'skipped', 'not-started', 'in-progress']],
  ['all skipped', ['skipped', 'skipped']],
  ['complete except skipped', ['completed', 'completed', 'skipped']],
  ['two of three (66.67%)', ['completed', 'completed', 'in-progress']],
  ['in progress only', ['in-progress', 'not-started']],
].map(([name, statuses], k) => {
  const minutes = statuses.map((_, i) => [20, 17.5, 23, 16.5][(i + k) % 4]);
  const c = course(statuses, minutes);
  return { name, lessons: statuses.map((s, i) => ({ status: s, minutes: minutes[i] })),
    progress: D.progress(c), courseStatus: D.courseStatus(c), duration: D.duration(c), remaining: D.remaining(c) };
});

// ---------- F3 study minutes ----------
const sessions = [
  { date: '2026-11-23', minutes: 25, courseId: 'c1' }, { date: '2026-11-27', minutes: 5, courseId: 'c2' },
  { date: '2026-11-29', minutes: 12.5, courseId: 'c1' }, { date: '2026-11-29', minutes: 30, courseId: 'c2' },
  { date: '2026-11-22', minutes: 40, courseId: 'c1' }, { date: '2026-11-29', minutes: 8, courseId: null },
];
const minuteCases = [[null, null], ['2026-11-29', null], ['2026-11-29', 'c1'], [null, 'c2'], ['2026-11-28', null]]
  .map(([date, courseId]) => ({ date, courseId, minutes: D.studyMinutes({ sessions }, date, courseId) }));
const today = '2026-11-29';
const week = (courseId) => Array.from({ length: 7 }, (_, i) => D.addDays(today, -i)).reduce((n, d) => n + D.studyMinutes({ sessions }, d, courseId), 0);
const weekCases = [null, 'c1', 'c2'].map(courseId => ({ courseId, today, minutes: week(courseId) }));

// ---------- F3 streaks ----------
const s = (date, minutes, courseId = 'c1') => ({ date, minutes, courseId });
const lesson = (date, courseId = 'c1') => ({ type: 'lesson', date, courseId });
const attempt = (date, courseId = 'c1') => ({ completedAt: `${date}T12:00:00`, courseId });
const streakCases = [
  ['no activity', {}, null],
  ['three days ending today', { sessions: [s('2026-11-27', 10), s('2026-11-28', 15), s('2026-11-29', 30)] }, null],
  ['today not active yet: streak ends yesterday', { sessions: [s('2026-11-27', 10), s('2026-11-28', 15)] }, null],
  ['gap resets current, keeps longest', { sessions: [s('2026-11-20', 10), s('2026-11-21', 10), s('2026-11-22', 10), s('2026-11-23', 10), s('2026-11-28', 10), s('2026-11-29', 10)] }, null],
  ['under 10 minutes is not active, but sessions add up', { sessions: [s('2026-11-29', 9.5), s('2026-11-28', 6), s('2026-11-28', 4)] }, null],
  ['lesson completion or quiz alone makes a day active', { history: [lesson('2026-11-28')], attempts: [attempt('2026-11-29')] }, null],
  ['two days ago only: current is 0', { sessions: [s('2026-11-27', 60)] }, null],
  ['course filter', { sessions: [s('2026-11-28', 20, 'c1'), s('2026-11-29', 20, 'c2')], history: [lesson('2026-11-29', 'c1')] }, 'c1'],
  ['future dates ignored for longest', { sessions: [s('2026-11-29', 20), s('2026-12-01', 20), s('2026-12-02', 20), s('2026-12-03', 20)] }, null],
].map(([name, st, courseId]) => {
  const state = { sessions: st.sessions || [], history: st.history || [], attempts: st.attempts || [] };
  const r = D.streaks(state, today, courseId);
  return { name, today, courseId, ...state, current: r.current, longest: r.longest, dates: [...r.dates].sort() };
});

// ---------- F4 scoring ----------
const bank = banks.javascript;
const pick = (ids) => ids.map(id => bank.find(q => q.id === id));
const ten = pick(['js1', 'js2', 'js3', 'js4', 'js5', 'js6', 'js7', 'js8', 'js9', 'js10']);
const answersWith = (qs, correctCount, unansweredFrom = qs.length) =>
  Object.fromEntries(qs.slice(0, unansweredFrom).map((q, i) => [q.id, i < correctCount ? q.answer : (q.answer + 1) % q.options.length]));
const scoreCases = [
  ['10 questions, 6 correct = 60% (PRD acceptance)', ten, answersWith(ten, 6)],
  ['8 questions, 1 correct = 12.5% rounds to 13', ten.slice(0, 8), answersWith(ten.slice(0, 8), 1)],
  ['unanswered count as incorrect', ten, answersWith(ten, 4, 7)],
  ['all correct', ten.slice(0, 3), answersWith(ten.slice(0, 3), 3)],
  ['nothing answered', ten.slice(0, 4), {}],
  ['empty quiz', [], {}],
].map(([name, questions, answers]) => ({ name, questions, answers, result: (({ score, correct, total, topics }) => ({ score, correct, total, topics }))(D.scoreQuiz(questions, answers)) }));

// ---------- F4 topic performance ----------
const att = (completedAt, topics) => ({ courseId: 'c1', completedAt, topics });
const t = (correct, total, answered = total) => ({ correct, total, answered });
const topicCases = [
  ['1 of 4 correct is Weak (PRD acceptance)', [att('2026-11-27T10:00:00Z', { DOM: t(0, 2) }), att('2026-11-28T10:00:00Z', { DOM: t(1, 2) })]],
  ['only the last 3 attempts with the topic count', [
    att('2026-11-20T10:00:00Z', { Arrays: t(0, 5) }), att('2026-11-21T10:00:00Z', { Arrays: t(2, 2) }),
    att('2026-11-22T10:00:00Z', { Arrays: t(2, 2), DOM: t(1, 1) }), att('2026-11-23T10:00:00Z', { Arrays: t(2, 2) })]],
  ['boundaries: 60 Needs review, 80 Strong, 59.x Weak', [
    att('2026-11-25T10:00:00Z', { A: t(3, 5), B: t(4, 5), C: t(16, 27), D: t(79, 100) })]],
  ['fewer than 3 answered is Not enough data', [att('2026-11-25T10:00:00Z', { A: t(2, 2), B: t(0, 5, 2) })]],
  ['legacy attempt without answered uses total', [att('2026-11-25T10:00:00Z', { A: { correct: 3, total: 3 } })]],
  ['one decimal score (2 of 3 = 66.7)', [att('2026-11-25T10:00:00Z', { A: t(2, 3) })]],
].map(([name, attempts]) => ({ name, attempts, result: D.topicPerformance(attempts, 'c1') }));

// ---------- F1 duration (already covered by Phase 2 tests; kept here for one-file parity) ----------
const durationCases = [[10, 'Beginner'], [12, 'Intermediate'], [15, 'Advanced'], [null, 'Beginner'], [0, 'Intermediate'], [7.5, 'Advanced']]
  .map(([videoMinutes, level]) => ({ videoMinutes, level: level.toLowerCase(), minutes: D.estimate(videoMinutes, level) }));

// ---------- F5 planner ----------
// JS availability is keyed by getDay() (0 = Sunday); the backend uses mon…sun names.
const DAYNAMES = ['sun', 'mon', 'tue', 'wed', 'thu', 'fri', 'sat'];
const byName = (av) => Object.fromEntries(Object.entries(av).map(([d, m]) => [DAYNAMES[d], m]));
const weekdays = (m) => ({ 0: 0, 1: m, 2: m, 3: m, 4: m, 5: m, 6: 0 });
let MONDAY = '2026-11-30';
while (new Date(`${MONDAY}T12:00:00`).getDay() !== 1) MONDAY = D.addDays(MONDAY, 1);
const plesson = (id, minutes, extra = {}) => ({ id, title: `Lesson ${id}`, minutes, status: 'not-started', topicIds: [], prerequisites: [], ...extra });
const chain = (ls) => ls.map((l, i) => ({ ...l, prerequisites: i ? [ls[i - 1].id] : [] }));
const tenLessons = chain(Array.from({ length: 10 }, (_, i) => plesson(`L${i + 1}`, 30)));
const runPlan = ({ lessons, availability, startDate = MONDAY, deadline, today = MONDAY, fromToday = true, plan = [], revisions = [] }) => {
  const state = { planner: { startDate, deadline, availability, courseId: 'c1' }, courses: [{ id: 'c1', modules: [{ lessons }] }], plan, revisions };
  return D.schedule(state, today, fromToday);
};
const plannerScenario = (name, input) => {
  const r = runPlan(input);
  return { name, input: { ...input, availability: byName(input.availability), startDate: input.startDate || MONDAY, today: input.today || MONDAY, fromToday: input.fromToday ?? true,
      lessons: input.lessons.map(({ id, title, minutes, status, prerequisites }) => ({ id, title, minutes, status, prerequisites })),
      plan: (input.plan || []).map(({ date, lessonId, revisionTopicId, minutes, status, title }) => ({ date, lessonId, revisionTopicId: revisionTopicId || null, minutes, status, title })),
      revisions: (input.revisions || []).map(({ topic, sourceLessonId }) => ({ topic, sourceLessonId })) },
    result: { error: r.error || '', health: r.health, shortfall: r.shortfall, finishDate: r.finishDate || null,
      tasks: (r.tasks || []).map(t => ({ date: t.date, lessonId: t.lessonId, revisionTopicId: t.revisionTopicId || null, minutes: t.minutes, status: t.status, longSession: !!t.longSession })) } };
};
const firstPlan = runPlan({ lessons: tenLessons, availability: weekdays(60), deadline: D.addDays(MONDAY, 13) }).tasks;
const missedMonday = firstPlan.map(t => t.date === MONDAY ? { ...t, status: 'missed' } : t);
const doneAndMissed = firstPlan.map(t => t.date === MONDAY ? { ...t, status: t.lessonId === 'L1' ? 'done' : 'missed' } : t);
const plannerCases = [
  plannerScenario('PRD: 10 lessons x 30 min, 60 min Mon-Fri, two weeks -> On track', { lessons: tenLessons, availability: weekdays(60), deadline: D.addDays(MONDAY, 13) }),
  plannerScenario('PRD: halved time, two-week deadline still fits', { lessons: tenLessons, availability: weekdays(30), deadline: D.addDays(MONDAY, 13) }),
  plannerScenario('PRD: halved time, deadline no longer feasible -> At risk', { lessons: tenLessons, availability: weekdays(30), deadline: D.addDays(MONDAY, 8) }),
  plannerScenario('PRD: Monday missed, reschedule from Tuesday without duplicates', { lessons: tenLessons, availability: weekdays(60), deadline: D.addDays(MONDAY, 13), today: D.addDays(MONDAY, 1), plan: missedMonday }),
  plannerScenario('reschedule keeps a done task and its minutes on its day', { lessons: tenLessons.map(l => l.id === 'L1' ? { ...l, status: 'completed' } : l), availability: weekdays(60), deadline: D.addDays(MONDAY, 13), today: MONDAY, plan: doneAndMissed }),
  plannerScenario('long session goes alone on the next available day', { lessons: chain([plesson('A', 20), plesson('B', 90), plesson('C', 20)]), availability: weekdays(60), deadline: D.addDays(MONDAY, 6) }),
  plannerScenario('prerequisite later in the path is scheduled first', { lessons: [plesson('A', 30), plesson('B', 30, { prerequisites: ['C'] }), plesson('C', 30)], availability: weekdays(60), deadline: D.addDays(MONDAY, 6) }),
  plannerScenario('revision tasks follow the lesson that introduces the topic', { lessons: chain([plesson('A', 30, { status: 'completed' }), plesson('B', 30), plesson('C', 30)]), availability: weekdays(60), deadline: D.addDays(MONDAY, 6), revisions: [{ id: 'r1', courseId: 'c1', topic: 'DOM', sourceLessonId: 'B' }, { id: 'r2', courseId: 'c1', topic: 'Arrays', sourceLessonId: 'A' }] }),
  plannerScenario('completed and skipped lessons are not scheduled', { lessons: chain([plesson('A', 30, { status: 'completed' }), plesson('B', 30, { status: 'skipped' }), plesson('C', 30, { status: 'in-progress' })]), availability: weekdays(60), deadline: D.addDays(MONDAY, 6) }),
  plannerScenario('weekend-only availability', { lessons: chain([plesson('A', 45), plesson('B', 45), plesson('C', 45)]), availability: { 0: 90, 1: 0, 2: 0, 3: 0, 4: 0, 5: 0, 6: 45 }, deadline: D.addDays(MONDAY, 20) }),
  plannerScenario('start in the past without fromToday -> missed, Behind', { lessons: chain([plesson('A', 30), plesson('B', 30), plesson('C', 30)]), availability: weekdays(30), startDate: MONDAY, today: D.addDays(MONDAY, 2), fromToday: false, deadline: D.addDays(MONDAY, 13) }),
  plannerScenario('circular prerequisites -> error', { lessons: [plesson('A', 30, { prerequisites: ['B'] }), plesson('B', 30, { prerequisites: ['A'] })], availability: weekdays(60), deadline: D.addDays(MONDAY, 6) }),
  plannerScenario('deadline before start -> error', { lessons: tenLessons, availability: weekdays(60), deadline: D.addDays(MONDAY, -1) }),
  plannerScenario('no study time in the week -> error', { lessons: tenLessons, availability: weekdays(0), deadline: D.addDays(MONDAY, 6) }),
];
const healthCases = [
  ['on track', firstPlan, D.addDays(MONDAY, 13), MONDAY],
  ['behind: an open task in the past', firstPlan, D.addDays(MONDAY, 13), D.addDays(MONDAY, 1)],
  ['done tasks in the past are fine', firstPlan.map(t => t.date === MONDAY ? { ...t, status: 'done' } : t), D.addDays(MONDAY, 13), D.addDays(MONDAY, 1)],
  ['at risk: open tasks after the deadline', firstPlan, D.addDays(MONDAY, 2), MONDAY],
].map(([name, plan, deadline, today]) => {
  const r = D.planHealth({ plan, planner: { deadline } }, today);
  return { name, deadline, today, plan: plan.map(({ date, lessonId, minutes, status }) => ({ date, lessonId, minutes, status })), result: { health: r.health, shortfall: r.shortfall, finishDate: r.finishDate } };
});
const validationCases = [
  [MONDAY, D.addDays(MONDAY, 6), weekdays(60)], [MONDAY, MONDAY, weekdays(60)], [MONDAY, D.addDays(MONDAY, -1), weekdays(60)],
  [MONDAY, D.addDays(MONDAY, 6), weekdays(0)], [MONDAY, D.addDays(MONDAY, 6), { ...weekdays(60), 3: 1441 }], [MONDAY, D.addDays(MONDAY, 6), { ...weekdays(0), 6: 1 }],
].map(([startDate, deadline, availability]) => ({ startDate, deadline, availability: byName(availability), error: D.validatePlan({ startDate, deadline, availability }) }));

// ---------- F1 path generator ----------
const shape = (modules, oldStatuses = {}) => {
  const titleOf = Object.fromEntries(modules.flatMap(m => m.lessons.map(l => [l.id, l.title])));
  const isOld = (id) => id in oldStatuses;
  return modules.map(m => ({ id: m.id.startsWith('M') ? m.id : 'new', title: m.title, locked: !!m.locked,
    lessons: m.lessons.map(l => ({ id: isOld(l.id) ? l.id : 'new', title: l.title, video: l.video || null, locked: !!l.locked,
      status: l.status, minutes: l.minutes, videoMinutes: l.videoMinutes, suggestedSkip: !!l.suggestedSkip, topicIds: l.topicIds, objectives: l.objectives,
      prerequisites: (l.prerequisites || []).map(p => titleOf[p] || p) })) }));
};
// Give generated ids stable names so they can be used as "old" input in later scenarios.
const named = (modules) => modules.map((m, i) => ({ ...m, id: `M${i}`, lessons: m.lessons.map((l, j) => ({ ...l, id: `L${i}${j}` })) }))
  .map(m => ({ ...m, lessons: m.lessons }));
const rewire = (modules) => D.wirePrerequisites(modules);
const statuses = (modules) => Object.fromEntries(modules.flatMap(m => m.lessons.map(l => [l.id, l.status])));
const oldOut = (modules) => modules.map(m => ({ id: m.id, title: m.title, locked: !!m.locked,
  lessons: m.lessons.map(l => ({ id: l.id, title: l.title, video: l.video || null, locked: !!l.locked, status: l.status, prerequisites: l.prerequisites || [] })) }));
const pathScenario = (name, course, goal, old = []) => ({ name, course, goal, old: oldOut(old), result: shape(D.generatePath(course, goal, structuredClone(old)), statuses(old)), subjectKey: D.subjectKey(course), recommended: D.recommendedPrerequisites(course) });
const jsCourse = { subject: 'Web development', title: 'JavaScript Foundations', difficulty: 'Beginner' };
const jsOld = rewire(named(D.generatePath(jsCourse, { level: 'Beginner' })));
jsOld[0].lessons[0].status = 'completed'; jsOld[0].lessons[1].status = 'in-progress'; jsOld[2].lessons[2].status = 'completed';
const locked = structuredClone(jsOld);
locked[1].lessons[0] = { ...locked[1].lessons[0], title: 'My own conditionals lesson', locked: true, status: 'completed' };
locked[3] = { ...locked[3], locked: true, title: 'My final module' };
const moved = locked[0].lessons.splice(2, 1)[0]; locked[2].lessons.unshift({ ...moved, locked: true, title: 'Operators (moved)' });
locked.push({ id: 'M9', title: 'Extra practice', locked: false, lessons: [{ id: 'L90', title: 'Bonus lesson', video: 'https://example.com/bonus', locked: true, status: 'not-started', minutes: 30, topicIds: ['Practice'], prerequisites: [] }, { id: 'L91', title: 'Unlocked extra', video: null, locked: false, status: 'not-started', minutes: 20, topicIds: ['Practice'], prerequisites: [] }] });
locked.push({ id: 'M8', title: 'Dropped module', locked: false, lessons: [{ id: 'L80', title: 'Gone', video: null, locked: false, status: 'completed', minutes: 20, topicIds: [], prerequisites: [] }] });
const generalCourse = { subject: 'Cooking', title: 'Kitchen basics', difficulty: 'Advanced' };
const generalOld = rewire(named(D.generatePath(generalCourse, { level: 'Advanced' })));
generalOld[1].lessons[1].status = 'completed';
const pathCases = [
  pathScenario('javascript, beginner, fresh', jsCourse, { level: 'Beginner' }),
  pathScenario('python, intermediate, known topics suggest skips', { subject: 'Data science', title: 'Python 101', difficulty: 'Beginner' }, { level: 'Intermediate', knownTopics: 'types, Control Flow' }),
  pathScenario('design, advanced', { subject: 'UX', title: 'Design thinking', difficulty: 'Advanced' }, { level: 'Advanced', knownTopics: 'research' }),
  pathScenario('general subject: no videos', generalCourse, { level: 'Advanced' }),
  pathScenario('regenerate keeps completion by video URL', jsCourse, { level: 'Beginner' }, jsOld),
  pathScenario('regenerate at a new level re-estimates durations', jsCourse, { level: 'Advanced' }, jsOld),
  pathScenario('regenerate keeps locked lessons, locked modules and locked extras', jsCourse, { level: 'Beginner' }, locked),
  pathScenario('general regenerate matches by position', generalCourse, { level: 'Advanced' }, generalOld),
];
const subjectCases = [['Web development', 'x'], ['', 'Intro to JavaScript'], ['Frontend', 'x'], ['', 'UI basics'], ['', 'Build a guide'], ['UX research', 'x'], ['', 'Python'], ['Data Science', 'x'], ['History', 'Rome']]
  .map(([subject, title]) => ({ subject, title, key: D.subjectKey({ subject, title }) }));

// ---------- F4 adaptive question selection ----------
const jsBank = banks.javascript;
const qCourse = (statuses = {}) => ({ id: 'c1', modules: [
  { id: 'm1', lessons: [{ id: 'a', topicIds: ['Variables'] }, { id: 'b', topicIds: ['Functions'] }] },
  { id: 'm2', lessons: [{ id: 'c', topicIds: ['Arrays'] }, { id: 'd', topicIds: ['DOM'] }] }]
  .map(m => ({ ...m, lessons: m.lessons.map(l => ({ ...l, status: statuses[l.id]?.[0] || 'not-started', completedAt: statuses[l.id]?.[1] })) })) });
const qAttempt = (completedAt, score, difficulty, topics) => ({ courseId: 'c1', completedAt, score, difficulty, topics });
const selectCases = [
  ['no history: easiest first, mixed', qCourse(), [], {}],
  ['topic scope', qCourse(), [], { topic: 'Arrays' }],
  ['lesson scope', qCourse(), [], { lessonId: 'b' }],
  ['module scope', qCourse(), [], { moduleId: 'm2' }],
  ['score >= 80 raises difficulty', qCourse(), [qAttempt('2026-11-28T10:00:00Z', 90, 1, { Variables: t(9, 10) })], {}],
  ['score < 50 lowers difficulty', qCourse(), [qAttempt('2026-11-28T10:00:00Z', 40, 3, { Variables: t(4, 10) })], {}],
  ['weak topics first, then recent lessons', qCourse({ c: ['completed', '2026-11-27'], a: ['completed', '2026-11-20'] }),
    [qAttempt('2026-11-28T10:00:00Z', 60, 2, { DOM: t(0, 4), Functions: t(3, 4) })], {}],
  ['count smaller than pool', qCourse(), [], {}, 4],
].map(([name, course, attempts, scope, count = 10]) => ({ name, course, attempts, scope, count,
  result: D.selectQuestions(jsBank, course, attempts, scope, count).map(q => ({ id: q.id, difficulty: q.difficulty, sourceLessonId: q.sourceLessonId || null })) }));

// ---------- Phase 7: more parity ----------
const pl = (id, prerequisites = []) => ({ id, title: id, status: 'not-started', minutes: 20, topicIds: [], prerequisites });
const prereqCases = [
  ['in order: no violations', [[pl('a'), pl('b', ['a'])], [pl('c', ['a', 'b'])]]],
  ['prerequisite after the lesson', [[pl('b', ['a']), pl('a')]]],
  ['missing prerequisite', [[pl('a', ['gone'])]]],
  ['self prerequisite', [[pl('a', ['a'])]]],
  ['several broken across modules', [[pl('c', ['a', 'b'])], [pl('a'), pl('b', ['a', 'c'])]]],
].map(([name, modules]) => {
  const course = { modules: modules.map((lessons, i) => ({ id: `m${i}`, lessons })) };
  const violations = D.prerequisiteViolations(course);
  const fixed = structuredClone(course); D.removeBrokenPrerequisites(fixed);
  return { name, modules: modules.map(ls => ls.map(l => ({ id: l.id, prerequisites: l.prerequisites }))), violations,
    fixed: Object.fromEntries(D.lessons(fixed).map(l => [l.id, l.prerequisites])) };
});
const estimateNoPracticeCases = [[10, 'Beginner'], [12, 'Intermediate'], [null, 'Advanced']]
  .map(([videoMinutes, level]) => ({ videoMinutes, level: level.toLowerCase(), minutes: D.estimate(videoMinutes, level, false) }));
// logSession compares with the real "today", so record day offsets, not dates.
const sessionCases = [[1, 0], [0.99, 0], [0, 0], [1440, 0], [1440.5, 0], [30, 1], [30, -1], [-5, 0], [12.5, 0]]
  .map(([minutes, offset]) => {
    const state = { sessions: [], history: [] };
    return { minutes, dayOffset: offset, accepted: D.logSession(state, { date: D.addDays(D.dateKey(), offset), minutes, source: 'manual' }) };
  });
const edgeStreak = (name, today, sessionsByDate, courseId = null) => {
  const sessions = Object.entries(sessionsByDate).flatMap(([date, list]) => list.map(minutes => ({ date, minutes, courseId: 'c1' })));
  const r = D.streaks({ sessions, history: [], attempts: [] }, today, courseId);
  return { name, today, courseId, sessions, history: [], attempts: [], current: r.current, longest: r.longest, dates: [...r.dates].sort() };
};
const streakEdgeCases = [
  edgeStreak('across a month and year boundary', '2027-01-02', { '2026-12-30': [10], '2026-12-31': [10], '2027-01-01': [10], '2027-01-02': [10] }),
  edgeStreak('across a leap day', '2028-03-01', { '2028-02-28': [10], '2028-02-29': [15], '2028-03-01': [20] }),
  edgeStreak('exactly 10 minutes from three sessions', '2026-11-29', { '2026-11-29': [3, 3, 4] }),
  edgeStreak('9.99 minutes is not active', '2026-11-29', { '2026-11-29': [9.99] }),
  edgeStreak('only future activity', '2026-11-29', { '2026-12-05': [30] }),
  edgeStreak('long ago only', '2026-11-29', { '2025-01-01': [60], '2025-01-02': [60] }),
  edgeStreak('two runs, the older is longer', '2026-11-29', { '2026-11-01': [10], '2026-11-02': [10], '2026-11-03': [10], '2026-11-28': [10], '2026-11-29': [10] }),
];
const tieCases = [
  ['equal timestamps keep their order', [att('2026-11-25T10:00:00Z', { A: t(1, 1) }), att('2026-11-25T10:00:00Z', { B: t(0, 1) }), att('2026-11-24T10:00:00Z', { A: t(0, 3) })]],
  ['zero-question topic', [att('2026-11-25T10:00:00Z', { A: t(0, 0, 0) })]],
  ['more than three attempts, mixed topics', [1, 2, 3, 4, 5].map(d => att(`2026-11-2${d}T10:00:00Z`, d % 2 ? { A: t(d === 5 ? 0 : 1, 1), B: t(1, 1) } : { B: t(0, 2) }))],
].map(([name, attempts]) => ({ name, attempts, result: D.topicPerformance(attempts, 'c1') }));

// ---------- sample content for the backend's no-AI fallback ----------
const notesTopics = ['Variables', 'Functions', 'Arrays', 'DOM', 'Hierarchy', 'Accessibility', 'Research', 'Types', 'Control flow', 'Recall', 'Practice'];
const toNotes = (n) => ({ summary: n.summary, keyConcepts: n.keyConcepts.map(({ term, definition }) => ({ term, definition })), takeaways: n.takeaways, revisionNotes: n.revisionNotes, practiceTasks: n.practiceTasks });
const sampleNotesOut = { byTopic: Object.fromEntries(notesTopics.map(k => [k, toNotes(sampleNotes({ topicIds: [k] }))])),
  pythonFunctions: toNotes(sampleNotes({ topicIds: ['Functions'], sampleSubject: 'python' })) };
writeFileSync(join(here, '..', 'app', 'data', 'sample_notes.json'), JSON.stringify({ _source: 'Exported from sampleNotes() in src/data.js by scripts/generate_parity_fixtures.mjs', ...sampleNotesOut }, null, 2) + '\n');
writeFileSync(join(here, '..', 'app', 'data', 'question_banks.json'), JSON.stringify({ _source: 'Exported from banks in src/data.js by scripts/generate_parity_fixtures.mjs', ...banks }, null, 2) + '\n');

const fixtures = { generatedFrom: 'src/domain.js', monday: MONDAY, progressCases, minuteCases, weekCases, streakCases, scoreCases, topicCases, durationCases, plannerCases, healthCases, validationCases, pathCases, subjectCases, selectCases, prereqCases, estimateNoPracticeCases, sessionCases, streakEdgeCases, tieCases };
writeFileSync(join(out, 'parity.json'), JSON.stringify(fixtures, null, 2) + '\n');
console.log('wrote tests/fixtures/parity.json, app/data/sample_notes.json, app/data/question_banks.json');
