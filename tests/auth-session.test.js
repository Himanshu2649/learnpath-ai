// Phase 10B: session storage, the auth service and account isolation (fake fetch, no server).
import test from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { createSessionStore, SESSION_KEY } from '../src/api/session.js';
import { createAuthService, formErrors } from '../src/api/auth.js';
import { KINDS } from '../src/api/errors.js';

const BASE = 'http://localhost:8000';
const ROOT = fileURLToPath(new URL('..', import.meta.url));
const token = n => `header.payload${n}.signature`;
const USER_A = { id: 'u-a', name: 'Asha', email: 'asha@example.com', role: 'learner', timezone: 'Asia/Kolkata' };
const USER_B = { id: 'u-b', name: 'Ben', email: 'ben@example.com', role: 'tutor', timezone: 'UTC' };
const profile = (name, goal = 30) => ({ goal: '', level: 'beginner', known_topics: [], weekly_minutes: 300,
  availability: { mon: 60, tue: 60, wed: 60, thu: 60, fri: 60, sat: 0, sun: 0 }, target_date: null,
  daily_goal_minutes: goal, show_practice_tasks: true, timezone: 'UTC', name, updated_at: 'x' });
const json = (status, body) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
const login = (user, n = 1) => json(200, { access_token: token(n), token_type: 'bearer', expires_in: 3600, user });

function memoryStorage() {
  const data = new Map();
  return { data, getItem: k => data.get(k) ?? null, setItem: (k, v) => data.set(k, String(v)), removeItem: k => data.delete(k) };
}

// A scripted backend: route → function(init) returning a Response (or a Promise of one).
function backend(routes) {
  const calls = [];
  const fetchImpl = async (url, init) => {
    const key = `${init.method} ${new URL(url).pathname}`;
    calls.push({ key, init, auth: init.headers.Authorization });
    const handler = routes[key];
    if (!handler) throw new Error(`unexpected ${key}`);
    return handler(init, calls.length);
  };
  return { calls, fetchImpl };
}

function setup(routes, { storage = memoryStorage(), now = () => Date.now() } = {}) {
  const session = createSessionStore({ storage, now });
  const ended = [];
  const api = backend(routes);
  const auth = createAuthService({ baseUrl: BASE, session, fetchImpl: api.fetchImpl, onSessionEnded: r => ended.push(r) });
  return { auth, session, storage, ended, api };
}

// ---------- session storage ----------

test('A session survives a page refresh (same tab storage) and never stores the password', async () => {
  const { auth, storage } = setup({ 'POST /api/auth/login': () => login(USER_A), 'GET /api/me/profile': () => json(200, profile('Asha')) });
  const result = await auth.login({ email: 'asha@example.com', password: 'correct-horse-battery' });
  assert.equal(result.settings.name, 'Asha');
  const raw = storage.data.get(SESSION_KEY);
  assert.ok(raw && !raw.includes('correct-horse-battery') && !raw.includes('password'));
  const afterRefresh = createSessionStore({ storage });            // a new page load, same tab
  assert.equal(afterRefresh.isAuthenticated, true);
  assert.equal(afterRefresh.user.email, 'asha@example.com');
  assert.equal(afterRefresh.token(), token(1));
});

test('Expired, tampered or unreadable stored sessions are discarded', () => {
  const storage = memoryStorage();
  const put = value => storage.setItem(SESSION_KEY, typeof value === 'string' ? value : JSON.stringify(value));
  for (const bad of ['not json', { token: 'abc', expiresAt: Date.now() + 1e6, user: { id: 'x' } },
    { token: token(1), expiresAt: Date.now() - 1, user: { id: 'x' } },
    { token: token(1), expiresAt: Date.now() + 10_000, user: { id: 'x' } },   // inside the 30 s margin
    { token: token(1), expiresAt: Date.now() + 1e6 }]) {
    put(bad);
    assert.equal(createSessionStore({ storage }).isAuthenticated, false, JSON.stringify(bad));
  }
  const broken = { getItem() { throw new Error('SecurityError'); }, setItem() { throw new Error('x'); }, removeItem() {} };
  assert.equal(createSessionStore({ storage: broken }).isAuthenticated, false);   // blocked storage
});

test('The token stops being sent once it expires (before the server says so)', () => {
  let clock = 1_000_000;
  const session = createSessionStore({ storage: memoryStorage(), now: () => clock });
  session.begin({ access_token: token(1), expires_in: 3600, user: USER_A });
  assert.equal(session.token(), token(1));
  clock += 3600_000 - 29_000;                                       // within the safety margin
  assert.equal(session.token(), null);
  assert.equal(session.isAuthenticated, false);
});

// ---------- login, register, errors ----------

test('Register sends the browser time zone, logs straight in and loads the profile', async () => {
  const { auth, api, session } = setup({ 'POST /api/auth/register': () => json(201, { access_token: token(1), token_type: 'bearer', expires_in: 3600, user: USER_A }),
    'GET /api/me/profile': () => json(200, profile('Asha')) });
  await auth.register({ name: ' Asha ', email: ' asha@example.com ', password: 'correct-horse-battery' });
  const body = JSON.parse(api.calls[0].init.body);
  assert.equal(body.name, 'Asha');
  assert.equal(body.email, 'asha@example.com');
  assert.ok(typeof body.timezone === 'string' && body.timezone.length > 0);
  assert.equal(api.calls[0].auth, undefined);                       // no token on register
  assert.equal(api.calls[1].auth, `Bearer ${token(1)}`);            // the profile uses the new one
  assert.equal(session.user.id, 'u-a');
});

test('Duplicate registration and wrong credentials leave you logged out with a clear error', async () => {
  const { auth, session, ended } = setup({
    'POST /api/auth/register': () => json(409, { error: { code: 'email_taken', message: 'An account with this email already exists', details: null } }),
    'POST /api/auth/login': () => json(401, { error: { code: 'unauthorized', message: 'Incorrect email or password', details: null } }) });
  await assert.rejects(auth.register({ name: 'A', email: 'asha@example.com', password: 'correct-horse-battery' }),
    err => err.kind === KINDS.CONFLICT && err.code === 'email_taken');
  await assert.rejects(auth.login({ email: 'asha@example.com', password: 'nope' }), err => err.kind === KINDS.UNAUTHORIZED);
  assert.equal(session.isAuthenticated, false);
  assert.deepEqual(ended, []);                                      // nothing to end
});

test('Restoring with a token the server rejects ends the session (expired / invalid JWT)', async () => {
  const storage = memoryStorage();
  storage.setItem(SESSION_KEY, JSON.stringify({ token: token(9), expiresAt: Date.now() + 1e6, user: USER_A }));
  const { auth, session, ended } = setup({ 'GET /api/me/profile': () => json(401, { error: { code: 'unauthorized', message: 'Token expired', details: null } }) }, { storage });
  await assert.rejects(auth.restore(), err => err.kind === KINDS.UNAUTHORIZED);
  assert.deepEqual(ended, ['expired']);
  assert.equal(session.isAuthenticated, false);
  assert.equal(storage.data.has(SESSION_KEY), false);
});

test('Backend unavailable while restoring: an error to show, still logged in, never demo data', async () => {
  const storage = memoryStorage();
  storage.setItem(SESSION_KEY, JSON.stringify({ token: token(1), expiresAt: Date.now() + 1e6, user: USER_A }));
  const { auth, session, ended } = setup({ 'GET /api/me/profile': () => { throw new TypeError('Failed to fetch'); } }, { storage });
  await assert.rejects(auth.restore(), err => err.kind === KINDS.NETWORK);
  assert.equal(session.isAuthenticated, true);                      // a retry can still work
  assert.deepEqual(ended, []);
});

test('No stored session: restore is simply "logged out" and calls nothing', async () => {
  const { auth, api } = setup({});
  assert.equal(await auth.restore(), null);
  assert.equal(api.calls.length, 0);
});

// ---------- profile ----------

test('Profile updates send the whole server profile with only the changes, and keep the new name', async () => {
  let saved = profile('Asha');
  const { auth, api, session } = setup({ 'POST /api/auth/login': () => login(USER_A), 'GET /api/me/profile': () => json(200, saved),
    'PUT /api/me/profile': init => { saved = { ...JSON.parse(init.body), updated_at: 'y' }; return json(200, saved); } });
  await auth.login({ email: 'a', password: 'b' });
  const result = await auth.updateProfile({ name: 'Asha Rao', dailyGoal: 45, level: 'Advanced' });
  const body = JSON.parse(api.calls.at(-1).init.body);
  assert.deepEqual(Object.keys(body).sort(), ['availability', 'daily_goal_minutes', 'goal', 'known_topics', 'level', 'name',
    'show_practice_tasks', 'target_date', 'timezone', 'weekly_minutes']);
  assert.deepEqual([body.name, body.daily_goal_minutes, body.level], ['Asha Rao', 45, 'advanced']);
  assert.deepEqual([result.settings.name, result.settings.dailyGoal, result.settings.level], ['Asha Rao', 45, 'Advanced']);
  assert.equal(session.user.name, 'Asha Rao');                      // the sidebar name follows
});

test('422 from the profile maps onto the Settings form fields', async () => {
  const { auth } = setup({ 'POST /api/auth/login': () => login(USER_A), 'GET /api/me/profile': () => json(200, profile('Asha')),
    'PUT /api/me/profile': () => json(422, { error: { code: 'validation_error', message: 'Invalid request', details: [
      { loc: ['body', 'daily_goal_minutes'], msg: 'Input should be less than or equal to 240', type: 'less_than_equal' },
      { loc: ['body', 'name'], msg: "Name can't be blank", type: 'value_error' }] } }) });
  await auth.login({ email: 'a', password: 'b' });
  await assert.rejects(auth.updateProfile({ dailyGoal: 999 }), err => {
    assert.deepEqual(formErrors(err), { dailyGoal: 'Input should be less than or equal to 240', name: "Name can't be blank" });
    return true;
  });
});

// ---------- logout and account isolation ----------

test('Logout forgets the token, cancels requests in flight and ignores their answers', async () => {
  let release;
  const { auth, session, storage, ended } = setup({ 'POST /api/auth/login': () => login(USER_A),
    'GET /api/me/profile': (init, n) => n === 2 ? json(200, profile('Asha'))
      : new Promise((resolve, reject) => { release = resolve; init.signal.addEventListener('abort', () => reject(new DOMException('x', 'AbortError'))); }) });
  await auth.login({ email: 'a', password: 'b' });
  const slow = auth.loadProfile();
  auth.logout();
  await assert.rejects(slow, err => err.kind === KINDS.ABORTED);
  assert.equal(session.isAuthenticated, false);
  assert.equal(session.token(), null);
  assert.equal(storage.data.has(SESSION_KEY), false);
  assert.equal(auth.profile, null);
  assert.deepEqual(ended, ['logout']);
  release?.(json(200, profile('Asha')));
});

test('Switching accounts: a late answer for account A never reaches account B', async () => {
  let releaseA;
  const { auth, session, api } = setup({
    'POST /api/auth/login': (init, n) => (JSON.parse(init.body).email === 'asha@example.com' ? login(USER_A, 1) : login(USER_B, 2)),
    'GET /api/me/profile': init => (init.headers.Authorization === `Bearer ${token(1)}`
      ? (api.calls.length === 2 ? json(200, profile('Asha')) : new Promise(resolve => { releaseA = () => resolve(json(200, profile('Asha', 99))); }))
      : json(200, profile('Ben', 20))) });
  await auth.login({ email: 'asha@example.com', password: 'x' });
  const lateA = auth.loadProfile();                                 // A's request is still out…
  const b = await auth.login({ email: 'ben@example.com', password: 'y' });   // …when B logs in
  releaseA();                                                       // the server answers A late
  await assert.rejects(lateA, err => err.kind === KINDS.ABORTED);
  assert.equal(b.settings.name, 'Ben');
  assert.equal(auth.profile.name, 'Ben');                           // A's answer was dropped
  assert.equal(auth.profile.daily_goal_minutes, 20);
  assert.equal(session.user.id, 'u-b');
});

// ---------- connected-mode workspace ----------

test('Connected mode starts empty and never reads or writes the demo localStorage data', () => {
  const script = `
    const values = new Map([['learnpath:atlas:v3', 'DEMO-DATA-UNTOUCHED']]); let writes = 0, reads = 0;
    globalThis.localStorage = { getItem: k => { reads++; return values.get(k) ?? null; }, setItem: () => { writes++; }, removeItem: () => { writes++; } };
    const store = await import('./src/store.js');
    const before = store.state.courses.length;
    store.state.settings.name = 'Asha'; const saved = store.save(); store.clearWorkspace();
    console.log(JSON.stringify({ before, saved, reads, writes, after: store.state.settings.name, demo: values.get('learnpath:atlas:v3') }));`;
  const run = spawnSync(process.execPath, ['--input-type=module', '-e', script],
    { cwd: ROOT, env: { ...process.env, VITE_API_URL: 'http://localhost:8000' }, encoding: 'utf8' });
  assert.equal(run.status, 0, run.stderr);
  assert.deepEqual(JSON.parse(run.stdout.trim().split('\n').at(-1)),
    { before: 0, saved: true, reads: 0, writes: 0, after: '', demo: 'DEMO-DATA-UNTOUCHED' });
});

test('Demo mode is unchanged: seeded workspace from localStorage, saved back to it', () => {
  const script = `
    const values = new Map(); globalThis.localStorage = { getItem: k => values.get(k) ?? null, setItem: (k, v) => values.set(k, v), removeItem: k => values.delete(k) };
    const store = await import('./src/store.js'); const { isConnected } = await import('./src/api/config.js');
    console.log(JSON.stringify({ connected: isConnected(), courses: store.state.courses.length, saved: store.save(), stored: values.has('learnpath:atlas:v3') }));`;
  const env = { ...process.env }; delete env.VITE_API_URL;
  const run = spawnSync(process.execPath, ['--input-type=module', '-e', script], { cwd: ROOT, env, encoding: 'utf8' });
  assert.equal(run.status, 0, run.stderr);
  assert.deepEqual(JSON.parse(run.stdout.trim().split('\n').at(-1)), { connected: false, courses: 3, saved: true, stored: true });
});

test('Too many login attempts: a 429 becomes a clear wait message, and you stay logged out', async () => {
  const { auth, session } = setup({ 'POST /api/auth/login': () => new Response(JSON.stringify({ error: {
    code: 'rate_limited', message: 'Too many login attempts. Please wait and try again.', details: { retry_after_seconds: 840 } } }),
  { status: 429, headers: { 'Content-Type': 'application/json', 'Retry-After': '840' } }) });
  await assert.rejects(auth.login({ email: 'asha@example.com', password: 'x' }), err => {
    assert.equal(err.kind, KINDS.RATE_LIMITED);
    assert.equal(err.retryAfter, 840);
    assert.equal(err.userMessage, 'Too many login attempts. Please wait about 14 minutes and try again.');
    return true;
  });
  assert.equal(session.isAuthenticated, false);
});

// ---------- Phase A: download / delete your account ----------

test('Download my data: GET /api/me/export with the token; the JSON comes back as is', async () => {
  const exported = { format: 'learnpath-account-export', version: 1, account: { email: USER_A.email }, courses: [] };
  const { auth, api } = setup({ 'POST /api/auth/login': () => login(USER_A), 'GET /api/me/profile': () => json(200, profile('Asha')),
    'GET /api/me/export': () => json(200, exported) });
  await auth.login({ email: USER_A.email, password: 'correct-horse-battery' });
  assert.deepEqual(await auth.exportAccount(), exported);
  assert.equal(api.calls.at(-1).auth, `Bearer ${token(1)}`);
});

test('Delete my account: the password goes in the body; success ends the session as "deleted"', async () => {
  let sent;
  const { auth, session, ended } = setup({ 'POST /api/auth/login': () => login(USER_A), 'GET /api/me/profile': () => json(200, profile('Asha')),
    'DELETE /api/me': init => { sent = JSON.parse(init.body); return new Response(null, { status: 204 }); } });
  await auth.login({ email: USER_A.email, password: 'correct-horse-battery' });
  await auth.deleteAccount('correct-horse-battery');
  assert.deepEqual(sent, { password: 'correct-horse-battery' });
  assert.deepEqual(ended, ['deleted']);
  assert.equal(session.isAuthenticated, false);
  assert.equal(session.token(), null);
});

test('Delete with a wrong password: a field error on password, and you stay logged in', async () => {
  const { auth, session, ended } = setup({ 'POST /api/auth/login': () => login(USER_A), 'GET /api/me/profile': () => json(200, profile('Asha')),
    'DELETE /api/me': () => json(422, { error: { code: 'validation_error', message: 'Incorrect password',
      details: [{ loc: ['body', 'password'], msg: 'Incorrect password', type: 'wrong_password' }] } }) });
  await auth.login({ email: USER_A.email, password: 'correct-horse-battery' });
  await assert.rejects(auth.deleteAccount('nope'), error => formErrors(error, { password: 'password' }).password === 'Incorrect password');
  assert.deepEqual(ended, []);
  assert.equal(session.isAuthenticated, true);
});
