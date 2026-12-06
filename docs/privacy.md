# Privacy notice: sources and review status

The in-app notice (`#/privacy`, `privacyView()` in `src/auth-views.js`) describes what LearnPath
does with personal data. Every statement must stay true to the code. This file records where
each statement comes from, so a change to the code can be checked against the notice.

> **Status: draft for product-owner review.** The wording is factual but has not been reviewed
> legally, names no data controller or contact address, and states no retention period. Those
> are product decisions (see "Open decisions").

| Notice says | Source in the code |
|---|---|
| Name, email, time zone stored; password only as an Argon2id hash | `backend/app/models/user.py`, `backend/app/core/security.py` (pwdlib Argon2id) |
| Learning profile fields | `backend/app/models/learner_profile.py` |
| Courses, notes, quiz attempts, sessions, plans, progress, activity | `backend/app/models/*` (all keyed to the user, `ON DELETE CASCADE`) |
| Pasted / uploaded transcripts are not shared with other learners | `backend/app/api/routes/notes.py` (`transcript_text` is never written to the shared `transcripts` cache); test `test_a_provided_caption_file_gives_full_confidence_ai_notes` |
| Sign-in token in this tab's session storage | `src/api/session.js` (sessionStorage) |
| Demo workspace in local storage only | `src/store.js` (`learnpath:atlas:v3`) |
| AI receives course/lesson details, goal, known topics, transcript; never name, email or password | `backend/app/services/notes_generator.py` `ai_input`, `backend/app/api/routes/paths.py` (`about`), quiz generation inputs |
| Shishpal conversations stored until deleted; 50 most recent kept | `backend/app/models/chat.py`, `_prune` in `backend/app/api/routes/chat.py` (`CHAT_MAX_CONVERSATIONS`) |
| Shishpal sends message, recent turns and a learning-data summary; never name, email, password | `backend/app/services/chat_context.py` `learning_context`, `chat_service.build_messages`; test `test_context_is_the_learners_own_real_data` |
| Delete one or all conversations | `DELETE /api/chat/conversations[/{id}]` |
| Reset codes stored only hashed; single use; 30 minutes | `backend/app/models/password_reset.py`, `backend/app/api/routes/auth.py` (`_hash_token`); `docs/password-reset.md` |
| AI provider is Groq | `backend/app/ai/client.py` (`AI_PROVIDER=groq`) |
| YouTube is asked for video information and captions | `backend/app/services/playlist_service.py`, `transcript_service.py` |
| No advertising, tracking cookies or analytics scripts | No such scripts in `index.html` or `src/`; fonts are bundled (`@fontsource`), not loaded from Google. **Hosting dashboards must also have analytics off** (see below) |
| Download my data (includes Shishpal conversations) | `GET /api/me/export` (`backend/app/api/routes/account.py`) |
| Delete my account (conversations cascade), including learner data in your shared courses | `DELETE /api/me`; tests in `backend/tests/integration/test_account.py` |

## Open decisions (product owner)

1. **Who is responsible and how to reach them:** a contact address for privacy requests.
2. **Retention:** how long hosting-provider logs and database backups (Neon point-in-time
   restore) keep deleted data. Deleting an account removes it from the live database at once;
   backups and provider logs expire on the provider's schedule.
3. **Hosting analytics:** confirm Cloudflare Web Analytics is off for the Pages projects (it is
   a dashboard setting, not visible in the repository). If it is turned on, the notice's "no
   analytics" line must change.
4. **Legal review** before a public launch (e.g. GDPR / India DPDP Act wording, age limits).
