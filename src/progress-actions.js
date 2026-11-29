// Connected mode, F3 progress (Phase 10E): lesson status, the study timer, study-session logs and
// the server-calculated dashboard numbers. app.js keeps its demo handlers and calls these when
// VITE_API_URL is set.
//
// Timer accuracy: elapsed time is never counted by ticks. The timer stores `elapsed` (seconds
// banked before the last resume) and `startedAt` (when it was last resumed); the time shown is
// elapsed + (now − startedAt). The 1-second interval only redraws the number, so a throttled or
// late interval can't make it drift, and nothing is sent to the server while it runs.

import { KINDS } from './api/errors.js';
import { newSubmissionKey } from './api/progress.js';
import { clearMetrics, setMetrics, staleAll, metricsFor } from './server-metrics.js';

const store = () => globalThis.sessionStorage;
const timerKey = userId => `learnpath:timer:${userId}`;
const pendingKey = userId => `learnpath:unsaved-session:${userId}`;

export function timerSeconds(t, now = Date.now()) {
  if (!t) return 0;
  return Math.max(0, (t.elapsed || 0) + (t.running ? (now - t.startedAt) / 1000 : 0));
}

export function createProgressActions(deps) {
  const { state, V, progress, auth, toast, render, route, confirmDialog, localDate, refreshCourse } = deps;
  let saving = false;
  const tickets = new Map();                // per scope: the newest metrics load wins (stale guard)
  const user = () => auth.session.user;

  // ---------- timer persistence (this tab only, per account) ----------

  function saveTimer() {
    const u = user(); if (!u) return;
    try {
      if (state.timer) store()?.setItem(timerKey(u.id), JSON.stringify(state.timer));
      else store()?.removeItem(timerKey(u.id));
    } catch { /* storage blocked: the timer still works for this page */ }
  }
  // When the page goes away (refresh, close, navigate off the site), freeze the timer as paused,
  // so time while the page is closed isn't counted. It comes back paused after a refresh.
  function freeze() {
    if (state.timer?.running) { state.timer = { ...state.timer, elapsed: timerSeconds(state.timer), running: false }; }
    saveTimer();
  }
  function restore() {
    const u = user(); if (!u) return;
    try {
      const t = JSON.parse(store()?.getItem(timerKey(u.id)) || 'null');
      if (t && typeof t.elapsed === 'number') {
        const ran = t.running && t.checkpointAt ? Math.max(0, (t.checkpointAt - t.startedAt) / 1000) : 0;
        state.timer = { ...t, elapsed: t.elapsed + ran, running: false, checkpointAt: undefined };
      }
      const p = JSON.parse(store()?.getItem(pendingKey(u.id)) || 'null');
      if (p?.key) V.ui.unsavedSession = p;
    } catch { /* unreadable: start clean */ }
  }

  // ---------- server metrics (authoritative numbers for the views) ----------

  async function loadMetrics(courseId = null) {
    const scope = courseId || 'all';
    const ticket = (tickets.get(scope) || 0) + 1;
    tickets.set(scope, ticket);
    setMetrics(courseId, { status: metricsFor(courseId)?.summary ? 'refreshing' : 'loading' });
    try {
      const [summary, activity, sessions] = await Promise.all([
        progress.summary(courseId), progress.activity(courseId, 7), progress.sessions(courseId)]);
      if (tickets.get(scope) !== ticket) return;          // a newer load for this scope is on its way
      setMetrics(courseId, { status: 'ready', summary, activity, sessions, stale: false, error: null });
    } catch (error) {
      if (error.kind === KINDS.ABORTED) return;
      setMetrics(courseId, { status: 'error', error: error.userMessage });
    }
    render();
  }
  // After any change: everything cached is stale; reload what's on screen (and 'all' for the
  // top bar's streak). Other scopes reload when they're opened.
  function changed() {
    staleAll();
    const scope = currentScope();
    loadMetrics(null);
    if (scope) loadMetrics(scope);
  }
  function currentScope() {
    const { parts } = route();
    return parts[0] === 'progress' && V.ui.progressCourse && V.ui.progressCourse !== 'all' ? V.ui.progressCourse : null;
  }
  function onRoute() {
    const scope = currentScope();
    for (const id of new Set([null, scope])) {
      const m = metricsFor(id);
      if (!m || m.stale || m.status === 'error') loadMetrics(id);
    }
  }

  // ---------- study sessions ----------

  // Save one session. `pending` = {key, body}: the same key for every retry of this session.
  async function saveSession(pending, { quiet = false } = {}) {
    if (saving) { toast('Your study time is already being saved.'); return false; }
    saving = true;
    V.ui.unsavedSession = pending;
    try { store()?.setItem(pendingKey(user().id), JSON.stringify(pending)); } catch { /* memory only */ }
    try {
      await progress.logSession({ ...pending.body, key: pending.key });
      V.ui.unsavedSession = null;
      try { store()?.removeItem(pendingKey(user().id)); } catch { /* nothing to remove */ }
      if (!quiet) toast(`${fmtMinutes(pending.body.minutes)} of focused study saved.`);
      changed();
      return true;
    } catch (error) {
      if (error.kind === KINDS.ABORTED) return false;
      if (error.kind === KINDS.VALIDATION) {             // e.g. a date that's now in the future
        V.ui.unsavedSession = null;
        try { store()?.removeItem(pendingKey(user().id)); } catch { /* ignore */ }
        toast(error.userMessage, true);
        return false;
      }
      // Timeout / network / server error: it may or may not have been saved. Keep it; "Try
      // again" resends the same key, so it can never be counted twice.
      toast('Your study time isn’t saved yet. Use “Try again” when you’re back online.', true);
      return false;
    } finally { saving = false; render(); }
  }

  async function stopTimer({ redraw = true } = {}) {
    const t = state.timer;
    if (!t) return true;
    const minutes = timerSeconds(t) / 60;
    state.timer = null; saveTimer();
    if (minutes < 1) { toast('Session under 1 minute discarded.'); if (redraw) render(); return true; }
    const pending = { key: newSubmissionKey(), body: { date: localDate(), minutes: Math.round(minutes * 100) / 100,
      source: 'timer', lessonId: t.lessonId, courseId: t.courseId } };
    return saveSession(pending);
  }

  async function startTimer(c, l) {
    const begin = async () => {
      state.timer = { courseId: c.id, lessonId: l.id, elapsed: 0, running: true, startedAt: Date.now() };
      saveTimer(); render(); toast('Focus timer started.');
      if (l.status === 'not-started') {                   // opening a lesson's timer = in progress
        try { await progress.setLessonStatus(l.id, 'in-progress'); await refreshCourse(c.id); changed(); }
        catch (error) { if (error.kind !== KINDS.ABORTED) toast(error.userMessage, true); }
      }
    };
    if (state.timer && state.timer.lessonId !== l.id) {
      confirmDialog('A focus session is already open.', 'Stop and save the current session before starting a new one?',
        async () => { if (await stopTimer({ redraw: false }) !== false) await begin(); }, 'Save & start this lesson');
    } else if (state.timer) {
      state.timer = { ...state.timer, startedAt: Date.now(), running: true }; saveTimer(); render(); toast('Timer resumed.');
    } else await begin();
  }

  function fmtMinutes(m) { const n = Math.round(m); return n >= 60 ? `${Math.floor(n / 60)}h${n % 60 ? ` ${n % 60}m` : ''}` : `${n} min`; }

  // ---------- buttons ----------

  const busy = new Set();
  async function once(id, el, work) {
    if (busy.has(id)) return;
    busy.add(id);
    if (el) { el.disabled = true; el.setAttribute('aria-busy', 'true'); }
    try { await work(); } finally { busy.delete(id); if (el?.isConnected) { el.disabled = false; el.removeAttribute('aria-busy'); } }
  }

  const actions = {
    'timer-start': (el, { c, l }) => l && startTimer(c, l),
    'timer-pause': () => { if (!state.timer) return; state.timer = { ...state.timer, elapsed: timerSeconds(state.timer), running: false }; saveTimer(); render(); toast('Focus timer paused.'); },
    'timer-resume': () => { if (!state.timer) return; state.timer = { ...state.timer, running: true, startedAt: Date.now() }; saveTimer(); render(); toast('Timer resumed.'); },
    'timer-stop': () => stopTimer(),
    'study-retry': (el) => V.ui.unsavedSession && once('retry', el, () => saveSession(V.ui.unsavedSession)),
    'study-discard': () => {
      confirmDialog('Discard this study time?', 'This session hasn’t been saved. Discard it?', () => {
        V.ui.unsavedSession = null;
        try { store()?.removeItem(pendingKey(user().id)); } catch { /* ignore */ }
        render(); toast('Unsaved session discarded.');
      }, 'Discard', true);
    },
    'lesson-complete': (el, { c, l }) => l && once(`lesson:${l.id}`, el, async () => {
      if (l.status === 'completed') return;                       // repeated clicks change nothing
      if (state.timer?.lessonId === l.id && await stopTimer({ redraw: false }) === false) return;
      try {
        await progress.setLessonStatus(l.id, 'completed');
        await refreshCourse(c.id); changed(); render();
        toast('Lesson complete. One step further!');
      } catch (error) {
        if (error.kind === KINDS.ABORTED) return;
        toast(error.code === 'prerequisites_incomplete' ? 'Complete or skip the prerequisites first.'
          : error.code === 'lesson_skipped' ? 'Restore this lesson before completing it.' : error.userMessage, true);
      }
    }),
    'lesson-skip': (el, { c, l }) => l && once(`lesson:${l.id}`, el, async () => {
      const restoring = l.status === 'skipped';
      const status = restoring ? (l.previousStatus || 'not-started') : 'skipped';
      try {
        await progress.setLessonStatus(l.id, status);
        await refreshCourse(c.id); changed(); render();
        toast(restoring ? 'Lesson restored to your path.' : 'Lesson skipped. Your progress and plan are updated.');
      } catch (error) { if (error.kind !== KINDS.ABORTED) toast(error.userMessage, true); }
    }),
    'session-delete': (el) => confirmDialog('Remove this study log?', 'If this log was a mistake, delete it to update study totals and active-day calculations.', async () => {
      try { await progress.deleteSession(el.dataset.id); changed(); toast('Study log removed.'); }
      catch (error) { if (error.kind !== KINDS.ABORTED) toast(error.code === 'not_found' ? 'That log was already removed.' : error.userMessage, true); if (error.kind === KINDS.NOT_FOUND) changed(); }
    }, 'Delete log', true),
  };

  // Manual log form (FR-3.2): one key per form, so a resubmit after a failure can't duplicate it.
  async function manualLog(form, values) {
    form.dataset.key ||= newSubmissionKey();
    const pending = { key: form.dataset.key, body: { date: values['session-date'], minutes: Number(values['session-minutes']),
      source: 'manual', courseId: values['session-course'] || null, lessonId: values['session-lesson'] || null } };
    const ok = await saveSession(pending, { quiet: true });
    if (ok) { deps.closeModal(); toast('Study time logged. A little further!'); }
  }

  return {
    actions, manualLog, onRoute, loadMetrics, changed, restore, freeze, stopTimer,
    // Every 30 s while running: note how far the timer got (this tab's storage only, no request),
    // so a timer lost without a clean page exit is restored up to that point, never beyond.
    checkpoint: () => { if (state.timer?.running) { state.timer = { ...state.timer, checkpointAt: Date.now() }; saveTimer(); } },
    hasActiveTimer: () => Boolean(state.timer) && timerSeconds(state.timer) >= 60,
    reset: () => { clearMetrics(); tickets.clear(); V.ui.unsavedSession = null; state.timer = null; busy.clear(); },
  };
}
