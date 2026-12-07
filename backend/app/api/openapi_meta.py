"""One table with the Swagger metadata for every endpoint: feature tag, summary, description and
the error responses it can return. `apply_metadata()` writes it onto each router's routes before
they're included, and refuses to start if an endpoint is missing, so /docs can't drift.
"""

from fastapi import APIRouter
from fastapi.routing import APIRoute

from app.schemas.errors import ErrorResponse

TAGS = [
    {"name": "Auth", "description": "Register, log in, and your learner profile (FR-1.1)."},
    {"name": "Courses", "description": "Courses, modules and lessons: create, edit, reorder, "
                                       "lock, complete or skip (FR-1.7, FR-1.8, FR-5.5)."},
    {"name": "F1-Paths", "description": "Learning paths: generate, regenerate, import a "
                                        "YouTube playlist, background task status."},
    {"name": "F2-Notes", "description": "Lesson notes from transcripts: generate, edit, undo."},
    {"name": "F3-Progress", "description": "Study sessions, completion, streaks, activity."},
    {"name": "F4-Quizzes", "description": "Quizzes, attempts, topic performance, "
                                          "recommendations."},
    {"name": "F5-Planner", "description": "Study plans: schedule, reschedule, revision tasks."},
    {"name": "Shishpal", "description": "Your AI learning companion: conversations and replies."},
    {"name": "Meta", "description": "Service health."},
]

ERRORS = {
    400: "Bad request (see error.code)",
    401: "Missing, invalid or expired bearer token",
    403: "Logged in, but not allowed (role, or a tutor's read-only shared course)",
    404: "Not found, or not yours",
    409: "Conflicts with the current state (see error.code)",
    422: "Invalid request (error.details lists each problem)",
    429: "Too many generation requests (error.details.retry_after_seconds)",
    503: "A required service isn't set up on this server (see error.code)",
}

AUTHED = (401, 422)          # every protected endpoint
OWNED = (*AUTHED, 404)       # …that takes an ID
EDIT = (*OWNED, 403)         # …that changes course content

# (method, path): (tag, summary, description, error codes)
ROUTES: dict[tuple[str, str], tuple[str, str, str, tuple[int, ...]]] = {
    ("GET", "/api/health"): ("Meta", "Health check", "Returns ok when the API is up.", ()),
    # ---- Auth ----
    ("POST", "/api/auth/register"): (
        "Auth", "Register", "Create a learner account and its profile; returns a token.",
        (409, 422)),
    ("POST", "/api/auth/login"): (
        "Auth", "Log in", "Exchange email and password for a bearer token (same answer for an "
        "unknown email or a wrong password).", (401, 422)),
    ("GET", "/api/courses/{course_id}/sharing"): (
        "Courses", "Sharing status", "Owner only: whether sharing is on, the invite code and how "
        "many learners joined (no names).", (*OWNED, 403)),
    ("POST", "/api/courses/{course_id}/sharing/new-code"): (
        "Courses", "Replace the invite code", "The old code stops working; learners who already "
        "joined keep access.", (*OWNED, 403, 409)),
    ("POST", "/api/courses/join"): (
        "Courses", "Join a shared course", "With the tutor's invite code. Unknown or replaced "
        "codes answer 404; attempts are limited.", (*AUTHED, 404, 429)),
    ("DELETE", "/api/courses/{course_id}/membership"): (
        "Courses", "Leave a shared course", "Your progress is kept; joining again brings it back.",
        (*OWNED, 409)),
    ("POST", "/api/auth/forgot-password"): (
        "Auth", "Ask for a password-reset link", "Emails a single-use link (same 202 answer "
        "whether or not the account exists). 503 when email isn't set up.", (422, 429, 503)),
    ("POST", "/api/auth/reset-password"): (
        "Auth", "Set a new password", "With the token from the reset link. Signs out every other "
        "session and returns a new bearer token.", (400, 422, 429)),
    ("GET", "/api/me/profile"): (
        "Auth", "Get my profile", "Goal, level, known topics, weekly availability, daily goal "
        "and time zone.", AUTHED),
    ("PUT", "/api/me/profile"): (
        "Auth", "Replace my profile", "Save the learning-goal form (FR-1.1) and daily goal "
        "(FR-3.4). Send every field.", AUTHED),
    ("POST", "/api/me/import-local-data"): (
        "Auth", "Import my browser data (once)", "Moves the frontend's exported localStorage "
        "data into your account in one transaction; dry_run previews it. 409 already_imported.",
        (*AUTHED, 409)),
    # ---- Shishpal chat (Phase 1) ----
    ("GET", "/api/chat/conversations"): (
        "Shishpal", "List my conversations", "Your Shishpal conversations, most recent first.",
        AUTHED),
    ("GET", "/api/chat/conversations/{conversation_id}"): (
        "Shishpal", "Open a conversation", "One of your conversations with its messages.",
        (*AUTHED, 404)),
    ("DELETE", "/api/chat/conversations/{conversation_id}"): (
        "Shishpal", "Delete a conversation", "Deletes one of your conversations.", (*AUTHED, 404)),
    ("DELETE", "/api/chat/conversations"): (
        "Shishpal", "Delete all my conversations", "Deletes every conversation of yours.", AUTHED),
    ("POST", "/api/chat/messages"): (
        "Shishpal", "Send a message to Shishpal", "AI reply using your own learning data; when the "
        "AI is unavailable or over budget the labelled offline helper answers "
        "(source: fallback). 409 reply_in_progress.", (*AUTHED, 404, 409, 429)),
    ("POST", "/api/chat/conversations/{conversation_id}/retry"): (
        "Shishpal", "Retry the last reply", "Ask the AI again after an offline-helper reply. "
        "409 nothing_to_retry.", (*AUTHED, 404, 409, 429)),
    ("GET", "/api/me/export"): (
        "Auth", "Download all my data", "Everything stored for your account as one JSON file "
        "(never the password hash, never other learners' data).", AUTHED),
    ("DELETE", "/api/me"): (
        "Auth", "Delete my account", "Needs your password. Deletes the account and all of its "
        "data at once; wrong passwords count like failed logins (429).", (*AUTHED, 429)),
    # ---- Courses ----
    ("GET", "/api/courses"): (
        "Courses", "List courses", "Your courses plus tutor-shared ones; search and filter.",
        AUTHED),
    ("POST", "/api/courses"): (
        "Courses", "Create a course", "Only tutors may set is_shared.", (*AUTHED, 403)),
    ("GET", "/api/courses/{course_id}"): (
        "Courses", "Get a course", "Modules and lessons in order, with your lesson status.",
        OWNED),
    ("PATCH", "/api/courses/{course_id}"): (
        "Courses", "Update a course", "Partial update; a new level re-estimates every lesson.",
        EDIT),
    ("DELETE", "/api/courses/{course_id}"): (
        "Courses", "Delete a course", "Deletes its content; study-time history is kept.", EDIT),
    ("POST", "/api/courses/{course_id}/modules"): (
        "Courses", "Add a module", "Hand-made modules start locked (FR-1.8).", EDIT),
    ("PATCH", "/api/modules/{module_id}"): (
        "Courses", "Update or reorder a module", "Rename (locks), lock/unlock or move; a move "
        "that breaks prerequisites returns 409 unless confirmed.", (*EDIT, 409)),
    ("DELETE", "/api/modules/{module_id}"): (
        "Courses", "Delete a module", "Removes its lessons and links to them (FR-1.7).", EDIT),
    ("POST", "/api/courses/{course_id}/lessons"): (
        "Courses", "Add a lesson", "Duration from the F1 rule; topics created as needed.", EDIT),
    ("PATCH", "/api/lessons/{lesson_id}"): (
        "Courses", "Update, move, lock, complete or skip a lesson", "Content edits lock the "
        "lesson; status changes are your own progress (allowed on shared courses).",
        (*EDIT, 409)),
    ("DELETE", "/api/lessons/{lesson_id}"): (
        "Courses", "Delete a lesson", "Other lessons' links to it are removed (FR-1.7).", EDIT),
    # ---- F1 ----
    ("POST", "/api/courses/{course_id}/generate-path"): (
        "F1-Paths", "Generate the learning path", "AI outline when Groq is configured (or the "
        "playlist's own videos), else the rule-based template; locks and completion by video URL "
        "are kept.", (*EDIT, 409, 429)),
    ("POST", "/api/modules/{module_id}/regenerate"): (
        "F1-Paths", "Regenerate one module", "From the course's template; locked lessons kept; "
        "a locked module returns 409.", (*EDIT, 409)),
    ("POST", "/api/lessons/{lesson_id}/regenerate"): (
        "F1-Paths", "Regenerate one lesson", "Refresh content, keep place and prerequisites; a "
        "locked lesson returns 409.", (*EDIT, 409)),
    ("POST", "/api/courses/{course_id}/import-playlist"): (
        "F1-Paths", "Import a YouTube playlist", "Validates the link and imports its videos as "
        "lessons in the background; poll the returned status_url.", (*EDIT, 409, 429)),
    ("POST", "/api/courses/{course_id}/import-videos"): (
        "F1-Paths", "Import individual videos", "YouTube or Vimeo links (Vimeo needs a title) "
        "become the course's lessons in the background, like a playlist; poll status_url.",
        (*EDIT, 409, 429)),
    ("GET", "/api/tasks/{task_id}"): (
        "F1-Paths", "Get background task status", "queued → running → succeeded / failed, "
        "with the import result.", OWNED),
    # ---- F2 ----
    ("GET", "/api/lessons/{lesson_id}/notes"): (
        "F2-Notes", "Get my lesson notes", "Includes sanitized HTML for the revision notes.",
        OWNED),
    ("POST", "/api/lessons/{lesson_id}/generate-notes"): (
        "F2-Notes", "Generate notes", "AI notes from the transcript (sample notes as fallback); "
        "409 no_transcript or confirmation_required.", (*OWNED, 409, 429)),
    ("PATCH", "/api/lessons/{lesson_id}/notes"): (
        "F2-Notes", "Edit notes or undo", "Edits set the Edited badge; restore_previous undoes "
        "the last regeneration once.", (*OWNED, 409)),
    # ---- F3 ----
    ("POST", "/api/study-sessions"): (
        "F3-Progress", "Log a study session", "Timer or manual; under 1 minute or a future date "
        "is rejected.", OWNED),
    ("GET", "/api/study-sessions"): (
        "F3-Progress", "List my study sessions", "Newest first, optionally for one course.",
        AUTHED),
    ("DELETE", "/api/study-sessions/{session_id}"): (
        "F3-Progress", "Delete a study session", "Also removes its history event.", OWNED),
    ("GET", "/api/progress/summary"): (
        "F3-Progress", "Progress summary", "Completion, study time, remaining time, daily goal "
        "and streaks for all courses or ?course_id=.", OWNED),
    ("GET", "/api/progress/activity"): (
        "F3-Progress", "Activity", "Study minutes per day for ?days= (1–90) and the last 10 "
        "events; optional ?course_id=.", OWNED),
    # ---- F4 ----
    ("GET", "/api/quizzes/{quiz_id}"): (
        "F4-Quizzes", "Get a quiz", "Questions without answers or explanations.", OWNED),
    ("POST", "/api/quizzes/{quiz_id}/attempts"): (
        "F4-Quizzes", "Submit an attempt", "Scores it; unanswered questions need "
        "allow_unanswered; a reused submission_key returns 409.", (*OWNED, 409)),
    ("GET", "/api/quiz-attempts/{attempt_id}"): (
        "F4-Quizzes", "Get one of my attempts", "Score, per-question review with the correct "
        "answers and explanations, and updated topic labels (results after a refresh).", OWNED),
    ("GET", "/api/quizzes/{quiz_id}/attempts"): (
        "F4-Quizzes", "My attempt history", "Newest first plus the score trend.", OWNED),
    ("GET", "/api/courses/{course_id}/topic-performance"): (
        "F4-Quizzes", "Topic performance", "Weak / Needs review / Strong from your last 3 "
        "attempts per topic, and the course score trend.", OWNED),
    ("POST", "/api/lessons/{lesson_id}/generate-quiz"): (
        "F4-Quizzes", "Generate a lesson quiz", "AI questions from your notes or the transcript; "
        "sample bank as fallback.", (*OWNED, 429)),
    ("POST", "/api/courses/{course_id}/adaptive-quiz"): (
        "F4-Quizzes", "Adaptive, topic or module quiz", "Adaptive mix: selected like the "
        "frontend's selectQuestions(). Topic/module: AI-written from your notes and cached "
        "transcripts when configured, else selected.", (*OWNED, 429)),
    ("GET", "/api/courses/{course_id}/recommendations"): (
        "F4-Quizzes", "Weak-topic recommendations", "Revision lessons, a practice quiz and "
        "add-to-plan for each Weak topic.", OWNED),
    # ---- F5 ----
    ("POST", "/api/courses/{course_id}/study-plan"): (
        "F5-Planner", "Create or recalculate a study plan", "Keeps done and skipped tasks; "
        "rebuilds the rest from today.", (*OWNED, 409)),
    ("POST", "/api/study-plans"): (
        "F5-Planner", "Create or recalculate a combined plan", "Several courses (or all "
        "eligible ones) share one daily capacity, queued course by course; a course is in at "
        "most one plan (409 course_in_other_plan, or move_existing_plans).", (*OWNED, 409)),
    ("GET", "/api/study-plans"): (
        "F5-Planner", "List my study plans", "Per-course and combined plans, newest first.",
        AUTHED),
    ("DELETE", "/api/study-plans/{plan_id}"): (
        "F5-Planner", "Delete a study plan", "Removes the plan and its tasks; lesson progress, "
        "sessions and history are kept.", OWNED),
    ("GET", "/api/study-plans/{plan_id}"): (
        "F5-Planner", "Get a study plan", "Health, this week, and tasks for ?view=day|week "
        "&date=.", OWNED),
    ("PATCH", "/api/plan-tasks/{task_id}"): (
        "F5-Planner", "Mark a plan task done or skipped", "done completes the lesson; skipped "
        "skips it and re-plans.", (*OWNED, 409)),
    ("POST", "/api/study-plans/{plan_id}/reschedule-missed"): (
        "F5-Planner", "Reschedule missed tasks", "Re-plans from today without losing or "
        "duplicating tasks.", (*OWNED, 409)),
    ("POST", "/api/study-plans/{plan_id}/revision-tasks"): (
        "F5-Planner", "Add a revision task", "15 minutes after the first lesson with the topic.",
        (*OWNED, 409)),
}


def apply_metadata(router: APIRouter) -> None:
    for route in router.routes:
        if not isinstance(route, APIRoute):
            continue
        for method in route.methods:
            key = (method, route.path)
            if key not in ROUTES:
                raise RuntimeError(f"No OpenAPI metadata for {method} {route.path}; add it to "
                                   "app/api/openapi_meta.py")
            tag, summary, description, codes = ROUTES[key]
            route.tags, route.summary, route.description = [tag], summary, description
            for code in codes:
                route.responses[code] = {"model": ErrorResponse, "description": ERRORS[code]}
