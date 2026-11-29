import test from 'node:test';
import assert from 'node:assert/strict';
import { classifyDevice, networkPolicy } from '../src/shishpal/capabilities.js';
import { Governor, LADDER, levelFor } from '../src/shishpal/governor.js';

const gl = (o = {}) => ({ ok: true, webgl2: true, maxTextureSize: 16384, software: false, ...o });
const laptop = { cores: 12, memory: 8, dpr: 2, screenW: 1512, screenH: 982, mobile: false, webgl: gl() };

test('capable laptop → high', () => assert.equal(classifyDevice(laptop).profile, 'high'));
test('average laptop → balanced', () => assert.equal(classifyDevice({ ...laptop, cores: 4, memory: 4, webgl: gl({ maxTextureSize: 4096 }) }).profile, 'balanced'));
test('low-end device → low', () => assert.equal(classifyDevice({ ...laptop, cores: 2, memory: 2, webgl: gl({ webgl2: false, maxTextureSize: 4096 }) }).profile, 'low'));
test('modern phone is capped at balanced', () => assert.equal(classifyDevice({ ...laptop, cores: 8, memory: 8, dpr: 3, screenW: 390, screenH: 844, mobile: true }).profile, 'balanced'));
test('no WebGL → none (PNG only)', () => assert.equal(classifyDevice({ ...laptop, webgl: { ok: false } }).profile, 'none'));
test('software renderer → low', () => assert.equal(classifyDevice({ ...laptop, webgl: gl({ software: true }) }).profile, 'low'));
test('unknown hardware (Safari) is conservative, never high on one signal', () => {
  const r = classifyDevice({ dpr: 2, screenW: 1440, screenH: 900, webgl: gl({ webgl2: false, maxTextureSize: 4096 }) });
  assert.equal(r.profile, 'low');
  assert.equal(classifyDevice({ dpr: 2, screenW: 1440, screenH: 900, webgl: gl() }).profile, 'balanced');
});
test('a single strong signal does not decide: many cores but 2 GB RAM → low', () =>
  assert.equal(classifyDevice({ ...laptop, cores: 16, memory: 2 }).profile, 'low'));
test('huge 4K framebuffer lowers the score', () =>
  assert.equal(classifyDevice({ ...laptop, cores: 8, memory: 4, screenW: 3840, screenH: 2160, dpr: 2, webgl: gl() }).profile, 'balanced'));

test('network policy', () => {
  assert.equal(networkPolicy({ online: false, effectiveType: '4g' }), 'offline');
  assert.equal(networkPolicy({ online: true, saveData: true, effectiveType: '4g', downlink: 20 }), 'manual');
  assert.equal(networkPolicy({ online: true, effectiveType: '2g' }), 'manual');
  assert.equal(networkPolicy({ online: true, effectiveType: 'slow-2g' }), 'manual');
  assert.equal(networkPolicy({ online: true, effectiveType: '4g', downlink: 0.6 }), 'manual');
  assert.equal(networkPolicy({ online: true, effectiveType: '3g', downlink: 1.5 }), 'lazy');
  assert.equal(networkPolicy({ online: true, effectiveType: '4g', downlink: 10 }), 'eager');
  assert.equal(networkPolicy({ online: true, effectiveType: '4g', downlink: 2 }), 'lazy');
  assert.equal(networkPolicy({ online: true }), 'lazy', 'unsupported API → moderate');
});

// Drive the governor with synthetic frames at a fixed fps for a duration.
const run = (g, fps, ms, t0) => { let t = t0, out = []; const step = 1000 / fps; for (; t < t0 + ms; t += step) { const c = g.frame(t); if (c) out.push({ ...c, t }); } return { t, out }; };

test('governor steps down after sustained slow frames, not on a blip', () => {
  const g = new Governor({ level: levelFor('high') });
  let r = run(g, 25, 4100, 0);              // two slow windows: no change yet
  assert.equal(r.out.length, 0);
  r = run(g, 25, 2100, r.t);                // third slow window → down
  assert.deepEqual(r.out.map(c => c.direction), ['down']);
  assert.equal(LADDER[g.level].name, 'balanced');
});

test('governor restores gradually, never above the device ceiling, with cooldown', () => {
  const g = new Governor({ level: 0 });
  let r = run(g, 20, 6100, 0);
  assert.equal(g.level, 1);
  r = run(g, 60, 6000, r.t);                // cooldown: no immediate bounce back
  assert.equal(g.level, 1);
  r = run(g, 60, 20000, r.t);
  assert.equal(g.level, 0);
  r = run(g, 60, 60000, r.t);
  assert.equal(g.level, 0, 'never exceeds ceiling');
});

test('governor ignores pauses (hidden tab) instead of counting them as slow', () => {
  const g = new Governor({ level: 0 });
  let r = run(g, 60, 3000, 0);
  r = run(g, 60, 3000, r.t + 60000);        // 60 s gap
  assert.equal(g.level, 0);
});

test('balanced profile capped at 60 fps is not downgraded at 40 fps', () => {
  const g = new Governor({ level: 1 });
  run(g, 40, 20000, 0);
  assert.equal(g.level, 1);
});
