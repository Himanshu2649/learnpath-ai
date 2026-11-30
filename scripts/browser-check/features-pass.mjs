// Real-browser check (Phase 10I) over the Chrome DevTools Protocol: no packages needed (Node 22 WebSocket).
// Needs: a live backend (backend/scripts/live_test_server.py), the connected build served on an
// origin listed in CORS_ORIGINS, and Chrome started with --headless=new --remote-debugging-port=9222.
// See docs/release-readiness.md "Browser verification" for the exact commands.
//   node scripts/browser-check/features-pass.mjs http://localhost:5173 <demo-export.json> <screenshots dir>
// Covers: same-browser import, path generation, notes generate/edit, timer, video link, recommendations, offline quiz.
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
for (const d of ['Page', 'Runtime', 'Network', 'Log']) await cmd(`${d}.enable`);
const EXPORT = (await import('node:fs')).readFileSync(EXPORT_FILE, 'utf8');
const email = `features-${Date.now()}@example.com`;
await view(1366, 900);
// --- same-browser migration: demo data already saved on this origin ---
await go(`${APP}/#/login`);
await js(`localStorage.setItem('learnpath:atlas:v3', ${JSON.stringify(EXPORT)}); true`);
await go(`${APP}/#/register`); await until('!!document.querySelector("#register-form")');
await fill('#register-form', { name: 'Feature Fay', email, password: 'correct-horse-battery' });
await until('location.hash === "#/dashboard"', 10000);
check('Same browser: the dashboard offers the demo data found here', await until('/found learning data from demo mode/.test(document.body.innerText)', 8000));
await shot('50-dashboard-import-offer');
await click('a[href="#/settings?section=import"]');
check('Review import → Settings panel shows what was found', await until('/Saved in this browser: 3 courses/.test(document.body.innerText)', 8000));
await click('[data-action="import-preview"]');
await until('/What will be added/.test(document.body.innerText)', 15000);
await click('[data-action="import-confirm"]'); await until('document.querySelector("#modal")?.open === true');
await click('#modal [data-action="confirm-action"]');
check('Same-browser import completes', await until('/now in your account/.test(document.body.innerText)', 20000));
await click('[data-action="import-remove-local"]'); await until('document.querySelector("#modal")?.open === true');
check('Browser copy still there until the removal is confirmed', await js('!!localStorage.getItem("learnpath:atlas:v3")'));
await click('#modal [data-action="confirm-action"]'); await sleep(500);
check('Removal confirmed → demo copy gone, login session kept', await js('!localStorage.getItem("learnpath:atlas:v3") && !!sessionStorage.getItem("learnpath:session")'));
// --- course + learning path generation through the goal wizard ---
await go(`${APP}/#/courses/new`); await until('!!document.querySelector("#course-form")');
await fill('#course-form', { title: 'Browser Path Course', subject: 'Web development', description: 'A course whose path is generated in the browser', difficulty: 'Beginner' });
await until('/#\\/(course|goal|path)\\//.test(location.hash)', 10000);
const courseId = (await js('location.hash')).split('/')[2].split('?')[0];
await go(`${APP}/#/goal/${courseId}`); await until('!!document.querySelector("#goal-form")');
await fill('#goal-form', { objective: 'Learn modern JavaScript well enough to build small web apps' });
await until('document.querySelector("#goal-form")?.dataset.step === "2"', 8000);
await fill('#goal-form', { level: 'Beginner' });
await until('document.querySelector("#goal-form")?.dataset.step === "3"', 8000);
await shot('51-goal-wizard');
await fill('#goal-form', { weeklyHours: '5' });
await until('document.querySelector("#modal")?.open === true || location.hash.startsWith("#/path/")', 20000);
if (await js('document.querySelector("#modal")?.open === true')) await click('#modal [data-action="confirm-action"]');
check('Learning path generated on the server and shown', await until('location.hash.startsWith("#/path/") && document.querySelectorAll("[data-drag-lesson]").length >= 2', 30000), await js('location.hash'));
await sleep(800); await shot('52-path-generated');
// --- a lesson: notes generation (no video → title & description), editing, timer ---
const lessonHref = await js(`[...document.querySelectorAll("a[href^='#/lesson/${courseId}/']")].map(a => a.getAttribute("href"))[0]`);
await go(`${APP}/${lessonHref}`); await sleep(1500);
if (await js('!!document.querySelector("[data-action=notes-generate]")')) await click('[data-action="notes-generate"]');
await until('!!document.querySelector("[data-action=notes-fallback]") || /Your field notes/.test(document.body.innerText) && !!document.querySelector("[data-action=notes-edit]")', 20000);
if (await js('!!document.querySelector("[data-action=notes-fallback]")')) await click('[data-action="notes-fallback"]');
check('Notes generated and labelled with their source (AI from the transcript, or title & description)', await until('!!document.querySelector("[data-action=notes-edit]") && /AI notes|lower confidence|title and description/i.test(document.body.innerText)', 20000));
await shot('53-notes-generated');
await click('[data-action="notes-edit"]'); await until('!!document.querySelector("#notes-form")');
await js(`(() => { const f = document.querySelector('#notes-form'); f.elements.namedItem('summary').value = 'My own summary written in the browser test.'; f.requestSubmit(); return true; })()`);
check('Notes edited and saved', await until('/My own summary written in the browser test/.test(document.body.innerText)', 10000));
await cmd('Page.reload'); await sleep(2500);
check('Edited notes survive a refresh', /My own summary written in the browser test/.test(await text()));
const minutesToday = async () => { await go(`${APP}/#/progress`); await until('/\\d+ min today|\\dh \\d+m today|0 min today/.test(document.body.innerText)', 8000); await sleep(800); const m = (await text()).match(/(?:(\d+)h )?(\d+) ?m(?:in)? today/); return m ? Number(m[1] || 0) * 60 + Number(m[2]) : null; };
const before = await minutesToday();
await go(`${APP}/${lessonHref}`); await sleep(1500);
await click('[data-action="timer-start"]');
check('Study timer starts', await until('/Focus timer is running|00:0[1-9]/.test(document.body.innerText)', 5000));
await sleep(62000);
await shot('54-timer-running');
await click('[data-action="timer-stop"]');
check('Stopping the timer saves the session', await until('/of focused study saved|saved/.test(document.body.innerText)', 10000));
const after = await minutesToday();
check('Progress: today’s study minutes went up by the timer’s minute', before !== null && after === before + 1, `${before} → ${after}`);
await shot('55-progress');
// --- the imported JavaScript lesson: video resource link ---
await go(`${APP}/#/courses`); await sleep(1000);
const jsCourse = await js(`[...document.querySelectorAll("a[href^='#/course/']")].find(a => /JavaScript Essentials/.test(a.closest('article,section,div')?.innerText || ''))?.getAttribute("href") || [...document.querySelectorAll("a[href^='#/course/']")].map(a => a.getAttribute("href"))[0]`);
await go(`${APP}/${jsCourse}`); await sleep(1500);
const jsLesson = await js(`[...document.querySelectorAll("a[href^='#/lesson/']")].map(a => a.getAttribute("href"))[0]`);
await go(`${APP}/${jsLesson}`); await sleep(1500);
const video = JSON.parse(await js('JSON.stringify([...document.querySelectorAll("a.btn-dark")].map(a => ({ href: a.href, target: a.target, rel: a.rel }))[0] || null)') || 'null');
check('Video lesson: opens the YouTube video in a new tab, safely (noopener noreferrer)', video && /^https:\/\/www\.youtube\.com\//.test(video.href) && video.target === '_blank' && /noopener/.test(video.rel) && /noreferrer/.test(video.rel), JSON.stringify(video));
await shot('56-video-lesson');
// --- weak-topic recommendation → topic practice → network failure keeps answers ---
await go(`${APP}/#/quizzes`); await sleep(2500);
check('Weak-topic recommendation shown with a practice button', await until('!!document.querySelector("[data-action=quiz-topic]")', 8000));
await shot('57-recommendations');
await click('[data-action="quiz-topic"]');
check('Topic practice opens', await until('location.hash === "#/quiz" && !!document.querySelector("#quiz-form input[type=radio]")', 15000));
await js('(() => { const names = new Set([...document.querySelectorAll("#quiz-form input[type=radio]")].map(r => r.name)); for (const n of names) document.querySelector(`#quiz-form input[name="${n}"]`).click(); })()');
const answered = await js('document.querySelectorAll("#quiz-form input[type=radio]:checked").length');
await cmd('Network.emulateNetworkConditions', { offline: true, latency: 0, downloadThroughput: -1, uploadThroughput: -1 });
await js('document.querySelector("#quiz-form").requestSubmit()'); await sleep(2500);
check('Offline submit: honest message, answers kept', /aren’t submitted yet/.test(await js('document.body.innerText')) && await js('document.querySelectorAll("#quiz-form input[type=radio]:checked").length') === answered, `${answered}`);
await shot('58-quiz-offline');
await cmd('Network.emulateNetworkConditions', { offline: false, latency: 0, downloadThroughput: -1, uploadThroughput: -1 });
await js('document.querySelector("#quiz-form").requestSubmit()');
check('Back online: the same answers submit once and show results', await until('location.hash.startsWith("#/results/")', 15000));
await view(390, 844, true); await sleep(800); await shot('59-results-mobile');
check('Mobile results: no horizontal overflow', await js('document.documentElement.scrollWidth <= window.innerWidth + 1'));
check('Browser console: no errors, uncaught exceptions or CSP violations', consoleErrors.length === 0, consoleErrors.slice(0, 5).join(' | '));
console.log(JSON.stringify({ results, consoleErrors, failedRequests }, null, 1));
ws.close(); process.exit(0);
