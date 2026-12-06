// Phase 4: password reset in the frontend — service requests and the views (no server).
import test from 'node:test';
import assert from 'node:assert/strict';
import { createSessionStore } from '../src/api/session.js';
import { createAuthService } from '../src/api/auth.js';
import { authView, forgotView, resetView } from '../src/auth-views.js';

const json = (status, body) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
const USER = { id: 'u1', name: 'Asha', email: 'a@example.com', role: 'learner', timezone: 'UTC' };
function setup(routes) {
  const calls = [], data = new Map();
  const storage = { getItem: k => data.get(k) ?? null, setItem: (k, v) => data.set(k, v), removeItem: k => data.delete(k) };
  const fetchImpl = async (url, init) => { const key = `${init.method} ${new URL(url).pathname}`; calls.push({ key, body: init.body && JSON.parse(init.body), auth: init.headers?.Authorization ?? new Headers(init.headers).get('Authorization') }); return routes[key](); };
  const session = createSessionStore({ storage });
  return { auth: createAuthService({ baseUrl: 'http://x', session, fetchImpl }), calls, session };
}

test('Forgot password sends only the email, without a token, and returns the server’s message', async () => {
  const { auth, calls } = setup({ 'POST /api/auth/forgot-password': () => json(202, { message: 'If an account exists…' }) });
  assert.equal(await auth.forgotPassword('  a@example.com '), 'If an account exists…');
  assert.deepEqual(calls[0].body, { email: 'a@example.com' });
  assert.equal(calls[0].auth, null);
});

test('Reset sends token + password and signs this tab in', async () => {
  const { auth, calls, session } = setup({
    'POST /api/auth/reset-password': () => json(200, { access_token: 'h.p.s', token_type: 'bearer', expires_in: 3600, user: USER }),
    'GET /api/me/profile': () => json(200, { goal: '', level: 'beginner', known_topics: [], weekly_hours: 5, daily_goal_minutes: 30, timezone: 'UTC' }),
  });
  await auth.resetPassword({ token: 't'.repeat(43), password: 'new-password-1' });
  assert.deepEqual(calls[0].body, { token: 't'.repeat(43), password: 'new-password-1' });
  assert.equal(session.isAuthenticated, true);
});

test('Errors keep their code (unavailable, invalid link)', async () => {
  const err = (s, code) => () => json(s, { error: { code, message: code, details: null } });
  const { auth } = setup({ 'POST /api/auth/forgot-password': err(503, 'password_reset_unavailable'), 'POST /api/auth/reset-password': err(400, 'invalid_reset_token') });
  await assert.rejects(auth.forgotPassword('a@example.com'), e => e.code === 'password_reset_unavailable');
  await assert.rejects(auth.resetPassword({ token: 'x'.repeat(43), password: 'longenough' }), e => e.code === 'invalid_reset_token');
});

test('Views: link from log in, labelled fields, confirmation, missing-token state', () => {
  assert.match(authView('login'), /href="#\/forgot-password">Forgot your password\?/);
  assert.doesNotMatch(authView('register'), /Forgot your password/);
  const ask = forgotView();
  assert.match(ask, /id="forgot-form"/); assert.match(ask, /<label for="email"/);
  assert.match(forgotView({ sent: 'If an account exists <b>' }), /role="status"[\s\S]*If an account exists &lt;b&gt;/);   // escaped
  const reset = resetView();
  assert.match(reset, /id="reset-form"/); assert.match(reset, /autocomplete="new-password"/);
  assert.match(reset, /<label for="confirm"/);
  assert.match(resetView({ hasToken: false }), /href="#\/forgot-password"/);
});
