// F2 Smart Notes against FastAPI (Phase 10D):
//   GET   /api/lessons/{id}/notes            your notes for the lesson (404 notes_not_found = none yet)
//   POST  /api/lessons/{id}/generate-notes   AI notes from the transcript (or a fallback)
//   PATCH /api/lessons/{id}/notes            your edits, or {restore_previous: true} (one Undo)
//
// Notes are per learner. Everything goes through auth.forCurrentAccount(), so logout/account
// switches cancel requests and drop late answers (Phase 10B session epochs).

import { LONG_TIMEOUT_MS } from './client.js';

// The frontend's section names (data-section in the views) → the API's.
export const SECTIONS = Object.freeze({
  all: 'all', summary: 'summary', keyConcepts: 'key_concepts', takeaways: 'takeaways',
  revisionNotes: 'revision_notes', practiceTasks: 'practice_tasks',
});

// NotesOut → the shape the lesson view already renders (src/views.js lessonWorkspace).
// The server's revision_notes_html is deliberately NOT used: the view renders revisionNotes with
// the existing escape-first markdown() helper, so AI text is never inserted as HTML.
export function toFrontendNotes(n) {
  return {
    summary: n.summary || '',
    keyConcepts: (n.key_concepts || []).map(k => ({ term: k.term, definition: k.definition, topicId: k.topic || null })),
    takeaways: [...(n.takeaways || [])],
    revisionNotes: n.revision_notes || '',
    practiceTasks: [...(n.practice_tasks || [])],
    source: n.source,                               // ai | sample | manual
    lowerConfidence: Boolean(n.low_confidence),     // AI/sample from title & description (FR-2.8)
    generatedAt: n.generated_at || null,
    editedAt: n.is_edited ? (n.edited_at || n.generated_at || new Date().toISOString()) : null,
    previousVersion: n.can_undo ? true : null,      // the server keeps the one Undo; a flag is enough here
    version: n.version,
  };
}

// The notes editor's fields → PATCH body (only the note fields; the server sets Edited).
export function toNotesPatch(v, lessonTopics = []) {
  const lines = text => String(text || '').split('\n').map(x => x.trim()).filter(Boolean);
  return {
    summary: String(v.summary || '').trim(),
    key_concepts: lines(v.keyConcepts).map(line => {
      const [term, definition = '', topic = lessonTopics[0] || null] = line.split('|').map(x => x.trim());
      return { term, definition, topic: topic || null };
    }),
    takeaways: lines(v.takeaways),
    revision_notes: String(v.revisionNotes || ''),
    practice_tasks: lines(v.practiceTasks),
  };
}

export function createNotesService(auth) {
  const { client } = auth;
  const call = run => auth.forCurrentAccount(run);
  return {
    // null when the learner has no notes for this lesson yet. `signal` lets the lesson view
    // cancel the load when you open another lesson.
    async get(lessonId, { signal } = {}) {
      try {
        const notes = await call(session => client.get(`/api/lessons/${lessonId}/notes`, { signal: both(signal, session) }));
        return toFrontendNotes(notes);
      } catch (error) {
        if (error.code === 'notes_not_found') return null;
        throw error;
      }
    },
    // Returns {notes, source, transcriptStatus, fallbackReason, model}. AI can take a while.
    // `transcriptText`: a transcript the learner pasted or loaded from an .srt / .vtt file; the
    // server parses it and uses it instead of YouTube's (never shared with other learners).
    async generate(lessonId, { section = 'all', confirm = false, fromTitleAndDescription = false, transcriptText } = {}) {
      const body = { section: SECTIONS[section] || section, confirm, from_title_and_description: fromTitleAndDescription };
      if (transcriptText !== undefined) body.transcript_text = String(transcriptText);
      const result = await call(session => client.post(`/api/lessons/${lessonId}/generate-notes`, body,
        { signal: session, timeout: LONG_TIMEOUT_MS }));
      return { notes: toFrontendNotes(result), source: result.source, transcriptStatus: result.transcript_status,
        transcriptSource: result.transcript_source || null, fallbackReason: result.fallback_reason, model: result.model };
    },
    save: (lessonId, fields, lessonTopics) =>
      call(session => client.patch(`/api/lessons/${lessonId}/notes`, toNotesPatch(fields, lessonTopics), { signal: session }))
        .then(toFrontendNotes),
    undo: lessonId =>
      call(session => client.patch(`/api/lessons/${lessonId}/notes`, { restore_previous: true }, { signal: session }))
        .then(toFrontendNotes),
  };
}

function both(a, b) {
  if (!a) return b;
  if (!b) return a;
  const controller = new AbortController();
  for (const s of [a, b]) {
    if (s.aborted) { controller.abort(); break; }
    s.addEventListener('abort', () => controller.abort(), { once: true });
  }
  return controller.signal;
}
