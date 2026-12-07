// F1 courses, modules, lessons, learning paths and imports against FastAPI (Phase 10C).
//
// Source of truth: the server. Every change is sent first; the screen changes only after the
// server answered, and then from the server's answer: after a structural change the whole
// course is read again (GET /api/courses/{id}), so the browser never keeps its own diverging
// copy of modules, positions, durations or prerequisites.
//
// All calls go through auth.forCurrentAccount(): they're cancelled on logout and a late answer
// for a previous account is dropped (Phase 10B).

import { ApiError, KINDS } from './errors.js';
import { LONG_TIMEOUT_MS } from './client.js';
import { toBackendLevel, toCourseBody, toFrontendCourse } from './mappers.js';

// "https://www.youtube.com/playlist?list=PL…" (or watch?v=…&list=…) → a playlist import;
// anything else → an individual video. The server validates both properly.
export function isPlaylistLink(url) {
  try { return new URL(String(url).trim()).searchParams.has('list'); } catch { return false; }
}

// The lesson dialog's fields → LessonCreate / LessonUpdate (only what the dialog edits).
export function toLessonBody(v) {
  const minutes = Number(v.videoMinutes);
  return {
    title: String(v['lesson-title'] ?? v.title ?? '').trim(),
    video_url: String(v['lesson-video'] ?? v.video ?? '').trim() || null,
    video_minutes: Number.isFinite(minutes) && minutes > 0 ? minutes : null,
    objectives: String(v.objectives || '').split('\n').map(x => x.trim()).filter(Boolean),
    topics: String(v.topics || '').split(',').map(x => x.trim()).filter(Boolean),
    prerequisite_ids: v.prerequisite ? [v.prerequisite] : [],
  };
}

// Where a lesson goes when moved one step up or down in the flat path order: the same module
// (swap with its neighbour) or the neighbouring module (end of the previous one / start of the
// next one), exactly like the demo's up/down buttons. Returns a PATCH body.
export function lessonMove(course, lessonId, direction) {
  const flat = course.modules.flatMap(m => m.lessons.map((l, index) => ({ l, m, index })));
  const i = flat.findIndex(x => x.l.id === lessonId);
  const j = i + (direction === 'up' ? -1 : 1);
  if (i < 0 || j < 0 || j >= flat.length) return null;
  const here = flat[i], there = flat[j];
  if (here.m.id === there.m.id) return { position: there.index };
  return direction === 'up'
    ? { module_id: there.m.id, position: there.index + 1 }
    : { module_id: there.m.id, position: 0 };
}

const DEFAULT_POLL = { first: 1000, factor: 1.5, max: 5000, giveUpAfter: 10 * 60_000 };

export function toSharing(s) {
  return { isShared: Boolean(s.is_shared), inviteCode: s.invite_code ?? null, memberCount: s.member_count ?? 0 };
}

export function createCourseService(auth, { sleep = ms => new Promise(r => setTimeout(r, ms)) } = {}) {
  const { client } = auth;
  const timeZone = () => auth.session.user?.timezone || 'UTC';
  const call = run => auth.forCurrentAccount(run);
  const mapped = course => toFrontendCourse(course, timeZone());

  const api = {
    // Every course with its structure (the views need modules and lessons): the list, then
    // each course's detail in parallel. Kept in creation order, like the demo's course list
    // (the API lists most recently changed first).
    async loadAll() {
      const list = await call(signal => client.get('/api/courses', { signal }));
      const ordered = [...list].sort((a, b) => String(a.created_at).localeCompare(String(b.created_at)) || String(a.id).localeCompare(String(b.id)));
      return Promise.all(ordered.map(item => api.get(item.id)));
    },
    get: id => call(signal => client.get(`/api/courses/${id}`, { signal })).then(mapped),
    create: values => call(signal => client.post('/api/courses', toCourseBody(values), { signal })).then(mapped),
    update: (id, values) => call(signal => client.patch(`/api/courses/${id}`, toCourseBody(values), { signal })).then(mapped),
    remove: id => call(signal => client.delete(`/api/courses/${id}`, { signal })),

    // Tutor sharing with invite codes (docs/tutor-sharing.md). The owner sees the code and a
    // member count; a learner joins with the code and can leave again.
    sharing: id => call(signal => client.get(`/api/courses/${id}/sharing`, { signal })).then(toSharing),
    setShared: (id, isShared) => call(signal => client.patch(`/api/courses/${id}`, { is_shared: isShared }, { signal })).then(mapped),
    newInviteCode: id => call(signal => client.post(`/api/courses/${id}/sharing/new-code`, {}, { signal })).then(toSharing),
    join: code => call(signal => client.post('/api/courses/join', { code: String(code).trim() }, { signal }))
      .then(r => ({ courseId: r.course_id, title: r.title, alreadyMember: Boolean(r.already_member) })),
    leave: id => call(signal => client.delete(`/api/courses/${id}/membership`, { signal })),

    addModule: (courseId, title) => call(signal => client.post(`/api/courses/${courseId}/modules`, { title }, { signal })),
    updateModule: (id, changes) => call(signal => client.patch(`/api/modules/${id}`, changes, { signal })),
    removeModule: id => call(signal => client.delete(`/api/modules/${id}`, { signal })),
    addLesson: (courseId, body) => call(signal => client.post(`/api/courses/${courseId}/lessons`, body, { signal })),
    updateLesson: (id, changes) => call(signal => client.patch(`/api/lessons/${id}`, changes, { signal })),
    removeLesson: id => call(signal => client.delete(`/api/lessons/${id}`, { signal })),

    // F1 path generation (Groq when configured; rule-based fallback otherwise). AI calls can
    // take a while, hence the long timeout.
    generatePath: (courseId, { confirm = false, level, knownTopics, useAi = null } = {}) => {
      const body = { confirm, use_ai: useAi };
      if (level) body.level = toBackendLevel(level);
      if (knownTopics !== undefined) body.known_topics = knownTopics;
      return call(signal => client.post(`/api/courses/${courseId}/generate-path`, body, { signal, timeout: LONG_TIMEOUT_MS }))
        .then(result => ({ ...result, course: mapped(result.course) }));
    },
    regenerateModule: id => call(signal => client.post(`/api/modules/${id}/regenerate`, {}, { signal, timeout: LONG_TIMEOUT_MS })),
    regenerateLesson: id => call(signal => client.post(`/api/lessons/${id}/regenerate`, {}, { signal, timeout: LONG_TIMEOUT_MS })),

    // Imports run in the background on the server: these return {task_id, status_url}.
    importPlaylist: (courseId, url, confirm = false) =>
      call(signal => client.post(`/api/courses/${courseId}/import-playlist`, { url: String(url).trim(), confirm }, { signal })),
    importVideos: (courseId, videos, confirm = false) =>
      call(signal => client.post(`/api/courses/${courseId}/import-videos`, { videos, confirm }, { signal })),
    importLinks(courseId, links, confirm = false) {
      const list = links.map(x => String(x).trim()).filter(Boolean);
      if (list.length === 1 && isPlaylistLink(list[0])) return api.importPlaylist(courseId, list[0], confirm);
      return api.importVideos(courseId, list.map(url => ({ url })), confirm);
    },

    // Poll GET /api/tasks/{id} until it finishes (docs/frontend-integration-plan.md §5):
    // 1 s, then ×1.5 up to 5 s between checks. `signal` stops it (view closed); logout and
    // account switches stop it too. `onUpdate(task)` sees every state for the progress UI.
    async pollTask(taskId, { signal, onUpdate = () => {}, timing = DEFAULT_POLL } = {}) {
      const started = Date.now();
      let delay = timing.first;
      for (;;) {
        if (signal?.aborted) throw new ApiError({ kind: KINDS.ABORTED });
        const task = await call(sessionSignal => client.get(`/api/tasks/${taskId}`, { signal: anySignal(signal, sessionSignal) }));
        onUpdate(task);
        if (task.state === 'succeeded' || task.state === 'failed') return task;
        if (Date.now() - started > timing.giveUpAfter) throw new ApiError({ kind: KINDS.TIMEOUT });
        await sleep(delay);
        delay = Math.min(delay * timing.factor, timing.max);
      }
    },
  };
  return api;
}

function anySignal(...signals) {
  const live = signals.filter(Boolean);
  if (live.length <= 1) return live[0];
  const controller = new AbortController();
  for (const s of live) {
    if (s.aborted) { controller.abort(); break; }
    s.addEventListener('abort', () => controller.abort(), { once: true });
  }
  return controller.signal;
}
