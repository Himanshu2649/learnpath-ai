"""Local-only narration analysis; never uploads the voice recording."""
import argparse, hashlib, json, os, subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parent
os.environ.setdefault('HF_HOME',str(ROOT/'.cache'))
os.environ.setdefault('HF_HUB_DISABLE_XET','1')
import numpy as np
from faster_whisper import WhisperModel
parser=argparse.ArgumentParser()
parser.add_argument('--audio',type=Path,default=Path.home()/'Downloads/LearnPath-AI-Voiceover.mp3')
parser.add_argument('--model',default='base.en')
args=parser.parse_args()
probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_format','-show_streams','-of','json',str(args.audio)]))
print(f"Audio duration: {probe['format']['duration']} seconds",flush=True)
cached=list((ROOT/'.models').glob(f'models--Systran--faster-whisper-{args.model}/snapshots/*'))
model=WhisperModel(str(cached[0]) if cached else args.model,device='cpu',compute_type='int8',cpu_threads=6,download_root=str(ROOT/'.models'))
pcm=subprocess.check_output(['ffmpeg','-v','error','-i',str(args.audio),'-f','f32le','-ac','1','-ar','16000','pipe:1'])
audio=np.frombuffer(pcm,dtype=np.float32)
segments,info=model.transcribe(audio,language='en',beam_size=5,word_timestamps=True,vad_filter=True,initial_prompt='LearnPath AI. Personalized learning paths. Lesson workspace. Progress dashboard. Quizzes. Study planner. localStorage. HTML, CSS, JavaScript, Bootstrap, Vite.')
result={'audio':str(args.audio),'sha256':hashlib.sha256(args.audio.read_bytes()).hexdigest(),'duration':float(probe['format']['duration']),'language':info.language,'model':args.model,'method':'faster-whisper local CPU int8, beam 5, word timestamps','segments':[]}
for s in segments:
 row={'start':s.start,'end':s.end,'text':s.text.strip(),'words':[{'start':w.start,'end':w.end,'word':w.word,'probability':w.probability} for w in s.words]}
 result['segments'].append(row)
 print(f"[{s.start:7.2f} – {s.end:7.2f}] {s.text}",flush=True)
(ROOT/'narration.words.json').write_text(json.dumps(result,indent=2))
(ROOT/'narration.txt').write_text('\n'.join(f"[{s['start']:.2f} – {s['end']:.2f}] {s['text']}" for s in result['segments'])+'\n')
def stamp(t):
 ms=round(t*1000);h,ms=divmod(ms,3600000);m,ms=divmod(ms,60000);s,ms=divmod(ms,1000)
 return f'{h:02}:{m:02}:{s:02},{ms:03}'
(ROOT/'narration.srt').write_text('\n\n'.join(f"{i+1}\n{stamp(s['start'])} --> {stamp(s['end'])}\n{s['text']}" for i,s in enumerate(result['segments']))+'\n')
(ROOT/'audio-probe.json').write_text(json.dumps(probe,indent=2))
print('Saved word timestamps, transcript, subtitle timing, and probe metadata.',flush=True)
