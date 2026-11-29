// F3 progress against FastAPI (Phase 10E):
//   PATCH  /api/lessons/{id}            {status}: completed / skipped / in-progress / un-skip
//   POST   /api/study-sessions          timer or manual time, idempotent with submission_key
//   GET    /api/study-sessions          your logs (newest first)
//   DELETE /api/study-sessions/{id}
//   GET    /api/progress/summary        every F3 metric, for all courses or one (authoritative)
//   GET    /api/progress/activity       minutes + active flag per day, last 10 events
// All calls are account-guarded (auth.forCurrentAccount: cancelled on logout, late answers dropped).

import { toFrontendSession } from './mappers.js';

// A new idempotency key for one study session. The same key is reused for every retry of that
// session, so the server stores it at most once (migration 0008).
export function newSubmissionKey() {
  if (globalThis.crypto?.randomUUID) return globalThis.crypto.randomUUID();
  const b = globalThis.crypto.getRandomValues(new Uint8Array(16));
  b[6] = (b[6] & 0x0f) | 0x40; b[8] = (b[8] & 0x3f) | 0x80;
  const h = [...b].map(x => x.toString(16).padStart(2, '0')).join('');
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
}

export function createProgressService(auth) {
  const { client } = auth;
  const call = run => auth.forCurrentAccount(run);
  const scope = courseId => (courseId ? { course_id: courseId } : {});
  return {
    setLessonStatus: (lessonId, status) => call(signal => client.patch(`/api/lessons/${lessonId}`, { status }, { signal })),
    // `session`: {date, minutes, source, lessonId?, courseId?, key}. 201 = saved now, 200 = it
    // had already been saved (a retry): both mean "saved".
    logSession: s => call(signal => client.post('/api/study-sessions', {
      date: s.date, minutes: s.minutes, source: s.source, lesson_id: s.lessonId || null,
      course_id: s.lessonId ? null : (s.courseId || null), submission_key: s.key,
    }, { signal })).then(toFrontendSession),
    sessions: courseId => call(signal => client.get('/api/study-sessions', { signal, query: { ...scope(courseId), limit: 50 } }))
      .then(list => list.map(toFrontendSession)),
    deleteSession: id => call(signal => client.delete(`/api/study-sessions/${id}`, { signal })),
    summary: courseId => call(signal => client.get('/api/progress/summary', { signal, query: scope(courseId) })),
    activity: (courseId, days = 7) => call(signal => client.get('/api/progress/activity', { signal, query: { ...scope(courseId), days } })),
  };
}
