// Phase 10F live check: quizzes, attempts, topic labels and recommendations through the frontend's
// quiz service against a REAL local FastAPI started by backend/scripts/live_test_server.py with
// LIVE_FAKE_AI=1 (fixed transcripts, a deterministic fake AI instead of Groq, throwaway database).
//
//   LEARNPATH_LIVE_NOTES_API=http://localhost:8012 node --test tests/quiz-live.test.js
import test from 'node:test';
import assert from 'node:assert/strict';
import { createSessionStore } from '../src/api/session.js';
import { createAuthService } from '../src/api/auth.js';
import { createCourseService } from '../src/api/courses.js';
import { createQuizService } from '../src/api/quizzes.js';
import { newSubmissionKey } from '../src/api/progress.js';
import { KINDS } from '../src/api/errors.js';

const BASE = process.env.LEARNPATH_LIVE_NOTES_API;
const skip = !BASE && 'set LEARNPATH_LIVE_NOTES_API (live_test_server.py with LIVE_FAKE_AI=1) to run';
const run = `${Date.now()}-${Math.random().toString(16).slice(2, 8)}`;
const PASSWORD = 'correct-horse-battery';
const WITH_TRANSCRIPT = 'https://www.youtube.com/watch?v=W6NZfCO5SIk';

function tab() {
  const data = new Map();
  return { getItem: k => data.get(k) ?? null, setItem: (k, v) => data.set(k, String(v)), removeItem: k => data.delete(k) };
}
async function account(name) {
  const storage = tab();
  const session = createSessionStore({ storage });
  const auth = createAuthService({ baseUrl: BASE, session });
  await auth.register({ name, email: `${name.toLowerCase()}-${run}@example.com`, password: PASSWORD });
  return { auth, storage, courses: createCourseService(auth), quizzes: createQuizService(auth) };
}
const all = (draft, pick) => Object.fromEntries(draft.questions.map((q, i) => [q.id, pick(q, i)]));

let asha, course, lessons;

test('Setup: a JavaScript course (sample question bank) with lessons that have / lack a transcript', { skip }, async () => {
  asha = await account('Asha');
  course = await asha.courses.create({ title: 'JavaScript Quiz Live', subject: 'Web development', description: 'F4 live test', difficulty: 'Beginner' });
  const module = await asha.courses.addModule(course.id, 'Quiz module');
  const add = (title, url) => asha.courses.addLesson(course.id, { module_id: module.id, title, video_url: url, video_minutes: 10, topics: ['Variables'] });
  lessons = { ai: await add('Variables in depth', WITH_TRANSCRIPT), broken: await add('Broken AI variables', WITH_TRANSCRIPT), plain: await add('Variables recap', null) };
  const perf = await asha.quizzes.performance(course.id);
  assert.deepEqual([perf.topics, perf.score_trend], [[], []]);                // a new learner: no data
  assert.deepEqual((await asha.quizzes.recommendations(course.id)).recommendations, []);
});

test('Lesson quiz from the transcript is AI-written; invalid AI output and no material use the bank', { skip }, async () => {
  const ai = await asha.quizzes.lessonQuiz(lessons.ai.id, 5);
  assert.deepEqual([ai.source, ai.fallbackReason, ai.draft.questions.length], ['ai', null, 5]);
  assert.match(ai.draft.questions[0].prompt, /AI question 1 about Variables in depth/);
  assert.equal(ai.draft.questions.every(q => q.options.length === 4 && q.topic === 'Variables'), true);
  const fetched = await asha.quizzes.getQuiz(ai.draft.quizId);              // answers never sent early
  assert.equal(fetched.questions.some(q => 'correct_answer' in q || 'explanation' in q), false);
  const broken = await asha.quizzes.lessonQuiz(lessons.broken.id, 5);
  assert.equal(broken.source, 'sample');
  assert.equal(broken.fallbackReason, 'rule_violation');                    // 4 questions, 5 asked
  const plain = await asha.quizzes.lessonQuiz(lessons.plain.id, 3);         // no notes, no transcript
  assert.deepEqual([plain.source, plain.fallbackReason], ['sample', null]);  // no AI call at all
});

test('Mixed practice is always selected from the bank; topic practice is AI-written from cached material', { skip }, async () => {
  const mixed = await asha.quizzes.practice(course.id);
  assert.equal(mixed.source, 'sample');
  const topicId = mixed.draft.questions.find(q => q.topic === 'Variables')?.topicId;
  assert.ok(topicId);
  const topic = await asha.quizzes.practice(course.id, { topicId, count: 4 });
  assert.deepEqual([topic.source, topic.draft.scope, topic.draft.questions.length], ['ai', 'topic', 4]);
});

test('Scoring is the server’s: all right, all wrong, unanswered confirmation, invalid answers', { skip }, async () => {
  const { draft } = await asha.quizzes.lessonQuiz(lessons.ai.id, 4);       // the fake AI's answer is index 1
  const right = await asha.quizzes.submit({ ...draft, answers: all(draft, () => 1) });
  assert.deepEqual([right.score, right.correct, right.total, right.unanswered], [100, 4, 4, 0]);
  assert.equal(right.review[0].explanation, 'Because Variables in depth works that way.');   // revealed after
  const again = { ...draft, submissionKey: newSubmissionKey() };            // a retake
  const wrong = await asha.quizzes.submit({ ...again, answers: all(draft, () => 0) });
  assert.deepEqual([wrong.score, wrong.correct], [0, 0]);
  const partial = { ...draft, submissionKey: newSubmissionKey(), answers: { [draft.questions[0].id]: 1, [draft.questions[1].id]: 0 } };
  await assert.rejects(asha.quizzes.submit(partial), err => err.code === 'unanswered_questions' && err.details.length === 2);
  const mixed = await asha.quizzes.submit(partial, { allowUnanswered: true });
  assert.deepEqual([mixed.score, mixed.correct, mixed.unanswered], [25, 1, 2]);     // unanswered = incorrect
  await assert.rejects(asha.quizzes.submit({ ...draft, submissionKey: newSubmissionKey(), answers: all(draft, () => 7) }),
    err => err.kind === KINDS.VALIDATION && err.details[0].type === 'invalid_answer');
  const history = await asha.quizzes.history(draft.quizId);
  assert.deepEqual(history.trend, [100, 0, 25]);                            // every attempt kept, oldest first
});

test('A retried submission (same key) never creates a second attempt; the result reads back', { skip }, async () => {
  const { draft } = await asha.quizzes.lessonQuiz(lessons.ai.id, 3);
  const answered = { ...draft, answers: all(draft, () => 1) };
  const first = await asha.quizzes.submit(answered);
  await assert.rejects(asha.quizzes.submit(answered), err => err.code === 'already_submitted' && err.details.attempt_id === first.id);
  const recovered = await asha.quizzes.attempt(first.id);                   // what the app shows instead
  assert.deepEqual([recovered.score, recovered.review.length, recovered.courseId], [100, 3, course.id]);
  assert.equal((await asha.quizzes.history(draft.quizId)).attempts.length, 1);
});

test('Weak topic from real attempts → revision lessons + practice; practising updates the label', { skip }, async () => {
  const fresh = await account('Weak');
  const c = await fresh.courses.create({ title: 'JavaScript Weak Live', subject: 'Web development', description: 'x', difficulty: 'Beginner' });
  const m = await fresh.courses.addModule(c.id, 'M');
  const lesson = await fresh.courses.addLesson(c.id, { module_id: m.id, title: 'Variables basics', video_url: WITH_TRANSCRIPT, video_minutes: 10, topics: ['Variables'] });
  const { draft } = await fresh.quizzes.lessonQuiz(lesson.id, 4);
  await fresh.quizzes.submit({ ...draft, answers: all(draft, (q, i) => (i === 0 ? 1 : 0)) });   // 1 of 4
  let perf = await fresh.quizzes.performance(c.id);
  assert.deepEqual(perf.topics.map(t => [t.topic, t.score, t.status, t.label]), [['Variables', 25, 'weak', 'Weak']]);
  const recs = (await fresh.quizzes.recommendations(c.id)).recommendations;
  assert.equal(recs.length, 1);
  assert.deepEqual(recs[0].revision_lessons.map(x => x.title), ['Variables basics']);
  assert.equal(recs[0].add_to_plan, null);                                   // no study plan yet
  const practice = await fresh.quizzes.practice(c.id, { topicId: recs[0].topic_id, count: 4 });
  assert.equal(practice.draft.scope, 'topic');
  for (let i = 0; i < 2; i++) {
    const { draft: d } = await fresh.quizzes.practice(c.id, { topicId: recs[0].topic_id, count: 4 });
    await fresh.quizzes.submit({ ...d, answers: all(d, () => 1) });          // practise well
  }
  await fresh.quizzes.submit({ ...practice.draft, answers: all(practice.draft, () => 1) });
  perf = await fresh.quizzes.performance(c.id);                              // last 3 attempts: 12 of 12
  assert.deepEqual(perf.topics.map(t => [t.status, t.score]), [['strong', 100]]);
  assert.deepEqual((await fresh.quizzes.recommendations(c.id)).recommendations, []);
});

test('Account isolation: another learner can’t see, take or read your quizzes and attempts', { skip }, async () => {
  const ben = await account('Ben');
  const { draft } = await asha.quizzes.lessonQuiz(lessons.ai.id, 3);
  const mine = await asha.quizzes.submit({ ...draft, answers: all(draft, () => 1) });
  await assert.rejects(ben.quizzes.getQuiz(draft.quizId), err => err.kind === KINDS.NOT_FOUND);
  await assert.rejects(ben.quizzes.submit({ ...draft, submissionKey: newSubmissionKey(), answers: all(draft, () => 1) }), err => err.kind === KINDS.NOT_FOUND);
  await assert.rejects(ben.quizzes.attempt(mine.id), err => err.kind === KINDS.NOT_FOUND);
  await assert.rejects(ben.quizzes.performance(course.id), err => err.kind === KINDS.NOT_FOUND);
  await assert.rejects(ben.quizzes.lessonQuiz(lessons.ai.id), err => err.kind === KINDS.NOT_FOUND);
});

test('Logout during generation or submission cancels it; backend down is a clear error', { skip }, async () => {
  const pending = asha.quizzes.lessonQuiz(lessons.ai.id, 3);
  asha.auth.logout();
  await assert.rejects(pending, err => err.kind === KINDS.ABORTED);
  const down = createQuizService(createAuthService({ baseUrl: 'http://127.0.0.1:9', session: createSessionStore({ storage: tab() }) }));
  await assert.rejects(down.performance(course.id), err => err.kind === KINDS.NETWORK);
});
