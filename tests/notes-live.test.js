// Phase 10D live check: Smart Notes through the frontend's notes service against a REAL local
// FastAPI started by backend/scripts/live_test_server.py with LIVE_FAKE_AI=1 (fixed transcripts,
// a deterministic fake AI instead of Groq, throwaway database). Skipped unless
// LEARNPATH_LIVE_NOTES_API is set (it needs the fake-AI server, not the plain mock one):
//
//   LEARNPATH_LIVE_NOTES_API=http://localhost:8012 node --test tests/notes-live.test.js
import test from 'node:test';
import assert from 'node:assert/strict';
import { createSessionStore } from '../src/api/session.js';
import { createAuthService } from '../src/api/auth.js';
import { createCourseService } from '../src/api/courses.js';
import { createNotesService } from '../src/api/notes.js';
import { KINDS } from '../src/api/errors.js';
import { markdown } from '../src/components.js';

const BASE = process.env.LEARNPATH_LIVE_NOTES_API;
const skip = !BASE && 'set LEARNPATH_LIVE_NOTES_API (live_test_server.py with LIVE_FAKE_AI=1) to run';
const run = `${Date.now()}-${Math.random().toString(16).slice(2, 8)}`;
const PASSWORD = 'correct-horse-battery';
const WITH_TRANSCRIPT = 'https://www.youtube.com/watch?v=W6NZfCO5SIk';

function tab() {
  const data = new Map();
  return { getItem: k => data.get(k) ?? null, setItem: (k, v) => data.set(k, String(v)), removeItem: k => data.delete(k) };
}
async function account(name) {
  const storage = tab();
  const session = createSessionStore({ storage });
  const auth = createAuthService({ baseUrl: BASE, session });
  await auth.register({ name, email: `${name.toLowerCase()}-${run}@example.com`, password: PASSWORD });
  return { auth, session, storage, courses: createCourseService(auth), notes: createNotesService(auth) };
}
const refreshed = who => createNotesService(createAuthService({ baseUrl: BASE, session: createSessionStore({ storage: who.storage }) }));

let asha, lessons;

test('Setup: a course with lessons that have / lack a transcript', { skip }, async () => {
  asha = await account('Asha');
  const course = await asha.courses.create({ title: 'Notes Live', subject: 'Web development', description: 'Live notes', difficulty: 'Beginner' });
  const module = await asha.courses.addModule(course.id, 'Notes module');
  const add = (title, url) => asha.courses.addLesson(course.id, { module_id: module.id, title, video_url: url, video_minutes: 10, topics: ['Variables'] });
  lessons = {
    ai: await add('Meet JavaScript', WITH_TRANSCRIPT),
    broken: await add('Broken AI lesson', WITH_TRANSCRIPT),
    vimeo: await add('A Vimeo lesson', 'https://vimeo.com/76979871'),
    manual: await add('Write it yourself', null),
  };
  assert.equal(await asha.notes.get(lessons.ai.id), null);        // nothing generated yet
});

test('AI notes from the transcript: the PRD structure, labelled AI, and they persist', { skip }, async () => {
  const result = await asha.notes.generate(lessons.ai.id);
  assert.deepEqual([result.source, result.transcriptStatus, result.fallbackReason, result.model], ['ai', 'available', null, 'fake-live-model']);
  const n = result.notes;
  assert.ok(n.summary.split(/\s+/).length >= 80 && n.summary.split(/\s+/).length <= 150);
  assert.equal(n.keyConcepts.length, 3);
  assert.equal(n.takeaways.length, 3);
  assert.equal(n.keyConcepts[0].topicId, 'Variables');            // FR-2.9 topic tag
  assert.equal(n.lowerConfidence, false);
  assert.match(n.summary, /from the video transcript/);
  const again = await refreshed(asha).get(lessons.ai.id);         // a page refresh
  assert.deepEqual([again.source, again.summary], ['ai', n.summary]);
});

test('Invalid AI output falls back to sample notes, labelled sample with the reason', { skip }, async () => {
  const result = await asha.notes.generate(lessons.broken.id);
  assert.deepEqual([result.source, result.fallbackReason], ['sample', 'schema_mismatch']);
  assert.equal(result.notes.source, 'sample');                     // never stored as AI
});

test('No transcript: 409 no_transcript with the status; title & description is lower confidence', { skip }, async () => {
  await assert.rejects(asha.notes.generate(lessons.vimeo.id), err => err.code === 'no_transcript'
    && ['not_youtube', 'unavailable', 'no_video'].includes(err.details.transcript_status));
  const result = await asha.notes.generate(lessons.vimeo.id, { fromTitleAndDescription: true });
  assert.deepEqual([result.source, result.notes.lowerConfidence], ['ai', true]);
  assert.match(result.notes.summary, /from the title/);           // not claimed to be from a transcript
});

test('Your own transcript (a .vtt file): parsed on the server, full-confidence AI notes; too short is a 422', { skip }, async () => {
  const course = await asha.courses.create({ title: 'Own transcript', subject: 'Web development', description: 'x', difficulty: 'Beginner' });
  const module = await asha.courses.addModule(course.id, 'M');
  const lesson = await asha.courses.addLesson(course.id, { module_id: module.id, title: 'Captions lesson', video_url: 'https://vimeo.com/76979871', video_minutes: 5, topics: ['Variables'] });
  const cue = (i, text) => `00:00:${String(i).padStart(2, '0')}.000 --> 00:00:${String(i + 1).padStart(2, '0')}.000\n<v Tutor>${text}</v>\n\n`;
  const vtt = 'WEBVTT\n\n' + Array.from({ length: 12 }, (_, i) => cue(i, `Sentence ${i} about variables, values and names in a program.`)).join('');
  await assert.rejects(asha.notes.generate(lesson.id, { transcriptText: 'WEBVTT\n\n' + cue(0, 'Too short.') }),
    err => err.kind === KINDS.VALIDATION && /at least 50/.test(err.fieldErrors.transcript_text));
  const result = await asha.notes.generate(lesson.id, { transcriptText: vtt });
  assert.deepEqual([result.source, result.transcriptStatus, result.transcriptSource], ['ai', 'available', 'provided']);
  assert.equal(result.notes.lowerConfidence, false);
  assert.match(result.notes.summary, /from the video transcript/);   // the fake AI saw a transcript
});

test('Manual notes: written from scratch, edited, persisted, then regenerate needs confirmation', { skip }, async () => {
  const written = await asha.notes.save(lessons.manual.id, { summary: 'My own words.', keyConcepts: 'Binding | A name for a value | Variables',
    takeaways: 'One\nTwo', revisionNotes: '## Mine', practiceTasks: '' }, ['Variables']);
  assert.deepEqual([written.source, Boolean(written.editedAt)], ['manual', true]);
  const reloaded = await refreshed(asha).get(lessons.manual.id);
  assert.deepEqual([reloaded.summary, reloaded.keyConcepts[0].term, reloaded.takeaways], ['My own words.', 'Binding', ['One', 'Two']]);

  const edited = await asha.notes.save(lessons.ai.id, { summary: 'I rewrote this.', keyConcepts: 'X | Y | Variables', takeaways: 'Z', revisionNotes: '', practiceTasks: '' }, ['Variables']);
  assert.ok(edited.editedAt);
  await assert.rejects(asha.notes.generate(lessons.ai.id), err => err.kind === KINDS.CONFLICT && err.code === 'confirmation_required');
  assert.equal((await asha.notes.get(lessons.ai.id)).summary, 'I rewrote this.');   // cancelled = untouched
  const replaced = await asha.notes.generate(lessons.ai.id, { section: 'summary', confirm: true });
  assert.notEqual(replaced.notes.summary, 'I rewrote this.');
  assert.deepEqual(replaced.notes.takeaways, ['Z']);               // only the summary was replaced
  assert.equal(replaced.notes.previousVersion, true);
});

test('Undo restores the version before the last regeneration, once', { skip }, async () => {
  const restored = await asha.notes.undo(lessons.ai.id);
  assert.equal(restored.summary, 'I rewrote this.');
  assert.equal(restored.previousVersion, null);
  await assert.rejects(asha.notes.undo(lessons.ai.id), err => err.code === 'nothing_to_undo');
});

test('Untrusted text in notes stays text: escaped by the view, sanitized by the server', { skip }, async () => {
  const n = await asha.notes.get(lessons.vimeo.id);               // the fake AI put <script> in it
  assert.match(n.revisionNotes, /<script>/);                       // stored as the AI wrote it…
  const html = markdown(n.revisionNotes);
  assert.ok(!/<script/i.test(html) && html.includes('&lt;script&gt;'));   // …but never runs
  const raw = await asha.auth.client.get(`/api/lessons/${lessons.vimeo.id}/notes`);
  assert.ok(!/<script/i.test(raw.revision_notes_html));            // the server's HTML is sanitized too
});

test('Account isolation: another learner can’t read or generate your notes', { skip }, async () => {
  const ben = await account('Ben');
  await assert.rejects(ben.notes.get(lessons.ai.id), err => err.kind === KINDS.NOT_FOUND);
  await assert.rejects(ben.notes.generate(lessons.ai.id), err => err.kind === KINDS.NOT_FOUND);
  await assert.rejects(ben.notes.save(lessons.ai.id, { summary: 'x' }, []), err => err.kind === KINDS.NOT_FOUND);
});

test('Logout during generation cancels it in the app; backend down is a clear error', { skip }, async () => {
  const pending = asha.notes.generate(lessons.broken.id, { confirm: true });
  asha.auth.logout();
  await assert.rejects(pending, err => err.kind === KINDS.ABORTED);
  const down = createNotesService(createAuthService({ baseUrl: 'http://127.0.0.1:9', session: createSessionStore({ storage: tab() }) }));
  await assert.rejects(down.get(lessons.ai.id), err => err.kind === KINDS.NETWORK);
});
