import { STORAGE_KEY, validateState, estimate, uid, dateKey } from './domain.js';
import { createSeed } from './data.js';
import { isConnected } from './api/config.js';
export let storageError = '';
export let corruptBackup = '';
export function migrateLegacy(old) {
  const base=createSeed();
  if(!old?.courses) throw new Error('Unsupported saved data');
  base.courses=old.courses.map(c=>({...c,prerequisites:c.prerequisites||[],modules:(c.modules||[{id:uid(),title:'Your lessons',lessons:c.lessons||[]}]).map(m=>({...m,locked:!!m.locked,lessons:m.lessons.map(l=>({...l,video:l.video||l.videoUrl||'',videoMinutes:l.videoMinutes||10,minutes:l.minutes||l.durationMinutes||estimate(l.videoMinutes,c.difficulty),status:l.status||(l.skipped?'skipped':l.completed?'completed':'not-started'),topicIds:l.topicIds||['Practice'],objectives:l.objectives||[],prerequisites:l.prerequisites||l.prerequisiteIds||[],notes:typeof l.notes==='object'?l.notes:typeof l.notes==='string'&&l.notes?{summary:'',keyConcepts:[],takeaways:[],revisionNotes:l.notes,practiceTasks:[],source:'manual',generatedAt:new Date().toISOString(),editedAt:new Date().toISOString()}:null}))}))}));
  base.sessions=(old.sessions||[]).map(s=>({...s,minutes:s.minutes??s.seconds/60}));
  base.history=old.history||[];base.attempts=old.attempts||[];base.plan=[];
  base.settings={...base.settings,...old.settings,dailyGoal:Math.max(10,Math.min(240,old.settings?.dailyGoal||30))};
  return base;
}
// Connected mode (VITE_API_URL set): the account's data comes from the server, so the workspace
// starts empty and is filled from API responses. The demo's localStorage data is neither read
// nor changed (Phase 10H offers to import it); nothing is written to localStorage either.
export function emptyWorkspace(settings = {}) {
  const base = createSeed();
  return { ...base, courses: [], sessions: [], history: [], attempts: [], plan: [], revisions: [],
    timer: null, quizDraft: null, wizardDraft: null,
    settings: { ...base.settings, name: '', ...settings } };
}
function load() {
  if (isConnected()) return emptyWorkspace();
  try {
    const raw=localStorage.getItem(STORAGE_KEY);
    if(raw){corruptBackup=raw;const parsed=JSON.parse(raw);if(!validateState(parsed))throw new Error('The saved data format could not be read.');corruptBackup='';return parsed;}
    const old=localStorage.getItem('learnpath-atlas-v1');
    if(old) return migrateLegacy(JSON.parse(old));
    const legacyCourses=localStorage.getItem('learnpath:courses');
    if(legacyCourses){
      const courses=JSON.parse(legacyCourses),profile=JSON.parse(localStorage.getItem('learnpath:profile')||'{}');
      return migrateLegacy({courses,settings:{...profile,dailyGoal:profile.dailyGoalMinutes||30},sessions:JSON.parse(localStorage.getItem('learnpath:studySessions')||'[]'),history:JSON.parse(localStorage.getItem('learnpath:activity')||'[]'),attempts:JSON.parse(localStorage.getItem('learnpath:quizAttempts')||'[]')});
    }
    return createSeed();
  }catch(e){storageError=`Your saved data could not be opened. A temporary sample workspace is shown. Reset the demo to save again. (${e.message})`;return createSeed();}
}
export const state=load();
export function save() {
  if(isConnected()) return true;   // connected: saved by the API call itself, never to localStorage
  if(corruptBackup) return false;
  try{localStorage.setItem(STORAGE_KEY,JSON.stringify(state));storageError='';return true;}
  catch{storageError='We couldn’t save your changes. Browser storage may be full or unavailable. Export your data, free some space, and try again.';return false;}
}
// Logout / account switch: drop everything that belonged to the previous account.
export function clearWorkspace(settings) {Object.keys(state).forEach(k=>delete state[k]);Object.assign(state,emptyWorkspace(settings));}
export function reset() {Object.keys(state).forEach(k=>delete state[k]);Object.assign(state,createSeed());corruptBackup='';storageError='';return save();}
export function tickDay() {const today=dateKey();state.plan.filter(t=>t.status==='planned'&&t.date<today).forEach(t=>{t.status='missed';});}
