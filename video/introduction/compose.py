"""FFmpeg composition: new prefix only, then original video/audio stream-copy."""
import json,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parent
meta=json.loads((ROOT/'composition-metadata.json').read_text());out=ROOT/'artifacts'
def run(cmd,log):
 with (out/log).open('w') as f:subprocess.run(cmd,check=True,stderr=f)
# The entire spoken intro plays over the title. Only afterward does the picture
# dissolve to a still of the existing first frame. Original narration starts later.
filter_graph=(f"[0:v]settb=AVTB,setpts=PTS-STARTPTS,format=yuv420p[v0];"
 f"[1:v]settb=AVTB,setpts=PTS-STARTPTS,format=yuv420p[v1];"
 f"[v0][v1]xfade=transition=fade:duration={meta['dissolveDuration']:.9f}:offset={meta['dissolveStart']:.9f},fps=30,format=yuv420p[v];"
 f"[2:a]apad=whole_dur={meta['prefixDuration']:.9f},atrim=duration={meta['prefixDuration']:.9f},asetpts=PTS-STARTPTS[a]")
run(['ffmpeg','-nostdin','-hide_banner','-y','-i',str(out/'title-animation.mp4'),'-loop','1','-framerate','30','-i',str(out/'dashboard-first.png'),'-i',meta['introAudio'],'-filter_complex',filter_graph,'-map','[v]','-map','[a]','-t',f"{meta['prefixDuration']:.9f}",'-frames:v',str(meta['prefixFrames']),'-c:v','libx264','-preset','medium','-crf','17','-threads','6','-profile:v','high','-level:v','4.0','-pix_fmt','yuv420p','-video_track_timescale','15360','-c:a','aac','-b:a','192k','-ar','44100','-ac','1',str(out/'opening-with-audio.mp4')],'prefix-compose.log')
concat=out/'concat.ffconcat'
# Explicit frame-aligned duration gives both original streams exactly the same offset.
concat.write_text('ffconcat version 1.0\n'+f"file '{(out/'opening-with-audio.mp4').as_posix()}'\nduration {meta['prefixDuration']:.9f}\n"+f"file '{meta['originalVideo']}'\n")
run(['ffmpeg','-nostdin','-hide_banner','-y','-f','concat','-safe','0','-i',str(concat),'-map','0:v:0','-map','0:a:0','-c','copy','-movflags','+faststart','-metadata','title','LearnPath AI — Presented by Himanshu Rai & Muskan Yadav','-metadata','comment','New animated introduction; original LearnPath AI submission appended using stream copy.',str(out/'LearnPath-AI-Final-With-Introduction.mp4')],'final-compose.log')
print(json.dumps({'output':str(out/'LearnPath-AI-Final-With-Introduction.mp4'),'introSeconds':meta['introDuration'],'originalOffsetSeconds':meta['prefixDuration'],'originalStreams':'copied without encoding'},indent=2))
