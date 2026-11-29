// Phase 10A: the HTTP client, config and errors, with a scripted fake fetch (no network).
import test from 'node:test';
import assert from 'node:assert/strict';
import { createClient, buildUrl, checkHealth } from '../src/api/client.js';
import { ApiError, KINDS, kindForStatus } from '../src/api/errors.js';
import { resolveApiConfig, MODES, apiConfig } from '../src/api/config.js';

const BASE = 'http://localhost:8000';

// A fake fetch that records calls and answers from a list of scripted responses.
function fakeFetch(...answers) {
  const calls = [];
  const impl = async (url, init) => {
    calls.push({ url, ...init, headers: { ...init.headers } });
    const next = answers.length > 1 ? answers.shift() : answers[0];
    if (typeof next === 'function') return next(url, init);
    if (next instanceof Error) throw next;
    return next;
  };
  impl.calls = calls;
  return impl;
}
const json = (status, body, headers = {}) => new Response(body === undefined ? null : JSON.stringify(body), {
  status, headers: { 'Content-Type': 'application/json', ...headers } });
const backendError = (status, code, message, details = null) => json(status, { error: { code, message, details } });

// ---------- configuration ----------

test('Demo mode is the default; a valid URL switches to connected mode', () => {
  assert.equal(resolveApiConfig(undefined).mode, MODES.DEMO);
  assert.equal(resolveApiConfig('   ').mode, MODES.DEMO);
  const connected = resolveApiConfig(' http://localhost:8000/// ');
  assert.deepEqual({ ...connected }, { mode: MODES.CONNECTED, baseUrl: 'http://localhost:8000', problem: '' });
  assert.equal(resolveApiConfig('https://api.example.com/').baseUrl, 'https://api.example.com');
  assert.equal(apiConfig.mode, MODES.DEMO);            // tests run without VITE_API_URL
});

test('Unsafe or broken API URLs keep the demo and explain why', () => {
  for (const bad of ['not a url', 'ftp://x.org', 'javascript:alert(1)', 'http://user:pass@x.org',
    'http://x.org/?token=abc', 'http://x.org/#frag']) {
    const config = resolveApiConfig(bad);
    assert.equal(config.mode, MODES.DEMO, bad);
    assert.ok(config.problem, bad);
  }
});

test('URLs are built from absolute /api/ paths only, with empty query values dropped', () => {
  assert.equal(buildUrl(BASE, '/api/courses', { q: 'js & css', level: undefined, status: '' }),
    'http://localhost:8000/api/courses?q=js+%26+css');
  assert.throws(() => buildUrl(BASE, 'https://evil.example/api/x'), /must start with \/api\//);
  assert.throws(() => buildUrl(BASE, '/admin'), /must start with \/api\//);
});

// ---------- successful requests ----------

test('JSON requests send the bearer token, a JSON body and parse the JSON answer', async () => {
  const fetchImpl = fakeFetch(json(201, { id: 'c1', title: 'JS' }));
  const client = createClient({ baseUrl: BASE, fetchImpl, getToken: () => 'tok123' });
  const course = await client.post('/api/courses', { title: 'JS' });
  assert.deepEqual(course, { id: 'c1', title: 'JS' });
  const [call] = fetchImpl.calls;
  assert.equal(call.url, 'http://localhost:8000/api/courses');
  assert.equal(call.method, 'POST');
  assert.equal(call.headers.Authorization, 'Bearer tok123');
  assert.equal(call.headers['Content-Type'], 'application/json');
  assert.equal(call.body, '{"title":"JS"}');
  assert.equal(call.credentials, 'omit');
});

test('No token means no Authorization header; 204 returns null', async () => {
  const fetchImpl = fakeFetch(new Response(null, { status: 204 }));
  const client = createClient({ baseUrl: BASE, fetchImpl });
  assert.equal(await client.delete('/api/courses/c1'), null);
  assert.equal(fetchImpl.calls[0].headers.Authorization, undefined);
  assert.equal(fetchImpl.calls[0].body, undefined);
});

test('The health check never sends the token', async () => {
  const fetchImpl = fakeFetch(json(200, { status: 'ok' }));
  const client = createClient({ baseUrl: BASE, fetchImpl, getToken: () => 'tok' });
  assert.deepEqual(await checkHealth(client), { status: 'ok' });
  assert.equal(fetchImpl.calls[0].headers.Authorization, undefined);
});

// ---------- every error kind the screens handle ----------

test('Backend errors keep their code, message and details', async () => {
  const cases = [
    [401, 'unauthorized', KINDS.UNAUTHORIZED],
    [403, 'forbidden', KINDS.FORBIDDEN],
    [404, 'not_found', KINDS.NOT_FOUND],
    [409, 'confirmation_required', KINDS.CONFLICT],
  ];
  for (const [status, code, kind] of cases) {
    const client = createClient({ baseUrl: BASE, fetchImpl: fakeFetch(backendError(status, code, `msg ${status}`)) });
    await assert.rejects(client.get('/api/courses/x'), err => {
      assert.ok(err instanceof ApiError);
      assert.equal(err.kind, kind); assert.equal(err.status, status); assert.equal(err.code, code);
      assert.equal(err.userMessage, `msg ${status}`);
      return true;
    });
  }
});

test('422 details become field errors for the existing inline-error UI', async () => {
  const details = [
    { loc: ['body', 'title'], msg: 'String should have at least 1 character', type: 'string_too_short' },
    { loc: ['body', 'videos', 0, 'url'], msg: 'Only YouTube and Vimeo', type: 'invalid_video_url' },
    { loc: ['body', 'title'], msg: 'second message ignored', type: 'x' },
  ];
  const client = createClient({ baseUrl: BASE, fetchImpl: fakeFetch(backendError(422, 'validation_error', 'Invalid request', details)) });
  await assert.rejects(client.post('/api/courses', {}), err => {
    assert.equal(err.kind, KINDS.VALIDATION);
    assert.deepEqual(err.fieldErrors, { title: 'String should have at least 1 character', url: 'Only YouTube and Vimeo' });
    return true;
  });
});

test('429 reports how long to wait (details first, then the Retry-After header)', async () => {
  let client = createClient({ baseUrl: BASE, fetchImpl: fakeFetch(backendError(429, 'rate_limited', 'Too many', { retry_after_seconds: 12.2 })) });
  await assert.rejects(client.post('/api/x/generate', {}), err => err.kind === KINDS.RATE_LIMITED && err.retryAfter === 13
    && err.userMessage === 'Please wait 13 seconds and try again.');
  client = createClient({ baseUrl: BASE, fetchImpl: fakeFetch(json(429, { error: { code: 'rate_limited', message: 'x' } }, { 'Retry-After': '7' })) });
  await assert.rejects(client.post('/api/x', {}), err => err.retryAfter === 7);
});

test('502 and non-JSON error pages become a friendly "unavailable" error', async () => {
  const html = new Response('<html>Bad gateway</html>', { status: 502, headers: { 'Content-Type': 'text/html' } });
  const client = createClient({ baseUrl: BASE, fetchImpl: fakeFetch(html) });
  await assert.rejects(client.get('/api/courses'), err => err.kind === KINDS.UNAVAILABLE && err.status === 502
    && /having trouble/.test(err.userMessage));
  const leaky = createClient({ baseUrl: BASE, fetchImpl: fakeFetch(backendError(500, 'internal_error', 'Traceback: secret detail')) });
  await assert.rejects(leaky.get('/api/courses'), err => err.kind === KINDS.SERVER && !/Traceback/.test(err.userMessage));
});

test('A 2xx answer that is not JSON is reported, not silently accepted', async () => {
  const client = createClient({ baseUrl: BASE, fetchImpl: fakeFetch(new Response('<html>', { status: 200 })) });
  await assert.rejects(client.get('/api/courses'), err => err.kind === KINDS.UNEXPECTED);
});

test('A rejected token tells the app the session is over; a wrong password does not', async () => {
  let ended = 0;
  const client = createClient({ baseUrl: BASE,
    fetchImpl: fakeFetch(backendError(401, 'unauthorized', 'Token expired'), backendError(401, 'unauthorized', 'Incorrect email or password')),
    getToken: () => 'old-token', onUnauthorized: () => { ended++; } });
  await assert.rejects(client.get('/api/me/profile'), err => err.kind === KINDS.UNAUTHORIZED);
  assert.equal(ended, 1);
  await assert.rejects(client.post('/api/auth/login', { email: 'a@b.c', password: 'x' }, { auth: false }),
    err => err.kind === KINDS.UNAUTHORIZED);
  assert.equal(ended, 1);                       // no token was sent: just a failed login
});

test('No answer at all is a network error; GETs retry once, writes never', async () => {
  const offline = () => new TypeError('Failed to fetch');
  const get = fakeFetch(offline(), json(200, []));
  const client = createClient({ baseUrl: BASE, fetchImpl: get });
  assert.deepEqual(await client.get('/api/courses'), []);           // recovered on the retry
  assert.equal(get.calls.length, 2);
  const post = fakeFetch(offline());
  const writer = createClient({ baseUrl: BASE, fetchImpl: post });
  await assert.rejects(writer.post('/api/study-sessions', { minutes: 10 }), err => err.kind === KINDS.NETWORK && err.status === 0);
  assert.equal(post.calls.length, 1);                               // a write is never repeated
});

// ---------- timeouts and cancellation ----------

// Like a real fetch that never answers: it only rejects when its signal aborts (immediately if
// the signal is already aborted).
const hang = (url, init) => new Promise((resolve, reject) => {
  const fail = () => reject(new DOMException('Aborted', 'AbortError'));
  if (init.signal.aborted) fail();
  else init.signal.addEventListener('abort', fail);
});

test('A request that takes too long times out', async () => {
  const client = createClient({ baseUrl: BASE, fetchImpl: fakeFetch(hang), getRetries: 0 });
  await assert.rejects(client.get('/api/courses', { timeout: 20 }), err => err.kind === KINDS.TIMEOUT);
});

test('A request the screen cancels is reported as aborted (and not retried)', async () => {
  const fetchImpl = fakeFetch(hang);
  const client = createClient({ baseUrl: BASE, fetchImpl });
  const controller = new AbortController();
  const pending = client.get('/api/courses', { signal: controller.signal });
  controller.abort();
  await assert.rejects(pending, err => err.kind === KINDS.ABORTED);
  assert.equal(fetchImpl.calls.length, 1);
  const already = new AbortController(); already.abort();
  await assert.rejects(client.get('/api/courses', { signal: already.signal }), err => err.kind === KINDS.ABORTED);
  assert.equal(fetchImpl.calls.length, 1);                          // never even sent
});

test('Every status maps to a kind', () => {
  assert.deepEqual([400, 401, 403, 404, 409, 422, 429, 500, 502, 503, 504, 418].map(kindForStatus),
    ['validation', 'unauthorized', 'forbidden', 'not_found', 'conflict', 'validation', 'rate_limited',
      'server', 'unavailable', 'unavailable', 'unavailable', 'unexpected']);
});
