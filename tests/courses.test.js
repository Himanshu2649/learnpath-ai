// Phase 10C: the F1 course service — moves, lesson bodies, imports and task polling (no server).
import test from 'node:test';
import assert from 'node:assert/strict';
import { createSessionStore } from '../src/api/session.js';
import { createAuthService } from '../src/api/auth.js';
import { createCourseService, isPlaylistLink, lessonMove, toLessonBody } from '../src/api/courses.js';
import { KINDS } from '../src/api/errors.js';

const BASE = 'http://localhost:8000';
const json = (status, body) => new Response(body === undefined ? null : JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
const USER = { id: 'u1', name: 'Asha', email: 'a@example.com', role: 'learner', timezone: 'UTC' };

function memoryStorage() {
  const data = new Map();
  return { getItem: k => data.get(k) ?? null, setItem: (k, v) => data.set(k, v), removeItem: k => data.delete(k) };
}

function setup(routes) {
  const calls = [];
  const fetchImpl = async (url, init) => {
    const key = `${init.method} ${new URL(url).pathname}`;
    calls.push({ key, body: init.body ? JSON.parse(init.body) : undefined, signal: init.signal, query: new URL(url).search });
    const handler = routes[key] || routes[key.replace(/[0-9a-f-]{8,}/g, ':id')];
    if (!handler) throw new Error(`unexpected ${key}`);
    return handler(init, calls);
  };
  const session = createSessionStore({ storage: memoryStorage() });
  session.begin({ access_token: 'h.p.s', expires_in: 3600, user: USER });
  const auth = createAuthService({ baseUrl: BASE, session, fetchImpl });
  const slept = [];
  const courses = createCourseService(auth, { sleep: async ms => { slept.push(ms); } });
  return { courses, calls, auth, session, slept };
}

const course = (id, modules) => ({ id, title: 'C', subject: '', description: '', level: 'beginner', prerequisites: [],
  is_shared: false, color: 'sage', access: 'owner', module_count: modules.length, lesson_count: 0, completion_percent: 0,
  status: 'not-started', created_at: '2026-11-30T00:00:00Z', updated_at: 'x', plan_id: null, plan_needs_recalculation: false,
  modules: modules.map((m, i) => ({ id: m.id, title: m.id, position: i, locked: false, total_minutes: 0,
    lessons: m.lessons.map((l, j) => ({ id: l, course_id: id, module_id: m.id, title: l, video_url: null, video_minutes: 10,
      duration_minutes: 15, duration_unknown: false, has_practice: false, objectives: [], description: '', topics: ['T'],
      prerequisite_ids: [], position: j, path_position: 0, locked: false, sample: false, status: 'not-started',
      suggested_skip: false, completed_at: null })) })) });

test('Playlist links are told apart from single videos', () => {
  assert.equal(isPlaylistLink('https://www.youtube.com/playlist?list=PL123'), true);
  assert.equal(isPlaylistLink('https://www.youtube.com/watch?v=abcdefghijk&list=PL123'), true);
  assert.equal(isPlaylistLink('https://youtu.be/abcdefghijk'), false);
  assert.equal(isPlaylistLink('https://vimeo.com/76979871'), false);
  assert.equal(isPlaylistLink('not a url'), false);
});

test('Up/down moves follow the demo: swap inside a module, hop to the neighbouring module', () => {
  const c = { modules: [{ id: 'm1', lessons: [{ id: 'a' }, { id: 'b' }] }, { id: 'm2', lessons: [{ id: 'c' }, { id: 'd' }] }] };
  assert.deepEqual(lessonMove(c, 'a', 'down'), { position: 1 });
  assert.deepEqual(lessonMove(c, 'b', 'up'), { position: 0 });
  assert.deepEqual(lessonMove(c, 'b', 'down'), { module_id: 'm2', position: 0 });   // start of next
  assert.deepEqual(lessonMove(c, 'c', 'up'), { module_id: 'm1', position: 2 });     // end of previous
  assert.equal(lessonMove(c, 'a', 'up'), null);
  assert.equal(lessonMove(c, 'd', 'down'), null);
});

test('The lesson dialog becomes the API body (Vimeo links and unknown lengths included)', () => {
  assert.deepEqual(toLessonBody({ 'lesson-title': ' Intro ', 'lesson-video': 'https://vimeo.com/76979871', videoMinutes: '12',
    objectives: 'One\n\n Two ', topics: 'Loops, Arrays,', prerequisite: 'l0' }),
  { title: 'Intro', video_url: 'https://vimeo.com/76979871', video_minutes: 12, objectives: ['One', 'Two'],
    topics: ['Loops', 'Arrays'], prerequisite_ids: ['l0'] });
  const unknown = toLessonBody({ 'lesson-title': 'X', 'lesson-video': '', videoMinutes: '', objectives: '', topics: 'T', prerequisite: '' });
  assert.deepEqual([unknown.video_url, unknown.video_minutes, unknown.prerequisite_ids], [null, null, []]);
});

test('Loading the workspace reads the list, then every course with its structure, oldest first', async () => {
  const { courses, calls } = setup({
    'GET /api/courses': () => json(200, [{ id: 'c2', created_at: '2026-11-30T10:00:00Z' }, { id: 'c1', created_at: '2026-11-29T10:00:00Z' }]),
    'GET /api/courses/c1': () => json(200, course('c1', [{ id: 'm1', lessons: ['l1'] }])),
    'GET /api/courses/c2': () => json(200, course('c2', [])),
  });
  const all = await courses.loadAll();
  assert.deepEqual(all.map(c => [c.id, c.modules.length]), [['c1', 1], ['c2', 0]]);
  assert.equal(all[0].modules[0].lessons[0].minutes, 15);
  assert.deepEqual(calls.map(c => c.key), ['GET /api/courses', 'GET /api/courses/c1', 'GET /api/courses/c2']);
});

test('Generating a path sends the learner\'s choices and maps the returned course', async () => {
  const { courses, calls } = setup({ 'POST /api/courses/c1/generate-path': () => json(200, {
    course: course('c1', [{ id: 'm1', lessons: ['l1', 'l2'] }]), template: 'ai', source: 'ai', fallback_reason: null,
    recommended_prerequisites: [], suggested_pace: {}, summary: {}, plan_needs_recalculation: false }) });
  const result = await courses.generatePath('c1', { confirm: true, level: 'Advanced', knownTopics: ['HTML'] });
  assert.deepEqual(calls[0].body, { confirm: true, use_ai: null, level: 'advanced', known_topics: ['HTML'] });
  assert.equal(result.source, 'ai');
  assert.equal(result.course.modules[0].lessons.length, 2);
});

test('One playlist link imports the playlist; other links import as videos', async () => {
  const { courses, calls } = setup({
    'POST /api/courses/c1/import-playlist': () => json(202, { task_id: 't1', playlist_id: 'p', status_url: '/api/tasks/t1' }),
    'POST /api/courses/c1/import-videos': () => json(202, { task_id: 't2', playlist_id: 'p', status_url: '/api/tasks/t2' }),
  });
  await courses.importLinks('c1', ['https://www.youtube.com/playlist?list=PL1'], true);
  await courses.importLinks('c1', ['https://youtu.be/abcdefghijk', ' https://vimeo.com/1 ']);
  assert.deepEqual(calls[0].body, { url: 'https://www.youtube.com/playlist?list=PL1', confirm: true });
  assert.deepEqual(calls[1].body, { videos: [{ url: 'https://youtu.be/abcdefghijk' }, { url: 'https://vimeo.com/1' }], confirm: false });
});

test('Polling backs off 1 s × 1.5 up to 5 s and reports every state until done', async () => {
  const states = ['queued', 'running', 'running', 'running', 'running', 'running', 'succeeded'];
  const { courses, slept } = setup({ 'GET /api/tasks/t1': (init, calls) => json(200, { id: 't1', kind: 'import_playlist',
    state: states[calls.length - 1], result: { imported: 3 }, error: null, created_at: 'x', finished_at: null }) });
  const seen = [];
  const task = await courses.pollTask('t1', { onUpdate: t => seen.push(t.state) });
  assert.equal(task.state, 'succeeded');
  assert.deepEqual(seen, states);
  assert.deepEqual(slept, [1000, 1500, 2250, 3375, 5000, 5000]);
});

test('A failed or interrupted import is returned, not thrown', async () => {
  const { courses } = setup({ 'GET /api/tasks/t1': () => json(200, { id: 't1', kind: 'import_playlist', state: 'failed',
    result: { error_code: 'playlist_unavailable' }, error: 'Interrupted', created_at: 'x', finished_at: 'y' }) });
  const task = await courses.pollTask('t1');
  assert.deepEqual([task.state, task.error, task.result.error_code], ['failed', 'Interrupted', 'playlist_unavailable']);
});

test('Closing the view stops polling; logging out stops it too', async () => {
  let release;
  const routes = { 'GET /api/tasks/t1': init => new Promise((resolve, reject) => {
    release = () => resolve(json(200, { id: 't1', state: 'running' }));
    init.signal.addEventListener('abort', () => reject(new DOMException('x', 'AbortError')));
  }) };
  const first = setup(routes);
  const view = new AbortController();
  const polling = first.courses.pollTask('t1', { signal: view.signal });
  view.abort();                                                     // the user left the page
  await assert.rejects(polling, err => err.kind === KINDS.ABORTED);
  const second = setup(routes);
  const stillPolling = second.courses.pollTask('t1');
  second.auth.logout();                                             // logout during an import
  await assert.rejects(stillPolling, err => err.kind === KINDS.ABORTED);
  release?.();
});

test('A stale task answer for a previous account is dropped', async () => {
  let release;
  const { courses, auth } = setup({ 'GET /api/tasks/t1': () => new Promise(resolve => { release = () => resolve(json(200, { id: 't1', state: 'succeeded' })); }),
    'POST /api/auth/login': () => json(200, { access_token: 'h.p2.s', token_type: 'bearer', expires_in: 3600, user: { ...USER, id: 'u2' } }),
    'GET /api/me/profile': () => json(200, { name: 'Ben', level: 'beginner', known_topics: [], weekly_minutes: 0, availability: {}, daily_goal_minutes: 30, show_practice_tasks: true, timezone: 'UTC', goal: '', target_date: null }) });
  const seen = [];
  const polling = courses.pollTask('t1', { onUpdate: t => seen.push(t) });
  await auth.login({ email: 'b@example.com', password: 'x' });   // another account in this tab
  release();
  await assert.rejects(polling, err => err.kind === KINDS.ABORTED);
  assert.deepEqual(seen, []);                                      // the old answer never landed
});

test('Server errors for course changes arrive as ApiErrors the screens can act on', async () => {
  const { courses } = setup({
    'PATCH /api/modules/m1': () => json(409, { error: { code: 'prerequisite_order', message: 'Order breaks prerequisites', details: [] } }),
    'POST /api/modules/m1/regenerate': () => json(409, { error: { code: 'locked', message: 'Unlock this module first', details: null } }),
    'DELETE /api/courses/c9': () => json(404, { error: { code: 'not_found', message: 'Course not found', details: null } }),
    'POST /api/courses/c1/import-playlist': () => json(409, { error: { code: 'import_in_progress', message: 'An import is already running', details: { task_id: 't7' } } }),
  });
  await assert.rejects(courses.updateModule('m1', { position: 0 }), err => err.code === 'prerequisite_order');
  await assert.rejects(courses.regenerateModule('m1'), err => err.kind === KINDS.CONFLICT && err.code === 'locked');
  await assert.rejects(courses.remove('c9'), err => err.kind === KINDS.NOT_FOUND);
  await assert.rejects(courses.importPlaylist('c1', 'https://www.youtube.com/playlist?list=PL1'),
    err => err.code === 'import_in_progress' && err.details.task_id === 't7');
});
