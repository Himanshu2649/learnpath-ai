// Connected mode, F2 Smart Notes (Phase 10D): what the lesson view's notes buttons and the notes
// editor do when notes live in FastAPI. app.js keeps the demo handlers and calls these instead
// when VITE_API_URL is set.
//
// Per lesson the view needs to know more than "notes or not", so V.ui.notes[lessonId] holds
//   { status: 'loading' | 'none' | 'ready' | 'no_transcript' | 'error', busy, transcriptStatus, error }
// and the notes themselves live where the demo keeps them: lesson.notes (from the server).

import { KINDS } from './api/errors.js';

const TRANSCRIPT_TEXT = {
  unavailable: 'This video has no captions YouTube can provide.',
  disabled: 'Captions are turned off for this video.',
  not_youtube: 'Only YouTube videos have transcripts here.',
  no_video: 'This lesson has no video link.',
  error: 'YouTube couldn’t be reached for the transcript just now.',
};
const FALLBACK_TEXT = {
  ai_not_configured: 'AI isn’t set up on this server',
  schema_mismatch: 'the AI’s answer didn’t have the right structure',
  rule_violation: 'the AI’s answer didn’t meet the note rules',
  rate_limited: 'the AI service is busy',
  timeout: 'the AI service took too long',
};

// A learner-provided transcript (B6: YouTube blocks transcript requests from the server).
export const TRANSCRIPT_FILE_MAX_BYTES = 1_000_000;
export const TRANSCRIPT_FILE_ACCEPT = '.srt,.vtt,.txt,text/vtt,text/plain,application/x-subrip';

// The dialog's form. Plain markup with the app's existing classes (field, form-control,
// field-help, dialog-actions), so it looks like every other form in the atlas.
export function transcriptForm({ replacesEdits = false } = {}) {
  return `<form id="transcript-form" novalidate><div class="form-error" role="alert" tabindex="-1"></div>
<p class="field-help">Paste this lesson’s transcript (for example from YouTube’s “Show transcript”), or choose a caption file. Time stamps and caption numbers are removed for you. The text is used only to write your notes and is never shared with other learners.</p>
<div class="field"><label for="transcript-file">Caption file (.srt, .vtt or .txt, optional)</label><input class="form-control" id="transcript-file" name="transcript-file" type="file" accept="${TRANSCRIPT_FILE_ACCEPT}" aria-describedby="transcript-file-error"><span class="field-error" id="transcript-file-error" role="status"></span></div>
<div class="field"><label for="transcript">Transcript *</label><textarea class="form-control" id="transcript" name="transcript" rows="8" required maxlength="1000000" aria-describedby="transcript-error"></textarea><span class="field-error" id="transcript-error"></span></div>
${replacesEdits ? '<p class="field-help">This replaces your edited notes. The current version is kept for one undo.</p>' : ''}<div class="dialog-actions"><button type="button" class="btn btn-outline" data-action="modal-close">Cancel</button><button class="btn btn-primary" type="submit">Generate notes from this transcript</button></div></form>`;
}

// A chosen caption file → its text, or a learner-friendly problem. Never uploads anything:
// the text goes into the textarea, where the learner can check it before sending.
export async function readTranscriptFile(file) {
  if (!file) return { text: '' };
  if (!/\.(srt|vtt|txt)$/i.test(file.name || '')) return { error: 'Choose an .srt, .vtt or .txt file.' };
  if (file.size > TRANSCRIPT_FILE_MAX_BYTES) return { error: 'This file is larger than 1 MB. Choose a smaller caption file or paste the text.' };
  try { return { text: file.arrayBuffer ? decodeTranscript(new Uint8Array(await file.arrayBuffer())) : await file.text() }; }
  catch { return { error: 'This file couldn’t be read. Try another file or paste the text.' }; }
}

// Caption files come in several encodings: UTF-8 (with or without BOM), UTF-16 from some
// Windows subtitle tools, and Windows-1252 from older ones. A byte-order mark decides; otherwise
// strict UTF-8, falling back to Windows-1252 (which can decode any byte) instead of garbling.
export function decodeTranscript(bytes) {
  const has = (...b) => b.every((x, i) => bytes[i] === x);
  if (has(0xef, 0xbb, 0xbf)) return new TextDecoder('utf-8').decode(bytes.subarray(3));
  if (has(0xff, 0xfe)) return new TextDecoder('utf-16le').decode(bytes.subarray(2));
  if (has(0xfe, 0xff)) return new TextDecoder('utf-16be').decode(bytes.subarray(2));
  try { return new TextDecoder('utf-8', { fatal: true }).decode(bytes); }
  catch { return decodeWindows1252(bytes); }
}

// Windows-1252 = Latin-1 except 0x80–0x9F (curly quotes, dashes, €…). Decoded by hand because
// some runtimes' TextDecoder treats this label as plain Latin-1.
const CP1252 = '€\u0081‚ƒ„…†‡ˆ‰Š‹Œ\u008dŽ\u008f\u0090‘’“”•–—˜™š›œ\u009džŸ';
function decodeWindows1252(bytes) {
  let out = '';
  for (const b of bytes) out += b >= 0x80 && b <= 0x9f ? CP1252[b - 0x80] : String.fromCharCode(b);
  return out;
}

export function createNotesActions(deps) {
  const { V, notes: api, toast, render, confirmDialog, closeModal, busy, showApiError, route, showModal } = deps;
  let load = null;                          // { lessonId, controller } of the notes being loaded
  const drafts = {};                        // unsaved editor text per lesson (kept if saving fails)
  const ui = id => (V.ui.notes ||= {})[id] || ((V.ui.notes[id] = {}));

  function lessonIn(course, id) { return course?.modules.flatMap(m => m.lessons).find(l => l.id === id); }

  // Opening a lesson loads its notes once; opening another lesson cancels the first load.
  async function onRoute() {
    const { parts } = route();
    const lessonId = parts[0] === 'lesson' ? parts[2] : null;
    if (load && load.lessonId !== lessonId) { load.controller.abort(); load = null; }
    if (!lessonId) return;
    const course = V.getCourse(parts[1]);
    const lesson = lessonIn(course, lessonId);
    const state = ui(lessonId);
    // 'ready' counts only while the lesson object still holds the notes (a re-read course has new
    // lesson objects); otherwise load them again rather than showing "No notes yet".
    if (!lesson || (state.status === 'ready' && lesson.notes) || state.status === 'loading' || state.busy) return;
    const controller = new AbortController();
    load = { lessonId, controller };
    state.status = 'loading'; state.error = null;
    render();
    try {
      const found = await api.get(lessonId, { signal: controller.signal });
      lesson.notes = found;
      state.status = found ? 'ready' : 'none';
    } catch (error) {
      if (error.kind === KINDS.ABORTED) { if (state.status === 'loading') state.status = undefined; return; }
      state.status = 'error'; state.error = error.userMessage;
    } finally { if (load?.controller === controller) load = null; }
    if (route().parts[2] === lessonId) render();               // still on this lesson
  }

  // One generation per lesson at a time; the answer is stored on ITS lesson even if you moved
  // on (the server saved it anyway), and the page only re-renders if you're still there.
  async function generate(el, c, l, { section = 'all', confirm = false, fromTitleAndDescription = false } = {}) {
    const state = ui(l.id);
    if (state.busy) { toast('Your notes are already being generated.'); return; }
    state.busy = true; state.error = null;
    if (el) { el.disabled = true; el.setAttribute('aria-busy', 'true'); }
    render();
    try {
      const result = await api.generate(l.id, { section, confirm, fromTitleAndDescription });
      l.notes = result.notes;
      state.status = 'ready'; state.transcriptStatus = result.transcriptStatus;
      toast(message(result, section));
    } catch (error) {
      if (error.kind === KINDS.ABORTED) return;
      if (error.code === 'confirmation_required') {
        confirmDialog('Replace your edited notes?', 'You’ve edited these notes. Replace them with newly generated ones? The current version is kept for one undo.',
          () => generate(null, c, l, { section, confirm: true, fromTitleAndDescription }), 'Replace my notes');
        return;
      }
      if (error.code === 'no_transcript') {
        state.status = 'no_transcript'; state.transcriptStatus = error.details?.transcript_status;
        return;
      }
      toast(error.userMessage, true);
    } finally {
      state.busy = false;
      if (route().parts[2] === l.id) render();
    }
  }

  // "Use my own transcript": paste text or pick an .srt / .vtt / .txt file, then generate.
  function openTranscript(c, l) {
    if (!showModal) return;
    showModal('Use your own transcript.', transcriptForm({ replacesEdits: Boolean(l.notes?.editedAt) }),
      form => fromTranscript(form, c, l));
    const doc = globalThis.document;
    const input = doc?.querySelector('#transcript-file');
    input?.addEventListener('change', async () => {
      const status = doc.querySelector('#transcript-file-error');
      const { text, error } = await readTranscriptFile(input.files?.[0]);
      if (status) status.textContent = error || (text ? `Loaded ${input.files[0].name}. Check the text below, then generate.` : '');
      if (text) doc.querySelector('#transcript').value = text;
    });
  }

  async function fromTranscript(form, c, l) {
    const text = form.querySelector('#transcript')?.value || '';
    if (!text.trim()) {
      showApiError(form, { kind: KINDS.VALIDATION, fieldErrors: { transcript_text: 'Paste a transcript or choose a caption file.' } },
        { transcript_text: 'transcript' });
      return;
    }
    const state = ui(l.id);
    if (state.busy) { toast('Your notes are already being generated.'); return; }
    state.busy = true; state.error = null;
    busy(form, true, 'Generating…');
    try {
      const result = await api.generate(l.id, { transcriptText: text, confirm: Boolean(l.notes?.editedAt) });
      l.notes = result.notes;
      state.status = 'ready'; state.transcriptStatus = result.transcriptStatus;
      closeModal();
      toast(message(result, 'all'));
    } catch (error) {
      if (error.kind === KINDS.ABORTED) return;
      busy(form, false);
      showApiError(form, error, { transcript_text: 'transcript' });
    } finally {
      state.busy = false;
      if (route().parts[2] === l.id) render();
    }
  }

  function message(result, section) {
    const what = section === 'all' ? 'Your notes are ready' : 'This section is refreshed';
    if (result.source === 'ai' && result.transcriptSource === 'provided') return `${what}, generated by AI from the transcript you provided.`;
    if (result.source === 'ai') {
      return result.notes.lowerConfidence
        ? `${what}, generated by AI from the title and description (lower confidence). Please review them.`
        : `${what}, generated by AI from the video transcript.`;
    }
    const why = FALLBACK_TEXT[result.fallbackReason];
    return why ? `AI wasn’t used (${why}), so sample notes were added instead. Please review them.`
      : 'Sample notes were added. They weren’t generated from this video.';
  }

  const actions = {
    'notes-generate': (el, { c, l }) => l && generate(el, c, l),
    'notes-fallback': (el, { c, l }) => l && generate(el, c, l, { fromTitleAndDescription: true }),
    'notes-regenerate': (el, { c, l }) => {
      if (!l) return;
      const section = el.dataset.section || 'all';
      const run = () => generate(el, c, l, { section, confirm: Boolean(l.notes?.editedAt), fromTitleAndDescription: Boolean(l.notes?.lowerConfidence) });
      if (l.notes?.editedAt) {
        confirmDialog('Replace your edited notes?', 'You’ve edited these notes. Replace the selected part with newly generated content? The previous version is kept for one undo.', run, 'Replace');
      } else run();
    },
    'notes-undo': async (el, { l }) => {
      if (!l?.notes?.previousVersion) return;
      const state = ui(l.id);
      if (state.busy) return;
      state.busy = true; el.disabled = true;
      try { l.notes = await api.undo(l.id); toast('Your previous notes were restored.'); }
      catch (error) { if (error.kind !== KINDS.ABORTED) toast(error.code === 'nothing_to_undo' ? 'There’s nothing to undo any more.' : error.userMessage, true); }
      finally { state.busy = false; if (route().parts[2] === l.id) render(); }
    },
    'notes-retry': (el, { l }) => { if (!l) return; ui(l.id).status = undefined; onRoute(); },
    'notes-transcript': (el, { c, l }) => { if (l) openTranscript(c, l); },
  };

  // The notes editor (the existing dialog). Saving waits for the server; on failure the dialog
  // stays open with your text, and the text is also kept as a draft if you close it.
  async function save(form, values, c, l) {
    const state = ui(l.id);
    const seq = (state.saveSeq || 0) + 1;
    state.saveSeq = seq;
    drafts[l.id] = values;
    busy(form, true, 'Saving…');
    try {
      const saved = await api.save(l.id, values, l.topicIds);
      if (state.saveSeq !== seq) return;                       // a newer save is on its way
      delete drafts[l.id];
      l.notes = saved; state.status = 'ready';
      if (form?.dataset) form.dataset.saved = '1';             // closing after a save isn't "unsaved"
      closeModal(); render(); toast('Your notes are saved.');
    } catch (error) {
      if (error.kind === KINDS.ABORTED) return;
      busy(form, false);
      showApiError(form, error, { summary: 'summary', key_concepts: 'keyConcepts', takeaways: 'takeaways',
        revision_notes: 'revisionNotes', practice_tasks: 'practiceTasks' });
    }
  }

  return {
    actions, onRoute, save,
    draft: id => drafts[id] || null,
    keepDraft: (id, values) => { drafts[id] = values; },
    dropDraft: id => { delete drafts[id]; },
    hasUnsaved: () => Object.keys(drafts).length > 0,
    reset: () => { load?.controller.abort(); load = null; for (const k of Object.keys(drafts)) delete drafts[k]; V.ui.notes = {}; },
    transcriptText: status => TRANSCRIPT_TEXT[status] || 'No transcript is available for this video.',
  };
}
