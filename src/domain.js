export const STORAGE_KEY = 'learnpath:atlas:v3';
export const RULES = Object.freeze({ weak: 60, strong: 80, minimumTopicAnswers: 3, activeDayMinutes: 10, minimumSessionMinutes: 1 });
export const uid = () => globalThis.crypto?.randomUUID?.() || `id-${Date.now()}-${Math.random().toString(16).slice(2)}`;
export const dateKey = (date = new Date()) => {
  if (typeof date === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(date)) return date;
  const d = new Date(date);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
};
export const addDays = (date, days) => { const d = new Date(`${typeof date === 'string' ? date : dateKey(date)}T12:00:00`); d.setDate(d.getDate() + days); return dateKey(d); };
export const lessons = course => course.modules.flatMap(m => m.lessons);
export const activeLessons = course => lessons(course).filter(l => l.status !== 'skipped');
export const progress = course => { const all = activeLessons(course); return all.length ? Math.round(all.filter(l => l.status === 'completed').length / all.length * 100) : 0; };
export const courseStatus = c => progress(c) === 100 ? 'completed' : activeLessons(c).some(l => l.status === 'completed' || l.status === 'in-progress') ? 'in-progress' : 'not-started';
export const duration = c => activeLessons(c).reduce((n,l) => n + l.minutes, 0);
export const remaining = c => activeLessons(c).filter(l => l.status !== 'completed').reduce((n,l) => n + l.minutes, 0);
export const estimate = (videoMinutes, level, practice = true) => (Number(videoMinutes) || 10) * ({ Beginner: 1.5, Intermediate: 1.25, Advanced: 1.1 }[level] || 1.5) + (practice ? 5 : 0);
export function isAvailable(course, lesson) {
  return lesson.status !== 'skipped' && (lesson.prerequisites || []).every(id => { const p = lessons(course).find(l => l.id === id); return p && ['completed','skipped'].includes(p.status); });
}
export const nextLesson = c => activeLessons(c).find(l => l.status !== 'completed' && isAvailable(c,l));
export function wirePrerequisites(modules) { let previous; return modules.map(m => ({ ...m, lessons: m.lessons.map(l => { const result = { ...l, prerequisites: previous ? [previous] : [] }; previous = l.id; return result; }) })); }
const templates = {
  javascript: [
    ['The foundations', ['Meet JavaScript', 'Variables & data types', 'Operators & expressions']],
    ['Think like a developer', ['Conditionals & logic', 'Loops & iteration', 'Functions & scope']],
    ['Work with data', ['Arrays & their methods', 'Objects & destructuring', 'Working with JSON']],
    ['Bring it to life', ['The document object model', 'Events & interaction', 'Build a habit tracker']]
  ],
  design: [
    ['See with intention', ['What makes good design?', 'The principles of hierarchy', 'Color & contrast']],
    ['Understand your users', ['Research fundamentals', 'User journeys & flows', 'Information architecture']],
    ['From idea to interface', ['Wireframing essentials', 'Prototyping interactions', 'Usability testing']]
  ],
  python: [
    ['A new way to think', ['Hello, Python', 'Variables & types', 'Control flow']],
    ['Structure your ideas', ['Functions & modules', 'Lists & dictionaries', 'Working with files']],
    ['Build something useful', ['Errors & debugging', 'Your first Python project']]
  ],
  general: [
    ['Build your foundation', ['Define the core concepts', 'Explore the essential vocabulary', 'Connect ideas with examples']],
    ['Put knowledge to work', ['Break down a real problem', 'Practice the key techniques', 'Apply your understanding']],
    ['Make it your own', ['Review & strengthen weak areas', 'Create a small project', 'Reflect & plan your next step']]
  ]
};
export function subjectKey(course) {
  const text = `${course.subject} ${course.title}`.toLowerCase();
  if (/javascript|web development|frontend/.test(text)) return 'javascript';
  if (/design|ux|ui\b/.test(text)) return 'design';
  if (/python|data science/.test(text)) return 'python';
  return 'general';
}
const topicMap = { javascript: [['Variables'],['Functions'],['Arrays'],['DOM']], design: [['Hierarchy','Accessibility'],['Research'],['Hierarchy','Accessibility']], python: [['Types','Control flow'],['Functions','Types'],['Control flow']], general: [['Recall'],['Practice'],['Recall','Practice']] };
const resourceMap = { javascript: 'https://www.youtube.com/watch?v=W6NZfCO5SIk', python: 'https://www.youtube.com/watch?v=rfscVS0vtbw', design: 'https://www.youtube.com/watch?v=c9Wg6Cb_YlU' };
export function recommendedPrerequisites(course) { return ({javascript:['Basic HTML & CSS','Comfort with a code editor'],python:['Basic computer literacy'],design:['Familiarity with digital products'],general:['A clear learning objective']})[subjectKey(course)]; }
export function generatePath(course, goal = course.goal || {}, oldModules = []) {
  const key = subjectKey(course), known = (goal.knownTopics || '').toLowerCase().split(',').map(s => s.trim()).filter(Boolean);
  const old = lessons({modules:oldModules}), claimed = new Set();
  const modules = templates[key].map(([title, titles], index) => {
    if (oldModules[index]?.locked) return structuredClone(oldModules[index]);
    return { id: oldModules[index]?.id || uid(), title, locked: false, lessons: titles.map((title, i) => {
      const video = course.resources?.[index * 3 + i] || `${resourceMap[key] || course.video || ''}${resourceMap[key] ? `&t=${(index * 3 + i) * 600}s` : ''}`;
      // Several lessons can share one course video; never let two new lessons claim the same old record.
      const positional = oldModules[index]?.lessons[i];
      const existing = video ? old.find(l => l.video === video && !claimed.has(l.id)) : positional && !claimed.has(positional.id) ? positional : undefined;
      if (existing) claimed.add(existing.id);
      if (existing?.locked) return structuredClone(existing);
      const topicIds = topicMap[key][index] || ['Practice'];
      const videoMinutes = [10,12,15][i%3];
      return { id: existing?.id || uid(), title, video, videoMinutes, unknownDuration: false, minutes: estimate(videoMinutes, goal.level || course.difficulty),
        status: existing && existing.video === video ? existing.status : 'not-started', completedAt: existing?.completedAt,
        locked: false, sampleSubject:key, suggestedSkip: topicIds.every(t => known.includes(t.toLowerCase())), topicIds,
        objectives: [`Explain ${title.toLowerCase()} in your own words`, `Apply ${topicIds[0].toLowerCase()} in a practical example`], prerequisites: [], notes: existing?.notes || null, sample: true };
    }) };
  });
  // Preserve locked records wherever they were moved, then order prerequisites for newly generated records.
  oldModules.slice(modules.length).forEach(m => { if (m.locked || m.lessons.some(l => l.locked)) modules.push(structuredClone(m)); });
  const lockedLessons = old.filter(l => l.locked);
  modules.forEach(m => { m.lessons = m.lessons.filter(l => !lockedLessons.some(o => o.id === l.id)); });
  oldModules.forEach((m,index) => m.lessons.filter(l => l.locked).forEach(l => {
    modules[Math.min(index,modules.length-1)].lessons.splice(Math.min(m.lessons.indexOf(l),modules[Math.min(index,modules.length-1)].lessons.length),0,structuredClone(l));
  }));
  const ordered = wirePrerequisites(modules);
  ordered.forEach((m,i) => { if(oldModules[i]?.locked) ordered[i]=structuredClone(oldModules[i]); else m.lessons.forEach(l => { const original = old.find(o => o.id === l.id && o.locked); if (original) l.prerequisites = [...original.prerequisites]; }); });
  return ordered;
}
export const prerequisiteViolations = course => {
  const list = lessons(course), positions = new Map(list.map((l,i) => [l.id,i]));
  return list.flatMap((l,i) => (l.prerequisites || []).filter(id => !positions.has(id) || positions.get(id) >= i).map(id => ({ lessonId:l.id, prerequisiteId:id })));
};
export function removeBrokenPrerequisites(course) {
  const broken = prerequisiteViolations(course);
  lessons(course).forEach(l => { l.prerequisites = (l.prerequisites || []).filter(id => !broken.some(b => b.lessonId === l.id && b.prerequisiteId === id)); });
}
export function scoreQuiz(bank, answers) {
  let correct = 0; const topics = {};
  const review = bank.map(q => {
    const selected = answers[q.id] === undefined ? null : Number(answers[q.id]);
    const isCorrect = selected !== null && selected === q.answer;
    correct += Number(isCorrect);
    topics[q.topic] ||= {correct:0,total:0,answered:0};
    topics[q.topic].total++; topics[q.topic].answered += Number(selected !== null); topics[q.topic].correct += Number(isCorrect);
    return { ...q, selected, isCorrect };
  });
  return { score: bank.length ? Math.round(correct / bank.length * 100) : 0, correct, total:bank.length, topics, review };
}
export function topicPerformance(attempts, courseId) {
  const relevant = attempts.filter(a => a.courseId === courseId).sort((a,b) => b.completedAt.localeCompare(a.completedAt));
  const names = [...new Set(relevant.flatMap(a => Object.keys(a.topics || {})))];   // an attempt without topic counts adds nothing
  return names.map(topic => {
    const recent = relevant.filter(a => a.topics?.[topic]).slice(0,3);
    const {correct,total,answered} = recent.reduce((n,a) => ({ correct:n.correct+a.topics[topic].correct, total:n.total+a.topics[topic].total, answered:n.answered+(a.topics[topic].answered ?? a.topics[topic].total) }), {correct:0,total:0,answered:0});
    const accuracy = total ? correct/total*100 : 0, score=Math.round(accuracy*10)/10;
    return {topic,correct,total,answered,score,status:answered<3?'Not enough data':accuracy<60?'Weak':accuracy<80?'Needs review':'Strong'};
  });
}
export function selectQuestions(bank, course, attempts, scope = {}, count = 10) {
  let pool = bank.map((q,i) => ({...q,difficulty:q.difficulty || (i%3)+1,sourceLessonId:lessons(course).find(l => l.topicIds.includes(q.topic))?.id}));
  if (scope.topic) return pool.filter(q => q.topic === scope.topic).slice(0,count);
  if (scope.lessonId || scope.moduleId) {
    const selected = scope.lessonId ? lessons(course).filter(l => l.id===scope.lessonId) : course.modules.find(m => m.id===scope.moduleId)?.lessons || [];
    const topics = new Set(selected.flatMap(l => l.topicIds));
    return pool.filter(q => topics.has(q.topic)).slice(0,count);
  }
  const previous = attempts.filter(a=>a.courseId===course.id).sort((a,b)=>b.completedAt.localeCompare(a.completedAt))[0];
  const target = !previous ? 1 : previous.score>=80 ? Math.min(3,(previous.difficulty||1)+1) : previous.score<50 ? Math.max(1,(previous.difficulty||1)-1) : previous.difficulty||1;
  pool.sort((a,b)=>Math.abs(a.difficulty-target)-Math.abs(b.difficulty-target));
  const weak = new Set(topicPerformance(attempts,course.id).filter(t=>['Weak','Needs review'].includes(t.status)).map(t=>t.topic));
  const recentTopics = new Set(lessons(course).filter(l=>l.status==='completed').sort((a,b)=>(b.completedAt||'').localeCompare(a.completedAt||'')).slice(0,3).flatMap(l=>l.topicIds));
  const selected = [], take = (predicate,n) => pool.filter(q=>!selected.some(s=>s.id===q.id)&&predicate(q)).slice(0,n).forEach(q=>selected.push(q));
  const size = Math.min(count,pool.length);
  take(q=>weak.has(q.topic),Math.round(size*.5));
  take(q=>recentTopics.has(q.topic),Math.round(size*.3));
  take(()=>true,size-selected.length);
  return selected;
}
export const studyMinutes = (state, date, courseId) => state.sessions.filter(s => (!date || s.date === date)&&(!courseId || s.courseId===courseId)).reduce((n,s)=>n+s.minutes,0);
export function streaks(state, today = dateKey(), courseId) {
  const daily = {};
  state.sessions.filter(s=>!courseId||s.courseId===courseId).forEach(s=>{ daily[s.date]=(daily[s.date]||0)+s.minutes; });
  const dates = new Set(Object.keys(daily).filter(d=>daily[d]>=10));
  state.history.filter(h=>h.type==='lesson'&&(!courseId||h.courseId===courseId)).forEach(h=>dates.add(h.date));
  state.attempts.filter(a=>!courseId||a.courseId===courseId).forEach(a=>dates.add(dateKey(a.completedAt)));
  let longest=0,run=0,prev;
  [...dates].filter(d=>d<=today).sort().forEach(d=>{ run=prev&&addDays(prev,1)===d?run+1:1; longest=Math.max(longest,run); prev=d; });
  let current=0,cursor=dates.has(today)?today:addDays(today,-1);
  while(dates.has(cursor)){current++;cursor=addDays(cursor,-1);}
  return {current,longest,dates};
}
export function addEvent(state,type,title,courseId,date=dateKey()) { state.history.unshift({id:uid(),type,title,courseId,date,timestamp:new Date().toISOString()}); }
export function logSession(state,session) {
  if(!Number.isFinite(session.minutes)||session.minutes<1||session.minutes>1440||session.date>dateKey()) return false;
  const id=uid(); state.sessions.unshift({...session,id}); addEvent(state,'session',`${Math.round(session.minutes*10)/10} min study session`,session.courseId,session.date); state.history[0].sessionId=id; return true;
}
export function completeLesson(state,course,lesson,today=dateKey()) {
  if(lesson.status==='completed'||!isAvailable(course,lesson)) return false;
  lesson.status='completed'; lesson.completedAt=today;
  addEvent(state,'lesson',lesson.title,course.id,today);
  state.plan.filter(t=>t.lessonId===lesson.id&&!t.revisionTopicId).forEach(t=>{t.status='done';});
  return true;
}
export function setSkipped(state,course,lesson) {
  if(lesson.status==='skipped'){ lesson.status=lesson.previousStatus||'not-started';delete lesson.previousStatus; }
  else { lesson.previousStatus=lesson.status; lesson.status='skipped'; lesson.suggestedSkip=false; }
  if(state.planner&&state.plan?.length) state.plan=schedule(state,dateKey(),true).tasks;
}
export function validatePlan(prefs) {
  if(!prefs.startDate || !prefs.deadline) return 'Choose a start date and a deadline.';
  if(prefs.deadline<prefs.startDate) return 'The deadline must be on or after the start date.';
  const values=Object.values(prefs.availability);
  if(values.some(v=>!Number.isFinite(Number(v))||Number(v)<0||Number(v)>1440)) return 'Daily availability must be between 0 and 1,440 minutes.';
  if(!values.some(v=>Number(v)>0)) return 'Add study time to at least one weekday.';
  return '';
}
export function schedule(state,today=dateKey(),fromToday=false) {
  const prefs=state.planner;
  const error=validatePlan(prefs);
  if(error) return {tasks:state.plan||[],error,health:'At risk',shortfall:0};
  const courses=state.courses.filter(c=>prefs.courseId==='all'||c.id===prefs.courseId);
  const ids=new Set(courses.map(c=>c.id));
  const existingCourses=new Set(state.courses.map(c=>c.id));
  const kept=(state.plan||[]).filter(t=>existingCourses.has(t.courseId)&&(!ids.has(t.courseId)||['done','skipped'].includes(t.status)));
  const done=new Set(kept.filter(t=>['done','skipped'].includes(t.status)).map(t=>t.revisionTopicId?`revision-${t.courseId}-${t.revisionTopicId}`:t.lessonId));
  const revisions=(state.revisions||[]).filter(r=>ids.has(r.courseId)&&!done.has(`revision-${r.courseId}-${r.topic}`));
  const queue=[];
  for(const course of courses){
    const list=lessons(course);
    const pushRevision=l=>revisions.filter(r=>r.courseId===course.id&&r.sourceLessonId===l.id).forEach(r=>queue.push({id:`revision-${r.id}`,courseId:course.id,lessonId:r.sourceLessonId,revisionTopicId:r.topic,title:`Revise: ${r.topic}`,minutes:15,prerequisites:[l.id]}));
    for(const l of list){
      if(!['completed','skipped'].includes(l.status)&&!done.has(l.id)) queue.push({id:`task-${l.id}`,courseId:course.id,lessonId:l.id,title:l.title,minutes:l.minutes,prerequisites:l.prerequisites||[]});
      pushRevision(l);
    }
  }
  const max=Math.max(...Object.values(prefs.availability).map(Number));
  let cursor=fromToday&&today>prefs.startDate?today:prefs.startDate;
  const used={}; kept.filter(t=>t.status!=='skipped').forEach(t=>{used[t.date]=(used[t.date]||0)+t.minutes;});
  const available=date=>Number(prefs.availability[new Date(`${date}T12:00:00`).getDay()]||0);
  const tasks=[];
  const placed=new Set(courses.flatMap(c=>lessons(c).filter(l=>['completed','skipped'].includes(l.status)).map(l=>l.id)));
  kept.filter(t=>t.status==='done'&&!t.revisionTopicId).forEach(t=>placed.add(t.lessonId));
  let pending=[...queue],guard=0;
  while(pending.length&&guard++<queue.length+1){
    const index=pending.findIndex(t=>t.prerequisites.every(id=>placed.has(id)));
    if(index<0) return {tasks:[...kept,...tasks],error:'A prerequisite is missing or circular. Fix the learning path before planning.',health:'At risk',shortfall:0};
    const task=pending.splice(index,1)[0];
    let dayGuard=0;
    while(dayGuard++<3660){
      const capacity=available(cursor),filled=used[cursor]||0,long=task.minutes>max;
      if(capacity>0&&(long?filled===0:filled+task.minutes<=capacity)){
        tasks.push({...task,date:cursor,status:cursor<today?'missed':'planned',longSession:long}); used[cursor]=filled+task.minutes;
        if(!task.revisionTopicId) placed.add(task.lessonId);
        break;
      }
      cursor=addDays(cursor,1);
    }
  }
  const all=[...kept,...tasks].sort((a,b)=>a.date.localeCompare(b.date));
  const shortfall=tasks.filter(t=>t.date>prefs.deadline).reduce((n,t)=>n+t.minutes,0);
  return {tasks:all,shortfall,finishDate:tasks.at(-1)?.date||today,health:shortfall?'At risk':tasks.some(t=>t.status==='missed')?'Behind':'On track'};
}
export function planHealth(state,today=dateKey()) {
  const active=state.plan.filter(t=>!['done','skipped'].includes(t.status));
  const shortfall=active.filter(t=>t.date>state.planner.deadline).reduce((n,t)=>n+t.minutes,0);
  return {health:shortfall?'At risk':active.some(t=>t.date<today)?'Behind':'On track',shortfall,finishDate:state.plan.at(-1)?.date||today};
}
export function validateState(s) {
  if(!s?.planner||!Array.isArray(s.revisions)||!s?.settings||!Number.isFinite(s.settings.dailyGoal)||s.settings.dailyGoal<10||s.settings.dailyGoal>240||typeof s.settings.name!=='string') return false;
  return !!s&&s.version===3&&Array.isArray(s.courses)&&Array.isArray(s.sessions)&&Array.isArray(s.plan)&&Array.isArray(s.attempts)&&Array.isArray(s.history)&&!!s.settings?.availability&&s.courses.every(c=>typeof c.title==='string'&&Array.isArray(c.modules)&&c.modules.every(m=>Array.isArray(m.lessons)&&m.lessons.every(l=>typeof l.title==='string'&&Number.isFinite(l.minutes)&&Array.isArray(l.topicIds)&&Array.isArray(l.prerequisites))));
}
export const safeURL = value => { try { const u=new URL(value); return ['http:','https:'].includes(u.protocol)?u.href:''; } catch{return '';} };
export const playlistURL = value => { if(!value)return true; try{const u=new URL(value);return ['youtube.com','www.youtube.com','m.youtube.com','youtu.be','vimeo.com','www.vimeo.com'].includes(u.hostname)&&u.protocol==='https:';}catch{return false;} };
