async (page) => {
  const context=await page.context().browser().newContext({viewport:{width:390,height:844}});
  const p=await context.newPage();p.setDefaultTimeout(7000);const checks=[],errors=[];p.on('pageerror',e=>errors.push(e.message));
  const check=(x,label)=>{if(!x)throw new Error(label);checks.push(label);};
  const nav=async path=>{await p.goto(`http://localhost:5173/#/${path}`);await p.locator('h1').waitFor();};
  const stored=()=>p.evaluate(()=>JSON.parse(localStorage.getItem('learnpath:atlas:v3')));
  try{
    await nav('dashboard');let s=await stored();const c=s.courses[0],id=c.id;
    await nav(`path/${id}`);
    const row=p.locator('.lesson-row').nth(1),rowId=await row.getAttribute('data-lesson');
    await row.getByRole('button',{name:/Move .* up/}).click();
    await p.getByRole('heading',{name:'A prerequisite comes later.'}).waitFor();
    await p.getByRole('button',{name:'Cancel',exact:true}).click();
    check(await p.locator('.lesson-row').nth(1).getAttribute('data-lesson')===rowId,'Prerequisite reorder can be undone');
    await p.locator('.lesson-row').nth(1).getByRole('button',{name:/Move .* up/}).click();
    await p.getByRole('button',{name:'Keep order & remove links'}).click();
    check(await p.locator('.lesson-row').first().getAttribute('data-lesson')===rowId,'Prerequisite reorder can be kept with broken link removed');
    await p.locator('.lesson-row').first().locator('summary').click();
    await p.locator('.lesson-row').first().getByRole('button',{name:'Skip — I know this'}).click();
    check(await p.locator('.lesson-row').first().getByText('Skipped',{exact:true}).count()===1,'Known-content skip works');
    await p.locator('.lesson-row').first().locator('summary').click();
    await p.locator('.lesson-row').first().getByRole('button',{name:'Restore lesson'}).click();
    check(await p.locator('.lesson-row').first().getByText('Skipped',{exact:true}).count()===0,'Known-content skip is reversible');
    await p.getByRole('button',{name:'Add module',exact:true}).click();
    await p.getByLabel('Module title').fill('A hands-on experiment');
    await p.getByRole('button',{name:'Save module',exact:true}).click();
    await p.locator('.module-card').last().getByRole('button',{name:'Add lesson',exact:true}).click();
    await p.getByLabel('Lesson title').fill('A lesson without a transcript');
    await p.getByRole('button',{name:'Save lesson',exact:true}).click();
    await p.getByRole('link',{name:'A lesson without a transcript',exact:true}).click();
    await p.getByRole('heading',{name:'No transcript available.'}).waitFor();
    check(await p.getByRole('heading',{name:'No transcript available.'}).count()===1,'Manual lesson shows no-transcript state');
    const manualId=p.url().split('/').at(-1),beforeFallback=(await stored()).courses.find(c=>c.id===id).modules.flatMap(m=>m.lessons).find(l=>l.id===manualId).minutes;
    await p.getByRole('button',{name:'Generate sample from title & description'}).click();
    check(await p.getByText('Sample · lower confidence',{exact:true}).count()===1,'No-transcript fallback is clearly labelled');
    check((await stored()).courses.find(c=>c.id===id).modules.flatMap(m=>m.lessons).find(l=>l.id===manualId).minutes===beforeFallback+5,'Practice tasks update lesson estimate and planner');
    await nav(`import/${id}`);
    await p.getByLabel('Video or playlist URL').fill('https://malicious.example/playlist');
    await p.getByRole('button',{name:'Preview sample playlist'}).click();
    check(await p.locator('[aria-invalid=true]').count()===1,'Resource import rejects unsupported hosts');
    await p.getByLabel('Video or playlist URL').fill('https://www.youtube.com/playlist?list=sample');
    await p.getByRole('button',{name:'Preview sample playlist'}).click();
    check(await p.getByText('Sample · not fetched from URL',{exact:true}).count()===1,'Sample playlist preview is honest about its source');
    await nav(`quizzes?course=${id}`);
    await p.getByRole('button',{name:'Start practice',exact:true}).click();
    const before=(await stored()).attempts.length;
    for(const width of [320,390,768,1440]){await p.setViewportSize({width,height:900});check(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),`No overflow on active quiz at ${width}px`);}
    await p.getByRole('button',{name:'Submit practice',exact:true}).click();
    await p.getByRole('button',{name:'Cancel',exact:true}).click();
    check(await p.locator('.question-card.unanswered').count()===10,'Unanswered questions are flagged before submit');
    await p.getByRole('button',{name:'Submit practice',exact:true}).click();
    await p.getByRole('button',{name:'Submit anyway',exact:true}).click();
    check((await p.locator('.result-score').innerText()).includes('0%'),'Confirmed unanswered quiz scores zero');
    await p.reload();await p.locator('.result-score').waitFor();
    check((await stored()).attempts.length===before+1,'Quiz results cannot double-submit on reload');
    for(const width of [320,390,768,1440]){
      await p.setViewportSize({width,height:900});
      for(const path of [`goal/${id}`,`import/${id}`,p.url().split('#/')[1]]){
        await nav(path);check(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),`No overflow on ${path.split('/')[0]} at ${width}px`);
      }
    }
    await p.setViewportSize({width:390,height:844});
    await nav('planner');
    for(const day of ['Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday'])await p.getByLabel(`${day} available minutes`).fill('0');
    await p.getByRole('button',{name:'Save & recalculate'}).click();
    check((await p.locator('.form-error').innerText()).includes('at least one weekday'),'Planner rejects a zero-availability week');
    await p.getByLabel('Monday available minutes').fill('5');
    const today=await p.getByLabel('Start date').inputValue();
    await p.getByLabel('Target deadline').fill(today);
    await p.getByRole('button',{name:'Save & recalculate'}).click();
    check(await p.locator('.plan-health.risk').count()===1,'Infeasible plan shows an At risk warning');
    check(await p.getByRole('button',{name:'Increase daily time'}).count()===1&&await p.getByRole('button',{name:'Extend deadline'}).count()===1&&await p.getByRole('link',{name:'Skip known content'}).count()===1,'At risk plan offers all three remedies');
    s=await stored();const incomplete=s.plan.find(t=>t.status==='planned');
    if(incomplete){incomplete.date='2026-01-01';await p.evaluate(value=>localStorage.setItem('learnpath:atlas:v3',JSON.stringify(value)),s);await p.reload();await p.locator('h1').waitFor();await p.getByRole('button',{name:'Reschedule missed tasks'}).click();check(!(await stored()).plan.some(t=>t.status==='missed'),'Missed tasks are rescheduled without duplication');}
    await nav(`lesson/${id}/${c.modules[1].lessons[2].id}`);
    await p.getByRole('button',{name:'Start focus',exact:true}).click();
    s=await stored();s.timer.startedAt=Date.now()-65000;await p.evaluate(value=>localStorage.setItem('learnpath:atlas:v3',JSON.stringify(value)),s);
    p.on('dialog',d=>d.accept());await p.reload();await p.locator('.timer-display').waitFor();
    await p.getByRole('button',{name:'Stop and save study session',exact:true}).click();
    check((await stored()).sessions.some(s=>s.source==='timer'&&s.minutes>=1),'A timer session over one minute is logged');
    await p.emulateMedia({reducedMotion:'reduce'});await nav('dashboard');
    check(await p.locator('.course-card').first().evaluate(el=>getComputedStyle(el).transitionDuration==='0s'),'Reduced motion disables transitions');
    await p.evaluate(()=>localStorage.setItem('learnpath:atlas:v3','invalid JSON'));await p.reload();await p.locator('h1').waitFor();
    check(await p.locator('.storage-error').count()===1,'Corrupt storage displays a recovery state');
    check(await p.evaluate(()=>localStorage.getItem('learnpath:atlas:v3'))==='invalid JSON','Corrupt storage is preserved for recovery');
    await p.getByRole('button',{name:'Reset demo data',exact:true}).click();await p.getByRole('button',{name:'Reset demo data',exact:true}).last().click();
    check((await stored()).courses.length===3,'Demo reset restores valid sample data');
    check(errors.length===0,`No page errors: ${errors.join(';')}`);
    return {checks,errors};
  }finally{await context.close();}
}
