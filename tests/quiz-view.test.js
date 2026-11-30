// Phase 10F: the quiz hub, quiz page and results in connected mode show the SERVER's labels and
// recommendations, say honestly where questions came from, and render AI text as text.
import test from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const ROOT = fileURLToPath(new URL('..', import.meta.url));
function render(script, connected = true) {
  const env = { ...process.env };
  if (connected) env.VITE_API_URL = 'http://localhost:8000'; else delete env.VITE_API_URL;
  const run = spawnSync(process.execPath, ['--input-type=module', '-e', `
    globalThis.window = globalThis; globalThis.localStorage = { getItem: () => null, setItem() {}, removeItem() {} };
    const V = await import('./src/views.js'); const { state } = await import('./src/store.js');
    V.ui.connected = ${connected};
    state.courses = [{ id: 'c1', title: 'JS', subject: 'Web', description: '', difficulty: 'Beginner', color: 'sage', prerequisites: [], goal: null,
      modules: [{ id: 'm1', title: 'M', locked: false, lessons: [{ id: 'l1', title: 'Meet the DOM', status: 'completed', minutes: 20, videoMinutes: 10, topicIds: ['DOM'], prerequisites: [], objectives: [], notes: null }] }] }];
    ${script}`], { cwd: ROOT, env, encoding: 'utf8' });
  assert.equal(run.status, 0, run.stderr);
  return run.stdout;
}
const DATA = `V.ui.quizData = { c1: { status: 'ready',
  performance: { topics: [
    { topic_id: 't1', topic: 'DOM', correct: 1, total: 4, answered: 4, score: 25.0, status: 'weak', label: 'Weak' },
    { topic_id: 't2', topic: 'Loops', correct: 2, total: 2, answered: 2, score: 100.0, status: 'not-enough-data', label: 'Not enough data' }],
    score_trend: [{ id: 'r1', quiz_id: 'q1', quiz_title: 'JS · Mixed practice', score: 40, correct: 4, total: 10, difficulty: 1, completed_at: '2026-11-29T10:00:00Z' },
                  { id: 'r2', quiz_id: 'q1', quiz_title: 'JS · Mixed practice', score: 60, correct: 6, total: 10, difficulty: 1, completed_at: '2026-11-30T10:00:00Z' }] },
  recommendations: [{ topic_id: 't1', topic: 'DOM', score: 25.0, revision_lessons: [{ lesson_id: 'l1', title: 'Meet the DOM', has_notes: true }, { lesson_id: 'deleted', title: 'Gone', has_notes: false }],
    practice_quiz: {}, add_to_plan: null }] } };`;

test('Quiz hub: server labels (incl. Not enough data), server average, history and recommendations', () => {
  const html = render(`${DATA} console.log(V.quizzesView(new URLSearchParams('course=c1')));`);
  for (const expected of ['>Weak<', '>Not enough data<', '25%', '50<span>%', '2 practice attempts', 'JS · Mixed practice',
    'data-topic-id="t1"', 'Meet the DOM', 'Your recent accuracy is 25%', 'chosen from your course’s question bank']) {
    assert.ok(html.includes(expected), expected);
  }
  assert.ok(!html.includes('Gone'));                              // deleted lessons never linked
  assert.ok(!html.includes('Add revision to plan'));              // only when the server offers it
  assert.ok(!html.includes('No AI generation'));
});

test('Quiz hub before the data arrives: loading text, no invented scores', () => {
  const html = render(`console.log(V.quizzesView(new URLSearchParams('course=c1')));`);
  assert.ok(html.includes('Loading your topic results…') && html.includes('Loading your attempts…'));
});

test('Quiz page: says where questions came from; AI text can’t inject HTML; submitting is disabled', () => {
  const draft = `state.quizDraft = { id: 'q1', quizId: 'q1', courseId: 'c1', title: 'DOM <b>quiz</b>', difficulty: 1, source: 'ai', answers: {},
    questions: [{ id: 'a', prompt: 'Which <img src=x onerror=alert(1)> is it?', options: ['<script>x</script>', 'B'], type: 'mcq', topic: 'DOM' }] };`;
  const ai = render(`${draft} console.log(V.quizView());`);
  assert.ok(ai.includes('Questions written by AI from your lesson material.'));
  assert.ok(!/<img|<script|<b>quiz/i.test(ai) && ai.includes('&lt;img') && ai.includes('&lt;script&gt;'));
  const bank = render(`${draft.replace("source: 'ai'", "source: 'sample'")} V.ui.submitting = true; console.log(V.quizView());`);
  assert.ok(bank.includes('Questions chosen from your course’s question bank.') && bank.includes('Submitting…') && bank.includes('disabled aria-busy'));
});

test('Results: from the server attempt, with unanswered shown; loading after a refresh', () => {
  const attempt = `state.attempts = [{ id: 'r9', quizId: 'q1', title: 'JS · Mixed practice', courseId: 'c1', score: 50, correct: 1, total: 2, unanswered: 1,
    completedAt: '2026-11-30T10:00:00Z', review: [{ prompt: 'P1', options: ['x', 'y'], selected: 1, answer: 1, isCorrect: true, explanation: 'E <i>1</i>', topic: 'DOM' },
      { prompt: 'P2', options: ['x', 'y'], selected: null, answer: 0, isCorrect: false, explanation: 'E2', topic: 'DOM' }] }];`;
  const html = render(`${DATA} ${attempt} console.log(V.resultsView('r9'));`);
  for (const expected of ['50<span>%', '1 of 2 correct', '1 unanswered', 'Not answered', 'Correct answer:', 'E &lt;i&gt;1&lt;/i&gt;']) {
    assert.ok(html.includes(expected), expected);
  }
  const loading = render(`V.ui.attemptStatus = { id: 'r404', status: 'loading' }; console.log(V.resultsView('r404'));`);
  assert.ok(loading.includes('Opening your results…'));
  const missing = render(`V.ui.attemptStatus = { id: 'r404', status: 'error', error: 'This attempt isn’t available.' }; console.log(V.resultsView('r404'));`);
  assert.ok(missing.includes('These results aren’t available.'));
});

test('Demo mode keeps its sample-bank quiz hub', () => {
  const html = render(`state.attempts = []; console.log(V.quizzesView(new URLSearchParams('course=c1')));`, false);
  assert.ok(html.includes('No AI generation') && !html.includes('Loading your topic results'));
});
