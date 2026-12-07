// Connected mode, F1 (Phase 10C): what each existing course / path button and form does when
// the data lives in FastAPI. app.js keeps its demo handlers unchanged and calls these instead
// when VITE_API_URL is set.
//
// Pattern for every change:
//   1. disable the trigger (no double submissions)        2. send it to the server
//   3. on success, re-read the course from the server and replace it in `state.courses`
//   4. render() — the existing views draw the server's data
//   On failure: show the error (inline for forms, toast for buttons). Nothing is changed
//   locally and nothing is written to localStorage.

import { KINDS } from './api/errors.js';
import { lessonMove, toLessonBody } from './api/courses.js';
import { plural } from './plural.js';

const DONE = new Set(['succeeded', 'failed']);

export function createCourseActions(deps) {
  const { state, V, courses, auth, toast, render, navigate, confirmDialog, closeModal, busy,
    showApiError, applyAccount, route, e } = deps;
  let poll = null;                          // { taskId, controller } of the import being watched

  // ---------- workspace ----------

  // The course's goal shown on its pages lives in the learner profile on the server.
  function withGoal(course) {
    const s = state.settings;
    course.goal = s.objective ? { objective: s.objective, level: course.difficulty, weeklyHours: s.weeklyHours,
      knownTopics: s.knownTopics, targetDate: s.targetDate } : null;
    return course;
  }

  // Notes aren't part of a course from the server; they're loaded per lesson (notes-actions.js)
  // onto the lesson object. A re-read course keeps the notes already loaded for lessons it still has,
  // so saved notes don't disappear from the page after e.g. completing a lesson.
  function keepNotes(previous, course) {
    if (!previous) return course;
    const loaded = new Map(previous.modules.flatMap(m => m.lessons).filter(l => l.notes).map(l => [l.id, l.notes]));
    for (const lesson of course.modules.flatMap(m => m.lessons)) if (!lesson.notes && loaded.has(lesson.id)) lesson.notes = loaded.get(lesson.id);   // the mapper sends notes: null
    return course;
  }

  async function loadWorkspace() {
    const before = new Map(state.courses.map(c => [c.id, c]));
    state.courses = (await courses.loadAll()).map(c => withGoal(keepNotes(before.get(c.id), c)));
  }

  function replaceCourse(course) {
    const index = state.courses.findIndex(c => c.id === course.id);
    if (index >= 0) state.courses[index] = withGoal(keepNotes(state.courses[index], course)); else state.courses.push(withGoal(course));
  }

  async function refresh(courseId) {
    try { replaceCourse(await courses.get(courseId)); }
    catch (error) {
      if (error.kind === KINDS.NOT_FOUND) state.courses = state.courses.filter(c => c.id !== courseId);
      else throw error;
    }
  }

  // Buttons: show the problem; if the course vanished (deleted in another tab), reload.
  async function failed(error, courseId) {
    if (error.kind === KINDS.ABORTED) return;
    toast(error.userMessage, true);
    if (courseId && (error.kind === KINDS.NOT_FOUND || error.kind === KINDS.CONFLICT)) {
      await refresh(courseId).catch(() => {});
      render();
    }
  }

  // Run a button's server work once at a time: the button is disabled until it finishes.
  async function once(el, work) {
    if (el) { el.disabled = true; el.setAttribute('aria-busy', 'true'); }
    try { await work(); } finally { if (el?.isConnected) { el.disabled = false; el.removeAttribute('aria-busy'); } }
  }

  // A move that breaks prerequisite order: the server answers 409 prerequisite_order; ask the
  // same question as the demo, and resend with remove_broken_prerequisites if confirmed.
  async function structural(courseId, send, message) {
    try {
      await send(false);
    } catch (error) {
      if (error.code !== 'prerequisite_order') throw error;
      confirmDialog('A prerequisite comes later.', 'This order places a lesson before one of its prerequisites. Keep this order and remove the affected prerequisite links, or cancel to keep the original order.', async () => {
        try { await send(true); await refresh(courseId); render(); toast(message); } catch (again) { await failed(again, courseId); }
      }, 'Keep order & remove links');
      return;
    }
    await refresh(courseId);
    render();
    toast(message);
  }

  function pathMessage(result) {
    if (result.source === 'ai') return 'Your learning path is ready, designed by AI. Locked edits were kept.';
    if (result.fallback_reason === 'ai_not_configured' || !result.fallback_reason) {
      return result.template === 'playlist' ? 'Your path was rebuilt from your videos. Locked edits were kept.'
        : 'Your learning path is ready (rule-based template). Locked edits were kept.';
    }
    return 'AI was unavailable, so a rule-based path was used instead. Locked edits were kept.';
  }

  // ---------- imports and polling ----------

  function stopPolling() { poll?.controller.abort(); poll = null; }

  // `quiet`: a task that had already finished when the page was opened (after a refresh) shows
  // its result without announcing it again.
  function watch(task, { quiet = false } = {}) {
    stopPolling();
    const controller = new AbortController();
    poll = { taskId: task.taskId, controller };
    courses.pollTask(task.taskId, {
      signal: controller.signal,
      onUpdate: update => {
        // Only the task this view started, for the account that started it.
        if (V.ui.importTask?.taskId !== task.taskId) return;
        V.ui.importTask = { ...V.ui.importTask, state: update.state, result: update.result,
          error: update.error, code: update.result?.error_code };
        if (DONE.has(update.state)) {
          (update.state === 'succeeded' ? refresh(task.courseId) : Promise.resolve())
            .catch(() => {}).finally(() => { if (V.ui.importTask?.taskId === task.taskId) render(); });
          if (!quiet) toast(update.state === 'succeeded' ? 'Your videos are imported.' : 'The import didn’t finish.', update.state !== 'succeeded');
        } else render();
      },
    }).catch(error => {
      if (error.kind !== KINDS.ABORTED && V.ui.importTask?.taskId === task.taskId) toast(error.userMessage, true);
    }).finally(() => { if (poll?.taskId === task.taskId) poll = null; });
  }

  async function startImport(course, links, { confirmed = false } = {}) {
    const kind = links.length === 1 && /[?&]list=/.test(links[0]) ? 'playlist' : 'videos';
    V.ui.importTask = { courseId: course.id, state: 'starting', kind, links };
    render();
    try {
      const started = await courses.importLinks(course.id, links, confirmed || course.modules.length > 0);
      V.ui.importTask = { ...V.ui.importTask, taskId: started.task_id, state: 'queued' };
      render();
      watch(V.ui.importTask);
    } catch (error) {
      if (error.code === 'import_in_progress' && error.details?.task_id) {
        V.ui.importTask = { ...V.ui.importTask, taskId: error.details.task_id, state: 'queued' };   // watch that one
        render();
        watch(V.ui.importTask);
        return;
      }
      V.ui.importTask = null;
      render();
      throw error;
    }
  }

  // The import screen polls only while it's open (and resumes when you come back). After a page
  // refresh there's no task in memory: the course's latest import (from the server) is found
  // again and the same polling continues.
  async function onRoute() {
    const { parts } = route();
    const onImport = parts[0] === 'import' && parts[1];
    if (!onImport) { stopPolling(); return; }
    const courseId = parts[1];
    let task = V.ui.importTask?.courseId === courseId ? V.ui.importTask : null;
    if (!task) {
      stopPolling();
      try { await refresh(courseId); } catch { return; }          // the latest record, not a cached one
      const latest = V.getCourse(courseId)?.latestImport;
      if (!latest || route().parts[1] !== courseId) return;       // nothing to resume, or the user moved on
      task = V.ui.importTask = { courseId, taskId: latest.taskId, kind: latest.kind, links: latest.links,
        state: latest.state, error: latest.error, code: latest.code, restored: true };
      render();
      watch(task, { quiet: DONE.has(latest.state) });              // finished: fetch its result once
      return;
    }
    if (task.taskId && !DONE.has(task.state) && poll?.taskId !== task.taskId) watch(task);
  }

  function linkErrors(error) {
    const first = error.fieldErrors && Object.values(error.fieldErrors)[0];
    if (error.kind !== KINDS.VALIDATION) return null;
    if (Array.isArray(error.details) && error.details.some(d => d.type === 'title_required')) {
      return 'Vimeo videos need a title: add them as lessons from the course page.';
    }
    return first || error.userMessage;
  }

  // ---------- buttons ----------

  const actions = {
    'course-delete': (el) => {
      const course = V.getCourse(el.dataset.id);
      if (!course) return;
      // A shared course's members lose their own progress and notes in it too (cascade): say so.
      const members = V.ui.sharing?.[course.id]?.data?.memberCount || 0;
      const membersNote = members ? ` ${members === 1 ? 'The 1 learner who joined it loses' : `The ${members} learners who joined it lose`} their progress, notes and quiz results in it too.` : '';
      confirmDialog('Close this chapter?', `Delete <strong>${e(course.title)}</strong> and its lessons, notes, quizzes and planned tasks? Your study-time history is kept.${membersNote} This cannot be undone.`, async () => {
        try {
          await courses.remove(course.id);
          state.courses = state.courses.filter(c => c.id !== course.id);
          if (V.ui.importTask?.courseId === course.id) { stopPolling(); V.ui.importTask = null; }
          navigate('courses');
          toast('Course deleted.');
        } catch (error) { await failed(error, course.id); }
      }, 'Delete course', true);
    },
    'module-lock': (el, { c, m }) => m && once(el, async () => {
      try { await courses.updateModule(m.id, { locked: !m.locked }); await refresh(c.id); render(); toast(m.locked ? 'Module unlocked.' : 'Module protected from regeneration.'); }
      catch (error) { await failed(error, c.id); }
    }),
    'lesson-lock': (el, { c, l }) => l && once(el, async () => {
      try { await courses.updateLesson(l.id, { locked: !l.locked }); await refresh(c.id); render(); toast(l.locked ? 'Lesson unlocked.' : 'Lesson protected from regeneration.'); }
      catch (error) { await failed(error, c.id); }
    }),
    'module-up': (el, ctx) => moveModule(el, ctx, -1),
    'module-down': (el, ctx) => moveModule(el, ctx, 1),
    'lesson-up': (el, ctx) => moveLesson(el, ctx, 'up'),
    'lesson-down': (el, ctx) => moveLesson(el, ctx, 'down'),
    'module-delete': (el, { c, m }) => m && confirmDialog('Remove this module?', `This removes <strong>${e(m.title)}</strong> and its ${plural(m.lessons.length,'lesson')}. Prerequisite links to removed lessons will also be cleared.`, async () => {
      try { await courses.removeModule(m.id); await refresh(c.id); render(); toast('Module removed.'); } catch (error) { await failed(error, c.id); }
    }, 'Remove module', true),
    'lesson-delete': (el, { c, l }) => l && confirmDialog('Remove this lesson?', `Remove <strong>${e(l.title)}</strong> from your path? Links to this prerequisite will be cleared.`, async () => {
      try { await courses.removeLesson(l.id); await refresh(c.id); render(); toast('Lesson removed.'); } catch (error) { await failed(error, c.id); }
    }, 'Remove lesson', true),
    'skip-reject': (el, { c, l }) => l && once(el, async () => {   // FR-1.5 "keep this lesson"
      try { await courses.updateLesson(l.id, { suggested_skip: false }); await refresh(c.id); render(); toast('Lesson kept in your learning path.'); }
      catch (error) { await failed(error, c.id); }
    }),
    'path-save': () => toast('Your learning path is saved to your account.'),
    'path-regenerate': (el, { c }) => c && confirmDialog('A fresh look at your path?', 'Regenerate your learning path? Locked edits and completion matched by video URL are preserved. Unlocked structure and edits may change.', () => once(el, async () => {
      toast('Building your learning path…');
      try { const result = await courses.generatePath(c.id, { confirm: true }); replaceCourse(result.course); render(); toast(pathMessage(result)); }
      catch (error) { await failed(error, c.id); }
    }), 'Regenerate path'),
    'module-regenerate': (el, ctx) => regenerate(el, ctx, 'module'),
    'lesson-regenerate': (el, ctx) => regenerate(el, ctx, 'lesson'),
    'import-retry': (el) => {
      const task = V.ui.importTask;
      const course = task && V.getCourse(task.courseId);
      if (!course) return;
      once(el, () => startImport(course, task.links || [], { confirmed: true }).catch(error => failed(error, course.id)));
    },
  };

  async function moveModule(el, { c, m }, step) {
    if (!m) return;
    const index = c.modules.indexOf(m), target = index + step;
    if (target < 0 || target >= c.modules.length) { toast('This module is already at the edge of the path.'); return; }
    await once(el, () => structural(c.id, remove => courses.updateModule(m.id, { position: target, remove_broken_prerequisites: remove }), 'Module order saved.')
      .catch(error => failed(error, c.id)));
  }

  async function moveLesson(el, { c, l }, direction) {
    if (!l) return;
    const move = lessonMove(c, l.id, direction);
    if (!move) { toast('This lesson is already at the edge of the path.'); return; }
    await once(el, () => structural(c.id, remove => courses.updateLesson(l.id, { ...move, remove_broken_prerequisites: remove }), 'Lesson order saved.')
      .catch(error => failed(error, c.id)));
  }

  async function regenerate(el, { c, l, m }, kind) {
    const item = kind === 'lesson' ? l : m;
    if (!c || !item) return;
    if (item.locked) { toast('Unlock this item before regenerating it.', true); return; }
    await once(el, async () => {
      try {
        await (kind === 'lesson' ? courses.regenerateLesson(item.id) : courses.regenerateModule(item.id));
        await refresh(c.id); render(); toast('Content refreshed. Locked edits preserved.');
      } catch (error) { await failed(error, c.id); }
    });
  }

  // ---------- forms ----------

  const forms = {
    // Create or edit a course. A video/playlist link starts an import right after creating.
    async 'course-form'(form, values, existing) {
      busy(form, true, existing ? 'Saving…' : 'Creating…');
      try {
        const saved = existing ? await courses.update(existing.id, values) : await courses.create(values);
        replaceCourse(saved);
        const link = String(values.video || '').trim();
        if (!existing && link) {
          navigate(`import/${saved.id}`);
          await startImport(saved, [link]).catch(error => toast(linkErrors(error) || error.userMessage, true));
          return;
        }
        navigate(`course/${saved.id}`);
        toast(existing && saved.planNeedsRecalculation ? 'Course saved. Your study plan needs recalculating: open the planner to update it.' : 'Course saved successfully.');
      } catch (error) { busy(form, false); showApiError(form, error, { title: 'title', subject: 'subject', description: 'description', level: 'difficulty' }); }
    },

    async 'import-form'(form, values, course) {
      if (V.ui.importTask?.courseId === course.id && !DONE.has(V.ui.importTask.state)) { toast('An import is already running for this course.'); return; }
      const start = async () => {
        busy(form, true, 'Starting…');
        try { await startImport(course, [values.playlist], { confirmed: true }); }
        catch (error) {
          busy(form, false);
          const message = linkErrors(error);
          if (message) { deps.validation(form, { playlist: message }); return; }
          showApiError(form, error);
        }
      };
      if (course.modules.length) {
        confirmDialog('Rebuild this path from your videos?', 'Your videos will replace the unlocked lessons. Locked lessons and completion matched by video URL are kept.', start, 'Import videos');
      } else await start();
    },

    // Goal wizard, last step: save the goal to the profile, the level to the course, then build
    // the path (AI when available) or import the learner's video links.
    async goal(form, draft, course, confirmFirst) {
      const run = async () => {
        busy(form, true, 'Building your path…');
        try {
          applyAccount(await auth.updateProfile({ objective: draft.objective, level: draft.level, knownTopics: draft.knownTopics,
            weeklyHours: Number(draft.weeklyHours), targetDate: draft.targetDate || '' }));
          if (String(draft.level).toLowerCase() !== String(course.difficulty).toLowerCase()) replaceCourse(await courses.update(course.id, { difficulty: draft.level }));
          state.wizardDraft = null; V.ui.goalStep = 1;
          const links = draft['path-source'] === 'links' ? (draft.resources || []) : [];
          if (links.length) {
            navigate(`import/${course.id}`);
            await startImport(V.getCourse(course.id), links, { confirmed: true });
            return;
          }
          toast('Building your learning path…');
          const known = String(draft.knownTopics || '').split(',').map(x => x.trim()).filter(Boolean);
          const result = await courses.generatePath(course.id, { confirm: true, level: draft.level, knownTopics: known });
          replaceCourse(result.course);
          navigate(`path/${course.id}`);
          toast(pathMessage(result));
        } catch (error) {
          busy(form, false);
          if (error.kind === KINDS.VALIDATION && /target_date/.test(JSON.stringify(error.details || ''))) { deps.validation(form, { targetDate: 'Choose today or a future date.' }); return; }
          const message = linkErrors(error);
          if (message && draft.resources?.length) { toast(message, true); return; }
          showApiError(form, error);
        }
      };
      if (confirmFirst) confirmDialog('Reshape this learning path?', 'Your goal will reshape the path. Locked edits and completion matched by video URL are preserved.', run, 'Build updated path');
      else await run();
    },

    // Module dialog (add / rename). Hand-made and renamed modules are locked by the server.
    async module(form, title, course, module) {
      busy(form, true, 'Saving…');
      try {
        if (module) await courses.updateModule(module.id, { title }); else await courses.addModule(course.id, title);
        closeModal(); await refresh(course.id); render(); toast('Module saved.');
      } catch (error) { busy(form, false); showApiError(form, error, { title: 'module-title' }); }
    },

    // Lesson dialog (add / edit). The server recalculates the duration and locks edited lessons.
    async lesson(form, values, course, lesson) {
      const body = toLessonBody(values);
      busy(form, true, 'Saving…');
      const send = async remove => {
        if (lesson) {
          const changes = { ...body };
          const current = course.modules.find(x => x.lessons.some(y => y.id === lesson.id));
          if (values.moduleId && values.moduleId !== current?.id) changes.module_id = values.moduleId;
          await courses.updateLesson(lesson.id, { ...changes, remove_broken_prerequisites: remove });
        } else {
          await courses.addLesson(course.id, { ...body, module_id: values.moduleId });
        }
      };
      try {
        await send(false);                        // the dialog stays open until the server agrees
        closeModal(); await refresh(course.id); render(); toast('Lesson saved and locked.');
      } catch (error) {
        if (error.code === 'prerequisite_order') {
          closeModal();
          confirmDialog('A prerequisite comes later.', 'This order places a lesson before one of its prerequisites. Keep this order and remove the affected prerequisite links, or cancel to keep the original order.', async () => {
            try { await send(true); await refresh(course.id); render(); toast('Lesson saved and locked.'); } catch (again) { await failed(again, course.id); }
          }, 'Keep order & remove links');
          return;
        }
        busy(form, false);
        showApiError(form, error, { title: 'lesson-title', video_url: 'lesson-video', video_minutes: 'videoMinutes', topics: 'topics', objectives: 'objectives', prerequisite_ids: 'prerequisite', module_id: 'moduleId' });
      }
    },
  };

  return { actions, forms, loadWorkspace, refresh, stopPolling, onRoute, names: Object.keys(actions) };
}
