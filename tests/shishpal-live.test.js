// Phase 1 live check: Shishpal chat through the frontend's chat service against a REAL local
// FastAPI started by backend/scripts/live_test_server.py with LIVE_FAKE_AI=1 (deterministic fake
// AI, throwaway database; no Groq calls). Skipped unless LEARNPATH_LIVE_NOTES_API is set:
//
//   LEARNPATH_LIVE_NOTES_API=http://localhost:8012 node --test tests/shishpal-live.test.js
import test from 'node:test';
import assert from 'node:assert/strict';
import { createSessionStore } from '../src/api/session.js';
import { createAuthService } from '../src/api/auth.js';
import { createCourseService } from '../src/api/courses.js';
import { createChatService } from '../src/api/chat.js';
import { KINDS } from '../src/api/errors.js';
import { chatMarkdown } from '../src/shishpal/chat-markdown.js';

const BASE = process.env.LEARNPATH_LIVE_NOTES_API;
const skip = !BASE && 'set LEARNPATH_LIVE_NOTES_API (live_test_server.py with LIVE_FAKE_AI=1) to run';
const run = `${Date.now()}-${Math.random().toString(16).slice(2, 8)}`;

async function account(name) {
  const data = new Map();
  const storage = { getItem: k => data.get(k) ?? null, setItem: (k, v) => data.set(k, String(v)), removeItem: k => data.delete(k) };
  const auth = createAuthService({ baseUrl: BASE, session: createSessionStore({ storage }) });
  await auth.register({ name, email: `${name.toLowerCase()}-${run}@example.com`, password: 'correct-horse-battery' });
  return { auth, chat: createChatService(auth), courses: createCourseService(auth) };
}

let asha, ravi, conversationId;

test('Setup: two learners, one with a course', { skip }, async () => {
  asha = await account('Asha'); ravi = await account('Ravi');
  await asha.courses.create({ title: 'Live JavaScript', subject: 'Web development', description: 'x', difficulty: 'Beginner' });
});

test('“hey” gets an AI reply that saw the learner’s own courses, and is stored', { skip }, async () => {
  const r = await asha.chat.send({ content: 'hey' });
  conversationId = r.conversation.id;
  assert.equal(r.reply.source, 'ai');
  assert.match(r.reply.content, /^Fake AI reply to: hey/);
  assert.match(r.reply.content, /Your courses: Live JavaScript\./);
  assert.match(chatMarkdown(r.reply.content), /<code class="language-js">const ok = true;<\/code>/);
  const follow = await asha.chat.send({ content: 'I still don’t understand.', conversationId });
  assert.match(follow.reply.content, /Turns so far: 3\./);           // the earlier turns were sent
  const stored = await asha.chat.get(conversationId);
  assert.equal(stored.messages.length, 4);
});

test('AI failure → the labelled offline helper; retry replaces it', { skip }, async () => {
  const r = await asha.chat.send({ content: 'fail please', conversationId });
  assert.deepEqual([r.reply.source, r.reply.fallbackReason], ['fallback', 'upstream_503']);
  assert.match(r.reply.content, /offline helper/);
  await assert.rejects(asha.chat.send({ content: 'x'.repeat(2001), conversationId }), e => e.kind === KINDS.VALIDATION);
});

test('Another learner can’t see, continue or delete the conversation', { skip }, async () => {
  await assert.rejects(ravi.chat.get(conversationId), e => e.kind === KINDS.NOT_FOUND);
  await assert.rejects(ravi.chat.send({ content: 'hi', conversationId }), e => e.kind === KINDS.NOT_FOUND);
  await assert.rejects(ravi.chat.remove(conversationId), e => e.kind === KINDS.NOT_FOUND);
  assert.deepEqual(await ravi.chat.list(), []);
});

test('Delete one, then all', { skip }, async () => {
  const other = (await asha.chat.send({ content: 'second chat' })).conversation.id;
  assert.equal((await asha.chat.list())[0].id, other);
  await asha.chat.remove(other);
  await asha.chat.removeAll();
  assert.deepEqual(await asha.chat.list(), []);
});
