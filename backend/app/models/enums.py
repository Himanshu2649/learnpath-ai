"""Every fixed vocabulary from the PRD, defined once and reused by models and schemas."""

from enum import StrEnum


class Role(StrEnum):  # PRD §11 User.role, §15 RBAC
    LEARNER = "learner"
    TUTOR = "tutor"


class Level(StrEnum):  # F1 inputs
    BEGINNER = "beginner"
    INTERMEDIATE = "intermediate"
    ADVANCED = "advanced"


class CourseStatus(StrEnum):  # PRD §11 single status model
    NOT_STARTED = "not-started"
    IN_PROGRESS = "in-progress"
    COMPLETED = "completed"


class LessonStatus(StrEnum):
    NOT_STARTED = "not-started"
    IN_PROGRESS = "in-progress"
    COMPLETED = "completed"
    SKIPPED = "skipped"


class NotesSource(StrEnum):  # F2 outputs: source (sample / ai / manual)
    SAMPLE = "sample"
    AI = "ai"
    MANUAL = "manual"


class SessionSource(StrEnum):  # F3 StudySession.source
    TIMER = "timer"
    MANUAL = "manual"


class ActivityType(StrEnum):  # F3 "Recent history" event kinds
    LESSON_COMPLETED = "lesson_completed"
    QUIZ_SUBMITTED = "quiz_submitted"
    SESSION_LOGGED = "session_logged"
    PLAN_RESCHEDULED = "plan_rescheduled"


class QuizScope(StrEnum):  # FR-4.1 lesson / module / topic, FR-4.6 adaptive
    LESSON = "lesson"
    MODULE = "module"
    TOPIC = "topic"
    ADAPTIVE = "adaptive"


class QuestionType(StrEnum):  # F4 question model; short-answer is extended only
    MCQ = "mcq"
    TRUE_FALSE = "true-false"
    SHORT_ANSWER = "short-answer"


class PlanTaskStatus(StrEnum):  # F5 outputs
    PLANNED = "planned"
    DONE = "done"
    MISSED = "missed"
    SKIPPED = "skipped"


class PlanHealth(StrEnum):  # FR-5.8
    ON_TRACK = "on-track"
    AT_RISK = "at-risk"
    BEHIND = "behind"


class ImportStatus(StrEnum):  # Playlist.importStatus
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class TranscriptStatus(StrEnum):  # "Handle unavailable, disabled, or missing transcripts"
    AVAILABLE = "available"
    UNAVAILABLE = "unavailable"
    DISABLED = "disabled"
    ERROR = "error"


class TaskState(StrEnum):  # GET /api/tasks/{id}
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


def values(enum: type[StrEnum]) -> tuple[str, ...]:
    return tuple(member.value for member in enum)
