// Production blocker B1: a free backend instance sleeps; its first answer took ≈ 28 s on staging,
// longer than the 20 s for ordinary requests. Login/register wait longer, a registration whose
// answer never arrived can be retried safely, and the app wakes the server on load.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createSessionStore } from '../src/api/session.js';
import { createAuthService, AUTH_TIMEOUT_MS } from '../src/api/auth.js';
import { createClient, checkHealth, DEFAULT_TIMEOUT_MS } from '../src/api/client.js';
import { KINDS } from '../src/api/errors.js';

const BASE = 'http://localhost:8000';
const json = (status, body) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
const USER = { id: 'u-1', name: 'Asha', email: 'asha@example.com', role: 'learner', timezone: 'UTC' };
const tokenResponse = () => json(200, { access_token: 'h.p.s', token_type: 'bearer', expires_in: 3600, user: USER });
const profile = { goal: '', level: 'beginner', known_topics: [], weekly_minutes: 300, availability: { mon: 60, tue: 60, wed: 60, thu: 60, fri: 60, sat: 0, sun: 0 },
  target_date: null, daily_goal_minutes: 30, show_practice_tasks: true, timezone: 'UTC', name: 'Asha', updated_at: 'x' };
const taken = () => json(409, { error: { code: 'email_taken', message: 'An account with this email already exists', details: null } });
const wrong = () => json(401, { error: { code: 'unauthorized', message: 'Incorrect email or password', details: null } });

function setup(script) {
  const calls = [];
  const fetchImpl = async (url, init) => {
    const key = `${init.method} ${new URL(url).pathname}`;
    calls.push(key);
    const next = script[key]?.shift();
    if (!next) throw new Error(`unexpected ${key}`);
    return next(init);
  };
  const storage = { data: new Map(), getItem(k) { return this.data.get(k) ?? null; }, setItem(k, v) { this.data.set(k, String(v)); }, removeItem(k) { this.data.delete(k); } };
  const auth = createAuthService({ baseUrl: BASE, session: createSessionStore({ storage }), fetchImpl });
  return { auth, calls };
}
const networkDrop = () => { throw new TypeError('fetch failed'); };   // the answer never arrived
const creds = { name: 'Asha', email: 'Asha@Example.com', password: 'correct-horse-battery' };

// The timers the request client starts, to see the timeout without waiting for it.
async function delaysDuring(run) {
  const real = globalThis.setTimeout, delays = [];
  globalThis.setTimeout = (fn, ms, ...rest) => { delays.push(ms); return real(fn, ms, ...rest); };   // the client clears it on the instant answer
  try { await run(); } catch { /* the request's own outcome isn't the point here */ } finally { globalThis.setTimeout = real; }
  return delays;
}

test('Login and register wait long enough for a cold start (60 s, not the ordinary 20 s)', async () => {
  assert.equal(DEFAULT_TIMEOUT_MS, 20_000);
  assert.ok(AUTH_TIMEOUT_MS >= 45_000, 'longer than the ≈ 28 s cold start plus database wake-up');
  for (const [name, run] of [['register', a => a.register(creds)], ['login', a => a.login(creds)]]) {
    const { auth } = setup({ 'POST /api/auth/register': [() => tokenResponse()], 'POST /api/auth/login': [() => tokenResponse()], 'GET /api/me/profile': [() => json(200, profile)] });
    const delays = await delaysDuring(() => run(auth));
    assert.ok(delays.includes(AUTH_TIMEOUT_MS), `${name} uses AUTH_TIMEOUT_MS, saw ${delays}`);
  }
});

test('A registration whose answer was lost can be retried: "already taken" + the same password logs in', async () => {
  const { auth, calls } = setup({
    'POST /api/auth/register': [networkDrop, () => taken()],
    'POST /api/auth/login': [() => tokenResponse()],
    'GET /api/me/profile': [() => json(200, profile)],
  });
  await assert.rejects(auth.register(creds), e => e.kind === KINDS.NETWORK);
  const result = await auth.register({ ...creds, email: '  asha@example.com ' });     // same address, other spelling
  assert.equal(result.user.email, USER.email);
  assert.deepEqual(calls, ['POST /api/auth/register', 'POST /api/auth/register', 'POST /api/auth/login', 'GET /api/me/profile']);
  assert.equal(auth.session.isAuthenticated, true);
});

test('If that login fails, the learner sees "already taken", not a login error; nothing else is revealed', async () => {
  const { auth, calls } = setup({ 'POST /api/auth/register': [networkDrop, () => taken()], 'POST /api/auth/login': [() => wrong()] });
  await assert.rejects(auth.register(creds));
  await assert.rejects(auth.register(creds), e => e.code === 'email_taken');
  assert.deepEqual(calls, ['POST /api/auth/register', 'POST /api/auth/register', 'POST /api/auth/login']);
  assert.equal(auth.session.isAuthenticated, false);
});

test('Without an earlier lost answer, or for another email, "already taken" never triggers a login', async () => {
  const plain = setup({ 'POST /api/auth/register': [() => taken()] });
  await assert.rejects(plain.auth.register(creds), e => e.code === 'email_taken');
  assert.deepEqual(plain.calls, ['POST /api/auth/register']);
  const other = setup({ 'POST /api/auth/register': [networkDrop, () => taken()] });
  await assert.rejects(other.auth.register(creds));
  await assert.rejects(other.auth.register({ ...creds, email: 'someone-else@example.com' }), e => e.code === 'email_taken');
  assert.deepEqual(other.calls, ['POST /api/auth/register', 'POST /api/auth/register']);
});

test('The health check keeps its 5 s default and accepts a longer wake-up timeout', async () => {
  const client = createClient({ baseUrl: BASE, fetchImpl: async () => json(200, { status: 'ok', ai: 'mock' }) });
  assert.ok((await delaysDuring(() => checkHealth(client))).includes(5_000));
  assert.ok((await delaysDuring(() => checkHealth(client, { timeout: 90_000 }))).includes(90_000));
});

test('The app wakes the backend on load and allows one login/register request at a time', () => {
  const app = readFileSync(new URL('../src/app.js', import.meta.url), 'utf8');
  assert.match(app, /async function boot\(\)\{[^\n]*\n\s*checkHealth\(auth\.client,\{timeout:90_000\}\)\.catch\(\(\)=>\{\}\);/);
  assert.match(app, /async function submitAuth\(form,register\)\{if\(authInFlight\)return;/);
  assert.match(app, /finally\{clearTimeout\(slow\);authInFlight=false;\}/);
});
