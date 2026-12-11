const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {tenants, port, cookie, out} = JSON.parse(fs.readFileSync(0, 'utf8'));
const origin = `http://127.0.0.1:${port}`;
const profile = 'Synthetic kit A', note = 'One synthetic family; retry reconciled';
const report = {utc: new Date().toISOString(), assertions: [], layouts: [], issues: [], screenshots: [], offOriginRequestsBlocked: 0};
let step = 'launch';
const pass = label => report.assertions.push(label);
const evidencePath = who => `/work/pilot/${tenants[who].school}/`;
async function pageFor(browser, who, phone = false) {
  const ctx = await browser.newContext({baseURL: origin, viewport: {width: phone ? 375 : 1440, height: phone ? 812 : 900},
    isMobile: phone, hasTouch: phone, serviceWorkers: 'block'});
  await ctx.route('**/*', route => {
    if (new URL(route.request().url()).origin === origin) return route.continue();
    report.offOriginRequestsBlocked++; return route.abort();
  });
  await ctx.addCookies([{name: cookie, value: tenants[who].session, url: origin, httpOnly: true, sameSite: 'Lax'}]);
  const p = await ctx.newPage(); p.setDefaultTimeout(7000);
  p.on('pageerror', e => report.issues.push(`uncaught browser error: ${e.name}`));
  p.on('response', r => { if (r.status() >= 500) report.issues.push(`HTTP ${r.status()} ${new URL(r.url()).pathname}`); });
  return p;
}
async function nav(p, who, deskScreenshot) {
  assert.equal((await p.goto('/work/ops/')).status(), 200);
  await p.getByRole('heading', {name: 'Platform operations', exact: true}).waitFor();
  if (deskScreenshot) await layout(p, 'ops-desk', 375, true);
  await p.getByRole('link', {name: 'Pilot rehearsal checklist'}).click();
  assert.equal(new URL(p.url()).pathname, evidencePath(who));
  await p.getByRole('heading', {name: 'Pilot rehearsal checklist'}).waitFor();
  assert((await p.locator('main').innerText()).includes(`Synthetic School ${who}`));
}
async function layout(p, state, width, snap = false) {
  const d = await p.evaluate(() => ({viewport: innerWidth, document: document.documentElement.scrollWidth, body: document.body.scrollWidth}));
  report.layouts.push({state, ...d});
  if (snap) { const filename = `${width}-${state}.png`; await p.screenshot({path: path.join(out, filename), fullPage: true}); report.screenshots.push(filename); }
  if (d.viewport !== width || Math.max(d.document, d.body) > width) report.issues.push(`${state}: horizontal overflow or wrong viewport ${JSON.stringify(d)} (target ${width})`);
}
async function blockers(p) {
  await p.getByLabel('Check equipment profile').fill(profile);
  await p.getByRole('button', {name: 'Show missing evidence'}).click();
  assert.equal(new URL(p.url()).searchParams.get('equipment'), profile);
  await p.getByRole('heading', {name: `Rehearsal result: ${profile}`}).waitFor();
  assert((await p.locator('main').innerText()).includes('This is not a release authorization.'));
  return p.locator('main li').allTextContents();
}
async function run() {
  const {chromium} = require(process.env.QA_PLAYWRIGHT || 'playwright');
  const browser = await chromium.launch({channel: 'msedge', headless: true, args: ['--disable-background-networking', '--disable-component-update', '--disable-sync', '--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1']});
  report.browser = `Microsoft Edge ${browser.version()}`;
  try {
    step = 'desktop ops navigation'; const a = await pageFor(browser, 'A'); await nav(a, 'A');
    await layout(a, 'checklist', 1440, true); pass('Tenant A desktop ops desk links to its own checklist');
    step = 'mobile ops navigation'; const m = await pageFor(browser, 'A', true); await nav(m, 'A', true);
    assert.equal(await m.getByText('No current evidence listed.').count(), 1); pass('Tenant A mobile checklist starts empty');
    step = 'record forms'; await m.getByRole('combobox').selectOption('forms');
    await m.getByLabel('Equipment profile', {exact:true}).fill(profile); await m.getByLabel('Summary (no pupil details)').fill(note);
    await m.getByText('Evidence for the selected rehearsal', {exact:true}).click();
    for (const label of ['Forms attempted', 'Forms expected', 'Forms saved']) await m.getByLabel(label).fill('1');
    await m.getByLabel('Repeated submissions reconciled').check(); await layout(m, 'expanded-forms', 375, true);
    await m.getByRole('button', {name:'Record rehearsal'}).click();
    const row = m.locator('main li').filter({hasText: note}); const link = row.getByRole('link', {name:'Invalidate'});
    await link.waitFor(); assert.equal(await m.locator('main li').count(), 1); assert((await row.innerText()).includes(profile+' · forms:'));
    const href = await link.getAttribute('href'); const match = href.match(/^\/work\/pilot\/(\d+)\/([0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12})\/invalidate\/$/);
    assert(match && match[1] === String(tenants.A.school), 'Expected a tenant-scoped UUIDv4 link'); report.proof = match[2];
    pass('One forms rehearsal listed with an Invalidate link containing its UUIDv4'); await layout(m, 'current-evidence', 375, true);
    step = 'current blockers'; await a.reload(); assert.equal(await a.getByRole('link', {name:'Invalidate'}).getAttribute('href'), href);
    report.beforeInvalidation = await blockers(a); assert(report.beforeInvalidation.includes('school rehearsal missing'));
    assert(!report.beforeInvalidation.some(b => b.startsWith('forms '))); pass('A second A context sees live proof; forms satisfied, school still blocked');
    step = 'tenant isolation while proof is current'; const b = await pageFor(browser, 'B'); await nav(b, 'B');
    assert.equal(await b.getByText('No current evidence listed.').count(), 1); assert(!(await b.locator('main').innerText()).includes(note));
    pass('Tenant B ops desk opens its own empty checklist while tenant A proof is current'); report.denials = [];
    for (const target of [evidencePath('A'), href, href.replace(evidencePath('A'), evidencePath('B'))]) {
      const resp = await b.goto(target); const status = resp.status(); assert.equal(status, 404); assert(!(await b.locator('body').innerText()).includes(note));
      report.denials.push({path: target,status});
    }
    pass('B gets 404 for A checklist, A live proof, and same proof under B school');
    step = 'follow rendered UUID link'; await link.click(); assert.equal(new URL(m.url()).pathname, href);
    await m.getByRole('heading', {name:'Invalidate rehearsal evidence'}).waitFor(); assert((await m.locator('main').innerText()).includes(note));
    await layout(m, 'invalidate-confirmation', 375, true); pass('A follows the rendered link and sees its matching proof');
    step = 'invalidate and refresh'; await m.getByLabel('Reason').fill('Synthetic rehearsal repeated');
    await m.getByRole('button', {name:'Invalidate this record'}).click(); assert.equal(new URL(m.url()).pathname, evidencePath('A'));
    assert.equal((await m.reload()).status(), 200); await m.getByText('No current evidence listed.').waitFor();
    assert.equal(await m.getByRole('link', {name:'Invalidate'}).count(), 0); assert(!(await m.locator('main').innerText()).includes(note));
    pass('Invalidation redirects to checklist; fresh GET shows empty current evidence and no Invalidate link'); await layout(m, 'after-invalidation', 375, true);
    step = 'post-invalidation admission'; report.afterInvalidation = await blockers(m);
    assert.deepEqual(report.afterInvalidation.slice().sort(), [...report.beforeInvalidation, 'forms rehearsal missing'].sort());
    pass('All previous admission blockers remain; forms rehearsal missing is restored'); await layout(m, 'admission-blockers', 375, true);
    step = 'stale link'; assert.equal((await a.goto(href)).status(), 404); pass('Formerly valid owner proof URL now returns 404');
  } finally { await browser.close(); }
}
run().catch(e => report.issues.push(`${step}: ${e.message.split('\n')[0]}`)).finally(() => {
  console.log(JSON.stringify(report)); if (report.issues.length) process.exitCode = 1;
});
