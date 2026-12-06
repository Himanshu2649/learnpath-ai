// Shishpal chat against FastAPI (Phase 1, docs/shishpal.md):
//   POST   /api/chat/messages                   send (new or existing conversation)
//   POST   /api/chat/conversations/{id}/retry   ask the AI again after an offline-helper reply
//   GET    /api/chat/conversations[/{id}]       list / open
//   DELETE /api/chat/conversations[/{id}]       delete one / all
// Everything goes through auth.forCurrentAccount(): logout or an account switch drops answers.

import { LONG_TIMEOUT_MS } from './client.js';

export function toMessage(m) {
  return { id: m.id, role: m.role, content: m.content || '', source: m.source || null,
    model: m.model || null, fallbackReason: m.fallback_reason || null, createdAt: m.created_at };
}
export function toConversation(c) {
  return { id: c.id, title: c.title || 'Conversation', updatedAt: c.updated_at, createdAt: c.created_at,
    ...(c.messages ? { messages: c.messages.map(toMessage) } : {}) };
}
const toReply = r => ({ conversation: toConversation(r.conversation), message: toMessage(r.message), reply: toMessage(r.reply) });

export function createChatService(auth) {
  const { client } = auth;
  const call = run => auth.forCurrentAccount(run);
  return {
    send: ({ content, conversationId = null, lessonId = null }) => {
      const body = { content };
      if (conversationId) body.conversation_id = conversationId;
      if (lessonId) body.lesson_id = lessonId;
      return call(signal => client.post('/api/chat/messages', body, { signal, timeout: LONG_TIMEOUT_MS })).then(toReply);
    },
    retry: (conversationId, { lessonId = null } = {}) =>
      call(signal => client.post(`/api/chat/conversations/${conversationId}/retry`, lessonId ? { lesson_id: lessonId } : {},
        { signal, timeout: LONG_TIMEOUT_MS })).then(toReply),
    list: () => call(signal => client.get('/api/chat/conversations', { signal })).then(list => list.map(toConversation)),
    get: id => call(signal => client.get(`/api/chat/conversations/${id}`, { signal })).then(toConversation),
    remove: id => call(signal => client.delete(`/api/chat/conversations/${id}`, { signal })),
    removeAll: () => call(signal => client.delete('/api/chat/conversations', { signal })),
  };
}
