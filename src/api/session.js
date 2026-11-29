// Who is logged in (connected mode only).
//
// Token storage, as documented in docs/frontend-integration-plan.md §4: in memory, plus
// sessionStorage so a page refresh keeps you logged in. sessionStorage belongs to one tab and is
// cleared when the tab closes; unlike localStorage it isn't kept for weeks or shared between
// tabs. What's stored is the access token, its expiry and the public user record from the login
// response (id, name, email, role, time zone). A password is never stored anywhere.
//
// Account isolation: every login and logout starts a new "epoch". Requests made for an epoch
// share one AbortController, so logging out cancels them, and `isCurrent(epoch)` lets callers
// drop a late response that belongs to a previous account.

export const SESSION_KEY = 'learnpath:session';
const EXPIRY_MARGIN_MS = 30_000;          // treat a token as expired 30 s early (clock skew)

export function createSessionStore({ storage = globalThis.sessionStorage, now = () => Date.now() } = {}) {
  let current = read();
  let epoch = 0;
  let controller = new AbortController();
  const listeners = new Set();

  function read() {
    try {
      const raw = storage?.getItem(SESSION_KEY);
      if (!raw) return null;
      const value = JSON.parse(raw);
      const valid = value && typeof value.token === 'string' && value.token.split('.').length === 3
        && Number.isFinite(value.expiresAt) && value.user && typeof value.user.id === 'string';
      if (!valid || value.expiresAt - EXPIRY_MARGIN_MS <= now()) { storage?.removeItem(SESSION_KEY); return null; }
      return value;
    } catch {
      return null;                         // unreadable or blocked storage: simply logged out
    }
  }

  function startEpoch(reason) {
    controller.abort();                    // cancel every request of the previous session
    controller = new AbortController();
    epoch += 1;
    for (const listener of listeners) listener(current, reason);
  }

  return {
    // Called with the /api/auth/login or /register response.
    begin(tokenResponse) {
      const { access_token: token, expires_in: expiresIn, user } = tokenResponse || {};
      if (typeof token !== 'string' || !Number.isFinite(expiresIn) || !user?.id) {
        throw new Error('Unexpected login response');
      }
      current = { token, expiresAt: now() + expiresIn * 1000, user: { id: user.id, name: user.name,
        email: user.email, role: user.role, timezone: user.timezone } };
      try { storage?.setItem(SESSION_KEY, JSON.stringify(current)); } catch { /* memory only */ }
      startEpoch('login');
      return current;
    },
    end(reason = 'logout') {
      const had = current !== null;
      current = null;
      try { storage?.removeItem(SESSION_KEY); } catch { /* nothing to remove */ }
      if (had || reason !== 'logout') startEpoch(reason);
    },
    updateUser(changes) {                   // e.g. a new display name from the profile
      if (!current) return;
      current = { ...current, user: { ...current.user, ...changes } };
      try { storage?.setItem(SESSION_KEY, JSON.stringify(current)); } catch { /* memory only */ }
    },
    get user() { return current?.user ?? null; },
    get expiresAt() { return current?.expiresAt ?? null; },
    get isAuthenticated() { return current !== null && current.expiresAt - EXPIRY_MARGIN_MS > now(); },
    token: () => (current && current.expiresAt - EXPIRY_MARGIN_MS > now() ? current.token : null),
    get epoch() { return epoch; },
    get signal() { return controller.signal; },
    isCurrent: value => value === epoch,
    onChange(listener) { listeners.add(listener); return () => listeners.delete(listener); },
  };
}
