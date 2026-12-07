import 'bootstrap/dist/css/bootstrap.min.css';
import '@fontsource/dm-sans/400.css';
import '@fontsource/dm-sans/500.css';
import '@fontsource/dm-sans/600.css';
import '@fontsource/dm-sans/700.css';
import '@fontsource/instrument-serif/400.css';
import '@fontsource/instrument-serif/400-italic.css';
import './styles.css';
import {state,save,reset,tickDay,storageError,corruptBackup,clearWorkspace,migrateLegacy} from './store.js';
import {apiConfig,isConnected} from './api/config.js';
import {createSessionStore} from './api/session.js';
import {createAuthService,formErrors} from './api/auth.js';
import {checkHealth} from './api/client.js';
import {KINDS} from './api/errors.js';
import {authShell,authView,unreachableView,privacyView,forgotView,resetView} from './auth-views.js';
import {createCourseService} from './api/courses.js';
import {createCourseActions} from './course-actions.js';
import {createSharingActions} from './sharing-actions.js';
import {createNotesService} from './api/notes.js';
import {createChatService} from './api/chat.js';
import {configureChat,resetChat,chatPage,loadConversations,bindChatEvents,scrollToLatest,chat as shishpalChat} from './shishpal/chat.js';
import {createNotesActions} from './notes-actions.js';
import {createProgressService} from './api/progress.js';
import {createProgressActions} from './progress-actions.js';
import {createQuizService} from './api/quizzes.js';
import {createQuizActions} from './quiz-actions.js';
import {createPlannerService} from './api/planner.js';
import {createPlannerActions} from './planner-actions.js';
import {createLocalImportService} from './api/local-import.js';
import {createImportActions} from './import-actions.js';
import {serverStreak} from './server-metrics.js';
import {localDateKey} from './api/mappers.js';
import * as D from './domain.js';
import {banks,sampleNotes} from './data.js';
import * as V from './views.js';
import {mountCompanion} from './shishpal/companion.js';
import {e,icon,link,btn,badge,time,dayLabel,field,selectField,textarea,heading} from './components.js';
import { plural } from './plural.js';
const app=document.querySelector('#app'),modal=document.querySelector('#modal');
let confirmAction=null,modalFormAction=null,toastTimeout,lastFocus=null;
// ---- Connected mode (Phase 10B): accounts against FastAPI. Demo mode never creates these. ----
const connected=isConnected();
const session=connected?createSessionStore():null;
const auth=connected?createAuthService({baseUrl:apiConfig.baseUrl,session,onSessionEnded:reason=>sessionEnded(reason)}):null;
const courseApi=connected?createCourseService(auth):null;
const notesApi=connected?createNotesService(auth):null;
const chatApi=connected?createChatService(auth):null; // Shishpal AI chat (Phase 1, src/shishpal/chat.js)
let notesUi=null; // F2 connected handlers (src/notes-actions.js)
const progressApi=connected?createProgressService(auth):null;
let progressUi=null; // F3 connected handlers (src/progress-actions.js)
const quizApi=connected?createQuizService(auth):null;
let quizUi=null; // F4 connected handlers (src/quiz-actions.js)
const plannerApi=connected?createPlannerService(auth):null;
let plannerUi=null; // F5 connected handlers (src/planner-actions.js)
const importApi=connected?createLocalImportService(auth):null;
let importUi=null; // Phase 10H: demo data → account (src/import-actions.js)
let sharingUi=null; // tutor sharing with invite codes (src/sharing-actions.js)
let courseUi=null; // F1 connected handlers (src/course-actions.js), created once the helpers below exist
let booting=connected,bootError=null,authNotice='',expiryTimer=null;
V.ui.connected=connected;
// Actions that work in connected mode so far. Everything else is connected in 10C–10H; until then it
// is refused with a message instead of changing data that would only live in this tab.
const CONNECTED_ACTIONS=new Set(['account-export','account-delete','menu-toggle','menu-close','modal-close','confirm-action','retry-view','clear-search','goal-edit','logout','session-retry','planner-today','planner-week','week-prev','week-next','planner-focus-time','planner-extend',
  'goal-back','module-add','module-edit','lesson-add','lesson-edit','notes-edit','manual-log']); // + every action in course-actions.js / notes-actions.js
const CONNECTED_FORMS=new Set(['login-form','register-form','forgot-form','reset-form','settings-form','course-form','import-form','goal-form','quiz-form','planner-form']);
const NOT_CONNECTED_YET='This part isn’t connected to your account yet. Nothing was changed.';
function applyAccount(result){state.settings={...state.settings,...result.settings};V.ui.account={email:result.user.email,role:result.user.role};scheduleExpiry();}
function scheduleExpiry(){clearTimeout(expiryTimer);const ms=(session?.expiresAt||0)-Date.now();if(ms>0)expiryTimer=setTimeout(()=>auth.expire(),Math.min(ms,2**31-1));}
// Called for logout, expiry and any rejected token: forget everything of that account.
function sessionEnded(reason){clearTimeout(expiryTimer);bootError=null;courseUi?.stopPolling();notesUi?.reset();progressUi?.reset();quizUi?.reset();plannerUi?.reset();importUi?.reset();resetChat();V.ui.sharing={};V.ui.importTask=null;V.ui.importPreview=null;V.ui.goalStep=1;clearWorkspace();V.ui.account=null;closeModalIfOpen();
  const here=location.hash.replace(/^#\/?/,'');authNotice=reason==='expired'?'Your session has ended. Please log in again.':reason==='deleted'?'Your account and all of its data were deleted.':'';
  const next=reason==='expired'&&here&&!/^(login|register)/.test(here)?`?next=${encodeURIComponent(here)}`:'';
  if(location.hash!==`#/login${next}`)location.hash=`/login${next}`;else render();if(reason==='logout')toast('You’ve logged out. See you soon.');}
function closeModalIfOpen(){if(modal.open)closeModal();}
// Settings → Download my data (connected): the server's copy of everything, as a JSON file.
async function exportAccount(el){if(el.disabled)return;el.disabled=true;el.setAttribute('aria-busy','true');
  try{const data=await auth.exportAccount();download(JSON.stringify(data,null,2),`learnpath-account-${D.dateKey()}.json`);toast('Your data download is ready.');}
  catch(error){if(error.kind!==KINDS.ABORTED)toast(error.userMessage,true);}
  finally{el.disabled=false;el.removeAttribute('aria-busy');}}
function download(text,name){const url=URL.createObjectURL(new Blob([text],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download=name;a.click();URL.revokeObjectURL(url);}
// Settings → Delete my account: password again, then the server deletes everything and the session ends.
function deleteAccountForm(){return `<form id="delete-account-form" novalidate><div class="form-error" role="alert" tabindex="-1"></div><p class="dialog-description">This permanently deletes your account and everything in it: courses, notes, quiz attempts, study sessions, plans and progress. It cannot be undone. Download your data first if you want a copy.</p>${field('password','Your password *','','password','required maxlength="128" autocomplete="current-password"')}<div class="dialog-actions">${btn('modal-close','Cancel','btn btn-outline')}<button type="submit" class="btn btn-danger">Delete my account</button></div></form>`;}
async function deleteAccount(form){if(!validation(form))return;const password=form.elements.namedItem('password').value;busy(form,true,'Deleting…');
  try{await auth.deleteAccount(password);}
  catch(error){if(error.kind===KINDS.ABORTED)return;busy(form,false);if(error.kind===KINDS.RATE_LIMITED){validation(form,{password:error.userMessage});return;}showApiError(form,error,{password:'password'});}}
async function boot(){booting=true;bootError=null;render();
  checkHealth(auth.client,{timeout:90_000}).catch(()=>{}); // wakes a sleeping free backend while the learner types; result unused
  try{const result=await auth.restore();if(result){applyAccount(result);await courseUi.loadWorkspace();progressUi.restore();await quizUi.restore();importUi.detect();}}
  catch(error){if(error.kind!==KINDS.UNAUTHORIZED&&error.kind!==KINDS.ABORTED)bootError=error;}
  booting=false;render(true);routeLoaded();}
// Each feature loads its server data for the page shown, only with a session (logged out = no API calls).
function routeLoaded(){if(!session?.isAuthenticated)return;courseUi?.onRoute();sharingUi?.onRoute();notesUi?.onRoute();progressUi?.onRoute();quizUi?.onRoute();plannerUi?.onRoute(route().parts);}
function busy(form,on,label){const b=form.querySelector('[type=submit]');if(!b)return;if(on){b.dataset.label=b.innerHTML;b.disabled=true;b.setAttribute('aria-busy','true');b.textContent=label;}else{b.disabled=false;b.removeAttribute('aria-busy');if(b.dataset.label)b.innerHTML=b.dataset.label;}}
function showApiError(form,error,fields){if(error.kind===KINDS.ABORTED)return;const errors=formErrors(error,fields);if(Object.keys(errors).length){validation(form,errors);return;}
  const summary=form?.querySelector('.form-error');if(summary){summary.textContent=error.userMessage;summary.focus();}else toast(error.userMessage,true);}
let authInFlight=false;
let resetToken=null,forgotSent='';
async function submitForgot(form){if(authInFlight)return;const v=formData(form);if(!validation(form,v.email.trim()?{}:{email:'Please enter your email address.'}))return;
  busy(form,true,'Sending…');authInFlight=true;
  try{forgotSent=await auth.forgotPassword(v.email);render(true);}
  catch(error){busy(form,false);showApiError(form,error.code==='password_reset_unavailable'?{kind:KINDS.UNEXPECTED,userMessage:'Password reset isn’t available on this server yet, so nothing was sent. Please contact the person who runs this LearnPath.'}:error);}
  finally{authInFlight=false;}}
async function submitReset(form){if(authInFlight||!resetToken)return;const v=formData(form),errors={};
  if(v.password.length<8)errors.password='Use at least 8 characters.';else if(v.password!==v.confirm)errors.confirm='The two passwords don’t match.';
  if(!validation(form,errors))return;busy(form,true,'Saving…');authInFlight=true;
  try{const result=await auth.resetPassword({token:resetToken,password:v.password});resetToken=null;clearWorkspace();applyAccount(result);authNotice='';
    try{await courseUi.loadWorkspace();progressUi.restore();await quizUi.restore();importUi.detect();}catch(error){if(error.kind===KINDS.ABORTED)return;bootError=error;render();return;}
    navigate('dashboard');toast('Your password was changed. Every other device was signed out.');}
  catch(error){busy(form,false);form.querySelector('[name=password]').value='';form.querySelector('[name=confirm]').value='';
    showApiError(form,error.code==='invalid_reset_token'?{kind:KINDS.UNEXPECTED,userMessage:'This reset link is invalid, already used or expired. Ask for a new one from “Forgot your password?”.'}:error);}
  finally{authInFlight=false;}}
async function submitAuth(form,register){if(authInFlight)return;const v=formData(form),errors={};if(register&&!v.name.trim())errors.name='Please enter the name you’d like to use.';
  if(!validation(form,errors))return;busy(form,true,register?'Creating your account…':'Logging in…');authInFlight=true;
  const slow=setTimeout(()=>{const b=form.querySelector('[type=submit]');if(b?.disabled)b.textContent='Waking the server…';toast('The server is waking up. This can take up to a minute; please keep this page open.');},8000);
  try{const result=register?await auth.register(v):await auth.login(v);clearWorkspace();applyAccount(result);authNotice='';
    try{await courseUi.loadWorkspace();progressUi.restore();await quizUi.restore();importUi.detect();}catch(error){if(error.kind===KINDS.ABORTED)return;bootError=error;render();return;}
    const next=form.dataset.next&&!/^(login|register)/.test(form.dataset.next)?form.dataset.next:'dashboard';navigate(next);toast(register?'Welcome to your learning atlas.':`Welcome back, ${state.settings.name}.`);}
  catch(error){busy(form,false);form.querySelector('[name=password]').value='';
    if(error.kind===KINDS.TIMEOUT||(register&&error.kind===KINDS.NETWORK)){showApiError(form,{kind:KINDS.UNEXPECTED,userMessage:register?'We didn’t get the server’s answer. Trying again is safe: if your account was already created, you’ll simply be logged in.':'The server took too long to answer. Please try again.'});return;}
    if(error.kind===KINDS.UNAUTHORIZED)showApiError(form,{kind:KINDS.UNEXPECTED,userMessage:'That email and password don’t match an account.'});
    else if(error.code==='email_taken')validation(form,{email:'An account with this email already exists. Log in instead?'});
    else showApiError(form,error);}
  finally{clearTimeout(slow);authInFlight=false;}}
const nav=[['dashboard','home','Overview'],['courses','book','My courses'],['paths','map','Learning paths'],['planner','calendar','Study planner'],['quizzes','quiz','Practice & quizzes'],['progress','chart','My progress'],...(connected?[['shishpal','chat','Ask Shishpal']]:[])]; // the AI chat needs an account
function route(){const raw=location.hash.replace(/^#\/?/,'')||'dashboard';const [path,query='']=raw.split('?');return {parts:path.split('/'),params:new URLSearchParams(query)};}
function navigate(path){if(location.hash===`#/${path}`)render();else location.hash=`/${path}`;}
function toast(message,error=false){const node=document.querySelector('#toast');clearTimeout(toastTimeout);node.className=`visible ${error?'error':''}`;node.innerHTML=`${icon(error?'info':'check')}<span>${e(message)}</span>`;toastTimeout=setTimeout(()=>{node.className='';},4500);}
function persist(message,redraw=true){const ok=save();if(redraw)render();if(ok&&message)toast(message);if(!ok){if(!redraw)render();toast('Changes could not be saved. See the storage message above.',true);}return ok;}
function shell(content){const {parts}=route(),active=({course:'courses',path:'paths',goal:'paths',lesson:'courses',quiz:'quizzes',results:'quizzes'})[parts[0]]||parts[0],streak=connected?serverStreak(null):D.streaks(state);return `<div class="app-layout"><aside class="sidebar" id="sidebar" aria-label="Workspace"><a class="brand" href="#/dashboard"><span class="brand-mark">${icon('book')}</span><span>learnpath<span class="brand-ai">AI</span><small>YOUR LEARNING ATLAS</small></span></a><span class="sidebar-label">YOUR WORKSPACE</span><nav aria-label="Main navigation">${nav.map(([path,name,label])=>`<a href="#/${path}" class="nav-item ${active===path?'active':''}" ${active===path?'aria-current="page"':''}>${icon(name)}<span>${label}</span>${path==='courses'?`<small>${state.courses.length}</small>`:path==='dashboard'?'<span class="nav-active-dot"></span>':''}</a>`).join('')}</nav><div class="sidebar-bottom"><div class="sidebar-quote"><span class="quote-spark">✳</span><p>Stay curious.<br>Go a little further.</p><span>A LITTLE, EVERY DAY.</span></div><a href="#/settings" class="nav-item ${active==='settings'?'active':''}">${icon('settings')}<span>Settings & preferences</span></a><a class="profile-card" href="#/settings"><span class="avatar">${e(state.settings.name.slice(0,1).toUpperCase())}</span><span><strong>${e(state.settings.name)}</strong><small>Lifelong learner</small></span>${icon('chevron')}</a><span class="local-indicator"><i></i>${connected?'Saved to your account':'Saved on this device'}</span></div></aside><button class="sidebar-overlay" data-action="menu-close" aria-label="Close navigation"></button><div class="main-shell"><header class="topbar"><div class="topbar-location">${btn('menu-toggle',icon('menu'),'icon-button mobile-menu','aria-label="Open navigation" aria-controls="sidebar" aria-expanded="false"')}<span>My workspace</span><span class="topbar-divider">/</span><strong>${e(nav.find(n=>n[0]===active)?.[2]||({privacy:'Privacy'})[active]||'Settings')}</strong></div><div class="topbar-right"><span class="topbar-date">${dayLabel(D.dateKey(),{weekday:'short',month:'short',day:'numeric'})}</span><span class="sample-pill"><span></span>${connected?'Your account':'Sample workspace'}</span><span class="topbar-streak">${icon('fire')}<strong>${streak.current}</strong><span>day streak</span></span></div></header>${timerBanner()}${unsavedBanner()}<main id="main" tabindex="-1">${V.storageBanner()}${content}</main></div></div>`;}
function unsavedBanner(){const u=connected&&V.ui.unsavedSession;if(!u)return '';return `<div class="persistent-timer" role="alert">${icon('info')}<span>${time(u.body.minutes)} of study time isn’t saved yet</span>${btn('study-retry','Try again','text-button')}${btn('study-discard','Discard','text-button')}</div>`;}
function timerBanner(){const t=state.timer;if(!t)return '';return `<div class="persistent-timer">${icon('clock')}<a href="#/lesson/${t.courseId}/${t.lessonId}">${e(V.getLesson(V.getCourse(t.courseId),t.lessonId)?.title||'Focus session')}</a><strong data-global-timer>${V.timerText(V.timerSeconds())}</strong><span>${t.running?'Focus timer is running':'Timer paused'}</span>${btn(t.running?'timer-pause':'timer-resume',icon(t.running?'pause':'play'),'icon-button',`aria-label="${t.running?'Pause':'Resume'} timer"`)}${btn('timer-stop','Stop & save','text-button')}</div>`;}
function render(focus=false){
  if(connected){const {parts}=route(),open=['login','register'].includes(parts[0]);
    if(booting){app.innerHTML=authShell('<div class="boot-state" role="status">Opening your learning atlas…</div>');return;}
    if(bootError){app.innerHTML=authShell(unreachableView(bootError.userMessage));return;}
    if(parts[0]==='forgot-password'||parts[0]==='reset-password'){ // Phase 4: reachable signed in or out
      if(parts[0]==='reset-password'){const t=route().params.get('token');if(t){resetToken=t;history.replaceState(null,'','#/reset-password');}} // keep the token out of the address bar and history
      app.innerHTML=authShell(parts[0]==='forgot-password'?forgotView({sent:forgotSent}):resetView({hasToken:Boolean(resetToken)}));
      document.title=`${parts[0]==='forgot-password'?'Forgot your password':'Choose a new password'} — LearnPath AI`;if(focus)document.querySelector('#main')?.focus({preventScroll:true});return;}
    forgotSent='';
    if(!session.isAuthenticated&&parts[0]==='privacy'){app.innerHTML=authShell(privacyView());document.title='Privacy — LearnPath AI';if(focus)document.querySelector('#main')?.focus({preventScroll:true});return;}
    if(!session.isAuthenticated){ // protected route guard: nothing but login/register without a session
      if(!open){const here=location.hash.replace(/^#\/?/,'');history.replaceState(null,'',`#/login${here?`?next=${encodeURIComponent(here)}`:''}`);}
      const {parts:q,params:qp}=route();app.innerHTML=authShell(authView(q[0]==='register'?'register':'login',{notice:authNotice,next:qp.get('next')||''}));
      document.title=`${document.querySelector('h1')?.textContent||'Log in'} — LearnPath AI`;if(focus)document.querySelector('#main')?.focus({preventScroll:true});return;}
    if(open){history.replaceState(null,'','#/dashboard');}}
  if(!connected)tickDay();const {parts:p,params}=route();let content;
  try{switch(p[0]){
    case 'dashboard':content=V.dashboard();break;
    case 'courses':content=p[1]==='new'?V.courseForm():p[1]==='edit'?V.courseForm(p[2]):p.length===1?V.courses():V.notFound();break;
    case 'course':content=V.courseDetail(p[1]);break;
    case 'paths':content=V.pathsView();break;
    case 'path':content=V.courseDetail(p[1],true);break;
    case 'goal':content=V.goalWizard(p[1]);break;
    case 'import':content=V.importView(p[1]);break;
    case 'lesson':content=V.lessonWorkspace(p[1],p[2]);break;
    case 'progress':content=V.progressView();break;
    case 'quizzes':content=V.quizzesView(params);break;
    case 'quiz':content=V.quizView();break;
    case 'results':content=V.resultsView(p[1]);break;
    case 'planner':content=V.plannerView(params);break;
    case 'settings':content=V.settingsView();break;
    case 'privacy':content=privacyView({signedIn:connected});break;
    case 'shishpal':content=connected?shishpalPage(params):V.notFound();break;
    default:content=V.notFound();
  }}catch(error){console.error(error);content=`<div class="empty-state"><h1>A little detour.</h1><p>This view couldn’t be opened. Your saved work is still here.</p>${btn('retry-view','Try this view again','btn btn-primary')}${link('dashboard','Return to overview','btn btn-outline')}</div>`;}
  app.innerHTML=shell(content);mountCompanion();if(connected)scrollToLatest();document.title=`${document.querySelector('h1')?.textContent||'Your Learning Atlas'} — LearnPath AI`;
  document.body.classList.remove('menu-open');if(focus){document.querySelector('#main').focus({preventScroll:true});window.scrollTo(0,0);}updateTimer();
  if(params.get('section')==='revision')document.querySelector('#revision')?.scrollIntoView({block:'start'});
  if(params.get('section')==='import')document.querySelector('#import')?.scrollIntoView({block:'start'});
}
function showModal(title,content,handler=null){lastFocus=document.activeElement;confirmAction=null;modalFormAction=handler;modal.innerHTML=`<div class="modal-heading"><div><span class="eyebrow">YOUR LEARNING ATLAS</span><h2 id="modal-title">${title}</h2></div>${btn('modal-close',icon('close'),'icon-button','aria-label="Close dialog"')}</div>${content}`;modal.showModal();requestAnimationFrame(()=>modal.querySelector('input:not([type="hidden"]),textarea,button')?.focus());}
function closeModal(){modal.close();confirmAction=null;modalFormAction=null;if(lastFocus?.isConnected)lastFocus.focus();}
function confirmDialog(title,description,action,label='Confirm',danger=false){showModal(title,`<p class="dialog-description">${description}</p><div class="dialog-actions">${btn('modal-close','Cancel','btn btn-outline')}${btn('confirm-action',label,`btn ${danger?'btn-danger':'btn-primary'}`)}</div>`);confirmAction=action;}
// Shishpal full chat page (connected mode). The conversation list loads once per sign-in.
function shishpalPage(params){shishpalChat.lessonId=params.get('lesson')||null;/* the open lesson, as context only (the server checks access) */if(!shishpalChat.conversations&&!shishpalChat.listError)queueMicrotask(loadConversations);
  return chatPage(heading('Your learning companion','Chat with Shishpal','Ask about your courses, get ideas explained, or plan your week. Shishpal uses your own progress to help.'));}
if(connected){configureChat({service:chatApi,toast,confirm:(title,text,action,label)=>confirmDialog(title,text,action,label,true)});bindChatEvents();}
function validation(form,errors={}){form.querySelectorAll('.field-error').forEach(x=>x.textContent='');form.querySelectorAll('[aria-invalid]').forEach(x=>x.removeAttribute('aria-invalid'));const summary=form.querySelector('.form-error');if(summary)summary.textContent='';
  [...form.elements].filter(x=>x.willValidate&&!x.validity.valid).forEach(x=>{if(!errors[x.name])errors[x.name]=x.validity.valueMissing?'Please fill in this field.':x.validity.tooShort?`Use at least ${x.minLength} characters.`:x.validity.rangeUnderflow?`Use a value of at least ${x.min}.`:x.validity.rangeOverflow?`Use a value no greater than ${x.max}.`:x.validity.stepMismatch?'Choose a value in the indicated increments.':'Check this value and try again.';});
  if(!Object.keys(errors).length)return true;
  for(const [name,message]of Object.entries(errors)){const input=form.elements.namedItem(name),target=form.querySelector(`#${name}-error`);if(input?.setAttribute){input.setAttribute('aria-invalid','true');if(target)input.setAttribute('aria-describedby',`${name}-error`);}if(target)target.textContent=message;}
  if(summary){summary.textContent='Please check the highlighted fields. '+Object.values(errors)[0];summary.focus();}else form.querySelector('[aria-invalid]')?.focus();return false;
}
const formData=form=>Object.fromEntries(new FormData(form));
function getActionContext(el){const c=V.getCourse(el.dataset.course),l=V.getLesson(c,el.dataset.id),m=c?.modules.find(m=>m.id===el.dataset.id);return {c,l,m};}
function recalc(fromToday=true){const result=D.schedule(state,D.dateKey(),fromToday);if(result.error){toast(result.error,true);return false;}state.plan=result.tasks;return true;}
function promptRecalculation(message='Your learning details changed. Recalculate future tasks?'){if(!state.plan.length){persist(message);return;}confirmDialog('Give your plan a refresh?',`${e(message)} Completed tasks and learning history are kept.`,()=>{recalc();persist('Future study tasks recalculated.');},'Recalculate plan');}
function protectMutation(c,mutate,message){const before=structuredClone(c.modules);mutate();const violations=D.prerequisiteViolations(c);if(violations.length){const after=structuredClone(c.modules);c.modules=before;confirmDialog('A prerequisite comes later.',`This order places a lesson before one of its prerequisites. Keep this order and remove the affected prerequisite links, or cancel to keep the original order.`,()=>{c.modules=after;D.removeBrokenPrerequisites(c);recalc();persist(message);},'Keep order & remove links');}else{recalc();persist(message);}}
function editLesson(c,l,moduleId){const m=c.modules.find(m=>m.lessons.some(x=>x.id===l?.id))||c.modules.find(m=>m.id===moduleId);showModal(l?'Shape this lesson.':'One more step on your path.',`<form id="lesson-form" novalidate><div class="form-error" role="alert" tabindex="-1"></div>${field('lesson-title','Lesson title *',l?.title||'','text','required minlength="3" maxlength="120"')}${selectField('moduleId','Module',c.modules.map(m=>[m.id,m.title]),m?.id)}${field('lesson-video','Video URL (optional)',l?.video||'','url','placeholder="https://…"')}${field('videoMinutes','Video length (minutes, optional)',l?.videoMinutes||'','number','min="1" max="600" step="0.5"')}<p class="field-help">Unknown length uses 10 minutes. Estimated study = video × level pace, plus 5 minutes when practice tasks are present.</p>${textarea('objectives','Learning objectives (one per line)',l?.objectives.join('\n')||'','maxlength="2000"')}${field('topics','Topic tags (comma-separated)',l?.topicIds.join(', ')||'Practice','text','required maxlength="200"')}${selectField('prerequisite','Prerequisite (optional)',[['','No prerequisite'],...D.lessons(c).filter(x=>x.id!==l?.id).map(x=>[x.id,x.title])],l?.prerequisites[0]||'')}<p class="field-help">Editing locks the lesson to protect your changes from regeneration.</p><div class="dialog-actions">${btn('modal-close','Cancel','btn btn-outline')}<button class="btn btn-primary" type="submit">Save lesson ${icon('check')}</button></div></form>`,form=>{
    const v=formData(form),errors={};if(!v['lesson-title'].trim())errors['lesson-title']='Give the lesson a title.';if(v['lesson-video']&&!D.safeURL(v['lesson-video']))errors['lesson-video']='Use a valid http or https resource URL.';if(!v.topics.split(',').some(x=>x.trim()))errors.topics='Add at least one topic tag.';if(!validation(form,errors))return;
    if(connected){courseUi.forms.lesson(form,v,c,l);return;}
    const oldIndex=m?.lessons.indexOf(l)??-1;
    const target={...(l||{}),id:l?.id||D.uid(),title:v['lesson-title'].trim(),video:v['lesson-video'].trim(),videoMinutes:Number(v.videoMinutes)||null,unknownDuration:!v.videoMinutes,minutes:D.estimate(Number(v.videoMinutes),c.goal?.level||c.difficulty,!!l?.notes?.practiceTasks?.length),objectives:v.objectives.split('\n').map(x=>x.trim()).filter(Boolean),topicIds:v.topics.split(',').map(x=>x.trim()).filter(Boolean),prerequisites:v.prerequisite?[v.prerequisite]:[],status:l?.status||'not-started',locked:true,notes:l?.notes||null};
    closeModal();protectMutation(c,()=>{c.modules.forEach(m=>m.lessons=m.lessons.filter(x=>x.id!==target.id));const destination=c.modules.find(m=>m.id===v.moduleId);destination.lessons.splice(destination.id===m?.id&&oldIndex>=0?oldIndex:destination.lessons.length,0,target);},'Lesson saved and locked.');
  });}
function editModule(c,m){showModal(m?'Name this chapter.':'A new chapter.',`<form id="module-form" novalidate><div class="form-error" role="alert" tabindex="-1"></div>${field('module-title','Module title *',m?.title||'','text','required minlength="3" maxlength="100"')}<div class="dialog-actions">${btn('modal-close','Cancel','btn btn-outline')}<button type="submit" class="btn btn-primary">Save module</button></div></form>`,form=>{const title=formData(form)['module-title'].trim();if(!validation(form,title.length<3?{'module-title':'Use at least 3 characters for the module title.'}:{}))return;if(connected){courseUi.forms.module(form,title,c,m);return;}if(m){m.title=title;m.locked=true;}else c.modules.push({id:D.uid(),title,locked:true,lessons:[]});closeModal();persist('Module saved.');});}
function refreshEstimate(c,l){l.minutes=D.estimate(l.videoMinutes,c.goal?.level||c.difficulty,!!l.notes?.practiceTasks?.length);recalc();}
function editNotes(c,l){const n=l.notes||{summary:'',keyConcepts:[],takeaways:[],revisionNotes:'',practiceTasks:[]};showModal('Make these notes yours.',`<form id="notes-form" novalidate><div class="form-error" role="alert" tabindex="-1"></div>${textarea('summary','Summary',n.summary,'maxlength="6000"')}${textarea('keyConcepts','Key concepts (one per line: term | definition | topic)',n.keyConcepts.map(k=>`${k.term} | ${k.definition} | ${k.topicId||l.topicIds[0]}`).join('\n'),'maxlength="6000"')}${textarea('takeaways','Takeaways (one per line)',n.takeaways.join('\n'),'maxlength="4000"')}${textarea('revisionNotes','Revision notes (safe Markdown)',n.revisionNotes,'maxlength="10000"')}<p class="field-help">Supports headings, bold, inline code, and lists. HTML is displayed as text.</p>${textarea('practiceTasks','Practice tasks (one per line)',n.practiceTasks.join('\n'),'maxlength="4000"')}<div class="dialog-actions">${btn('modal-close','Cancel','btn btn-outline')}<button type="submit" class="btn btn-primary">Save my notes ${icon('check')}</button></div></form>`,form=>{if(!validation(form))return;const v=formData(form);if(connected){notesUi.save(form,v,c,l);return;}l.notes={...n,...v,keyConcepts:v.keyConcepts.split('\n').filter(x=>x.trim()).map(s=>{const [term,definition='',topicId=l.topicIds[0]]=s.split('|').map(x=>x.trim());return {term,definition,topicId};}),takeaways:v.takeaways.split('\n').filter(x=>x.trim()),practiceTasks:v.practiceTasks.split('\n').filter(x=>x.trim()),source:n.source||'manual',generatedAt:n.generatedAt||new Date().toISOString(),editedAt:new Date().toISOString()};refreshEstimate(c,l);closeModal();persist('Your notes are saved.');});  if(connected){const form=modal.querySelector('#notes-form'),draft=notesUi.draft(l.id);
    if(draft){for(const [k,v] of Object.entries(draft)){const f=form.elements.namedItem(k);if(f)f.value=v;}toast('Your unsaved notes are back. Save them when you’re ready.');}
    form.addEventListener('input',()=>{form.dataset.dirty='1';});
    modal.addEventListener('close',()=>{if(form.dataset.dirty&&!form.dataset.saved){notesUi.keepDraft(l.id,formData(form));toast('Your unsaved notes are kept until you save them or log out.');}},{once:true});}
}function manualLog(courseId='',lessonId=''){showModal('Time well spent.',`<form id="session-form" novalidate><div class="form-error" role="alert" tabindex="-1"></div>${field('session-date','Study date',D.dateKey(),'date',`required max="${D.dateKey()}"`)}${field('session-minutes','Study minutes',25,'number','required min="1" max="1440" step="1"')}${selectField('session-course','Course (optional)',[['','Independent study'],...state.courses.map(c=>[c.id,c.title])],courseId)}${selectField('session-lesson','Lesson (optional)',[['','No specific lesson'],...(V.getCourse(courseId)?D.lessons(V.getCourse(courseId)).map(l=>[l.id,l.title]):[])],lessonId)}<div class="dialog-actions">${btn('modal-close','Cancel','btn btn-outline')}<button type="submit" class="btn btn-primary">Save study time ${icon('check')}</button></div></form>`,form=>{const v=formData(form);if(!validation(form))return;if(connected){progressUi.manualLog(form,v);return;}const minutes=Number(v['session-minutes']);if(!D.logSession(state,{date:v['session-date'],minutes,courseId:v['session-course']||null,lessonId:v['session-lesson']||null,source:'manual'})){toast('Choose a valid date and at least one study minute.',true);return;}closeModal();persist('Study time logged. A little further!');});}
function stopTimer(redraw=true){if(!state.timer)return;const t=state.timer,minutes=V.timerSeconds()/60;state.timer=null;const logged=D.logSession(state,{date:D.dateKey(),minutes,courseId:t.courseId,lessonId:t.lessonId,source:'timer'});persist(logged?`${time(minutes)} of focused study saved.`:'Session under 1 minute discarded.',redraw);}
function startTimer(c,l){const begin=()=>{state.timer={courseId:c.id,lessonId:l.id,elapsed:0,running:true,startedAt:Date.now()};if(l.status==='not-started')l.status='in-progress';persist('Focus timer started.');};if(state.timer&&state.timer.lessonId!==l.id){confirmDialog('A focus session is already open.','Stop and save the current session before starting a new one?',()=>{stopTimer(false);begin();},'Save & start this lesson');}else if(state.timer){state.timer.startedAt=Date.now();state.timer.running=true;persist('Timer resumed.');}else begin();}
function updateTimer(){const t=V.timerText(V.timerSeconds());document.querySelectorAll('[data-global-timer]').forEach(n=>n.textContent=t);document.querySelectorAll('[data-timer-display]').forEach(n=>{if(route().parts[2]===state.timer?.lessonId)n.textContent=t;});}
function startQuiz(c,scope={}){const questions=D.selectQuestions(banks[D.subjectKey(c)],c,state.attempts,scope);if(!questions.length){toast('No sample questions match this lesson’s topic tags. Try the course practice.',true);return;}const previous=state.attempts.filter(a=>a.courseId===c.id).sort((a,b)=>b.completedAt.localeCompare(a.completedAt))[0];const difficulty=!previous?1:previous.score>=80?Math.min(3,(previous.difficulty||1)+1):previous.score<50?Math.max(1,(previous.difficulty||1)-1):previous.difficulty||1;const title=scope.topic?`${scope.topic} · Focused practice`:scope.lessonId?`${V.getLesson(c,scope.lessonId)?.title} · Lesson practice`:scope.moduleId?`${c.modules.find(m=>m.id===scope.moduleId)?.title} · Module practice`:`${c.title} · Mixed practice`;const begin=()=>{state.quizDraft={id:D.uid(),quizId:`${c.id}-${scope.topic||scope.lessonId||scope.moduleId||'adaptive'}`,courseId:c.id,title,questions,answers:{},difficulty};save();navigate('quiz');};if(state.quizDraft){confirmDialog('Start a fresh practice?','This replaces your unfinished quiz. Your submitted attempts are kept.',begin,'Start fresh practice');}else begin();}
function submitQuiz(allowUnanswered=false){const draft=state.quizDraft;if(!draft)return;const unanswered=draft.questions.filter(q=>draft.answers[q.id]===undefined);if(unanswered.length&&!allowUnanswered){draft.flagUnanswered=true;render();confirmDialog('A few answers are still open.',`${unanswered.length} ${unanswered.length===1?'question is':'questions are'} unanswered. Submit anyway? Unanswered questions count as incorrect.`,()=>submitQuiz(true),'Submit anyway');return;}const result=D.scoreQuiz(draft.questions,draft.answers);const attempt={...result,id:draft.id,quizId:draft.quizId,title:draft.title,courseId:draft.courseId,answers:draft.answers,difficulty:draft.difficulty,completedAt:new Date().toISOString()};if(state.attempts.some(a=>a.id===draft.id))return;state.attempts.unshift(attempt);D.addEvent(state,'quiz',`${draft.title} · ${attempt.score}%`,draft.courseId);state.quizDraft=null;save();navigate(`results/${attempt.id}`);if(!storageError)toast('Practice scored and saved.');}
async function handleAction(el){const action=el.dataset.action,{c,l,m}=getActionContext(el);
  if(connected&&courseUi.actions[action]){await courseUi.actions[action](el,{c,l,m});return;}
  if(connected&&sharingUi.actions[action]){await sharingUi.actions[action](el,{c,l,m});return;}
  if(connected&&notesUi.actions[action]){await notesUi.actions[action](el,{c,l,m});return;}
  if(connected&&progressUi.actions[action]){await progressUi.actions[action](el,{c,l,m});return;}
  if(connected&&quizUi.actions[action]){await quizUi.actions[action](el,{c,l,m});return;}
  if(connected&&plannerUi.actions[action]){await plannerUi.actions[action](el,{c,l,m});return;}
  if(connected&&importUi.actions[action]){await importUi.actions[action](el,{c,l,m});return;}
  if(connected&&!CONNECTED_ACTIONS.has(action)){toast(NOT_CONNECTED_YET);return;}
  if(action==='logout'){if(progressUi?.hasActiveTimer()){confirmDialog('Save your focus session first?','Your study timer is still open. Save it to your account before logging out?',async()=>{await progressUi.stopTimer({redraw:false});auth.logout();},'Save & log out');return;}auth.logout();return;}
  if(action==='account-export'){await exportAccount(el);return;}
  if(action==='account-delete'){showModal('Delete your account?',deleteAccountForm(),deleteAccount);return;}
  if(action==='session-retry'){boot();return;}
  if(!connected)tickDay();
  switch(action){
    case 'menu-toggle':document.body.classList.toggle('menu-open');el.setAttribute('aria-expanded',String(document.body.classList.contains('menu-open')));if(document.body.classList.contains('menu-open'))document.querySelector('#sidebar a')?.focus();break;
    case 'menu-close':document.body.classList.remove('menu-open');document.querySelector('[data-action="menu-toggle"]')?.focus();document.querySelector('[data-action="menu-toggle"]')?.setAttribute('aria-expanded','false');break;
    case 'modal-close':closeModal();break;
    case 'confirm-action':{const callback=confirmAction;closeModal();callback?.();break;}
    case 'retry-view':render();break;
    case 'clear-search':Object.assign(V.ui,{search:'',filter:'all',subject:'all'});render();break;
    case 'goal-back':V.ui.goalStep=Math.max(1,V.ui.goalStep-1);render(true);break;
    case 'course-delete':{const course=V.getCourse(el.dataset.id);if(!course)break;confirmDialog('Close this chapter?',`Delete <strong>${e(course.title)}</strong> and its lessons, notes, study logs, quizzes, and planned tasks? This cannot be undone.`,()=>{if(state.timer?.courseId===course.id)state.timer=null;state.courses=state.courses.filter(x=>x.id!==course.id);['sessions','history','attempts','plan','revisions'].forEach(k=>state[k]=state[k].filter(x=>x.courseId!==course.id));if(state.quizDraft?.courseId===course.id)state.quizDraft=null;if(state.planner.courseId===course.id)state.planner.courseId='all';const saved=save();navigate('courses');if(saved)toast('Course deleted.');else{render();toast('Course deletion could not be saved. See the storage message.',true);}},'Delete course',true);break;}
    case 'module-add':if(c)editModule(c);break;
    case 'module-edit':if(m)editModule(c,m);break;
    case 'module-lock':if(m){m.locked=!m.locked;persist(m.locked?'Module protected from regeneration.':'Module unlocked.');}break;
    case 'module-up':case 'module-down':if(m){const i=c.modules.indexOf(m),j=i+(action==='module-up'?-1:1);if(j<0||j>=c.modules.length){toast('This module is already at the edge of the path.');break;}protectMutation(c,()=>{[c.modules[i],c.modules[j]]=[c.modules[j],c.modules[i]];},'Module order saved.');}break;
    case 'module-delete':if(m)confirmDialog('Remove this module?',`This removes <strong>${e(m.title)}</strong> and its ${plural(m.lessons.length,'lesson')}. Prerequisite links to removed lessons will also be cleared.`,()=>{const ids=m.lessons.map(l=>l.id);if(ids.includes(state.timer?.lessonId))stopTimer(false);state.revisions=state.revisions.filter(r=>!ids.includes(r.sourceLessonId));c.modules=c.modules.filter(x=>x.id!==m.id);D.lessons(c).forEach(x=>x.prerequisites=x.prerequisites.filter(id=>!ids.includes(id)));state.plan=state.plan.filter(t=>!ids.includes(t.lessonId));recalc();persist('Module removed.');},'Remove module',true);break;
    case 'lesson-add':if(c)editLesson(c,null,el.dataset.module);break;
    case 'lesson-edit':if(l)editLesson(c,l);break;
    case 'lesson-lock':if(l){l.locked=!l.locked;persist(l.locked?'Lesson protected from regeneration.':'Lesson unlocked.');}break;
    case 'lesson-up':case 'lesson-down':if(l){const flat=D.lessons(c),i=flat.indexOf(l),j=i+(action==='lesson-up'?-1:1);if(j<0||j>=flat.length){toast('This lesson is already at the edge of the path.');break;}const other=flat[j],currentModule=c.modules.find(m=>m.lessons.includes(l)),targetModule=c.modules.find(m=>m.lessons.includes(other));protectMutation(c,()=>{if(currentModule===targetModule){const a=currentModule.lessons.indexOf(l),b=currentModule.lessons.indexOf(other);[currentModule.lessons[a],currentModule.lessons[b]]=[currentModule.lessons[b],currentModule.lessons[a]];}else{currentModule.lessons=currentModule.lessons.filter(x=>x.id!==l.id);const index=targetModule.lessons.indexOf(other);targetModule.lessons.splice(index+(action==='lesson-down'?1:0),0,l);}},'Lesson order saved.');}break;
    case 'lesson-delete':if(l)confirmDialog('Remove this lesson?',`Remove <strong>${e(l.title)}</strong> from your path? Links to this prerequisite will be cleared.`,()=>{state.revisions=state.revisions.filter(r=>r.sourceLessonId!==l.id);c.modules.forEach(m=>m.lessons=m.lessons.filter(x=>x.id!==l.id));D.lessons(c).forEach(x=>x.prerequisites=x.prerequisites.filter(id=>id!==l.id));state.plan=state.plan.filter(t=>t.lessonId!==l.id);if(state.timer?.lessonId===l.id)stopTimer(false);recalc();persist('Lesson removed.');},'Remove lesson',true);break;
    case 'lesson-skip':if(l){D.setSkipped(state,c,l);persist(l.status==='skipped'?'Lesson skipped. Your progress and plan are updated.':'Lesson restored to your path.');}break;
    case 'skip-reject':if(l){l.suggestedSkip=false;persist('Lesson kept in your learning path.');}break;
    case 'lesson-complete':if(l){if(state.timer?.lessonId===l.id)stopTimer(false);if(D.completeLesson(state,c,l))persist('Lesson complete. One step further!');else toast('Complete or skip the prerequisites first.',true);}break;
    case 'path-save':persist('Your learning path is saved.');break;
    case 'path-regenerate':if(c)confirmDialog('A fresh look at your path?', 'Regenerate the sample path? Locked edits and completion matched by video URL are preserved. Unlocked structure and edits may change.',()=>{c.modules=D.generatePath(c,c.goal,c.modules);c.prerequisites=D.recommendedPrerequisites(c);D.lessons(c).forEach(l=>{if(!l.notes)l.notes=sampleNotes(l);});recalc();persist('Sample path regenerated. Locked edits preserved.');},'Regenerate sample path');break;
    case 'lesson-regenerate':case 'module-regenerate':if(c){const item=l||m;if(item?.locked){toast('Unlock this item before regenerating it.',true);break;}const fresh=D.generatePath(c,c.goal,c.modules);if(l){const replacement=D.lessons({modules:fresh}).find(x=>x.id===l.id);if(replacement)Object.assign(l,replacement);else{l.objectives=[`Explain ${l.title.toLowerCase()}`,`Apply ${l.topicIds[0]||'this topic'} in a practical example`];l.minutes=D.estimate(l.videoMinutes,c.goal?.level||c.difficulty);}if(!l.notes)l.notes=sampleNotes(l);}else if(m){const replacement=fresh.find(x=>x.id===m.id);if(replacement)Object.assign(m,replacement);else m.lessons.forEach(x=>{if(!x.locked)x.minutes=D.estimate(x.videoMinutes,c.goal?.level||c.difficulty,!!x.notes?.practiceTasks?.length);});}recalc();persist('Sample content refreshed. Locked edits preserved.');}break;
    case 'notes-edit':if(l)editNotes(c,l);break;
    case 'notes-fallback':if(l){l.notes=sampleNotes(l,true);refreshEstimate(c,l);persist('Lower-confidence sample notes added. Review and edit them.');}break;
    case 'notes-regenerate':if(l){const generate=()=>{const old=structuredClone(l.notes);delete old.previousVersion;const fresh=sampleNotes(l,l.notes?.lowerConfidence);if(el.dataset.section==='all')l.notes={...fresh,previousVersion:old};else l.notes={...l.notes,[el.dataset.section]:fresh[el.dataset.section],previousVersion:old,generatedAt:new Date().toISOString()};refreshEstimate(c,l);persist('Sample notes reloaded. You can undo this replacement.');};if(l.notes?.editedAt)confirmDialog('Replace your edited notes?', 'You’ve edited these notes. Replace the selected section with sample content? The previous version is kept for one undo.',generate,'Replace with sample');else generate();}break;
    case 'notes-undo':if(l?.notes?.previousVersion){l.notes=l.notes.previousVersion;refreshEstimate(c,l);persist('Your previous notes were restored.');}break;
    case 'timer-start':if(l)startTimer(c,l);break;
    case 'timer-resume':if(state.timer){state.timer.running=true;state.timer.startedAt=Date.now();persist('Timer resumed.');}break;
    case 'timer-pause':if(state.timer){state.timer.elapsed=V.timerSeconds();state.timer.running=false;persist('Focus timer paused.');}break;
    case 'timer-stop':stopTimer();break;
    case 'manual-log':manualLog(el.dataset.course,el.dataset.id);break;
    case 'session-delete':confirmDialog('Remove this study log?','If this log was a mistake, delete it to update study totals and active-day calculations.',()=>{const session=state.sessions.find(s=>s.id===el.dataset.id);state.sessions=state.sessions.filter(s=>s.id!==el.dataset.id);if(session){const event=state.history.find(h=>h.type==='session'&&h.sessionId===session.id)||state.history.find(h=>h.type==='session'&&!h.sessionId&&h.date===session.date&&h.courseId===session.courseId&&h.title===`${Math.round(session.minutes*10)/10} min study session`);if(event)state.history=state.history.filter(h=>h.id!==event.id);}persist('Study log removed.');},'Delete log',true);break;
    case 'goal-edit':showModal('A little time, every day.',`<form id="daily-goal-form" novalidate><div class="form-error" role="alert" tabindex="-1"></div>${field('dailyGoal','Daily study goal (minutes)',state.settings.dailyGoal,'number','required min="10" max="240" step="1"')}<p class="field-help">Choose 10–240 minutes. A sustainable goal is a good goal.</p><div class="dialog-actions">${btn('modal-close','Cancel','btn btn-outline')}<button type="submit" class="btn btn-primary">Save daily goal</button></div></form>`,async form=>{if(!validation(form))return;const dailyGoal=Number(formData(form).dailyGoal);
      if(connected){busy(form,true,'Saving…');try{applyAccount(await auth.updateProfile({dailyGoal}));closeModal();render();toast('Your daily goal is updated.');}catch(error){busy(form,false);showApiError(form,error);}return;}
      state.settings.dailyGoal=dailyGoal;closeModal();persist('Your daily goal is updated.');});break;
    case 'quiz-start':if(c)startQuiz(c,{lessonId:el.dataset.lesson,moduleId:el.dataset.module});break;
    case 'quiz-topic':if(c)startQuiz(c,{topic:el.dataset.topic});break;
    case 'revision-add':if(c){const topic=el.dataset.topic;if(state.revisions.some(r=>r.courseId===c.id&&r.topic===topic)){toast('This revision is already in your plan.');break;}const source=D.lessons(c).find(l=>l.topicIds.includes(topic));if(!source){toast('No lesson is tagged with this topic.',true);break;}state.revisions.push({id:D.uid(),courseId:c.id,topic,sourceLessonId:source.id});if(!['all',c.id].includes(state.planner.courseId))state.planner.courseId='all';recalc();persist('Revision added to your study plan.');}break;
    case 'planner-today':V.ui.plannerView='today';render();break;
    case 'planner-week':V.ui.plannerView='week';render();break;
    case 'week-prev':V.ui.weekOffset--;render();break;
    case 'week-next':V.ui.weekOffset++;render();break;
    case 'planner-recalculate':if(recalc()){D.addEvent(state,'plan','Future study plan recalculated');persist('Future tasks recalculated. Completed work is kept.');}break;
    case 'planner-reschedule':if(recalc()){D.addEvent(state,'plan','Missed tasks rescheduled');persist('Missed tasks rescheduled. A fresh start!');}break;
    case 'planner-focus-time':document.querySelector('#day-1')?.focus();toast('Increase your weekday minutes, then save & recalculate.');break;
    case 'planner-extend':document.querySelector('#deadline')?.focus();toast('Choose a later deadline, then save & recalculate.');break;
    case 'task-complete':{const t=state.plan.find(t=>t.id===el.dataset.id),course=t&&V.getCourse(t.courseId),lesson=course&&V.getLesson(course,t.lessonId);if(!t||!lesson)break;if(t.revisionTopicId){if(!['completed','skipped'].includes(lesson.status)){toast('Complete or skip the source lesson before its revision.',true);break;}t.status='done';D.addEvent(state,'plan',`Revision completed: ${t.revisionTopicId}`,course.id);persist('Revision complete. A little clearer!');}else if(D.completeLesson(state,course,lesson)){if(state.timer?.lessonId===lesson.id)stopTimer(false);persist('Lesson and study task completed.');}else toast('Complete or skip this lesson’s prerequisites first.',true);break;}
    case 'task-skip':{const t=state.plan.find(t=>t.id===el.dataset.id),course=t&&V.getCourse(t.courseId),lesson=course&&V.getLesson(course,t.lessonId);if(t?.revisionTopicId){t.status='skipped';persist('Revision task skipped.');}else if(lesson){D.setSkipped(state,course,lesson);persist('Known lesson skipped. Plan and progress updated.');}break;}
    case 'demo-reset':confirmDialog('Start with a fresh atlas?','This permanently removes your changes from this browser and restores the original sample courses, notes, quizzes, and plan.',()=>{const saved=reset();V.ui.goalStep=1;navigate('dashboard');render();toast(saved?'Your sample workspace is ready.':'The demo reset could not be saved. See the storage message.',!saved);},'Reset demo data',true);break;
    case 'storage-retry':persist('Workspace saved successfully.');break;
    case 'export-data':{const data=corruptBackup||JSON.stringify(state,null,2),url=URL.createObjectURL(new Blob([data],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download=`learnpath-atlas-${D.dateKey()}.json`;a.click();URL.revokeObjectURL(url);toast('Your workspace export is ready.');break;}
  }
}
document.addEventListener('click',event=>{const target=event.target.closest('[data-action]');if(target&&!target.disabled){event.preventDefault();handleAction(target).catch(error=>{console.error(error);toast('This action couldn’t be completed. Please try again.',true);});}});
document.addEventListener('submit',event=>{event.preventDefault();const form=event.target;if(modal.contains(form)){modalFormAction?.(form);return;}
  if(connected&&!CONNECTED_FORMS.has(form.id)){toast(NOT_CONNECTED_YET);return;}
  if(form.id==='login-form'||form.id==='register-form'){submitAuth(form,form.id==='register-form');return;}
  if(form.id==='forgot-form'){submitForgot(form);return;}
  if(form.id==='reset-form'){submitReset(form);return;}
  switch(form.id){
    case 'course-form':{const v=formData(form),errors={};if(v.title.trim().length<3)errors.title='Give your course a title of at least 3 characters.';if(!v.subject.trim())errors.subject='Choose a subject for your course.';if(v.description.trim().length<10)errors.description='Describe your course in at least 10 characters.';if(v.video&&!D.playlistURL(v.video))errors.video='Use a secure YouTube or Vimeo video or playlist URL.';if(!validation(form,errors))return;
      if(connected){courseUi.forms['course-form'](form,{title:v.title,subject:v.subject,description:v.description,difficulty:v.difficulty,video:v.video},V.getCourse(form.dataset.id));break;}let c=V.getCourse(form.dataset.id);const oldLevel=c?.difficulty;const values={title:v.title.trim(),subject:v.subject.trim(),description:v.description.trim(),difficulty:v.difficulty,video:v.video.trim()};if(c)Object.assign(c,values);else{c={...values,id:D.uid(),createdAt:D.dateKey(),modules:[],prerequisites:[],color:['sage','lavender','peach'][state.courses.length%3],goal:null};state.courses.push(c);}if(save()){navigate(`course/${c.id}`);toast('Course saved successfully.');}else render();if(oldLevel&&oldLevel!==c.difficulty){D.lessons(c).forEach(l=>{if(!l.locked)l.minutes=D.estimate(l.videoMinutes,c.difficulty,!!l.notes?.practiceTasks?.length);});if(c.goal)c.goal.level=c.difficulty;save();promptRecalculation('Your course level changed.');}break;}
    case 'goal-form':{const v=formData(form),c=V.getCourse(form.dataset.id),step=Number(form.dataset.step),errors={};if(step===1&&v.objective.trim().length<10)errors.objective='Describe your goal in at least 10 characters.';if(step===1&&v.resources?.split('\n').filter(x=>x.trim()).some(x=>!D.playlistURL(x.trim())))errors.resources='Use valid secure YouTube or Vimeo links, one per line.';if(step===3&&v.targetDate&&v.targetDate<D.dateKey())errors.targetDate='Choose today or a future date.';if(!validation(form,errors))return;const draft=state.wizardDraft?.courseId===c.id?state.wizardDraft:{...c.goal,courseId:c.id};Object.assign(draft,v);if(step===1)draft.resources=v.resources.split('\n').map(x=>x.trim()).filter(Boolean);state.wizardDraft=draft;save();if(step<3){V.ui.goalStep++;render(true);}else if(connected){courseUi.forms.goal(form,{...draft},c,c.modules.length>0);}else{const generate=()=>{c.goal={...draft,weeklyHours:Number(draft.weeklyHours)};c.resources=draft.resources;c.difficulty=draft.level;state.settings={...state.settings,level:draft.level,weeklyHours:Number(draft.weeklyHours),objective:draft.objective,knownTopics:draft.knownTopics};c.modules=D.generatePath(c,c.goal,c.modules);c.prerequisites=D.recommendedPrerequisites(c);D.lessons(c).forEach(l=>{if(!l.notes)l.notes=sampleNotes(l);});state.wizardDraft=null;V.ui.goalStep=1;save();navigate(`path/${c.id}`);toast('Your sample learning path is ready.');if(state.plan.length)promptRecalculation('Your learning goal and path have changed.');};if(c.modules.length)confirmDialog('Reshape this learning path?','Your goal will update the sample curriculum. Locked edits and completion matched by video URL are preserved.',generate,'Build updated path');else generate();}break;}
    case 'import-form':{const v=formData(form),c=V.getCourse(form.dataset.id);if(!validation(form,!D.playlistURL(v.playlist)?{playlist:'Use a secure YouTube or Vimeo video or playlist link.'}:{}))return;
      if(connected){courseUi.forms['import-form'](form,v,c);break;}c.video=v.playlist.trim();V.ui.importPreview={courseId:c.id,lessons:D.lessons({modules:D.generatePath(c)})};persist('Sample playlist is ready to review. No video data was fetched.');break;}
    case 'quiz-form':if(connected)quizUi.submit();else submitQuiz();break;
    case 'planner-form':{const v=formData(form),availability=Object.fromEntries([0,1,2,3,4,5,6].map(d=>[d,Number(v[`day-${d}`])]));
      if(connected){const selection=v['plan-course'],boxes=[...form.querySelectorAll('[name=plan-courses]')],ticked=boxes.filter(x=>x.checked).map(x=>x.value),everyCourse=boxes.every(x=>x.checked||(x.dataset.own&&!boxes.some(y=>y.checked&&y.dataset.own)));if(!validation(form,selection==='all'&&state.courses.length&&!ticked.length?{'plan-courses':'Choose at least one course for this plan.'}:{}))return;
        plannerUi.save(form,{selection,settings:{startDate:v.startDate,deadline:v.deadline,availability},courseIds:selection==='all'&&!everyCourse?ticked:null});break;} // every course = "all" mode: new courses join on recalculation
      const prefs={startDate:v.startDate,deadline:v.deadline,courseId:v['plan-course'],availability},error=D.validatePlan(prefs);if(!validation(form,error?{availability:error}:{}))return;state.planner=prefs;state.settings.availability=availability;const result=D.schedule(state,D.dateKey(),true);if(result.error){toast(result.error,true);return;}state.plan=result.tasks;D.addEvent(state,'plan','Study plan generated');persist('Your study plan is ready.');if(route().params.get('course'))navigate('planner');break;}
    case 'settings-form':{const v=formData(form);if(!validation(form,!v.name.trim()?{name:'Please enter the name you’d like to use.'}:{}))return;
      if(connected){busy(form,true,'Saving…');auth.updateProfile({name:v.name.trim(),level:v.level,dailyGoal:Number(v.dailyGoal),weeklyHours:Number(v.weeklyHours),showPracticeTasks:!!v.showPracticeTasks})
        .then(result=>{applyAccount(result);render();toast('Your preferences are saved.');}).catch(error=>{busy(form,false);showApiError(form,error);});break;}const oldWeekly=state.settings.weeklyHours,oldLevel=state.settings.level;Object.assign(state.settings,{name:v.name.trim(),level:v.level,dailyGoal:Number(v.dailyGoal),weeklyHours:Number(v.weeklyHours),showPracticeTasks:!!v.showPracticeTasks});persist('Your preferences are saved.');if(oldWeekly!==state.settings.weeklyHours||oldLevel!==state.settings.level)promptRecalculation('Your learning preferences changed. Planner weekday availability remains the time you explicitly set.');break;}
  }
});
document.addEventListener('input',event=>{const el=event.target;if(el.id==='course-search'){V.ui.search=el.value;document.querySelector('#course-results').innerHTML=V.courseResults();}if(el.closest('#quiz-form')&&el.type==='radio'){const draft=state.quizDraft;if(!draft)return;draft.answers[el.name]=Number(el.value);el.closest('.answer-options').querySelectorAll('.answer-option').forEach(n=>n.classList.toggle('selected',n.contains(el)));save();if(connected)quizUi.saveDraft();const n=Object.keys(draft.answers).length;document.querySelector('.quiz-progress>span').textContent=`${n} of ${draft.questions.length} answered`;const progress=document.querySelector('.quiz-progress [role="progressbar"]');progress.setAttribute('aria-valuenow',Math.round(n/draft.questions.length*100));progress.firstElementChild.style.width=`${n/draft.questions.length*100}%`;}
  if(el.closest('#goal-form')){const c=V.getCourse(el.closest('form').dataset.id),draft=state.wizardDraft?.courseId===c.id?state.wizardDraft:{...c.goal,courseId:c.id};draft[el.name]=el.name==='resources'?el.value.split('\n').map(x=>x.trim()).filter(Boolean):el.value;state.wizardDraft=draft;save();}
});
document.addEventListener('change',event=>{const el=event.target;switch(el.id){case 'course-filter':V.ui.filter=el.value;document.querySelector('#course-results').innerHTML=V.courseResults();break;case 'subject-filter':V.ui.subject=el.value;document.querySelector('#course-results').innerHTML=V.courseResults();break;case 'progress-course':V.ui.progressCourse=el.value;render();progressUi?.onRoute();break;case 'quiz-course':V.ui.quizCourse=el.value;navigate(`quizzes?course=${el.value}`);break;case 'import-settings':importUi?.setImportSettings(el.checked);break;case 'import-file':if(connected)importUi.loadFile(el.files?.[0]);break;case 'plan-course':if(connected){V.ui.plannerSelection=el.value;V.ui.weekOffset=0;navigate(el.value==='all'?'planner':`planner?course=${el.value}`);}break;case 'session-course':{const target=document.querySelector('#session-lesson'),c=V.getCourse(el.value);target.innerHTML=`<option value="">No specific lesson</option>${c?D.lessons(c).map(l=>`<option value="${l.id}">${e(l.title)}</option>`).join(''):''}`;break;}case 'trend-scope':{if(connected){quizUi.trendScope(el);break;}const target=document.querySelector('#result-trend');target.innerHTML=V.trend(state.attempts.filter(a=>a.courseId===target.dataset.course&&(el.value==='course'||a.quizId===target.dataset.quiz)));break;}}});
let dragLesson;
document.addEventListener('dragstart',event=>{const el=event.target.closest('[data-drag-lesson]');if(!el)return;dragLesson={id:el.dataset.dragLesson,courseId:el.dataset.course};event.dataTransfer.setData('text/plain',dragLesson.id);event.dataTransfer.effectAllowed='move';el.classList.add('dragging');});
document.addEventListener('dragover',event=>{const el=event.target.closest('[data-drag-lesson]');if(el&&dragLesson){event.preventDefault();event.dataTransfer.dropEffect='move';}});
document.addEventListener('drop',event=>{const el=event.target.closest('[data-drag-lesson]');if(!el||!dragLesson)return;event.preventDefault();const c=V.getCourse(dragLesson.courseId),l=V.getLesson(c,dragLesson.id),target=V.getLesson(c,el.dataset.dragLesson);if(l&&target&&l!==target&&el.dataset.course===c.id)protectMutation(c,()=>{c.modules.forEach(m=>m.lessons=m.lessons.filter(x=>x.id!==l.id));const m=c.modules.find(m=>m.lessons.includes(target));m.lessons.splice(m.lessons.indexOf(target),0,l);},'Lesson moved.');dragLesson=null;});
document.addEventListener('dragend',()=>{dragLesson=null;document.querySelectorAll('.dragging').forEach(n=>n.classList.remove('dragging'));});
modal.addEventListener('click',event=>{if(event.target===modal){const r=modal.getBoundingClientRect();if(event.clientX<r.left||event.clientX>r.right||event.clientY<r.top||event.clientY>r.bottom)closeModal();}});
modal.addEventListener('cancel',()=>{confirmAction=null;modalFormAction=null;});
window.addEventListener('hashchange',()=>{render(true);routeLoaded();if(state.timer?.running)toast('Your focus timer is still running. Return to your lesson or stop & save it.');});
window.addEventListener('beforeunload',event=>{if(state.timer?.running){event.preventDefault();event.returnValue='A focus timer is still running.';}});
window.addEventListener('storage',event=>{if(!connected&&event.key===D.STORAGE_KEY&&event.newValue){try{const next=JSON.parse(event.newValue);if(D.validateState(next)){Object.keys(state).forEach(k=>delete state[k]);Object.assign(state,next);render();}}catch{toast('Updated browser data could not be read.',true);}}});
document.addEventListener('keydown',event=>{if(!document.body.classList.contains('menu-open'))return;if(event.key==='Escape'){event.preventDefault();document.body.classList.remove('menu-open');document.querySelector('[data-action="menu-toggle"]')?.focus();}if(event.key==='Tab'){const links=[...document.querySelectorAll('#sidebar a')];const first=links[0],last=links.at(-1);if(event.shiftKey&&document.activeElement===first){event.preventDefault();last.focus();}else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first.focus();}}});
setInterval(updateTimer,1000);
if(connected){setInterval(()=>progressUi?.checkpoint(),30_000);window.addEventListener('pagehide',()=>progressUi?.freeze());}
if(!storageError)save();
if(!location.hash)history.replaceState(null,'','#/dashboard');
if(connected){importUi=createImportActions({V,imports:importApi,auth,storage:globalThis.localStorage,sessionStore:globalThis.sessionStorage,toast,render,confirmDialog,migrateLegacy,
    refresh:async settingsUpdated=>{await courseUi.loadWorkspace();if(settingsUpdated)applyAccount(await auth.loadProfile());V.ui.quizData={};progressUi.changed();plannerUi.load();render();}});
  plannerUi=createPlannerActions({state,V,planner:plannerApi,toast,render,confirmDialog,busy,showApiError,refreshCourse:id=>courseUi.refresh(id),onChange:()=>progressUi.changed()});
  quizUi=createQuizActions({state,V,quizzes:quizApi,auth,toast,render,navigate,confirmDialog,route,renderTrend:V.trend,onChange:()=>progressUi.changed()});
  progressUi=createProgressActions({state,V,progress:progressApi,auth,toast,render,route,confirmDialog,closeModal,refreshCourse:id=>courseUi.refresh(id),localDate:()=>localDateKey(new Date().toISOString(),session.user?.timezone||state.settings.timezone||'UTC')});
  notesUi=createNotesActions({V,notes:notesApi,toast,render,confirmDialog,closeModal,busy,showApiError,route,showModal});V.ui.transcriptText=notesUi.transcriptText;
  window.addEventListener('beforeunload',event=>{if(notesUi.hasUnsaved()){event.preventDefault();event.returnValue='You have unsaved notes.';}});
  courseUi=createCourseActions({state,V,courses:courseApi,auth,toast,render,navigate,confirmDialog,closeModal,busy,showApiError,applyAccount,route,e,validation});
  sharingUi=createSharingActions({V,courses:courseApi,toast,render,navigate,confirmDialog,showModal,closeModal,busy,validation,route,e,refreshCourse:id=>courseUi.refresh(id),loadWorkspace:()=>courseUi.loadWorkspace()});boot();}else render();
