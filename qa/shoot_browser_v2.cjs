const {chromium}=require(process.env.QA_PLAYWRIGHT||'playwright');
const assert=require('assert/strict');
const {keys,port}=JSON.parse(require('fs').readFileSync(0,'utf8'));
const origin=`http://127.0.0.1:${port}`;
(async()=>{
 const browser=await chromium.launch({channel:'msedge',headless:true});
 const report={time:new Date().toISOString(),cases:[],issues:[]};
 try{
  for(const width of [1440,375]){
   const c={width};report.cases.push(c);
   const ctx=await browser.newContext({baseURL:origin,viewport:{width,height:width===375?812:900},isMobile:width===375,hasTouch:width===375});
   const p=await ctx.newPage();p.setDefaultTimeout(8000);
   p.on('pageerror',e=>report.issues.push(`${width}: uncaught ${e.message}`));
   p.on('response',r=>{if(r.status()>=500)report.issues.push(`${width}: ${r.status()} ${new URL(r.url()).pathname}`)});
   await ctx.route('**/*',r=>new URL(r.request().url()).origin===origin?r.continue():r.abort());
   const signIn=async role=>{await p.goto('/login/');await p.locator('[name=username]').fill('north.'+role);await p.locator('[name=password]').fill(keys[role]);await p.locator('main button').click();};
   const signOut=async()=>{await p.getByRole('button',{name:'Sign out'}).click();};
   try{
    // teacher: prepare the shoot from the approved class roster
    await signIn('teacher');
    await p.goto('/shoot/teacher/');
    await p.locator('a[href^="/shoot/teacher/"]').first().click();
    await p.locator('#id_confirmed_count').fill('3');
    await p.locator('#id_confirmed').check();
    await p.getByRole('button',{name:/Prepare synthetic rehearsal session/}).click();
    c.teacherPrepared=true;
    await signOut();

    // photographer: start the session and tap the rolls
    await signIn('photographer');
    await p.goto('/shoot/capture/');
    await p.locator('a[href^="/shoot/capture/"]').first().click();
    await p.getByRole('button',{name:/Start session/}).click();
    const tap=async(roll,label)=>{
      const row=p.locator('tbody tr').filter({has:p.locator('th',{hasText:new RegExp('^'+roll+'$')})});
      await row.getByRole('button',{name:new RegExp(label)}).click();
    };
    await tap(1,'In process');await tap(1,'Done');
    await tap(2,'Absent');
    await tap(4,'In process');await tap(4,'Done');
    await p.getByRole('button',{name:/End session/}).click();
    c.photographerTapped=true;
    const logText=await p.locator('main').innerText();
    assert(logText.includes('Session ended'),'tablet log did not show the ended session');
    await signOut();

    // studio: open the ended session and read the timing reference
    await signIn('studio');
    await p.goto('/shoot/studio/');
    await p.locator('a[href^="/shoot/studio/"]').first().click();
    const studioText=await p.locator('main').innerText();
    assert(studioText.includes('Tablet timing reference'),'studio desk missing the timing reference');
    assert(/Roll 4: \d+ to \d+ ms/.test(studioText),'studio desk missing the roll 4 window');
    c.studioSawWindows=true;
    const overflow=await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1);
    if(overflow)report.issues.push(`${width}: horizontal overflow`);
    c.overflow=overflow;
    await signOut();
    await p.goto('/shoot/studio/');
    assert.equal(new URL(p.url()).pathname,'/login/');
    c.logout=true;
   }catch(e){c.error=e.message.split('\n')[0];report.issues.push(`${width}: ${c.error}`);}
   finally{await ctx.close();}
  }
 }finally{await browser.close();}
 console.log(JSON.stringify(report,null,2));
 if(report.issues.length||report.cases.some(c=>!c.logout||!c.teacherPrepared||!c.photographerTapped||!c.studioSawWindows))process.exitCode=1;
})().catch(e=>{console.error(e.name,e.message.split('\n')[0]);process.exitCode=1});
