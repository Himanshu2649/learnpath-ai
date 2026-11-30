// Real-browser check (Phase 10I) over the Chrome DevTools Protocol: no packages needed (Node 22 WebSocket).
// Needs: a live backend (backend/scripts/live_test_server.py), the connected build served on an
// origin listed in CORS_ORIGINS, and Chrome started with --headless=new --remote-debugging-port=9222.
// See docs/release-readiness.md "Browser verification" for the exact commands.
//   node scripts/browser-check/connected-pass.mjs http://localhost:5173 http://localhost:4174 <screenshots dir>
const [,, APP, DEMO, OUT] = process.argv;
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
for (const d of ['Page', 'Runtime', 'Network', 'Log']) await cmd(`${d}.enable`);
const email = `browser-${Date.now()}@example.com`, email2 = `other-${Date.now()}@example.com`;

// --- connected mode, desktop ---
await view(1366, 900);
await go(`${APP}/#/dashboard`);
check('Protected route redirects to login', await until('location.hash.startsWith("#/login")'), await js('location.hash'));
await shot('01-login-desktop');
await go(`${APP}/#/register`); await until('!!document.querySelector("#register-form")');
await fill('#register-form', { name: 'Browser Bea', email, password: 'short' });
check('Register form validation (password too short) shows an error, stays on page', await until('!!document.querySelector("#register-form [aria-invalid=true]")') && (await js('location.hash')).startsWith('#/register'));
await fill('#register-form', { name: 'Browser Bea', email, password: 'correct-horse-battery' });
check('Registration logs in and lands on the dashboard', await until('location.hash === "#/dashboard" && !!document.querySelector(".dashboard-aside, .empty-state")', 10000));
await sleep(800); await shot('02-dashboard-empty-desktop');
check('Empty dashboard shows the first-course empty state', /Your learning journey starts here/.test(await text()));
await go(`${APP}/#/courses/new`); await until('!!document.querySelector("#course-form")');
await fill('#course-form', { title: 'JS', subject: 'Web development', description: 'short' });
check('Course form validation shows field errors', await until('document.querySelectorAll("#course-form [aria-invalid=true]").length >= 1'));
await fill('#course-form', { title: 'Browser JavaScript', subject: 'Web development', description: 'Learning JavaScript in a real browser test', difficulty: 'Beginner' });
check('Course is created on the server', await until('/#\\/(course|goal|path)\\//.test(location.hash)', 10000), await js('location.hash'));
await sleep(800); await shot('03-course-created-desktop');
const courseHash = await js('location.hash');
await go(`${APP}/#/courses`); await until('/Browser JavaScript/.test(document.body.innerText)');
check('Course list shows the new course', /Browser JavaScript/.test(await text()));
await cmd('Page.reload'); await sleep(1500);
check('Refresh keeps the session and the data', await until('/Browser JavaScript/.test(document.body.innerText)', 10000) && (await js('location.hash')).startsWith('#/courses'));
await go(`${APP}/#/planner`); await until('/blank canvas|Loading your study plan|Nothing left/.test(document.body.innerText)', 10000);
await sleep(800); await shot('04-planner-desktop');
check('Planner (no plan yet) shows its empty state, no demo plan', /blank canvas/.test(await text()) && !/YOUR PLAN IS/.test(await text()));
await go(`${APP}/#/quizzes`); await sleep(1500); await shot('05-quizzes-desktop');
await go(`${APP}/#/progress`); await sleep(1500); await shot('06-progress-desktop');
await go(`${APP}/#/settings`); await until('!!document.querySelector("#settings-form")'); await sleep(500); await shot('07-settings-desktop');
check('Settings shows the account and the import panel (connected only)', /FROM DEMO MODE/.test(await text()) && /Signed in as/.test(await text()));
// confirmation dialog: delete course → Cancel keeps it
await go(`${APP}/${courseHash}`); await sleep(1200);
const del = await click('[data-action="course-delete"]');
check('Delete asks for confirmation first (dialog opens)', del && await until('document.querySelector("#modal")?.open === true'));
await shot('08-confirm-dialog-desktop');
await click('#modal [data-action="modal-close"]');
check('Cancel closes the dialog', await until('document.querySelector("#modal")?.open === false'));
await go(`${APP}/#/courses`); await sleep(1200);
check('…course still listed after Cancel', /Browser JavaScript/.test(await text()));
// keyboard: Tab reaches interactive elements, focus is visible
await cmd('Input.dispatchKeyEvent', { type: 'keyDown', key: 'Tab', code: 'Tab', windowsVirtualKeyCode: 9 });
await cmd('Input.dispatchKeyEvent', { type: 'keyUp', key: 'Tab', code: 'Tab', windowsVirtualKeyCode: 9 });
check('Keyboard Tab moves focus to a link/button', ['A', 'BUTTON'].includes(await js('document.activeElement?.tagName')), await js('document.activeElement?.outerHTML.slice(0,80)'));
// network failure: offline → honest error, data not lost
await cmd('Network.emulateNetworkConditions', { offline: true, latency: 0, downloadThroughput: -1, uploadThroughput: -1 });
await go(`${APP}/#/planner`); await sleep(2500);
check('Offline: the planner says it couldn’t load, offers Try again', /couldn’t be loaded/.test(await text()) && !!(await js('!!document.querySelector("[data-action=planner-retry]")')));
await shot('09-offline-error-desktop');
await cmd('Network.emulateNetworkConditions', { offline: false, latency: 0, downloadThroughput: -1, uploadThroughput: -1 });
await click('[data-action="planner-retry"]'); await sleep(2000);
check('Back online: Try again recovers', /blank canvas/.test(await text()));
// --- tablet and mobile layouts ---
for (const [name, w, h] of [['tablet', 820, 1180], ['mobile', 390, 844]]) {
  await view(w, h, name === 'mobile');
  await go(`${APP}/#/dashboard`); await sleep(1200); await shot(`10-dashboard-${name}`);
  check(`${name}: no horizontal overflow on the dashboard`, await js('document.documentElement.scrollWidth <= window.innerWidth + 1'), `${await js('document.documentElement.scrollWidth')} vs ${w}`);
  await go(`${APP}/#/planner`); await sleep(1500); await shot(`11-planner-${name}`);
  check(`${name}: no horizontal overflow on the planner`, await js('document.documentElement.scrollWidth <= window.innerWidth + 1'), `${await js('document.documentElement.scrollWidth')} vs ${w}`);
}
// mobile menu: opens, Escape closes it
const menu = await click('[data-action="menu-toggle"]');
check('Mobile: the menu opens', menu && await until('document.body.classList.contains("menu-open")'));
await shot('12-mobile-menu');
await cmd('Input.dispatchKeyEvent', { type: 'keyDown', key: 'Escape', code: 'Escape', windowsVirtualKeyCode: 27 });
check('Mobile: Escape closes the menu', await until('!document.body.classList.contains("menu-open")'));
// --- logout, second account: nothing of the first ---
await view(1366, 900);
await go(`${APP}/#/settings`); await until('!!document.querySelector("[data-action=logout]")');
await click('[data-action="logout"]');
check('Logout returns to the login page', await until('location.hash.startsWith("#/login")'));
await go(`${APP}/#/register`); await until('!!document.querySelector("#register-form")');
await fill('#register-form', { name: 'Other Olly', email: email2, password: 'correct-horse-battery' });
await until('location.hash === "#/dashboard"', 10000); await sleep(1000);
await go(`${APP}/#/courses`); await sleep(1500);
check('Account switch: the second account sees none of the first account’s courses', !/Browser JavaScript/.test(await text()));
const expectedFailures = failedRequests.filter(f => !/^401 \/api\/auth|^4\d\d \/api\/courses$|^409|net::ERR_INTERNET_DISCONNECTED|^422/.test(f));
// --- demo mode (no backend) ---
await go(`${DEMO}/#/dashboard`); await sleep(1500); await shot('13-demo-dashboard-desktop');
check('Demo mode: sample workspace, no login', /JavaScript Essentials/.test(await text()) && !(await js('location.hash')).startsWith('#/login'));
await go(`${DEMO}/#/planner`); await sleep(1000); await shot('14-demo-planner-desktop');
check('Demo mode: planner shows its local plan', /YOUR PLAN IS/.test(await text()));
check('Browser console: no errors or uncaught exceptions', consoleErrors.length === 0, consoleErrors.slice(0, 5).join(' | '));
console.log(JSON.stringify({ results, consoleErrors, failedRequests, unexpectedFailedRequests: expectedFailures }, null, 1));
ws.close(); process.exit(0);
