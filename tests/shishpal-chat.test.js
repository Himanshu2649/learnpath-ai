// Phase 1: Shishpal AI chat — API service, safe rendering, conversation state, demo tips (no server).
import test from 'node:test';
import assert from 'node:assert/strict';
import { createSessionStore } from '../src/api/session.js';
import { createAuthService } from '../src/api/auth.js';
import { createChatService } from '../src/api/chat.js';
import { ApiError, KINDS } from '../src/api/errors.js';
import { chatMarkdown } from '../src/shishpal/chat-markdown.js';
import * as C from '../src/shishpal/chat.js';
import { answer } from '../src/shishpal/tips.js';

const BASE = 'http://localhost:8000';
const json = (status, body) => new Response(status === 204 ? null : JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
const err = (status, code) => json(status, { error: { code, message: `msg ${code}`, details: null } });
const T = '2026-12-07T10:00:00Z';
const conv = (id = 'c1', title = 'hey') => ({ id, title, created_at: T, updated_at: T });
const msg = (id, role, content, extra = {}) => ({ id, role, content, source: role === 'assistant' ? 'ai' : null, model: role === 'assistant' ? 'm' : null, fallback_reason: null, created_at: T, ...extra });
const reply = (content, extra = {}, id = 'c1') => ({ conversation: conv(id), message: msg('u1', 'user', 'hey'), reply: msg('a1', 'assistant', content, extra) });

function memoryStorage() { const d = new Map(); return { getItem: k => d.get(k) ?? null, setItem: (k, v) => d.set(k, v), removeItem: k => d.delete(k) }; }
function setup(routes) {
  const calls = [];
  const fetchImpl = async (url, init) => {
    const key = `${init.method} ${new URL(url).pathname}`;
    calls.push({ key, body: init.body ? JSON.parse(init.body) : undefined });
    if (!routes[key]) throw new Error(`unexpected ${key}`);
    return routes[key](init);
  };
  const session = createSessionStore({ storage: memoryStorage() });
  session.begin({ access_token: 'h.p.s', expires_in: 3600, user: { id: 'u', name: 'A', email: 'a@x.io', role: 'learner', timezone: 'UTC' } });
  return { api: createChatService(createAuthService({ baseUrl: BASE, session, fetchImpl })), calls };
}

test('The service sends only the fields the API accepts and maps the replies', async () => {
  const { api, calls } = setup({
    'POST /api/chat/messages': () => json(201, reply('Hi!')),
    'POST /api/chat/conversations/c1/retry': () => json(200, reply('Again')),
    'GET /api/chat/conversations': () => json(200, [conv()]),
    'GET /api/chat/conversations/c1': () => json(200, { ...conv(), messages: [msg('u1', 'user', 'hey')] }),
    'DELETE /api/chat/conversations/c1': () => json(204), 'DELETE /api/chat/conversations': () => json(204),
  });
  const r = await api.send({ content: 'hey' });
  assert.deepEqual(calls[0].body, { content: 'hey' });
  assert.deepEqual(r.reply, { id: 'a1', role: 'assistant', content: 'Hi!', source: 'ai', model: 'm', fallbackReason: null, createdAt: T });
  assert.equal(r.conversation.title, 'hey');
  await api.send({ content: 'more', conversationId: 'c1', lessonId: 'l9' });
  assert.deepEqual(calls[1].body, { content: 'more', conversation_id: 'c1', lesson_id: 'l9' });
  await api.retry('c1');
  assert.deepEqual(calls[2].body, {});
  assert.equal((await api.list())[0].id, 'c1');
  assert.equal((await api.get('c1')).messages[0].role, 'user');
  await api.remove('c1'); await api.removeAll();
  assert.deepEqual(calls.map(c => c.key).slice(-2), ['DELETE /api/chat/conversations/c1', 'DELETE /api/chat/conversations']);
});

test('Errors keep their codes (rate limit, one reply at a time, someone else’s conversation)', async () => {
  const { api } = setup({ 'POST /api/chat/messages': () => err(409, 'reply_in_progress'), 'GET /api/chat/conversations/x': () => err(404, 'conversation_not_found') });
  await assert.rejects(api.send({ content: 'x' }), e => e.code === 'reply_in_progress');
  await assert.rejects(api.get('x'), e => e.kind === KINDS.NOT_FOUND);
});

test('Replies render as safe Markdown: escaped HTML, fenced code kept verbatim, no links or images', () => {
  const html = chatMarkdown('## Functions\nA **function** is `reusable`.\n\n```js\nconst f = () => "<b>";\n```\n- one\n- <img src=x onerror=alert(1)>\n[link](javascript:alert(1))\n<script>alert(1)</script>');
  assert.match(html, /<strong>function<\/strong>/);
  assert.match(html, /<code class="language-js">const f = \(\) =&gt; &quot;&lt;b&gt;&quot;;<\/code>/);
  assert.match(html, /<li>one<\/li>/);
  for (const bad of ['<img', '<script', '<a ', 'href=']) assert.equal(html.includes(bad), false, bad);
  assert.doesNotMatch(html, /<[^>]*onerror/);                       // only ever escaped text
  assert.match(chatMarkdown('```\nunclosed'), /<pre><code>unclosed<\/code><\/pre>/);
  assert.match(chatMarkdown('```"><x>\ncode\n```'), /&quot;&gt;&lt;x&gt;|<p>/);       // odd fence names stay text
  assert.equal(chatMarkdown('```"><x>\ncode\n```').includes('<x>'), false);
});

function fakeService(overrides = {}) {
  const calls = [];
  const svc = new Proxy({}, { get: (_, name) => async (...args) => { calls.push([name, ...args]); return overrides[name]?.(...args); } });
  return { svc, calls };
}
const toastLog = [];
function useService(overrides) {
  const f = fakeService(overrides);
  C.resetChat(); toastLog.length = 0;
  C.configureChat({ service: f.svc, toast: (m, isError) => toastLog.push([m, Boolean(isError)]), confirm: (t, d, action) => action() });
  return f;
}
const mapped = (content, extra = {}, id = 'c1') => ({ conversation: { id, title: 'hey', updatedAt: T }, message: { id: 'u' + content, role: 'user', content: 'q' },
  reply: { id: 'a' + content, role: 'assistant', content, source: 'ai', fallbackReason: null, ...extra } });

test('Sending keeps one conversation going and shows a typing state while waiting', async () => {
  let release;
  const { calls } = useService({ send: () => new Promise(r => { release = () => r(mapped('Hi!')); }) });
  const pending = C.send('  hey  ');
  assert.equal(C.chat.busy, true);
  assert.match(C.threadHtml(), /Shishpal is thinking…/);
  assert.match(C.threadHtml(), /hey/);
  assert.equal(await C.send('second while busy'), false);          // one message at a time
  release(); assert.equal(await pending, true);
  assert.deepEqual(calls[0][1], { content: 'hey', conversationId: null, lessonId: null });
  assert.deepEqual(C.chat.active.messages.map(m => m.content), ['q', 'Hi!']);
  C.configureChat({ service: fakeService({ send: () => mapped('Again') }).svc });
  await C.send('more');
  assert.deepEqual(C.chat.active.messages.map(m => m.content), ['q', 'Hi!', 'q', 'Again']);
  assert.doesNotMatch(C.threadHtml(), /thinking/);
});

test('Offline-helper replies are labelled “not AI” and can be retried; AI replies are not labelled', async () => {
  useService({ send: () => mapped('Offline tip text', { source: 'fallback', fallbackReason: 'timeout' }),
    retry: () => mapped('Real AI answer') });
  await C.send('hey');
  const html = C.threadHtml();
  assert.match(html, /Offline tip · not AI \(AI took too long\)/);
  assert.match(html, /data-chat="retry"/);
  await C.retryReply();
  assert.deepEqual(C.chat.active.messages.map(m => m.content), ['q', 'Real AI answer']);
  assert.doesNotMatch(C.threadHtml(), /not AI|data-chat="retry"/);
});

test('A failed send keeps the message for “Try again” and never invents a reply', async () => {
  useService({ send: () => { throw new ApiError({ kind: KINDS.SERVER, status: 503, code: 'x', message: 'down' }); } });
  assert.equal(await C.send('hello'), false);
  assert.equal(C.chat.active, null);
  assert.deepEqual(C.chat.failed.content, 'hello');
  assert.match(C.threadHtml(), /role="alert"/);
  assert.match(C.threadHtml(), /data-chat="resend"/);
});

test('Messages are escaped (user text never becomes markup)', async () => {
  useService({ send: () => ({ ...mapped('ok'), message: { id: 'u', role: 'user', content: '<img src=x onerror=alert(1)>' } }) });
  await C.send('<img src=x onerror=alert(1)>');
  assert.equal(C.threadHtml().includes('<img'), false);
});

test('Empty state offers suggestions; long input is refused before sending', async () => {
  const { calls } = useService({});
  for (const s of C.SUGGESTIONS) assert.ok(C.threadHtml().includes(s));
  assert.equal(await C.send('x'.repeat(2001)), false);
  assert.equal(calls.length, 0);
  assert.equal(toastLog[0][1], true);
});

test('History: list, open, delete one and delete all', async () => {
  useService({ list: () => [{ id: 'c1', title: 'One' }, { id: 'c2', title: 'Two' }],
    get: id => ({ id, title: 'Two', messages: [{ id: 'm', role: 'user', content: 'old q' }] }) });
  await C.loadConversations();
  assert.equal(C.chat.conversations.length, 2);
  await C.openConversation('c2');
  assert.equal(C.chat.active.id, 'c2');
  C.deleteConversation('c2'); await new Promise(r => setTimeout(r, 0));
  assert.deepEqual(C.chat.conversations.map(c => c.id), ['c1']);
  assert.equal(C.chat.active, null);
  C.deleteAllConversations(); await new Promise(r => setTimeout(r, 0));
  assert.deepEqual(C.chat.conversations, []);
  C.resetChat();
  assert.equal(C.chat.conversations, null);
});

test('The full chat page has labelled regions and a live log', () => {
  useService({});
  const html = C.chatPage('<h1>Chat</h1>');
  assert.match(html, /role="log" aria-live="polite"/);
  assert.match(html, /<label for="chat-form-q" class="visually-hidden">/);
  assert.match(html, /aria-label="Your conversations"/);
  assert.match(html, /href="#\/privacy"/);
});

test('Demo mode tips answer greetings as greetings (rule-based, no AI)', () => {
  const facts = { name: 'Asha', streak: 3, missed: 0, studied: 5, goal: 30, next: { title: 'Loops', minutes: 12 }, weak: null };
  assert.match(answer('hey', facts), /^Hey Asha! Ready to learn something new\? Try “Loops” next/);
  assert.match(answer('Good morning!', facts), /^Hey Asha!/);
  assert.match(answer('how is my streak', facts), /3-day streak/);
  assert.doesNotMatch(answer('they said hello', facts), /^Hey/);
});
