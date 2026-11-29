// The one place that talks HTTP to the FastAPI backend.
//
// Every call goes: screen → api function → request() → fetch() → FastAPI → PostgreSQL, and
// back as parsed JSON or a thrown ApiError (./errors.js). Nothing else in the frontend calls
// fetch(), so headers, authentication, timeouts and error handling are decided once, here.
//
// Rules this file guarantees:
// - Requests carry `Authorization: Bearer <token>` only when a token exists (getToken hook).
// - A 401 to a request that carried a token calls onUnauthorized() (the token was rejected),
//   so the app can clear the session. A 401 without a token (wrong password) doesn't.
// - Every request has a timeout; callers may also cancel with an AbortSignal.
// - Writes (POST/PUT/PATCH/DELETE) are never retried automatically: repeating a write could
//   create a duplicate (two study sessions, two quiz attempts). Only the caller may retry.
// - There is no fallback to localStorage. A failure is always thrown to the caller.

import { ApiError, KINDS, errorFromResponse } from './errors.js';

export const DEFAULT_TIMEOUT_MS = 20_000;     // ordinary requests
export const LONG_TIMEOUT_MS = 90_000;        // AI generation (Groq can take tens of seconds)
const SAFE_METHODS = new Set(['GET', 'HEAD']);

export function createClient({
  baseUrl,
  getToken = () => null,
  onUnauthorized = () => {},
  fetchImpl = (...args) => globalThis.fetch(...args),
  timeoutMs = DEFAULT_TIMEOUT_MS,
  getRetries = 1,                 // GETs are safe to repeat once after a network blip
} = {}) {
  if (!baseUrl) throw new Error('createClient needs a baseUrl (connected mode only)');

  async function request(method, path, { body, query, signal, timeout = timeoutMs, auth = true } = {}) {
    method = method.toUpperCase();
    const url = buildUrl(baseUrl, path, query);
    const headers = { Accept: 'application/json' };
    if (body !== undefined) headers['Content-Type'] = 'application/json';
    const token = auth ? getToken() : null;
    if (token) headers.Authorization = `Bearer ${token}`;

    const attempts = SAFE_METHODS.has(method) ? 1 + getRetries : 1;
    for (let attempt = 1; ; attempt++) {
      if (signal?.aborted) throw new ApiError({ kind: KINDS.ABORTED });   // cancelled before sending
      const { signal: combined, cleanup, timedOut } = withTimeout(signal, timeout);
      let response;
      try {
        response = await fetchImpl(url, {
          method, headers, signal: combined,
          body: body === undefined ? undefined : JSON.stringify(body),
          // Bearer tokens travel in a header, not cookies, so no credentials mode is needed
          // and CSRF doesn't apply.
          credentials: 'omit',
        });
      } catch (cause) {
        cleanup();
        if (signal?.aborted) throw new ApiError({ kind: KINDS.ABORTED });
        if (timedOut()) throw new ApiError({ kind: KINDS.TIMEOUT });
        if (attempt < attempts) continue;            // one retry, GET only
        // fetch() rejects with a TypeError when there's no response at all: server down,
        // offline, DNS failure, or the browser blocked it for CORS.
        throw new ApiError({ kind: KINDS.NETWORK, message: '', details: { cause: String(cause?.message || cause) } });
      }
      try {
        return await readResponse(response, token ? onUnauthorized : () => {});
      } catch (error) {
        // An answer the server gave (e.g. 401) stays that answer, even if handling it just
        // ended the session and so aborted the caller's signal.
        if (error instanceof ApiError && error.status) throw error;
        if (signal?.aborted) throw new ApiError({ kind: KINDS.ABORTED });
        if (timedOut()) throw new ApiError({ kind: KINDS.TIMEOUT });
        throw error;
      } finally {
        cleanup();
      }
    }
  }

  return {
    baseUrl,
    request,
    get: (path, options) => request('GET', path, options),
    post: (path, body, options) => request('POST', path, { ...options, body }),
    put: (path, body, options) => request('PUT', path, { ...options, body }),
    patch: (path, body, options) => request('PATCH', path, { ...options, body }),
    delete: (path, options) => request('DELETE', path, options),
  };
}

async function readResponse(response, onUnauthorized) {
  if (response.status === 204 || response.status === 205) return null;
  const text = await response.text();
  let data = null;
  if (text) {
    try { data = JSON.parse(text); } catch { data = null; }   // e.g. a proxy's HTML error page
  }
  if (response.ok) {
    if (text && data === null) throw new ApiError({ kind: KINDS.UNEXPECTED, status: response.status, message: '' });
    return data;
  }
  const error = errorFromResponse(response.status, data, response.headers);
  if (error.kind === KINDS.UNAUTHORIZED) onUnauthorized(error);
  throw error;
}

// "http://localhost:8000" + "/api/courses" + {q: "js", level: undefined} →
// "http://localhost:8000/api/courses?q=js". Paths must be absolute API paths: a full URL here
// would let a caller send the token to another host.
export function buildUrl(baseUrl, path, query) {
  if (typeof path !== 'string' || !path.startsWith('/api/')) {
    throw new Error(`API paths must start with /api/ (got ${String(path)})`);
  }
  const url = new URL(baseUrl + path);
  for (const [key, value] of Object.entries(query || {})) {
    if (value === undefined || value === null || value === '') continue;
    url.searchParams.set(key, String(value));
  }
  return url.href;
}

// One AbortSignal that fires when the caller cancels OR the timeout passes.
function withTimeout(callerSignal, timeout) {
  const controller = new AbortController();
  let expired = false;
  const timer = setTimeout(() => { expired = true; controller.abort(); }, timeout);
  const forward = () => controller.abort();
  if (callerSignal) {
    if (callerSignal.aborted) controller.abort();
    else callerSignal.addEventListener('abort', forward, { once: true });
  }
  return {
    signal: controller.signal,
    timedOut: () => expired,
    cleanup: () => { clearTimeout(timer); callerSignal?.removeEventListener?.('abort', forward); },
  };
}

// A health check for the connection indicator and the integration tests (no token needed).
export const checkHealth = (client, options) => client.get('/api/health', { ...options, auth: false, timeout: 5_000 });
