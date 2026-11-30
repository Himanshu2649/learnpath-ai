// Phase 10F: quiz mapping, starting practice, submitting (with every failure path) and the
// server-only results — fake quiz service, stand-in UI helpers, no browser, no server.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createQuizActions } from '../src/quiz-actions.js';
import { toQuizDraft, toAnswerBody, toFrontendAttempt } from '../src/api/quizzes.js';
import { ApiError, KINDS } from '../src/api/errors.js';

const QUIZ = { id: 'q1', course_id: 'c1', title: 'JS · Mixed practice', scope: 'adaptive', difficulty: 2, source: 'sample',
  questions: [{ id: 'a', prompt: 'Pick let', options: ['const', 'let', 'var', 'static'], type: 'mcq', topic: 'Variables', topic_id: 't1' },
    { id: 'b', prompt: 'True?', options: ['True', 'False'], type: 'true-false', topic: 'DOM', topic_id: 't2' }] };
const RESULT = { id: 'r1', quiz_id: 'q1', quiz_title: 'JS · Mixed practice', course_id: 'c1', score: 50, correct: 1, total: 2,
  difficulty: 2, completed_at: '2026-11-30T10:00:00Z', topic_results: [],
  review: [{ question_id: 'a', prompt: 'Pick let', type: 'mcq', options: ['const', 'let', 'var', 'static'], selected: '1', correct_answer: '1', is_correct: true, explanation: 'let', topic: 'Variables' },
    { question_id: 'b', prompt: 'True?', type: 'true-false', options: ['True', 'False'], selected: null, correct_answer: '0', is_correct: false, explanation: 'x', topic: 'DOM' }],
  topic_performance: [{ topic_id: 't1', topic: 'Variables', correct: 1, total: 1, answered: 1, score: 100, status: 'not-enough-data', label: 'Not enough data' }] };

function memoryStorage() {
  const data = new Map();
  return { data, getItem: k => data.get(k) ?? null, setItem: (k, v) => data.set(k, String(v)), removeItem: k => data.delete(k) };
}
function harness(service = {}) {
  globalThis.sessionStorage = memoryStorage();
  const course = { id: 'c1', title: 'JS', modules: [] };
  const state = { quizDraft: null, attempts: [], courses: [course] };
  const V = { ui: {}, getCourse: () => course };
  const log = { toasts: [], navigations: [], dialogs: [], renders: 0, changed: 0, hash: 'quizzes' };
  const quizzes = {
    practice: async () => ({ draft: toQuizDraft(QUIZ), source: 'sample', fallbackReason: null }),
    lessonQuiz: async () => ({ draft: toQuizDraft({ ...QUIZ, source: 'ai' }), source: 'ai', fallbackReason: null }),
    submit: async () => toFrontendAttempt(RESULT), attempt: async () => toFrontendAttempt(RESULT),
    getQuiz: async () => QUIZ, performance: async () => ({ topics: [], score_trend: [] }),
    recommendations: async () => ({ recommendations: [] }), history: async () => ({ attempts: [], trend: [] }), ...service,
  };
  const actions = createQuizActions({ state, V, quizzes, auth: { session: { user: { id: 'u1' } } },
    toast: (m, e = false) => log.toasts.push([m, e]), render: () => { log.renders++; }, navigate: p => { log.navigations.push(p); log.hash = p; },
    confirmDialog: (t, x, action, label) => log.dialogs.push({ t, action, label }), route: () => ({ parts: log.hash.split('?')[0].split('/'), params: new URLSearchParams(log.hash.split('?')[1] || '') }),
    onChange: () => { log.changed++; }, renderTrend: list => list.map(a => a.score).join(',') });
  return { actions, state, V, log, course };
}
const btn = (data = {}) => ({ disabled: false, isConnected: true, setAttribute() {}, removeAttribute() {}, dataset: data });

test('Server quiz → the draft the quiz view renders; answers become JSON numbers', () => {
  const d = toQuizDraft(QUIZ);
  assert.deepEqual([d.quizId, d.courseId, d.source, d.questions[1].type, d.questions[0].topicId], ['q1', 'c1', 'sample', 'true-false', 't1']);
  assert.match(d.submissionKey, /^[0-9a-f-]{36}$/);
  assert.equal('answer' in d.questions[0] || 'correct_answer' in d.questions[0], false);   // no answers before submitting
  assert.deepEqual(toAnswerBody({ a: '1', b: 0, c: undefined, d: null }), { a: 1, b: 0 });
});

test('Server result → the results view: indexes, unanswered, explanations, server labels', () => {
  const a = toFrontendAttempt(RESULT);
  assert.deepEqual([a.score, a.correct, a.total, a.unanswered, a.courseId], [50, 1, 2, 1, 'c1']);
  assert.deepEqual([a.review[0].selected, a.review[0].answer, a.review[1].selected, a.review[1].answer], [1, 1, null, 0]);
  assert.equal(a.topicPerformance[0].label, 'Not enough data');
});

test('Starting practice: one request at a time, honest source message, replace asks first', async () => {
  let calls = 0, release;
  const { actions, state, log, course } = harness({ practice: () => { calls++; return new Promise(r => { release = r; }); } });
  const first = actions.actions['quiz-start'](btn(), { c: course });
  await actions.actions['quiz-start'](btn(), { c: course });
  assert.equal(calls, 1);
  release({ draft: toQuizDraft(QUIZ), source: 'sample', fallbackReason: 'schema_mismatch' });
  await first;
  assert.deepEqual(log.navigations, ['quiz']);
  assert.match(log.toasts.at(-1)[0], /AI wasn’t available, so questions were chosen from your course’s question bank/);
  await actions.actions['quiz-start'](btn(), { c: course });
  assert.equal(log.dialogs.at(-1).t, 'Start a fresh practice?');   // Cancel = keep the open quiz
  assert.equal(state.quizDraft.quizId, 'q1');
});

test('A lesson quiz from AI says so; a topic practice needs the server’s topic id', async () => {
  const { actions, log, course } = harness();
  await actions.actions['quiz-start'](btn({ lesson: 'l1' }), { c: course });
  assert.match(log.toasts.at(-1)[0], /written by AI from your lesson material/);
  const h = harness();
  await h.actions.actions['quiz-topic'](btn({}), { c: h.course });
  assert.equal(h.log.navigations.length, 0);
  assert.equal(h.log.toasts.at(-1)[1], true);
});

test('Unanswered questions: flagged and asked first; Cancel sends nothing; confirm sends allow_unanswered', async () => {
  const sent = [];
  const { actions, state, log } = harness({ submit: async (draft, o) => { sent.push(o.allowUnanswered); return toFrontendAttempt(RESULT); } });
  state.quizDraft = toQuizDraft(QUIZ, { answers: { a: 1 } });
  await actions.submit();
  assert.equal(state.quizDraft.flagUnanswered, true);
  assert.equal(sent.length, 0);                                    // waiting: Cancel = nothing
  await log.dialogs.at(-1).action();                               // "Submit anyway"
  assert.deepEqual(sent, [true]);
  assert.deepEqual(log.navigations.at(-1), 'results/r1');
  assert.equal(state.quizDraft, null);
  assert.equal(log.changed, 1);                                    // dashboard / streak refresh
});

test('A failed submission keeps every answer and the same key; resubmitting can’t duplicate', async () => {
  const keys = [];
  const answers = [new ApiError({ kind: KINDS.TIMEOUT }), null];
  const { actions, state, log } = harness({ submit: async draft => { keys.push(draft.submissionKey); const e = answers.shift(); if (e) throw e; return toFrontendAttempt(RESULT); } });
  state.quizDraft = toQuizDraft(QUIZ, { answers: { a: 1, b: 0 } });
  await actions.submit();
  assert.deepEqual(state.quizDraft.answers, { a: 1, b: 0 });
  assert.match(log.toasts.at(-1)[0], /aren’t submitted yet/);
  await actions.submit();
  assert.equal(keys[0], keys[1]);
  assert.equal(state.quizDraft, null);
});

test('“Already submitted” (the first try had been saved) shows that attempt instead of a new one', async () => {
  let loaded = 0;
  const { actions, state, log } = harness({
    submit: async () => { throw new ApiError({ kind: KINDS.CONFLICT, status: 409, code: 'already_submitted', message: 'x', details: { attempt_id: 'r1' } }); },
    attempt: async id => { loaded++; assert.equal(id, 'r1'); return toFrontendAttempt(RESULT); } });
  state.quizDraft = toQuizDraft(QUIZ, { answers: { a: 1, b: 0 } });
  await actions.submit();
  assert.equal(loaded, 1);
  assert.deepEqual([log.navigations.at(-1), state.attempts.length], ['results/r1', 1]);
});

test('Double submit while one is in flight sends one request', async () => {
  let calls = 0, release;
  const { actions, state } = harness({ submit: () => { calls++; return new Promise(r => { release = r; }); } });
  state.quizDraft = toQuizDraft(QUIZ, { answers: { a: 1, b: 0 } });
  const first = actions.submit();
  await actions.submit();
  assert.equal(calls, 1);
  release(toFrontendAttempt(RESULT));
  await first;
});

test('Invalid answers are rejected by the server and shown; the quiz stays open', async () => {
  const { actions, state, log } = harness({ submit: async () => { throw new ApiError({ kind: KINDS.VALIDATION, status: 422, message: 'Option index out of range' }); } });
  state.quizDraft = toQuizDraft(QUIZ, { answers: { a: 9, b: 0 } });
  await actions.submit();
  assert.deepEqual(log.toasts.at(-1), ['Option index out of range', true]);
  assert.ok(state.quizDraft);
});

test('A refresh restores the open quiz with its answers and key; a deleted quiz is dropped', async () => {
  const { actions, state } = harness();
  state.quizDraft = toQuizDraft(QUIZ, { answers: { a: 2 } });
  const key = state.quizDraft.submissionKey;
  actions.saveDraft();
  state.quizDraft = null;                                          // the page reloads
  await actions.restore();
  assert.deepEqual([state.quizDraft.answers, state.quizDraft.submissionKey], [{ a: 2 }, key]);
  const gone = harness({ getQuiz: async () => { throw new ApiError({ kind: KINDS.NOT_FOUND, status: 404, message: 'x' }); } });
  gone.state.quizDraft = toQuizDraft(QUIZ); gone.actions.saveDraft(); gone.state.quizDraft = null;
  await gone.actions.restore();
  assert.equal(gone.state.quizDraft, null);
});

test('Results after a refresh are loaded from the server; topic data per course, newest wins', async () => {
  const releases = [];
  const { actions, state, V, log } = harness({ performance: () => new Promise(r => releases.push(r)) });
  log.hash = 'results/r1';
  await actions.onRoute();
  await new Promise(r => setTimeout(r, 0));
  assert.equal(state.attempts[0].id, 'r1');
  assert.equal(V.ui.attemptStatus.status, 'ready');
  const a = actions.load('c1'); const b = actions.load('c1');
  releases.at(-1)({ topics: [{ topic: 'new' }], score_trend: [] });
  releases.at(-2)({ topics: [{ topic: 'old' }], score_trend: [] });
  await Promise.all([a, b]);
  assert.equal(V.ui.quizData.c1.performance.topics[0].topic, 'new');
});

test('Logout clears quizzes, attempts and topic data from memory', () => {
  const { actions, state, V } = harness();
  state.quizDraft = toQuizDraft(QUIZ); state.attempts = [{ id: 'r1' }]; V.ui.quizData = { c1: {} };
  actions.reset();
  assert.deepEqual([state.quizDraft, state.attempts, V.ui.quizData], [null, [], {}]);
});
