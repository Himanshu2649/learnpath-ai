// Runtime quality ladder + FPS governor. Pure logic: no DOM, no three.js.
// Level 0 is the best quality; higher numbers are cheaper.
export const LADDER = [
  { name: 'high', pixelRatio: 2, shadows: true, lights: 'full', idle: 'full', fpsCap: 0, targetFps: 50 },
  { name: 'balanced', pixelRatio: 1.5, shadows: false, lights: 'simple', idle: 'limited', fpsCap: 60, targetFps: 30 },
  { name: 'low', pixelRatio: 1.25, shadows: false, lights: 'minimal', idle: 'limited', fpsCap: 30, targetFps: 24 },
  { name: 'minimum', pixelRatio: 1, shadows: false, lights: 'minimal', idle: 'none', fpsCap: 30, targetFps: 20 },
];
export const levelFor = profile => Math.max(0, ['high', 'balanced', 'low'].indexOf(profile));

/**
 * Feed it frame timestamps while the render loop runs. It averages over fixed
 * windows, so the per-frame cost is one subtraction and one addition.
 * - Steps down after `downWindows` consecutive slow windows.
 * - Steps up only after a longer run of healthy windows, never above `ceiling`
 *   (the device profile), and with a cooldown that doubles after each bounce.
 */
export class Governor {
  constructor({ level, ceiling = level, windowMs = 2000, downWindows = 3, upWindows = 6, cooldownMs = 8000, refreshFps = 60 } = {}) {
    Object.assign(this, { level, ceiling, windowMs, downWindows, upWindows, cooldownMs, refreshFps });
    this.bounces = 0;
    this.lastChange = -Infinity;
    this.reset();
  }
  reset() { this.windowStart = null; this.frames = 0; this.slow = 0; this.good = 0; this.lastFrame = null; }
  /** Call when the loop pauses (hidden tab, off-screen) so idle gaps are not counted as slow frames. */
  pause() { this.reset(); }
  /** @returns {null | {level:number, direction:'down'|'up', fps:number}} */
  frame(now) {
    if (this.lastFrame != null && now - this.lastFrame > 500) { this.reset(); }
    this.lastFrame = now;
    if (this.windowStart == null) { this.windowStart = now; this.frames = 0; return null; }
    this.frames++;
    const elapsed = now - this.windowStart;
    if (elapsed < this.windowMs) return null;
    const fps = this.frames * 1000 / elapsed;
    this.lastFps = fps;
    this.windowStart = now; this.frames = 0;
    return this.evaluate(fps, now);
  }
  evaluate(fps, now) {
    const cur = LADDER[this.level];
    const effective = cur.fpsCap ? Math.min(cur.fpsCap, fps) : fps;
    const coolingDown = now - this.lastChange < this.cooldownMs * 2 ** this.bounces;
    if (effective < cur.targetFps * 0.85) { this.slow++; this.good = 0; }
    else if (this.level > this.ceiling && fps >= Math.min(this.refreshFps * 0.92, LADDER[this.level - 1].targetFps * 1.25)) { this.good++; this.slow = 0; }
    else { this.slow = 0; this.good = 0; }

    if (this.slow >= this.downWindows && this.level < LADDER.length - 1 && !coolingDown) {
      this.level++; this.slow = 0; this.good = 0; this.lastChange = now;
      return { level: this.level, direction: 'down', fps };
    }
    if (this.good >= this.upWindows * 2 ** this.bounces && this.level > this.ceiling && !coolingDown) {
      this.level--; this.good = 0; this.slow = 0; this.lastChange = now; this.bounces = Math.min(this.bounces + 1, 4);
      return { level: this.level, direction: 'up', fps };
    }
    return null;
  }
}
