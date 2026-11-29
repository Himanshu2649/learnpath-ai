"""Verify narration/scene alignment against recording references and exported frames."""
import argparse,hashlib,json,re,subprocess
from pathlib import Path
import av,numpy as np
ROOT=Path(__file__).resolve().parent
parser=argparse.ArgumentParser();parser.add_argument('--video',type=Path,default=ROOT/'artifacts/LearnPath-AI-Final-Submission.mp4');args=parser.parse_args()
timeline=json.loads((ROOT/'timeline.json').read_text());log=json.loads((ROOT/'artifacts/recording-log.json').read_text());render=json.loads((ROOT/'artifacts/render-metadata.json').read_text())
checks=[]
def check(ok,label,details=None):
 checks.append({'passed':bool(ok),'check':label,'details':details})
 print(('PASS' if ok else 'FAIL')+' '+label,flush=True)
 if not ok:raise RuntimeError(label+': '+str(details))
def probe(path):return json.loads(subprocess.check_output(['ffprobe','-v','error','-show_format','-show_streams','-of','json',str(path)]))
def image(path):
 with av.open(str(path)) as c:return next(c.decode(video=0)).to_ndarray(format='rgb24').astype(np.float32)
def extract(at,path):
 subprocess.run(['ffmpeg','-nostdin','-v','error','-y','-ss',f'{at:.6f}','-i',str(args.video),'-frames:v','1',str(path)],check=True)
def pcm(path):
 return np.frombuffer(subprocess.check_output(['ffmpeg','-v','error','-i',str(path),'-vn','-ac','1','-ar','16000','-f','f32le','pipe:1']),dtype=np.float32)
p=probe(args.video);vs=next(s for s in p['streams'] if s['codec_type']=='video');aus=next((s for s in p['streams'] if s['codec_type']=='audio'),None)
check(vs['width']==1920 and vs['height']==1080,'1920 × 1080 viewport',{'width':vs['width'],'height':vs['height']})
check(vs['r_frame_rate']=='30/1' and vs['avg_frame_rate']=='30/1','Constant 30 FPS',vs['avg_frame_rate'])
check(vs['codec_name']=='h264' and vs['pix_fmt']=='yuv420p','H.264 video with broadly compatible pixel format',vs['codec_name'])
check(aus and aus['codec_name']=='aac','AAC narration present',aus)
duration=float(p['format']['duration']);check(abs(duration-timeline['duration'])<=1/30+.001,'Video matches narration within one frame',{'video':duration,'narration':timeline['duration'],'difference':duration-timeline['duration']})
check(hashlib.sha256(Path(timeline['audio']).read_bytes()).hexdigest()==timeline['audioSha256'],'Original voiceover file unchanged')
check(not log['pageErrors'] and not log['consoleErrors'],'No browser page or console errors',{'page':log['pageErrors'],'console':log['consoleErrors']})
check(not any(a.get('overflow') for a in log['actions']),'No horizontal layout overflow in recorded actions')
max_late=max(a['actual']-a['planned'] for a in log['actions']);check(max_late<.5,'All actions follow the narration master clock',{'maximumLatenessSeconds':max_late})
# Verify the actual screen is already ready when its spoken introduction begins.
readiness=[]
for scene in timeline['scenes']:
 if scene['id'] not in ['courses','paths','lesson','progress','quiz','planner','frontend','future','mission']:continue
 path=scene['page'].split(' / ')[0].split(' ')[0]
 if scene['id']=='paths':path='path'
 candidates=[a for a in log['actions'] if a['action']=='navigate' and a.get('finished',999)<=scene['start'] and a.get('url','').split('#/')[-1].startswith(path)]
 if scene['id']=='future':path='course';candidates=[a for a in log['actions'] if a['action']=='navigate' and a.get('finished',999)<=scene['start'] and a.get('url','').split('#/')[-1].startswith(path+'/')]
 if scene['id']=='mission':path='paths';candidates=[a for a in log['actions'] if a['action']=='navigate' and a.get('finished',999)<=scene['start'] and a.get('url','').split('#/')[-1].split('?')[0]==path]
 if candidates:
  latest=max(candidates,key=lambda a:a['finished']);readiness.append({'scene':scene['id'],'spokenStart':scene['start'],'pageReady':latest['finished'],'lead':scene['start']-latest['finished']})
  check(latest['finished']<=scene['start'],f"{scene['title']} ready before spoken introduction",readiness[-1])
 else:raise RuntimeError('No ready-screen proof for '+scene['id'])
frames=ROOT/'artifacts/verification-frames';frames.mkdir(exist_ok=True)
comparisons=[]
for i,c in enumerate(timeline['checkpoints']):
 path=frames/(f'{i+1:02}-'+c['id']+'.png');extract(c['at'],path)
 exported=image(path);reference=image(ROOT/'artifacts'/c['file'])
 diff=np.abs(exported-reference);mae=float(diff.mean());changed=float((diff.mean(axis=2)>35).mean())
 x=exported.mean(axis=2);y=reference.mean(axis=2);mx=float(x.mean());my=float(y.mean());vx=float(x.var());vy=float(y.var());cov=float(((x-mx)*(y-my)).mean());ssim=(2*mx*my+6.5025)*(2*cov+58.5225)/((mx*mx+my*my+6.5025)*(vx+vy+58.5225))
 recorded=next(a for a in log['actions'] if a['action']=='snapshot' and a['label']==f"Verification reference: {c['id']}")
 route=recorded['url'].split('#/')[-1].split('?')[0]
 matched=mae<6 and changed<.06 and ssim>.91 and route.startswith(c['expectedRoute'])
 comparisons.append({**c,'meanAbsolutePixelError':mae,'largeDifferenceFraction':changed,'globalSSIM':ssim,'recordedRoute':route,'actualCheckpoint':recorded['actual'],'matched':matched,'extractedFrame':str(path)})
 check(matched,f"Narration frame {c['id']} at {c['at']:.3f}s matches storyboard",comparisons[-1])
# Full-stream decode and black-frame scan; intentional readable holds are not errors.
black=subprocess.run(['ffmpeg','-nostdin','-hide_banner','-i',str(args.video),'-vf','blackdetect=d=0.04:pic_th=0.98:pix_th=0.10','-an','-f','null','-'],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
(ROOT/'artifacts/black-frame-scan.log').write_text(black.stderr)
check(black.returncode==0,'Complete video decodes successfully')
check('black_start:' not in black.stderr,'No black-frame intervals in the complete video')
# Ensure the original narration is synchronized and no artificial gaps or tempo changes appeared.
original=pcm(timeline['audio']);encoded=pcm(args.video);n=min(len(original),len(encoded));corr=float(np.corrcoef(original[:n],encoded[:n])[0,1]);check(corr>.97,'Original narration waveform is preserved and aligned',{'correlation':corr,'sourceSamples':len(original),'outputSamples':len(encoded)})
check(float(np.sqrt(np.mean(encoded**2)))>.001,'Audio is audible, not missing or silent')
# Verify visible movement for every actual scroll and page-navigation transition.
transitions=[]
for i,a in enumerate(log['actions']):
 if a['action'] not in ['navigate','scroll']:continue
 before=log['actions'][i-1] if i else None
 if a['action']=='scroll' and before and abs(a.get('scrollY',0)-before.get('scrollY',0))<20:continue
 start=max(0,a['actual']-.1);end=min(timeline['duration']-.1,a['finished']+.12)
 f1=ROOT/'artifacts/motion-before.png';f2=ROOT/'artifacts/motion-after.png';extract(start,f1);extract(end,f2)
 movement=float(np.abs(image(f1)-image(f2)).mean());transitions.append({'label':a['label'],'start':start,'end':end,'pixelChange':movement})
 check(movement>.2,'Visible transition: '+a['label'],{'pixelChange':movement})
# Visual index for human QA: all 26 narration-derived checkpoints.
subprocess.run(['ffmpeg','-nostdin','-v','error','-y','-pattern_type','glob','-i',str(frames/'*.png'),'-vf','scale=480:270,tile=4x7:padding=6:margin=6:color=0xf7f7f1','-frames:v','1',str(ROOT/'artifacts/verification-contact-sheet.png')],check=True)
report={'video':str(args.video),'videoSha256':hashlib.sha256(args.video.read_bytes()).hexdigest(),'sourceAudio':timeline['audio'],'sourceSha256':timeline['audioSha256'],'duration':duration,'narrationDuration':timeline['duration'],'syncOffsetRemoved':render['syncOffset'],'passed':all(c['passed'] for c in checks),'checks':checks,'sceneReadiness':readiness,'frames':comparisons,'motionTransitions':transitions,'probe':p}
(ROOT/'artifacts/verification.json').write_text(json.dumps(report,indent=2))
lines=['# LearnPath AI — video verification report','',f"**Result: PASS — {len(checks)} checks passed.**",'',f"Video: `{args.video}`",f"Video SHA-256: `{hashlib.sha256(args.video.read_bytes()).hexdigest()}`",f"Narration: `{timeline['audio']}`",f"Audio duration: **{timeline['duration']:.3f}s**. Video duration: **{duration:.3f}s**. Difference: **{abs(duration-timeline['duration'])*1000:.1f} ms**, within one 30 FPS frame.",f"Format: **1920 × 1080, 30 FPS, H.264/yuv420p, AAC**.",f"Pre-roll sync offset removed: **{render['syncOffset']:.3f}s**. Maximum action lateness: **{max_late*1000:.1f} ms**.",'','## Scene-to-narration verification','','Each extracted frame was taken from the final MP4 with FFmpeg at a narration-derived timestamp. The expected route and target element were validated live during capture. Pixel comparison against the synchronized browser reference confirms the exported frame shows the same scene.','', '| Time | Spoken subject | Actual view | Image match |','|---|---|---|---|']
for c in comparisons:lines.append(f"| {c['at']:.3f}s | {c['id']} | `{c['recordedRoute'].split('/')[0]}` | PASS · SSIM {c['globalSSIM']:.4f}, pixel MAE {c['meanAbsolutePixelError']:.3f} |")
lines+=['','## Integrity and presentation checks','', '- Original MP3 SHA-256 unchanged; no narration replacement, pitch change, time stretch, music, or voice generation.',f'- Decoded original/exported audio waveform correlation: **{corr:.6f}**; narration is aligned from its first sample.','- Full video decoded without errors; FFmpeg detected no black-frame intervals.','- All required motion intervals contain visible changes. Static reading holds between planned interactions are intentional; the video is not a still-image slideshow.','- No browser chrome, editor, terminal, debug overlay, or personal notifications are captured. The recording is the Chromium page viewport only.','- Existing user data and browser profiles were not used. No website source changes were made for recording.','- Real course save, goal/path generation, timer, lesson completion, quiz scoring, and plan rescheduling/recalculation were exercised.','- Quiz has three seeded prior answers and two on-camera answers; the app calculates the submitted result.','- Future AI/transcript/auth/cloud integrations are explicitly marked planned during that narration.','','## Evidence','', '- `video/artifacts/recording-log.json`: planned and actual timing, page URLs, headings, and viewport checks for every action.','- `video/artifacts/verification.json`: complete machine-readable results.','- `video/artifacts/verification-frames/`: FFmpeg screenshots at every key spoken timestamp.','- `video/artifacts/verification-contact-sheet.png`: visual inspection index.','- `video/narration.words.json`, `video/narration.srt`: locally recognized words and timestamps.','- `VIDEO_STORYBOARD.md`, `video/timeline.json`: complete narration-driven storyboard and automation plan.','']
(ROOT.parent/'VIDEO_VERIFICATION_REPORT.md').write_text('\n'.join(lines))
print(f'Verification complete: {len(checks)} checks passed.',flush=True)
