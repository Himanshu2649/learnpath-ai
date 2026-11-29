// Which mode the app runs in, decided once at startup.
//
//   VITE_API_URL unset  → "demo": today's standalone workspace (localStorage, sample data).
//   VITE_API_URL set    → "connected": data lives in the FastAPI backend; this browser only
//                         caches what the server returned.
//
// Vite copies VITE_* variables into the JavaScript bundle at build time, so they are PUBLIC:
// anyone can read them in the browser. Only the backend's address belongs here. Secrets (the
// Groq API key, the JWT signing secret, database passwords) live only in backend/.env on the
// server.

export const MODES = Object.freeze({ DEMO: 'demo', CONNECTED: 'connected' });

// Pure and exported so the tests can try every kind of value without a build.
export function resolveApiConfig(rawUrl) {
  const value = typeof rawUrl === 'string' ? rawUrl.trim() : '';
  if (!value) return Object.freeze({ mode: MODES.DEMO, baseUrl: '', problem: '' });
  let url;
  try { url = new URL(value); } catch {
    return Object.freeze({ mode: MODES.DEMO, baseUrl: '', problem: `VITE_API_URL is not a valid URL: ${value}` });
  }
  if (!['http:', 'https:'].includes(url.protocol)) {
    return Object.freeze({ mode: MODES.DEMO, baseUrl: '', problem: 'VITE_API_URL must start with http:// or https://' });
  }
  if (url.search || url.hash || url.username || url.password) {
    // A token or password in the URL would be published in the bundle.
    return Object.freeze({ mode: MODES.DEMO, baseUrl: '', problem: 'VITE_API_URL must be a plain address (no query, fragment or credentials)' });
  }
  // "http://localhost:8000/" and "http://localhost:8000" mean the same; paths are added later.
  return Object.freeze({ mode: MODES.CONNECTED, baseUrl: url.href.replace(/\/+$/, ''), problem: '' });
}

// `import.meta.env` exists in Vite (dev server and build). Plain Node (the test runner) has no
// import.meta.env, so there the same variable is read from process.env; browsers have no
// `process`, so that branch never runs in the app.
const fromVite = typeof import.meta !== 'undefined' && import.meta.env ? import.meta.env.VITE_API_URL : undefined;
const fromNode = typeof process !== 'undefined' ? process.env?.VITE_API_URL : undefined;

export const apiConfig = resolveApiConfig(fromVite ?? fromNode);
export const isConnected = () => apiConfig.mode === MODES.CONNECTED;
if (apiConfig.problem && typeof console !== 'undefined') {
  // A misconfigured URL keeps the safe demo mode, and says why, instead of failing silently.
  console.warn(`[LearnPath] ${apiConfig.problem}. Running the standalone demo.`);
}
