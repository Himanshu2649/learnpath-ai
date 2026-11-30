// F5 study planner against FastAPI (Phase 10G). The server plans; the browser only shows plans:
//   GET    /api/study-plans                         your plans (summaries)
//   GET    /api/study-plans/{id}                    one plan: tasks, health, this week, flags
//   POST   /api/courses/{id}/study-plan             one course: create, or recalculate (FR-5.6)
//   POST   /api/study-plans                         combined plan (all / selected courses, one
//                                                   shared daily capacity): create or recalculate
//   DELETE /api/study-plans/{id}                    remove a plan; progress and history are kept
//   PATCH  /api/plan-tasks/{id}                     done / skipped (completes or skips the lesson)
//   POST   /api/study-plans/{id}/reschedule-missed  FR-5.4
//   POST   /api/study-plans/{id}/revision-tasks     FR-4.8 "Add revision to plan"
// All account-guarded: cancelled on logout, late answers dropped (Phase 10B session epochs).

import { toBackendAvailability, toFrontendAvailability } from './mappers.js';

// TaskOut → the task the existing task cards render (same field names as the demo's tasks).
export function toFrontendTask(t) {
  return {
    id: t.id, courseId: t.course_id, date: t.date, lessonId: t.lesson_id,
    revisionTopicId: t.revision_topic_id, title: t.title, minutes: t.planned_minutes,
    status: t.status, longSession: t.long_session,
  };
}

// PlanOut → what the planner view shows. Every number and label is the server's.
export function toFrontendPlan(p) {
  return {
    id: p.id, courseId: p.course_id, courseIds: [...(p.course_ids || [])], combined: p.combined, mode: p.course_mode,
    startDate: p.start_date, deadline: p.deadline, availability: toFrontendAvailability(p.availability),
    today: p.today, health: p.health, healthLabel: p.health_label, shortfall: p.shortfall_minutes,
    finishDate: p.finish_date, atRiskOptions: p.at_risk_options, thisWeek: p.this_week,
    needsRecalculation: p.needs_recalculation, reasons: [...(p.recalculation_reasons || [])],
    tasks: (p.tasks || []).map(toFrontendTask),
    movedPlanIds: p.moved_plan_ids || [], excludedCourseIds: p.excluded_course_ids || [],
    rescheduled: p.rescheduled ?? null,
  };
}

// The planner form → PlanSettings. `availability` is the view's {0: Sun … 6: Sat}.
export function toPlanBody({ startDate, deadline, availability }) {
  return { start_date: startDate, deadline, availability: toBackendAvailability(availability) };
}

export function createPlannerService(auth) {
  const { client } = auth;
  const call = run => auth.forCurrentAccount(run);
  return {
    list: () => call(signal => client.get('/api/study-plans', { signal })),
    get: planId => call(signal => client.get(`/api/study-plans/${planId}`, { signal })).then(toFrontendPlan),
    saveCourse: (courseId, settings) => call(signal => client.post(`/api/courses/${courseId}/study-plan`, toPlanBody(settings), { signal })).then(toFrontendPlan),
    // courseIds: null = every eligible course ("all"); a list = those courses in that order ("selected").
    saveCombined: (settings, { courseIds = null, moveExisting = false } = {}) => call(signal => client.post('/api/study-plans',
      { ...toPlanBody(settings), course_ids: courseIds, move_existing_plans: moveExisting }, { signal })).then(toFrontendPlan),
    remove: planId => call(signal => client.delete(`/api/study-plans/${planId}`, { signal })),
    setTask: (taskId, status) => call(signal => client.patch(`/api/plan-tasks/${taskId}`, { status }, { signal })).then(toFrontendPlan),
    rescheduleMissed: planId => call(signal => client.post(`/api/study-plans/${planId}/reschedule-missed`, {}, { signal })).then(toFrontendPlan),
    addRevision: (planId, topicId) => call(signal => client.post(`/api/study-plans/${planId}/revision-tasks`, { topic_id: topicId }, { signal })).then(toFrontendPlan),
  };
}
