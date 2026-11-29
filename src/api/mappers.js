// Translate between the backend's JSON (snake_case, docs/api-contracts.md) and the shapes the
// existing views already read (camelCase, the localStorage state in src/store.js).
//
// Why: the views stay unchanged. In connected mode, responses are mapped into the same `state`
// shape and the same render() runs. All functions are pure, so they're unit tested
// (tests/api-mappers.test.js) and easy to reason about.
//
// Direction: toFrontend*() for responses, toBackend*() / to*Body() for requests.

// ---------- small conversions ----------

const LEVELS = { beginner: 'Beginner', intermediate: 'Intermediate', advanced: 'Advanced' };

export const toFrontendLevel = level => LEVELS[level] || 'Beginner';
export function toBackendLevel(difficulty) {
  const key = String(difficulty || '').toLowerCase();
  return key in LEVELS ? key : 'beginner';
}

// The frontend keeps availability like JavaScript's Date#getDay(): 0 = Sunday … 6 = Saturday.
// The backend uses names. Same minutes, different keys.
const DAY_NAMES = ['sun', 'mon', 'tue', 'wed', 'thu', 'fri', 'sat'];
export function toFrontendAvailability(availability = {}) {
  return Object.fromEntries(DAY_NAMES.map((name, index) => [index, Number(availability[name]) || 0]));
}
export function toBackendAvailability(availability = {}) {
  return Object.fromEntries(DAY_NAMES.map((name, index) => [name, Math.round(Number(availability[index] ?? availability[String(index)]) || 0)]));
}

// A server timestamp (UTC) → the learner's local calendar day "YYYY-MM-DD", the format the
// frontend uses for completedAt, history and streak dates. en-CA formats dates as YYYY-MM-DD.
export function localDateKey(isoTimestamp, timeZone = 'UTC') {
  if (!isoTimestamp) return null;
  const date = new Date(isoTimestamp);
  if (Number.isNaN(date.getTime())) return null;
  try {
    return new Intl.DateTimeFormat('en-CA', { timeZone, year: 'numeric', month: '2-digit', day: '2-digit' }).format(date);
  } catch {
    return date.toISOString().slice(0, 10);   // unknown time zone: fall back to UTC
  }
}

// ---------- profile & settings ----------

// GET /api/me/profile (+ the user from login) → state.settings
export function toFrontendSettings(profile, user = {}) {
  return {
    name: profile.name ?? user.name ?? '',
    dailyGoal: profile.daily_goal_minutes,
    weeklyHours: Math.round((profile.weekly_minutes / 60) * 10) / 10,
    level: toFrontendLevel(profile.level),
    showPracticeTasks: profile.show_practice_tasks,
    availability: toFrontendAvailability(profile.availability),
    objective: profile.goal || '',
    knownTopics: (profile.known_topics || []).join(', '),
    targetDate: profile.target_date || '',
    timezone: profile.timezone || user.timezone || 'UTC',
  };
}

// PUT /api/me/profile replaces the whole profile, so start from the current server profile and
// change only what the form changed. `changes` uses frontend names.
export function toProfileUpdateBody(current, changes = {}) {
  const pick = (key, fallback) => (changes[key] !== undefined ? changes[key] : fallback);
  const known = pick('knownTopics', undefined);
  const hours = pick('weeklyHours', undefined);
  const body = {
    goal: pick('objective', current.goal) ?? '',
    level: changes.level !== undefined ? toBackendLevel(changes.level) : current.level,
    known_topics: known === undefined ? current.known_topics
      : (Array.isArray(known) ? known : String(known).split(',')).map(t => t.trim()).filter(Boolean),
    weekly_minutes: hours === undefined ? current.weekly_minutes : Math.round(Number(hours) * 60),
    availability: changes.availability !== undefined ? toBackendAvailability(changes.availability) : current.availability,
    target_date: pick('targetDate', current.target_date) || null,
    daily_goal_minutes: Number(pick('dailyGoal', current.daily_goal_minutes)),
    show_practice_tasks: Boolean(pick('showPracticeTasks', current.show_practice_tasks)),
    timezone: pick('timezone', current.timezone),
  };
  if (changes.name !== undefined) body.name = String(changes.name).trim();
  return body;
}

// ---------- courses, modules, lessons ----------

export function toFrontendLesson(lesson, timeZone = 'UTC') {
  return {
    id: lesson.id,
    title: lesson.title,
    video: lesson.video_url || '',
    videoMinutes: lesson.video_minutes ?? 10,      // the frontend shows 10 for unknown length
    unknownDuration: Boolean(lesson.duration_unknown),
    minutes: lesson.duration_minutes,
    status: lesson.status,
    previousStatus: lesson.previous_status ?? null,     // while skipped: what un-skipping restores
    completedAt: lesson.status === 'completed' ? localDateKey(lesson.completed_at, timeZone) : null,
    locked: Boolean(lesson.locked),
    suggestedSkip: Boolean(lesson.suggested_skip),
    topicIds: lesson.topics?.length ? [...lesson.topics] : ['Practice'],
    objectives: [...(lesson.objectives || [])],
    prerequisites: [...(lesson.prerequisite_ids || [])],
    description: lesson.description || '',
    hasPractice: Boolean(lesson.has_practice),
    sample: Boolean(lesson.sample),
    notes: null,                                    // loaded separately (GET …/notes)
  };
}

export function toFrontendModule(module, timeZone) {
  return {
    id: module.id,
    title: module.title,
    locked: Boolean(module.locked),
    totalMinutes: module.total_minutes,
    lessons: (module.lessons || []).map(lesson => toFrontendLesson(lesson, timeZone)),
  };
}

// CourseSummary (list) or CourseDetail (with modules) → a frontend course.
export function toFrontendCourse(course, timeZone) {
  return {
    id: course.id,
    title: course.title,
    subject: course.subject || '',
    description: course.description || '',
    difficulty: toFrontendLevel(course.level),
    color: course.color || 'sage',
    prerequisites: [...(course.prerequisites || [])],
    createdAt: (course.created_at || '').slice(0, 10),
    video: '',
    goal: null,
    access: course.access,                   // "owner" | "shared"
    isShared: Boolean(course.is_shared),
    completionPercent: course.completion_percent,   // server-calculated (F3)
    status: course.status,
    moduleCount: course.module_count,
    lessonCount: course.lesson_count,
    planId: course.plan_id ?? null,
    planNeedsRecalculation: Boolean(course.plan_needs_recalculation),
    pathSource: course.path_source ?? null,               // ai | template | playlist | playlist_ai | null
    pathFallbackReason: course.path_fallback_reason ?? null,
    latestImport: course.latest_import ? {
      taskId: course.latest_import.task_id, kind: course.latest_import.kind, state: course.latest_import.state,
      error: course.latest_import.error, code: course.latest_import.error_code, links: [...(course.latest_import.links || [])],
    } : null,
    modules: Array.isArray(course.modules) ? course.modules.map(m => toFrontendModule(m, timeZone)) : null,
  };
}

// The course form (title, subject, description, difficulty, optional colour) → POST/PATCH body.
export function toCourseBody(values) {
  const body = {};
  if (values.title !== undefined) body.title = String(values.title).trim();
  if (values.subject !== undefined) body.subject = String(values.subject).trim();
  if (values.description !== undefined) body.description = String(values.description).trim();
  if (values.difficulty !== undefined) body.level = toBackendLevel(values.difficulty);
  if (values.prerequisites !== undefined) body.prerequisites = values.prerequisites;
  if (values.color !== undefined) body.color = values.color;
  return body;
}

// ---------- progress ----------

export const toFrontendSession = session => ({
  id: session.id,
  date: session.date,
  minutes: session.minutes,
  courseId: session.course_id,
  lessonId: session.lesson_id,
  source: session.source,
});

// ---------- planner ----------

export const toFrontendPlanTask = task => ({
  id: task.id,
  courseId: task.course_id,
  lessonId: task.lesson_id,
  revisionTopicId: task.revision_topic_id,
  title: task.title,
  minutes: task.planned_minutes,
  date: task.date,
  status: task.status,
  longSession: Boolean(task.long_session),
});
