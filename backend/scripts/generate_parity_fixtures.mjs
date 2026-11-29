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
import { banks } from '../../src/data.js';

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

const fixtures = { generatedFrom: 'src/domain.js', progressCases, minuteCases, weekCases, streakCases, scoreCases, topicCases, durationCases };
writeFileSync(join(out, 'parity.json'), JSON.stringify(fixtures, null, 2) + '\n');
writeFileSync(join(here, '..', 'app', 'data', 'question_bank_javascript.json'), JSON.stringify(bank, null, 2) + '\n');
console.log(`wrote ${join(out, 'parity.json')} and app/data/question_bank_javascript.json`);
