// "Meet Shishpal" dashboard companion: markup, rule-based nudges, and the
// adaptive 2D → 3D loading controller. The PNG is always rendered first and is
// only hidden once a 3D frame is actually on screen.
import { state } from '../store.js';
import * as D from '../domain.js';
import { e, icon } from '../components.js';
import { classifyDevice, networkPolicy, probeDevice, probeNetwork, overrides, MODELS } from './capabilities.js';
import { levelFor, LADDER } from './governor.js';

const BASE = `${import.meta.env?.BASE_URL ?? '/'}shishpal/`;
const DISPOSE_AFTER_MS = 30_000;   // GPU resources are freed after leaving the dashboard this long
const FETCH_TIMEOUT_MS = 45_000;

// ---------- conversation (session only, never persisted) ----------
const talk = { i: 0, reply: null, chat: [], open: false, tip: 0 };

function facts() {
  const today = D.dateKey();
  const streak = D.streaks(state).current;
  const missed = state.plan.filter(t => !['done', 'skipped'].includes(t.status) && t.date < today).length;
  const studied = Math.round(D.studyMinutes(state, today));
  const goal = state.settings.dailyGoal;
  const course = state.courses.find(c => D.nextLesson(c));
  const next = course && D.nextLesson(course);
  const weak = state.courses.flatMap(c => D.topicPerformance(state.attempts, c.id)).find(t => t.status === 'Weak');
  return { name: state.settings.name, streak, missed, studied, goal, next, weak };
}

function greetings(f) {
  return [
    { t: `Hey ${f.name}!`, b: 'Ready to learn something new?' },
    f.streak ? { t: `${f.streak}-day streak!`, b: 'Keep the momentum going.' } : { t: 'A fresh start.', b: 'One lesson today begins a new streak.' },
    f.missed ? { t: `${f.missed} missed ${f.missed === 1 ? 'task' : 'tasks'}`, b: 'The study planner can reschedule it.' } : { t: 'Your plan is on track.', b: 'Nice and steady.' },
    f.studied >= f.goal ? { t: 'Daily goal reached.', b: 'Nice work.' } : { t: `${f.goal - f.studied} min to your goal`, b: 'One short lesson gets you there.' },
  ];
}

function answer(q, f) {
  const t = q.toLowerCase();
  const nextTip = f.next ? `Try “${f.next.title}” next — it’s about ${f.next.minutes} min.` : 'Create a course and I’ll suggest a first lesson.';
  if (/streak/.test(t)) return f.streak ? `You’re on a ${f.streak}-day streak. One short lesson today keeps it going.` : 'No streak yet — 10 minutes of study today starts one.';
  if (/plan|miss|schedule/.test(t)) return f.missed ? `You have ${f.missed} missed ${f.missed === 1 ? 'task' : 'tasks'}. Open the study planner to reschedule.` : 'Nothing missed. Your plan is on track.';
  if (/goal|time|minute/.test(t)) return f.studied >= f.goal ? 'You’ve reached today’s goal. Anything extra is a bonus.' : `${f.goal - f.studied} minutes to today’s goal. ${nextTip}`;
  if (/quiz|weak|review|practice/.test(t)) return f.weak ? `${f.weak.topic} scored ${Math.round(f.weak.score)}% recently. A short practice quiz would help.` : 'No weak topics right now. A practice quiz keeps it that way.';
  const tips = [nextTip, 'Close the video and explain the idea out loud. Then check.', 'Short, regular sessions beat one long one.'];
  return tips[talk.tip++ % tips.length];
}

function bubble() {
  const f = facts();
  const m = talk.reply ? { t: 'Here’s a thought', b: talk.reply } : greetings(f)[talk.i % 4];
  return `<strong>${e(m.t)}</strong><span>${e(m.b)}</span>`;
}

function thread() {
  if (!talk.chat.length) return '';
  return `<div class="shishpal-thread-wrap"><button type="button" class="shishpal-thread-toggle" data-sp="toggle" aria-expanded="${talk.open}" aria-controls="shishpal-thread">${talk.open ? 'Hide conversation' : `Show conversation (${talk.chat.length})`}<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" style="transform:${talk.open ? 'rotate(180deg)' : 'none'}"><path d="m6 9 6 6 6-6"/></svg></button>${talk.open ? `<div id="shishpal-thread" class="shishpal-thread" role="log" aria-label="Conversation with Shishpal">${talk.chat.map(c => `<p class="you">${e(c.q)}</p><p class="sp">${e(c.a)}</p>`).join('')}</div>` : ''}</div>`;
}

export function companionCard() {
  return `<section class="shishpal-card" aria-label="Shishpal, your learning companion" data-status="${ctl.status}">
  <div class="shishpal-head"><div><h2>Meet Shishpal <span aria-hidden="true">✦</span></h2><p>Your learning companion</p></div><span class="shishpal-awake" title="Companion is awake"></span></div>
  <div class="shishpal-scene">
    <button type="button" class="shishpal-stage ${ctl.status === 'ready' ? 'is-3d' : ''}" data-sp="poke" aria-label="Shishpal, your learning companion. Tap for a nudge.">
      <span class="shishpal-shadow" aria-hidden="true"></span>
      <img class="shishpal-fallback" src="${BASE}shishpal.png" alt="" width="486" height="900" draggable="false" decoding="async">
      <span class="shishpal-canvas-host" aria-hidden="true"></span>
    </button>
    <div class="shishpal-bubble" role="status" aria-live="polite">${bubble()}</div>
  </div>
  <div class="shishpal-mode" aria-live="polite">${modeControl()}</div>
  <form class="shishpal-ask" data-sp="ask"><label for="shishpal-q" class="visually-hidden">Ask Shishpal anything</label><input id="shishpal-q" name="q" placeholder="Ask Shishpal anything…" autocomplete="off" maxlength="200"><button type="submit" aria-label="Send">${icon('arrow')}</button></form>
  <div class="shishpal-thread-slot">${thread()}</div>
  <p class="shishpal-note">Rule-based tips from your saved progress.</p>
</section>`;
}

// ---------- adaptive loading controller ----------
const ctl = {
  status: 'idle',       // idle | waiting | manual | offline | loading | ready | error | unsupported
  progress: 0,
  device: null, profile: null, policy: null, reasons: [],
  buffer: null,         // GLB bytes, kept so the model is downloaded at most once per page load
  bufferPromise: null,
  renderer: null,
  rendererPromise: null,
  disposeTimer: 0,
  io: null,
  forced: null,
};

function modeControl() {
  switch (ctl.status) {
    case 'loading': return `<span class="shishpal-loading"><span class="shishpal-progress" style="--p:${Math.round(ctl.progress * 100)}%"></span>Bringing Shishpal to life…</span>`;
    case 'manual': return `<button type="button" class="shishpal-mode-btn" data-sp="load3d">View in 3D <small>${MODELS[ctl.profile]?.size || ''}</small></button>`;
    case 'error': return `<button type="button" class="shishpal-mode-btn" data-sp="retry">3D view didn’t load · Try again</button>`;
    default: return '';
  }
}

function evaluate() {
  if (ctl.device) return;
  ctl.forced = overrides();
  ctl.device = probeDevice();
  const verdict = classifyDevice(ctl.device);
  ctl.profile = verdict.profile; ctl.reasons = verdict.reasons;
  if (['high', 'balanced', 'low'].includes(ctl.forced)) { ctl.profile = ctl.device.webgl.ok ? ctl.forced : 'none'; ctl.reasons = [...verdict.reasons, `Forced: ${ctl.forced}`]; }
  if (ctl.forced === 'png' || ctl.forced === 'nowebgl') ctl.profile = 'none';
  if (ctl.profile === 'none') { ctl.status = 'unsupported'; return; }
  decidePolicy();
  window.addEventListener('online', () => { if (ctl.status === 'offline') { decidePolicy(); refresh(); observe(); } });
  window.addEventListener('offline', () => { if (['waiting', 'manual'].includes(ctl.status)) { ctl.status = 'offline'; refresh(); } });
}

function decidePolicy() {
  const net = probeNetwork();
  if (ctl.forced === 'offline') net.online = false;
  if (ctl.forced === 'manual' || ctl.forced === 'slow') net.saveData = true;
  ctl.network = net;
  ctl.policy = networkPolicy(net);
  ctl.status = ctl.policy === 'offline' ? 'offline' : ctl.policy === 'manual' ? 'manual' : 'waiting';
}

function card() { return document.querySelector('.shishpal-card'); }

function refresh() {
  const el = card();
  if (!el) return;
  el.dataset.status = ctl.status;
  el.querySelector('.shishpal-mode').innerHTML = modeControl();
  el.querySelector('.shishpal-stage').classList.toggle('is-3d', ctl.status === 'ready');
  el.querySelector('.shishpal-stage').classList.toggle('has-3d-shadow', ctl.status === 'ready' && !!ctl.renderer && LADDER[ctl.renderer.level].shadows);
}

function fetchModel() {
  if (ctl.buffer) return Promise.resolve(ctl.buffer);
  if (ctl.bufferPromise) return ctl.bufferPromise;
  const url = ctl.forced === 'fail' ? `${BASE}missing-model.glb` : `${BASE}${MODELS[ctl.profile].file}`;
  const abort = new AbortController();
  const timer = setTimeout(() => abort.abort(), FETCH_TIMEOUT_MS);
  ctl.bufferPromise = (async () => {
    const res = await fetch(url, { signal: abort.signal, cache: 'force-cache' });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const total = Number(res.headers.get('content-length')) || 0;
    if (!res.body || !total) return res.arrayBuffer();
    const reader = res.body.getReader(), parts = []; let got = 0, lastPaint = 0;
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      parts.push(value); got += value.length;
      ctl.progress = got / total;
      if (performance.now() - lastPaint > 120) { lastPaint = performance.now(); card()?.querySelector('.shishpal-progress')?.style.setProperty('--p', `${Math.round(ctl.progress * 100)}%`); }
    }
    const out = new Uint8Array(got); let o = 0;
    for (const p of parts) { out.set(p, o); o += p.length; }
    return out.buffer;
  })().then(buf => { ctl.buffer = buf; return buf; })
    .finally(() => { clearTimeout(timer); ctl.bufferPromise = null; });
  return ctl.bufferPromise;
}

async function load3D() {
  if (['loading', 'ready', 'unsupported'].includes(ctl.status)) return;
  if (!navigator.onLine && !ctl.buffer) { ctl.status = 'offline'; refresh(); return; }
  ctl.status = 'loading'; ctl.progress = 0; refresh();
  try {
    const [{ ShishpalRenderer }, buffer] = await Promise.all([import('./renderer.js'), fetchModel()]);
    await createRenderer(ShishpalRenderer, buffer);
    ctl.status = 'ready';
  } catch (err) {
    // Keep the PNG; offer a manual retry. Details go to the console only.
    console.warn('[Shishpal] 3D view unavailable, showing the illustration instead.', err);
    ctl.renderer?.dispose(); ctl.renderer = null;
    ctl.status = navigator.onLine ? 'error' : 'offline';
  }
  refresh();
  mountRenderer();
}

async function createRenderer(ShishpalRenderer, buffer) {
  if (ctl.renderer) return ctl.renderer;
  const level = levelFor(ctl.profile);
  // GLTFLoader may detach the buffer it parses; hand it a copy so ours stays reusable.
  ctl.renderer = await ShishpalRenderer.create(buffer.slice(0), {
    level, ceiling: level, mobile: ctl.device.mobile, software: !!ctl.device.webgl.software, reducedMotion: ctl.device.reducedMotion,
    onLevel: () => refresh(),
  });
  const r = ctl.renderer;
  r.onContextLost = () => { if (ctl.renderer !== r) return; r.dispose(); ctl.renderer = null; ctl.status = 'error'; refresh(); };
  return ctl.renderer;
}

function mountRenderer() {
  const el = card(), r = ctl.renderer;
  if (!el || !r || ctl.status !== 'ready') return;
  r.attach(el.querySelector('.shishpal-canvas-host'));
  // Don't wait for the observer's first callback (it only arrives with the next rendered
  // frame); decide visibility now so the first 3D frame is drawn immediately.
  r.setVisible(inViewport(el.querySelector('.shishpal-stage')));
  observe();
}

function inViewport(node) {
  const b = node.getBoundingClientRect();
  return b.bottom > 0 && b.right > 0 && b.top < innerHeight && b.left < innerWidth && b.width > 0;
}

function observe() {
  ctl.io?.disconnect();
  const el = card();
  if (!el || !('IntersectionObserver' in window)) { if (el && ctl.status === 'waiting') load3D(); ctl.renderer?.setVisible(!!el); return; }
  const stage = el.querySelector('.shishpal-stage');
  // Fast connections start downloading before the card scrolls into view.
  const margin = ctl.status === 'waiting' && ctl.policy === 'eager' ? '600px 0px' : '0px';
  ctl.io = new IntersectionObserver(entries => {
    const visible = entries.some(en => en.isIntersecting);
    if (visible && ctl.status === 'waiting') load3D();
    if (ctl.status === 'ready') ctl.renderer?.setVisible(visible);
  }, { rootMargin: margin, threshold: ctl.policy === 'lazy' ? 0.2 : 0 });
  ctl.io.observe(stage);
  if (ctl.status === 'waiting' && inViewport(stage)) load3D();
}

function poke(stage) {
  talk.i = talk.reply ? talk.i : talk.i + 1;
  talk.reply = null;
  updateBubble();
  hop(stage);
}

function hop(stage) {
  if (ctl.status === 'ready' && ctl.renderer) ctl.renderer.hop();
  else { const img = stage.querySelector('.shishpal-fallback'); img.classList.remove('hop'); void img.offsetWidth; img.classList.add('hop'); }
}

function updateBubble() { const b = card()?.querySelector('.shishpal-bubble'); if (b) b.innerHTML = bubble(); }

function bind(el) {
  el.addEventListener('click', ev => {
    const t = ev.target.closest('[data-sp]');
    if (!t) return;
    const a = t.dataset.sp;
    if (a === 'poke') poke(t);
    else if (a === 'load3d') { load3D(); }
    else if (a === 'retry') { ctl.status = 'waiting'; ctl.policy = 'lazy'; load3D(); }
    else if (a === 'toggle') { talk.open = !talk.open; el.querySelector('.shishpal-thread-slot').innerHTML = thread(); el.querySelector('.shishpal-thread-toggle')?.focus(); }
  });
  el.querySelector('[data-sp="ask"]').addEventListener('submit', ev => {
    ev.preventDefault();
    const input = ev.currentTarget.elements.q, q = input.value.trim();
    const a = answer(q, facts());
    talk.reply = a; talk.chat.push({ q: q || 'Any tip for me?', a }); talk.open = true;
    input.value = '';
    updateBubble();
    el.querySelector('.shishpal-thread-slot').innerHTML = thread();
    hop(el.querySelector('.shishpal-stage'));
  });
}

/** Called after every app render. Re-binds the fresh markup and moves the live canvas into it. */
export function mountCompanion() {
  const el = card();
  if (!el) {
    // Left the dashboard: stop drawing now, free the GPU if the visitor stays away.
    ctl.io?.disconnect(); ctl.io = null;
    if (ctl.renderer) {
      ctl.renderer.detach();
      clearTimeout(ctl.disposeTimer);
      ctl.disposeTimer = setTimeout(() => { if (!card() && ctl.renderer) { ctl.renderer.dispose(); ctl.renderer = null; if (ctl.status === 'ready') ctl.status = 'waiting'; } }, DISPOSE_AFTER_MS);
    }
    return;
  }
  clearTimeout(ctl.disposeTimer);
  evaluate();
  // Returning after the GPU was freed: rebuild from the cached bytes, no new download.
  if (ctl.status === 'waiting' && ctl.buffer) { load3D(); }
  bind(el);
  refresh();
  if (ctl.status === 'ready') mountRenderer();
  else if (['waiting', 'offline'].includes(ctl.status)) observe();
}

// QA / support hook (not visible to students): window.__shishpal()
window.__shishpal = () => ({
  status: ctl.status, profile: ctl.profile, policy: ctl.policy, reasons: ctl.reasons,
  network: ctl.network, device: ctl.device && { ...ctl.device, webgl: { ...ctl.device.webgl } },
  modelBytes: ctl.buffer?.byteLength ?? 0, renderer: ctl.renderer?.stats() ?? null,
});
