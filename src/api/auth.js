// Accounts and the learner profile against FastAPI (Phase 10B):
//   POST /api/auth/register, POST /api/auth/login, GET/PUT /api/me/profile.
//
// The server is the source of truth: the profile shown is always the last one the server
// returned, and the PUT body is built from that server copy (PUT replaces the whole profile).

import { createClient } from './client.js';
import { ApiError, KINDS } from './errors.js';
import { toFrontendSettings, toProfileUpdateBody } from './mappers.js';

// The browser's IANA time zone, so streaks and "today" follow the learner's clock.
export function browserTimeZone() {
  try { return Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'; } catch { return 'UTC'; }
}

// Login/register may reach a free backend instance that is asleep: its cold start took ≈ 28 s on
// staging, longer than the 20 s for ordinary requests.
export const AUTH_TIMEOUT_MS = 60_000;

export function createAuthService({ baseUrl, session, fetchImpl, onSessionEnded = () => {} }) {
  let profile = null;                      // the server's profile (snake_case), for PUT merges
  // A registration we stopped waiting for (timeout / network) may still have been saved. If the
  // same email is then "already taken", logging in with the same password tells whether the
  // account is the learner's own: then they're simply logged in instead of being stuck.
  let uncertainRegistration = null;        // lower-cased email, never the password

  const client = createClient({
    baseUrl, fetchImpl,
    getToken: () => session.token(),
    // Any 401 means the token is no longer accepted (expired, tampered, user removed).
    onUnauthorized: () => { if (session.user) endSession('expired'); },
  });

  function endSession(reason) {
    profile = null;
    session.end(reason);
    onSessionEnded(reason);
  }

  // Run an authenticated request for the CURRENT account only. If the account changed while it
  // was in flight, the request was cancelled (or its answer is ignored) and never reaches the
  // screen.
  async function forCurrentAccount(run) {
    const epoch = session.epoch;
    const result = await run(session.signal);
    if (!session.isCurrent(epoch)) throw new ApiError({ kind: KINDS.ABORTED, message: 'The account changed.' });
    return result;
  }

  async function startSession(tokenResponse) {
    session.begin(tokenResponse);
    return loadProfile();
  }

  async function login({ email, password }) {
    const response = await client.post('/api/auth/login', { email: String(email).trim(), password },
      { auth: false, timeout: AUTH_TIMEOUT_MS });
    return startSession(response);
  }

  async function loadProfile() {
    const loaded = await forCurrentAccount(signal => client.get('/api/me/profile', { signal }));
    profile = loaded;
    if (loaded.name && loaded.name !== session.user?.name) session.updateUser({ name: loaded.name });
    return { user: session.user, profile: loaded, settings: toFrontendSettings(loaded, session.user) };
  }

  return {
    client,                                // later subphases reuse the same authenticated client
    session,
    forCurrentAccount,
    get profile() { return profile; },

    // Credentials go straight to the server and are not kept: not in state, not in storage.
    async register({ name, email, password }) {
      const address = String(email).trim();
      try {
        const response = await client.post('/api/auth/register',
          { name: String(name).trim(), email: address, password, timezone: browserTimeZone() },
          { auth: false, timeout: AUTH_TIMEOUT_MS });
        uncertainRegistration = null;
        return await startSession(response);
      } catch (error) {
        if (error.kind === KINDS.TIMEOUT || error.kind === KINDS.NETWORK) uncertainRegistration = address.toLowerCase();
        else if (error.code === 'email_taken' && uncertainRegistration === address.toLowerCase()) {
          uncertainRegistration = null;
          try { return await login({ email: address, password }); }
          catch (loginError) { if (loginError.kind === KINDS.UNAUTHORIZED) throw error; throw loginError; }
        }
        throw error;
      }
    },
    login,

    // Password reset (Phase 4). The answer is the same whether or not the account exists.
    async forgotPassword(email) {
      const response = await client.post('/api/auth/forgot-password', { email: String(email).trim() },
        { auth: false, timeout: AUTH_TIMEOUT_MS });
      return response.message;
    },
    // Sets the new password and signs this tab in (every other session is signed out).
    async resetPassword({ token, password }) {
      const response = await client.post('/api/auth/reset-password', { token, password },
        { auth: false, timeout: AUTH_TIMEOUT_MS });
      return startSession(response);
    },

    // After a page refresh: the token from sessionStorage is checked by asking the server for
    // the profile. A 401 ends the session (onUnauthorized); other failures are thrown so the
    // app can show "can't reach the server" instead of silently logging out or going to demo.
    async restore() {
      if (!session.isAuthenticated) { if (session.user) endSession('expired'); return null; }
      return loadProfile();
    },

    loadProfile,

    // `changes` uses the frontend's names (name, dailyGoal, level, weeklyHours, …).
    async updateProfile(changes) {
      if (!profile) await loadProfile();
      const body = toProfileUpdateBody(profile, changes);
      const saved = await forCurrentAccount(signal => client.put('/api/me/profile', body, { signal }));
      profile = saved;
      if (saved.name) session.updateUser({ name: saved.name });
      return { user: session.user, profile: saved, settings: toFrontendSettings(saved, session.user) };
    },

    // GET /api/me/export: everything the server keeps for this account, as parsed JSON.
    exportAccount: () => forCurrentAccount(signal => client.get('/api/me/export', { signal, timeout: AUTH_TIMEOUT_MS })),

    // DELETE /api/me needs the password again. On success the session ends ('deleted'); a wrong
    // password is a 422 on `password`, so the dialog can show it next to the field.
    async deleteAccount(password) {
      await forCurrentAccount(signal => client.delete('/api/me', { body: { password }, signal, timeout: AUTH_TIMEOUT_MS }));
      endSession('deleted');
    },

    logout() { endSession('logout'); },
    // The token's time is up (timer in the app): same as a rejected token.
    expire() { if (session.user) endSession('expired'); },
  };
}

// Backend field names in 422 details → the Settings form's input names.
export const PROFILE_FIELDS = Object.freeze({
  name: 'name', daily_goal_minutes: 'dailyGoal', weekly_minutes: 'weeklyHours', level: 'level',
  show_practice_tasks: 'showPracticeTasks', email: 'email', password: 'password',
});

export function formErrors(error, fields = PROFILE_FIELDS) {
  return Object.fromEntries(Object.entries(error?.fieldErrors || {}).map(([key, message]) => [fields[key] || key, message]));
}
