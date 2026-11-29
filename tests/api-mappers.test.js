// Phase 10A: backend ↔ frontend field mapping. Backend examples follow the real response models
// (FastAPI OpenAPI schema); frontend shapes are what src/views.js reads today.
import test from 'node:test';
import assert from 'node:assert/strict';
import * as M from '../src/api/mappers.js';
import { validateState } from '../src/domain.js';
import { createSeed } from '../src/data.js';

const PROFILE = {
  goal: 'Build interactive websites', level: 'intermediate', known_topics: ['HTML', 'CSS'],
  weekly_minutes: 300, availability: { mon: 60, tue: 60, wed: 0, thu: 60, fri: 60, sat: 45, sun: 0 },
  target_date: '2027-01-31', daily_goal_minutes: 30, show_practice_tasks: true,
  timezone: 'Asia/Kolkata', name: 'Asha', updated_at: '2026-11-30T10:00:00Z',
};
const LESSON = {
  id: 'l1', course_id: 'c1', module_id: 'm1', title: 'Meet JavaScript',
  video_url: 'https://www.youtube.com/watch?v=W6NZfCO5SIk', video_minutes: null,
  duration_minutes: 15, duration_unknown: true, has_practice: true, objectives: ['Explain JS'],
  description: '', topics: ['Variables'], prerequisite_ids: [], position: 0, path_position: 0,
  locked: false, sample: false, status: 'completed', suggested_skip: false,
  completed_at: '2026-11-29T20:30:00Z',
};
const COURSE = {
  id: 'c1', owner_id: 'u1', title: 'JavaScript', subject: 'Web', description: 'd', level: 'advanced',
  prerequisites: ['HTML'], is_shared: false, color: 'peach', access: 'owner', module_count: 1,
  lesson_count: 1, completion_percent: 100, status: 'completed', created_at: '2026-11-01T08:00:00Z',
  updated_at: '2026-11-01T08:00:00Z', plan_id: null, plan_needs_recalculation: false,
  modules: [{ id: 'm1', title: 'Start', position: 0, locked: true, total_minutes: 15, lessons: [LESSON] }],
};

test('Levels and weekday availability convert both ways (JavaScript getDay: 0 = Sunday)', () => {
  assert.equal(M.toFrontendLevel('advanced'), 'Advanced');
  assert.equal(M.toBackendLevel('Intermediate'), 'intermediate');
  assert.equal(M.toBackendLevel('Wizard'), 'beginner');
  const front = M.toFrontendAvailability(PROFILE.availability);
  assert.deepEqual(front, { 0: 0, 1: 60, 2: 60, 3: 0, 4: 60, 5: 60, 6: 45 });
  assert.deepEqual(M.toBackendAvailability(front), PROFILE.availability);
  const seed = createSeed().settings.availability;          // the demo's own format round-trips
  assert.deepEqual(M.toFrontendAvailability(M.toBackendAvailability(seed)), { ...seed });
});

test('Server timestamps become the learner\'s local day', () => {
  assert.equal(M.localDateKey('2026-11-29T20:30:00Z', 'Asia/Kolkata'), '2026-11-30');  // 02:00 next day
  assert.equal(M.localDateKey('2026-11-29T20:30:00Z', 'America/New_York'), '2026-11-29');
  assert.equal(M.localDateKey('2026-11-29T20:30:00Z', 'Not/AZone'), '2026-11-29');
  assert.equal(M.localDateKey(null), null);
  assert.equal(M.localDateKey('garbage'), null);
});

test('Profile → settings has every field the Settings screen and validateState() need', () => {
  const settings = M.toFrontendSettings(PROFILE, { name: 'Old', timezone: 'UTC' });
  assert.deepEqual(settings, {
    name: 'Asha', dailyGoal: 30, weeklyHours: 5, level: 'Intermediate', showPracticeTasks: true,
    availability: { 0: 0, 1: 60, 2: 60, 3: 0, 4: 60, 5: 60, 6: 45 }, objective: 'Build interactive websites',
    knownTopics: 'HTML, CSS', targetDate: '2027-01-31', timezone: 'Asia/Kolkata' });
  const state = { ...createSeed(), settings };
  assert.ok(validateState(state));
});

test('A profile update sends the full profile with only the changed fields replaced', () => {
  assert.deepEqual(M.toProfileUpdateBody(PROFILE, { dailyGoal: '45', name: '  Asha Rao ' }), {
    goal: 'Build interactive websites', level: 'intermediate', known_topics: ['HTML', 'CSS'],
    weekly_minutes: 300, availability: PROFILE.availability, target_date: '2027-01-31',
    daily_goal_minutes: 45, show_practice_tasks: true, timezone: 'Asia/Kolkata', name: 'Asha Rao' });
  const changed = M.toProfileUpdateBody(PROFILE, { level: 'Beginner', weeklyHours: 2.5,
    knownTopics: 'Loops,  Arrays ,', availability: { 0: 30, 1: 0, 2: 0, 3: 0, 4: 0, 5: 0, 6: 0 }, targetDate: '' });
  assert.equal(changed.level, 'beginner');
  assert.equal(changed.weekly_minutes, 150);
  assert.deepEqual(changed.known_topics, ['Loops', 'Arrays']);
  assert.equal(changed.availability.sun, 30);
  assert.equal(changed.target_date, null);
  assert.equal('name' in changed, false);                    // unchanged name isn't sent
});

test('A course detail becomes the nested course the views already render', () => {
  const course = M.toFrontendCourse(COURSE, 'Asia/Kolkata');
  assert.equal(course.difficulty, 'Advanced');
  assert.equal(course.color, 'peach');
  assert.equal(course.createdAt, '2026-11-01');
  assert.equal(course.completionPercent, 100);
  const [module] = course.modules;
  assert.equal(module.locked, true);
  const [lesson] = module.lessons;
  assert.deepEqual(lesson, {
    id: 'l1', title: 'Meet JavaScript', video: LESSON.video_url, videoMinutes: 10, unknownDuration: true,
    minutes: 15, status: 'completed', previousStatus: null, completedAt: '2026-11-30', locked: false, suggestedSkip: false,
    topicIds: ['Variables'], objectives: ['Explain JS'], prerequisites: [], description: '',
    hasPractice: true, sample: false, notes: null });
  const state = { ...createSeed(), courses: [course] };
  assert.ok(validateState(state));                            // the existing views accept it
  const summary = M.toFrontendCourse({ ...COURSE, modules: undefined });
  assert.equal(summary.modules, null);                        // a list item has no structure yet
});

test('Course form values become a course body (only the fields given)', () => {
  assert.deepEqual(M.toCourseBody({ title: ' JS ', subject: 'Web', description: ' Learn ', difficulty: 'Advanced' }),
    { title: 'JS', subject: 'Web', description: 'Learn', level: 'advanced' });
  assert.deepEqual(M.toCourseBody({ color: 'sage' }), { color: 'sage' });
});

test('Sessions and plan tasks use the frontend names', () => {
  assert.deepEqual(M.toFrontendSession({ id: 's1', date: '2026-11-30', minutes: 25, source: 'timer',
    course_id: 'c1', lesson_id: null, created_at: 'x' }),
  { id: 's1', date: '2026-11-30', minutes: 25, courseId: 'c1', lessonId: null, source: 'timer' });
  assert.deepEqual(M.toFrontendPlanTask({ id: 't1', course_id: 'c1', date: '2026-12-01', lesson_id: 'l1',
    revision_topic_id: null, title: 'L1', planned_minutes: 27.5, status: 'planned', long_session: false }),
  { id: 't1', courseId: 'c1', lessonId: 'l1', revisionTopicId: null, title: 'L1', minutes: 27.5,
    date: '2026-12-01', status: 'planned', longSession: false });
});

test('Path source and the latest import come through for the course page and import screen', () => {
  const mapped = M.toFrontendCourse({ ...COURSE, path_source: 'playlist_ai', path_fallback_reason: null,
    latest_import: { task_id: 't1', kind: 'playlist', state: 'running', error: null, error_code: null,
      links: ['https://www.youtube.com/playlist?list=PL1'], started_at: 'x', finished_at: null } });
  assert.deepEqual([mapped.pathSource, mapped.pathFallbackReason], ['playlist_ai', null]);
  assert.deepEqual(mapped.latestImport, { taskId: 't1', kind: 'playlist', state: 'running', error: null, code: null,
    links: ['https://www.youtube.com/playlist?list=PL1'] });
  const unknown = M.toFrontendCourse(COURSE);                  // older courses: nothing invented
  assert.deepEqual([unknown.pathSource, unknown.pathFallbackReason, unknown.latestImport], [null, null, null]);
});
