"""Find the sync-marker boundary and prepare exact FFmpeg render parameters."""
import argparse,json,subprocess
from pathlib import Path
import av
import numpy as np
ROOT=Path(__file__).resolve().parent
p=argparse.ArgumentParser();p.add_argument('--raw',type=Path,default=ROOT/'artifacts/walkthrough.webm');args=p.parse_args()
timeline=json.loads((ROOT/'timeline.json').read_text())
last_marker=None;first_content=None;marker_frames=0
with av.open(str(args.raw)) as container:
 for frame in container.decode(video=0):
  t=float(frame.pts*frame.time_base)
  if t>15:break
  rgb=frame.to_ndarray(format='rgb24')
  pixels=rgb[8:40,8:40].mean(axis=(0,1))
  magenta=pixels[0]>220 and pixels[1]<35 and pixels[2]>220
  if magenta:last_marker=t;marker_frames+=1
  elif last_marker is not None:first_content=t;break
if first_content is None or marker_frames<4:raise RuntimeError('Could not identify the pre-roll sync marker. Refusing to guess a trim offset.')
probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(args.raw)]))
raw_duration=float(probe['format']['duration'])
if raw_duration-first_content<timeline['duration']-.04:raise RuntimeError('Recording is shorter than the narration after synchronization.')
result={'source':str(args.raw),'audio':timeline['audio'],'audioSha256':timeline['audioSha256'],'targetDuration':timeline['duration'],'syncOffset':first_content,'lastMarkerFrame':last_marker,'markerFrames':marker_frames,'rawDuration':raw_duration,'rawFrameRate':probe['streams'][0].get('avg_frame_rate'),'frameAlignmentTolerance':.04}
(ROOT/'artifacts/render-metadata.json').write_text(json.dumps(result,indent=2))
print(json.dumps(result,indent=2))
