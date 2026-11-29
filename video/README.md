# Narration-synchronized video submission

The complete process is automatic. It reads the existing voiceover, recognizes its words locally, derives a storyboard and action timestamps, dry-runs and records an isolated Chromium walkthrough, encodes with FFmpeg, verifies the export, then saves the final MP4 to Desktop. No manual navigation or screen recording is used.

```bash
bash video/run-video.sh
# Or supply another copy of the same narration:
bash video/run-video.sh /path/to/LearnPath-AI-Voiceover.mp3
```

Requirements: Python 3, Node/project dependencies, Google Chrome, FFmpeg/FFprobe. The script creates an isolated Python environment, downloads local recognition/recorder dependencies, and starts Vite on port 5174 if necessary. The voiceover is never uploaded. The browser profile and seeded localStorage are disposable; normal learning progress is untouched.

Individual stages:

```bash
video/.venv/bin/python video/transcribe.py
video/.venv/bin/python video/build_storyboard.py
video/.venv/bin/python video/record.py --dry-run
video/.venv/bin/python video/record.py
bash video/render-video.sh
video/.venv/bin/python video/verify.py
```

`record.py --url http://localhost:5174` can target another locally running copy. `--chrome /path/to/Chromium` supports another Chromium binary. Output remains a clean 1920 × 1080 page viewport.

- `../VIDEO_STORYBOARD.md`: complete spoken-cue storyboard and every timed action.
- `timeline.json`: master action timeline derived from actual word timestamps.
- `narration.words.json`, `narration.txt`, `narration.srt`: local transcription evidence.
- `artifacts/recording-log.json`: actual start/finish times, page and viewport checks.
- `render-video.sh` and `process_video.py`: marker-based trim, 30 FPS H.264/AAC MP4 export; no pitch/speed changes.
- `verify.py`: FFprobe checks, frame-to-reference comparisons, complete decode/black-frame scan, original-audio correlation and required-motion checks.
- `../VIDEO_VERIFICATION_REPORT.md`: final human-readable verification report.
- `artifacts/verification-frames/`: extracted final-video screenshots at narration timestamps.

Only temporary cursor, sync marker, and clearly labelled future-roadmap video annotations are injected into the disposable recording page. No actual website source files are changed. The pre-roll sync marker never appears in the exported video. Sample content and future integrations remain accurately labelled.
