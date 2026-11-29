# LearnPath AI — video verification report

**Result: PASS — 75 checks passed.**

Desktop deliverable: `/Users/shubhmohta/Desktop/LearnPath-AI-Final-Submission.mp4`

Verified render source: `/Users/shubhmohta/Projects/learnpath-ai/video/artifacts/LearnPath-AI-Final-Submission.mp4`
Video SHA-256: `c3e06f6e40f6a26232b6f4db490ffbf9b95b2d88515d5aff9b61839aa36e35ad`
Narration: `/Users/shubhmohta/Downloads/LearnPath-AI-Voiceover.mp3`
Audio duration: **180.080s**. Video duration: **180.080s**. Difference: **0.0 ms**, within one 30 FPS frame.
Format: **1920 × 1080, 30 FPS, H.264/yuv420p, AAC**.
Pre-roll sync offset removed: **1.840s**. Maximum action lateness: **25.0 ms**.

## Scene-to-narration verification

Each extracted frame was taken from the final MP4 with FFmpeg at a narration-derived timestamp. The expected route and target element were validated live during capture. Pixel comparison against the synchronized browser reference confirms the exported frame shows the same scene.

| Time | Spoken subject | Actual view | Image match |
|---|---|---|---|
| 1.000s | intro | `dashboard` | PASS · SSIM 0.9998, pixel MAE 1.154 |
| 27.560s | dashboard | `dashboard` | PASS · SSIM 0.9998, pixel MAE 1.128 |
| 38.390s | courses | `courses` | PASS · SSIM 0.9989, pixel MAE 1.107 |
| 43.040s | paths | `path` | PASS · SSIM 0.9994, pixel MAE 1.041 |
| 52.290s | goal | `goal` | PASS · SSIM 0.9992, pixel MAE 1.063 |
| 62.080s | generated-path | `path` | PASS · SSIM 0.9992, pixel MAE 0.997 |
| 67.210s | lesson | `lesson` | PASS · SSIM 0.9992, pixel MAE 1.114 |
| 71.300s | notes | `lesson` | PASS · SSIM 0.9991, pixel MAE 1.026 |
| 72.990s | revision | `lesson` | PASS · SSIM 0.9988, pixel MAE 0.981 |
| 77.250s | timer | `lesson` | PASS · SSIM 0.9993, pixel MAE 1.096 |
| 80.790s | completed | `lesson` | PASS · SSIM 0.9993, pixel MAE 1.116 |
| 83.050s | progress | `progress` | PASS · SSIM 0.9993, pixel MAE 1.098 |
| 91.340s | activity | `progress` | PASS · SSIM 0.9987, pixel MAE 1.037 |
| 99.900s | quiz | `quiz` | PASS · SSIM 0.9990, pixel MAE 1.056 |
| 103.850s | quiz-results | `results` | PASS · SSIM 0.9992, pixel MAE 1.004 |
| 105.570s | explanations | `results` | PASS · SSIM 0.9992, pixel MAE 0.988 |
| 109.000s | topics | `results` | PASS · SSIM 0.9989, pixel MAE 0.947 |
| 115.060s | recommendations | `results` | PASS · SSIM 0.9939, pixel MAE 0.995 |
| 118.240s | planner | `planner` | PASS · SSIM 0.9989, pixel MAE 1.164 |
| 126.440s | schedule | `planner` | PASS · SSIM 0.9989, pixel MAE 1.156 |
| 133.140s | recalculated | `planner` | PASS · SSIM 0.9992, pixel MAE 1.101 |
| 139.700s | frontend | `dashboard` | PASS · SSIM 0.9998, pixel MAE 1.142 |
| 146.520s | local-storage | `settings` | PASS · SSIM 0.9991, pixel MAE 1.055 |
| 156.560s | future | `course` | PASS · SSIM 0.9995, pixel MAE 1.071 |
| 166.900s | mission | `paths` | PASS · SSIM 0.9989, pixel MAE 0.939 |
| 178.400s | closing | `dashboard` | PASS · SSIM 0.9998, pixel MAE 1.134 |

## Integrity and presentation checks

- Original MP3 SHA-256 unchanged; no narration replacement, pitch change, time stretch, music, or voice generation.
- Decoded original/exported audio waveform correlation: **0.999978**; narration is aligned from its first sample.
- Full video decoded without errors; FFmpeg detected no black-frame intervals.
- All required motion intervals contain visible changes. Static reading holds between planned interactions are intentional; the video is not a still-image slideshow.
- No browser chrome, editor, terminal, debug overlay, or personal notifications are captured. The recording is the Chromium page viewport only.
- Existing user data and browser profiles were not used. No website source changes were made for recording.
- Real course save, goal/path generation, timer, lesson completion, quiz scoring, and plan rescheduling/recalculation were exercised.
- Quiz has three seeded prior answers and two on-camera answers; the app calculates the submitted result.
- Future AI/transcript/auth/cloud integrations are explicitly marked planned during that narration.

## Evidence

- `video/artifacts/recording-log.json`: planned and actual timing, page URLs, headings, and viewport checks for every action.
- `video/artifacts/verification.json`: complete machine-readable results.
- `video/artifacts/verification-frames/`: FFmpeg screenshots at every key spoken timestamp.
- `video/artifacts/verification-contact-sheet.png`: visual inspection index.
- `video/narration.words.json`, `video/narration.srt`: locally recognized words and timestamps.
- `VIDEO_STORYBOARD.md`, `video/timeline.json`: complete narration-driven storyboard and automation plan.

## Delivery

Desktop copy was verified byte-for-byte using SHA-256: `c3e06f6e40f6a26232b6f4db490ffbf9b95b2d88515d5aff9b61839aa36e35ad`.
Opening and final frames were also extracted and visually inspected; both show the LearnPath AI dashboard, with no pre-roll marker or cutoff.
