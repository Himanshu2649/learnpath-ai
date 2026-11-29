# LearnPath AI · Learning Atlas

A complete frontend demonstration of LearnPath AI (PST_PD_168), following the four-week core scope of PRD v0.3. Built with HTML5, custom CSS, JavaScript ES modules, Bootstrap 5, and Vite. No backend is required.

## Run locally

Requires Node.js 20.19+ or 22.12+.

```bash
npm install
npm run dev -- --port 5173
```

Open **http://localhost:5173/**.

```bash
npm test            # Pure business-rule and storage tests
npm run build      # Production frontend in dist/
npm run preview    # Preview the production build, normally port 4173
```

## What works

- Editorial “Learning Atlas” interface with responsive navigation, locally bundled fonts, custom course graphics, accessible dialogs, and reduced-motion support.
- Dashboard, course collection/search/filter, create/edit course forms, course details, resource preview, goal wizard, learning paths, lesson workspace, analytics, quizzes/results, planner, and settings.
- **F1:** subject-based sample paths, level-dependent duration estimates, topic skip suggestions requiring confirmation, prerequisites, module/lesson CRUD, drag-and-drop and up/down reordering, movement between modules, locks, and sample regeneration. Reorders that break prerequisites can be cancelled or accepted with the affected links removed. Completion is preserved when regenerated video URLs match.
- **F2:** sample transcripts and editable summaries, concepts, takeaways, safe Markdown revision notes, and practice tasks. Edited-note replacement requires confirmation with one undo. Manual lessons have explicit no-transcript and lower-confidence sample fallbacks.
- **F3:** completion, skipped counts, remaining estimates, timer start/pause/stop, manual time logs/deletion, course filtering, daily goal, current/longest streaks, seven-day chart/table, and recent activity.
- **F4:** real sample MCQ/true-false banks for JavaScript, design, Python, and learning strategies; adaptive sample selection/difficulty; lesson/module/topic practice; scoring, explanations, topic labels, revision links/tasks, attempt history, and per-course/per-quiz score trends. Unanswered submissions require confirmation; attempts cannot be submitted twice.
- **F5:** weekday availability, start/deadline validation, whole-lesson scheduling, prerequisite order, long-session flags, Today/Week views, plan health, deadline shortfall/remedies, reversible skips, missed-task rescheduling, and recalculation preserving completed tasks.
- Persistent local data, cross-tab synchronization, JSON export, legacy-data migration, corrupt/quota-error recovery, empty/not-found states, inline validation, and demo reset.

## Shishpal companion (adaptive 3D)

The dashboard's **Meet Shishpal** card shows the companion as a 3D model on devices and connections that can handle it, and as the PNG illustration everywhere else. Its nudges and replies are rule-based and use your saved progress (streak, missed tasks, daily goal, weak topics). There is no AI.

- **Assets:** `public/shishpal/shishpal.png` is the illustration, which is always rendered first and stays as the fallback. There are three optimized models: `shishpal-high.glb` (2.5 MB, full 195k triangles, 2048 px WebP), `shishpal-balanced.glb` (1.6 MB, 131k triangles, 1024 px), and `shishpal-low.glb` (0.8 MB, 57k triangles, 512 px). All three use Meshopt compression and quantization. They are generated from the untouched 15 MB original with `npm run optimize:shishpal`, which defaults to `../../assets/shishpal.glb`. You can pass a different path after `--`.
- **Device profile** (`src/shishpal/capabilities.js`): a score combines CPU threads, device memory, WebGL 2, max texture size and framebuffer size. Unknown values count as average. Software or major-performance-caveat WebGL forces *low*, ≤2 GB RAM or ≤2 threads forces *low*, phones are capped at *balanced*, and no WebGL means PNG only.
- **Network policy:** offline → PNG, with no requests. Save-Data, 2g or a downlink under 1 Mbps → PNG plus a **View in 3D** button. 3g or an unsupported API → the model loads when the card is on screen. Fast 4g → the model loads 600 px before the card is reached.
- **Runtime** (`src/shishpal/renderer.js`, `governor.js`): three.js is lazily imported as a separate chunk, so devices that never get 3D never download it. Rendering pauses when the card is off-screen, the tab is hidden, or the visitor leaves the dashboard, and GPU resources are disposed after 30 s away. The GLB bytes are kept, so returning never downloads the model again. An FPS governor steps quality down after three slow 2-second windows. It steps back up only after a longer healthy run and never above the device profile, with cooldowns that double after each bounce. Reduced motion renders a still pose on demand only.
- **QA overrides:** `?shishpal=high|balanced|low|png|manual|offline|fail` before the `#`, for example `/?shishpal=low#/dashboard`. `window.__shishpal()` reports the profile, the policy, the reasons, and renderer statistics.

## Key rules from the PRD

- Study estimate: video minutes × **1.5 / 1.25 / 1.1** for beginner/intermediate/advanced, plus **5 minutes** when practice tasks exist. Unknown video length uses 10 minutes and is identified.
- Completion: completed ÷ (total − skipped), rounded. Zero eligible lessons display 0%.
- Default daily goal **30 minutes**, allowed range **10–240**.
- Active day: **at least 10 study minutes**, or one lesson completion, or one quiz attempt. Streaks use local calendar dates and may end yesterday. Timer sessions under one minute are discarded.
- Topics use the **last three attempts containing that topic**. At least **three answered questions** are needed. Weak **<60%**, Needs review **60–79%**, Strong **≥80%**; classification uses accuracy before display rounding.
- Planner packs whole tasks into available days. A task exceeding every day's capacity is scheduled alone and flagged Long session. Tasks after the deadline produce an At risk warning. The daily goal does not silently limit the separately entered planner availability.

## Data and implementation

`src/domain.js` contains pure calculations; `src/data.js` contains sample templates, transcripts, notes, and question banks. `src/store.js` safely persists the schema. Reusable rendering helpers are in `src/components.js`; screens in `src/views.js`; routing, forms, and interactions in `src/app.js`; styles and tokens in `src/styles.css`.

The versioned **`learnpath:atlas:v3`** localStorage key stores courses/modules/lessons/notes, preferences/profile, sessions, activity, attempts, revision requests, planner/tasks, unfinished quiz/goal drafts, and timer recovery state. Percentages, streaks, topic classifications, and plan health are derived. Older flat lesson data and the initial `learnpath-atlas-v1` format can be migrated; legacy keys are retained. Storage failures are surfaced without success notifications. Export data before clearing browser storage.

## Verification

- **41 automated unit/storage tests** (38 original + 3 regression tests from the QA pass) pass. See [docs/test-checklist.md](docs/test-checklist.md) for the interaction audit.
- Playwright MCP exercised the complete creation → goal → path → notes → lesson completion → quiz → revision → study-plan journey, including persistence after reload.
- Verified 320px, 390px, 768px, and 1440px layouts across 15 route types, plus mobile navigation and reduced motion; no horizontal overflow or JavaScript page errors in these checks.
- Edge checks cover prerequisite reorder choices, skip/restore, no-transcript notes, unsupported URLs, unanswered quizzes, duplicate submission prevention, at-risk/missed plans, timer logging, corrupt storage, and demo reset.
- Chrome DevTools Lighthouse snapshot: **100 accessibility / 100 best practices / 100 SEO** for the dashboard and planner. This is automated evidence for those views, not a claim of comprehensive WCAG certification.
- Browser scenarios are saved in `tests/browser-smoke.js` and `tests/browser-edges.js`. Run them using Playwright MCP's `browser_run_code_unsafe` with the file path while the dev server runs. They use isolated browser contexts. Unit tests do not require Playwright.
- Screenshots: [desktop dashboard](docs/screenshots/dashboard-desktop.png), [mobile dashboard](docs/screenshots/dashboard-mobile.png), [path builder](docs/screenshots/path-builder-desktop.png), [lesson workspace](docs/screenshots/lesson-mobile.png), [study planner](docs/screenshots/planner-desktop.png).

## Deliberate limits

All curriculum, summaries, transcripts, and question generation use labelled samples. Unknown subjects use a general study-strategies template/bank. Adaptive proportions are approximate when a scoped sample bank has too few matching questions. Markdown supports a safe subset (headings, bold, inline code, lists); raw HTML is never executed.

No real playlist ingestion, transcript extraction, AI API, authentication, backend, multi-user/cloud sync, or hosted deployment is included. No push or deployment was performed. Optional calendar/PDF exports, reminders, streak freezes, tutor sharing, and extended-track integrations are not implemented. Workspace JSON export is available.

## Authors

- Himanshu Rai ([@Himanshu2649](https://github.com/Himanshu2649))
- Muskan Yadav ([@muskan28-afk](https://github.com/muskan28-afk))
