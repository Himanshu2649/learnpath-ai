"""Render only the new animated title asset; never opens or records the website."""
import asyncio,json,math,subprocess
from pathlib import Path
from playwright.async_api import async_playwright
ROOT=Path(__file__).resolve().parent
async def main():
 meta=json.loads((ROOT/'source-metadata.json').read_text())
 duration=float(meta['probe']['format']['duration'])
 hold_frames=math.ceil(duration*30);frames=hold_frames+18
 meta.update(introDuration=duration,prefixFrames=frames,prefixDuration=frames/30,dissolveStart=hold_frames/30,dissolveDuration=17/30,originalOffset=frames/30)
 (ROOT/'composition-metadata.json').write_text(json.dumps(meta,indent=2))
 artifacts=ROOT/'artifacts';artifacts.mkdir(exist_ok=True)
 async with async_playwright() as pw:
  browser=await pw.chromium.launch(headless=True,executable_path='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',args=['--hide-scrollbars','--disable-notifications','--force-color-profile=srgb'])
  page=await browser.new_page(viewport={'width':1920,'height':1080},device_scale_factor=1)
  await page.goto((ROOT/'title-card.html').as_uri(),wait_until='networkidle')
  await page.evaluate('document.fonts.ready')
  await page.evaluate('renderIntro(5500)');await page.screenshot(path=str(artifacts/'title-preview.png'))
  print(f'Title preview ready. Rendering {frames} frames for {frames/30:.6f}s.',flush=True)
  with (artifacts/'title-render.log').open('w') as log:
   encoder=subprocess.Popen(['ffmpeg','-nostdin','-v','warning','-y','-f','image2pipe','-framerate','30','-c:v','png','-i','pipe:0','-an','-c:v','libx264','-preset','medium','-crf','17','-threads','6','-profile:v','high','-level:v','4.0','-pix_fmt','yuv420p','-video_track_timescale','15360',str(artifacts/'title-animation.mp4')],stdin=subprocess.PIPE,stderr=log)
   try:
    for i in range(frames):
     await page.evaluate('(t)=>renderIntro(t)',i/30*1000)
     png=await page.screenshot(type='png')
     encoder.stdin.write(png)
     if i%60==0:print(f'Title frame {i}/{frames}',flush=True)
   finally:encoder.stdin.close()
   if encoder.wait()!=0:raise RuntimeError('Title encoding failed; see title-render.log')
  await browser.close()
 print('Animated opening rendered.',flush=True)
asyncio.run(main())
