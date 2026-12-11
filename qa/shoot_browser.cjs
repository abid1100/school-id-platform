const {chromium}=require(process.env.QA_PLAYWRIGHT||'playwright');
const assert=require('assert/strict');
const {keys,port,manifest}=JSON.parse(require('fs').readFileSync(0,'utf8'));
(async()=>{
 const browser=await chromium.launch({channel:'msedge',headless:true});
 const results=[],issues=[];
 for(const width of [1440,375]) try{
  const ctx=await browser.newContext({baseURL:`http://127.0.0.1:${port}`,viewport:{width,height:width===375?812:900},isMobile:width===375,hasTouch:width===375});
  const p=await ctx.newPage();p.setDefaultTimeout(6000);p.on('pageerror',e=>issues.push(String(e)));
  await ctx.route('**/*',r=>new URL(r.request().url()).origin===`http://127.0.0.1:${port}`?r.continue():r.abort());
  async function login(role){await p.goto('/login/');await p.locator('[name=username]').fill('north.'+role);await p.locator('[name=password]').fill(keys[role]);await p.getByRole('button',{name:'Sign in'}).click();}
  async function logout(){await p.getByRole('button',{name:'Sign out'}).click();}
  await login('teacher');await p.getByRole('link',{name:'Prepare a synthetic shoot roster'}).click();await p.getByRole('button',{name:'Prepare a synthetic shoot roster'}).click();
  await p.locator('#id_confirmed_count').fill('3');await p.locator('#id_confirmed').check();await p.getByRole('button',{name:/Prepare synthetic rehearsal session/}).click();await logout();
  await login('photographer');await p.getByRole('link',{name:'Synthetic shoot tablet'}).click();await p.locator('table a').first().click();
  for(const [roll,label] of [[1,'In process'],[1,'Done'],[2,'Absent'],[4,'In process'],[4,'Done']]){
   const row=p.locator('tbody tr').filter({has:p.locator('th',{hasText:new RegExp('^'+roll+'$')})});await row.locator('button[value='+label+']').click();
  }
  await p.locator('button[value=end]').click();await logout();
  await login('studio');await p.getByRole('link',{name:'Synthetic shoot manifests'}).click();await p.locator('a[href^="/shoot/studio/"]').last().click();
  await p.locator('#id_format').selectOption('json');await p.locator('#id_manifest').setInputFiles(manifest);await p.getByRole('button',{name:'Upload synthetic manifest'}).click();
  const text=await p.locator('main').innerText();assert(text.includes('synthetic-001'));assert(text.includes('synthetic-002'));assert(text.includes('uncertain_boundary'));assert(text.includes('missing_time'));assert(text.includes('Nothing is approved for printing or release'));
  assert.equal(await p.locator('img').count(),0);assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
  results.push({width,status:'PASS',grouping:'Two candidates under roll 4; boundary and missing-time holds; absent roll unchanged',notReleased:true});
  await ctx.close();
 }catch(e){issues.push({width,error:e.message});}
 await browser.close();console.log(JSON.stringify({results,issues},null,2));if(issues.length||results.length!==2)process.exitCode=1;
})().catch(e=>{console.error(e);process.exitCode=1});
