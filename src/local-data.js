// Phase 10H: finding demo-mode learning data saved in this browser (or in an exported file) so it
// can be offered for import into an account. Pure helpers: no network, no DOM, no writes.
//
// Everything read here is UNTRUSTED (it can be hand-edited or corrupted). It is only parsed and
// counted for the preview; every rule that decides what is imported runs on the server
// (POST /api/me/import-local-data with dry_run first). Nothing secret lives in this data: the
// demo never stored passwords or tokens, and connected mode keeps its token in sessionStorage
// under a different key, which is never read here.

import { STORAGE_KEY } from './domain.js';

export const MAX_BYTES = 5_000_000;                 // the server's limit, checked before sending
const LEGACY_KEYS = ['learnpath-atlas-v1', 'learnpath:courses', 'learnpath:profile', 'learnpath:studySessions', 'learnpath:activity', 'learnpath:quizAttempts'];
export const BROWSER_KEYS = [STORAGE_KEY, ...LEGACY_KEYS];

const list = value => (Array.isArray(value) ? value : []);

// Text → {status: 'ready' | 'empty' | 'invalid', data?, problem?}. Never throws.
export function parseExport(text) {
  if (typeof text !== 'string' || !text.trim()) return { status: 'invalid', problem: 'The data is empty.' };
  if (text.length > MAX_BYTES) return { status: 'invalid', problem: 'The data is larger than 5 MB, the most that can be imported.' };
  let data;
  try { data = JSON.parse(text); } catch { return { status: 'invalid', problem: 'The data isn’t valid JSON, so it can’t be read.' }; }
  if (!data || typeof data !== 'object' || Array.isArray(data)) return { status: 'invalid', problem: 'This isn’t LearnPath browser data.' };
  if (data.version !== 3) return { status: 'invalid', problem: 'This browser data is from an unknown or older version that can’t be imported.' };
  const hasLearning = list(data.courses).length || list(data.sessions).length || list(data.attempts).length || list(data.history).length;
  return hasLearning ? { status: 'ready', data } : { status: 'empty', data };
}

// What this browser holds, in priority order: the current demo data, else older demo versions
// (converted with the demo's own migrateLegacy, passed in), else nothing.
export function readBrowserData(storage, migrateLegacy) {
  let raw;
  try { raw = storage?.getItem(STORAGE_KEY); } catch { return { status: 'none' }; }   // storage blocked
  if (raw) return { ...parseExport(raw), source: 'browser' };
  try {
    const old = storage.getItem('learnpath-atlas-v1');
    const courses = storage.getItem('learnpath:courses');
    if (!old && !courses) return { status: 'none' };
    if (!migrateLegacy) return { status: 'invalid', source: 'browser', problem: 'This browser data is from an older version.' };
    const legacy = old ? JSON.parse(old) : {
      courses: JSON.parse(courses), settings: JSON.parse(storage.getItem('learnpath:profile') || '{}'),
      sessions: JSON.parse(storage.getItem('learnpath:studySessions') || '[]'), history: JSON.parse(storage.getItem('learnpath:activity') || '[]'),
      attempts: JSON.parse(storage.getItem('learnpath:quizAttempts') || '[]') };
    if (!old) legacy.settings = { ...legacy.settings, dailyGoal: legacy.settings.dailyGoalMinutes || 30 };
    return { ...parseExport(JSON.stringify(migrateLegacy(legacy))), source: 'browser', legacy: true };
  } catch {
    return { status: 'invalid', source: 'browser', problem: 'The older browser data here can’t be read.' };
  }
}

// For the preview only (display): what the browser data contains. The server's dry run says what
// will actually be imported and skipped.
export function describe(data) {
  const courses = list(data?.courses);
  const lessons = courses.reduce((n, c) => n + list(c?.modules).reduce((k, m) => k + list(m?.lessons).length, 0), 0);
  const s = data?.settings && typeof data.settings === 'object' ? data.settings : {};
  return {
    titles: courses.map(c => (typeof c?.title === 'string' ? c.title.slice(0, 200) : 'Untitled course')),
    counts: { courses: courses.length, lessons, sessions: list(data?.sessions).length, attempts: list(data?.attempts).length },
    settings: { name: typeof s.name === 'string' ? s.name.slice(0, 80) : '', dailyGoal: Number(s.dailyGoal) || null,
      weeklyHours: Number(s.weeklyHours) || null, level: typeof s.level === 'string' ? s.level.slice(0, 30) : '' },
  };
}
