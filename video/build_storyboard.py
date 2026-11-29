"""Build the master timeline from actual recognized word onsets, never scene-length guesses."""
import json,re
from pathlib import Path
ROOT=Path(__file__).resolve().parent
speech=json.loads((ROOT/'narration.words.json').read_text())
words=[w for s in speech['segments'] for w in s['words']]
norm=lambda text:re.sub('[^a-z0-9]','',text.lower())
tokens=[norm(w['word']) for w in words]
def onset(phrase):
 target=[norm(t) for t in phrase.split()]
 for i in range(len(tokens)-len(target)+1):
  if tokens[i:i+len(target)]==target:return words[i]['start']
 raise ValueError('Phrase not found in recognized narration: '+phrase)
def clock(sec):
 return f'{int(sec//60):02}:{sec%60:06.3f}'
scenes=[
 ('intro','Hello everyone','Dashboard introduction','dashboard','Introducing the platform and the problem it solves.'),
 ('dashboard','Starting with the dashboard','Dashboard overview','dashboard','Courses, course progress, daily focus and Continue learning.'),
 ('courses','Users can also create their own courses','Course management','courses / courses/new','Create a real course with a resource URL; then show existing structured modules.'),
 ('paths','One of the main features','Personalized learning paths','path / goal wizard','Show the roadmap, change learner profile, and generate a real rule-based sample path.'),
 ('lesson','Moving to the lesson workspace','Lesson workspace & notes','lesson','Objectives, summaries, concepts, revision notes, real study timer, completion.'),
 ('progress','Another important feature is the progress dashboard','Progress analytics','progress','Updated completion, study time, goals, seven-day activity and streaks.'),
 ('quiz','Next we have the quiz section','Quiz and results','quizzes / quiz / results','Resume a sample practice, answer its two remaining questions, submit and review actual scoring.'),
 ('planner','Weve also developed a personalized study planner','Personalized study planner','planner','Availability, deadline, weekly schedule, real missed-task rescheduling and recalculation preserving completed work.'),
 ('frontend','For the current version','Current frontend implementation','dashboard / settings','Show the implemented interface, labelled sample content and local-storage explanation.'),
 ('future','In the future','Future improvements — clearly planned','course overview','Show the existing overview with a temporary video annotation identifying AI/transcripts/auth/cloud as planned.'),
 ('mission','Our overall goal is simple','Product mission','paths / dashboard','Show the organized learning roadmap, then return to the overview.'),
 ('closing','Thank you for watching','Closing','dashboard','Finish on the actual branded dashboard and retain the full audio ending.')
]
scene_rows=[]
for i,(key,phrase,title,page,desc) in enumerate(scenes):
 start=onset(phrase);end=onset(scenes[i+1][1]) if i+1<len(scenes) else speech['duration']
 scene_rows.append({'id':key,'start':start,'end':end,'title':title,'page':page,'phrase':phrase,'description':desc})
actions=[]
def add(phrase,delta,action,label,**kwargs):
 actions.append({'at':round(max(0,onset(phrase)+delta),3),'anchor':phrase,'offset':delta,'action':action,'label':label,**kwargs})
def nav(phrase,delta,path,label,ready='h1'):add(phrase,delta,'navigate',label,path=path,ready=ready)
def point(phrase,delta,selector,label):add(phrase,delta,'point',label,selector=selector)
def scroll(phrase,delta,selector,label,offset=140,duration=650):add(phrase,delta,'scroll',label,selector=selector,offset=offset,duration=duration)
def click(phrase,delta,text,label):add(phrase,delta,'click_text',label,text=text)
def fill(phrase,delta,selector,value,label):add(phrase,delta,'fill',label,selector=selector,value=value)
# Opening moves stay within the dashboard while the introduction describes the problem.
add('Hello everyone',0,'hold','Intro starts on fully loaded dashboard')
point('a personalized learning',0.3,'.brand','Establish LearnPath branding')
point('finding the right learning sequence',-.2,'.continue-card','Point to the next learning step')
point('staying consistent',-.1,'.daily-card','Highlight focused daily learning')
point('tracking progress',.1,'.course-grid .atlas-progress','Highlight visible course progress')
point('Our platform brings everything together',.2,'.dashboard-main','Keep the complete learning workspace in view')
point('Starting with the dashboard',.2,'.course-grid','Dashboard course collection overview')
point('Track their learning progress',.1,'.course-grid .progress-label','Course completion indicators')
point('check their study goals',-.1,'.daily-card','Daily study goal')
point('quickly continue',-.05,'.continue-card .btn','Continue-learning action')
# A complete real course save is compressed into the short course-management narration.
nav('Users can also create their own courses',-.55,'courses','Course collection ready before course narration')
nav('create their own courses',-.15,'courses/new','Open real course creation form',ready='#course-form')
fill('create their own courses',.18,'#title','JavaScript Field Notes','Enter course title')
fill('create their own courses',.46,'#subject','Web development','Choose a real subject')
fill('create their own courses',.74,'#description','A practical notebook for building interactive websites with JavaScript.','Describe the learning objective')
fill('add learning resources',-.12,'#video','https://www.youtube.com/watch?v=W6NZfCO5SIk','Add a real video resource URL')
click('add learning resources',.5,'Create course','Save course through the functional form')
nav('organize lessons into structured modules',-.05,'path/{course}','Show existing modules while structured lessons are described',ready='.module-card')
scroll('One of the main features',-.6,'.page-heading','Learning path section is visible before its introduction',offset=105,duration=400)
# Goal wizard controls follow the exact nouns in the voiceover.
add('Instead of following the same learning sequence',-.3,'click_text','Open the saved learning profile',text='Adjust learning goal',role='link')
fill('Instead of following the same learning sequence',.25,'#objective','Build interactive websites with confidence','Confirm a concrete learning goal')
click('users can select their current knowledge level',-.6,'Continue','Open knowledge-level step')
add('current knowledge level',-.35,'select','Select Intermediate knowledge level',selector='#level',value='Intermediate')
fill('define their learning goals',.1,'#knownTopics','Variables','Record an already-known topic')
click('specify how much time',-.2,'Continue','Open weekly availability and target-date step')
fill('how much time they can dedicate',-.1,'#weeklyHours','5','Set five weekly study hours')
click('Based on this information',-.95,'Build my sample path','Generate the rule-based sample path')
click('Based on this information',-.65,'Build updated path','Confirm regeneration while preserving edits and completion')
add('Based on this information',-.35,'dismiss_confirm','Defer planner recalculation to the study-planner demonstration',text='Cancel')
scroll('creates a structured learning pathway',.15,'.roadmap','Review ordered modules and skip suggestions',offset=110)
point('using rule based logic',.1,'.module-card:nth-child(2)','Show rule-based structure without an AI claim')
scroll('helping users understand',.1,'.module-card:nth-child(2)','Show the next available module and prerequisites',offset=160)
# Notes appear during notes narration, then the timer returns to view before its mention.
nav('Moving to the lesson workspace',-.6,'lesson/{course}/{lesson}','Lesson workspace ready before its narration',ready='.timer-card')
scroll('each lesson includes',.0,'.objectives-panel','Bring objectives and sample summary into view',offset=140,duration=500)
scroll('summaries',-.2,'.notes-paper','Show summary and key concepts together',offset=160,duration=450)
scroll('revision notes',-.35,'#revision','Show actual editable revision notes',offset=170,duration=400)
scroll('Weve also included a study timer',-.55,'.page-heading','Return to timer before the timer explanation',offset=145,duration=450)
click('a study timer',-.1,'Start focus','Start the real study timer')
point('track the time they spend studying',.1,'.timer-display','Show the ticking elapsed-time display')
click('a lesson is completed',.2,'Complete lesson','Complete the lesson; progress and plan update immediately')
point('progress is updated automatically',.1,'.lesson-checkpoint','Show completed-lesson state')
# Analytics are in view before the feature heading begins.
nav('Another important feature is the progress dashboard',-.6,'progress','Progress analytics ready before progress narration',ready='.progress-editorial')
point('completed lessons',-.05,'.progress-big','Highlight updated completion')
point('total study time',-.15,'.metric-grid>div:first-child','Highlight actual logged study time')
point('daily and weekly learning goals',-.2,'.daily-card','Show daily-goal progress')
scroll('weekly activity',-.2,'.analytics-grid','Show seven-day activity chart and goal',offset=210,duration=500)
scroll('learning streaks',-.55,'.metric-grid','Bring current and longest streak into view',offset=170,duration=350)
point('learning streaks',-.15,'.metric-grid','Point toward streak metrics')
scroll('This helps students stay consistent',.25,'.analytics-grid + .analytics-grid','Show recent learning activity',offset=180,duration=500)
# A real unfinished five-question practice is seeded with three prior answers.
# Only two remain, so the short spoken demo can show legible answers and actual submission.
nav('Next we have the quiz section',-.6,'quizzes?course={course}','Quiz hub ready before quiz narration',ready='.quiz-feature')
nav('Learners can attempt practice questions',-.55,'quiz','Resume the real sample quiz with two remaining answers',ready='.question-card')
add('Learners can attempt practice questions',.05,'quiz_answer','Select the first outstanding answer',question=0,option=1)
add('practice questions',.15,'quiz_answer','Select the second outstanding answer',question=1,option=2)
scroll('submit their answers',-.75,'#quiz-form button[type="submit"]','Bring submission into view after the two answers',offset=700,duration=400)
add('submit their answers',-.2,'click','Submit actual answers for automatic scoring',selector='#quiz-form button[type="submit"]')
scroll('along with explanations',-.2,'.answer-review','Show correct answers and explanations as they are mentioned',offset=220,duration=450)
scroll('analyzes performance across different topics',-.3,'.topic-performance','Show topic-wise classification',offset=190,duration=550)
scroll('Based on these results',-.4,'.revision-card','Show weak-topic revision lessons and recommendations',offset=210,duration=500)
point('recommend topics and lessons for revision',-.1,'.revision-links','Specific revision-note links')
# Demonstrate existing missed tasks and a genuine availability-driven recalculation.
nav('Weve also developed a personalized study planner',-.6,'planner','Study planner ready before planner introduction',ready='.week-grid')
point('available study hours',-.1,'.weekday-inputs','Available study minutes by weekday')
point('target deadlines',-.1,'#deadline','Target deadline control')
point('organizes lessons into a practical study schedule',-.15,'.week-grid','Show ordered daily tasks across the weekly schedule')
click('If a task is missed',-.1,'Reschedule missed tasks','Actually reschedule seeded missed tasks')
fill('the learners availability changes',-.1,'#day-1','75','Change Monday availability to seventy-five minutes')
add('the schedule can be adjusted',-.15,'click','Save changed availability and recalculate future tasks',selector='#planner-form button[type="submit"]')
point('without losing completed progress',.15,'.task-card.done','Show the preserved completed lesson task')
# Current implementation and future scope are visually distinguished.
nav('For the current version',-.55,'dashboard','Return to the implemented frontend overview',ready='.continue-card')
point('functional responsive front end',-.05,'.course-grid','Show working frontend course collection')
nav('Weve used sample educational content',-.55,'settings','Show the honest local-data and sample-content explanation',ready='.local-data-panel')
point('sample educational content',.1,'.local-data-panel','Identify sample educational content')
point('local browser storage',-.1,'.local-data-panel','Identify local browser persistence')
nav('In the future',-.55,'course/{course}','Show existing overview while future work is described',ready='.course-overview')
add('In the future',-.2,'roadmap_label','Clearly mark future integrations as planned, not implemented')
point('real AI powered content generation',0,'.course-overview','Keep the existing sample course in view during future roadmap')
add('Our overall goal is simple',-.55,'clear_label','Remove future-roadmap annotation before the conclusion')
nav('Our overall goal is simple',-.4,'paths','Show organized learning roadmaps for the mission statement',ready='.path-preview')
nav('With LearnPath AI we want',-.55,'dashboard','Return to branded dashboard for the closing mission',ready='.continue-card')
point('spend less time figuring out what to study',.1,'.continue-card','Finish on the clear next-learning action')
point('Thank you for watching',-.3,'.brand','Close on the existing LearnPath branding')
# Verification points derive from spoken phrases; no invented scene durations.
checks=[('intro','Hello everyone',1.0,'dashboard','.continue-card'),('dashboard','Starting with the dashboard',.8,'dashboard','.course-grid'),('courses','add learning resources',.15,'courses/new','#course-form'),('paths','One of the main features',.5,'path','.course-overview'),('goal','current knowledge level',.55,'goal','#goal-form'),('generated-path','using rule based logic',.6,'path','.roadmap'),('lesson','Moving to the lesson workspace',.65,'lesson','.timer-card'),('notes','important concepts',.0,'lesson','.concept-grid'),('revision','revision notes',.35,'lesson','#revision'),('timer','track the time they spend studying',.65,'lesson','.timer-display'),('completed','progress is updated automatically',.65,'lesson','.lesson-checkpoint'),('progress','Another important feature is the progress dashboard',.65,'progress','.progress-editorial'),('activity','weekly activity',.7,'progress','.activity-chart'),('quiz','Learners can attempt practice questions',.0,'quiz','.question-card'),('quiz-results','instantly view their scores',.55,'results','.result-score'),('explanations','explanations',.35,'results','.answer-review'),('topics','different topics',.3,'results','.topic-performance'),('recommendations','recommend topics and lessons for revision',.2,'results','.revision-card'),('planner','Weve also developed a personalized study planner',.8,'planner','.week-grid'),('schedule','practical study schedule',.4,'planner','.week-grid'),('recalculated','completed progress',.1,'planner','.task-card.done'),('frontend','intuitive user experience',.1,'dashboard','.continue-card'),('local-storage','local browser storage',.5,'settings','.local-data-panel'),('future','video transcript processing',.1,'course','#video-roadmap-label'),('mission','clear personalized and manageable learning experience',.1,'paths','.path-preview'),('closing','Thank you for watching',.7,'dashboard','.brand')]
check_rows=[]
for key,phrase,offset,path,selector in checks:
 at=round(onset(phrase)+offset,3);check_rows.append({'id':key,'at':at,'anchor':phrase,'expectedRoute':path,'selector':selector,'file':f'reference-{key}.png'})
 actions.append({'at':at,'anchor':phrase,'offset':offset,'action':'snapshot','label':f'Verification reference: {key}','file':f'reference-{key}.png','expectedRoute':path,'selector':selector})
actions.sort(key=lambda a:a['at'])
timeline={'audio':speech['audio'],'audioSha256':speech['sha256'],'duration':speech['duration'],'timingSource':speech['method'],'scenes':scene_rows,'checkpoints':check_rows,'actions':actions}
(ROOT/'timeline.json').write_text(json.dumps(timeline,indent=2))
lines=['# LearnPath AI — narration-driven video storyboard','',f"Source audio: `{speech['audio']}`",f"FFprobe duration: **{speech['duration']:.6f} seconds** (03:00.080).",f"SHA-256: `{speech['sha256']}`",'',f"Timing source: {speech['method']}. The original MP3 is decoded locally for analysis; no audio is uploaded or regenerated.",'','## Master timeline','', '| Spoken interval | Exact spoken cue | Website view and demonstration |','|---|---|---|']
for row in scene_rows:lines.append(f"| {clock(row['start'])}–{clock(row['end'])} | {row['phrase']} | **{row['title']}** — {row['description']} |")
lines+=['','## Synchronization contract','','- Every action below is anchored to an observed word onset. Navigation leads a new feature by 0.55–0.60 seconds to allow rendering before its explanation.','- A magenta pre-roll marker identifies the exact first content frame; it is removed during processing. The narration starts at exported video time zero.','- Capture uses an isolated Chromium context and fresh seeded localStorage, preserving existing user progress. Two missed tasks are seeded for the rescheduling demonstration.','- The quiz is a real five-question DOM practice with three existing demo answers; two answers and actual submission are demonstrated on camera to fit the narration. Scoring and explanations come from the existing app.','- Learning-goal changes are saved, but planner recalculation is deferred until the planner segment.','- The running lesson timer remains under one minute in this short demonstration; the existing app correctly discards it on completion. Existing seeded study logs supply the analytics.','- Future integrations receive a video-only “planned” annotation; no unavailable feature is represented as implemented.','- No audio speed, pitch, or voice processing is applied. Only AAC encoding and frame-accurate duration matching are used.','','## Every planned action','','| Time | Audio anchor | Offset | Automated action |','|---|---|---|---|']
for a in actions:lines.append(f"| {clock(a['at'])} | {a['anchor']} | {a['offset']:+.2f}s | {a['label']} |")
lines+=['','## Verification frames','','| Time | Spoken cue | Expected route |','|---|---|---|']
for c in check_rows:lines.append(f"| {clock(c['at'])} | {c['anchor']} | `{c['expectedRoute']}` — {c['id']} |")
lines+=['','## Recognized narration (word-aligned source)','','See `video/narration.words.json` for every recognized word and its start/end timestamp, and `video/narration.srt` for subtitle intervals.','']
for s in speech['segments']:lines.append(f"- **{clock(s['start'])}–{clock(s['end'])}** {s['text']}")
(ROOT.parent/'VIDEO_STORYBOARD.md').write_text('\n'.join(lines)+'\n')
print(f"Created storyboard and {len(actions)} speech-anchored actions, {len(check_rows)} verification frames.")
for scene in scene_rows:print(f"{scene['start']:7.2f}–{scene['end']:7.2f} {scene['title']}")
