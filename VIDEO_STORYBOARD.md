# LearnPath AI — narration-driven video storyboard

Source audio: `/Users/shubhmohta/Downloads/LearnPath-AI-Voiceover.mp3`
FFprobe duration: **180.080000 seconds** (03:00.080).
SHA-256: `736b8789ae33f95e1ebe7a0617c03c2c36c5ef5fab470640cd6a11caa8605246`

Timing source: faster-whisper local CPU int8, beam 5, word timestamps. The original MP3 is decoded locally for analysis; no audio is uploaded or regenerated.

## Master timeline

| Spoken interval | Exact spoken cue | Website view and demonstration |
|---|---|---|
| 00:00.000–00:26.760 | Hello everyone | **Dashboard introduction** — Introducing the platform and the problem it solves. |
| 00:26.760–00:35.820 | Starting with the dashboard | **Dashboard overview** — Courses, course progress, daily focus and Continue learning. |
| 00:35.820–00:42.540 | Users can also create their own courses | **Course management** — Create a real course with a resource URL; then show existing structured modules. |
| 00:42.540–01:06.560 | One of the main features | **Personalized learning paths** — Show the roadmap, change learner profile, and generate a real rule-based sample path. |
| 01:06.560–01:22.400 | Moving to the lesson workspace | **Lesson workspace & notes** — Objectives, summaries, concepts, revision notes, real study timer, completion. |
| 01:22.400–01:37.760 | Another important feature is the progress dashboard | **Progress analytics** — Updated completion, study time, goals, seven-day activity and streaks. |
| 01:37.760–01:57.440 | Next we have the quiz section | **Quiz and results** — Resume a sample practice, answer its two remaining questions, submit and review actual scoring. |
| 01:57.440–02:14.520 | Weve also developed a personalized study planner | **Personalized study planner** — Availability, deadline, weekly schedule, real missed-task rescheduling and recalculation preserving completed work. |
| 02:14.520–02:30.880 | For the current version | **Current frontend implementation** — Show the implemented interface, labelled sample content and local-storage explanation. |
| 02:30.880–02:41.780 | In the future | **Future improvements — clearly planned** — Show the existing overview with a temporary video annotation identifying AI/transcripts/auth/cloud as planned. |
| 02:41.780–02:57.700 | Our overall goal is simple | **Product mission** — Show the organized learning roadmap, then return to the overview. |
| 02:57.700–03:00.080 | Thank you for watching | **Closing** — Finish on the actual branded dashboard and retain the full audio ending. |

## Synchronization contract

- Every action below is anchored to an observed word onset. Navigation leads a new feature by 0.55–0.60 seconds to allow rendering before its explanation.
- A magenta pre-roll marker identifies the exact first content frame; it is removed during processing. The narration starts at exported video time zero.
- Capture uses an isolated Chromium context and fresh seeded localStorage, preserving existing user progress. Two missed tasks are seeded for the rescheduling demonstration.
- The quiz is a real five-question DOM practice with three existing demo answers; two answers and actual submission are demonstrated on camera to fit the narration. Scoring and explanations come from the existing app.
- Learning-goal changes are saved, but planner recalculation is deferred until the planner segment.
- The running lesson timer remains under one minute in this short demonstration; the existing app correctly discards it on completion. Existing seeded study logs supply the analytics.
- Future integrations receive a video-only “planned” annotation; no unavailable feature is represented as implemented.
- No audio speed, pitch, or voice processing is applied. Only AAC encoding and frame-accurate duration matching are used.

## Every planned action

| Time | Audio anchor | Offset | Automated action |
|---|---|---|---|
| 00:00.000 | Hello everyone | +0.00s | Intro starts on fully loaded dashboard |
| 00:01.000 | Hello everyone | +1.00s | Verification reference: intro |
| 00:03.480 | a personalized learning | +0.30s | Establish LearnPath branding |
| 00:10.120 | finding the right learning sequence | -0.20s | Point to the next learning step |
| 00:12.040 | staying consistent | -0.10s | Highlight focused daily learning |
| 00:13.680 | tracking progress | +0.10s | Highlight visible course progress |
| 00:19.940 | Our platform brings everything together | +0.20s | Keep the complete learning workspace in view |
| 00:26.960 | Starting with the dashboard | +0.20s | Dashboard course collection overview |
| 00:27.560 | Starting with the dashboard | +0.80s | Verification reference: dashboard |
| 00:29.960 | Track their learning progress | +0.10s | Course completion indicators |
| 00:31.840 | check their study goals | -0.10s | Daily study goal |
| 00:33.370 | quickly continue | -0.05s | Continue-learning action |
| 00:35.270 | Users can also create their own courses | -0.55s | Course collection ready before course narration |
| 00:36.370 | create their own courses | -0.15s | Open real course creation form |
| 00:36.700 | create their own courses | +0.18s | Enter course title |
| 00:36.980 | create their own courses | +0.46s | Choose a real subject |
| 00:37.260 | create their own courses | +0.74s | Describe the learning objective |
| 00:38.120 | add learning resources | -0.12s | Add a real video resource URL |
| 00:38.390 | add learning resources | +0.15s | Verification reference: courses |
| 00:38.740 | add learning resources | +0.50s | Save course through the functional form |
| 00:39.770 | organize lessons into structured modules | -0.05s | Show existing modules while structured lessons are described |
| 00:41.940 | One of the main features | +105.00s | Learning path section is visible before its introduction |
| 00:43.040 | One of the main features | +0.50s | Verification reference: paths |
| 00:47.180 | Instead of following the same learning sequence | -0.30s | Open the saved learning profile |
| 00:47.730 | Instead of following the same learning sequence | +0.25s | Confirm a concrete learning goal |
| 00:50.000 | users can select their current knowledge level | -0.60s | Open knowledge-level step |
| 00:51.390 | current knowledge level | -0.35s | Select Intermediate knowledge level |
| 00:52.290 | current knowledge level | +0.55s | Verification reference: goal |
| 00:53.140 | define their learning goals | +0.10s | Record an already-known topic |
| 00:54.500 | specify how much time | -0.20s | Open weekly availability and target-date step |
| 00:54.920 | how much time they can dedicate | -0.10s | Set five weekly study hours |
| 00:56.830 | Based on this information | -0.95s | Generate the rule-based sample path |
| 00:57.130 | Based on this information | -0.65s | Confirm regeneration while preserving edits and completion |
| 00:57.430 | Based on this information | -0.35s | Defer planner recalculation to the study-planner demonstration |
| 00:59.830 | creates a structured learning pathway | +110.00s | Review ordered modules and skip suggestions |
| 01:01.580 | using rule based logic | +0.10s | Show rule-based structure without an AI claim |
| 01:02.080 | using rule based logic | +0.60s | Verification reference: generated-path |
| 01:03.460 | helping users understand | +160.00s | Show the next available module and prerequisites |
| 01:05.960 | Moving to the lesson workspace | -0.60s | Lesson workspace ready before its narration |
| 01:07.210 | Moving to the lesson workspace | +0.65s | Verification reference: lesson |
| 01:08.360 | each lesson includes | +140.00s | Bring objectives and sample summary into view |
| 01:10.200 | summaries | +160.00s | Show summary and key concepts together |
| 01:11.300 | important concepts | +0.00s | Verification reference: notes |
| 01:12.290 | revision notes | +170.00s | Show actual editable revision notes |
| 01:12.990 | revision notes | +0.35s | Verification reference: revision |
| 01:13.290 | Weve also included a study timer | +145.00s | Return to timer before the timer explanation |
| 01:14.600 | a study timer | -0.10s | Start the real study timer |
| 01:16.700 | track the time they spend studying | +0.10s | Show the ticking elapsed-time display |
| 01:17.250 | track the time they spend studying | +0.65s | Verification reference: timer |
| 01:19.020 | a lesson is completed | +0.20s | Complete the lesson; progress and plan update immediately |
| 01:20.240 | progress is updated automatically | +0.10s | Show completed-lesson state |
| 01:20.790 | progress is updated automatically | +0.65s | Verification reference: completed |
| 01:21.800 | Another important feature is the progress dashboard | -0.60s | Progress analytics ready before progress narration |
| 01:23.050 | Another important feature is the progress dashboard | +0.65s | Verification reference: progress |
| 01:26.790 | completed lessons | -0.05s | Highlight updated completion |
| 01:28.070 | total study time | -0.15s | Highlight actual logged study time |
| 01:29.320 | daily and weekly learning goals | -0.20s | Show daily-goal progress |
| 01:30.440 | weekly activity | +210.00s | Show seven-day activity chart and goal |
| 01:31.340 | weekly activity | +0.70s | Verification reference: activity |
| 01:31.450 | learning streaks | +170.00s | Bring current and longest streak into view |
| 01:31.850 | learning streaks | -0.15s | Point toward streak metrics |
| 01:33.490 | This helps students stay consistent | +180.00s | Show recent learning activity |
| 01:37.160 | Next we have the quiz section | -0.60s | Quiz hub ready before quiz narration |
| 01:39.350 | Learners can attempt practice questions | -0.55s | Resume the real sample quiz with two remaining answers |
| 01:39.900 | Learners can attempt practice questions | +0.00s | Verification reference: quiz |
| 01:39.950 | Learners can attempt practice questions | +0.05s | Select the first outstanding answer |
| 01:40.710 | practice questions | +0.15s | Select the second outstanding answer |
| 01:41.230 | submit their answers | +700.00s | Bring submission into view after the two answers |
| 01:41.780 | submit their answers | -0.20s | Submit actual answers for automatic scoring |
| 01:43.850 | instantly view their scores | +0.55s | Verification reference: quiz-results |
| 01:44.360 | along with explanations | +220.00s | Show correct answers and explanations as they are mentioned |
| 01:45.570 | explanations | +0.35s | Verification reference: explanations |
| 01:47.000 | analyzes performance across different topics | +190.00s | Show topic-wise classification |
| 01:49.000 | different topics | +0.30s | Verification reference: topics |
| 01:53.000 | Based on these results | +210.00s | Show weak-topic revision lessons and recommendations |
| 01:54.760 | recommend topics and lessons for revision | -0.10s | Specific revision-note links |
| 01:55.060 | recommend topics and lessons for revision | +0.20s | Verification reference: recommendations |
| 01:56.840 | Weve also developed a personalized study planner | -0.60s | Study planner ready before planner introduction |
| 01:58.240 | Weve also developed a personalized study planner | +0.80s | Verification reference: planner |
| 02:01.180 | available study hours | -0.10s | Available study minutes by weekday |
| 02:02.440 | target deadlines | -0.10s | Target deadline control |
| 02:04.290 | organizes lessons into a practical study schedule | -0.15s | Show ordered daily tasks across the weekly schedule |
| 02:06.440 | practical study schedule | +0.40s | Verification reference: schedule |
| 02:07.680 | If a task is missed | -0.10s | Actually reschedule seeded missed tasks |
| 02:09.000 | the learners availability changes | -0.10s | Change Monday availability to seventy-five minutes |
| 02:10.870 | the schedule can be adjusted | -0.15s | Save changed availability and recalculate future tasks |
| 02:12.270 | without losing completed progress | +0.15s | Show the preserved completed lesson task |
| 02:13.140 | completed progress | +0.10s | Verification reference: recalculated |
| 02:13.970 | For the current version | -0.55s | Return to the implemented frontend overview |
| 02:17.310 | functional responsive front end | -0.05s | Show working frontend course collection |
| 02:19.700 | intuitive user experience | +0.10s | Verification reference: frontend |
| 02:20.930 | Weve used sample educational content | -0.55s | Show the honest local-data and sample-content explanation |
| 02:22.180 | sample educational content | +0.10s | Identify sample educational content |
| 02:25.920 | local browser storage | -0.10s | Identify local browser persistence |
| 02:26.520 | local browser storage | +0.50s | Verification reference: local-storage |
| 02:30.330 | In the future | -0.55s | Show existing overview while future work is described |
| 02:30.680 | In the future | -0.20s | Clearly mark future integrations as planned, not implemented |
| 02:33.780 | real AI powered content generation | +0.00s | Keep the existing sample course in view during future roadmap |
| 02:36.560 | video transcript processing | +0.10s | Verification reference: future |
| 02:41.230 | Our overall goal is simple | -0.55s | Remove future-roadmap annotation before the conclusion |
| 02:41.380 | Our overall goal is simple | -0.40s | Show organized learning roadmaps for the mission statement |
| 02:46.900 | clear personalized and manageable learning experience | +0.10s | Verification reference: mission |
| 02:50.010 | With LearnPath AI we want | -0.55s | Return to branded dashboard for the closing mission |
| 02:53.000 | spend less time figuring out what to study | +0.10s | Finish on the clear next-learning action |
| 02:57.400 | Thank you for watching | -0.30s | Close on the existing LearnPath branding |
| 02:58.400 | Thank you for watching | +0.70s | Verification reference: closing |

## Verification frames

| Time | Spoken cue | Expected route |
|---|---|---|
| 00:01.000 | Hello everyone | `dashboard` — intro |
| 00:27.560 | Starting with the dashboard | `dashboard` — dashboard |
| 00:38.390 | add learning resources | `courses/new` — courses |
| 00:43.040 | One of the main features | `path` — paths |
| 00:52.290 | current knowledge level | `goal` — goal |
| 01:02.080 | using rule based logic | `path` — generated-path |
| 01:07.210 | Moving to the lesson workspace | `lesson` — lesson |
| 01:11.300 | important concepts | `lesson` — notes |
| 01:12.990 | revision notes | `lesson` — revision |
| 01:17.250 | track the time they spend studying | `lesson` — timer |
| 01:20.790 | progress is updated automatically | `lesson` — completed |
| 01:23.050 | Another important feature is the progress dashboard | `progress` — progress |
| 01:31.340 | weekly activity | `progress` — activity |
| 01:39.900 | Learners can attempt practice questions | `quiz` — quiz |
| 01:43.850 | instantly view their scores | `results` — quiz-results |
| 01:45.570 | explanations | `results` — explanations |
| 01:49.000 | different topics | `results` — topics |
| 01:55.060 | recommend topics and lessons for revision | `results` — recommendations |
| 01:58.240 | Weve also developed a personalized study planner | `planner` — planner |
| 02:06.440 | practical study schedule | `planner` — schedule |
| 02:13.140 | completed progress | `planner` — recalculated |
| 02:19.700 | intuitive user experience | `dashboard` — frontend |
| 02:26.520 | local browser storage | `settings` — local-storage |
| 02:36.560 | video transcript processing | `course` — future |
| 02:46.900 | clear personalized and manageable learning experience | `paths` — mission |
| 02:58.400 | Thank you for watching | `dashboard` — closing |

## Recognized narration (word-aligned source)

See `video/narration.words.json` for every recognized word and its start/end timestamp, and `video/narration.srt` for subtitle intervals.

- **00:00.000–00:29.860** Hello, everyone, and welcome to LearnPath AI, a personalized learning and study management platform. Today, there are thousands of educational videos available online, but finding the right learning sequence, staying consistent, and tracking progress can still be challenging. That's the problem we're trying to solve with LearnPath AI. Our platform brings everything together in one place, making learning more organized, structured, and personalized. Starting with the dashboard, users can get an overview of their courses.
- **00:29.860–00:59.680** Track their learning progress, check their study goals, and quickly continue from where they left off. Users can also create their own courses, add learning resources, and organize lessons into structured modules. One of the main features of LearnPath AI is personalized learning path generation. Instead of following the same learning sequence as everyone else, users can select their current knowledge level, define their learning goals, and specify how much time they can dedicate to studying. Based on this information, the platform
- **00:59.680–01:29.660** creates a structured learning pathway using rule-based logic, helping users understand what they should learn next. Moving to the lesson workspace, each lesson includes learning objectives, summaries, important concepts, and revision notes. We've also included a study timer that allows learners to track the time they spend studying. Once a lesson is completed, the progress is updated automatically. Another important feature is the progress dashboard. Here, users can monitor completed lessons, total study time, daily, and
- **01:29.660–01:59.580** weekly learning goals, weekly activity, and learning streaks. This helps students stay consistent and understand how they're progressing over time. Next, we have the quiz section. Learners can attempt practice questions, submit their answers, and instantly view their scores along with explanations. The platform also analyzes performance across different topics and identifies areas where the learner may need more practice. Based on these results, it can recommend topics and lessons for revision. We've also developed a personalized study
- **01:59.580–02:04.440** planner. Users can set their available study hours and target deadlines, and the application
- **02:04.440–02:10.560** organizes lessons into a practical study schedule. If a task is missed or the learner's availability changes,
- **02:11.020–02:15.340** the schedule can be adjusted without losing completed progress. For the current version,
- **02:15.820–02:20.800** our focus has been on developing a functional, responsive front end with an intuitive user experience.
- **02:21.480–02:27.420** We've used sample educational content, rule-based personalization, and local browser storage to
- **02:27.420–02:33.160** demonstrate the core features without requiring a backend. In the future, LearnPath AI can be
- **02:33.160–02:38.920** extended with real AI-powered content generation, video transcript processing, user authentication,
- **02:39.640–02:45.740** and cloud-based data storage. Our overall goal is simple. To transform scattered online learning
- **02:45.740–02:52.400** resources into a clear, personalized, and manageable learning experience. With LearnPath AI, we want
- **02:52.400–02:57.060** to help learners spend less time figuring out what to study and more time actually learning.
- **02:57.700–02:59.580** Thank you for watching our project demonstration.
