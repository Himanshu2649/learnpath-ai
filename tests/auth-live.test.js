// Phase 10B live check: accounts, sessions and the profile against a REAL local FastAPI.
// Skipped unless LEARNPATH_LIVE_API is set. Use a throwaway database: it registers users.
//
//   LEARNPATH_LIVE_API=http://localhost:8010 LEARNPATH_LIVE_JWT_SECRET=<that server's secret> \
//     node --test tests/auth-live.test.js
//
// LEARNPATH_LIVE_JWT_SECRET is the THROWAWAY test server's secret (generated for the run), used
// only to sign a genuinely expired token. Never use the real backend/.env secret here.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createHmac } from 'node:crypto';
import { createSessionStore, SESSION_KEY } from '../src/api/session.js';
import { createAuthService } from '../src/api/auth.js';
import { createClient } from '../src/api/client.js';
import { KINDS } from '../src/api/errors.js';

const BASE = process.env.LEARNPATH_LIVE_API;
const SECRET = process.env.LEARNPATH_LIVE_JWT_SECRET;
const skip = !BASE && 'set LEARNPATH_LIVE_API to run against a local backend';
const run = `${Date.now()}-${Math.random().toString(16).slice(2, 8)}`;
const PASSWORD = 'correct-horse-battery';
const emailOf = who => `${who}-${run}@example.com`;

function tab() {                           // one browser tab: its own sessionStorage
  const data = new Map();
  const storage = { data, getItem: k => data.get(k) ?? null, setItem: (k, v) => data.set(k, String(v)), removeItem: k => data.delete(k) };
  return storage;
}
function app(storage = tab()) {             // what app.js builds on page load
  const session = createSessionStore({ storage });
  const ended = [];
  const auth = createAuthService({ baseUrl: BASE, session, onSessionEnded: r => ended.push(r) });
  return { auth, session, storage, ended };
}
const b64url = value => Buffer.from(JSON.stringify(value)).toString('base64url');
function signJwt(payload) {
  const head = `${b64url({ alg: 'HS256', typ: 'JWT' })}.${b64url(payload)}`;
  return `${head}.${createHmac('sha256', SECRET).update(head).digest('base64url')}`;
}
const storedSession = (storage, tokenValue, user) => storage.setItem(SESSION_KEY,
  JSON.stringify({ token: tokenValue, expiresAt: Date.now() + 3_600_000, user }));

let asha;                                    // { auth, session, storage, user }

test('Registration logs straight in and loads the new profile', { skip }, async () => {
  asha = app();
  const result = await asha.auth.register({ name: 'Asha Live', email: emailOf('asha'), password: PASSWORD });
  assert.equal(result.user.email, emailOf('asha'));
  assert.equal(result.settings.name, 'Asha Live');
  assert.equal(result.settings.dailyGoal, 30);                    // PRD default
  assert.ok(!asha.storage.data.get(SESSION_KEY).includes(PASSWORD));
});

test('Login works; duplicate registration and wrong passwords are refused', { skip }, async () => {
  const other = app();
  await assert.rejects(other.auth.register({ name: 'Copy', email: emailOf('asha'), password: PASSWORD }),
    err => err.kind === KINDS.CONFLICT && err.code === 'email_taken');
  await assert.rejects(other.auth.login({ email: emailOf('asha'), password: 'wrong-password' }),
    err => err.kind === KINDS.UNAUTHORIZED && err.message === 'Incorrect email or password');
  await assert.rejects(other.auth.login({ email: emailOf('nobody'), password: PASSWORD }),
    err => err.kind === KINDS.UNAUTHORIZED && err.message === 'Incorrect email or password');  // same answer
  assert.equal(other.session.isAuthenticated, false);
  const result = await other.auth.login({ email: emailOf('asha').toUpperCase(), password: PASSWORD });
  assert.equal(result.user.id, asha.session.user.id);
});

test('Protected functionality without a token is refused by the server', { skip }, async () => {
  const anonymous = createClient({ baseUrl: BASE, getRetries: 0 });
  for (const path of ['/api/me/profile', '/api/courses', '/api/progress/summary', '/api/study-plans']) {
    await assert.rejects(anonymous.get(path), err => err.kind === KINDS.UNAUTHORIZED, path);
  }
  await assert.rejects(anonymous.post('/api/courses', { title: 'Sneaky' }), err => err.kind === KINDS.UNAUTHORIZED);
});

test('Display name, preferences and daily goal persist across a page refresh', { skip }, async () => {
  const saved = await asha.auth.updateProfile({ name: 'Asha Rao', dailyGoal: 45, level: 'Intermediate',
    weeklyHours: 6.5, showPracticeTasks: false });
  assert.deepEqual([saved.settings.name, saved.settings.dailyGoal, saved.settings.level, saved.settings.weeklyHours,
    saved.settings.showPracticeTasks], ['Asha Rao', 45, 'Intermediate', 6.5, false]);
  const refreshed = app(asha.storage);                            // same tab, new page load
  const restored = await refreshed.auth.restore();
  assert.deepEqual([restored.settings.name, restored.settings.dailyGoal, restored.settings.level,
    restored.settings.weeklyHours, restored.settings.showPracticeTasks], ['Asha Rao', 45, 'Intermediate', 6.5, false]);
  assert.equal(refreshed.session.user.name, 'Asha Rao');
  asha = { ...refreshed };
});

test('Invalid values are rejected with field errors and nothing changes', { skip }, async () => {
  await assert.rejects(asha.auth.updateProfile({ dailyGoal: 5 }), err => err.kind === KINDS.VALIDATION
    && typeof err.fieldErrors.daily_goal_minutes === 'string');
  await assert.rejects(asha.auth.updateProfile({ name: '   ' }), err => err.kind === KINDS.VALIDATION);
  const again = await asha.auth.loadProfile();
  assert.equal(again.settings.dailyGoal, 45);
  assert.equal(again.settings.name, 'Asha Rao');
});

test('A tampered token is rejected and ends the session', { skip }, async () => {
  const storage = tab();
  const [h, p, s] = asha.session.token().split('.');
  storedSession(storage, `${h}.${p}.${s.slice(0, -4)}AAAA`, asha.session.user);
  const victim = app(storage);
  await assert.rejects(victim.auth.restore(), err => err.kind === KINDS.UNAUTHORIZED);
  assert.deepEqual(victim.ended, ['expired']);
  assert.equal(storage.data.has(SESSION_KEY), false);
});

test('A genuinely expired token is rejected and ends the session', { skip: skip || (!SECRET && 'needs LEARNPATH_LIVE_JWT_SECRET') }, async () => {
  const past = Math.floor(Date.now() / 1000) - 120;
  const expired = signJwt({ sub: asha.session.user.id, role: 'learner', iat: past - 3600, exp: past, type: 'access' });
  const storage = tab();
  storedSession(storage, expired, asha.session.user);             // the browser still thinks it's fine
  const stale = app(storage);
  await assert.rejects(stale.auth.restore(), err => err.kind === KINDS.UNAUTHORIZED);
  assert.deepEqual(stale.ended, ['expired']);
  const valid = signJwt({ sub: asha.session.user.id, role: 'learner', iat: past, exp: past + 7200, type: 'access' });
  storedSession(storage, valid, asha.session.user);               // control: same signature method works
  assert.equal((await app(storage).auth.restore()).user.id, asha.session.user.id);
});

test('Switching accounts in the same tab shows only the new account\'s data', { skip }, async () => {
  const shared = asha.storage;
  const first = app(shared);
  await first.auth.restore();
  const course = await first.auth.client.post('/api/courses', { title: 'Asha private course' });
  first.auth.logout();
  assert.equal(first.session.token(), null);
  assert.equal(shared.data.has(SESSION_KEY), false);
  const ben = app(shared);                                         // Ben logs in on the same tab
  const result = await ben.auth.register({ name: 'Ben Live', email: emailOf('ben'), password: PASSWORD });
  assert.equal(result.settings.name, 'Ben Live');
  assert.equal(result.settings.dailyGoal, 30);                    // not Asha's 45
  const bens = await ben.auth.client.get('/api/courses');
  assert.equal(bens.some(c => c.id === course.id), false);         // Asha's course isn't visible
  await assert.rejects(ben.auth.client.get(`/api/courses/${course.id}`), err => err.kind === KINDS.NOT_FOUND);
});

test('After logout the app has no token to send', { skip }, async () => {
  const someone = app();
  await someone.auth.login({ email: emailOf('asha'), password: PASSWORD });
  someone.auth.logout();
  await assert.rejects(someone.auth.client.get('/api/me/profile'), err => err.kind === KINDS.UNAUTHORIZED);
});

test('Backend unavailable: a network error to show, never a silent demo', { skip }, async () => {
  const storage = tab();
  storedSession(storage, 'a.b.c', { id: 'x', name: 'X', email: 'x@example.com', role: 'learner', timezone: 'UTC' });
  const session = createSessionStore({ storage });
  const auth = createAuthService({ baseUrl: 'http://127.0.0.1:9', session });
  await assert.rejects(auth.restore(), err => err.kind === KINDS.NETWORK);
  await assert.rejects(createAuthService({ baseUrl: 'http://127.0.0.1:9', session: createSessionStore({ storage: tab() }) })
    .login({ email: 'a@example.com', password: 'x' }), err => err.kind === KINDS.NETWORK);
});

test('Repeated failed logins hit the server limit; the 429 reaches the UI as a wait message', { skip }, async () => {
  const target = app();
  await target.auth.register({ name: 'Limit Live', email: emailOf('limit'), password: PASSWORD });
  target.auth.logout();
  for (let i = 0; i < 5; i++) {
    await assert.rejects(target.auth.login({ email: emailOf('limit'), password: 'wrong-password' }),
      err => err.kind === KINDS.UNAUTHORIZED);
  }
  await assert.rejects(target.auth.login({ email: emailOf('limit'), password: PASSWORD }), err => {
    assert.equal(err.kind, KINDS.RATE_LIMITED);
    assert.ok(err.retryAfter > 800 && err.retryAfter <= 900, String(err.retryAfter));
    assert.match(err.userMessage, /^Too many login attempts\. Please wait about 1[45] minutes/);
    return true;
  });
  assert.equal(target.session.isAuthenticated, false);
});

test('Download my data, then delete the account: wrong password keeps it, right one removes it', { skip }, async () => {
  const a = app();
  await a.auth.register({ name: 'Leaving', email: emailOf('leaving'), password: PASSWORD });
  const exported = await a.auth.exportAccount();
  assert.equal(exported.format, 'learnpath-account-export');
  assert.equal(exported.account.email, emailOf('leaving'));
  assert.equal(JSON.stringify(exported).includes('argon2'), false);

  await assert.rejects(a.auth.deleteAccount('not-the-password'),
    err => err.kind === KINDS.VALIDATION && err.fieldErrors.password === 'Incorrect password');
  assert.equal(a.session.isAuthenticated, true);

  const token = a.session.token();
  await a.auth.deleteAccount(PASSWORD);
  assert.deepEqual(a.ended, ['deleted']);
  const stale = createClient({ baseUrl: BASE, getToken: () => token });
  await assert.rejects(stale.get('/api/me/profile'), err => err.kind === KINDS.UNAUTHORIZED);
  await assert.rejects(app().auth.login({ email: emailOf('leaving'), password: PASSWORD }), err => err.kind === KINDS.UNAUTHORIZED);
});
