// Tanto Monta's page: a bad connection, a phone, and what is not offered when it cannot be done
// (the fourth audit of December 2026; each case names its finding). Its own server and games
// (serve.py --tm-page), each case on a desktop and on an emulated phone where it matters.
//   node --test tm-page.test.js
'use strict';
const { test, before, after } = require('node:test');
const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');
const { chromium, devices } = require('playwright');

const ARTIFACTS = process.env.CASTLE_E2E_ARTIFACTS || path.join(__dirname, 'artifacts');
const PORT = Number(process.env.CASTLE_E2E_TM_PORT || 8797);
const LOST = /The connection failed before the answer came/;
let server = null, browser = null, M = null;

const sleep = (ms) => new Promise(r => setTimeout(r, ms));
async function until(fn, what, timeout = 12000) {
  const t0 = Date.now(); let last;
  for (;;) {
    try { last = await fn(); if (last) return last; } catch (e) { last = e.message; }
    if (Date.now() - t0 > timeout) throw new Error(`timed out waiting for ${what}: ${JSON.stringify(last)}`);
    await sleep(120);
  }
}

before(async () => {
  fs.mkdirSync(ARTIFACTS, { recursive: true });
  const manifest = path.join(ARTIFACTS, 'manifest-tm-page.json');
  fs.rmSync(manifest, { force: true });
  const log = fs.openSync(path.join(ARTIFACTS, 'server-tm-page.log'), 'w');
  server = spawn(process.env.PYTHON || 'python3', [path.join(__dirname, 'serve.py'), '--tm-page', '--port', String(PORT), '--manifest', manifest],
    { stdio: ['ignore', log, log], env: process.env });
  let exited = null;
  server.once('exit', code => { exited = code; });
  M = await until(() => exited !== null || (fs.existsSync(manifest) && JSON.parse(fs.readFileSync(manifest, 'utf8'))), 'the seeded manifest', 90000);
  assert.equal(exited, null, 'serve.py exited: see artifacts/server-tm-page.log');
  await until(async () => (await fetch(`${M.base_url}/health`)).ok, 'the server', 30000);
  browser = await chromium.launch();
});
after(async () => { if (browser) await browser.close(); if (server) server.kill('SIGTERM'); });

const SEAT = { muslim: 'p1', portugal: 'p2', spain: 'p3', france: 'p4', moderator: 'admin' };
async function api(game, seat, method, p, body) {
  const r = await fetch(`${M.base_url}/api/castle/games/${M.games.tm_page[game].id}${p}`, { method,
    headers: { 'content-type': 'application/json', authorization: `Bearer ${M.users[SEAT[seat]].token}` }, body: body ? JSON.stringify(body) : undefined });
  const d = await r.json().catch(() => null);
  assert.ok(r.ok, `${method} ${p}: ${r.status} ${JSON.stringify(d)}`);
  return d;
}
const play = (game, nid, play_type) => api(game, 'france', 'POST', `/cards/${M.games.tm_page[game].cards[nid]}/play`, { play_type });

/** The game's page of a seat; route: what to do with its requests, from the first one. */
async function open(t, game, seat, { device, width = 1440, height = 900, route, init = {} } = {}) {
  const ctx = await browser.newContext(device ? { ...devices[device] } : { viewport: { width, height } });
  t.after(() => ctx.close());
  await ctx.addCookies([{ name: 'his_session', value: M.users[SEAT[seat]].token, url: M.base_url }]);
  const page = await ctx.newPage();
  page.problems = [];
  page.on('pageerror', e => page.problems.push(e.stack || e.message));
  t.after(() => assert.deepEqual(page.problems, []));
  if (route) await page.route('**/api/castle/games/**', route);
  await page.addInitScript(x => { for (const k in x) if (!localStorage.getItem(k)) localStorage.setItem(k, x[k]); }, init);
  await page.goto(`${M.base_url}/castle/games/${M.games.tm_page[game].id}`);
  await page.waitForSelector('#screen-game:not([hidden])');
  return page;
}
const text = (page, sel) => page.evaluate(s => document.querySelector(s)?.innerText || '', sel);
const toasts = (page) => page.evaluate(() => [...document.querySelectorAll('.castle-toast')].map(x => x.innerText).join('\n'));
const press = (page, sel) => page.evaluate(s => { const e = document.querySelector(s); if (!e) throw new Error(`no ${s}`); e.click(); }, sel);
const named = (page, re) => page.evaluate(src => {
  const b = [...document.querySelectorAll('button')].filter(x => x.offsetWidth).find(x => new RegExp(src).test(x.textContent.trim()));
  if (b) b.click(); return !!b;
}, re.source);
/** A click on a place of the map, wherever the map is scrolled. */
const place = (page, id) => page.evaluate(i => {
  const e = [...document.querySelectorAll(`#tm-board-canvas [data-place="${i}"], #tm-board-canvas [data-space="${i}"]`)].at(-1);
  e.dispatchEvent(new MouseEvent('click', { bubbles: true, clientX: 200, clientY: 300 }));
}, id);
/** The places lit up: how many, and those a finger would not find (something over them, or out of sight). */
const lit = (page) => page.evaluate(() => {
  const all = [...document.querySelectorAll('.tm-target')];
  const hid = all.filter(e => {
    const r = e.getBoundingClientRect(), t = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);
    return !t || !t.closest('#tm-board-canvas svg');
  });
  return { n: all.length, hidden: hid.length };
});
const ready = (page) => page.waitForSelector('#tm-impulse [data-ab="militia"]', { state: 'attached', timeout: 15000 });

for (const [kind, device] of [['desktop', null], ['phone', 'Pixel 5']]) {
  test(`${kind}: what may not be done is not offered, and the places of a move are in sight and go with it (PAGEC-4, -7, -8, CORG-1, -2, -7, -8)`, async (t) => {
    const game = `act_${kind}`, fr = await open(t, game, 'france', { device });
    await until(async () => /Your impulse/.test(await text(fr, '#tm-impulse')), 'the impulse panel');
    // CORG-1: the pass he may not make is off, with its reason in words on a phone
    await until(() => fr.evaluate(() => document.querySelector('#pass-btn')?.disabled), 'Pass off');
    assert.match(await fr.evaluate(() => document.querySelector('#pass-btn').title), /Must play before passing: .*Power of the Crown/);
    if (device) assert.match(await fr.evaluate(() => document.querySelector('#pass-why').textContent), /Must play before passing/);
    // CORG-7: no card played, no place lit, and why
    await place(fr, 'paris');
    await fr.waitForSelector('#tm-place-panel [data-act="move"]', { state: 'attached' });
    await press(fr, '#tm-place-panel [data-act="move"]');
    await until(async () => /Play a card first/.test(await toasts(fr)), 'the reason');
    assert.equal((await lit(fr)).n, 0);
    // PAGEC-8: the pieces of others are only seen
    const pt = await open(t, game, 'portugal', { device });
    await until(async () => /impulse/.test(await text(pt, '#tm-impulse')), "France's impulse");
    await place(pt, 'paris');
    await until(async () => /cavalry/i.test(await pt.evaluate(() => document.querySelector('#tm-place-panel').textContent)), 'the panel of Paris');
    assert.equal(await pt.locator('#tm-place-panel [data-act="move"], #tm-place-panel .tm-pick').count(), 0);

    await play(game, 'TM-008', 'ops');
    await fr.reload();
    await ready(fr);
    // PAGEC-4, CORG-2: every place lit up can be touched, and the way out too
    for (const act of ['militia', 'move']) {
      await press(fr, `#tm-impulse [data-ab="${act}"]`);
      await until(async () => (await lit(fr)).n > 1, `the places of ${act}`);
      await until(async () => (await lit(fr)).hidden === 0, `the places of ${act} in sight`);
      assert.ok(await fr.evaluate(() => {
        const b = document.querySelector('#tm-map-hint button'), r = b.getBoundingClientRect();
        return document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2) === b;
      }), 'the hint’s ✕ is in reach');
      if (act === 'militia') await press(fr, '#tm-map-hint button');
    }
    // PAGEC-7: the panel shut, the move goes with its lights on a desktop, and goes on with them on a phone
    await place(fr, 'paris');
    await until(async () => /Moving|Click where/.test(await text(fr, '#tm-map-hint')), 'the move');
    await until(async () => (await lit(fr)).n > 0, 'its places');
    await press(fr, '#tm-place-panel [data-act="close"]');
    await sleep(400);
    const shut = await lit(fr), hint = await text(fr, '#tm-map-hint');
    assert.equal(shut.n > 0, !!hint, 'the lights and the move, both or none');
    assert.equal(!!hint, !!device);
    // CORG-8: the impulse over, nothing is in hand and the page is not held
    if (!hint) { await press(fr, '#tm-impulse [data-ab="move"]'); await place(fr, 'paris'); await until(async () => (await lit(fr)).n > 0, 'the move again'); }
    fr.on('dialog', d => d.accept());
    await press(fr, '#tm-impulse [data-endimp]');
    await until(async () => { await named(fr, /^(No, end my impulse|Confirm)$/); return /Muslim/.test(await text(fr, '#tm-waiting-bar')); }, 'the Muslim player in turn');
    await until(async () => (await lit(fr)).n === 0, 'the lights out', 4000);
    assert.equal(await text(fr, '#tm-map-hint'), '');
    assert.doesNotMatch(await toasts(fr), /The game has changed/);
  });

  test(`${kind}: an order whose answer is lost is not called undone, and the game is read again (PAGEC-1, -2, -9)`, async (t) => {
    const game = `lost_${kind}`;
    await play(game, 'TM-008', 'ops');
    let mode = 'hand';                                       // the first read of the hand fails
    const page = await open(t, game, 'france', { device, route: async (r) => {
      const q = r.request(), get = q.method() === 'GET';
      if (mode === 'hand' && get && /\/hand(\?|$)/.test(q.url())) { mode = ''; return r.fulfill({ status: 502, body: 'x' }); }
      if (mode === 'done' && !get && /\/tm\/actions/.test(q.url())) { mode = ''; const a = await r.fetch(); assert.ok(a.ok()); return r.abort(); }
      if (mode === 'unsent' && !get && /\/tm\/actions/.test(q.url())) { mode = ''; return r.fulfill({ status: 502, body: '<html>bad gateway</html>' }); }
      if (mode === 'over') return r.fulfill({ status: 401, contentType: 'application/json', body: '{"detail":"Not authenticated"}' });
      return r.continue();
    } });
    await until(() => mode === '', 'the failed read');
    await until(async () => (await page.locator('#hand-section .tm-dock-card').count()) === 1, 'the hand, asked for again');
    await ready(page);
    const left = async () => (await api(game, 'france', 'GET', '/tm/actions?faction=france')).budget.left;
    for (const m of ['done', 'unsent']) {
      const cp = await left();
      await press(page, '#tm-impulse [data-ab="militia"]');
      await until(async () => (await lit(page)).n > 0, 'the places');
      mode = m;
      await place(page, 'auch');
      await until(async () => { await named(page, /^Confirm$/); return LOST.test(await toasts(page)); }, 'the warning');
      const said = await page.evaluate(() => document.body.innerText);
      assert.doesNotMatch(said, /Not done|Failed to fetch/);
      const now = m === 'done' ? cp - 1 : cp;                // the page shows what the server has, whichever it was
      assert.equal(await left(), now);
      await until(async () => (await page.evaluate(() => document.querySelector('#tm-impulse').textContent)).replace(/\s+/g, ' ').includes(`${now}of 5 CP left`)
        || (await page.evaluate(() => document.querySelector('#tm-impulse').textContent)).replace(/\s+/g, ' ').includes(`${now} of 5 CP left`), `${now} CP on the page`);
      assert.equal((await lit(page)).n, 0);
      await page.evaluate(() => document.querySelectorAll('.castle-toast button').forEach(b => b.click()));
    }
    // PAGEC-9: the session over is said, with the way in, whatever was on the screen
    mode = 'over';
    await until(() => page.evaluate(() => !document.body.classList.contains('castle-busy')), 'the page at rest');
    await sleep(600);
    await press(page, '#refresh-game-btn');
    await until(async () => /Your session has ended[\s\S]*Sign in/.test(await toasts(page)), 'the end of the session');
  });

  test(`${kind}: a place asked on the map for an event goes out with the event (CORG-5)`, async (t) => {
    const game = `event_${kind}`;
    await play(game, 'TM-009', 'event');
    const page = await open(t, game, 'france', { device });
    const fill = (k) => page.evaluate(n => document.querySelectorAll('#tm-event select').forEach(s => {
      if (!s.value) { s.selectedIndex = n; s.dispatchEvent(new Event('change', { bubbles: true })); }
    }), k);
    const apply = (gone) => until(async () => { await named(page, /^Confirm$/); return gone(); }, 'the event applied');
    await page.waitForSelector('#tm-evf-option', { state: 'attached', timeout: 15000 });
    await fill(2);
    await press(page, '#tm-event [data-ev="go"]');
    await apply(() => page.evaluate(() => !document.querySelector('#tm-evf-option') && !!document.querySelector('#tm-event select')));
    await page.evaluate(() => [...document.querySelectorAll('#tm-event button')].find(b => /Map/.test(b.textContent)).click());
    await until(async () => (await lit(page)).n > 0, 'the places of the cavalry');
    await fill(1);
    await press(page, '#tm-event [data-ev="go"]');
    await apply(async () => !(await text(page, '#tm-event')));
    await until(async () => (await lit(page)).n === 0, 'the lights out');
    assert.equal(await text(page, '#tm-map-hint'), '');
  });

  test(`${kind}: the move of The Crown of Aragon as a Headline, begun on the map (a table, 29 Dec 2026)`, async (t) => {
    const game = `crown_${kind}`, page = await open(t, game, 'spain', { device });
    const place = (id) => page.evaluate(i => { const e = document.querySelector(`#tm-board-canvas [data-place="${i}"]`), r = e.getBoundingClientRect();
      e.dispatchEvent(new MouseEvent('click', { bubbles: true, clientX: r.x + r.width / 2, clientY: r.y + r.height / 2 })); }, id);
    const ring = (re) => page.evaluate(src => [...document.querySelectorAll('.tm-radial-seg')].find(g => new RegExp(src).test(g.textContent))
      .dispatchEvent(new MouseEvent('click', { bubbles: true })), re.source);
    // pressed once: a second press would answer the next step, which opens with something chosen
    const apply = async (key) => { await press(page, '#tm-event [data-ev="go"]');
      await until(async () => { await named(page, /^Confirm$/);
        return page.evaluate(k => !!document.querySelector(`#tm-event [data-evf="${k}"], #tm-event [data-evm="${k}"]`), key); }, `the field ${key}`); };
    // before its Headline is played: what comes first, and its button in view
    await page.waitForSelector('#headlines-play-btn', { state: 'attached', timeout: 15000 });
    await place('zaragoza');
    await page.waitForSelector('#tm-place-panel .tm-stack-row [data-act="move"]', { state: 'attached' });
    await press(page, '#tm-place-panel .tm-stack-row [data-act="move"]');
    await until(async () => /Play your Headline first/.test(await toasts(page)), 'what comes first');
    await until(() => page.evaluate(() => { const r = document.querySelector('#headlines-play-btn').getBoundingClientRect();
      return r.width && r.top >= 0 && r.bottom <= innerHeight; }), 'the button of the Headline in view');
    await press(page, '#headlines-play-btn');
    await until(async () => { await named(page, /^Confirm$/); return page.evaluate(() => !!document.querySelector('#tm-evf-option')); }, 'the event');
    await page.evaluate(() => { const s = document.querySelector('#tm-evf-option'); s.value = 'move'; s.dispatchEvent(new Event('change')); });
    await apply('from');
    // Zaragoza on the map is the answer; then three of its four regulars, and the places lit up by themselves
    if (device) await page.evaluate(() => document.querySelector('#tm-phone-nav [data-sheet=""]')?.click());
    await place('zaragoza');
    await ring(/Aragon/);
    assert.equal(await page.evaluate(() => document.querySelector('#tm-event [data-evf="from"]').value), 'aragon|zaragoza');
    await apply('units');
    // it opens with everybody who may go, says so, and never lets a leader leave alone without a word (a table, 1 Jan 2027)
    const sum = () => text(page, '#tm-event [data-evsum]'), plus = (k) => press(page, `#tm-event .tmb-pick:has([data-cls="aragon|inf|R"]) [data-step="${k}"]`);
    assert.match(await sum(), /^9 of the 9 units of Zaragoza go, with Ferdinand/);
    for (const c of ['aragon|inf|R', 'aragon|inf|M', 'aragon|cav|']) for (let i = 0; i < 4; i++) await press(page, `#tm-event .tmb-pick:has([data-cls="${c}"]) [data-step="-1"]`);
    assert.match(await sum(), /Ferdinand.* would go alone: the 9 units stay in Zaragoza/);
    await page.evaluate(() => document.querySelector('#tm-event').scrollIntoView({ block: 'center' }));
    await page.screenshot({ path: path.join(ARTIFACTS, `crown-alone-${kind}.png`) });
    await page.evaluate(() => { const s = document.querySelector('#tm-event [data-evf="leader"]'); s.value = ''; s.dispatchEvent(new Event('change')); });
    assert.equal(await sum(), 'Nobody is chosen yet');
    for (let i = 0; i < 3; i++) await plus(1);
    assert.equal(await page.evaluate(() => document.querySelectorAll('#tm-event [data-evm="units"]:checked').length), 3);
    assert.match(await sum(), /^3 of the/);
    await page.evaluate(() => document.querySelector('#tm-event').scrollIntoView({ block: 'center' }));
    await page.screenshot({ path: path.join(ARTIFACTS, `crown-units-${kind}.png`) });
    await apply('dest');
    await until(async () => (await lit(page)).n > 5, 'the destinations');
    await page.screenshot({ path: path.join(ARTIFACTS, `crown-dest-${kind}.png`) });
    if (device) assert.equal(await page.evaluate(() => document.querySelector('#tm-place-panel').offsetHeight), 0);      // it covers the map
    assert.match(await text(page, '#tm-event'), /Leaving Zaragoza: 3 /);
    // back, and who goes is as it was chosen; forward again
    await press(page, '#tm-event [data-ev="back"]');
    await until(async () => /^3 of the/.test(await text(page, '#tm-event [data-evsum]').catch(() => '') || ''), 'who was going');
    assert.equal(await page.locator('.castle-ask').count(), 0);
    await apply('dest');
    await until(async () => (await lit(page)).n > 5, 'the destinations again');
    await place('palermo');
    assert.equal(await page.evaluate(() => document.querySelector('#tm-event [data-evf="dest"]').value), 'palermo');
    await press(page, '#tm-event [data-ev="go"]');
    await page.waitForSelector('.castle-ask');
    assert.match(await text(page, '.castle-ask'), /Leaving Zaragoza: 3 .*To: Palermo/);
    await until(async () => { await press(page, '#tm-event [data-ev="go"]').catch(() => {}); await named(page, /^Confirm$/); return !(await text(page, '#tm-event')); }, 'the move');
    const gv = (await api(game, 'spain', 'GET', '')).game_variables;
    const at = (s) => gv.tm_markers.filter(m => m.space === s && m.face === 'R' && /^aragon\.inf/.test(m.ctype || '')).reduce((a, m) => a + m.v, 0);
    assert.equal(at('zaragoza'), 1);
    assert.ok(at('palermo') >= 3);
    // its last CP goes on a move: the Headline is over, with no button to press (a table, 30 Dec 2026)
    await page.waitForSelector('#headlines-end-impulse-btn', { state: 'attached' });
    const step = () => api(game, 'spain', 'POST', '/tm/move', { from: 'zaragoza', to: 'teruel', picks: [{ cls: 'aragon|inf|R', n: 1 }] });
    const back = () => api(game, 'spain', 'POST', '/tm/move', { from: 'teruel', to: 'zaragoza', picks: [{ cls: 'aragon|inf|R', n: 1 }] });
    await step();
    await back();
    await until(() => page.evaluate(() => !document.querySelector('#headlines-end-impulse-btn')), 'the Headline over');
    // the moderator undoes the card's move: from its first choice, which left no line in the journal (a table, 1 Jan 2027)
    const mod = await open(t, game, 'moderator', { device });
    await mod.waitForSelector('[data-undo-list]', { state: 'attached' });
    await press(mod, '[data-undo-list]');
    await mod.waitForSelector('.undo-points .log-entry');
    const points = await mod.evaluate(() => [...document.querySelectorAll('.undo-points .log-entry')].map(x => x.textContent.replace(/\s+/g, ' ')));
    const nth = points.findIndex(x => /Crown of Aragon.*Palermo/.test(x));
    assert.ok(nth >= 0, points.join('\n'));
    assert.ok(points.slice(nth + 1).filter(x => /An answer to the event of a card/.test(x)).length >= 3, points.join('\n'));
    assert.ok(points.some(x => /3 Aragon regulars/.test(x)), points.join('\n'));      // and what was answered
    await mod.screenshot({ path: path.join(ARTIFACTS, `crown-points-${kind}.png`) });
    await press(mod, '.overlay [data-close]');
    // the newest line of that decision, in the journal at its Detailed level
    await press(mod, '.tmj-level[data-level="2"]');
    const undo = () => mod.evaluate(() => { document.querySelectorAll('.tmj-group').forEach(g => { g.open = true; });
      const x = [...document.querySelectorAll('.log-entry')].find(y => /the event gave 2 CP/.test(y.textContent) && y.querySelector('.log-undo-btn'));
      x?.querySelector('.log-undo-btn').click(); return !!x; });
    await until(undo, 'the line of the move with its undo');
    await mod.waitForSelector('.undo-from');
    assert.ok(await mod.evaluate(() => document.querySelectorAll('.undo-from input')[0].checked));
    const many = Number((await text(mod, '#undo-go')).match(/\d+/)[0]);
    await mod.evaluate(() => document.querySelectorAll('.undo-from input')[1].click());
    await until(async () => Number((await text(mod, '#undo-go').catch(() => '0')).match(/\d+/)?.[0]) < many, 'fewer decisions');
    await mod.evaluate(() => document.querySelectorAll('.undo-from input')[0].click());
    await until(async () => Number((await text(mod, '#undo-go').catch(() => '0')).match(/\d+/)?.[0]) === many, 'all of them');
    await mod.screenshot({ path: path.join(ARTIFACTS, `crown-undo-${kind}.png`) });
    await mod.evaluate(() => document.querySelector('#undo-go').click());
    await until(async () => { const e = (await api(game, 'spain', 'GET', '')).game_variables.tm_event; return e ? !(e.data || {}).step : (() => { throw new Error('no event'); })(); }, 'the event from its first choice').catch(async e => { throw new Error(`${e.message} ${await text(mod, '.overlay')} ${await toasts(mod)}`); });
  });

  test(`${kind}: while the others have a moment for their cards the page waits; the end says who won (CORG-3, -6)`, async (t) => {
    const page = await open(t, 'gate', 'france', { device });
    await until(async () => /A moment for response cards/.test(await page.evaluate(() => document.querySelector('#tm-impulse')?.textContent)), 'the reason');
    await until(() => page.evaluate(() => /Not possible now/.test(document.querySelector('#tm-impulse').textContent)), 'the menu');
    assert.equal(await page.locator('#tm-impulse [data-ab]').count(), 0);
    assert.equal(await page.locator('#tm-impulse [data-endimp]').count(), 0);
    assert.ok(await page.evaluate(() => document.querySelector('#pass-btn').disabled));
    const over = await open(t, 'over', 'france', { device });
    await over.waitForSelector('#film-bar');
    assert.match(await text(over, '#film-bar'), /the Muslim player: Time Limit Victory[\s\S]*This game is over/);
    assert.equal(await over.locator('#unpass-btn, #pass-btn').count(), 0);
  });
}

test('the head of the page holds everything, the moderator’s buttons too (CORG-4)', async (t) => {
  const page = await open(t, 'gate', 'moderator', { width: 1280 });
  await page.waitForSelector('#tm-site-menu');
  await until(() => page.evaluate(() => document.querySelectorAll('.tm-pill').length === 4), 'the powers');
  for (const name of ['Madr', 'Madrid 1489, league game 12'])
    for (const width of [1101, 1280, 1366, 1440, 1536, 1600, 1920]) {
      await page.setViewportSize({ width, height: 850 });
      await page.evaluate(n => { document.querySelector('#game-detail-title').textContent = n; }, name);
      await sleep(80);
      const o = await page.evaluate(() => ({ over: document.documentElement.scrollWidth - innerWidth, menu: innerWidth - document.querySelector('#tm-site-menu').getBoundingClientRect().right }));
      assert.ok(o.over <= 0 && o.menu >= 0, `${name}, ${width}: ${JSON.stringify(o)}`);
    }
});

test('a phone: the boards’ row stays at the top and the replay’s button at the map’s foot (PAGEC-5, -6)', async (t) => {
  const page = await open(t, 'gate', 'spain', { device: 'Pixel 5' });
  await page.waitForSelector('#tm-tabs > .pip-tabbar');
  await until(async () => {
    await page.evaluate(() => scrollTo(0, document.querySelector('#tm-tabs').getBoundingClientRect().top + scrollY + 60));
    return page.evaluate(() => Math.abs(document.querySelector('#tm-tabs > .pip-tabbar').getBoundingClientRect().top) <= 1);
  }, 'the row at the top');
  // PAGEC-6: "see it again" stays at the map's foot, however tall the hand's sheet was
  const cards = await open(t, 'lost_phone', 'france', { device: 'Pixel 5' });
  await cards.waitForSelector('.tm-replay', { state: 'attached' });
  await press(cards, '#tm-phone-nav [data-sheet="hand"]');
  await sleep(400);
  await cards.evaluate(() => dispatchEvent(new Event('resize')));      // measured while the sheet is up
  await sleep(200);
  await press(cards, '#tm-phone-nav [data-sheet="map"], #tm-phone-nav button');
  await until(() => cards.evaluate(() => {
    const c = document.querySelector('#tm-board-canvas').getBoundingClientRect(), b = document.querySelector('.tm-replay').getBoundingClientRect();
    return b.height > 0 && c.bottom - b.bottom < 30 && b.top > c.top + c.height / 2;
  }), 'the button at the foot of the map');
});

test('a Response card starts an assault: the besieger is asked which units go (the owner, 28 Dec 2026)', async (t) => {
  const fr = await open(t, 'siege', 'france');
  fr.on('dialog', d => d.accept());
  await fr.waitForSelector('[data-imm="malaga"]', { state: 'attached', timeout: 15000 });
  await press(fr, '[data-imm="malaga"]');
  await fr.waitForSelector('#tm-imm-go');
  assert.equal(await fr.evaluate(() => document.querySelector('#tm-imm-picks').offsetHeight), 0, 'France is not offered Spain’s units');
  await press(fr, 'input[name="tm-imm-as"][value="response"]').catch(() => {});
  await press(fr, '#tm-imm-go');
  await until(async () => { await named(fr, /^Confirm$/); return !(await fr.locator('#tm-imm-go').count()); }, 'the card played');
  const es = await open(t, 'siege', 'spain');
  es.on('dialog', d => d.accept());
  await until(async () => /Which units assault/.test(await text(es, '.tmb')), 'the question to Spain');
  await until(() => es.evaluate(() => [...document.querySelectorAll('.tmb input[type="number"][data-eng]')].some(i => !i.disabled)), 'its units');
  await es.evaluate(() => { const i = document.querySelector('.tmb input[type="number"][data-eng]'); i.value = 4; i.dispatchEvent(new Event('input', { bubbles: true })); });
  await until(async () => /%/.test(await text(es, '.tmb [data-assault-odds]')), 'the odds of those four');
  await es.screenshot({ path: path.join(ARTIFACTS, 'formation.png') });
  await press(es, 'button[data-eng="formation"]');
  await until(async () => { await named(es, /^Confirm$/); return !(await es.locator('button[data-eng="formation"]').count()); }, 'the assault begun');
});

test('Espionage and War Preparations as a Headline: taken, with a warning that nothing will happen (28 Dec 2026)', async (t) => {
  const fr = await open(t, 'headline', 'france');
  await fr.waitForSelector('#headlines-submit-btn', { state: 'attached', timeout: 15000 });
  await press(fr, '#headlines-submit-btn');
  await fr.waitForSelector('#hl-headline');
  const choose = (re) => fr.evaluate(src => {
    const s = document.querySelector('#hl-headline'), o = [...s.options].find(x => new RegExp(src).test(x.textContent));
    s.value = o.value; s.dispatchEvent(new Event('change', { bubbles: true }));
    const w = document.querySelector('#hl-no-event'); return w.hidden ? '' : w.innerText;
  }, re.source);
  assert.match(await choose(/War Preparations/), /its event will not happen[\s\S]*War Segment/);
  assert.equal(await choose(/Power of the Crown/), '');
  assert.match(await choose(/Espionage/), /its event will not happen[\s\S]*Action Phase/);
  assert.match(await choose(/The Prince/), /its event will not happen[\s\S]*nothing is done[\s\S]*Action Phase/);
  await fr.screenshot({ path: path.join(ARTIFACTS, 'headline-warning.png') });
});

test('a finished game: its moderator and its players only look at it and chat (the owner, 28 Dec 2026)', async (t) => {
  for (const seat of ['moderator', 'france']) {
    const page = await open(t, 'over', seat);
    await page.waitForFunction(() => document.querySelector('#msg-send-btn')?.offsetWidth && document.querySelector('#screen-game.over-ro'));
    await sleep(1200);                               // the last panels
    const left = await page.evaluate(() => [...document.querySelectorAll(`#advance-turn-btn, #dice-roll-btn, #draw-card-btn, #pass-btn,
      #info-section button, .discard-btn, .event-btn, .ops-btn, .give-btn, #tm-map-actions button`)].filter(x => x.offsetWidth
      && !/^(view-.*|shown-cards-btn|game-problems-btn|take-snapshot-btn)$/.test(x.id)).map(x => x.id || x.className));
    assert.deepEqual(left, [], seat);
    await page.fill('#msg-input', `gg from ${seat}`);
    await press(page, '#msg-send-btn');
    // whoever opens it hears the winner's piece, at the first touch of the page (the owner, 29 Dec 2026)
    await page.waitForFunction(() => /^win-tm-/.test(castleSound().fanfare || ''), null, { timeout: 15000 });
    await page.waitForFunction(s => document.querySelector('#log-entries').innerText.includes(`gg from ${s}`), seat);
    assert.equal(await toasts(page), '');
    await page.screenshot({ path: path.join(ARTIFACTS, `finished-${seat}.png`) });
  }
});

test('Foix-Navarre’s marker follows Navarre by itself (20.7; a table, 29 Dec 2026)', async (t) => {
  const page = await open(t, 'headline', 'france');      // a player's page: the moderator's writes on its own, and this server's SQLite has no lock (castle/locking.py)
  const gv = async () => (await api('headline', 'moderator', 'GET', '')).game_variables;
  const set = (v) => api('headline', 'moderator', 'PATCH', '/variables?faction=moderator', { game_variables: v });
  const onBox = (n) => page.waitForFunction(k => {
    const im = [...document.querySelectorAll('#tm-board-canvas image')].find(x => /piece_noble_navarre/.test(x.href.baseVal));
    const box = document.querySelector(`#tm-board-canvas [data-place="noble.navarre.${k}"]`);
    if (!im || !box) return false;
    const a = im.getBoundingClientRect(), b = box.getBoundingClientRect(), x = a.left + a.width / 2, y = a.top + a.height / 2;
    return x > b.left && x < b.right && y > b.top && y < b.bottom;
  }, n, { timeout: 15000 });
  const again = async () => { await page.reload(); await page.waitForSelector('#screen-game:not([hidden])'); };
  await onBox('start');
  const { tm_minors: minors, tm_markers: marks } = await gv();
  await set({ tm_minors: { ...minors, navarre: { ...(minors || {}).navarre, control: 'france' } } });
  await again(); await onBox('5');                   // allied by diplomacy, the marker of the game still on its first box
  assert.ok((await gv()).tm_markers.some(m => m.type === 'noble_navarre' && m.space === 'noble.navarre.start'));
  await page.evaluate(() => document.querySelector('#tm-board-canvas [data-place="noble.navarre.5"]').dispatchEvent(new MouseEvent('click', { bubbles: true })));
  await page.waitForFunction(() => /it follows Navarre by itself/.test(document.body.innerText));
  await page.screenshot({ path: path.join(ARTIFACTS, 'foix-navarre.png') });
  await set({ tm_minors: { ...minors, navarre: { ...(minors || {}).navarre, control: null } },
    tm_markers: marks.filter(m => !(m.kind === 'control' && m.space === 'pamplona')).concat({ kind: 'control', space: 'pamplona', power: 'france' }) });
  await again(); await onBox('3');                   // taken by assault
  await set({ tm_minors: minors || {}, tm_markers: marks });
  await again(); await onBox('start');
});

const OPEN = '.tm-dock-full:not([hidden])';
const openLast = async (page) => {                 // War Preparations: a long text, the last of France's hand
  await page.waitForSelector('.tm-dock-card');
  await page.evaluate(() => [...document.querySelectorAll('.tm-dock-card')].at(-1).click());
  await page.waitForSelector(OPEN);
};
const px = (page, sel, what) => page.evaluate(([s, w]) => parseFloat(getComputedStyle(document.querySelector(s))[w]), [sel, what]);

test('the cards as text in large letters, from the card itself and from the Table (the owner, 28 Dec 2026)', async (t) => {
  const page = await open(t, 'headline', 'france', { init: { his_lang: 'es' } });
  await openLast(page);
  assert.ok(await page.$(`${OPEN} .tm-dock-big`), 'the printed card, as always');
  await press(page, `${OPEN} [data-to="large"]`);
  await page.waitForFunction(() => document.querySelector('.tm-dock-card') && !document.querySelector('.tm-dock img'));
  await page.waitForSelector(OPEN);                 // the card stays open when the page draws the hand again
  await page.waitForFunction(s => /Juégala en el Segmento de Guerra/.test(document.querySelector(s)?.innerText || ''), `${OPEN} .hand-card-desc`);
  assert.ok(await px(page, `${OPEN} .hand-card-desc`, 'fontSize') >= 21);
  assert.match(await text(page, `${OPEN} .hand-card-ops`), /5 PA/);
  await press(page, `${OPEN} [data-to="huge"]`);
  await page.waitForFunction(() => document.documentElement.dataset.cards === 'huge');
  await page.waitForSelector(OPEN);                 // the card stays open when the page draws the hand again
  assert.ok(await px(page, `${OPEN} .hand-card-desc`, 'fontSize') >= 28);
  const box = await page.evaluate(s => { const r = document.querySelector(s).getBoundingClientRect(); return [r.top, r.bottom - innerHeight, scrollY]; }, OPEN);
  assert.ok(box[0] >= 0 && box[1] <= 0 && box[2] === 0, `inside the window, and the page has not moved: ${box}`);
  assert.equal(await page.evaluate(() => document.querySelector('[data-cards-as]').value), 'huge');
  await page.evaluate(() => { const s = document.querySelector('[data-cards-as]'); s.value = 'pic'; s.dispatchEvent(new Event('change', { bubbles: true })); });
  await page.waitForSelector('.tm-dock-card img', { state: 'attached' });
});

test('in Chinese the cards are the Chinese pictures; one there is only in English has its text beside it (28 Dec 2026)', async (t) => {
  const page = await open(t, 'headline', 'france', { init: { his_lang: 'zh' } });
  await openLast(page);
  await page.waitForFunction(s => { const i = document.querySelector(s); return i && /tm-cards\/zh\/TM-097\.webp/.test(i.src) && i.naturalWidth === 560; }, `${OPEN} .tm-dock-big`);
  assert.equal(await page.$('.words-too'), null);
  await page.evaluate(() => { const f = window.tmCardPic; window.tmCardPic = n => f(n).replace('zh/', ''); document.dispatchEvent(new CustomEvent('castle-cards')); });
  await page.waitForSelector(`${OPEN}.words-too`);
  await page.waitForFunction(s => /在战争环节打出/.test(document.querySelector(s)?.innerText || ''), `${OPEN} .hand-card-desc`);
});

test('each player gives the hand the size they want (28 Dec 2026)', async (t) => {
  const page = await open(t, 'headline', 'france');
  await page.waitForSelector('.tm-dock-card');
  const h = () => page.evaluate(() => document.querySelector('.tm-dock-face').offsetHeight), was = await h();
  await page.click('.hand-size [data-by="0.2"]');
  assert.ok(await h() > was * 1.15);
  const e = await page.locator('.hand-edge').boundingBox(), x = e.x + 200, y = e.y + 5;
  await page.mouse.move(x, y); await page.mouse.down(); await page.mouse.move(x, y - 80, { steps: 4 }); await page.mouse.up();
  const now = await h();
  assert.ok(now > was * 1.7, `${was} -> ${now}`);
  await page.reload();
  await page.waitForSelector('.tm-dock-card');
  assert.equal(await h(), now, 'kept');
});

test('the map and the hand made wider from the edge beside them (a table, 28 Dec 2026)', async (t) => {
  const page = await open(t, 'headline', 'france');
  await page.waitForSelector('.tm-dock-card'); await page.waitForSelector('#tm-board-canvas svg');
  const size = () => page.evaluate(() => {
    const r = s => { const b = document.querySelector(s).getBoundingClientRect(); return [Math.round(b.width), Math.round(b.height)]; };
    const [w, h] = r('#tm-board-canvas svg');
    return { map: w, high: h, hand: r('#hand-section')[0], side: r('.tm-shell-side')[0], over: document.documentElement.scrollWidth - innerWidth };
  });
  const drag = async (by) => {
    const e = await page.locator('.map-edge').boundingBox(), x = e.x + e.width / 2, y = 300;
    await page.mouse.move(x, y); await page.mouse.down(); await page.mouse.move(x + by, y, { steps: 5 }); await page.mouse.up();
  };
  const was = await size();
  await drag(120);
  const now = await size();
  assert.ok(Math.abs(now.map - was.map - 120) < 12 && Math.abs(now.hand - was.hand - 120) < 12, JSON.stringify([was, now]));
  assert.ok(Math.abs(now.map / now.high - was.map / was.high) < .02, 'the map keeps its shape');
  await page.screenshot({ path: path.join(ARTIFACTS, 'wide.png') });
  await drag(900);
  const most = await size();
  assert.ok(most.side >= 318 && most.over <= 0, `the side column stays readable: ${JSON.stringify(most)}`);
  await page.screenshot({ path: path.join(ARTIFACTS, 'widest.png') });
  await page.reload();
  await page.waitForSelector('.tm-dock-card'); await page.waitForSelector('#tm-board-canvas svg');
  assert.ok(Math.abs((await size()).map - most.map) < 4, 'kept');
  await page.focus('.map-edge'); await page.keyboard.press('ArrowLeft');
  assert.ok((await size()).map < most.map - 20, 'from the keyboard too');
  await page.dblclick('.map-edge', { position: { x: 5, y: 200 } });
  assert.deepEqual(await size(), was, 'a double click: the usual size');
});

test('two writes whose answers come back the other way round: the page never goes back to the first (28 Dec 2026)', async (t) => {
  let first = null, release = null;
  const letGo = new Promise(r => { release = r; });
  const page = await open(t, 'headline', 'moderator', { route: async (route) => {
    const q = route.request();
    if (!/\/rename$/.test(q.url()) || !/first/.test(q.postData())) return route.continue();
    const response = await route.fetch();                  // done, with its reads; its answer waits for the second's
    first(!!response.headers()['x-castle-bundled']); await letGo;
    await route.fulfill({ response });
  } });
  await page.waitForSelector('#tm-board-canvas svg');
  await sleep(3000);                                       // the page has learnt which reads it asks for with a write
  const rename = (name) => page.evaluate(async ([gid, n]) => {
    const { CastleAPI } = await import(performance.getEntriesByType('resource').map(e => e.name).find(x => /castle-api\.js/.test(x)));
    await CastleAPI.renameGame(gid, n); document.getElementById('refresh-game-btn').click();
  }, [M.games.tm_page.headline.id, name]);
  const done = new Promise(r => { first = r; });
  const a = rename('the first name');
  assert.ok(await done, 'the answer brings the reads of its own moment');
  await rename('the second name');
  await page.waitForFunction(() => document.querySelector('#game-detail-title').textContent === 'the second name');
  await sleep(2000);                                       // drawn, and the live channel has nothing more to say
  await page.evaluate(() => {
    const e = document.querySelector('#game-detail-title'); window.shown = [];
    new MutationObserver(() => window.shown.push(e.textContent)).observe(e, { childList: true, characterData: true, subtree: true });
  });
  release(); await a;
  await sleep(3000);
  assert.ok(!(await page.evaluate(() => window.shown)).includes('the first name'), 'it went back');
  assert.equal(await text(page, '#game-detail-title'), 'the second name');
  await rename('tm headline');
});

test('Boarding and Capture: asked only just before a naval combat (a table, 28 Dec 2026)', async (t) => {
  const page = await open(t, 'headline', 'france');
  await page.waitForSelector('#tm-win-cfg', { state: 'attached' });
  await press(page, '#tm-win-cfg');
  await page.waitForSelector('[data-gopen="boarding"]');
  await page.selectOption('[data-g="boarding"]', 'held');
  await press(page, '[data-gopen="boarding"]');
  await press(page, '[data-radd="boarding"]');
  await page.check('[data-rfight="boarding:0"]');
  assert.match(await text(page, '[data-group="boarding"]'), /only when: just before a naval combat/);
  await press(page, '#tm-win-save');
  await page.waitForSelector('#tm-win-save', { state: 'detached' });
  await press(page, '#tm-win-cfg');
  await page.waitForSelector('[data-group="boarding"]');
  assert.match(await text(page, '[data-group="boarding"]'), /just before a naval combat/);
});

test('the moderator in a player’s view has that player’s buttons, and every one if he asks (the owner, 28 Dec 2026)', async (t) => {
  const page = await open(t, 'headline', 'moderator');
  await page.waitForSelector('#act-as', { state: 'attached' });
  await page.evaluate(() => { const s = document.querySelector('#act-as'); s.value = 'france'; s.dispatchEvent(new Event('change', { bubbles: true })); });
  await openLast(page);
  const buttons = () => page.evaluate(s => [...document.querySelectorAll(`${s} .hand-card-actions button`)].filter(b => b.offsetWidth).length, OPEN);
  assert.equal(await buttons(), 0, 'before the Headlines are revealed nothing is played, given or discarded');
  await press(page, `${OPEN} .mod-free-btn`);
  await page.waitForSelector(`${OPEN} .discard-btn`);
  assert.ok(await buttons() >= 3);
  await press(page, `${OPEN} .mod-free-btn`);
  await page.waitForSelector(`${OPEN} .discard-btn`, { state: 'detached' });
});

test('a deal: what changes hands is in sight, goes with the proposal, and is done when it is accepted; the moderator carries out one told only in words (a table, 2 Jan 2027)', async (t) => {
  const level = async (who) => (await api('deal', 'moderator', 'GET', '')).game_variables.tm_minors.venice.infl[who] || 0;
  const page = await open(t, 'deal', 'muslim');
  page.on('dialog', d => d.accept());
  await page.waitForSelector('#diplomacy-section [data-dt="influence"]');
  assert.equal(await page.evaluate(() => document.querySelector('#diplo-target').value), 'portugal');      // not oneself, with whom almost nothing may be agreed
  assert.equal(await page.locator('#diplo-text').count(), 0);
  assert.ok(await page.evaluate(() => document.querySelector('[data-diplo-action="send"]').disabled));
  const choose = async (pg) => { await press(pg, '[data-dt="influence"]');
    await pg.evaluate(() => { const set = (q, v) => { const e = document.querySelector(q); e.value = v; e.dispatchEvent(new Event('change', { bubbles: true })); }; set('.dt-minor', 'venice'); set('.dt-n', '1'); }); };
  await choose(page);
  assert.match(await text(page, '.diplo-say'), /When Portugal accepts, CASTLE does it: 1 influence on Venice: Muslim to Portugal/);
  const was = [await level('muslim'), await level('portugal')];
  await press(page, '[data-diplo-action="send"]');      // "Add to the deal" not pressed: it goes all the same
  await until(async () => { await named(page, /^Confirm$/); return /1 level of influence over Venice/.test(await text(page, '#diplomacy-section .diplo-lines')); }, 'the proposal');
  await press(page, '[data-diplo-action="end-round"]');
  await until(async () => { await named(page, /^Confirm$/); return (await api('deal', 'muslim', 'GET', '/diplomacy')).current_proposer_faction === 'portugal'; }, 'Portugal’s round');
  assert.deepEqual([await level('muslim'), await level('portugal')], was);
  const it = (await api('deal', 'portugal', 'GET', '/diplomacy')).proposals.at(-1);
  await api('deal', 'portugal', 'POST', `/diplomacy/proposals/${it.id}/respond`, { accept: true });
  assert.deepEqual([await level('muslim'), await level('portugal')], [was[0] - 1, was[1] + 1]);
  const mod = await open(t, 'deal', 'moderator');
  mod.on('dialog', d => d.accept());
  await mod.waitForSelector('.diplo-mod-add', { state: 'attached' });
  await mod.evaluate(() => { document.querySelector('.diplo-mod-add').open = true; });
  await mod.waitForSelector('[data-diplo-mod-terms] [data-dt="influence"]', { state: 'attached' });
  await choose(mod);
  await press(mod, '[data-diplo-action="mod-add"]');
  await until(async () => await level('portugal') === was[1] + 2, 'the deal the moderator added');
});

for (const [name, device] of [['desktop', null], ['phone', 'iPhone 13']]) {
  test(`the walls: avoid the battle, withdraw inside or fight, all in one panel, ${name} (a table, 30 Dec 2026)`, async (t) => {
    const page = await open(t, 'walls', 'france', { device });
    await page.waitForSelector('[data-eng="withdraw"]');
    assert.deepEqual(await page.evaluate(() => [...document.querySelectorAll('.tmb-btns button[data-eng]')].map(b => b.dataset.eng)), ['avoid', 'withdraw', 'stay']);
    assert.match(await text(page, '.tmb-q'), /withdraw inside the walls of Barcelona/);
  });
}
test('withdrawing inside from the question on avoiding the battle: the siege begins', async (t) => {
  const page = await open(t, 'walls', 'france');
  await page.waitForSelector('[data-eng="withdraw"]');
  await press(page, '[data-eng="withdraw"]');
  await until(async () => { await named(page, /^Confirm$/); const g = await api('walls', 'france', 'GET', ''); return (g.game_variables.tm_sieges || {}).barcelona?.besieger === 'spain'; }, 'the siege');
});

for (const [name, device] of [['desktop', null], ['phone', 'Pixel 5']]) {
  test(`the journal is copied as text, in the reader's language, and a selection stays, ${name} (the owner, 30 Dec 2026)`, async (t) => {
    const page = await open(t, 'over', 'moderator', { device, init: { his_lang: 'es' } });
    await page.context().grantPermissions(['clipboard-read', 'clipboard-write']);
    await page.waitForSelector('.tmj-copy > summary', { state: 'attached' });
    await until(() => page.evaluate(() => { if (document.querySelector('.tmj-copy')?.offsetWidth) return true;
      [...document.querySelectorAll('.tms-nav button, nav button, .tm-shell button')].find(b => b.offsetWidth && /Diario|Journal/.test(b.innerText))?.click(); return false; }), 'the journal in sight');
    await page.evaluate(() => { document.querySelector('.tmj-copy').open = true; });
    await page.waitForSelector('.tmj-copy-menu button');
    if (process.env.COPY_SHOT) await page.screenshot({ path: `${process.env.COPY_SHOT}-${name}.png` });
    await page.evaluate(() => [...document.querySelectorAll('.tmj-copy-menu button')].pop().click());
    const copied = await until(() => page.evaluate(() => navigator.clipboard.readText()), 'the clipboard');
    assert.match(copied, /^T\d+·#\d+ /);
    assert.ok(copied.split('\n').length > 2, copied);
    assert.doesNotMatch(copied, /Undo to here|Deshacer hasta/);
    assert.match(copied, /turno|partida|fase/i, copied);                 // in Spanish, as on the page
    // a selected line is still selected after the journal is drawn again
    const same = await page.evaluate(async () => {
      const line = document.querySelector('#log-section .log-entry .log-content');
      line.dataset.mark = '1';
      const s = getSelection(); s.selectAllChildren(line);
      window.dispatchEvent(new Event('focus'));
      return !!s.toString();
    });
    assert.ok(same);
    await api('over', 'spain', 'POST', '/message', { message: 'hola' });
    await sleep(3000);
    assert.ok(await page.evaluate(() => getSelection().toString().length > 0 && !!document.querySelector('[data-mark]')), 'the selection is kept');
    await page.evaluate(() => getSelection().removeAllRanges());
    await page.waitForFunction(() => /hola/.test(document.querySelector('#log-section').innerText), null, { timeout: 15000 });
  });
}
