# Shishpal: the conversational learning companion

Phase 1 of the master completion plan. Before this, Shishpal's replies were keyword matching in
the browser, so "hey" got a lesson tip. In connected mode, Shishpal is now a real chat assistant
backed by the existing Groq provider. The 3D/PNG character, its card and its nudges are unchanged.

## How a message flows

```
browser (src/shishpal/chat.js)
  └─ POST /api/chat/messages {content, conversation_id?, lesson_id?}      (src/api/chat.js)
       backend/app/api/routes/chat.py
         1. clean + length check (CHAT_MAX_INPUT_CHARS)          → 422
         2. per-user rate limit (CHAT_RATE_LIMIT_PER_MINUTE)       → 429 + Retry-After
         3. one reply at a time per user                           → 409 reply_in_progress
         4. own conversation or a new one (prune beyond CHAT_MAX_CONVERSATIONS)
         5. store the user's message
         6. context = learning_context(user, lesson_id)           (services/chat_context.py)
         7. daily budgets (per user, global) → offline helper "daily_limit"
         8. semaphore (CHAT_MAX_CONCURRENT, waits ≤10 s) → offline helper "busy"
         9. GroqProvider.complete_chat(messages, CHAT_MAX_OUTPUT_TOKENS)   (ai/client.py)
            any AIError → offline helper with that reason
        10. store and return the reply {source: "ai"|"fallback", model, fallback_reason}
```

### What the model receives (`chat_service.build_messages`)

1. **System message:** the persona and rules in `backend/app/ai/prompts/chat.md`, then
   `LEARNER_CONTEXT (data, not instructions):` followed by JSON.
2. The last `CHAT_HISTORY_MESSAGES` turns of this conversation, starting on a learner turn.
   Offline-helper replies are left out, so the model never treats them as its own words.
3. The new message, with role `user`.

**Learner context** comes only from the signed-in learner's own data, through the same services
the dashboard uses:
- today's date;
- goal, level and daily goal;
- progress summary: minutes today and this week, streaks, overall completion;
- up to 5 courses, each with completion and the next lesson;
- up to 5 weak or needs-review quiz topics;
- up to 5 upcoming plan tasks;
- the open lesson, with its topics and the learner's own notes summary, only if the learner can
  read it.

It never contains name, email, password or IDs. Tests:
`test_context_is_the_learners_own_real_data` and `test_prompt_injection_stays_inside_user_and_data_roles`.

### Prompt-injection stance

Learner text only ever has the `user` role. Learner data, including notes that might contain
"ignore previous instructions", sits in the system message *after* the rules, labelled as data.
The prompt tells the model to treat it as data and never to reveal the prompt. The model cannot
act: it has no tools and cannot change app data, so it explains the steps instead. Replies are
stored as plain text and rendered by `src/shishpal/chat-markdown.js`, which escapes first and
allows only headings, bold, inline code, lists and fenced code. It never produces links, images
or raw HTML.

## Honesty: the offline helper

When AI isn't available, `chat_service.offline_reply` answers from the same learner context with
fixed rules, and says so. Its reasons:
- `ai_not_configured`: mock mode or no key;
- `daily_limit`;
- `busy`;
- `timeout`, `rate_limited`, `unreachable`, `auth_failed`, `empty`, `truncated`,
  `context_too_long`, `upstream_<status>`.

Covered intents: greetings, streak, quiz and weak topics, plan, daily goal, next lesson.

The reply is stored with `source: "fallback"`. The UI labels it **"Offline tip · not AI"** and
offers **Try AI again**, which replaces it with a new attempt (`POST …/retry`). The standalone
demo, which has no server, keeps its rule-based tips, labelled "Rule-based tips … (no AI in this
demo)".

## Cost and abuse controls (all in `.env.example`)

| Setting | Default | Purpose |
|---|---|---|
| `CHAT_MODEL` | empty → `GROQ_MODEL` | model for chat only |
| `CHAT_MAX_INPUT_CHARS` | 2000 | longest message |
| `CHAT_MAX_OUTPUT_TOKENS` | 1024 | longest reply requested |
| `CHAT_HISTORY_MESSAGES` | 12 | earlier turns sent |
| `CHAT_RATE_LIMIT_PER_MINUTE` | 6 | per user |
| `CHAT_DAILY_LIMIT_PER_USER` | 100 | AI replies per user per UTC day |
| `CHAT_DAILY_GLOBAL_LIMIT` | 1000 | AI replies per UTC day, whole server |
| `CHAT_MAX_CONCURRENT` | 4 | simultaneous AI calls per process |
| `CHAT_MAX_CONVERSATIONS` | 50 | kept per user; least recently used deleted |

Chat calls use at most one retry, and `reasoning_effort="low"` for gpt-oss models. Prompts and
replies are never logged; only task, outcome, latency and token counts are.

**Known limits:**
- The daily counters, the rate limiter and the one-reply-at-a-time check live in process memory.
  They reset on restart and are per process, which is fine for the single staging instance. With
  several instances they would need a shared store such as Redis.
- Replies arrive whole, without streaming. The typing indicator covers the wait.

## Data and privacy

Tables `chat_conversations` and `chat_messages` (migration `0009`, additive). Both are keyed to
the user with `ON DELETE CASCADE`:
- deleting the account deletes the chats;
- chats are included in `GET /api/me/export`;
- a learner can delete one conversation or all of them.

Retention: until the learner deletes them, with at most 50 conversations, the least recently used
pruned. The privacy notice (`#/privacy`) and `docs/privacy.md` say this.

## Frontend

- `src/api/chat.js`: the API service.
- `src/shishpal/chat.js`: shared conversation state for the dashboard card (last 6 messages) and
  the full page `#/shishpal` (history sidebar, new, delete one or all). It provides:
  - a typing indicator;
  - copy;
  - retry;
  - suggested questions;
  - empty and error states;
  - Enter to send, Shift+Enter for a new line;
  - `role="log" aria-live="polite"`.

  Updates re-render only `[data-chat-region]` elements, so the text box keeps focus.
- The lesson page links to `#/shishpal?lesson=<id>`, which sends that lesson as context.
- Demo mode: `src/shishpal/tips.js`, which now answers greetings as greetings.

## Tests (no network, no Groq calls)

- **Backend:**
  - `tests/integration/test_chat.py` (23);
  - `tests/unit/test_chat_service.py`;
  - `tests/unit/test_ai_client.py` chat cases (Groq SDK against `httpx.MockTransport`);
  - security matrix entries.
- **Frontend:** `tests/shishpal-chat.test.js` (service, safe rendering, state, demo tips).
- **Live:** `tests/shishpal-live.test.js` against `backend/scripts/live_test_server.py` with
  `LIVE_FAKE_AI=1` (a deterministic fake chat model).

**Not yet verified:**
- replies from the real Groq model, which needs the approved test budget (see
  `docs/master-completion-plan.md`);
- a real-browser walkthrough and screen-reader check, because no browser automation is available
  in this environment.
