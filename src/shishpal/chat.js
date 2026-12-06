// Shishpal AI chat (connected mode, Phase 1). One shared conversation state for the dashboard
// card and the full chat page (#/shishpal). Updates re-render only the chat regions
// ([data-chat-region]) so the text box keeps focus while a reply arrives.
//
// Honesty rule: replies with source "fallback" come from the rule-based offline helper on the
// server and are always labelled "Offline tip · not AI"; nothing here invents an AI answer.
import { e, icon } from '../components.js';
import { KINDS } from '../api/errors.js';
import { chatMarkdown } from './chat-markdown.js';

export const SUGGESTIONS = Object.freeze([
  'What should I study next?',
  'Explain JavaScript functions simply.',
  'Quiz me on my weakest topic.',
  'Make me a study plan for this week.',
]);
const MAX_CHARS = 2000;

export const chat = {
  service: null,          // createChatService(auth), set by configureChat in connected mode
  conversations: null,    // [{id,title,updatedAt}] or null (not loaded)
  listError: null,
  active: null,           // {id,title,messages[]} or null = a new conversation
  pending: null,          // {content} while a reply is on its way
  failed: null,           // {content, message} when sending failed before any reply
  busy: false,
  lessonId: null,         // the lesson the learner opened the chat from (context only)
  copiedId: null,
};
let toast = () => {};
let confirmDialog = (title, text, action) => action();

export function configureChat({ service, toast: t, confirm }) {
  chat.service = service; if (t) toast = t; if (confirm) confirmDialog = confirm;
}
export const chatEnabled = () => Boolean(chat.service);

export function resetChat() {
  Object.assign(chat, { conversations: null, listError: null, active: null, pending: null, failed: null, busy: false, lessonId: null, copiedId: null });
}

// ---------- actions ----------

export async function send(text) {
  const content = String(text || '').trim();
  if (!content || chat.busy || !chat.service) return false;
  if (content.length > MAX_CHARS) { toast(`Keep your message under ${MAX_CHARS} characters.`, true); return false; }
  chat.busy = true; chat.pending = { content }; chat.failed = null;
  refresh();
  try {
    const result = await chat.service.send({ content, conversationId: chat.active?.id || null, lessonId: chat.lessonId });
    const messages = [...(chat.active?.id === result.conversation.id ? chat.active.messages : []), result.message, result.reply];
    chat.active = { ...result.conversation, messages };
    upsertConversation(result.conversation);
    return true;
  } catch (error) {
    if (error.kind === KINDS.ABORTED) return false;
    chat.failed = { content, message: sendProblem(error) };
    return false;
  } finally {
    chat.busy = false; chat.pending = null;
    refresh();
  }
}

function sendProblem(error) {
  if (error.code === 'reply_in_progress') return 'Shishpal is still answering your last message.';
  if (error.code === 'conversation_not_found') { chat.active = null; return 'That conversation no longer exists. Your message will start a new one.'; }
  return error.userMessage || 'Your message couldn’t be sent.';
}

export async function retryReply() {
  if (!chat.active || chat.busy) return;
  const last = chat.active.messages.at(-1);
  if (last?.role !== 'assistant' || last.source !== 'fallback') return;
  chat.busy = true; chat.pending = { content: null };
  refresh();
  try {
    const result = await chat.service.retry(chat.active.id, { lessonId: chat.lessonId });
    chat.active = { ...result.conversation, messages: [...chat.active.messages.slice(0, -1), result.reply] };
    upsertConversation(result.conversation);
  } catch (error) {
    if (error.kind !== KINDS.ABORTED) toast(error.code === 'nothing_to_retry' ? 'There’s nothing to retry.' : error.userMessage, true);
  } finally { chat.busy = false; chat.pending = null; refresh(); }
}

export async function loadConversations() {
  if (!chat.service) return;
  try { chat.conversations = await chat.service.list(); chat.listError = null; }
  catch (error) { if (error.kind !== KINDS.ABORTED) chat.listError = error.userMessage; }
  refresh();
}

export async function openConversation(id) {
  if (chat.busy || chat.active?.id === id) return;
  try { chat.active = await chat.service.get(id); chat.failed = null; }
  catch (error) {
    if (error.kind === KINDS.ABORTED) return;
    toast(error.code === 'conversation_not_found' ? 'That conversation no longer exists.' : error.userMessage, true);
    if (error.code === 'conversation_not_found') { chat.conversations = chat.conversations?.filter(c => c.id !== id) || null; }
  }
  refresh();
}

export function newConversation() {
  if (chat.busy) return;
  chat.active = null; chat.failed = null;
  refresh();
}

export function deleteConversation(id) {
  confirmDialog('Delete this conversation?', 'It’s removed from your account for good.', async () => {
    try {
      await chat.service.remove(id);
      chat.conversations = chat.conversations?.filter(c => c.id !== id) || null;
      if (chat.active?.id === id) chat.active = null;
      toast('The conversation was deleted.');
    } catch (error) { if (error.kind !== KINDS.ABORTED) toast(error.userMessage, true); }
    refresh();
  }, 'Delete');
}

export function deleteAllConversations() {
  confirmDialog('Delete all conversations?', 'Every Shishpal conversation in your account is removed for good.', async () => {
    try { await chat.service.removeAll(); chat.conversations = []; chat.active = null; toast('All conversations were deleted.'); }
    catch (error) { if (error.kind !== KINDS.ABORTED) toast(error.userMessage, true); }
    refresh();
  }, 'Delete all');
}

function upsertConversation(c) {
  if (!chat.conversations) return;
  chat.conversations = [{ id: c.id, title: c.title, updatedAt: c.updatedAt }, ...chat.conversations.filter(x => x.id !== c.id)];
}

async function copy(id) {
  const message = chat.active?.messages.find(m => m.id === id);
  if (!message) return;
  try { await navigator.clipboard.writeText(message.content); chat.copiedId = id; refresh(); setTimeout(() => { if (chat.copiedId === id) { chat.copiedId = null; refresh(); } }, 2000); }
  catch { toast('Copying isn’t available here. Select the text instead.', true); }
}

// ---------- markup ----------

const SOURCE_NOTE = {
  ai_not_configured: 'AI isn’t set up on this server',
  daily_limit: 'today’s AI limit was reached',
  busy: 'AI was busy',
  timeout: 'AI took too long',
  rate_limited: 'AI service was busy',
};

function messageHtml(m, { last }) {
  if (m.role === 'user') return `<div class="chat-msg you"><span class="visually-hidden">You said:</span><div class="chat-text">${e(m.content).replace(/\n/g, '<br>')}</div></div>`;
  const fallback = m.source === 'fallback';
  const label = fallback ? `<span class="chat-source">Offline tip · not AI${SOURCE_NOTE[m.fallbackReason] ? ` (${e(SOURCE_NOTE[m.fallbackReason])})` : ''}</span>` : '';
  const actions = `<div class="chat-actions">${fallback && last ? `<button type="button" class="text-button" data-chat="retry">${icon('refresh')}Try AI again</button>` : ''}<button type="button" class="text-button" data-chat="copy" data-id="${e(m.id)}" aria-label="Copy this reply">${chat.copiedId === m.id ? 'Copied' : 'Copy'}</button></div>`;
  return `<div class="chat-msg sp${fallback ? ' is-fallback' : ''}"><span class="visually-hidden">Shishpal said:</span>${label}<div class="chat-text">${chatMarkdown(m.content)}</div>${actions}</div>`;
}

export function threadHtml({ compact = false } = {}) {
  const all = chat.active?.messages || [];
  const shown = compact ? all.slice(-6) : all;
  const parts = shown.map((m, i) => messageHtml(m, { last: i === shown.length - 1 && !chat.pending }));
  if (chat.pending?.content) parts.push(messageHtml({ role: 'user', content: chat.pending.content }, { last: false }));
  if (chat.pending) parts.push('<div class="chat-typing" role="status"><span class="chat-dots" aria-hidden="true"><i></i><i></i><i></i></span>Shishpal is thinking…</div>');
  if (chat.failed) parts.push(`<div class="chat-error" role="alert">${e(chat.failed.message)} <button type="button" class="text-button" data-chat="resend">Try again</button></div>`);
  if (!parts.length) {
    return `<div class="chat-empty"><p>Ask me anything about what you’re learning: I can explain ideas, quiz you, or plan your week using your own progress.</p><div class="chat-suggestions">${SUGGESTIONS.map(s => `<button type="button" class="chat-chip" data-chat="suggest">${e(s)}</button>`).join('')}</div></div>`;
  }
  return `${compact && all.length > shown.length ? `<p class="chat-more"><a href="#/shishpal">See the whole conversation (${all.length} messages)</a></p>` : ''}${parts.join('')}`;
}

export function formHtml({ id, compact = false }) {
  const field = compact
    ? `<input id="${id}-q" name="q" placeholder="Ask Shishpal anything…" autocomplete="off" maxlength="${MAX_CHARS}"${chat.busy ? ' aria-describedby="chat-busy-note"' : ''}>`
    : `<textarea id="${id}-q" name="q" rows="2" placeholder="Ask Shishpal anything…" aria-describedby="chat-form-hint" maxlength="${MAX_CHARS}"></textarea>`;
  return `<form id="${id}" class="${compact ? 'shishpal-ask' : 'chat-form'}" data-chat-form novalidate><label for="${id}-q" class="visually-hidden">Message Shishpal</label>${field}<button type="submit" aria-label="Send to Shishpal"${chat.busy ? ' disabled' : ''}>${icon('arrow')}</button></form>`;
}

function listHtml() {
  if (chat.listError) return `<p class="field-help" role="alert">${e(chat.listError)}</p>`;
  if (!chat.conversations) return '<p class="field-help" role="status">Loading your conversations…</p>';
  if (!chat.conversations.length) return '<p class="field-help">No conversations yet.</p>';
  return `<ul class="chat-list" role="list">${chat.conversations.map(c => `<li><button type="button" class="chat-list-item${chat.active?.id === c.id ? ' is-active' : ''}" data-chat="open" data-id="${e(c.id)}"${chat.active?.id === c.id ? ' aria-current="true"' : ''}>${e(c.title)}</button></li>`).join('')}</ul>`;
}

function headHtml() {
  return `<h2 id="chat-title">${chat.active ? e(chat.active.title) : 'New conversation'}</h2>${chat.active ? `<button type="button" class="text-button danger" data-chat="delete" data-id="${e(chat.active.id)}">${icon('trash')}Delete</button>` : ''}`;
}

// The full chat page (#/shishpal). Uses the existing heading/panel styles of the atlas.
export function chatPage(headingHtml) {
  return `${headingHtml}<div class="chat-layout">
  <aside class="panel chat-sidebar" aria-label="Your conversations"><div class="d-flex gap-2 flex-wrap mb-3"><button type="button" class="btn btn-primary" data-chat="new">${icon('plus')}New conversation</button></div><div data-chat-region="list">${listHtml()}</div><button type="button" class="text-button danger mt-3" data-chat="delete-all">Delete all conversations</button><p class="field-help mt-3">Conversations stay in your account until you delete them (the 50 most recent are kept). <a href="#/privacy">Privacy</a></p></aside>
  <section class="panel chat-main" aria-labelledby="chat-title"><div class="chat-head" data-chat-region="head">${headHtml()}</div>
  <div class="chat-thread" role="log" aria-live="polite" aria-label="Conversation with Shishpal" data-chat-region="thread">${threadHtml()}</div>
  ${formHtml({ id: 'chat-form' })}<p class="shishpal-note" id="chat-form-hint">Enter to send, Shift+Enter for a new line. Replies are AI-generated (Groq) using your own learning data, so check important facts. Offline tips are labelled.</p></section></div>`;
}

// ---------- events and partial refresh ----------

let bound = false;
export function bindChatEvents() {
  if (bound || typeof document === 'undefined') return;
  bound = true;
  document.addEventListener('click', ev => {
    const t = ev.target.closest('[data-chat]');
    if (!t || t.disabled) return;
    const a = t.dataset.chat;
    if (a === 'suggest') { send(t.textContent); }
    else if (a === 'retry') retryReply();
    else if (a === 'resend') { const text = chat.failed?.content; chat.failed = null; send(text); }
    else if (a === 'copy') copy(t.dataset.id);
    else if (a === 'open') openConversation(t.dataset.id);
    else if (a === 'new') { newConversation(); document.querySelector('#chat-form-q')?.focus(); }
    else if (a === 'delete') deleteConversation(t.dataset.id);
    else if (a === 'delete-all') deleteAllConversations();
  });
  // Capture phase + stopPropagation: the app's global submit handler never sees these forms.
  document.addEventListener('submit', ev => {
    const form = ev.target.closest?.('[data-chat-form]');
    if (!form || !chat.service) return;
    ev.preventDefault(); ev.stopPropagation();
    const input = form.elements.q;
    const text = input.value;
    if (!text.trim()) { input.focus(); return; }
    input.value = '';
    send(text).then(() => input.focus());
  }, true);
  document.addEventListener('keydown', ev => {
    if (ev.key !== 'Enter' || ev.shiftKey || ev.isComposing || ev.target.id !== 'chat-form-q') return;
    ev.preventDefault();
    ev.target.form.requestSubmit();
  });
}

// After a full render: show the newest messages, like a messenger.
export function scrollToLatest() {
  if (typeof document === 'undefined') return;
  for (const region of document.querySelectorAll('[data-chat-region=thread], [data-chat-region=card-thread]')) region.scrollTop = region.scrollHeight;
}

export function refresh() {
  if (typeof document === 'undefined') return;
  for (const region of document.querySelectorAll('[data-chat-region]')) {
    const kind = region.dataset.chatRegion;
    if (kind === 'thread') region.innerHTML = threadHtml();
    else if (kind === 'card-thread') region.innerHTML = threadHtml({ compact: true });
    else if (kind === 'list') region.innerHTML = listHtml();
    else if (kind === 'head') region.innerHTML = headHtml();
    if (kind === 'thread' || kind === 'card-thread') region.scrollTop = region.scrollHeight;
  }
  for (const button of document.querySelectorAll('[data-chat-form] [type=submit]')) button.disabled = chat.busy;
}
