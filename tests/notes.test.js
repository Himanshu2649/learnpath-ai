// Phase 10D: the Smart Notes service — mapping, requests, errors, isolation (no server).
import test from 'node:test';
import assert from 'node:assert/strict';
import { createSessionStore } from '../src/api/session.js';
import { createAuthService } from '../src/api/auth.js';
import { createNotesService, toFrontendNotes, toNotesPatch } from '../src/api/notes.js';
import { KINDS } from '../src/api/errors.js';
import { markdown } from '../src/components.js';

const BASE = 'http://localhost:8000';
const json = (status, body) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
const err = (status, code, details = null) => json(status, { error: { code, message: `msg ${code}`, details } });
const USER = { id: 'u1', name: 'Asha', email: 'a@example.com', role: 'learner', timezone: 'UTC' };
const NOTES = { lesson_id: 'l1', summary: 'Variables name values.', key_concepts: [{ term: 'Binding', definition: 'A name for a value.', topic: 'Variables', topic_id: 't1' }],
  takeaways: ['Use const'], revision_notes: '## Variables\n- **let** vs `const`', revision_notes_html: '<h2>Variables</h2>', practice_tasks: ['Try it'],
  show_practice_tasks: true, source: 'ai', low_confidence: false, is_edited: false, generated_at: '2026-11-30T10:00:00Z', edited_at: null, version: 2, can_undo: true };

function memoryStorage() {
  const data = new Map();
  return { getItem: k => data.get(k) ?? null, setItem: (k, v) => data.set(k, v), removeItem: k => data.delete(k) };
}
function setup(routes) {
  const calls = [];
  const fetchImpl = async (url, init) => {
    const key = `${init.method} ${new URL(url).pathname}`;
    calls.push({ key, body: init.body ? JSON.parse(init.body) : undefined, init });
    const handler = routes[key];
    if (!handler) throw new Error(`unexpected ${key}`);
    return handler(init, calls);
  };
  const session = createSessionStore({ storage: memoryStorage() });
  session.begin({ access_token: 'h.p.s', expires_in: 3600, user: USER });
  const auth = createAuthService({ baseUrl: BASE, session, fetchImpl });
  return { notes: createNotesService(auth), calls, auth };
}

test('Server notes become the shape the lesson view renders (no server HTML kept)', () => {
  const n = toFrontendNotes(NOTES);
  assert.deepEqual(n, { summary: 'Variables name values.', keyConcepts: [{ term: 'Binding', definition: 'A name for a value.', topicId: 'Variables' }],
    takeaways: ['Use const'], revisionNotes: '## Variables\n- **let** vs `const`', practiceTasks: ['Try it'], source: 'ai',
    lowerConfidence: false, generatedAt: '2026-11-30T10:00:00Z', editedAt: null, previousVersion: true, version: 2 });
  assert.equal('revision_notes_html' in n || 'revisionNotesHtml' in n, false);
  const edited = toFrontendNotes({ ...NOTES, is_edited: true, edited_at: '2026-11-30T11:00:00Z', can_undo: false });
  assert.deepEqual([edited.editedAt, edited.previousVersion], ['2026-11-30T11:00:00Z', null]);
});

test('The editor’s lines become the PATCH body (term | definition | topic)', () => {
  assert.deepEqual(toNotesPatch({ summary: ' S ', keyConcepts: 'Binding | A name | Variables\nScope | Where it lives\n\n', takeaways: 'a\n\nb',
    revisionNotes: '## R', practiceTasks: 'Do it' }, ['Variables']), {
    summary: 'S', key_concepts: [{ term: 'Binding', definition: 'A name', topic: 'Variables' }, { term: 'Scope', definition: 'Where it lives', topic: 'Variables' }],
    takeaways: ['a', 'b'], revision_notes: '## R', practice_tasks: ['Do it'] });
});

test('No notes yet is null, not an error; other failures are thrown', async () => {
  const { notes } = setup({ 'GET /api/lessons/l1/notes': () => err(404, 'notes_not_found'), 'GET /api/lessons/l2/notes': () => err(404, 'not_found') });
  assert.equal(await notes.get('l1'), null);
  await assert.rejects(notes.get('l2'), e => e.kind === KINDS.NOT_FOUND && e.code === 'not_found');   // someone else's lesson
});

test('Generation sends the section and flags, and reports the real source and transcript status', async () => {
  const { notes, calls } = setup({ 'POST /api/lessons/l1/generate-notes': () => json(200, { ...NOTES, source: 'sample',
    transcript_status: 'available', fallback_reason: 'schema_mismatch', model: null }) });
  const result = await notes.generate('l1', { section: 'keyConcepts', confirm: true });
  assert.deepEqual(calls[0].body, { section: 'key_concepts', confirm: true, from_title_and_description: false });
  assert.deepEqual([result.source, result.transcriptStatus, result.fallbackReason, result.notes.source], ['sample', 'available', 'schema_mismatch', 'sample']);
});

test('Confirmation, no transcript and rate limits arrive as errors the screen can act on', async () => {
  const answers = [err(409, 'confirmation_required'), err(409, 'no_transcript', { transcript_status: 'disabled' }),
    json(429, { error: { code: 'rate_limited', message: 'Too many generation requests.', details: { retry_after_seconds: 42 } } }), err(502, 'generation_failed')];
  const { notes } = setup({ 'POST /api/lessons/l1/generate-notes': () => answers.shift() });
  await assert.rejects(notes.generate('l1'), e => e.code === 'confirmation_required');
  await assert.rejects(notes.generate('l1'), e => e.code === 'no_transcript' && e.details.transcript_status === 'disabled');
  await assert.rejects(notes.generate('l1'), e => e.kind === KINDS.RATE_LIMITED && e.userMessage === 'Please wait 42 seconds and try again.');
  await assert.rejects(notes.generate('l1'), e => e.kind === KINDS.UNAVAILABLE);
});

test('Saving and undo use PATCH; nothing to undo is a clear 409', async () => {
  const { notes, calls } = setup({ 'PATCH /api/lessons/l1/notes': (init, list) => (JSON.parse(init.body).restore_previous
    ? (list.length > 2 ? err(409, 'nothing_to_undo') : json(200, { ...NOTES, can_undo: false })) : json(200, { ...NOTES, source: 'manual', is_edited: true, edited_at: 'x' })) });
  const saved = await notes.save('l1', { summary: 'Mine', keyConcepts: '', takeaways: '', revisionNotes: '', practiceTasks: '' }, ['T']);
  assert.deepEqual([saved.source, saved.editedAt], ['manual', 'x']);
  assert.deepEqual(calls[0].body.summary, 'Mine');
  const undone = await notes.undo('l1');
  assert.equal(undone.previousVersion, null);
  await assert.rejects(notes.undo('l1'), e => e.code === 'nothing_to_undo');
});

test('Leaving the lesson cancels its notes load; logging out cancels everything', async () => {
  const hang = init => new Promise((resolve, reject) => init.signal.addEventListener('abort', () => reject(new DOMException('x', 'AbortError'))));
  const { notes, auth } = setup({ 'GET /api/lessons/l1/notes': hang, 'POST /api/lessons/l1/generate-notes': hang });
  const view = new AbortController();
  const loading = notes.get('l1', { signal: view.signal });
  view.abort();
  await assert.rejects(loading, e => e.kind === KINDS.ABORTED);
  const generating = notes.generate('l1');
  auth.logout();
  await assert.rejects(generating, e => e.kind === KINDS.ABORTED);
});

test('Safe Markdown: AI text can’t inject HTML, scripts or links', () => {
  const evil = '## Hi <img src=x onerror=alert(1)>\n- **bold** <script>alert(2)</script>\n[click](javascript:alert(3))\n`<b>code</b>`';
  const html = markdown(evil);
  // No real tag or link is created: `<` only ever appears in the helper's own tags.
  assert.ok(!/<(img|script|b|a)[\s>]|href=/i.test(html), html);
  assert.deepEqual([...new Set(html.match(/<\/?([a-z0-9]+)/gi).map(t => t.replace(/[</]/g, '')))].sort(), ['code', 'h3', 'li', 'p', 'strong', 'ul']);   // ul/li: real lists (Phase A)
  assert.ok(html.includes('&lt;img') && html.includes('&lt;script&gt;'));
  assert.ok(html.includes('<strong>bold</strong>'));            // the formatting it does support
});

test('A provided transcript is sent as transcript_text; the reply says where the transcript came from', async () => {
  const { notes, calls } = setup({ 'POST /api/lessons/l1/generate-notes': () =>
    json(200, { ...NOTES, transcript_status: 'available', transcript_source: 'provided', fallback_reason: null, model: 'm' }) });
  const result = await notes.generate('l1', { transcriptText: '1\n00:00:01,000 --> 00:00:02,000\nHi' });
  assert.deepEqual(calls[0].body, { section: 'all', confirm: false, from_title_and_description: false,
    transcript_text: '1\n00:00:01,000 --> 00:00:02,000\nHi' });
  assert.equal(result.transcriptSource, 'provided');
  await notes.generate('l1');
  assert.equal('transcript_text' in calls[1].body, false);   // not sent unless given
});

test('Revision-note bullets are one real list per group (accessibility), still escaped first', () => {
  const html = markdown('## Loops\n- **for** counts\n* `while` <b>waits</b>\n\nThen\n- <img src=x onerror=alert(1)>');
  assert.equal(html, '<h3>Loops</h3><ul class="markdown-list" role="list"><li><strong>for</strong> counts</li>'
    + '<li><code>while</code> &lt;b&gt;waits&lt;/b&gt;</li></ul><p>Then</p>'
    + '<ul class="markdown-list" role="list"><li>&lt;img src=x onerror=alert(1)&gt;</li></ul>');
  assert.equal(markdown('- only'), '<ul class="markdown-list" role="list"><li>only</li></ul>');
  assert.equal(markdown(''), '');
  assert.doesNotMatch(markdown('-not a list\n*nor this'), /<ul/);
});
