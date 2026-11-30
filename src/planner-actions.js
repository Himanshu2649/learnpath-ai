// Connected mode, F5 study planner (Phase 10G): building, recalculating and following study plans
// that live on the server. app.js keeps the demo handlers and calls these when VITE_API_URL is set.
//
// Nothing here schedules anything. The server distributes lessons, shares daily capacity in
// combined plans, decides health / feasibility, marks missed tasks and reschedules them. The
// browser sends your settings and shows the plan it gets back.

import { KINDS } from './api/errors.js';

const REASONS = {
  durations_changed: 'lesson times changed (for example your level)',
  new_lessons: 'new lessons were added',
  lessons_finished: 'some planned lessons are already done or skipped',
  new_courses: 'you have a new course that isn’t in this plan yet',
};
export const reasonText = reasons => reasons.map(r => REASONS[r] || r).join('; ');

export function createPlannerActions(deps) {
  const { state, V, planner, toast, render, confirmDialog, busy, showApiError, refreshCourse = async () => {}, onChange = () => {} } = deps;
  let ticket = 0;
  const pending = new Set();               // one request per action at a time (no double clicks)
  const ui = () => (V.ui.planner ||= { status: null, plans: [], excluded: [] });

  // ---------- reading: the server's plans, kept together so every view sees the same thing ----------

  function publish() {
    const u = ui();
    state.plan = u.plans.flatMap(p => p.tasks);     // dashboard "On your horizon" + task cards
  }

  async function load() {
    const mine = ++ticket, u = ui();
    u.status = u.status === 'ready' ? 'refreshing' : 'loading';
    if (u.status === 'loading') render();
    try {
      const summaries = await planner.list();
      const plans = await Promise.all(summaries.map(s => planner.get(s.id)));
      if (mine !== ticket) return;                   // a newer load or a change won
      Object.assign(u, { status: 'ready', plans, error: null });
      publish();
    } catch (error) {
      if (error.kind === KINDS.ABORTED || mine !== ticket) return;
      Object.assign(u, { status: 'error', error: error.userMessage });
    }
    render();
  }

  // A response that carries a whole plan replaces that plan (and any plans it absorbed).
  function apply(plan) {
    ticket++;                                         // an older load in flight must not undo this
    const u = ui();
    u.plans = [plan, ...u.plans.filter(p => p.id !== plan.id && !plan.movedPlanIds.includes(p.id))];
    u.status = 'ready';
    publish();
  }

  const planFor = selection => ui().plans.find(p => (selection === 'all' ? p.combined : p.courseIds.includes(selection))) || null;
  const planOfTask = taskId => ui().plans.find(p => p.tasks.some(t => t.id === taskId)) || null;

  function onRoute(parts) {
    if (['planner', 'dashboard'].includes(parts[0])) load();   // always re-read: the server may have re-planned
  }

  async function once(key, el, work) {
    if (pending.has(key)) { toast('Still working on your plan…'); return; }
    pending.add(key);
    if (el) { el.disabled = true; el.setAttribute?.('aria-busy', 'true'); }
    try { await work(); }
    finally {
      pending.delete(key);
      if (el?.isConnected) { el.disabled = false; el.removeAttribute?.('aria-busy'); }
    }
  }

  const failed = error => { if (error.kind !== KINDS.ABORTED) toast(error.userMessage, true); };

  // ---------- building and recalculating ----------

  // settings: {startDate, deadline, availability}; selection: 'all' or a course id;
  // courseIds: for 'all', the ticked courses (null = every course).
  async function save(form, { selection, settings, courseIds = null, moveExisting = false }) {
    await once('save', null, async () => {
      if (form) busy(form, true, 'Planning…');
      try {
        const plan = selection === 'all' ? await planner.saveCombined(settings, { courseIds, moveExisting })
          : await planner.saveCourse(selection, settings);
        apply(plan);
        ui().excluded = plan.excludedCourseIds;
        ui().lastSave = { selection, settings, courseIds };
        if (form) busy(form, false);
        render();
        toast(plan.movedPlanIds.length ? `Your plan is ready. ${plan.movedPlanIds.length === 1 ? 'One course plan was moved in with its' : `${plan.movedPlanIds.length} course plans were moved in with their`} completed work.`
          : plan.health === 'at-risk' ? 'Your plan is ready, but it runs past your deadline. See the options below.' : 'Your study plan is ready.');
      } catch (error) {
        if (form) busy(form, false);
        if (error.kind === KINDS.ABORTED) return;
        if (error.code === 'course_in_other_plan') return otherPlan(error, { form, selection, settings, courseIds });
        if (error.code === 'conflict') { toast('Your plans changed at the same moment. They’ve been reloaded: please try again.', true); load(); return; }
        if (form) showApiError(form, error); else failed(error);
      }
    });
  }

  function otherPlan(error, request) {
    const n = error.details?.courses?.length || 1;
    if (request.selection === 'all') {
      confirmDialog('Move course plans into this one?',
        `${n === 1 ? 'One of these courses has' : `${n} of these courses have`} its own study plan. Move ${n === 1 ? 'it' : 'them'} into this combined plan? Completed tasks move with ${n === 1 ? 'it' : 'them'}; lesson progress and history are kept.`,
        () => save(request.form, { ...request, moveExisting: true }), 'Move into combined plan');
      return;
    }
    toast('This course is part of your all-courses plan. Recalculate that plan without it, or remove that plan, to give it its own.', true);
  }

  const settingsOf = plan => ({ startDate: plan.startDate, deadline: plan.deadline, availability: plan.availability });

  function recalculate(el, selection) {
    const plan = planFor(selection);
    if (!plan) { toast('Build a plan first: set your study time, start date and deadline.'); return; }
    return once('recalculate', el, async () => {
      try {
        const next = plan.combined ? await planner.saveCombined(settingsOf(plan), { courseIds: plan.mode === 'selected' ? plan.courseIds : null })
          : await planner.saveCourse(plan.courseId, settingsOf(plan));
        apply(next); ui().excluded = next.excludedCourseIds; render();
        toast('Future tasks recalculated. Completed work is kept.');
      } catch (error) {
        if (error.code === 'course_in_other_plan' || error.code === 'conflict') { load(); }
        failed(error);
      }
    });
  }

  function moveExisting(el) {
    const last = ui().lastSave, plan = planFor('all');
    if (!plan) return;
    const request = last?.selection === 'all' ? last : { selection: 'all', settings: settingsOf(plan), courseIds: null };
    confirmDialog('Bring every course into one plan?',
      'Courses with their own plan move into your combined plan. Their completed tasks move with them; lesson progress and history are kept.',
      () => save(null, { ...request, moveExisting: true }), 'Move into combined plan');
  }

  // ---------- following the plan ----------

  function task(el, status) {
    const id = el.dataset.id, plan = planOfTask(id), t = plan?.tasks.find(x => x.id === id);
    if (!t) return;
    return once(`task:${id}`, el, async () => {
      try {
        apply(await planner.setTask(id, status));
        if (t.courseId && !t.revisionTopicId) await refreshCourse(t.courseId).catch(() => {});   // the lesson changed too
        onChange();                                   // dashboard numbers / streak
        render();
        toast(t.revisionTopicId ? (status === 'done' ? 'Revision complete. A little clearer!' : 'Revision task skipped.')
          : status === 'done' ? 'Lesson and study task completed.' : 'Known lesson skipped. Plan and progress updated.');
      } catch (error) {
        if (error.kind === KINDS.NOT_FOUND) { toast('That task is no longer in your plan. Your plan has been reloaded.', true); load(); return; }
        failed(error);
      }
    });
  }

  function reschedule(el, selection) {
    const plan = planFor(selection);
    if (!plan) return;
    return once('reschedule', el, async () => {
      try {
        const next = await planner.rescheduleMissed(plan.id);
        apply(next); render();
        toast(next.rescheduled ? `${next.rescheduled} missed ${next.rescheduled === 1 ? 'task' : 'tasks'} rescheduled. A fresh start!` : 'Nothing to reschedule: no missed tasks.');
      } catch (error) { failed(error); }
    });
  }

  function addRevision(el) {
    const { plan: planId, topicId } = el.dataset;
    if (!planId || !topicId) { toast('Build a study plan for this course first.', true); return; }
    return once(`revision:${topicId}`, el, async () => {
      try { apply(await planner.addRevision(planId, topicId)); render(); toast('Revision added to your study plan.'); }
      catch (error) {
        if (error.code === 'revision_exists') { toast('This revision is already in your plan.'); return; }
        if (error.kind === KINDS.NOT_FOUND) { toast('That study plan no longer exists. Build a new one in the planner.', true); load(); return; }
        failed(error);
      }
    });
  }

  function remove(el, selection) {
    const plan = planFor(selection);
    if (!plan) return;
    confirmDialog('Remove this study plan?',
      `${plan.combined ? 'Your combined plan' : 'This course’s plan'} and its tasks will be removed. Lesson progress, study time, quiz results and history are kept, and you can build a new plan any time.`,
      () => once('remove', el, async () => {
        try {
          await planner.remove(plan.id);
          ticket++;
          ui().plans = ui().plans.filter(p => p.id !== plan.id); ui().excluded = [];
          publish(); render(); toast('Study plan removed. Your progress is kept.');
        } catch (error) {
          if (error.kind === KINDS.NOT_FOUND) { load(); return; }
          failed(error);
        }
      }), 'Remove plan', true);
  }

  const selection = () => V.ui.plannerSelection || 'all';
  const actions = {
    'planner-recalculate': el => recalculate(el, selection()),
    'planner-reschedule': el => reschedule(el, selection()),
    'planner-delete': el => remove(el, selection()),
    'planner-move': el => moveExisting(el),
    'planner-retry': () => load(),
    'task-complete': el => task(el, 'done'),
    'task-skip': el => task(el, 'skipped'),
    'revision-add': el => addRevision(el),
  };

  return {
    actions, load, save, onRoute, planFor,
    reset: () => { ticket++; pending.clear(); V.ui.planner = { status: null, plans: [], excluded: [] }; state.plan = []; },
  };
}
