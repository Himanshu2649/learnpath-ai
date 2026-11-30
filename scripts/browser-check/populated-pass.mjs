// Real-browser check (Phase 10I) over the Chrome DevTools Protocol: no packages needed (Node 22 WebSocket).
// Needs: a live backend (backend/scripts/live_test_server.py), the connected build served on an
// origin listed in CORS_ORIGINS, and Chrome started with --headless=new --remote-debugging-port=9222.
// See docs/release-readiness.md "Browser verification" for the exact commands.
//   node scripts/browser-check/populated-pass.mjs http://localhost:5173 <demo-export.json> <screenshots dir>
const [,, APP, EXPORT_FILE, OUT] = process.argv;
const results = [], consoleErrors = [], failedRequests = [];
const sleep = ms => new Promise(r => setTimeout(r, ms));
const page = await (await fetch('http://127.0.0.1:9222/json/new?about:blank', { method: 'PUT' })).json();
const ws = new WebSocket(page.webSocketDebuggerUrl);
await new Promise(r => ws.addEventListener('open', r, { once: true }));
let id = 0; const waiting = new Map();
ws.addEventListener('message', ev => {
  const m = JSON.parse(ev.data);
  if (m.id && waiting.has(m.id)) { waiting.get(m.id)(m); waiting.delete(m.id); return; }
  if (m.method === 'Runtime.exceptionThrown') consoleErrors.push(m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text);
  if (m.method === 'Runtime.consoleAPICalled' && m.params.type === 'error') consoleErrors.push(m.params.args.map(a => a.value ?? a.description).join(' '));
  if (m.method === 'Log.entryAdded' && m.params.entry.level === 'error' && !/Failed to load resource/.test(m.params.entry.text)) consoleErrors.push(`[${m.params.entry.source}] ${m.params.entry.text}`);   // incl. CSP violations
  if (m.method === 'Network.loadingFailed' && !m.params.canceled) failedRequests.push(m.params.errorText);
  if (m.method === 'Network.responseReceived' && m.params.response.status >= 400) failedRequests.push(`${m.params.response.status} ${m.params.response.url.replace(/^https?:\/\/[^/]+/, '')}`);
});
const cmd = (method, params = {}) => new Promise(r => { const n = ++id; waiting.set(n, r); ws.send(JSON.stringify({ id: n, method, params })); });
const js = async expr => (await cmd('Runtime.evaluate', { expression: expr, awaitPromise: true, returnByValue: true })).result?.result?.value;
const until = async (expr, ms = 8000) => { const end = Date.now() + ms; while (Date.now() < end) { if (await js(expr)) return true; await sleep(150); } return false; };
const shot = async name => { const r = await cmd('Page.captureScreenshot', { format: 'png' }); (await import('node:fs')).writeFileSync(`${OUT}/${name}.png`, Buffer.from(r.result.data, 'base64')); };
const view = (width, height, mobile = false) => cmd('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: 1, mobile });
const go = async url => { await cmd('Page.navigate', { url }); await sleep(600); };
const check = (name, ok, detail = '') => results.push({ name, ok: !!ok, detail });
const fill = (sel, values) => js(`(() => { const f = document.querySelector(${JSON.stringify(sel)}); if (!f) return false;
  for (const [k, v] of Object.entries(${JSON.stringify(values)})) { const el = f.elements.namedItem(k); el.value = v; el.dispatchEvent(new Event('input', { bubbles: true })); }
  f.requestSubmit(); return true; })()`);
const click = sel => js(`(() => { const el = document.querySelector(${JSON.stringify(sel)}); if (!el) return false; el.click(); return true; })()`);
const text = () => js('document.querySelector("main")?.innerText || document.body.innerText');
for (const d of ['Page', 'Runtime', 'Network', 'Log', 'DOM']) await cmd(`${d}.enable`);
const email = `populated-${Date.now()}@example.com`;
await view(1366, 900);
await go(`${APP}/#/register`); await until('!!document.querySelector("#register-form")');
await fill('#register-form', { name: 'Populated Pat', email, password: 'correct-horse-battery' });
await until('location.hash === "#/dashboard"', 10000); await sleep(800);
check('Dashboard offers nothing to import when this browser has no demo data', !/found learning data from demo mode/.test(await text()));
await go(`${APP}/#/settings?section=import`); await until('!!document.querySelector("#import-file")');
const doc = await cmd('DOM.getDocument', { depth: -1 });
const input = await cmd('DOM.querySelector', { nodeId: doc.result.root.nodeId, selector: '#import-file' });
await cmd('DOM.setFileInputFiles', { nodeId: input.result.nodeId, files: [EXPORT_FILE] });
check('Chosen file → server dry run → preview with counts and skipped planner data', await until('/What will be added/.test(document.body.innerText) && /won’t be imported/.test(document.body.innerText)', 15000));
check('Preview: learner wording for skipped data, no API paths', /build a new plan in the study planner/.test(await text()) && !/POST \/api/.test(await text()));
check('Only one preview request (no “already being checked” toast)', !/already being checked/.test(await js('document.body.innerText')));
check('Preview: settings box unticked by default', await js('document.querySelector("#import-settings")?.checked === false'));
await sleep(300); await shot('20-import-preview-desktop');
await click('[data-action="import-confirm"]');
check('Import asks for confirmation', await until('document.querySelector("#modal")?.open === true'));
await click('#modal [data-action="confirm-action"]');
check('Import completes and says so', await until('/now in your account/.test(document.body.innerText)', 20000));
await sleep(800); await shot('21-import-done-desktop');
check('Settings kept (name still Populated Pat)', /Populated Pat/.test(await text()));
await go(`${APP}/#/dashboard`); await sleep(2000); await shot('22-dashboard-populated-desktop');
check('Dashboard shows the imported courses and server progress', /JavaScript Essentials/.test(await text()) && /lessons completed/.test(await text()));
await go(`${APP}/#/planner`); await until('!!document.querySelector("#planner-form")', 8000); await sleep(800);
await js('document.querySelector("#planner-form").requestSubmit()');
check('Planner builds a plan on the server', await until('/YOUR PLAN IS/.test(document.body.innerText)', 15000));
await sleep(800); await shot('23-planner-week-desktop');
const before = await js('document.querySelectorAll("[data-action=task-complete]").length');
await click('[data-action="task-complete"]');
check('Completing a task from the planner updates it', await until(`document.querySelectorAll("[data-action=task-complete]").length < ${before}`, 10000), `${before}`);
await click('[data-action="planner-today"]'); await sleep(500); await shot('24-planner-today-desktop');
await go(`${APP}/#/quizzes`); await sleep(2000); await shot('25-quizzes-populated-desktop');
check('Quiz hub shows server topic labels for imported attempts', /Weak|Needs review|Strong|Not enough data/.test(await text()));
await click('[data-action="quiz-start"]');
check('Practice quiz opens', await until('location.hash === "#/quiz" && !!document.querySelector("#quiz-form input[type=radio]")', 15000));
await js('(() => { const names = new Set([...document.querySelectorAll("#quiz-form input[type=radio]")].map(r => r.name)); for (const n of names) document.querySelector(`#quiz-form input[name="${n}"]`).click(); })()');
await sleep(300); await shot('26-quiz-desktop');
await js('document.querySelector("#quiz-form").requestSubmit()');
check('Submitting shows the server-scored results', await until('location.hash.startsWith("#/results/")', 15000));
await sleep(1200); await shot('27-results-desktop');
await cmd('Page.reload'); await sleep(2500);
check('Results survive a refresh (read back from the server)', /%/.test(await text()) && (await js('location.hash')).startsWith('#/results/'));
await go(`${APP}/#/courses`); await sleep(1000);
const courseHref = await js('[...document.querySelectorAll("a[href^=\'#/course/\']")].map(a => a.getAttribute("href"))[0]');
await go(`${APP}/${courseHref}`); await sleep(1500);
const lessonHref = await js('[...document.querySelectorAll("a[href^=\'#/lesson/\']")].map(a => a.getAttribute("href"))[0]');
await go(`${APP}/${lessonHref}`); await sleep(2000); await shot('28-lesson-notes-desktop');
check('Lesson page shows the imported notes', /Your field notes/.test(await text()) && /Sample notes/.test(await text()) && /A little clarity/.test(await text()), lessonHref);
await view(390, 844, true);
await sleep(500); await shot('29-lesson-mobile');
check('Mobile lesson: no horizontal overflow', await js('document.documentElement.scrollWidth <= window.innerWidth + 1'));
await go(`${APP}/#/planner`); await sleep(2000); await shot('30-planner-populated-mobile');
check('Mobile planner with tasks: no horizontal overflow', await js('document.documentElement.scrollWidth <= window.innerWidth + 1'));
check('Browser console: no errors or uncaught exceptions', consoleErrors.length === 0, consoleErrors.slice(0, 5).join(' | '));
console.log(JSON.stringify({ results, consoleErrors, failedRequests }, null, 1));
ws.close(); process.exit(0);
