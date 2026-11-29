// Connected mode (Phase 10E): the progress numbers the server calculated, for the views.
// The views never calculate F3 metrics themselves in connected mode: they read these, and show
// "—" until they've loaded (never an invented 0). Keyed by course id, or 'all'.
import { isConnected } from './api/config.js';

const cache = new Map();
const key = courseId => courseId || 'all';

export const usingServer = () => isConnected();
export const metricsFor = courseId => cache.get(key(courseId)) || null;
export function setMetrics(courseId, value) { cache.set(key(courseId), { ...(cache.get(key(courseId)) || {}), ...value }); }
export function staleAll() { for (const m of cache.values()) m.stale = true; }
export function clearMetrics() { cache.clear(); }

// The few shapes the views need, with "not loaded yet" handled once.
export const DASH = '—';
export function serverStreak(courseId) {
  const m = metricsFor(courseId);
  const s = m?.summary?.streak;
  const days = m?.activity?.days || [];
  return s ? { current: s.current, longest: s.longest, message: s.message, dates: new Set(days.filter(d => d.active).map(d => d.date)) }
    : { current: DASH, longest: DASH, message: '', dates: new Set() };
}
