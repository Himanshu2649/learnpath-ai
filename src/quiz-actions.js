// Connected mode, F4 quizzes (Phase 10F): starting practice, taking a quiz, submitting it and
// showing the server's results, topic labels and recommendations. app.js keeps the demo
// handlers and calls these when VITE_API_URL is set.
//
// Nothing here scores anything: the server scores every attempt (FR-4.2) and labels every topic
// (FR-4.3/4.4). The browser only keeps your selected answers until you submit.

import { KINDS } from './api/errors.js';
import { toQuizDraft } from './api/quizzes.js';

const store = () => globalThis.sessionStorage;
const draftKey = userId => `learnpath:quiz-draft:${userId}`;

export function createQuizActions(deps) {
  const { state, V, quizzes, auth, toast, render, navigate, confirmDialog, route, onChange = () => {} } = deps;
  let starting = false, submitting = false;
  const tickets = new Map();               // newest load per course wins (stale-response guard)
  const user = () => auth.session.user;
  const data = courseId => ((V.ui.quizData ||= {})[courseId] ||= {});

  // ---------- the open quiz, kept for this tab so a refresh doesn't lose your answers ----------

  function saveDraft() {
    const d = state.quizDraft, u = user();
    if (!u) return;
    try {
      if (d) store()?.setItem(draftKey(u.id), JSON.stringify({ quizId: d.quizId, answers: d.answers, submissionKey: d.submissionKey, fallbackReason: d.fallbackReason }));
      else store()?.removeItem(draftKey(u.id));
    } catch { /* storage blocked: the quiz still works on this page */ }
  }
  async function restore() {
    const u = user(); if (!u) return;
    let saved = null;
    try { saved = JSON.parse(store()?.getItem(draftKey(u.id)) || 'null'); } catch { saved = null; }
    if (!saved?.quizId) return;
    try {
      const quiz = await quizzes.getQuiz(saved.quizId);
      state.quizDraft = toQuizDraft(quiz, { answers: saved.answers, submissionKey: saved.submissionKey, fallbackReason: saved.fallbackReason });
    } catch (error) {
      if (error.kind === KINDS.NOT_FOUND) { state.quizDraft = null; saveDraft(); }   // quiz gone
    }
  }

  // ---------- server data for the quiz hub, results and recommendations ----------

  async function load(courseId) {
    if (!courseId) return;
    const ticket = (tickets.get(courseId) || 0) + 1;
    tickets.set(courseId, ticket);
    const entry = data(courseId);
    entry.status = entry.performance ? 'refreshing' : 'loading';
    try {
      const [performance, recommendations] = await Promise.all([quizzes.performance(courseId), quizzes.recommendations(courseId)]);
      if (tickets.get(courseId) !== ticket) return;
      Object.assign(entry, { status: 'ready', performance, recommendations: recommendations.recommendations, stale: false, error: null });
    } catch (error) {
      if (error.kind === KINDS.ABORTED || tickets.get(courseId) !== ticket) return;
      Object.assign(entry, { status: 'error', error: error.userMessage });
    }
    render();
  }

  function onRoute() {
    const { parts, params } = route();
    if (parts[0] === 'quizzes') {
      const c = V.getCourse(params.get('course') || V.ui.quizCourse) || state.courses[0];
      if (c) { const d = data(c.id); if (!d.status || d.stale || d.status === 'error') load(c.id); }
    }
    if (parts[0] === 'results' && parts[1]) {
      const attempt = state.attempts.find(a => a.id === parts[1]);
      if (!attempt) loadAttempt(parts[1]);
      else { const d = data(attempt.courseId); if (!d.status || d.stale) load(attempt.courseId); }
    }
  }

  async function loadAttempt(id) {
    V.ui.attemptStatus = { id, status: 'loading' };
    render();
    try {
      const attempt = await quizzes.attempt(id);
      remember(attempt);
      V.ui.attemptStatus = { id, status: 'ready' };
      load(attempt.courseId);
    } catch (error) {
      if (error.kind === KINDS.ABORTED) return;
      V.ui.attemptStatus = { id, status: 'error', error: error.kind === KINDS.NOT_FOUND ? 'This attempt isn’t available.' : error.userMessage };
    }
    render();
  }

  function remember(attempt) {
    state.attempts = [attempt, ...state.attempts.filter(a => a.id !== attempt.id)];
  }

  // ---------- starting practice ----------

  async function start(el, c, scope = {}) {
    if (starting) { toast('Your practice is already being prepared.'); return; }
    const begin = async () => {
      starting = true;
      if (el) { el.disabled = true; el.setAttribute('aria-busy', 'true'); }
      try {
        const { draft, source, fallbackReason } = scope.lessonId ? await quizzes.lessonQuiz(scope.lessonId)
          : await quizzes.practice(c.id, { topicId: scope.topicId, moduleId: scope.moduleId });
        state.quizDraft = draft; saveDraft();
        navigate('quiz');
        toast(source === 'ai' ? 'Your questions are ready, written by AI from your lesson material.'
          : fallbackReason && fallbackReason !== 'ai_not_configured' ? 'AI wasn’t available, so questions were chosen from your course’s question bank.'
            : 'Your questions are ready, chosen from your course’s question bank.');
      } catch (error) {
        if (error.kind === KINDS.ABORTED) return;
        toast(error.code === 'no_questions' ? 'There aren’t any questions for this yet. Try the mixed course practice.' : error.userMessage, true);
      } finally {
        starting = false;
        if (el?.isConnected) { el.disabled = false; el.removeAttribute('aria-busy'); }
      }
    };
    if (state.quizDraft) confirmDialog('Start a fresh practice?', 'This replaces your unfinished quiz. Your submitted attempts are kept.', begin, 'Start fresh practice');
    else await begin();
  }

  // ---------- submitting ----------

  async function submit(allowUnanswered = false) {
    const draft = state.quizDraft;
    if (!draft || submitting) return;
    const open = draft.questions.filter(q => draft.answers[q.id] === undefined);
    if (open.length && !allowUnanswered) {                   // FR-4.9: flag before submitting
      draft.flagUnanswered = true; render();
      confirmDialog('A few answers are still open.', `${open.length} ${open.length === 1 ? 'question is' : 'questions are'} unanswered. Submit anyway? Unanswered questions count as incorrect.`,
        () => submit(true), 'Submit anyway');
      return;
    }
    submitting = true; V.ui.submitting = true; render();
    try {
      const attempt = await quizzes.submit(draft, { allowUnanswered });
      finish(attempt, 'Practice scored and saved.');
    } catch (error) {
      if (error.kind === KINDS.ABORTED) return;
      if (error.code === 'already_submitted' && error.details?.attempt_id) {
        // A retry of an attempt the server already saved (e.g. after a timeout): show it.
        try { finish(await quizzes.attempt(error.details.attempt_id), 'This practice was already submitted. Here are your results.'); }
        catch (again) { if (again.kind !== KINDS.ABORTED) toast(again.userMessage, true); }
        return;
      }
      if (error.code === 'unanswered_questions') {           // the server found open ones too
        draft.flagUnanswered = true;
        confirmDialog('A few answers are still open.', 'Some questions are unanswered. Submit anyway? Unanswered questions count as incorrect.',
          () => submit(true), 'Submit anyway');
        return;
      }
      // Network / timeout / server error: your answers stay; submitting again reuses the same
      // key, so the server can't record it twice.
      toast(error.kind === KINDS.VALIDATION ? error.userMessage
        : 'Your answers aren’t submitted yet. They’re still here: submit again when you’re back online.', true);
    } finally { submitting = false; V.ui.submitting = false; render(); }
  }

  function finish(attempt, message) {
    remember(attempt);
    state.quizDraft = null; saveDraft();
    const entry = data(attempt.courseId);
    entry.stale = true;
    if (entry.performance) entry.performance = { ...entry.performance, topics: attempt.topicPerformance };
    onChange();                                             // F3: today is now active
    navigate(`results/${attempt.id}`);
    load(attempt.courseId);
    toast(message);
  }

  // ---------- the score trend selector on the results page ----------

  async function trendScope(el) {
    const target = document.querySelector('#result-trend');
    if (!target) return;
    const courseId = target.dataset.course, quizId = target.dataset.quiz;
    const trendOf = list => deps.renderTrend(list.map(a => ({ id: a.id, score: a.score, completedAt: a.completed_at })));
    if (el.value === 'course') { target.innerHTML = trendOf(data(courseId).performance?.score_trend || []); return; }
    try {
      const history = await quizzes.history(quizId);
      if (document.querySelector('#result-trend') === target) target.innerHTML = trendOf([...history.attempts].reverse());
    } catch (error) { if (error.kind !== KINDS.ABORTED) toast(error.userMessage, true); }
  }

  const actions = {
    'quiz-start': (el, { c }) => c && start(el, c, { lessonId: el.dataset.lesson, moduleId: el.dataset.module }),
    'quiz-topic': (el, { c }) => c && (el.dataset.topicId ? start(el, c, { topicId: el.dataset.topicId })
      : toast('This topic’s practice isn’t available yet. Refresh the page and try again.', true)),
  };

  return {
    actions, submit, onRoute, load, restore, saveDraft, trendScope,
    reset: () => { tickets.clear(); V.ui.quizData = {}; V.ui.attemptStatus = null; V.ui.submitting = false; state.quizDraft = null; state.attempts = []; },
  };
}
