// F4 quizzes against FastAPI (Phase 10F):
//   POST /api/lessons/{id}/generate-quiz          lesson quiz: AI from your notes/transcript, else bank
//   POST /api/courses/{id}/adaptive-quiz          mixed practice (always selected), or module/topic
//                                                 practice (AI-written when possible, else selected)
//   GET  /api/quizzes/{id}                        questions WITHOUT answers or explanations
//   POST /api/quizzes/{id}/attempts               scored on the server; submission_key = no duplicates
//   GET  /api/quiz-attempts/{id}                  one of your attempts, full review (after a refresh)
//   GET  /api/quizzes/{id}/attempts               your history of one quiz (+ trend)
//   GET  /api/courses/{id}/topic-performance      Weak / Needs review / Strong (FR-4.3/4.4) + trend
//   GET  /api/courses/{id}/recommendations        revision lessons + practice for each Weak topic
// All account-guarded: cancelled on logout, late answers dropped (Phase 10B session epochs).

import { LONG_TIMEOUT_MS } from './client.js';
import { newSubmissionKey } from './progress.js';

// QuizOut → the draft the existing quiz view renders. `submissionKey` is made once, when the
// quiz opens, and reused for every retry of this attempt (FR-4.9).
export function toQuizDraft(quiz, { fallbackReason = null, answers = {}, submissionKey = newSubmissionKey() } = {}) {
  return {
    id: quiz.id, quizId: quiz.id, courseId: quiz.course_id, title: quiz.title, scope: quiz.scope,
    difficulty: quiz.difficulty, source: quiz.source, fallbackReason,
    questions: quiz.questions.map(q => ({ id: q.id, prompt: q.prompt, options: [...q.options], type: q.type,
      topic: q.topic || 'General', topicId: q.topic_id })),
    answers: { ...answers }, submissionKey,
  };
}

// The view's answers ({questionId: optionIndex}) → the API's (indexes as JSON numbers).
export function toAnswerBody(answers) {
  return Object.fromEntries(Object.entries(answers || {})
    .filter(([, v]) => v !== undefined && v !== null && v !== '')
    .map(([id, v]) => [id, Number(v)]));
}

const index = text => (text === null || text === undefined || text === '' ? null : (/^\d+$/.test(String(text)) ? Number(text) : String(text)));

// AttemptResult → the attempt the existing results view renders.
export function toFrontendAttempt(r) {
  return {
    id: r.id, quizId: r.quiz_id, title: r.quiz_title, courseId: r.course_id,
    score: r.score, correct: r.correct, total: r.total, difficulty: r.difficulty, completedAt: r.completed_at,
    review: r.review.map(q => ({ id: q.question_id, prompt: q.prompt, type: q.type, options: [...(q.options || [])],
      selected: index(q.selected), answer: index(q.correct_answer), isCorrect: q.is_correct,
      explanation: q.explanation || '', topic: q.topic || 'General' })),
    unanswered: r.review.filter(q => q.selected === null || q.selected === undefined).length,
    // Per-topic counts in the shape the demo's attempts have (D.topicPerformance reads it, e.g. the
    // Overview companion); without it the Overview couldn't open after a quiz.
    topics: Object.fromEntries((r.topic_results || []).map(t => [t.topic, { correct: t.correct, total: t.total, answered: t.answered }])),
    topicPerformance: r.topic_performance,
  };
}

export function createQuizService(auth) {
  const { client } = auth;
  const call = run => auth.forCurrentAccount(run);
  const long = { timeout: LONG_TIMEOUT_MS };
  const generated = quiz => ({ draft: toQuizDraft(quiz, { fallbackReason: quiz.fallback_reason }), source: quiz.source, fallbackReason: quiz.fallback_reason });
  return {
    lessonQuiz: (lessonId, count = 5) => call(signal => client.post(`/api/lessons/${lessonId}/generate-quiz`, { count }, { ...long, signal })).then(generated),
    practice: (courseId, { topicId, moduleId, count } = {}) => {
      const body = {};
      if (topicId) body.topic_id = topicId;
      if (moduleId) body.module_id = moduleId;
      if (count) body.count = count;
      return call(signal => client.post(`/api/courses/${courseId}/adaptive-quiz`, body, { ...long, signal })).then(generated);
    },
    getQuiz: id => call(signal => client.get(`/api/quizzes/${id}`, { signal })),
    submit: (draft, { allowUnanswered = false } = {}) => call(signal => client.post(`/api/quizzes/${draft.quizId}/attempts`, {
      submission_key: draft.submissionKey, answers: toAnswerBody(draft.answers), allow_unanswered: allowUnanswered,
    }, { signal })).then(toFrontendAttempt),
    attempt: id => call(signal => client.get(`/api/quiz-attempts/${id}`, { signal })).then(toFrontendAttempt),
    history: quizId => call(signal => client.get(`/api/quizzes/${quizId}/attempts`, { signal })),
    performance: courseId => call(signal => client.get(`/api/courses/${courseId}/topic-performance`, { signal })),
    recommendations: courseId => call(signal => client.get(`/api/courses/${courseId}/recommendations`, { signal })),
  };
}
