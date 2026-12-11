const fs = require('fs'), path = require('path');
const {chromium} = require(process.env.QA_PLAYWRIGHT || 'playwright');
const {keys,roles,port} = JSON.parse(fs.readFileSync(0,'utf8'));
const origin = `http://127.0.0.1:${port}`;
(async()=>{
 const browser = await chromium.launch({channel:'msedge',headless:true});
 try {
 const assert=require('assert/strict'),workflow=require('./workflows.cjs');
 const report={time:new Date().toISOString(),edge:browser.version(),cases:[],issues:[]};
 for(const width of [1440,375])for(const role of roles){const c={role,width};report.cases.push(c);const ctx=await browser.newContext({baseURL:origin,viewport:{width,height:width===375?812:900},isMobile:width===375,hasTouch:width===375});const p=await ctx.newPage();p.setDefaultTimeout(3500);const pathname=()=>new URL(p.url()).pathname;
 await ctx.route('**/*',r=>new URL(r.request().url()).origin===origin?r.continue():r.abort());
 p.on('pageerror',()=>report.issues.push(`${role}/${width}: uncaught JS error`));p.on('response',r=>{if(r.status()>=400)report.issues.push(`${role}/${width}: ${r.status()} ${new URL(r.url()).pathname}`)});
 try{const desk=(['vp','teacher','parent'].includes(role)?'/school/':'/work/')+role+'/';await p.goto(desk);assert.equal(pathname(),'/login/');c.authGate=true;await p.locator('[name=username]').fill('north.'+role);await p.locator('[name=password]').fill(keys[role]);await p.locator('main button').click();assert.equal(pathname(),desk);c.login=true; const sizes=await p.evaluate(()=>[innerWidth,document.documentElement.scrollWidth,document.documentElement.clientWidth]);c.layout=sizes;if(Math.max(...sizes)>width+1)report.issues.push(`${role}/${width}: horizontal overflow ${sizes}`);
 try{c.action=await workflow(p,role,width)}catch(e){c.actionError=e.message.split('\n')[0];}
 await p.goto(desk);for(const a of await p.locator('nav a').all()){const url=await a.getAttribute('href');if(!url.startsWith('/orders/'))continue;await a.click();c.ordersStatus=await p.locator('h1').first().innerText();c.ordersWidth=await p.evaluate(()=>document.documentElement.scrollWidth);if(c.ordersWidth>width+1){report.issues.push(`${url}: document ${c.ordersWidth}px at ${width}px`);await p.screenshot({path:path.join(__dirname,`overflow-${role}-${width}.png`)});}const article=p.locator('article').filter({hasText:'Demo Student A'});if(role==='parent'&&width===1440){await p.getByRole('button',{name:'Open ID order for Demo Student A'}).click();await p.reload();assert.match(await article.innerText(),/Awaiting demo receipt/);report.order=(await article.innerText()).match(/Order #(\d+)/)[1];c.orderAction='Opened order and confirmed pending receipt'}if(width===375){if(role==='vp'){await article.getByRole('button',{name:/Issue synthetic cash receipt/}).click();await p.reload();report.receipt=(await article.innerText()).match(/Receipt ([^\s·]+)/)[1];c.orderAction='Issued synthetic cash receipt'}if(role==='parent'){assert((await article.innerText()).includes('Receipt '+report.receipt));c.orderAction='Confirmed receipt in family history'}if(role==='finance'){const cells=await p.locator('tbody tr').filter({hasText:'#'+report.order}).locator('td').allTextContents();assert.equal(cells[0],report.receipt);assert.equal(cells[3],'INR 45');c.orderAction='Matched receipt, order and amount in finance ledger'}}await p.goto(desk)}
 await p.getByRole('button',{name:'Sign out'}).click();assert.equal(pathname(),'/login/');await p.goto(desk);assert.equal(pathname(),'/login/');c.logout=true;
 }catch(e){c.error=e.message.split('\n')[0]}finally{await ctx.close()}}
 const text=JSON.stringify(report,null,2);fs.writeFileSync(path.join(__dirname,'evidence.json'),text+'\n');console.log(text);if(report.issues.length||report.cases.some(c=>!c.logout||!c.action))process.exitCode=1;
 }finally{await browser.close()}
})().catch(e=>{console.error(e.name,e.message.split('\n')[0]);process.exitCode=1});
