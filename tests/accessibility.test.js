// Accessibility fixes A1–A6 (axe findings from Phase 10I), kept fixed.
//  A1 sidebar navigation text, A2 "YOUR WORKSPACE" label, A3 other muted text: WCAG AA contrast
//     (4.5:1 for normal text); decorative numerals are hidden from assistive technology instead.
//  A4 the score trend has links, so it's a named group (not role="img"), and each link names its result.
//  A5 the sidebar landmark is named, so it's distinguishable from a page's own <aside>.
//  A6 the login/register brand sits inside a landmark (<header>).
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const ROOT = fileURLToPath(new URL('..', import.meta.url));
const css = readFileSync(new URL('../src/styles.css', import.meta.url), 'utf8');

function luminance(hex) {
  const c = [0, 2, 4].map(i => parseInt(hex.slice(1).slice(i, i + 2), 16) / 255)
    .map(x => (x <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4));
  return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
}
const ratio = (a, b) => { const [x, y] = [luminance(a), luminance(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
const colorOf = rule => { const m = css.match(new RegExp(`${rule.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\{[^}]*?color:(#[0-9a-fA-F]{6})`)); assert.ok(m, `no color for ${rule}`); return m[1]; };
// The effective --ink-500 is the LAST definition in the stylesheet (a later :root overrides earlier ones).
const ink500 = [...css.matchAll(/--ink-500:(#[0-9a-fA-F]{6})/g)].at(-1)[1];
const PAPER = { sidebar: '#eef0e6', paper50: '#fffefa', paper100: '#f7f7f1', paper300: '#e1e5d8', sage200: '#dbe8c3', lavender200: '#e6e0ef', peach200: '#f2dfcd', lime300: '#d0e59d' };

test('A1/A2: sidebar navigation text and the section label meet 4.5:1 on the sidebar', () => {
  assert.ok(ratio(colorOf('.nav-item'), PAPER.sidebar) >= 4.5, `nav ${colorOf('.nav-item')}`);
  assert.ok(ratio(colorOf('.sidebar-label'), PAPER.sidebar) >= 4.5, `label ${colorOf('.sidebar-label')}`);
});

test('A3: muted text (--ink-500) meets 4.5:1 on every panel colour it is used on', () => {
  for (const [name, bg] of Object.entries(PAPER)) assert.ok(ratio(ink500, bg) >= 4.5, `${ink500} on ${name} ${bg}: ${ratio(ink500, bg).toFixed(2)}`);
});

function render(script, connected = false) {
  const env = { ...process.env };
  if (connected) env.VITE_API_URL = 'http://localhost:8000'; else delete env.VITE_API_URL;
  const run = spawnSync(process.execPath, ['--input-type=module', '-e', `
    globalThis.window = globalThis; globalThis.localStorage = { getItem: () => null, setItem() {}, removeItem() {} };
    const V = await import('./src/views.js'); V.ui.connected = ${connected};
    ${script}`], { cwd: ROOT, env, encoding: 'utf8' });
  assert.equal(run.status, 0, run.stderr);
  return run.stdout;
}

test('A3: decorative numerals are hidden from assistive technology (design unchanged)', () => {
  const form = render('console.log(V.courseForm());');
  assert.match(form, /<div class="editorial-number" aria-hidden="true">01<span>/);
  assert.match(readFileSync(new URL('../src/views.js', import.meta.url), 'utf8'), /<div class="concept"><span aria-hidden="true">0\$\{i\+1\}<\/span>/);
});

test('A4: the score trend is a named group whose links each name their result', () => {
  const html = render(`console.log(V.trend([
    { id: 'a1', completedAt: '2026-11-29T10:00:00Z', score: 40 },
    { id: 'a2', completedAt: '2026-11-30T10:00:00Z', score: 80 }]));`);
  assert.match(html, /<div class="score-trend" role="group" aria-label="Quiz score trend">/);
  assert.doesNotMatch(html, /role="img"/);
  const links = [...html.matchAll(/<a class="trend-column" href="#\/results\/(a\d)" aria-label="([^"]+)">/g)].map(m => [m[1], m[2]]);
  assert.equal(links.length, 2);
  assert.match(links[0][1], /: 40%, view this result$/); assert.match(links[1][1], /: 80%, view this result$/);
});

test('A5: the sidebar landmark has its own name', () => {
  assert.match(readFileSync(new URL('../src/app.js', import.meta.url), 'utf8'), /<aside class="sidebar" id="sidebar" aria-label="Workspace">/);
});

test('A6: on the login and register pages the brand is inside a landmark', async () => {
  const { authShell } = await import('../src/auth-views.js');
  const html = authShell('<p>form</p>');
  assert.match(html, /^<div class="auth-shell"><header><a class="brand auth-brand"[^]*?<\/a><\/header><main id="main"/);
});

test('Heading order: course cards (h3) sit under a section heading (h2), visually hidden', () => {
  const html = render(`const { state } = await import('./src/store.js');
    state.courses = [{ id: 'c1', title: 'JS', subject: 'Web', description: 'd', difficulty: 'Beginner', color: 'sage', modules: [] }];
    console.log(V.courseResults());`);
  const h2 = html.indexOf('<h2 class="visually-hidden">Your courses</h2>'), h3 = html.indexOf('<h3');
  assert.ok(h2 >= 0 && h3 > h2, 'a hidden h2 precedes the first card title');
});
