// Phase 10C: what the connected course buttons and forms do to the app state — with a fake
// course service and stand-ins for toast/render/dialogs (no browser needed).
import test from 'node:test';
import assert from 'node:assert/strict';
import { createCourseActions } from '../src/course-actions.js';
import { ApiError, KINDS } from '../src/api/errors.js';

const lesson = (id, extra = {}) => ({ id, title: id, locked: false, topicIds: ['T'], prerequisites: [], status: 'not-started', ...extra });
const courseWith = (id, modules) => ({ id, title: id, difficulty: 'Beginner', modules });

function harness(service = {}, { courses = [] } = {}) {
  const state = { courses, settings: { objective: 'Build websites', weeklyHours: 5, knownTopics: '', targetDate: '' }, wizardDraft: null };
  const V = { ui: { goalStep: 1 }, getCourse: id => state.courses.find(c => c.id === id) };
  const log = { toasts: [], renders: 0, navigations: [], dialogs: [], closed: 0, busy: [], fieldErrors: [], hash: 'course/c1' };
  const deps = {
    state, V, auth: { updateProfile: async () => ({ user: {}, settings: {} }) },
    courses: { get: async id => structuredClone(service.detail?.[id] ?? state.courses.find(c => c.id === id)), ...service },
    toast: (message, error = false) => log.toasts.push([message, error]),
    render: () => { log.renders++; },
    navigate: path => { log.navigations.push(path); log.hash = path; },
    confirmDialog: (title, text, action, label) => log.dialogs.push({ title, text, action, label }),
    closeModal: () => { log.closed++; },
    busy: (form, on) => log.busy.push(on),
    showApiError: (form, error, fields) => log.fieldErrors.push([error.code || error.kind, fields]),
    validation: (form, errors) => { log.fieldErrors.push(['client', errors]); return false; },
    applyAccount: () => {},
    route: () => ({ parts: log.hash.split('/') }),
    e: text => String(text),
  };
  return { actions: createCourseActions(deps), state, V, log };
}
const button = () => ({ disabled: false, isConnected: true, setAttribute() {}, removeAttribute() {}, dataset: {} });

test('Locking a module goes to the server, then the course is re-read from it', async () => {
  const before = courseWith('c1', [{ id: 'm1', locked: false, lessons: [lesson('l1')] }]);
  const after = courseWith('c1', [{ id: 'm1', locked: true, lessons: [lesson('l1')] }]);
  const sent = [];
  const { actions, state, log } = harness({ updateModule: async (id, body) => { sent.push([id, body]); }, detail: { c1: after } }, { courses: [before] });
  await actions.actions['module-lock'](button(), { c: before, m: before.modules[0] });
  assert.deepEqual(sent, [['m1', { locked: true }]]);
  assert.equal(state.courses[0].modules[0].locked, true);           // from the server's answer
  assert.equal(state.courses[0].goal.objective, 'Build websites');  // goal comes from the profile
  assert.deepEqual(log.toasts.at(-1), ['Module protected from regeneration.', false]);
});

test('A failed change leaves the state untouched and shows the server’s message', async () => {
  const course = courseWith('c1', [{ id: 'm1', locked: false, lessons: [lesson('l1')] }]);
  const { actions, state, log } = harness({ updateModule: async () => { throw new ApiError({ kind: KINDS.FORBIDDEN, status: 403, message: 'This shared course is read-only for you' }); } }, { courses: [course] });
  const snapshot = structuredClone(state.courses);
  await actions.actions['module-lock'](button(), { c: course, m: course.modules[0] });
  assert.deepEqual(state.courses, snapshot);
  assert.deepEqual(log.toasts.at(-1), ['This shared course is read-only for you', true]);
});

test('A double click sends one request: the button is disabled until the server answers', async () => {
  let release, calls = 0;
  const course = courseWith('c1', [{ id: 'm1', locked: false, lessons: [lesson('l1')] }]);
  const { actions } = harness({ updateModule: () => { calls++; return new Promise(r => { release = r; }); } }, { courses: [course] });
  const el = button();
  const first = actions.actions['module-lock'](el, { c: course, m: course.modules[0] });
  assert.equal(el.disabled, true);
  // app.js ignores clicks on disabled buttons (`if(target&&!target.disabled)`), so a second
  // click never reaches the action while the first is in flight.
  release();
  await first;
  assert.equal(calls, 1);
  assert.equal(el.disabled, false);
});

test('A move that breaks prerequisites asks first, then resends with remove_broken_prerequisites', async () => {
  const course = courseWith('c1', [{ id: 'm1', lessons: [lesson('a'), lesson('b', { prerequisites: ['a'] })] }]);
  const sent = [];
  const { actions, log } = harness({ updateLesson: async (id, body) => {
    sent.push(body);
    if (!body.remove_broken_prerequisites) throw new ApiError({ kind: KINDS.CONFLICT, status: 409, code: 'prerequisite_order', message: 'x' });
  } }, { courses: [course] });
  await actions.actions['lesson-up'](button(), { c: course, l: course.modules[0].lessons[1] });
  assert.equal(log.dialogs.at(-1).title, 'A prerequisite comes later.');
  await log.dialogs.at(-1).action();                               // "Keep order & remove links"
  assert.deepEqual(sent, [{ position: 0, remove_broken_prerequisites: false }, { position: 0, remove_broken_prerequisites: true }]);
  assert.deepEqual(log.toasts.at(-1), ['Lesson order saved.', false]);
});

test('Regenerating a locked item is refused before any request', async () => {
  let calls = 0;
  const course = courseWith('c1', [{ id: 'm1', locked: true, lessons: [lesson('l1')] }]);
  const { actions, log } = harness({ regenerateModule: async () => { calls++; } }, { courses: [course] });
  await actions.actions['module-regenerate'](button(), { c: course, m: course.modules[0] });
  assert.equal(calls, 0);
  assert.deepEqual(log.toasts.at(-1), ['Unlock this item before regenerating it.', true]);
});

test('Whole-path regeneration needs confirmation and says whether AI or the fallback was used', async () => {
  const course = courseWith('c1', [{ id: 'm1', lessons: [lesson('l1')] }]);
  const results = [{ source: 'ai', fallback_reason: null, template: 'ai' }, { source: 'rule', fallback_reason: 'schema_mismatch', template: 'javascript' }];
  const { actions, log } = harness({ generatePath: async (id, options) => { assert.equal(options.confirm, true); return { ...results.shift(), course }; } }, { courses: [course] });
  for (const expected of ['designed by AI', 'AI was unavailable, so a rule-based path was used instead']) {
    await actions.actions['path-regenerate'](button(), { c: course });
    assert.equal(log.dialogs.at(-1).title, 'A fresh look at your path?');
    await log.dialogs.at(-1).action();
    assert.match(log.toasts.at(-1)[0], new RegExp(expected));
  }
});

test('Deleting a course asks first; only the server’s OK removes it from the screen', async () => {
  const course = courseWith('c1', []);
  const removed = [];
  const { actions, state, log } = harness({ remove: async id => { removed.push(id); } }, { courses: [course, courseWith('c2', [])] });
  const el = button(); el.dataset.id = 'c1';
  await actions.actions['course-delete'](el);
  assert.equal(state.courses.length, 2);                           // nothing yet: waiting for "Delete"
  await log.dialogs.at(-1).action();
  assert.deepEqual(removed, ['c1']);
  assert.deepEqual(state.courses.map(c => c.id), ['c2']);
  assert.deepEqual(log.navigations.at(-1), 'courses');
});

test('Deleting a shared course with members says they lose their own progress in it', async () => {
  const { actions, V, log } = harness({}, { courses: [courseWith('c1', []), courseWith('c2', [])] });
  V.ui.sharing = { c1: { status: 'ready', data: { isShared: true, memberCount: 3 } },
                   c2: { status: 'ready', data: { isShared: true, memberCount: 1 } } };
  const del = async id => { const el = button(); el.dataset.id = id; await actions.actions['course-delete'](el); return log.dialogs.at(-1).text; };
  assert.match(await del('c1'), /The 3 learners who joined it lose their progress, notes and quiz results in it too\./);
  assert.match(await del('c2'), /The 1 learner who joined it loses their progress, notes and quiz results in it too\./);
  V.ui.sharing = {};
  assert.doesNotMatch(await del('c1'), /learner/);            // not shared / no members: no extra line
});

test('Creating a course with a playlist link starts the import and watches it until done', async () => {
  const created = courseWith('c9', []);
  const imported = courseWith('c9', [{ id: 'm1', lessons: [lesson('l1')] }]);
  const updates = [];
  const { actions, state, V, log } = harness({
    create: async () => created,
    importLinks: async (id, links, confirm) => { assert.deepEqual([id, links, confirm], ['c9', ['https://www.youtube.com/playlist?list=PL1'], false]); return { task_id: 't1' }; },
    pollTask: async (id, { onUpdate }) => { for (const s of ['running', 'succeeded']) { updates.push(s); onUpdate({ state: s, result: { imported: 1 } }); } return { state: 'succeeded' }; },
    detail: { c9: imported },
  });
  await actions.forms['course-form']({}, { title: 'T', subject: 'S', description: 'D', difficulty: 'Beginner', video: 'https://www.youtube.com/playlist?list=PL1' }, null);
  await new Promise(r => setTimeout(r, 0));
  assert.deepEqual(log.navigations, ['import/c9']);
  assert.deepEqual(updates, ['running', 'succeeded']);
  assert.equal(V.ui.importTask.state, 'succeeded');
  assert.equal(V.ui.importTask.kind, 'playlist');
  assert.equal(state.courses[0].modules.length, 1);                 // re-read after success
  assert.deepEqual(log.toasts.at(-1), ['Your videos are imported.', false]);
});

test('A duplicate import is refused locally while one runs, and a 409 joins the running task', async () => {
  const course = courseWith('c1', []);
  let starts = 0;
  const { actions, V, log } = harness({
    importLinks: async () => { starts++; throw new ApiError({ kind: KINDS.CONFLICT, status: 409, code: 'import_in_progress', message: 'x', details: { task_id: 't-running' } }); },
    pollTask: () => new Promise(() => {}),
  }, { courses: [course] });
  log.hash = 'import/c1';
  await actions.forms['import-form']({}, { playlist: 'https://www.youtube.com/playlist?list=PL1' }, course);
  assert.equal(V.ui.importTask.taskId, 't-running');               // watching the existing task
  await actions.forms['import-form']({}, { playlist: 'https://www.youtube.com/playlist?list=PL1' }, course);
  assert.equal(starts, 1);
  assert.deepEqual(log.toasts.at(-1), ['An import is already running for this course.', false]);
});

test('Leaving the import screen stops polling; coming back resumes it; logout stops it', async () => {
  const course = courseWith('c1', []);
  const signals = [];
  const { actions, V, log } = harness({ importLinks: async () => ({ task_id: 't1' }),
    pollTask: (id, { signal }) => { signals.push(signal); return new Promise(() => {}); } }, { courses: [course] });
  log.hash = 'import/c1';
  await actions.forms['import-form']({}, { playlist: 'https://youtu.be/abcdefghijk' }, course);
  assert.equal(signals.length, 1);
  log.hash = 'dashboard'; actions.onRoute();
  assert.equal(signals[0].aborted, true);                           // view closed → stopped
  log.hash = 'import/c1'; actions.onRoute();
  assert.equal(signals.length, 2);                                  // back → resumed
  actions.stopPolling();                                            // what logout calls
  assert.equal(signals[1].aborted, true);
  assert.equal(V.ui.importTask.taskId, 't1');
});

test('A Vimeo link in the import form explains where Vimeo videos go', async () => {
  const course = courseWith('c1', []);
  const { actions, log } = harness({ importLinks: async () => { throw new ApiError({ kind: KINDS.VALIDATION, status: 422, message: 'x',
    details: [{ loc: ['body', 'videos', 0, 'title'], msg: 'Give Vimeo videos a title', type: 'title_required' }] }); } }, { courses: [course] });
  await actions.forms['import-form']({}, { playlist: 'https://vimeo.com/76979871' }, course);
  assert.deepEqual(log.fieldErrors.at(-1), ['client', { playlist: 'Vimeo videos need a title: add them as lessons from the course page.' }]);
});

test('The lesson dialog stays open on validation errors and closes only after the server agrees', async () => {
  const course = courseWith('c1', [{ id: 'm1', lessons: [lesson('l1')] }]);
  const answers = [new ApiError({ kind: KINDS.VALIDATION, status: 422, message: 'x', details: [{ loc: ['body', 'video_url'], msg: 'Must be an http(s) URL', type: 'value_error' }] }), null];
  const { actions, log } = harness({ addLesson: async () => { const next = answers.shift(); if (next) throw next; } }, { courses: [course] });
  const values = { 'lesson-title': 'New', 'lesson-video': 'javascript:x', videoMinutes: '', objectives: '', topics: 'T', prerequisite: '', moduleId: 'm1' };
  await actions.forms.lesson({}, values, course, null);
  assert.equal(log.closed, 0);
  assert.equal(log.fieldErrors.at(-1)[1].video_url, 'lesson-video');
  await actions.forms.lesson({}, { ...values, 'lesson-video': '' }, course, null);
  assert.equal(log.closed, 1);
  assert.deepEqual(log.toasts.at(-1), ['Lesson saved and locked.', false]);
});

// ---------- after a page refresh: reconnect to the course's latest import ----------

const withImport = (latest) => ({ ...courseWith('c1', []), latestImport: latest });

test('After a refresh, an import still running is found again and polled to the end', async () => {
  const running = { taskId: 't-live', kind: 'playlist', state: 'running', error: null, code: null, links: ['https://www.youtube.com/playlist?list=PL1'] };
  const updates = [];
  const { actions, V, log } = harness({
    get: async () => withImport(running),
    pollTask: async (id, { onUpdate }) => { updates.push(id); onUpdate({ state: 'succeeded', result: { imported: 2 } }); return { state: 'succeeded' }; },
  }, { courses: [courseWith('c1', [])] });
  V.ui.importTask = null;                                        // a fresh page: nothing in memory
  log.hash = 'import/c1';
  await actions.onRoute();
  await new Promise(r => setTimeout(r, 0));
  assert.deepEqual(updates, ['t-live']);                         // the same task, same polling
  assert.equal(V.ui.importTask.state, 'succeeded');
  assert.equal(V.ui.importTask.restored, true);
  assert.deepEqual(log.toasts.at(-1), ['Your videos are imported.', false]);
});

test('After a refresh, a finished import shows its result once, without announcing it again', async () => {
  const done = { taskId: 't-old', kind: 'videos', state: 'failed', error: 'Interrupted', code: null, links: ['https://youtu.be/abcdefghijk'] };
  const { actions, V, log } = harness({
    get: async () => withImport(done),
    pollTask: async (id, { onUpdate }) => { onUpdate({ state: 'failed', error: 'Interrupted', result: {} }); return { state: 'failed' }; },
  }, { courses: [courseWith('c1', [])] });
  log.hash = 'import/c1';
  await actions.onRoute();
  await new Promise(r => setTimeout(r, 0));
  assert.deepEqual([V.ui.importTask.state, V.ui.importTask.error], ['failed', 'Interrupted']);
  assert.deepEqual(log.toasts, []);                              // quiet: no "didn’t finish" toast
  assert.deepEqual(V.ui.importTask.links, ['https://youtu.be/abcdefghijk']);   // Try again can resend
});

test('No earlier import, or leaving before the course reloads: nothing is resumed', async () => {
  let polls = 0;
  const none = harness({ get: async () => withImport(null), pollTask: async () => { polls++; } }, { courses: [courseWith('c1', [])] });
  none.log.hash = 'import/c1';
  await none.actions.onRoute();
  assert.equal(none.V.ui.importTask, undefined);
  const moved = harness({ get: async () => { moved.log.hash = 'dashboard'; return withImport({ taskId: 't', kind: 'playlist', state: 'running', links: [] }); },
    pollTask: async () => { polls++; } }, { courses: [courseWith('c1', [])] });
  moved.log.hash = 'import/c1';
  await moved.actions.onRoute();
  assert.equal(moved.V.ui.importTask, undefined);
  assert.equal(polls, 0);
});

test('A recovered running import blocks a duplicate submit from the refreshed page', async () => {
  let starts = 0;
  const running = { taskId: 't-live', kind: 'playlist', state: 'running', error: null, code: null, links: [] };
  const { actions, log } = harness({ get: async () => withImport(running), pollTask: () => new Promise(() => {}),
    importLinks: async () => { starts++; return { task_id: 'dup' }; } }, { courses: [courseWith('c1', [])] });
  log.hash = 'import/c1';
  await actions.onRoute();
  await actions.forms['import-form']({}, { playlist: 'https://www.youtube.com/playlist?list=PL1' }, withImport(running));
  assert.equal(starts, 0);
  assert.deepEqual(log.toasts.at(-1), ['An import is already running for this course.', false]);
  actions.stopPolling();
});
