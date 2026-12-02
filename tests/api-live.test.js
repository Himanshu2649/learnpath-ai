// Phase 10A live check: the client against a REAL local FastAPI backend.
// Skipped unless LEARNPATH_LIVE_API is set, so `npm test` never needs a server. Run it against a
// throwaway database only (it registers users):
//
//   LEARNPATH_LIVE_API=http://localhost:8010 node --test tests/api-live.test.js
//
// (see docs/phase-10-progress.md "How to test 10A yourself").
import test from 'node:test';
import assert from 'node:assert/strict';
import { createClient, checkHealth } from '../src/api/client.js';
import { KINDS } from '../src/api/errors.js';
import * as M from '../src/api/mappers.js';
import { validateState } from '../src/domain.js';
import { createSeed } from '../src/data.js';

const BASE = process.env.LEARNPATH_LIVE_API;
const skip = !BASE && 'set LEARNPATH_LIVE_API to run against a local backend';
const FRONTEND_ORIGIN = 'http://localhost:5173';
const unique = `${Date.now()}-${Math.random().toString(16).slice(2, 8)}`;

let token = null;
let unauthorizedCalls = 0;
const client = BASE && createClient({ baseUrl: BASE, getToken: () => token, onUnauthorized: () => { unauthorizedCalls++; } });

test('The backend is reachable', { skip }, async () => {
  const health = await checkHealth(client);
  assert.equal(health.status, 'ok');
  assert.ok(['groq', 'mock'].includes(health.ai), `"ai" reports the active provider, got ${health.ai}`);   // since 6f04455
  assert.ok(/^([0-9a-f]{7}|unknown)$/.test(health.commit), `"commit" is a short hash or unknown, got ${health.commit}`);
  assert.deepEqual(Object.keys(health).sort(), ['ai', 'commit', 'status']);                                 // nothing else exposed
});

test('CORS lets the Vite dev server call the API, and nobody else', { skip }, async () => {
  const preflight = origin => fetch(`${BASE}/api/courses`, { method: 'OPTIONS', headers: {
    Origin: origin, 'Access-Control-Request-Method': 'POST',
    'Access-Control-Request-Headers': 'authorization,content-type' } });
  const allowed = await preflight(FRONTEND_ORIGIN);
  assert.equal(allowed.headers.get('access-control-allow-origin'), FRONTEND_ORIGIN);
  assert.match(allowed.headers.get('access-control-allow-headers') || '', /authorization/i);
  const other = await preflight('https://evil.example');
  assert.equal(other.headers.get('access-control-allow-origin'), null);
});

test('Register → profile → update: real responses map into the frontend state shape', { skip }, async () => {
  const session = await client.post('/api/auth/register', {
    name: 'Live Test', email: `live-${unique}@example.com`, password: 'correct-horse-battery' }, { auth: false });
  assert.equal(session.token_type, 'bearer');
  token = session.access_token;
  const profile = await client.get('/api/me/profile');
  const settings = M.toFrontendSettings(profile, session.user);
  assert.ok(validateState({ ...createSeed(), settings }));
  const updated = await client.put('/api/me/profile', M.toProfileUpdateBody(profile, { dailyGoal: 45, name: 'Live Renamed' }));
  assert.equal(updated.daily_goal_minutes, 45);
  assert.equal(updated.name, 'Live Renamed');
});

test('A course created from form values comes back in the shape the views render', { skip }, async () => {
  const created = await client.post('/api/courses', M.toCourseBody({
    title: 'Live JavaScript', subject: 'Web development', description: 'From the live test', difficulty: 'Intermediate' }));
  const course = M.toFrontendCourse(created, 'UTC');
  assert.equal(course.difficulty, 'Intermediate');
  assert.ok(['sage', 'lavender', 'peach'].includes(course.color));
  assert.deepEqual(course.modules, []);
  assert.ok(validateState({ ...createSeed(), courses: [course] }));
  assert.equal((await client.delete(`/api/courses/${course.id}`)), null);   // 204
});

test('Real error responses become the right ApiError kinds', { skip }, async () => {
  await assert.rejects(client.get('/api/courses/00000000-0000-0000-0000-000000000000'),
    err => err.kind === KINDS.NOT_FOUND && err.status === 404);
  await assert.rejects(client.post('/api/courses', { title: '' }),
    err => err.kind === KINDS.VALIDATION && typeof err.fieldErrors.title === 'string');
  await assert.rejects(client.post('/api/auth/register', {
    name: 'Again', email: `live-${unique}@example.com`, password: 'correct-horse-battery' }, { auth: false }),
  err => err.kind === KINDS.CONFLICT && err.status === 409);
  const before = unauthorizedCalls;
  const saved = token;
  token = 'not-a-real-token';
  await assert.rejects(client.get('/api/me/profile'), err => err.kind === KINDS.UNAUTHORIZED);
  assert.equal(unauthorizedCalls, before + 1);
  token = saved;
});

test('A backend that is down is a network error, not a crash', { skip }, async () => {
  const down = createClient({ baseUrl: 'http://127.0.0.1:9', getRetries: 0 });
  await assert.rejects(checkHealth(down), err => err.kind === KINDS.NETWORK);
});
