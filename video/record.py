"""Narration-clock-driven Chromium recording. Uses an isolated browser context.

No source files or existing browser data are modified. Timings are read only
from the speech-aligned timeline generated before capture.
"""
import argparse, asyncio, json, os, time, shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parent
os.environ.setdefault('PLAYWRIGHT_BROWSERS_PATH',str(ROOT/'.browsers'))
from playwright.async_api import async_playwright

class Recorder:
    def __init__(self,page,base,dry_run=False):
        self.page=page;self.base=base;self.ids={};self.log=[];self.errors=[];self.start=0;self.dry_run=dry_run
    def resolve(self,text):
        for k,v in self.ids.items(): text=text.replace('{'+k+'}',v)
        return text
    async def prepare(self):
        p=self.page
        await p.goto(self.base+'/#/dashboard',wait_until='networkidle')
        await p.evaluate("""async()=>{
          const {createSeed,banks}=await import('/src/data.js');const D=await import('/src/domain.js');const seed=createSeed(),c=seed.courses[0];
          const qs=D.selectQuestions(banks.javascript,c,seed.attempts,{topic:'DOM'});
          const answers={};qs.forEach((q,i)=>{if(i>=2)answers[q.id]=i===2?q.answer:(q.answer+1)%q.options.length;});
          seed.quizDraft={id:'video-dom-practice',quizId:c.id+'-DOM',courseId:c.id,title:'DOM · Focused practice',questions:qs,answers,difficulty:1};
          seed.plan.filter(t=>t.courseId===seed.courses[1].id&&t.status==='planned').slice(0,2).forEach(t=>{t.date=D.addDays(D.dateKey(),-1);t.status='missed';});
          localStorage.setItem('learnpath:atlas:v3',JSON.stringify(seed));
        }""")
        await p.reload(wait_until='networkidle')
        await p.evaluate('document.fonts.ready')
        state=await p.evaluate("JSON.parse(localStorage.getItem('learnpath:atlas:v3'))")
        c=state['courses'][0]
        self.ids={'course':c['id'],'lesson':c['modules'][1]['lessons'][2]['id'],'python':state['courses'][2]['id'],'design':state['courses'][1]['id']}
        await p.evaluate("""()=>{
          const cursor=document.createElement('div');cursor.id='video-presenter-cursor';cursor.style='position:fixed;left:0;top:0;width:20px;height:27px;z-index:2147483646;pointer-events:none;filter:drop-shadow(1px 2px 2px #0004);transform:translate(1880px,1040px)';
          cursor.innerHTML='<svg xmlns="http://www.w3.org/2000/svg" width="20" height="27" viewBox="0 0 20 27"><path d="M2 1v22l5-6 4 8 4-2-4-8h7Z" fill="#fffefa" stroke="#24352c" stroke-width="1.5" stroke-linejoin="round"/></svg>';document.body.append(cursor);
          addEventListener('mousemove',e=>{cursor.style.transform=`translate(${e.clientX}px,${e.clientY}px)`;});
        }""")
        await p.mouse.move(1880,1040)
        # A magenta pre-roll is used to locate video t=0 to the capture-frame.
        # It is entirely removed before the intro, and never appears in export.
        await p.evaluate("""()=>{const x=document.createElement('div');x.id='video-sync-marker';x.style='position:fixed;inset:0;background:#ff00ff;z-index:2147483647';document.body.append(x)}""")
        await asyncio.sleep(.7 if not self.dry_run else .05)
    async def begin(self):
        await self.page.evaluate("""()=>new Promise(resolve=>requestAnimationFrame(()=>{document.querySelector('#video-sync-marker').remove();window.__videoMasterEpoch=Date.now();resolve(window.__videoMasterEpoch)}))""")
        self.start=time.monotonic()
    async def wait_at(self,at):
        if not self.dry_run: await asyncio.sleep(max(0,self.start+at-time.monotonic()))
    async def smooth_to(self,selector,offset=140,duration=750):
        await self.page.locator(selector).first.wait_for(state='visible')
        await self.page.evaluate("""({selector,offset,duration})=>new Promise(resolve=>{
          const el=document.querySelector(selector),from=scrollY,to=Math.max(0,Math.min(document.documentElement.scrollHeight-innerHeight,el.getBoundingClientRect().top+scrollY-offset)),start=performance.now();
          function step(now){const t=Math.min(1,(now-start)/duration),k=t<.5?4*t*t*t:1-Math.pow(-2*t+2,3)/2;scrollTo({top:from+(to-from)*k,behavior:'instant'});if(t<1)requestAnimationFrame(step);else resolve();}requestAnimationFrame(step);
        })""",{'selector':selector,'offset':offset,'duration':duration if not self.dry_run else 30})
    async def point(self,selector):
        el=self.page.locator(selector).first
        box=await el.bounding_box()
        if box:
            x=max(5,min(1915,box['x']+box['width']*.65));y=max(5,min(1075,box['y']+box['height']*.5))
            await self.page.mouse.move(x,y,steps=16 if not self.dry_run else 1)
    async def run(self,event):
        p=self.page;kind=event['action'];a={k:self.resolve(v) if isinstance(v,str) else v for k,v in event.items()}
        await self.wait_at(event['at']);actual=time.monotonic()-self.start
        entry={'planned':event['at'],'actual':actual,'action':kind,'label':event['label']}
        previous_url=p.url
        try:
            if kind=='navigate':
                await p.evaluate('(path)=>{location.hash="/"+path}',a['path'])
                await p.wait_for_function('(path)=>location.hash==="#/"+path',arg=a['path'])
                await p.evaluate('()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))')
                await p.locator(a.get('ready','h1')).first.wait_for(state='visible')
                await p.wait_for_function("!document.querySelector('.page-heading') || getComputedStyle(document.querySelector('.page-heading')).opacity==='1'")
                await p.evaluate('document.fonts.ready')
                await p.evaluate("scrollTo({top:0,behavior:'instant'})")
            elif kind=='scroll':await self.smooth_to(a['selector'],event.get('offset',140),event.get('duration',750))
            elif kind=='point':await self.point(a['selector'])
            elif kind=='fill':
                el=p.locator(a['selector']).first;await el.click()
                if event.get('type',False): await el.fill('');await el.press_sequentially(a['value'],delay=event.get('delay',25) if not self.dry_run else 0)
                else:await el.fill(a['value'])
            elif kind=='select':await p.locator(a['selector']).first.select_option(a['value'])
            elif kind=='click':await p.locator(a['selector']).first.click(timeout=5000)
            elif kind=='click_text':await p.get_by_role(event.get('role','button'),name=a['text'],exact=event.get('exact',True)).first.click(timeout=5000)
            elif kind=='quiz_answer':
                card=p.locator('.question-card').nth(event['question'])
                await card.locator('.answer-option').nth(event['option']).click(timeout=5000)
            elif kind=='quiz_compact_answers':
                # Each answer has its own narration-derived sub-timestamp.
                for answer in event['answers']:
                    await self.wait_at(answer['at'])
                    await p.locator('.question-card').nth(answer['question']).locator('.answer-option').nth(answer['option']).click(timeout=5000)
                    self.log.append({'planned':answer['at'],'actual':time.monotonic()-self.start,'action':'quiz_answer','label':f"Question {answer['question']+1} answered"})
            elif kind=='dismiss_confirm':
                if await p.locator('dialog[open]').count():await p.get_by_role('button',name=a.get('text','Recalculate plan'),exact=True).last.click()
            elif kind=='snapshot':
                current=p.url.split('#/')[-1].split('?')[0]
                if not current.startswith(a['expectedRoute']):raise RuntimeError(f"Wrong page at narration checkpoint: {current}, expected {a['expectedRoute']}")
                visible=await p.locator(a['selector']).first.evaluate('(el)=>{const r=el.getBoundingClientRect();return r.bottom>0&&r.top<innerHeight&&r.right>0&&r.left<innerWidth}')
                if not visible:raise RuntimeError(f"Narrated content is outside viewport: {a['selector']}")
                await p.screenshot(path=str(ROOT/'artifacts'/a['file']))
            elif kind=='pause_timer':
                await p.locator('.persistent-timer [data-action="timer-pause"]').click()
            elif kind=='roadmap_label':
                await p.evaluate("""()=>{const box=document.createElement('aside');box.id='video-roadmap-label';box.style='position:fixed;right:40px;bottom:30px;z-index:100;background:#24352c;color:#fffefa;border:1px solid #b8ce99;padding:14px 22px;border-radius:9px;font:500 14px DM Sans,sans-serif;box-shadow:0 8px 30px #18281b20';box.textContent='Future roadmap · Backend, live AI & transcript integration are planned';document.body.append(box)}""")
            elif kind=='clear_label':await p.evaluate("document.querySelector('#video-roadmap-label')?.remove()")
            elif kind=='hold':pass
            else:raise ValueError('Unknown action '+kind)
            await p.wait_for_timeout(20)
            if kind in ['click','click_text','dismiss_confirm'] and p.url!=previous_url:
                await p.evaluate('()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))')
                await p.evaluate("scrollTo({top:0,behavior:'instant'})")
            entry.update({'finished':time.monotonic()-self.start,'url':p.url,'heading':await p.locator('h1').inner_text(),'scrollY':await p.evaluate('scrollY'),'overflow':await p.evaluate('document.documentElement.scrollWidth>innerWidth')})
            if entry['overflow']:raise RuntimeError('Unexpected horizontal overflow')
            if not self.dry_run and actual-event['at']>.5:raise RuntimeError(f"Timeline action started {actual-event['at']:.3f}s late")
            print(f"[{entry['actual']:7.3f}s / planned {event['at']:7.3f}s] {event['label']}",flush=True)
        except Exception as error:
            entry['error']=str(error);self.errors.append(str(error));await p.screenshot(path=str(ROOT/'artifacts'/'recording-error.png'));raise
        finally:self.log.append(entry)

async def main(args):
    timeline=json.loads((ROOT/'timeline.json').read_text())
    (ROOT/'artifacts').mkdir(exist_ok=True)
    async with async_playwright() as pw:
        chrome=args.chrome or '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
        browser=await pw.chromium.launch(headless=True,executable_path=chrome if Path(chrome).exists() else None,args=['--disable-notifications','--hide-scrollbars','--force-color-profile=srgb','--disable-background-timer-throttling','--disable-renderer-backgrounding','--autoplay-policy=no-user-gesture-required'])
        options={'viewport':{'width':1920,'height':1080},'device_scale_factor':1,'locale':'en-US','timezone_id':'Asia/Kolkata','color_scheme':'light'}
        if not args.dry_run:options.update({'record_video_dir':str(ROOT/'artifacts'/'raw'),'record_video_size':{'width':1920,'height':1080}})
        context=await browser.new_context(**options)
        p=await context.new_page();p.set_default_timeout(6000)
        recorder=Recorder(p,args.url,args.dry_run)
        p.on('pageerror',lambda error:recorder.errors.append(str(error)))
        console=[];p.on('console',lambda m:console.append(m.text) if m.type=='error' else None)
        video=p.video
        try:
            await recorder.prepare();await recorder.begin()
            for event in timeline['actions']:await recorder.run(event)
            await recorder.wait_at(timeline['duration']+1.0)
            state=await p.evaluate("JSON.parse(localStorage.getItem('learnpath:atlas:v3'))")
            (ROOT/'artifacts'/'demo-final-state.json').write_text(json.dumps(state,indent=2))
        finally:
            result={'duration':timeline['duration'],'dry_run':args.dry_run,'actions':recorder.log,'pageErrors':recorder.errors,'consoleErrors':console,'browser':'Google Chrome / Playwright isolated context','viewport':options['viewport']}
            (ROOT/'artifacts'/('dry-run-log.json' if args.dry_run else 'recording-log.json')).write_text(json.dumps(result,indent=2))
            await context.close()
            if video and not args.dry_run:
                raw=await video.path();shutil.copy2(raw,ROOT/'artifacts'/'walkthrough.webm');print(f'Raw recording: {raw}',flush=True)
            await browser.close()
        if recorder.errors or console:raise RuntimeError('Browser errors were recorded; inspect log before processing.')

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--url',default='http://localhost:5174');parser.add_argument('--chrome');parser.add_argument('--dry-run',action='store_true');args=parser.parse_args();asyncio.run(main(args))
