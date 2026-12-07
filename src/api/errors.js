// One error type for every way a request can fail, so screens decide by `kind`, not by
// parsing HTTP responses. The backend always answers errors as
//   { "error": { "code": "…", "message": "…", "details": … } }
// (docs/api-contracts.md "Error format"); anything else (a proxy's HTML page, no answer at all)
// is mapped here too.
import { plural } from '../plural.js';

export const KINDS = Object.freeze({
  UNAUTHORIZED: 'unauthorized',   // 401: no / expired / invalid token → log in again
  FORBIDDEN: 'forbidden',         // 403: logged in, not allowed (e.g. a shared course)
  NOT_FOUND: 'not_found',         // 404: missing, or not yours
  CONFLICT: 'conflict',           // 409: see `code` (confirmation_required, course_in_other_plan…)
  VALIDATION: 'validation',       // 422: see `fieldErrors`
  RATE_LIMITED: 'rate_limited',   // 429: see `retryAfter`
  UNAVAILABLE: 'unavailable',     // 502/503/504: the server or an upstream (Groq, YouTube) failed
  SERVER: 'server',               // other 5xx
  NETWORK: 'network',             // no answer: offline, server down, CORS refused
  TIMEOUT: 'timeout',             // we stopped waiting
  ABORTED: 'aborted',             // the screen cancelled it (navigated away): not shown to users
  UNEXPECTED: 'unexpected',       // anything else
});

const FRIENDLY = {
  unauthorized: 'Your session has ended. Please log in again.',
  forbidden: 'This shared course is read-only for you.',
  not_found: 'We couldn’t find that. It may have been removed.',
  conflict: 'This changed in the meantime. Reload and try again.',
  validation: 'Please check the highlighted fields.',
  rate_limited: 'That’s a lot of requests in a short time. Please wait a moment.',
  unavailable: 'The learning service is having trouble right now. Please try again shortly.',
  server: 'Something went wrong on our side. Please try again.',
  network: 'We couldn’t reach your learning workspace. Check your connection and try again.',
  timeout: 'This is taking longer than expected. Please try again.',
  aborted: 'The request was cancelled.',
  unexpected: 'Something unexpected happened. Please try again.',
};

export class ApiError extends Error {
  constructor({ kind, status = 0, code = '', message = '', details = null, retryAfter = null }) {
    super(message || FRIENDLY[kind] || FRIENDLY.unexpected);
    this.name = 'ApiError';
    this.kind = kind;
    this.status = status;          // HTTP status; 0 when there was no response
    this.code = code;              // the backend's machine-readable code, e.g. "no_transcript"
    this.details = details;        // the backend's details (list for 422, object for some 409s)
    this.retryAfter = retryAfter;  // seconds, for 429
  }

  // Safe to show: the backend's messages are written for learners; ours are fixed text.
  get userMessage() {
    if (this.kind === KINDS.RATE_LIMITED && this.retryAfter) {
      if (this.retryAfter >= 90) {
        return `${this.code === 'rate_limited' && /login/i.test(this.message) ? 'Too many login attempts. ' : ''}Please wait about ${plural(Math.ceil(this.retryAfter / 60),'minute')} and try again.`;
      }
      return `Please wait ${this.retryAfter} seconds and try again.`;
    }
    return this.message;
  }

  // 422 → { fieldName: message } for the existing inline-error UI (`#<name>-error`).
  // FastAPI's loc is ["body", "title"] or ["body", "videos", 0, "url"]; we use the last name.
  get fieldErrors() {
    if (this.kind !== KINDS.VALIDATION || !Array.isArray(this.details)) return {};
    const out = {};
    for (const item of this.details) {
      const name = [...(item?.loc || [])].reverse().find(part => typeof part === 'string' && part !== 'body');
      if (name && !out[name]) out[name] = item.msg || FRIENDLY.validation;
    }
    return out;
  }
}

export function kindForStatus(status) {
  if (status === 401) return KINDS.UNAUTHORIZED;
  if (status === 403) return KINDS.FORBIDDEN;
  if (status === 404) return KINDS.NOT_FOUND;
  if (status === 409) return KINDS.CONFLICT;
  if (status === 422 || status === 400) return KINDS.VALIDATION;
  if (status === 429) return KINDS.RATE_LIMITED;
  if (status === 502 || status === 503 || status === 504) return KINDS.UNAVAILABLE;
  if (status >= 500) return KINDS.SERVER;
  return KINDS.UNEXPECTED;
}

// Build an ApiError from an HTTP error response body (already parsed, or null if it wasn't JSON).
export function errorFromResponse(status, body, headers) {
  const kind = kindForStatus(status);
  const error = body && typeof body === 'object' && body.error && typeof body.error === 'object' ? body.error : null;
  const header = Number(headers?.get?.('retry-after'));
  const fromDetails = Number(error?.details?.retry_after_seconds);
  const retryAfter = kind === KINDS.RATE_LIMITED
    ? (Number.isFinite(fromDetails) && fromDetails > 0 ? Math.ceil(fromDetails) : Number.isFinite(header) && header > 0 ? Math.ceil(header) : null)
    : null;
  // Server-side failures keep our fixed wording: a 5xx message may be technical.
  const message = error?.message && status < 500 ? String(error.message) : '';
  return new ApiError({ kind, status, code: error?.code ? String(error.code) : '', message, details: error?.details ?? null, retryAfter });
}

export const friendlyMessage = kind => FRIENDLY[kind] || FRIENDLY.unexpected;
