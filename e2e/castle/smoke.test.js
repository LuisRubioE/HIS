// CASTLE browser smoke tests: every game type's page, in a real Chromium.
//
//   node --test --test-reporter=spec smoke.test.js     (or: npm test)
//
// Starts its own server (serve.py: a fresh SQLite database, the fake catalog,
// users and one game of each type) unless CASTLE_E2E_MANIFEST points at the
// manifest of one already running. See README.md.
'use strict';
const { describe, test, before, after } = require('node:test');
const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');
const fs = require('node:fs');
const net = require('node:net');
const path = require('node:path');
const { chromium } = require('playwright');

const HERE = __dirname;
const ARTIFACTS = process.env.CASTLE_E2E_ARTIFACTS || path.join(HERE, 'artifacts');      // one per part when the parts run side by side
const PYTHON = process.env.PYTHON || 'python3';
const PORTS = (process.env.CASTLE_E2E_PORTS || '8781-8789').split('-').map(Number);
const SETTLE_MS = 20000;

let server = null;
let M = null;          // the manifest: base_url, users {name: {id, email, token}}, games {code: {id, factions}}
let browser = null;

// ── server ────────────────────────────────────────────────────────────────
function portFree(port) {
  return new Promise(res => {
    const s = net.createServer().once('error', () => res(false))
      .once('listening', () => s.close(() => res(true))).listen(port, '127.0.0.1');
  });
}
async function freePort() {
  for (let p = PORTS[0]; p <= (PORTS[1] || PORTS[0]); p++) if (await portFree(p)) return p;
  throw new Error(`no free port in ${PORTS.join('-')}`);
}
async function waitFor(fn, what, timeout = 10000, every = 150) {
  const t0 = Date.now();
  let last;
  for (;;) {
    try { last = await fn(); if (last) return last; } catch (e) { last = e; }
    if (Date.now() - t0 > timeout) throw new Error(`timed out waiting for ${what}${last instanceof Error ? `: ${last.message}` : ''}`);
    await new Promise(r => setTimeout(r, every));
  }
}

async function startServer() {
  fs.mkdirSync(ARTIFACTS, { recursive: true });
  if (process.env.CASTLE_E2E_MANIFEST) return JSON.parse(fs.readFileSync(process.env.CASTLE_E2E_MANIFEST, 'utf8'));
  const port = await freePort();
  const manifest = path.join(ARTIFACTS, 'manifest.json');
  fs.rmSync(manifest, { force: true });
  const log = fs.openSync(path.join(ARTIFACTS, 'server.log'), 'w');
  server = spawn(PYTHON, [path.join(HERE, 'serve.py'), '--port', String(port), '--manifest', manifest],
    { stdio: ['ignore', log, log], env: process.env });
  let exited = null;
  server.once('exit', code => { exited = code; });
  const m = await waitFor(() => {
    if (exited !== null) throw new Error(`serve.py exited (${exited}); see artifacts/server.log`);
    return fs.existsSync(manifest) && JSON.parse(fs.readFileSync(manifest, 'utf8'));
  }, 'the seeded manifest', 60000);
  await waitFor(async () => {
    if (exited !== null) throw new Error(`serve.py exited (${exited}); see artifacts/server.log`);
    return (await fetch(`${m.base_url}/health`)).ok;
  }, 'the server', 30000);
  return m;
}

// The confirm step (confirm-step.js): one click with no way back is asked for, next to it. Nothing is
// sent before the yes, and the second half of a double click is no yes (350 ms).
async function sayYes(page, what) {
  const ask = page.locator('.castle-ask');
  await ask.waitFor({ timeout: 10000 });
  if (what) assert.match(await ask.innerText(), what, 'the confirm step says what is sent');
  await page.waitForTimeout(400);
  await ask.locator('[data-yes]').click();
  await ask.waitFor({ state: 'detached', timeout: 5000 });
}

// ── the API, as a script (no Sec-Fetch-Site: not held to the client version) ──
async function api(who, method, p, body) {
  const r = await fetch(`${M.base_url}/api/castle${p}`, {
    method, headers: { Authorization: `Bearer ${M.users[who].token}`, 'Content-Type': 'application/json' },
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await r.json().catch(() => null);
  assert.ok(r.ok, `${method} ${p} → ${r.status} ${JSON.stringify(data).slice(0, 300)}`);
  return data;
}
// IE, the printed cards (img/ie-cards, from the official Vassal module; 22 Dec 2026), as TM's:
// a card of the hand shows its picture, open and closed, and a card named on the page shows it
// on hover. The test catalogue is synthetic (no picture): the hand's answer is given two of the
// real numbers here, one with a picture (IE-018) and one with none (IE-150, no card has it; IE-082 and
// IE-222, missing from the module, are made by scripts/ie/recreate_missing.py).
async function checkIeCardPictures(page) {
  await side(page, 'journal');
  const gid = M.games.ie.id;
  const hand = await api('p1', 'GET', `/games/${gid}/hand`);
  assert.ok(hand.length >= 2, 'IE: the seat holds cards');
  const real = ['IE-018', 'IE-150'];
  await page.route(new RegExp(`/api/castle/games/${gid}/hand(\\?|$)`), async (route) => {
    const res = await route.fetch();
    const body = await res.json();
    body.slice(0, 2).forEach((inst, i) => { inst.card = { ...inst.card, card_natural_id: real[i] }; });
    await route.fulfill({ response: res, json: body });
  });
  await page.reload();
  await settle(page, 'ie', 'p1');
  const dock = '#hand-section .tm-dock';
  const pic = page.locator(`${dock} .tm-dock-card[data-iecard="IE-018"]`);
  await pic.waitFor({ timeout: 15000 });
  assert.ok(await pic.evaluate(n => n.classList.contains('has-pic')), 'IE: a card with a picture shows it');
  assert.equal(await pic.locator('img').getAttribute('src'), '/castle/static/img/ie-cards/IE-018.webp');
  await page.waitForFunction((sel) => { const i = document.querySelector(sel); return i && i.complete && i.naturalWidth > 0; },
    `${dock} .tm-dock-card[data-iecard="IE-018"] img`, { timeout: 10000 });
  const none = page.locator(`${dock} .tm-dock-card[data-iecard="IE-150"]`);
  assert.ok(!(await none.evaluate(n => n.classList.contains('has-pic'))), 'IE: no picture, its name on the face');
  assert.equal(await none.locator('img').count(), 0);
  // the card open: the picture large (the row at the foot of the window, so it opens above)
  await page.locator(dock).evaluate(n => n.scrollIntoView({ block: 'end' }));
  await pic.click();
  const big = page.locator(`${dock} .tm-dock-full:not([hidden]) img.tm-dock-big[src$="IE-018.webp"]`);
  await big.waitFor({ timeout: 10000 });
  await page.waitForFunction((sel) => { const i = document.querySelector(sel); return i && i.complete && i.naturalWidth > 0; },
    `${dock} .tm-dock-full:not([hidden]) img.tm-dock-big`, { timeout: 10000 });
  if (process.env.SHOT_DIR) {
    const a = await page.locator(dock).boundingBox(), b = await page.locator(`${dock} .tm-dock-full:not([hidden])`).boundingBox();
    const y0 = Math.max(0, Math.min(a.y, b.y) - 10), y1 = Math.min(1000, Math.max(a.y + a.height, b.y + b.height) + 10);
    await page.screenshot({ path: `${process.env.SHOT_DIR}/ie-cards.png`, clip: { x: 0, y: y0, width: 1000, height: y1 - y0 } });
  }
  await page.locator('body').press('Escape');
  // on hover: the picture where the page names a card; the catalogue's text where there is none
  await side(page, 'journal');                    // the seat's impulse is open: the page came back on Now
  await page.evaluate(() => {
    const at = document.querySelector('#log-section') || document.body;
    at.insertAdjacentHTML('afterbegin', '<span id="e2e-ie-ref1" class="tm-cref" data-iecard="IE-018">Socialist Musings</span> <span id="e2e-ie-ref2" class="tm-cref" data-iecard="IE-502">IE card 2</span>');
  });
  await page.locator('#e2e-ie-ref1').scrollIntoViewIfNeeded();
  await page.locator('#e2e-ie-ref1').hover();
  await page.locator('.ie-card-tip.is-pic:not([hidden]) img[src$="IE-018.webp"]').waitFor({ timeout: 10000 });
  // the card on hover and a scroll (as TM's, 17 Dec 2026): a list elsewhere that scrolls (the journal
  // refreshing, a list of a panel) neither hides it nor moves it; a scroll of what holds the card hides
  // it (it is no longer under the mouse); the next move of the mouse brings it back
  const tipBox = () => page.locator('.ie-card-tip').evaluate(t => (t.hidden ? null : `${t.style.left},${t.style.top}`));
  const at0 = await tipBox();
  await page.evaluate(() => {
    const d = document.createElement('div');
    d.id = 'e2e-scroller'; d.style.cssText = 'height:40px;overflow:auto';
    d.innerHTML = '<div style="height:400px">a list</div>';
    document.querySelector('#ie-tabs').appendChild(d);
    d.scrollTop = 120;
  });
  await page.waitForTimeout(400);
  assert.equal(await tipBox(), at0, 'IE: a scroll elsewhere keeps the card where it was');
  await page.evaluate(() => {
    const t = document.querySelector('#e2e-ie-ref1');
    let s = t.parentElement;
    while (s && !(s.scrollHeight > s.clientHeight && /auto|scroll/.test(getComputedStyle(s).overflowY))) s = s.parentElement;
    s = s || document.scrollingElement;
    const was = s.scrollTop;
    s.scrollTop = was > 0 ? was - 5 : was + 5;
    if (s.scrollTop === was) s.dispatchEvent(new Event('scroll'));       // no room to scroll: its event all the same
  });
  await page.waitForFunction(() => document.querySelector('.ie-card-tip').hidden, null, { timeout: 5000 })
    .catch(() => assert.fail('IE: a scroll of what holds the card hides it'));
  await page.locator('#e2e-ie-ref1').hover({ position: { x: 3, y: 3 } });
  await page.locator('.ie-card-tip.is-pic:not([hidden])').waitFor({ timeout: 10000 })
    .catch(() => assert.fail('IE: a move brings the card back'));
  await page.evaluate(() => document.querySelector('#e2e-scroller')?.remove());
  await page.locator('#e2e-ie-ref2').hover();
  await page.waitForFunction(() => {
    const t = document.querySelector('.ie-card-tip');
    return t && !t.hidden && !t.classList.contains('is-pic') && /IE card 2/.test(t.textContent);
  }, null, { timeout: 10000 });
  await page.unroute(new RegExp(`/api/castle/games/${gid}/hand(\\?|$)`));
}

const logTexts = async (who, gid) => (await api(who, 'GET', `/games/${gid}/log`))
  .filter(e => e.action_type === 'message').map(e => e.action_data.text);

// ── a page, watched for errors ────────────────────────────────────────────
// Real JS exceptions fail the test: uncaught errors (pageerror), console.error
// calls, and any 5xx answer. "Failed to load resource" console lines are the
// browser's own note on a non-2xx answer; those are judged by status instead
// (4xx from the API fail too, except the ones a test asks for).
// A hand that could not be read is not an empty one: nobody passes because his connection failed
async function checkUnreadHand(page, code) {
  const passes = [], seen = r => { if (/\/end-turn/.test(r.url())) passes.push(r.url()); };
  page.on('request', seen);
  let failed = 0;
  await page.route(/\/discard-hand(\?|$)/, r => r.fulfill({ status: 200, contentType: 'application/json', body: '{}' }));      // the hand is read again, nothing is discarded
  await page.route(/\/hand(\?|$)/, r => { failed += 1; return r.abort(); });
  await page.evaluate(() => { window.confirm = () => true; });
  await page.locator('#hand-section .discard-btn').first().dispatchEvent('click');
  await page.locator('.castle-ask-b [data-yes]').waitFor({ timeout: 10000 });
  await page.waitForTimeout(500);                       // a yes within 350 ms is a double click's second half
  await page.locator('.castle-ask-b [data-yes]').dispatchEvent('click');
  await waitFor(() => failed > 0, `${code}: the hand read again`, 10000);
  await page.waitForTimeout(500);
  await page.unroute(/\/hand(\?|$)/);
  await page.unroute(/\/discard-hand(\?|$)/);
  page.off('request', seen);
  assert.deepEqual(passes, [], `${code}: a failed read of the hand passed for its player`);
  await page.reload();
  await page.locator('#hand-section .discard-btn').first().waitFor({ state: 'attached', timeout: 20000 });
}

async function openGame(t, who, code) {
  const g = M.games[code];
  const ctx = await browser.newContext({ viewport: { width: 1400, height: 1000 } });
  await ctx.addCookies([{ name: 'his_session', value: M.users[who].token, url: M.base_url }]);
  const page = await ctx.newPage();
  const problems = [];
  const expected = new Set();          // "409 /api/castle/games/1/message": answers a test provokes on purpose
  page.on('pageerror', e => problems.push(`pageerror: ${e.stack || e.message}`));
  page.on('console', msg => {
    if (msg.type() === 'error' && !/^Failed to load resource/.test(msg.text())) problems.push(`console.error: ${msg.text()}`);
  });
  page.on('dialog', d => { problems.push(`dialog (${d.type()}): ${d.message()}`); d.dismiss().catch(() => {}); });
  page.on('response', r => {
    const u = new URL(r.url());
    if (r.status() >= 500 || (r.status() >= 400 && u.pathname.startsWith('/api/') && !expected.has(`${r.status()} ${u.pathname}`)))
      problems.push(`HTTP ${r.status()} ${r.request().method()} ${u.pathname}`);
  });
  const name = `${t.name}`.replace(/[^\w.-]+/g, '_');
  const done = async (failed) => {
    if (failed) await page.screenshot({ path: path.join(ARTIFACTS, `${name}.png`), fullPage: true }).catch(() => {});
    await ctx.close();
  };
  await page.goto(`${M.base_url}/castle/games/${g.id}`);
  await settle(page, code, who);
  return { page, g, problems, expected, done };
}

// The game screen is up: title, the players table, the journal, the hand, and
// nothing still loading or saving.
async function settle(page, code, who) {
  await page.waitForSelector('#screen-game:not([hidden])', { timeout: SETTLE_MS });
  await page.waitForFunction(({ n }) => {
    const rows = document.querySelectorAll('#players-tbody tr').length;
    const hand = document.querySelector('#hand-section');
    return rows >= n && document.querySelectorAll('#log-entries > *').length > 0
      && hand && hand.children.length > 0 && !/Loading…/.test(hand.innerText);
  }, { n: M.games[code].factions.length }, { timeout: SETTLE_MS });
  await page.waitForLoadState('networkidle', { timeout: SETTLE_MS });
}

// Run `body(ctx)` on a fresh page; screenshot it if anything fails, and fail
// if the page threw or logged an error at any point.
async function onPage(t, who, code, body) {
  const ctx = await openGame(t, who, code);
  let failed = true;
  try {
    await body(ctx);
    await ctx.page.waitForLoadState('networkidle', { timeout: SETTLE_MS });
    assert.deepEqual(ctx.problems, [], 'the page reported errors');
    failed = false;
  } finally {
    await ctx.done(failed);
  }
}

const visible = (page, sel) => page.locator(sel).first().isVisible();
// TM and IE: the side column shows one part at a time, "now", "journal" or "table" (tm-shell.js)
async function side(page, part) {
  await page.waitForLoadState('networkidle', { timeout: SETTLE_MS });      // the page opens a part itself when it becomes my move
  const b = page.locator(`.tm-side-tabs [data-part="${part}"]`);
  if (await b.isVisible().catch(() => false)) await b.click();
}

// ── checks ────────────────────────────────────────────────────────────────
const MAP = { tm: '#tm-board-canvas', ie: '#ie-board-canvas', pip: '#pip-board-canvas' };

async function checkPanels(page, code, who) {
  await side(page, 'journal');
  const g = M.games[code];
  // players table: one row per faction (plus the moderator); in TM it is folded at the
  // foot of the side column (tm-shell.js), so its text, not what is on screen
  const table = await page.locator('#players-tbody').textContent();
  for (const f of g.factions) assert.match(table.toLowerCase(), new RegExp(f), `players table lists ${f}`);
  // journal
  assert.ok(await visible(page, '#log-section'), 'journal shown');
  assert.ok(await visible(page, '#msg-input'), 'journal message box shown');
  assert.ok(await page.locator('#log-entries > *').count() > 0, 'journal has entries');
  // hand
  assert.ok(await visible(page, '#hand-section'), 'hand section shown');
  if (who === 'admin') {
    assert.ok(await page.locator('#mod-hand-view').count() === 1, 'moderator hand viewer present');
  } else {
    const hand = await api(who, 'GET', `/games/${g.id}/hand`);
    const shown = await page.locator('#hand-section .hand-card').count();
    assert.equal(shown, hand.length, 'cards shown in the hand = the hand the server holds');
  }
  // map, where the game shows one by default
  if (MAP[code]) {
    assert.ok(await visible(page, MAP[code]), `${code} map shown`);
    await page.waitForFunction(sel => !!document.querySelector(`${sel} svg`), MAP[code], { timeout: SETTLE_MS });
    if (code === 'tm' || code === 'ie') {
      // the frame has the map's own proportions: no empty bands at the sides (castle.css, --map-ratio),
      // on a wide and low screen too, where the height limit narrows the map
      const vp = page.viewportSize();
      await page.setViewportSize({ width: 1900, height: 700 });
      await page.waitForTimeout(150);
      const r = await page.evaluate(sel => {
        const svg = document.querySelector(`${sel} svg`), b = svg.getBoundingClientRect();
        const [, , w, h] = svg.getAttribute('viewBox').split(/\s+/).map(Number);
        return { box: b.width / b.height, map: w / h };
      }, MAP[code]);
      assert.ok(Math.abs(r.box - r.map) / r.map < 0.01, `${code}: the map's frame keeps the map's proportions (${r.box.toFixed(3)} vs ${r.map.toFixed(3)})`);
      if (process.env.SHOT_DIR) await page.locator(MAP[code]).screenshot({ path: `${process.env.SHOT_DIR}/map-frame-${code}-${who}.png` });
      await page.setViewportSize(vp);
    }
  }
  assert.equal(await page.locator('#castle-stale-banner').count(), 0, 'no "new version" banner on a current page');
}

// TM: what is chosen in a form and not sent survives the page being drawn again, while it is still
// offered (audit, 26 Dec 2026). A form of its own, in the section the Spring uses, drawn twice.
async function checkTmFormsSurvive(page) {
  // null: the page drew the section itself meanwhile (a refresh of its own), so the try says nothing
  const once = () => page.evaluate(async () => {
    const sec = document.getElementById('tm-spring-section'), was = sec.innerHTML;
    const draw = (opts, max = 9) => { sec.innerHTML = `<select class="e2e-to">${opts.map(o => `<option value="${o}">${o}</option>`).join('')}</select>
      <input type="checkbox" class="e2e-box" value="x"> <input type="radio" name="e2e-r" value="a" checked><input type="radio" name="e2e-r" value="b"> <input type="number" class="e2e-n" value="0" max="${max}">`; };
    const q = (s) => sec.querySelector(s), tick = () => new Promise(f => setTimeout(f, 50));
    const put = (x, k, v) => { x[k] = v; x.dispatchEvent(new Event('input', { bubbles: true })); x.dispatchEvent(new Event('change', { bubbles: true })); };
    const mine = () => !!q('.e2e-to');
    const read = () => [q('.e2e-to').value, q('.e2e-box').checked, q('[name="e2e-r"]:checked').value, q('.e2e-n').value];
    draw(['arevalo', 'toledo', 'zamora']); await tick();
    if (!mine()) return null;
    put(q('.e2e-to'), 'value', 'toledo'); put(q('.e2e-box'), 'checked', true); put(q('[value="b"]'), 'checked', true); put(q('.e2e-n'), 'value', '4');
    draw(['arevalo', 'toledo', 'zamora']); await tick();
    if (!mine()) return null;
    const kept = read();
    draw(['arevalo', 'zamora'], 3); await tick();          // no longer offered: not put back
    if (!mine()) return null;
    const gone = read();
    sec.innerHTML = was;
    return { kept, gone };
  });
  let r = null;
  for (let i = 0; i < 5 && !r; i++) { r = await once(); if (!r) await page.waitForTimeout(500); }
  assert.ok(r, 'TM: the section stays still long enough to try');
  assert.deepEqual(r.kept, ['toledo', true, 'b', '4'], 'TM: a half-filled form survives a redraw');
  assert.deepEqual(r.gone, ['arevalo', true, 'b', '0'], 'TM: only what is still offered comes back');
  // and what was unfolded by hand stays unfolded; what was not, folded
  const folds = await page.evaluate(async () => {
    const host = document.createElement('div'); host.id = 'e2e-folds'; document.getElementById('screen-game').appendChild(host);
    const draw = (n) => { host.innerHTML = `<details><summary>Not now (${n})</summary>a</details><details><summary>Other</summary>b</details>`; };
    const tick = () => new Promise(f => setTimeout(f, 50)), read = () => [...host.children].map(d => d.open);
    draw(3); await tick(); host.querySelector('summary').click(); await tick();
    draw(5); await tick(); const kept = read();
    host.querySelector('summary').click(); await tick(); draw(6); await tick(); const shut = read();
    host.remove();
    return { kept, shut };
  });
  assert.deepEqual(folds, { kept: [true, false], shut: [false, false] }, 'TM: what was unfolded survives a redraw');
}

async function checkChat(page, code, who) {
  await side(page, 'journal');
  const gid = M.games[code].id;
  const text = `e2e ${code} ${who} ${Date.now()}`;
  await page.fill('#msg-input', text);
  await page.click('#msg-send-btn');
  await waitFor(async () => (await logTexts(who, gid)).includes(text), 'the message in the journal (API)');
  await page.locator('#log-entries').getByText(text).first().waitFor({ state: 'attached', timeout: 10000 });
}

// The version guard (backend castle/client_version.py): from inside the page,
// a write with a wrong or missing X-Castle-Client is refused with 409; the
// page's own API module (imported with the URL castle-app.js imports it with,
// so it is the same module instance) still writes.
// My notes and notifications (my-table.js): saved on the server and read back; and a visit reads the
// game once (the live channel's ticket counted as a move and drew it twice, until 26 Dec 2026)
async function checkMyTable(page, code, who) {
  const gid = M.games[code].id, note = `remember (${code})`;
  await page.locator('#my-table:not([hidden]) .mt-note').waitFor({ state: 'attached', timeout: SETTLE_MS });
  await page.evaluate((t) => {
    document.querySelector('#my-table .mt-notes').open = true;
    const n = document.querySelector('#my-table .mt-note');
    n.value = t; n.dispatchEvent(new Event('input', { bubbles: true }));
  }, note);
  await waitFor(async () => (await api(who, 'GET', `/games/${gid}/my-table`)).note === note, `${code}: the note is saved`);
  const reads = [], seen = (r) => { if (new RegExp(`/castle/games/${gid}(\\?|$)`).test(r.url()) && r.resourceType() === 'fetch') reads.push(r.url()); };
  page.on('request', seen);
  await page.reload();
  await settle(page, code, who);
  await page.waitForFunction(() => document.querySelector('#live-dot.is-up'), null, { timeout: SETTLE_MS });
  await page.waitForTimeout(1200);
  page.off('request', seen);
  await page.locator(`#players-tbody .pl-name.is-here[data-uid="${M.users[who].id}"]`).waitFor({ state: 'attached', timeout: SETTLE_MS });
  assert.equal(reads.length, 1, `${code}: a visit reads the game once`);
  assert.equal(await page.locator('.mt-note').inputValue(), note, `${code}: the note is there on coming back`);
}

async function checkStaleGuard(page, ctx, code, who) {
  const gid = M.games[code].id;
  ctx.expected.add(`409 /api/castle/games/${gid}/message`);
  const tag = `${Date.now()}`;
  const r = await page.evaluate(async ({ gid, tag }) => {
    const appSrc = document.querySelector('script[src*="castle-app.js"]').src;
    const appV = new URL(appSrc).searchParams.get('v');
    const code = await (await fetch(appSrc)).text();
    const m = code.match(/from\s+['"](\.\/castle-api\.js\?v=[\w.-]+)['"]/);
    if (!m) return { error: 'castle-app.js does not import castle-api.js?v=…' };
    const { CastleAPI } = await import(new URL(m[1], appSrc).href);
    const post = async (headers) => {
      const res = await fetch(`/api/castle/games/${gid}/message`, {
        method: 'POST', credentials: 'include',
        headers: { 'Content-Type': 'application/json', ...headers },
        body: JSON.stringify({ message: `stale probe ${tag}` }),
      });
      return { status: res.status, body: await res.json().catch(() => null), version: res.headers.get('X-Castle-Version') };
    };
    const wrong = await post({ 'X-Castle-Client': `${appV}-old` });
    const missing = await post({});
    let fresh;
    try { fresh = await CastleAPI.postMessage(gid, `fresh probe ${tag}`); } catch (e) { fresh = { error: e.message }; }
    return { appV, wrong, missing, fresh };
  }, { gid, tag });
  assert.ok(!r.error, r.error);
  for (const [k, res] of [['wrong', r.wrong], ['missing', r.missing]]) {
    assert.equal(res.status, 409, `${k} X-Castle-Client → 409`);
    assert.equal(res.body && res.body.code, 'stale_client', `${k} X-Castle-Client → stale_client`);
    assert.equal(res.version, r.appV, 'the 409 names the current version');
  }
  assert.ok(r.fresh && !r.fresh.error && r.fresh.action_data.text === `fresh probe ${tag}`,
    `the page's own API module writes: ${JSON.stringify(r.fresh).slice(0, 200)}`);
  const texts = await logTexts(who, gid);
  assert.ok(texts.includes(`fresh probe ${tag}`), 'the accepted write is in the journal');
  assert.ok(!texts.includes(`stale probe ${tag}`), 'the refused writes are not');
}

const SERVER_VP = async (who, gid) => Object.fromEntries((await api(who, 'GET', `/games/${gid}`)).players
  .filter(p => p.faction !== 'moderator').map(p => [p.faction, p.current_vp]));
const sameVp = (a, b) => { try { assert.deepEqual(a, b); return true; } catch { return false; } };
// the VP table: inputs where VP are kept by hand, read-only figures where the server keeps them (TM)
const PAGE_VP = page => page.evaluate(() => Object.fromEntries([
  ...[...document.querySelectorAll('#vp-tbody .vp-input')].map(i => [i.dataset.faction, Number(i.value)]),
  ...[...document.querySelectorAll('.vp-ro')].map(i => [i.dataset.faction, Number(i.textContent)])]));

// TM: the VP the page shows are the ones the server stores; then the moderator
// changes who controls a key through the map's own panel (the page saves tm_markers), and
// the server's new VP reach the page.
async function checkTmVpAndMap(page, who) {
  const gid = M.games.tm.id;
  const before = await SERVER_VP(who, gid);
  assert.deepEqual(await PAGE_VP(page), before, 'VP table = server VP');
  // Metz: an independent key at the start; France taking it is one more key for France,
  // plus the 22.3 Metz VP (1), which the server works out from the map.
  const SPACE = 'metz';
  await page.locator(`#tm-board-canvas [data-place="${SPACE}"]`).first().dispatchEvent('click');
  const sel = page.locator('#tm-place-panel #tm-ctl-power');
  await sel.waitFor({ timeout: 10000 });
  await sel.selectOption('france');
  const after = await waitFor(async () => {
    const vp = await SERVER_VP(who, gid);
    return vp.france !== before.france && vp;
  }, 'the server to recount France\'s VP');
  assert.equal(after.france, before.france + 2, 'France +2 VP for Metz (the key and the 22.3 Metz VP)');
  const gv = (await api(who, 'GET', `/games/${gid}`)).game_variables;
  assert.ok(gv.tm_markers.some(m => m.kind === 'control' && m.space === SPACE && m.power === 'france'),
    'the map change is stored');
  // The page's own count (Power Boards & VP summary) follows the map at once...
  const chipVp = async () => Object.fromEntries((await page.evaluate(() =>
    [...document.querySelectorAll('#tm-vp-sum .tm-vp-chip')].map(c => c.innerText.trim())))
    .map(c => { const m = c.match(/(\w+)\s+(-?\d+)$/); return [m[1].toLowerCase(), Number(m[2])]; }));
  assert.deepEqual(await chipVp(), after, 'the page\'s VP summary = server VP');
  // ...and the VP table follows the server at once: the save's answer carries
  // the VP the server worked out (no reload, no ↻ Refresh, focus left as is).
  await waitFor(async () => sameVp(await PAGE_VP(page), after), 'the VP table to show the new VP without a reload');
  await page.locator('#tm-place-panel [data-act="close"]').click();
  await page.click('#refresh-game-btn');
  await waitFor(async () => sameVp(await PAGE_VP(page), after), 'the VP table to keep the new VP after a reload');
  assert.deepEqual(await chipVp(), after, 'the page\'s VP summary = server VP, after the refresh');
  // the resource corrections of the old Settlements & Caravans panel are in the caravan's window
  await openCaravan(page);
  assert.ok(await page.locator('#tm-place-panel [data-colact]').count() > 0, 'the moderator corrects a caravan\'s resource on the map');
  await page.locator('#tm-place-panel [data-act="close"]').click();
}
// An answer that set out before a save and arrives after it: the page must not go back to the state before
// (audit 3: the VP of the table went back to those before the control was changed).
async function checkOldAnswer(page, who) {
  const gid = M.games.tm.id;
  const old = u => new RegExp(`^/api/castle/games/${gid}(/log|/hand)?$`).test(u.pathname);
  const bundle = /\/bundle\?/;                  // one by one, as in a first visit (those of a bundle are asked again after a write)
  const token = /\/sync-token(\?|$)/;          // the live channel does not come to the rescue: it is the drawing that must see it
  for (const back of [false, true]) {        // Metz out of France's hands, and back
    let release, held = 0;
    const gate = new Promise(r => { release = r; });
    const hold = async route => {
      if (route.request().method() !== 'GET') return route.fallback();
      const response = await route.fetch();        // read now...
      held++;
      await gate;                                  // ...and on its way until the save is done
      await route.fulfill({ response }).catch(() => {});
    };
    await page.route(old, hold);
    await page.route(token, r => r.abort());
    await page.route(bundle, r => r.abort());
    const before = await SERVER_VP(who, gid);
    await page.click('#refresh-game-btn');
    await waitFor(async () => held > 0, 'the reload to read the game');
    await page.waitForTimeout(300);
    await page.locator('#tm-board-canvas [data-place="metz"]').first().dispatchEvent('click');
    const sel = page.locator('#tm-place-panel #tm-ctl-power');
    await sel.selectOption(back ? 'france' : await sel.evaluate(n => [...n.options].map(o => o.value).find(v => v !== n.value)));
    // the save's answer gives the table its new VP at once; from then on the old ones may not come back
    await page.waitForFunction((was) => {
      const now = [...document.querySelectorAll('.vp-ro')].map(i => `${i.dataset.faction} ${i.textContent.trim()}`).sort().join(', ');
      if (!now || now === was) return false;
      window._e2eVp = new Set();
      const see = () => { if (!window._e2eVp) return; window._e2eVp.add([...document.querySelectorAll('.vp-ro')].map(i => `${i.dataset.faction} ${i.textContent.trim()}`).sort().join(', ')); requestAnimationFrame(see); };
      see();
      return true;
    }, Object.entries(before).map(([f, v]) => `${f} ${v}`).sort().join(', '), { timeout: 10000 });
    release();
    await page.unroute(old, hold);
    await page.waitForTimeout(1500);
    const seen = await page.evaluate(() => { const x = [...window._e2eVp].filter(Boolean); window._e2eVp = null; return x; });
    assert.equal(seen.length, 1, `once saved, the VP before it never come back: ${seen.join(' | ')}`);
    await page.unroute(token);
    await page.unroute(bundle);
    const after = await SERVER_VP(who, gid);
    assert.notDeepEqual(after, before, 'the save changes the VP');
    await waitFor(async () => sameVp(await PAGE_VP(page), after), 'the page to show the VP after the save');
  }
  await page.locator('#tm-place-panel [data-act="close"]').click();
}
async function openCaravan(page) {
  await page.locator('#tm-board-canvas [data-place="marrakech_caravan"]').first().dispatchEvent('click');
  await page.locator('#tm-place-panel [data-act="close"]').waitFor({ timeout: 10000 });
}

// TM: Combat cards management (17 Dec 2026): the dialog opens, a mode and a condition
// (I defend) are saved, and come back when it opens again.
async function checkTmCombatCardsManagement(page) {
  await side(page, 'table');
  const btn = page.locator('#tm-cc-cfg');
  await btn.waitFor({ timeout: 10000 });
  await btn.click();
  await page.locator('#tm-cc-save').waitFor({ timeout: 10000 });
  assert.equal(await page.locator('#tm-cc-body select[data-mode]').inputValue(), 'ask', 'Combat cards: asked by default');
  await page.locator('#tm-cc-body select[data-mode]').selectOption('held');
  await page.locator('#tm-cc-body [data-radd]').click();
  await page.locator('#tm-cc-body input[data-rside="0"][value="def"]').check();
  await page.locator('#tm-cc-save').click();
  await page.locator('#tm-cc-save').waitFor({ state: 'detached', timeout: 10000 });
  await btn.click();
  await page.locator('#tm-cc-save').waitFor({ timeout: 10000 });
  assert.equal(await page.locator('#tm-cc-body select[data-mode]').inputValue(), 'held', 'Combat cards: the mode was saved');
  assert.ok(await page.locator('#tm-cc-body input[data-rside="0"][value="def"]').isChecked(), 'Combat cards: the condition was saved');
  await page.locator('[data-cancel]').last().click();
  await page.locator('#tm-cc-save').waitFor({ state: 'detached', timeout: 10000 });
}

// TM: Battle orders (22 Dec 2026): the dialog opens, two orders are saved and come back.
// TM dice tray (22 Dec 2026): the last roll in the masthead, as dice; a click lists the last rolls.
async function checkTmDiceTray(page) {
  const tray = page.locator('#tm-dice');
  await tray.waitFor({ timeout: 15000 });
  assert.ok(await tray.locator('.tm-die').count() > 0, 'the dice tray shows dice');
  if (process.env.SHOT_DIR) await page.screenshot({ path: `${process.env.SHOT_DIR}/dice-tray.png`, clip: { x: 0, y: 0, width: 1400, height: 140 } });
  await tray.click();
  await page.locator('.tm-dice-pop').waitFor({ timeout: 5000 });
  assert.ok((await page.locator('.tm-dice-pop').innerText()).includes('Card draw'), 'the last rolls say what they were for');
  if (process.env.SHOT_DIR) await page.screenshot({ path: `${process.env.SHOT_DIR}/dice-pop.png` });
  await page.mouse.click(5, 400);
  await page.locator('.tm-dice-pop').waitFor({ state: 'detached', timeout: 5000 });
}

async function checkTmBattleOrders(page) {
  await side(page, 'table');
  const btn = page.locator('#tm-orders');
  await btn.waitFor({ timeout: 10000 });
  await btn.click();
  await page.locator('#tm-ord-save').waitFor({ timeout: 10000 });
  assert.equal(await page.locator('select[data-ov="charge"]').inputValue(), '', 'Battle orders: none by default');
  await page.locator('select[data-ov="charge"]').selectOption('no_charge');
  await page.locator('select[data-os="charge"]').selectOption('always');
  await page.locator('select[data-ov="intercept"]').selectOption('decline');
  await page.locator('select[data-oc]').selectOption('skip');
  await page.locator('#tm-ord-save').click();
  await page.locator('#tm-ord-save').waitFor({ state: 'detached', timeout: 10000 });
  await btn.click();
  await page.locator('#tm-ord-save').waitFor({ timeout: 10000 });
  assert.equal(await page.locator('select[data-ov="charge"]').inputValue(), 'no_charge', 'Battle orders: the charge was saved');
  assert.equal(await page.locator('select[data-os="charge"]').inputValue(), 'always', 'Battle orders: its scope was saved');
  assert.equal(await page.locator('select[data-ov="intercept"]').inputValue(), 'decline', 'Battle orders: no interception');
  assert.equal(await page.locator('select[data-oc]').inputValue(), 'skip', 'Battle orders: skip the Combat card stop');
  await page.locator('[data-cancel]').last().click();
  await page.locator('#tm-ord-save').waitFor({ state: 'detached', timeout: 10000 });
}

// TM (22 Dec 2026): squadrons clicked onto the Built Naos box are refused by the page, with
// the server's reason, before any "cannot be undone" dialog (the server refused only afterwards).
async function checkTmSquadronsStayOffTheExplorationMap(page) {
  await page.locator('#tm-board-canvas [data-place="denia"]').first().dispatchEvent('click');
  await page.locator('#tm-place-panel [data-act="close"]').waitFor({ timeout: 10000 });
  await page.locator('#tm-place-panel .tm-pick[data-key^="u:spain|ns"]').first().check();
  await page.locator('#tm-move-dest').waitFor({ timeout: 10000 });
  await page.locator('#tm-board-canvas [data-place="built_naos"]').first().dispatchEvent('click');
  await waitFor(async () => (await page.locator('body').innerText()).includes('Not moved: Only Naos move on the Exploration Map'),
    'the page to refuse squadrons into the Built Naos box');
  assert.equal(await page.getByText('This cannot be undone').count(), 0, 'no confirmation for a move that cannot be made');
  await page.locator('#tm-place-panel [data-act="close"]').click();
}

// TM: the moderator acting for a player sees that player's options on the map, not his
// own corrections (the moderator, 17 Dec 2026); back on his own seat they return.
async function checkTmActingForAPlayer(page) {
  const sel = page.locator('#act-as');
  if (!(await sel.count())) return;
  const picker = async () => {
    await page.locator('#tm-board-canvas [data-place="metz"]').first().dispatchEvent('click');
    await page.locator('#tm-place-panel [data-act="close"]').waitFor({ timeout: 10000 });
    const n = await page.locator('#tm-place-panel #tm-ctl-power').count();
    await page.locator('#tm-place-panel [data-act="close"]').click();
    return n;
  };
  await sel.selectOption('spain');
  await page.waitForFunction(() => document.querySelector('#act-as')?.value === 'spain', null, { timeout: 15000 });
  await page.locator('#tm-board-canvas').waitFor({ timeout: 15000 });
  assert.equal(await picker(), 0, 'acting for Spain: no control picker');
  await checkTmCombatCardsManagement(page);
  await checkTmDiceTray(page);
  await checkTmBattleOrders(page);
  await checkTmSquadronsStayOffTheExplorationMap(page);
  await checkFullScreen(page, 'tm');
  await page.locator('#act-as').selectOption('moderator');
  await page.waitForFunction(() => document.querySelector('#act-as')?.value === 'moderator', null, { timeout: 15000 });
  assert.equal(await picker(), 1, 'on his own seat the moderator has the picker');
}

// TM: a new Pope's journal line (its "returned" is a list) once stopped the whole page's drawing;
// and one line that cannot be written costs that line, not the page.
async function checkTmBadJournalLine(page, who) {
  const gid = M.games.tm.id;
  const line = (id, action_data) => ({ id, game_id: gid, turn: 1, user_id: null, user_name: 'test', action_type: 'tm_event',
    action_data, card_instance_id: null, created_at: new Date(Date.now() - 1000).toISOString() });
  const log = new RegExp(`/api/castle/games/${gid}/log(\\?|$)`), bundle = new RegExp(`/api/castle/games/${gid}/bundle(\\?|$)`);
  await page.route(bundle, r => r.fulfill({ json: { __castle_bundle: {} } }));
  await page.route(log, async (route) => {
    const res = await route.fetch();
    const body = await res.json();
    body.push(line(9000001, { nid: 'TM-015', player: 'spain', deactivated: [], returned: ['Perugia', 'Bologna'] }));
    body.push(line(9000002, { nid: 'TM-015', player: 'spain', infl: 5, returned: [], stolen: 7, captured: {}, control: 3 }));
    await route.fulfill({ response: res, json: body });
  });
  await page.reload();
  await settle(page, 'tm', who);
  await page.waitForFunction(() => /Christian control off Perugia, Bologna/.test(document.querySelector('#log-section, #game-log, main, body').textContent),
    null, { timeout: 15000 });
  await page.unroute(log);
  await page.unroute(bundle);
  await page.reload();
  await settle(page, 'tm', who);
}

// The plays of the others, moving on the map (play-anim.js; 26 Dec 2026): a march is drawn with the game's
// own counters, its caption says it, and a click on the map ends it.
async function checkPlayAnim(page, code) {
  const [map, kit, line] = code === 'tm'
    ? ['tm-map.js', 'tmAnimKit', { action_type: 'tm_move', action_data: { from: 'toledo', to: 'segovia', parts: ['2R Castile'] } }]
    : ['ie-map.js', 'ieAnimKit', { action_type: 'ie_move', action_data: { from: 'berlin', to: 'westphalia', units: ['germany_army_1'] } }];
  await page.waitForSelector(`#${code}-board-canvas svg`, { state: 'visible' });
  const seen = await page.evaluate(async ([map, kit, line]) => {
    const url = (f) => performance.getEntriesByType('resource').map(r => r.name).find(n => n.includes(`/js/${f}?`));      // the page's own copy of each module
    const [m, a, d] = await Promise.all([map, 'play-anim.js', 'tm-dice.js'].map(f => import(url(f))));
    const k = m[kit]();
    a.setAnimSpeed('slow');
    const on = a.animate({ code: map.slice(0, 2), lines: [{ sequence_number: 1, ...line }], kit: k, inText: () => [], cardPic: () => '', lineHtml: () => 'A march', dieHtml: d.dieHtml, who: () => 'Someone', color: () => '#123' });
    await new Promise(r => setTimeout(r, 500));
    const out = { on, pics: [...k.root().querySelectorAll('.tm-anim image')].length, said: document.querySelector('.tm-anim-t')?.textContent };
    k.host.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }));
    a.setAnimSpeed('off');                      // the rest of the test is not to be told
    return { ...out, left: document.querySelectorAll('.tm-anim, .tm-anim-box').length };
  }, [map, kit, line]);
  assert.ok(seen.on && seen.pics > 0, `the counters of the march are drawn: ${JSON.stringify(seen)}`);
  assert.deepEqual([seen.said, seen.left], ['A march', 0], 'the caption, and nothing left after a click on the map');
}

// TM (26 and 27 Dec 2026): the odds of a fight: the endpoint answers a player (nothing is being fought here), and the
// page's module draws a row for every way the place ends up (also dice lost with a good end), and what is not counted.
async function checkTmOdds(page, who) {
  assert.deepEqual(await api(who, 'GET', `/games/${M.games.tm.id}/tm/odds`), { odds: [] }, 'no fight, no odds');
  const drawn = await page.evaluate(async () => {
    const m = await import('/castle/static/js/tm-odds.js?v=2');
    const side = (p, dice, units) => ({ player: p, players: [p], powers: [p], dice, units, hits: 1.3, loses: 0.9 });
    const d = document.createElement('div');
    const end = (code, pct, favours, att, def) => ({ code, pct, favours, space: 'metz', lines: [{ att, def, pct }] });
    d.innerHTML = m.fightOddsHtml([{ kind: 'battle', win: 62, tie: 11, better: 88, worse: 12, units: { att: 3, def: 2 }, att: side('spain', 4, 3), def: side('france', 3, 2), charge: [],
      outcomes: [end('relieved', 62, 'att', 2, 0), end('relieved_lost', 26, 'att', 1, 0), end('relief_wiped', 12, 'def', 0, 2)] }],
      { name: (p) => p, me: () => 'spain', place: () => 'Metz', counters: () => '' }, 'move');
    const all = (s) => [...d.querySelectorAll(s)].map(x => x.textContent);
    return { pct: all('.tmo-pct'), say: all('.tmo-say'), left: all('.tmo-out tbody td:nth-child(1)'), tone: [...d.querySelectorAll('.tmo-out')].map(x => x.classList[1]),
      not: all('.tmo-not').join(' '), none: m.fightOddsHtml([], {}, 'now') };
  });
  assert.deepEqual([drawn.pct, drawn.tone, drawn.none], [['62%', '26%', '12%'], ['up', 'up', 'down'], ''], 'one row for each way it can end');
  assert.deepEqual([drawn.say[1], drawn.left], ['You lose the dice, but the siege of Metz is broken', ['3 → 2', '3 → 1', '3 → 0']], 'what each row says');
  assert.match(drawn.not, /interception/, 'the odds say what they do not count');
}

// TM, step 3: a player's page no longer sets control (or edits the board) by hand;
// the panel still opens, without the picker.
async function checkTmPlayerClosed(page) {
  await page.locator('#tm-board-canvas [data-place="metz"]').first().dispatchEvent('click');
  await page.locator('#tm-place-panel [data-act="close"]').waitFor({ timeout: 10000 });
  assert.equal(await page.locator('#tm-place-panel #tm-ctl-power').count(), 0, 'no control picker for a player');
  assert.equal(await page.locator('#tm-place-panel details.tm-add').count(), 0, 'no "Add…" for a player');
  await page.locator('#tm-place-panel [data-act="close"]').click();
  await openCaravan(page);
  assert.equal(await page.locator('#tm-place-panel [data-colact]').count(), 0, 'no resource corrections for a player');
  await page.locator('#tm-place-panel [data-act="close"]').click();
  // the force pool stays readable for a player (17.1): open it, a power's counters listed
  await side(page, 'table');
  await page.locator('#tm-pool > summary').click();
  await page.locator('#tm-pool table tbody tr').first().waitFor({ timeout: 10000 });
  assert.ok(await page.locator('#tm-pool table tbody tr').count() > 0, 'the force pool lists counters');
  await page.locator('#tm-pool > summary').click();
}

// With everything automatic a player reads the lasting events and only the moderator switches one by hand
// (30 Dec 2026): the live channel brings it to the player's page
async function turnDreyfusOn(page, who) {
  if (who === 'admin') {       // the moderator's own switch: found and used in one go, the live channel may be drawing the panel again
    await page.waitForFunction(() => {
      const i = document.querySelector('#ie-effects-panel .ie-eff-input[data-key="dreyfus_affair"]');
      if (!i || i.disabled) return false;
      i.checked = true;
      i.dispatchEvent(new Event('change'));
      return true;
    }, null, { timeout: 20000 });
    return;
  }
  await page.waitForFunction(() => document.querySelector('#ie-effects-panel .ie-eff-input[data-key="dreyfus_affair"]')?.disabled === true,
    null, { timeout: 20000 });
  await api('admin', 'POST', `/games/${M.games.ie.id}/ie/effects`, { key: 'dreyfus_affair', on: true });
}

// IE: the lasting events panel; the moderator turns Dreyfus Affair on by hand and
// the player's page has it (castle/games/ie/effects.py).
async function checkIeEffects(page, who) {
  await side(page, 'now');
  const gid = M.games.ie.id;
  await page.waitForFunction(() => /Machine Guns/.test(document.querySelector('#ie-effects-panel')?.textContent || ''),
    null, { timeout: 20000 });
  await turnDreyfusOn(page, who);
  await page.waitForFunction(() => {
    const i = document.querySelector('#ie-effects-panel .ie-eff-input[data-key="dreyfus_affair"]');
    // out of the panel's "Not in force" (the panel itself is folded at the foot of the side column)
    return i && i.checked && !i.closest('#ie-effects-panel details');
  }, null, { timeout: 20000 });
  const fx = (await api(who, 'GET', `/games/${gid}/ie/effects`)).effects;
  assert.ok(fx.find(e => e.key === 'dreyfus_affair').on, 'IE: Dreyfus Affair in force');
  // what lasts and is no switch is listed too, with none
  const vars = (await api('admin', 'GET', `/games/${gid}`)).game_variables;
  await api('admin', 'PATCH', `/games/${gid}/variables`, { game_variables: { ...vars, dual_monarchy_played: true } });
  await page.click('#refresh-game-btn');
  await page.locator('#ie-effects-panel .ie-eff-force', { hasText: 'The Dual Monarchy' }).waitFor({ state: 'attached', timeout: 20000 });
  await api('admin', 'PATCH', `/games/${gid}/variables`, { game_variables: { ...vars, dual_monarchy_played: false } });
  await api('admin', 'POST', `/games/${gid}/ie/effects`, { key: 'dreyfus_affair', on: false });
}

// IE, the page as TM's (22 Dec 2026): the map first with its tabs, the side column with the
// impulse and the journal; the powers in impulse order in the masthead with who acts now; the
// top bar; the hand as a row of cards; the journal by level and by phase; the dice tray.
async function checkIeShell(page, who) {
  await side(page, 'journal');
  const gid = M.games.ie.id;
  const shot = async (n) => { if (process.env.SHOT_DIR) await page.screenshot({ path: `${process.env.SHOT_DIR}/ie-${who}-${n}.png` }); };
  await page.locator('#tm-shell .tm-shell-main #ie-tabs').waitFor({ timeout: 15000 });
  assert.equal(await page.locator('#tm-shell .tm-shell-side #log-section').count(), 1, 'IE: the journal in the side column');
  // the masthead: six powers in the order of 4.3, the seat's own marked, who acts now
  const names = await page.locator('#tm-pills .tm-pill .tm-pill-name').allInnerTexts();
  assert.deepEqual(names.map(n => n.trim()), ['Germany', 'UK', 'France', 'Austria', 'Russia', 'Ottoman'], 'IE: the powers in impulse order');
  const seq = await api(who, 'GET', `/games/${gid}/ie/seq`);
  const acting = (seq.waiting || {}).who || [];
  await page.waitForFunction((n) => document.querySelectorAll('#tm-pills .tm-pill.is-now').length === n,
    acting.filter(f => f !== 'moderator').length, { timeout: 15000 });
  if (who !== 'admin') {
    assert.equal(await page.locator('#tm-pills .tm-pill.is-me .tm-pill-name').innerText(), 'Germany', 'IE: "you" on the seat\'s power');
    // the top bar says whose move it is
    await page.locator('#tm-waiting-bar:not([hidden])').waitFor({ timeout: 15000 });
    const bar = await page.locator('#tm-waiting-bar').innerText();
    assert.match(bar, acting.includes('germany') ? /Your move/ : /Waiting for/, 'IE: the top bar');
    // the hand as a row of cards
    const hand = await api(who, 'GET', `/games/${gid}/hand`);
    await page.waitForFunction((n) => document.querySelectorAll('#hand-section .tm-dock .tm-dock-card').length === n,
      hand.length, { timeout: 15000 }).catch(() => {});      // the hand may be drawing again (the live channel)
    assert.equal(await page.locator('#hand-section .tm-dock .tm-dock-card').count(), hand.length, 'IE: the hand as a row of cards');
  }
  await shot('page');
  // the journal: three levels, grouped by phase
  await page.locator('#log-section .tmj-levels').waitFor({ timeout: 10000 });
  assert.ok(await page.locator('#log-section .tmj-group').count() > 0, 'IE: the journal in groups');
  assert.match(await page.locator('#log-section .tmj-list').innerText(), /turn 1/i, 'IE: the journal by turn');
  await page.locator('#log-section .tmj-level[data-level="1"]').click();
  await page.waitForFunction(() => document.querySelector('#log-section .tmj-level.is-on')?.dataset.level === '1', null, { timeout: 10000 });
  await page.locator('#log-section .tmj-level[data-level="2"]').click();
  await page.waitForFunction(() => document.querySelector('#log-section .tmj-level.is-on')?.dataset.level === '2', null, { timeout: 10000 });
  // another board, and Escape back to the map
  await page.locator('#ie-tabs .pip-tab[data-tab="mpit"]').click();
  await page.locator('#ie-tabs .tm-back-map:not([hidden])').waitFor({ timeout: 10000 });
  await page.locator('body').press('Escape');
  await page.waitForFunction(() => document.querySelector('#ie-tabs .pip-tab.active')?.dataset.tab === 'map', null, { timeout: 10000 });
  assert.ok(await page.locator('#ie-tabs .tm-back-map').isHidden(), 'IE: on the map, no "Back to map"');
  // the dice tray: a roll of the dice roller shows in the masthead, as dice
  // what is typed and not sent stays when another action draws the journal again
  await side(page, 'journal');
  await page.fill('#msg-input', 'half a mess');
  await page.locator('#log-section').evaluate(n => { n.querySelector('.panel').dataset.old = '1'; });
  await turnDreyfusOn(page, who);
  await page.waitForFunction(() => { const p = document.querySelector('#log-section .panel'); return p && !p.dataset.old; }, null, { timeout: 15000 });
  assert.equal(await page.inputValue('#msg-input'), 'half a mess', 'IE: the message being written stays');
  await page.waitForTimeout(600);        // the page's own reload after its write (400 ms later) draws everything anew
  await page.waitForLoadState('networkidle', { timeout: SETTLE_MS });
  assert.equal(await page.locator('#msg-input').inputValue(), 'half a mess', 'IE: ...also through the reload after the write');
  await page.fill('#msg-input', '');
  await api('admin', 'POST', `/games/${gid}/ie/effects`, { key: 'dreyfus_affair', on: false });
  // the live channel draws the page again for it: a comment filled in at that very moment went to the box
  // being replaced, and the dice rolled without it
  await page.waitForFunction(() => document.querySelector('#ie-effects-panel .ie-eff-input[data-key="dreyfus_affair"]')?.checked === false, null, { timeout: 15000 });
  await page.waitForLoadState('networkidle', { timeout: SETTLE_MS });
  const comment = `e2e tray ${who}`;
  await waitFor(async () => {
    await page.fill('#dice-comment', comment);
    return (await page.inputValue('#dice-comment')) === comment;
  }, 'IE: the comment of the roll written');
  await page.click('#dice-roll-btn');
  await page.waitForFunction((c) => (document.querySelector('#tm-dice')?.innerText || '').includes(c), `E2e tray ${who}`, { timeout: 15000 });
  assert.ok(await page.locator('#tm-dice .tm-die').count() > 0, 'IE: the dice tray shows dice');
  const rolls = (await api(who, 'GET', `/games/${gid}/last-roll`)).rolls;
  assert.equal(rolls[0].groups[0].why, comment, 'IE: the tray\'s roll is the one just made');
  await shot('dice');
  await page.locator('#tm-dice').click();
  await page.locator('.tm-dice-pop').waitFor({ timeout: 5000 });
  await page.mouse.click(5, 400);
  await page.locator('.tm-dice-pop').waitFor({ state: 'detached', timeout: 5000 });
}

// IE-8: the VP tab (ie-vp.js): each power's VP worked out by the server, line by line, against
// its VP track marker; the moderator may set the track to them.
async function checkIeVp(page, who) {
  const gid = M.games.ie.id;
  const v = await api(who, 'GET', `/games/${gid}/ie/vp`);
  assert.ok(v.on && v.powers.germany, 'IE: GET /ie/vp gives the breakdown');
  await page.locator('#ie-tabs .pip-tab[data-tab="vp"]:not([hidden])').click();
  await page.waitForFunction(() => document.querySelectorAll('#ie-vp-body .ie-vp-card').length === 6, null, { timeout: 15000 });
  const ge = await page.locator('#ie-vp-body .ie-vp-card[data-p="germany"]').innerText();
  assert.match(ge, new RegExp(`${v.powers.germany.total} VP`), 'IE: the computed VP on the card');
  assert.match(ge, /VP track on the map/, 'IE: against the VP track');
  const apply = page.locator('#ie-vp-body [data-ie-vp-apply]');
  if (who === 'admin') {
    await apply.click();
    await page.locator('.castle-toasts .castle-toast:not(.is-error)').filter({ hasText: /VP track/ }).first().waitFor({ timeout: 10000 });
  } else {
    assert.equal(await apply.count(), 0, 'IE: only the moderator sets the VP track');
  }
  await page.locator('#ie-tabs .pip-tab[data-tab="map"]').click();
}

// Section 11: IE's Diplomacy waits behind the same Ready gate as TM's (games/ie/negotiation.py).
// The Diplomacy panel shows the negotiation, the seat says Ready from it (its chip turns ✓ and
// the server has it), and once every player but one is Ready the announcements begin in turn
// order: the panel names the current announcer and the table waits for it alone.
async function checkIeReadyGate(page, who) {
  await side(page, 'now');
  const g = M.games.ie, gid = g.id, me = g.player_faction;
  const seat = (f) => `p${g.factions.indexOf(f) + 1}`;
  await page.click('#refresh-game-btn');
  const box = page.locator('#diplomacy-section .neg-box');
  await box.waitFor({ timeout: 20000 }).catch(() => assert.fail('IE: the Diplomacy panel shows the negotiation'));
  assert.match(await box.innerText(), /announcements of card draws, in turn order \(11\.1\), begin once/, 'IE: the negotiation says what follows');
  assert.equal((await api(who, 'GET', `/games/${gid}/ie/seq`)).waiting.who.length, 6, 'IE: the table waits for all six');
  await box.locator('[data-neg-ready="1"]').click();
  await waitFor(async () => (await api(who, 'GET', `/games/${gid}/diplomacy/negotiation`)).ready.includes(me), 'Ready on the server');
  await page.locator('#diplomacy-section .neg-chip.neg-ready').filter({ hasText: 'Germany' }).waitFor({ timeout: 15000 });
  for (const f of g.factions.filter(f => f !== me).slice(0, 4)) {
    await api(seat(f), 'POST', `/games/${gid}/diplomacy/ready?faction=${f}`, { faction: f, ready: true });
  }
  await page.click('#refresh-game-btn');
  await page.locator('#diplomacy-section .diplo-title').filter({ hasText: /Current proposer/ }).waitFor({ timeout: 20000 });
  assert.equal(await page.locator('#diplomacy-section .neg-box').count(), 0, 'IE: the negotiation is over');
  assert.deepEqual((await api(who, 'GET', `/games/${gid}/ie/seq`)).waiting.who, ['germany'], 'IE: the first announcer, alone');
  // the card draws, in sight and with no box of words (2 Jan 2027): nothing to send until there is a card
  const send = page.locator('#diplomacy-section [data-diplo-action="send"]');
  assert.equal(await page.locator('#diplo-text').count(), 0, 'IE: no words in a proposal');
  assert.ok(await send.isDisabled(), 'IE: nothing to send yet');
  await page.fill('#diplo-ie-take', '1');
  assert.ok(await send.isEnabled(), 'IE: a card to draw');
  assert.match(await page.locator('.diplo-say').innerText(), /If UK accepts, it is binding/);
  await page.fill('#diplo-ie-take', '0');
  assert.ok(await send.isDisabled(), 'IE: nothing again');
}

// B-8: the moderator's clocks in IE, with this turn's negotiation time next to them (after
// checkIeReadyGate: the negotiation is over, its time stays).
async function checkIeClocks(page) {
  await side(page, 'table');
  const box = page.locator('#mod-clocks:not([hidden])');
  await box.waitFor({ timeout: 20000 }).catch(() => assert.fail('IE: the moderator sees the clocks'));
  await box.locator('summary').click();
  assert.match(await box.locator('.ie-neg-time').innerText(), /Turn 1's negotiation \(until the players are Ready\)/,
    'IE: the negotiation time next to the clocks');
  assert.match(await box.locator('.ie-neg-time').innerText(), /nothing is cut/, 'IE: shown, never cut');
}

// The whole screen for the table (table-full.js): the map fills the window, nothing scrolls, the bar opens
// another board, the cards and the panel go and come, and the page is as it was after leaving.
async function checkFullScreen(page, code) {
  const q = (s) => page.locator(s);
  await page.evaluate(() => window.castleTableMode());
  await q('#tm-full-bar').waitFor({ timeout: 10000 });
  const svg = q(`#${code}-board-canvas > svg.tm-board-svg`), b = await svg.boundingBox(), w = await page.evaluate(() => [innerWidth, innerHeight, document.documentElement.scrollHeight]);
  assert.ok(b.width > w[0] - 4 && b.height > w[1] - 90, `${code}: the map fills the window (${b.width}×${b.height} of ${w})`);
  assert.ok(w[2] <= w[1] + 1, `${code}: the page does not scroll in full screen`);
  const hand = q('.tm-shell-hand.is-dock');
  assert.ok(await hand.isVisible(), `${code}: the cards are over the map`);
  await page.keyboard.press('c');
  await hand.waitFor({ state: 'hidden', timeout: 5000 });
  await page.keyboard.press('c');
  const side = q('.tm-shell-side'), was = await side.isVisible();
  await q('#tm-full-bar [data-panel]').click();
  assert.equal(await side.isVisible(), !was, `${code}: the panel goes and comes`);
  const board = await q('#tm-full-bar [data-board] option').evaluateAll(o => o.map(x => x.value).filter(v => v !== 'map' && v[0] !== '#')[0]);
  await q('#tm-full-bar [data-board]').selectOption(board);
  await svg.waitFor({ state: 'hidden', timeout: 10000 });
  await q('#tm-full-bar [data-board]').selectOption('map');
  await svg.waitFor({ timeout: 10000 });
  await q('#tm-full-bar [data-out]').click();
  await q('#tm-full-bar').waitFor({ state: 'detached', timeout: 5000 });
  assert.ok(await side.isVisible() && await hand.isVisible(), `${code}: the page as it was`);
}

// The hand offers only what can be played now (sequence_db.hand_options, enforced in a new
// game): each card's buttons are the server's answer; a card with nothing to play is greyed
// and says why. can: whether an ordinary card may be played now.
async function checkIeHandNow(page, who, can) {
  await side(page, 'now');
  const hand = (await api(who, 'GET', `/games/${M.games.ie.id}/hand`)).filter(c => c.deck_type !== 'ng');
  assert.ok(hand.length && hand.every(c => c.ie_play), 'IE: the server says what each card may do');
  const usual = hand.filter(c => !['mandatory', 'response', 'combat'].includes(c.card.card_type));
  assert.ok(usual.length && usual.every(c => (c.ie_play.ops === null) === can), `IE: an ordinary card may ${can ? '' : 'not '}be played now`);
  const want = hand.map(c => `${c.id}:${!!(c.ie_play.ops && c.ie_play.event)}:${c.ie_play.ops ? 0 : 1}`).sort().join(' ');
  const seen = () => page.evaluate(() => [...document.querySelectorAll('#hand-section .tm-dock-card')].map(t => {
    const full = document.querySelector(`#hand-section .tm-dock-full[data-inst-id="${t.dataset.instId}"]`);
    return `${t.dataset.instId}:${t.classList.contains('is-idle')}:${full.querySelectorAll('.ops-btn').length}`;
  }).sort().join(' '));
  await waitFor(async () => (await seen()) === want, 'IE: the hand offers what the server allows', 20000);
  if (!can) {
    const why = page.locator(`#hand-section .tm-dock-full[data-inst-id="${usual[0].id}"]`);
    assert.match(await why.locator('.hand-card-when').textContent(), /one card an impulse/, 'IE: why not now');
    assert.equal(await why.locator('.event-btn').count(), 0, 'IE: no event button either');
    assert.equal(await page.locator('#hand-section .discard-btn, #hand-section .give-btn').count(), 0, 'IE: nothing by hand for a player');
    if (process.env.SHOT_DIR) {
      await page.locator(`#hand-section .tm-dock-card[data-inst-id="${usual[0].id}"]`).click();
      await page.screenshot({ path: `${process.env.SHOT_DIR}/ie-${who}-hand-now.png` });
      await page.keyboard.press('Escape');
    }
  }
}

// IE-2b: the influence actions from the map (ie-influence.js). The Diplomacy closed and
// the player's impulse opened by a card played for its CP (the API), a click on Morocco
// lists "Place influence" with its cost; the click places the marker (the server moves
// it, ie_markers) and the journal says so; the impulse menu has its influence rows.
async function checkIeInfluence(page, who) {
  await side(page, 'now');
  const gid = M.games.ie.id, me = M.games.ie.player_faction;
  for (let i = 0; i < 12; i++) {
    const d = await api('admin', 'GET', `/games/${gid}/diplomacy`);
    if (d.status !== 'active') break;
    const seat = `p${M.games.ie.factions.indexOf(d.current_proposer_faction) + 1}`;   // serve.py: p1.. in order
    await api(seat, 'POST', `/games/${gid}/diplomacy/end-round`);
  }
  // no impulse of mine yet: the one place panel says so, each kind with why not, all of them folded
  await page.click('#refresh-game-btn');
  await checkFullScreen(page, 'ie');
  await checkIeHandNow(page, who, true);
  await page.locator('#ie-tabs .pip-tab[data-tab="map"]').click();
  await page.locator('#ie-board-canvas [data-place="morocco"]').first().dispatchEvent('click');
  await page.locator('.ie-place-panel .ie-acts .ie-acts-head').waitFor({ timeout: 20000 });
  assert.match(await page.locator('.ie-place-panel .ie-acts-head').innerText(), /Not your impulse/, 'IE: the panel says it is not my impulse');
  assert.match(await page.locator('.ie-place-panel .ie-acts-grp[data-grp="influence"]').innerText(), /Not now: \S/, 'IE: why not, in a word');
  const fold = page.locator('.ie-place-panel details.ie-acts-no');
  assert.match(await fold.locator('summary').innerText(), /Not possible here \(\d+\)/, 'IE: what cannot be done, folded');
  await fold.locator('summary').click();
  assert.ok(await fold.locator('li .ie-acts-cp').first().isVisible(), 'IE: each refused option listed, with its cost');
  await page.locator('.ie-place-panel [data-act="close"]').click();
  const hand = (await api(who, 'GET', `/games/${gid}/hand?faction=${me}`))
    .filter(c => c.state === 'in_hand' && !c.card.is_home_card && (c.card.ops_value || 0) > 0
      && !['mandatory', 'response', 'combat'].includes(c.card.card_type))
    // the most CP: with CP left after the placement, the panel's reason below is IE-R9's, not the ledger's
    // (in "enforce" the first refused rule is the one said)
    .sort((a, b) => (b.card.ops_value || 0) - (a.card.ops_value || 0));
  await api(who, 'POST', `/games/${gid}/cards/${hand[0].id}/play?faction=${me}`, { play_type: 'ops' });
  await page.click('#refresh-game-btn');
  await checkIeHandNow(page, who, false);
  await page.locator('#ie-tabs .pip-tab[data-tab="map"]').click();
  await page.locator('#ie-board-canvas [data-place="morocco"]').first().dispatchEvent('click');
  const btn = page.locator('.ie-place-panel .ie-inf-slot button[data-inf*="influence_place"]');
  await btn.first().waitFor({ timeout: 20000 });
  assert.match(await btn.first().innerText(), /Place influence in Morocco · 1 CP/, 'IE: the panel offers influence with its cost');
  assert.ok(await btn.first().isEnabled(), 'IE: influence in an uncontrolled space, in my impulse');
  // no first: nothing is sent, and the button works again
  await btn.first().click();
  await page.locator('.castle-ask [data-no]').click({ timeout: 10000 });
  assert.ok(!(await api(who, 'GET', `/games/${gid}`)).game_variables.ie_markers.some(m => m.type === `${me}_infl` && m.space === 'morocco'), 'IE: a no sends nothing');
  await btn.first().click();
  await sayYes(page, /Place influence in Morocco/);
  await waitFor(async () => (await api(who, 'GET', `/games/${gid}`)).game_variables.ie_markers
    .some(m => m.type === `${me}_infl` && m.space === 'morocco'), 'the influence marker on the server');
  const log = await api(who, 'GET', `/games/${gid}/log`);
  assert.ok(log.some(e => e.action_type === 'ie_influence' && /Morocco/.test(e.action_data.text)), 'IE: one journal line');
  await page.locator('#log-entries').getByText(/placed influence in Morocco/).first().waitFor({ state: 'attached', timeout: 10000 });
  // the panel now says why not: one placement an impulse (IE-R9)
  await page.locator('#ie-board-canvas [data-place="cameroon"]').first().dispatchEvent('click');
  await page.locator('.ie-place-panel .ie-acts-grp[data-grp="influence"]').getByText(/IE-R9/).first().waitFor({ timeout: 20000 });
  // the impulse panel redraws after each write (the live channel): wait for its rows
  await page.locator('.ie-impulse .ie-inf-row').first().waitFor({ timeout: 20000 })
    .catch(() => assert.fail('IE: the impulse menu has its influence rows'));
  await api(who, 'POST', `/games/${gid}/ie/action?faction=${me}`, { kind: 'end_impulse', args: {} });
}

// IE-2a: a build from the map, the TM way. Through the API the Diplomacy ends, the Home
// Cards are kept and Germany plays a card for its CP; then on the page a click on Berlin
// shows in its panel what Germany may build there (the server's verdict), and a click
// recruits: the server puts the army on the map, spends the CP and writes the journal.
async function checkIeBuild(page, who) {
  await side(page, 'now');
  const g = M.games.ie, gid = g.id;
  const seat = (f) => `p${g.factions.indexOf(f) + 1}`;
  for (let i = 0; i < 20; i++) {
    const d = await api('admin', 'GET', `/games/${gid}/diplomacy`);
    if (d.status !== 'active') break;
    await api(seat(d.current_proposer_faction), 'POST', `/games/${gid}/diplomacy/end-round`);
  }
  const menu = (f) => api(seat(f), 'GET', `/games/${gid}/ie/impulse/menu?faction=${f}`);
  const act = (f, o) => api(seat(f), 'POST', `/games/${gid}/ie/action?faction=${f}`, { kind: o.kind, args: o.args });
  for (const f of g.factions) {
    const o = (await menu(f)).options.find(o => o.kind === 'home_card' && o.ok);
    if (o) await act(f, o);
  }
  // the card with the most CP: the build (1 CP) and then checkIeMove's move (1 CP) both within it
  const play = (await menu('germany')).options.filter(o => o.kind === 'play' && o.ok && o.args.use === 'cp')
    .sort((a, b) => (b.cp || 0) - (a.cp || 0))[0];
  assert.ok(play, 'IE: Germany may play a card for its CP');
  await act('germany', play);
  const before = (await api(who, 'GET', `/games/${gid}/ie/seq`)).cp_left;
  await page.reload();
  await settle(page, 'ie', who);
  await page.locator('#ie-board-canvas [data-place="berlin"]').first().dispatchEvent('click');
  const btn = page.locator('.ie-place-panel .ie-build-here .ie-build-do', { hasText: /Recruit Germany 3rd Army \(1 step\) in Berlin · 1 CP/ });
  await btn.first().waitFor({ timeout: 20000 });
  await btn.first().click(); await sayYes(page);
  await waitFor(async () => ((await api(who, 'GET', `/games/${gid}`)).game_variables.ie_markers || [])
    .some(m => m.type === 'germany_army_3' && m.space === 'berlin' && m.face === 1), 'IE: the army recruited on the map (API)');
  assert.equal((await api(who, 'GET', `/games/${gid}/ie/seq`)).cp_left, before - 1, 'IE: 1 CP spent from the impulse');
  const log = await api(who, 'GET', `/games/${gid}/log`);
  assert.ok(log.some(e => e.action_type === 'ie_recruit' && /recruited Germany 3rd Army/.test(e.action_data.text)), 'IE: one journal line');
  // the panel, still open, has the server's new answer: the army is there, a step may go back on it
  await page.locator('.ie-place-panel .ie-build-here .ie-build-do', { hasText: /a step on Germany 3rd Army/ }).first()
    .waitFor({ timeout: 20000 });
}

// The place panel the TM way (ie-place.js; 23 Dec 2026): after checkIeBuild, Germany's impulse is
// open. A click on Prussia (its 2nd Army there) asks the server ONCE (GET /ie/place/actions, not the three routes of
// the moves, the builds and the influence) and shows one panel: one head with the CP left, then
// the groups Move, Build and Influence, each with its actions and their cost.
async function checkIePlacePanel(page) {
  await side(page, 'now');
  const asked = [];
  const seen = (r) => {
    const m = new URL(r.url()).pathname.match(/\/ie\/(place\/actions|place-options|place\/menu|move\/place)$/);
    if (m) asked.push(m[1]);
  };
  if (await page.locator('.ie-place-panel:not(.hidden) [data-act="close"]').count())
    await page.locator('.ie-place-panel:not(.hidden) [data-act="close"]').first().click();
  page.on('request', seen);
  await page.locator('#ie-board-canvas [data-place="prussia"]').first().dispatchEvent('click');
  const acts = page.locator('.ie-place-panel .ie-acts');
  await acts.locator('.ie-acts-grp[data-grp="build"] .ie-build-do').first().waitFor({ timeout: 20000 });
  await page.waitForLoadState('networkidle', { timeout: SETTLE_MS });
  page.off('request', seen);
  assert.deepEqual(asked, ['place/actions'], 'IE: one request for the place panel');
  assert.equal(await acts.count(), 1, 'IE: one actions block in the panel');
  const groups = await acts.locator('.ie-acts-grp').evaluateAll(ns => ns.map(n => n.dataset.grp));
  assert.deepEqual(groups, ['move', 'build', 'influence'], 'IE: the actions grouped, as TM\'s');
  assert.match(await acts.locator('.ie-acts-head').innerText(), /\d+ CP left in your impulse/, 'IE: the CP left, in the head');
  assert.equal((await page.locator('.ie-place-panel:not(.hidden)').innerText()).match(/CP left in your impulse/g).length, 1,
    'IE: the CP left said once, not once per kind');
  assert.match(await acts.locator('.ie-acts-grp[data-grp="build"] .ie-build-do').first().innerText(), /· \d CP$/, 'IE: each action with its cost');
  assert.ok(await acts.locator('.ie-acts-grp[data-grp="move"] .ie-move-mode').count() > 0, 'IE: the moves in the same panel');
  if (process.env.SHOT_DIR) await page.locator('.ie-place-panel:not(.hidden)').screenshot({ path: `${process.env.SHOT_DIR}/ie-place-panel.png` });
  await page.locator('.ie-place-panel:not(.hidden) [data-act="close"]').first().click();
}

// IE, the map in full screen (22 Dec 2026): the "Straits and canals" box (ie-move.js) no longer
// sits on the map. In the page it is open; with the map in full screen (the .map-max fallback, the
// same CSS as the Fullscreen API's) it folds to its head by itself and floats at the top right
// corner, out of the map's flow: the map does not move down. A click on its head opens and folds it.
async function checkIeStraits(page) {
  await side(page, 'now');
  const box = page.locator('#ie-passage');
  await box.waitFor({ timeout: 20000 });
  await page.locator('#ie-passage .ie-passage-body').waitFor({ state: 'visible', timeout: 10000 });
  const canvas = page.locator('#ie-board-canvas');
  const top = async () => (await canvas.boundingBox()).y;
  await page.evaluate(() => { document.getElementById('ie-board-section').classList.add('map-max'); document.body.classList.add('map-max-on'); });
  try {
    await waitFor(async () => (await box.getAttribute('class') || '').includes('is-folded'), 'IE: the straits box folded in full screen');
    assert.equal(await page.locator('#ie-passage .ie-passage-body').isVisible(), false, 'IE: folded, only its head shows');
    const pos = await box.evaluate(n => getComputedStyle(n).position);
    assert.equal(pos, 'absolute', 'IE: in full screen the straits box floats, out of the map\'s flow');
    const b = await box.boundingBox();
    const vw = page.viewportSize().width;
    assert.ok(b.x + b.width > vw - 40 && b.height < 60, `IE: folded at the top right corner (${JSON.stringify(b)})`);
    const folded = await top();
    await page.locator('#ie-passage .ie-passage-head').click();
    await page.locator('#ie-passage .ie-passage-body').waitFor({ state: 'visible', timeout: 10000 });
    assert.ok(Math.abs((await top()) - folded) < 2, 'IE: the open box does not push the map down');
    await page.locator('#ie-passage .ie-passage-head').click();
    await waitFor(async () => !(await page.locator('#ie-passage .ie-passage-body').isVisible()), 'IE: folded again by its head');
  } finally {
    await page.evaluate(() => { document.getElementById('ie-board-section').classList.remove('map-max'); document.body.classList.remove('map-max-on'); });
  }
  await page.locator('#ie-passage .ie-passage-head').click();
  await page.locator('#ie-passage .ie-passage-body').waitFor({ state: 'visible', timeout: 10000 });
  assert.notEqual(await box.evaluate(n => getComputedStyle(n).position), 'absolute', 'IE: in the page the box is in its place');
}

// IE-6: a choice the End Phase (or the sequence) leaves open, answered on the page
// (ie-endphase.js). The Diplomacy of turn 1 closed (the player's checks), Austria has its
// Metternich's Legacy (33.4) to choose; the moderator sees it in the impulse panel and
// answers for Austria (P9): the server allies Austria with the two minors ticked.
async function checkIeEndChoice(page) {
  await side(page, 'now');
  const gid = M.games.ie.id;
  const open = async () => ((await api('admin', 'GET', `/games/${gid}/ie/seq`)).seq.pending || [])
    .filter(p => p.what === 'choice' && p.kind === 'metternich');
  const c = (await open())[0];
  assert.ok(c, 'IE: Metternich\'s Legacy waits for Austria');
  await page.click('#refresh-game-btn');
  const form = page.locator(`.ie-impulse .ie-end-choices form[data-choice="${c.id}"]`);
  await form.waitFor({ timeout: 20000 });
  assert.match(await form.innerText(), /Metternich's Legacy/, 'IE: the choice says what it is');
  assert.equal(await form.locator('input[type="checkbox"]:checked').count(), 2, 'IE: two minors ticked, the default');
  await form.locator('button[type="submit"]').click();
  await waitFor(async () => (await open()).length === 0, 'IE: the choice answered on the server');
  const ms = (await api('admin', 'GET', `/games/${gid}`)).game_variables.ie_markers;
  assert.equal(ms.filter(m => m.type === 'austria_dipl' && m.face === 1).length, 2, 'IE: Austria allied with two minors');
  const log = await api('admin', 'GET', `/games/${gid}/log`);
  assert.ok(log.some(e => e.action_type === 'ie_end_choice' && /Metternich's Legacy/.test(e.action_data.text)), 'IE: one journal line');
  await page.locator('#log-entries').getByText(/Metternich's Legacy \(33\.4\): Austria-Hungary allied/).first().waitFor({ state: 'attached', timeout: 10000 });
}

// IE-4: a move from the map, the TM way (after checkIeBuild: Germany's impulse is open, a
// reduced 3rd Army in Berlin). In Berlin's panel tick the army and press Redeploy: the
// places it may reach light up, from the server. A place it cannot reach (Ireland, an
// island) is refused before anything is sent, with the reason; a click on Prussia asks
// once (it spends CP and is not undone) and moves it: the API shows it there, 1 CP spent
// and the journal line.
async function checkIeMove(page, who) {
  await side(page, 'now');
  const gid = M.games.ie.id;
  const before = (await api(who, 'GET', `/games/${gid}/ie/seq`)).cp_left;
  const mode = page.locator('.ie-place-panel .ie-move-here .ie-move-mode', { hasText: 'Redeploy' });
  if (!(await mode.count())) await page.locator('#ie-board-canvas [data-place="berlin"]').first().dispatchEvent('click');
  await mode.first().waitFor({ timeout: 20000 });
  await page.locator('.ie-place-panel .ie-move-unit[data-type="germany_army_3"]').first().check();
  await mode.first().click();
  await page.locator('.ie-place-panel .ie-move-pending').waitFor({ timeout: 20000 });
  await waitFor(async () => (await page.locator('#ie-board-canvas .tm-target').count()) > 0, 'IE: the destinations lit up');
  assert.match(await page.locator('.ie-place-panel .ie-move-hint').innerText(), /Click where they go/);
  await page.locator('#ie-board-canvas [data-place="ireland"]').first().dispatchEvent('click');
  await page.locator('.castle-toast', { hasText: /No land route joins Berlin to Ireland/ }).first().waitFor({ timeout: 20000 })
    .catch(() => assert.fail('IE: a place out of reach refused, with the reason, before anything is sent'));
  assert.equal(await page.locator('.castle-irrev').count(), 0, 'IE: no confirm for a refused move');
  await page.locator('#ie-board-canvas [data-place="prussia"]').first().dispatchEvent('click');
  await page.locator('.castle-irrev [data-yes]').click({ timeout: 20000 });
  await waitFor(async () => ((await api(who, 'GET', `/games/${gid}`)).game_variables.ie_markers || [])
    .some(m => m.type === 'germany_army_3' && m.space === 'prussia'), 'IE: the army redeployed on the map (API)');
  assert.equal((await api(who, 'GET', `/games/${gid}/ie/seq`)).cp_left, before - 1, 'IE: 1 CP spent from the impulse');
  const log = await api(who, 'GET', `/games/${gid}/log`);
  assert.ok(log.some(e => e.action_type === 'ie_move' && /redeployed Germany 3rd Army from Berlin to Prussia/.test(e.action_data.text)),
    'IE: one journal line');
}

// IE-5a: a war declared from the war panel (ie-war.js), after checkIeMove (Germany's impulse
// open, CP spent: refused by 12.17), in Germany's next impulse. The powers, the aims and the targets come from the server with the POST's
// verdict: Paris, a capital, is refused (with its reason); Alsace-Lorraine is ticked and the war declared. The
// server has the war in its War Aim Step, France's choice open and one journal line; the
// panel shows the war and that France must answer.
async function checkIeWarDeclare(page, who) {
  await side(page, 'now');
  const gid = M.games.ie.id;
  // the impulse has built and moved: a war takes all the CP of the card (12.17), so the panel says why not
  await page.locator('.ie-impulse .ie-war .ie-war-declare-no', { hasText: /All the CP of the card.*12\.17/ }).first().waitFor({ timeout: 20000 });
  const seat = (f) => `p${M.games.ie.factions.indexOf(f) + 1}`;
  const pick = async (f, ok) => {
    const o = (await api(seat(f), 'GET', `/games/${gid}/ie/impulse/menu?faction=${f}`)).options.filter(x => x.ok && ok(x))
      .sort((a, b) => (b.cp || 0) - (a.cp || 0))[0];
    assert.ok(o, `IE: ${f} may do it`);
    return api(seat(f), 'POST', `/games/${gid}/ie/action?faction=${f}`, { kind: o.kind, args: o.args });
  };
  await pick('germany', o => o.kind === 'end_impulse');
  for (let i = 0; i < 6; i++) {                    // round the table, a card each (too many in hand to pass), back to Germany
    const f = ((await api('admin', 'GET', `/games/${gid}/ie/seq`)).seq.impulse || {}).active;
    if (f === 'germany') break;
    await pick(f, o => o.kind === 'play' && o.args.use === 'cp');
    await pick(f, o => o.kind === 'end_impulse');
  }
  await pick('germany', o => o.kind === 'play' && o.args.use === 'cp');
  assert.ok((await api(who, 'GET', `/games/${gid}/ie/seq`)).cp_left >= 1, 'IE: CP left to declare a war');
  await page.click('#refresh-game-btn');
  const form = page.locator('.ie-impulse .ie-war .ie-war-declare');
  await form.waitFor({ timeout: 20000 });
  await form.locator('select.ie-war-defender').selectOption('france');
  await form.locator('select.ie-war-aim').selectOption('conquest');
  const alsace = form.locator('.ie-war-targets label', { hasText: 'Alsace-Lorraine' });
  await alsace.first().waitFor({ timeout: 20000 });
  // "war" in "enforce" (a new game): a capital is refused as a target (13.3.1), still listed with the reason
  const paris = form.locator('.ie-war-targets label', { hasText: /^Paris$/ }).first();
  assert.match(await paris.getAttribute('title'), /capital.*the moderator does it by hand/, 'IE: a capital refused as a target, with the reason');
  assert.ok(await paris.locator('input').isDisabled(), 'IE: the refused target cannot be ticked');
  await alsace.first().locator('input').check();
  await form.locator('button.ie-war-go').click(); await sayYes(page);
  const war = await waitFor(async () => {
    const w = ((await api(who, 'GET', `/games/${gid}/ie/seq`)).seq || {}).war;
    return w && w.stage && w;
  }, 'IE: the war declared on the server');
  assert.equal(war.defender, 'france');
  assert.deepEqual(war.targets, ['alsace_lorraine'], 'IE: the target ticked');
  const log = await api(who, 'GET', `/games/${gid}/log`);
  assert.ok(log.some(e => e.action_type === 'ie_war_declare' && /declares war on France/.test(e.action_data.text)),
    'IE: one journal line');
  await page.locator('.ie-impulse .ie-war-summary', { hasText: /Germany against France/ }).first().waitFor({ timeout: 20000 });
  await page.locator('.ie-impulse .ie-war-stage[data-stage="declared"]').first().waitFor({ timeout: 20000 });
  // (the panel may be drawn once more with the read that follows the declaration)
  await waitFor(async () => /Waiting for: France/.test(await page.locator('.ie-impulse').innerText()), 'IE: the table waits for France', 20000);
}

// IE, a player's hand edit of a control marker (free_edit.py, 5.7): since 23 Dec 2026 a reading
// (question 88), so in "enforce" the server takes it and notes it in the journal, never refuses it;
// the moderator then puts the board back (P9).
async function checkIeHandEdit(page, who) {
  await side(page, 'now');
  const gid = M.games.ie.id, me = M.games.ie.player_faction;
  const gv = async () => (await api(who, 'GET', `/games/${gid}`)).game_variables;
  assert.equal(((await gv()).ie_rules || {}).influence, 'enforce', 'IE: a new game has influence in "enforce"');
  const before = (await gv()).ie_markers;
  await page.click('#refresh-game-btn');
  await page.locator('#ie-tabs .pip-tab[data-tab="map"]').click();
  await page.locator('#ie-board-canvas [data-place="cameroon"]').first().dispatchEvent('click');
  const ctl = page.locator('.ie-place-panel #ie-ctl');
  await ctl.waitFor({ timeout: 20000 });
  const saved = page.waitForResponse(r => /\/variables(\?|$)/.test(new URL(r.url()).pathname + new URL(r.url()).search)
    && r.request().method() === 'PATCH', { timeout: 20000 });
  await ctl.selectOption(me);
  assert.equal((await saved).status(), 200, 'IE: a reading is not refused, even in "enforce"');
  assert.notEqual(JSON.stringify((await gv()).ie_markers), JSON.stringify(before), 'IE: the edit saved on the server');
  const log = await api(who, 'GET', `/games/${gid}/log`);
  assert.ok(log.slice(-5).some(e => e.action_type === 'ie_seq_warning' && /not by hand/.test(e.action_data.warning || '')),
    'IE: the reading noted in the journal');
  // the moderator puts the board back
  const now = (await gv()).ie_markers;
  await api('admin', 'PATCH', `/games/${gid}/variables?faction=moderator`, { game_variables: { ie_markers: before }, base: { ie_markers: now } });
  assert.equal(JSON.stringify((await gv()).ie_markers), JSON.stringify(before), 'IE: the board as it was');
  await page.click('#refresh-game-btn');
}

// IE, from assisted to enforced (23 Dec 2026): in a new game the groups are in "enforce", and a
// player's unequivocal breach is refused: after checkIeInfluence Germany's impulse is over, so
// Germany's card is refused in the impulse panel and by the server, with the same reason and the
// way round it (the moderator does it by hand, P9). The smoke walks one seat's page through every
// panel out of the order of play, and checkIeBuild's recruit is over Germany's manpower (7.2), so the
// moderator then sets "order" and "build" back to "warn" for the rest (the other groups stay).
async function checkIeEnforced(page, who) {
  await side(page, 'now');
  const gid = M.games.ie.id, me = M.games.ie.player_faction;
  const seq = await api(who, 'GET', `/games/${gid}/ie/seq`);
  for (const g of ['order', 'cp', 'influence', 'build', 'move', 'war'])
    assert.equal(seq.rules[g], 'enforce', `IE: a new game has ${g} in "enforce"`);
  assert.notEqual(seq.seq.impulse.active, me, 'IE: not my impulse');
  const play = (await api(who, 'GET', `/games/${gid}/ie/impulse/menu?faction=${me}`)).options.find(o => o.kind === 'play');
  assert.ok(play && !play.ok, 'IE: my card refused out of my impulse');
  assert.match(play.why, /impulse/, 'IE: the reason');
  assert.match(play.why, /the moderator does it by hand$/, 'IE: the way round it (P9)');
  const r = await fetch(`${M.base_url}/api/castle/games/${gid}/ie/action?faction=${me}`, {
    method: 'POST', headers: { Authorization: `Bearer ${M.users[who].token}`, 'Content-Type': 'application/json' },
    body: JSON.stringify({ kind: play.kind, args: play.args }) });
  assert.equal(r.status, 400, 'IE: the server refuses it');
  assert.equal((await r.json()).detail, play.why, 'IE: the menu and the server say the same (P1)');
  // the impulse panel lists it among what cannot be done now, with its reason
  await page.click('#refresh-game-btn');
  const no = page.locator('.ie-impulse details', { hasText: /Not now \(\d+\)/ }).first();
  await no.waitFor({ timeout: 20000 });
  await no.locator('summary').click();
  await no.getByText(/moderator does it by hand/).first().waitFor({ timeout: 10000 });
  await api('admin', 'POST', `/games/${gid}/ie/seq/switch`, { rules: { order: 'warn', build: 'warn' } });
}

// IE-5a, the moderator's page (after checkIeWarDeclare): France's choice in the war panel, its
// answers from the server with the cards of France's own hand; the moderator fights for
// France with the first card offered (P9) and the server takes it out of the hand.
async function checkIeWarAnswer(page) {
  await side(page, 'now');
  const gid = M.games.ie.id;
  const c = ((await api('admin', 'GET', `/games/${gid}/ie/seq`)).seq.pending || []).find(p => p.kind === 'war_defend');
  assert.ok(c, 'IE: France must answer the declaration');
  await page.click('#refresh-game-btn');
  const box = page.locator(`.ie-impulse .ie-war .ie-war-choice[data-choice="${c.id}"]`);
  await box.waitFor({ timeout: 20000 });
  assert.equal(await page.locator(`.ie-impulse .ie-end-choices form[data-choice="${c.id}"]`).count(), 0,
    'IE: a war choice is the war panel\'s only');
  const fight = box.locator('button.btn-primary[data-answer="fight"]');
  assert.ok(await fight.count() > 0, 'IE: a card of France\'s hand to fight with');
  const label = await fight.first().innerText();
  await fight.first().click();
  const w = await waitFor(async () => {
    const st = (await api('admin', 'GET', `/games/${gid}/ie/seq`)).seq;
    return st.war && st.war.primary && st.war.primary.defender === 'france' && st.war;
  }, 'IE: France fights (server)');
  assert.ok(w.cards.france && label.includes(w.cards.france.nid), 'IE: the card played for France\'s budget');
  const log = await api('admin', 'GET', `/games/${gid}/log`);
  assert.ok(log.some(e => e.action_type === 'ie_war_choice' && /France fights with/.test(e.action_data.text)), 'IE: one journal line');
}

// IE-5b: a war's march from the map (ie-war-moves.js), in the game serve.py seeds with the war
// (Germany against France) in its maneuver. In Westphalia's panel the war's own row shows
// Germany's war impulse and budget; tick the army and press March: the places it may reach
// light up, from the server. Champagne (the French 3rd Army and a fort) is refused before
// anything is sent, with the reason; a click on Alsace-Lorraine asks once and marches: the
// API shows the army there, Alsace-Lorraine occupied, 1 war CP spent, France's war impulse
// next, and the journal line.
async function checkIeWar(page) {
  await side(page, 'now');
  const gid = M.games.ie_war.id;
  await page.locator('#ie-board-canvas [data-place="westphalia"]').first().dispatchEvent('click');
  const mode = page.locator('.ie-place-panel .ie-war-here .ie-war-mode', { hasText: 'March' });
  await mode.first().waitFor({ timeout: 20000 });
  assert.match(await page.locator('.ie-place-panel .ie-war-status').innerText(), /Germany's war impulse[\s\S]*war budget 5/);
  // the war's loose ends (war_loose): a belligerent's peacetime moves are refused, with the reason (15.2, H-19)
  await page.locator('.ie-place-panel .ie-acts-grp[data-grp="move"] .ie-acts-why', { hasText: /H-19/ }).first()
    .waitFor({ timeout: 20000 }).catch(() => assert.fail('IE war: the peacetime Move group refused in the maneuver'));
  assert.equal(await page.locator('.ie-place-panel .ie-move-here').count(), 0, 'IE war: no peacetime move buttons');
  await page.locator('.ie-place-panel .ie-war-unit[data-type="germany_army_3"]').first().check();
  await mode.first().click();
  await page.locator('.ie-place-panel .ie-war-pending').waitFor({ timeout: 20000 });
  await waitFor(async () => (await page.locator('#ie-board-canvas .tm-target').count()) > 0, 'IE war: the destinations lit up');
  await page.locator('#ie-board-canvas [data-place="champagne"]').first().dispatchEvent('click');
  await page.locator('.castle-toast', { hasText: /Champagne holds enemy units/ }).first().waitFor({ timeout: 20000 })
    .catch(() => assert.fail('IE war: an enemy space refused, with the reason, before anything is sent'));
  assert.equal(await page.locator('.castle-irrev').count(), 0, 'IE war: no confirm for a refused march');
  await page.locator('#ie-board-canvas [data-place="alsace_lorraine"]').first().dispatchEvent('click');
  await page.locator('.castle-irrev [data-yes]').click({ timeout: 20000 });
  const ms = await waitFor(async () => {
    const m = (await api('p1', 'GET', `/games/${gid}`)).game_variables.ie_markers || [];
    return m.some(x => x.type === 'germany_army_3' && x.space === 'alsace_lorraine') && m;
  }, 'IE war: the army marched on the map (API)');
  assert.ok(ms.some(x => x.type === 'germany_occupied' && x.space === 'alsace_lorraine'), 'IE war: Alsace-Lorraine occupied');
  const war = (await api('p1', 'GET', `/games/${gid}/ie/war`)).war;
  assert.equal(war.budget.germany, 4, 'IE war: 1 war CP spent');
  assert.equal(war.turn_of, 'france', "IE war: France's war impulse next");
  const log = await api('p1', 'GET', `/games/${gid}/log`);
  assert.ok(log.some(e => e.action_type === 'ie_war_move' && /marched Germany 3rd Army from Westphalia to Alsace-Lorraine/.test(e.action_data.text)),
    'IE war: one journal line');
  await page.locator('#log-entries').getByText(/marched Germany 3rd Army from Westphalia to Alsace-Lorraine/).first()
    .waitFor({ state: 'attached', timeout: 20000 });
  // the war budget and initiative counters follow the war (14.3, "war" in ie_auto)
  assert.ok(ms.some(x => x.type === 'germany_wb' && x.space === 'pd.germany.industry.4'), 'IE war: the budget counter on 4');
  assert.ok(ms.some(x => x.type === 'germany_initiative' && x.space === 'initiative.1'), 'IE war: the initiative counter');
  // a negotiated peace's terms from the war panel (15.5, H-32): offered, the server holds them
  const neg = page.locator('.ie-impulse .ie-war .ie-war-negotiate');
  await neg.first().waitFor({ timeout: 20000 });
  await neg.locator('select.ie-war-deal-winner').selectOption('attacker');
  await neg.locator('select.ie-war-deal-options').selectOption('1');
  await neg.locator('input.ie-war-deal-terms').fill('Alsace-Lorraine stays German');
  await neg.locator('button.ie-war-deal-offer').click();
  await sayYes(page);
  const offer = await waitFor(async () => ((await api('p1', 'GET', `/games/${gid}/ie/war`)).war || {}).offer, 'IE war: the offer');
  assert.deepEqual(offer.deal, { winner: 'attacker', options: 1, terms: 'Alsace-Lorraine stays German' }, 'IE war: the terms');
  await page.locator('.ie-impulse .ie-war-offer', { hasText: /Your offer: 1 treaty option for the attacker's side; terms: Alsace-Lorraine stays German/ })
    .first().waitFor({ timeout: 20000 });
  // the treaty option named in the offer (16.1.4): binding, the server applies it at the peace
  const pick = neg.locator('select.ie-war-deal-pick');
  assert.equal(await pick.count(), 1, 'IE war: one list for the one option');
  const named = await pick.locator('option').nth(1).getAttribute('value');
  await pick.selectOption(named);
  await neg.locator('button.ie-war-deal-offer').click();
  await sayYes(page);
  await waitFor(async () => ((((await api('p1', 'GET', `/games/${gid}/ie/war`)).war || {}).offer || {}).deal || {}).picks?.[0] === named,
    'IE war: the offer names its treaty option');
  const accept = (await api('admin', 'GET', `/games/${gid}/ie/war/panel?faction=france`)).negotiate.accept;
  await api('admin', 'POST', `/games/${gid}/ie/action?faction=france`, { kind: accept.kind || 'war_end', args: accept.args });
  // the peace: its army leaves the enemy's space (5.7), and Germany's free moves (17.0) from the map, at no CP
  const leave = ((await api('p1', 'GET', `/games/${gid}/ie/seq`)).seq.pending || []).find(p => p.kind === 'displace' && p.who === 'germany');
  assert.ok(leave, 'IE war: two spaces at the same distance, its owner chooses (5.7)');
  await page.click('#refresh-game-btn');
  await page.locator(`.ie-impulse .ie-end-choices form[data-choice="${leave.id}"] button[type="submit"]`).click({ timeout: 20000 });
  const free = page.locator('.ie-impulse .ie-war .ie-war-choice[data-kind="war_free"]');
  await free.waitFor({ timeout: 20000 });
  assert.match(await free.innerText(), /free redeployment/, 'IE war: the free moves asked of Germany');
  const cp = (await api('p1', 'GET', `/games/${gid}/ie/seq`)).cp_left;
  const at = async () => ((await api('p1', 'GET', `/games/${gid}`)).game_variables.ie_markers || []).find(m => m.type === 'germany_army_3').space;
  const from = await at(), to = from === 'prussia' ? 'berlin' : 'prussia';
  assert.notEqual(from, 'alsace_lorraine', 'IE war: no unit stays in the enemy\'s space');
  await page.locator('#ie-board-canvas [data-place="ireland"]').first().dispatchEvent('click');   // the panel read anew
  await page.locator(`#ie-board-canvas [data-place="${from}"]`).first().dispatchEvent('click');
  await page.locator('.ie-place-panel .ie-move-here .ie-move-free').waitFor({ timeout: 20000 });
  await page.locator('.ie-place-panel .ie-move-unit[data-type="germany_army_3"]').first().check();
  await page.locator('.ie-place-panel .ie-move-here .ie-move-mode', { hasText: 'Redeploy' }).first().click();
  await page.locator('.ie-place-panel .ie-move-pending').waitFor({ timeout: 20000 });
  await waitFor(async () => (await page.locator('#ie-board-canvas .tm-target').count()) > 0, 'IE war: the free redeploy\'s destinations lit up');
  await page.locator(`#ie-board-canvas [data-place="${to}"]`).first().dispatchEvent('click');
  await page.locator('.castle-irrev [data-yes]').click({ timeout: 20000 });
  await waitFor(async () => (await at()) === to, 'IE war: the free redeploy made (API)');
  assert.equal((await api('p1', 'GET', `/games/${gid}/ie/seq`)).cp_left, cp, 'IE war: at no CP');
  await free.locator('button', { hasText: 'Done with my free moves' }).click();
  await sayYes(page);
  await waitFor(async () => !((await api('p1', 'GET', `/games/${gid}/ie/seq`)).seq.pending || [])
    .some(p => p.kind === 'war_free' && p.who === 'germany'), 'IE war: Germany done with its free moves (server)');
  await page.locator('#log-entries').getByText(/Germany has made its free moves \(17\.0\)/).first().waitFor({ state: 'attached', timeout: 20000 });
}

// Militarism (20.1): the army step is asked in the End Phase's choices and the server places it
async function checkIeArmyStep(page) {
  await side(page, 'now');
  const gid = M.games.ie_war.id;
  const armies = async () => ((await api('p1', 'GET', `/games/${gid}`)).game_variables.ie_markers || [])
    .filter(m => /^germany_army_/.test(m.type)).length;
  const form = page.locator('.ie-impulse .ie-end-choices form[data-choice="t1.army_step.germany"]');
  await form.waitFor({ timeout: 20000 });
  assert.match(await form.innerText(), /Your Militarism \(20\.1\): the army step you gain/, 'IE: what is asked');
  const before = await armies();
  const berlin = form.locator('label', { hasText: /in Berlin/ }).locator('input');
  if (await form.locator('select').count()) {
    await form.locator('select').selectOption(await form.locator('option', { hasText: /in Berlin/ }).first().getAttribute('value'));
  } else await berlin.first().check();
  await form.locator('button[type="submit"]').click();
  await waitFor(async () => (await armies()) === before + 1, 'IE: the army step on the map (server)');
  await page.locator('#log-entries').getByText(/Militarism \(20\.1\): recruited .* in Berlin/).first().waitFor({ state: 'attached', timeout: 20000 });
}

// IE-7: the Great War panel (ie-gw.js), in the game serve.py seeds in the Great War's Outbreak.
// The panel shows the Outbreak, the alliances as the server joined them, and the by-hand
// checklist; Germany's choice of its alliance's order is in the choices form (the Entente's is
// not Germany's to see); picking Austria-Hungary first, the server takes it (secret: the
// journal says "(secret)") and the panel goes on waiting for the Entente.
async function checkIeGw(page) {
  await side(page, 'now');
  const gid = M.games.ie_gw.id;
  const panel = page.locator('.ie-impulse .ie-gw');
  await panel.locator('.ie-gw-stage[data-stage="outbreak"]').first().waitFor({ timeout: 20000 });
  assert.match(await panel.locator('.ie-gw-summary').innerText(), /Triple Alliance: Germany, Austria-Hungary/,
    'IE GW: the alliances as the server joined them');
  // 25.5: nobody holds a National Goal yet, so each power draws three and keeps one, in private, before the orders
  const goals = async () => ((await api('admin', 'GET', `/games/${gid}/ie/seq`)).seq.pending || []).filter(p => p.kind === 'ev_card');
  for (let n = 0; n < 40; n++) {
    const all = await goals();
    if (!all.length) break;
    const c = all.find(p => p.who === 'germany') || all[0];
    if (n === 0) {                                    // Germany's first on the page, with its three cards in the list
      const f = page.locator(`.ie-impulse .ie-end-choices form[data-choice="${c.id}"]`);
      await f.locator('.ie-end-card').waitFor({ timeout: 20000 });
      assert.equal(await f.locator('.ie-end-card option').count(), 3, 'IE GW: the three National Goals drawn');
      await f.locator('button[type="submit"]').click();
      await waitFor(async () => !(await goals()).some(p => p.id === c.id), 'IE GW: the National Goal kept (server)');
      continue;
    }
    const cards = (await api('admin', 'GET', `/games/${gid}/ie/impulse/menu?faction=${c.who}`)).event_cards[c.id];
    await api('admin', 'POST', `/games/${gid}/ie/action?faction=${c.who}`,
      { kind: 'end_choice', args: { id: c.id, picks: ['card'], card: cards[0].id } });
  }
  await page.click('#refresh-game-btn');
  const pend = ((await api('p1', 'GET', `/games/${gid}/ie/seq`)).seq.pending || []).filter(p => p.kind === 'gw_order');
  const mine = pend.find(p => p.who === 'germany');
  const theirs = pend.find(p => p.who !== 'germany');
  assert.ok(mine && theirs, 'IE GW: both alliances must give their order');
  assert.equal(await page.locator(`.ie-impulse .ie-end-choices form[data-choice="${theirs.id}"]`).count(), 0,
    "IE GW: the Entente's choice is not Germany's");
  const form = page.locator(`.ie-impulse .ie-end-choices form[data-choice="${mine.id}"]`);
  await form.waitFor({ timeout: 20000 });
  const austria = mine.options.find(o => o.order[0] === 'austria');
  await form.locator(`input[value="${austria.id}"]`).check();
  await form.locator('button[type="submit"]').click();
  await waitFor(async () => ((await api('p1', 'GET', `/games/${gid}/ie/seq`)).seq.gw.chosen || {}).ta,
    'IE GW: the Alliance\'s order taken (server)');
  const log = await api('p1', 'GET', `/games/${gid}/log`);
  const line = log.find(e => e.action_type === 'ie_gw_choice');
  assert.ok(line && /has set the order of its players/.test(line.action_data.text), 'IE GW: one journal line');
  assert.deepEqual(line.action_data.picks, ['(secret)'], 'IE GW: the order stays secret');
  await page.locator('.ie-impulse .ie-gw-summary', { hasText: /Waiting for: the UK/ }).first().waitFor({ timeout: 20000 });
}

// The Great War without hands: once the Outbreak is over the order shows the bonus impulse in its place (25.7.1), a draft
// (27.5.2) asks on the page which units and where and CASTLE places them, and before GW turn 1 a fort may be removed to
// stay after a lost battle (28.2).
async function checkIeGwActions(page) {
  const gid = M.games.ie_gw.id;
  const seq = async () => (await api('admin', 'GET', `/games/${gid}/ie/seq`)).seq;
  const act = (faction, kind, args) => api('admin', 'POST', `/games/${gid}/ie/action?faction=${faction}`, { kind, args });
  for (let i = 0; i < 60; i += 1) {
    const st = await seq();
    const c = (st.pending || []).find(p => p.what === 'choice');
    if (c) { await act(c.who, 'end_choice', { id: c.id, picks: c.default }); continue; }
    if (st.gw.stage === 'maneuver') break;
    await act('germany', 'gw_step', {});
  }
  assert.equal((await seq()).gw.stage, 'maneuver', 'IE GW: the Maneuver Step');
  await page.reload();
  await side(page, 'now');
  const panel = page.locator('.ie-impulse .ie-gw');
  await panel.locator('.ie-gw-stage[data-stage="maneuver"]').first().waitFor({ timeout: 20000 });
  const text = await panel.innerText();
  assert.match(text, /bonus impulse/, 'IE GW: the bonus impulse in the order');
  assert.doesNotMatch(text, /[Bb]y hand/, 'IE GW: nothing by hand');
  assert.equal(await panel.locator('.ie-gw-trench').count(), 0, 'IE GW: no trench form for a player');
  for (let i = 0; i < 6; i += 1) {                    // Austria-Hungary acts first here: the others pass until Germany's impulse
    const turn = (await api('p1', 'GET', `/games/${gid}/ie/war`)).war.turn_of;
    if (turn === 'germany') break;
    await act(turn, 'war_pass', {});
  }
  await panel.locator('.ie-gw-turn', { hasText: /Germany/ }).first().waitFor({ timeout: 20000 });
  const reduced = async () => ((await api('p1', 'GET', `/games/${gid}`)).game_variables.ie_markers || [])
    .filter(m => /^germany_army/.test(m.type) && m.face === 1 && !/\./.test(m.space)).length;
  const was = await reduced();
  await panel.locator('.ie-gw-options button[data-kind="gw_action"]', { hasText: /Draft/ }).click();
  await sayYes(page).catch(() => {});
  for (let i = 0; i < 2; i += 1) {
    const c = await waitFor(async () => ((await seq()).pending || []).find(p => p.kind === 'ev_pick' && p.who === 'germany'
      && (i ? /second unit/ : /first unit/).test(p.msg)), 'IE GW: the draft asks its unit');
    const form = page.locator(`.ie-impulse .ie-end-choices form[data-choice="${c.id}"]`);
    await form.waitFor({ timeout: 20000 });
    const pick = c.options.find(o => /_army_/.test(o.id)).id;
    if (await form.locator('select').count()) await form.locator('select').selectOption(pick);
    else await form.locator(`input[value="${pick}"]`).check();
    await form.locator('button[type="submit"]').click();
  }
  await waitFor(async () => (await reduced()) === was + 2, 'IE GW: two reduced armies drafted');

  // 28.2: a battle Germany has lost in Westphalia, before GW turn 1, with a fort there
  const gv = (await api('p1', 'GET', `/games/${gid}`)).game_variables;
  const ms = gv.ie_markers.filter(m => m.space !== 'westphalia' && m.type !== 'germany_army_7')
    .concat([{ kind: 'piece', type: 'germany_army_7', space: 'westphalia' }, { kind: 'piece', type: 'fort', space: 'westphalia' }]);
  await api('admin', 'PATCH', `/games/${gid}/variables`, { game_variables: { ie_markers: ms, ie_battle: {
    att: 'belgium', dfn: 'westphalia', attacker: 'france', main_defender: 'germany', def_choices: [], step: 'retreat', turn: 1,
    decl: { att: {}, def: {} }, losses: { att: 0, def: 0 }, att_powers: ['france'], def_powers: ['germany'],
    result: { victor: 'att', att: 0, def: 0, decisive: false }, ef_only: { att: false, def: false },
    non_rebel_army: { att: true, def: true }, stand_asked: true } } });
  await page.reload();
  const keep = page.locator('#ie-battle [data-b="keep-fort"]');
  await keep.waitFor({ timeout: 20000 });
  await keep.click();
  await sayYes(page, /Remove the fort and stay/);
  const after = await waitFor(async () => {
    const g = (await api('p1', 'GET', `/games/${gid}`)).game_variables;
    return (!g.ie_battle || g.ie_battle.step === 'done') && g;
  }, 'IE GW: the battle is over');
  const there = after.ie_markers.filter(m => m.space === 'westphalia').map(m => m.type);
  assert.ok(there.includes('germany_army_7') && !there.includes('fort'), 'IE GW: the fort is gone, the army stays');
}

// IE: a response card is asked for in private at its moment, and an event's choice is answered on the page
async function checkIeEvents(page) {
  await side(page, 'now');
  const { id: gid, cards } = M.games.ie_events;
  const seq = () => api('p1', 'GET', `/games/${gid}/ie/seq`);
  const menu = (who, f) => api(who, 'GET', `/games/${gid}/ie/impulse/menu?faction=${f}`);
  const ask = page.locator('.ie-impulse .ie-ev-ask');
  await ask.waitFor({ timeout: 20000 });
  assert.match(await ask.innerText(), /Russia[\s\S]*Cossacks/, 'IE: the moment and the card that answers it');
  assert.ok(!JSON.stringify((await api('p2', 'GET', `/games/${gid}/ie/seq`)).waiting).includes('ussia'), 'IE: nobody else learns what is asked');
  if (process.env.CASTLE_E2E_SHOT) await page.screenshot({ path: `${process.env.CASTLE_E2E_SHOT}/ie-ask.png` });
  await ask.locator('button', { hasText: 'Not now' }).click();
  await waitFor(async () => !(await menu('p1', 'germany')).responses.awaited, 'IE: the question answered (server)');
  await ask.waitFor({ state: 'detached', timeout: 20000 });

  await api('p1', 'POST', `/games/${gid}/cards/${cards['IE-053']}/play?faction=germany`, { play_type: 'event' });
  await page.click('#refresh-game-btn');
  await page.locator('.ie-impulse .ie-ev-now', { hasText: 'Powder Keg' }).waitFor({ timeout: 20000 });
  const c = (await seq()).seq.pending.find(p => p.kind === 'ev_pick' && p.who === 'germany');
  const form = page.locator(`.ie-impulse .ie-end-choices form[data-choice="${c.id}"]`);
  await form.waitFor({ timeout: 20000 });
  await form.locator('input[type="radio"]').first().check();
  if (process.env.CASTLE_E2E_SHOT) await page.screenshot({ path: `${process.env.CASTLE_E2E_SHOT}/ie-event.png` });
  await form.locator('button[type="submit"]').click();
  await waitFor(async () => !((await seq()).seq.pending || []).some(p => p.id === c.id), 'IE: the event\'s choice taken (server)');
  await page.locator('#log-entries').getByText(/Powder Keg/).first().waitFor({ state: 'attached', timeout: 20000 });
  const mode = page.locator('.ie-impulse .ie-ev-mode');
  await mode.locator('summary').click();
  await mode.locator('select').selectOption('always');
  await waitFor(async () => (await menu('p1', 'germany')).responses.mode.mode === 'always', 'IE: how often one is asked (server)');
}

// PIP: add one unit to a stack through the city panel; the map is saved
// whole (never emptied) with the stack one stronger.
async function checkPipMap(page, who) {
  const gid = M.games.pip.id;
  const markers = async () => (await api(who, 'GET', `/games/${gid}`)).game_variables.pip_markers || null;
  const before = await markers();
  await page.fill('#pip-city-search', 'Constantinople');
  await page.locator('#pip-city-results .user-search-item', { hasText: 'Constantinople' }).first().click();
  const plus = page.locator('#pip-city-panel .pip-act[data-act="plus"]').first();
  await plus.waitFor({ timeout: 10000 });
  const row = plus.locator('xpath=ancestor::div[contains(@class,"tm-row")]');
  const label = (await row.locator('.tm-lbl').innerText()).trim();          // e.g. "Byzantium regulars"
  await plus.click();
  const stack = ms => (ms || []).filter(m => m.city === 'constantinople' && m.kind === 'troops');
  const total = ms => stack(ms).reduce((t, m) => t + (m.count || 0), 0);
  const was = before ? total(before) : null;
  const after = await waitFor(async () => {
    const ms = await markers();
    return ms && (was === null ? total(ms) > 0 : total(ms) === was + 1) && ms;
  }, `the map save (${label} +1)`);
  assert.ok(after.length > 50, `the whole map is saved (${after.length} markers), not a part of it`);
  if (before) assert.ok(after.length >= before.length - 5, 'no markers lost');
}

// ── the suite ─────────────────────────────────────────────────────────────
before(async () => {
  M = await startServer();
  browser = await chromium.launch();
});
after(async () => {
  if (browser) await browser.close();
  if (server) server.kill('SIGTERM');
});

// Castles of Sand (beta): the calendar header, the year and the 1110 turn order
async function checkCosCalendar(page) {
  const head = await page.locator('#cos-section').innerText();
  assert.match(head, /Year 1110/i, 'CoS: the calendar shows 1110');
  const order = await page.locator('#cos-section .cos-order li').allInnerTexts();
  assert.deepEqual(order.map(t => t.replace(/^\d+\.\s*/, '')),
    ['Jerusalem', 'Antioch', 'Artoquids', 'Fatimids', 'Byzantium', 'Seljuks'], 'CoS: the 1110 turn order');
  assert.match(await page.locator('#game-detail-meta').innerText(), /Year 1110 · Turn 1\/6/i, 'CoS: the meta line');
  assert.match(head, /Ruling, Dominant and Acting Player start with the first/, 'CoS: no token before the bids are resolved');
  // the map with the 1110 markers the server placed, and the boards' tabs
  await page.waitForSelector('#cos-board-section .cos-piece', { timeout: 20000 });
  assert.ok(await page.locator('#cos-board-section .cos-piece').count() >= 19, 'CoS: the 1110 markers are on the map');
  assert.equal(await page.locator('#cos-board-section [data-cos-tab]').count(), 9, 'CoS: the map, six faction boards, agreements, nobles');
  assert.ok(await page.locator('#cos-board-section .cos-loc').count() === 242, 'CoS: the named locations');
  // the map picture itself is served (its file is versioned: cos-board.json, the map of 17 Dec 2026)
  const mapHref = await page.locator('#cos-board-section svg image').first().getAttribute('href');
  assert.match(mapHref || '', /cos\/map(-sm)?-v20261217\.webp$/, 'CoS: the map of 17 Dec 2026 (religious pool)');
  assert.equal((await page.request.get(new URL(mapHref, page.url()).href)).status(), 200, 'CoS: the map picture loads');
  // the Noble boards: every power's, the minors' too, with the cards, entourage and baggage train of 1110
  await page.locator('#cos-board-section [data-cos-tab]', { hasText: 'Nobles' }).click();
  assert.equal(await page.locator('#cos-nob-tabs [data-nob-tab]').count(), 16, 'CoS: six majors, nine minors and the Holy Warriors');
  assert.match(await page.locator('#cos-extra details.cos-nob summary').first().innerText(),
    /Levant Noble\s*P8\u2003S7\u2003T2\s*Head\s*True Cross\s*Entourage 5 · Baggage train 3 econ/, 'CoS: Jerusalem\'s Head with the True Cross');
  await page.locator('#cos-nob-tabs [data-nob-tab="nobles-aleppo"]').click();
  assert.match(await page.locator('#cos-extra .cos-nob-hand').innerText(), /Aleppo's hand[^]*Faction Head[^]*Faction Regent/, 'CoS: a minor\'s open hand');
  await page.locator('#cos-extra [data-draw=noble]').click();
  await page.waitForSelector('#cos-extra details.cos-nob', { timeout: 20000 });
  await page.locator('#cos-extra details.cos-nob summary').first().click();
  await page.locator('#cos-extra details.cos-nob [data-card]').selectOption({ index: 1 });
  await page.waitForFunction(() => /Head/.test(document.querySelector('#cos-extra details.cos-nob summary')?.innerText || ''), null, { timeout: 20000 });
  await page.locator('#cos-board-section [data-cos-tab]', { hasText: 'Map' }).click();
  // a faction card of the hand goes onto a noble, never as an event
  const fac = page.locator('.hand-card', { hasText: /Faction (Heir|Regent)|Treasurer/ }).first();
  assert.equal(await fac.locator('.cos-noble-btn').count(), 1, 'CoS: a faction card is played on a noble');
  assert.equal(await fac.locator('.event-btn, .ops-btn').count(), 0, 'CoS: a faction card is no event');
  // the year: the New Year's secret bids, the six powers with their CP and council tokens
  await page.waitForSelector('#cos-year-section .cos-year-table', { timeout: 20000 });
  assert.match(await page.locator('#cos-year-section').innerText(), /secret bids/i, 'CoS: the year opens with the bids');
  assert.equal(await page.locator('#cos-year-section .cos-year-table tbody tr').count(), 6, 'CoS: the six powers in the year panel');
  const seats = await page.locator('#players-tbody tr td:first-child').allInnerTexts();
  assert.deepEqual(seats.slice(0, 6).map(t => t.trim()),
    ['1. JERUSALEM', '2. ANTIOCH', '3. ARTOQUIDS', '4. FATIMIDS', '5. BYZANTIUM', '6. SELJUK'],
    'CoS: the Players table follows the turn order, the scenario\'s to begin with');
  assert.equal(await page.locator('#cos-year-section [data-y=bid]').count(), 1, 'CoS: the player can bid');
  // the VP on each board's tracks: Byzantium's 9 positive relations score 4
  await page.locator('#cos-vp-section summary').click();
  const byz = await page.locator('#cos-vp-section tr', { hasText: 'Byzantium' }).innerText();
  assert.match(byz, /9\s*→\s*4/, 'CoS: political VP counted from the Relationship Board');
  // dice and battles: the server rolls the game's own dice
  await page.locator('#cos-battle-section > details > summary').click();
  await page.selectOption('#cos-dice-kind', 'combat');
  await page.click('#cos-dice-roll');
  await page.waitForFunction(() => /\S/.test(document.querySelector('#cos-dice-out')?.textContent || ''), null, { timeout: 20000 });
  assert.match(await page.locator('#cos-dice-out').innerText(), /^(sword|skull|blank|V|G|H|P|M)$/, 'CoS: a combat die face');
  // a stack's speed: rolled by the server, hidden from the mover
  // the section may be drawn again (closed) by the refresh that follows the dice: open it until it stays open
  for (let i = 0; i < 4 && !(await page.locator('#cos-mv-roll').isVisible()); i++) {
    if (!(await page.locator('#cos-mv-stack').isVisible())) await page.locator('#cos-move-section summary').click();
    await page.waitForTimeout(300);
  }
  await page.fill('#cos-mv-stack', 'Baldwin I');
  await page.click('#cos-mv-roll');
  await page.waitForSelector('.cos-move-mine', { timeout: 20000 });
  const mv = await page.locator('.cos-move-mine').first().innerText();
  assert.match(mv, /kept by Antioch/, 'CoS: the next player keeps the speed');
  assert.match(mv, /0 MP spent/, 'CoS: the move starts with nothing spent');
  assert.doesNotMatch(mv, /MP left/, 'CoS: the mover does not see the speed');
  // control read from the printed blocks: Jerusalem's Local Trade as the map stands
  await page.waitForSelector('#cos-control-section details', { timeout: 20000 });
  await page.locator('#cos-control-section summary').first().click();
  const ctl = await page.locator('#cos-control-section tr', { hasText: 'Byzantium' }).innerText();
  assert.match(ctl, /^Byzantium\s+68\s+27\b/, 'CoS: Byzantium holds 68 locations, 27 regional centres');
  assert.match(await page.locator('#cos-ctl-trade').innerText(), /Collect 7 econ/, 'CoS: Jerusalem\'s Local Trade (4 of its capital DV, and 5 halved by its Feudal Economy)');
  // six devastation in one click on Jerusalem: all six count against its Local Trade
  await page.fill('#cos-loc-search', 'Jerusalem');
  await page.locator('#cos-loc-results [data-loc="jerusalem"]').click();
  await page.locator('#cos-pal-filter').fill('devastation');
  await page.locator('#cos-pal-grid [data-pid="devastation"]').click();
  await page.fill('#cos-pick-n', '6');
  await page.locator('#cos-pick-n').dispatchEvent('change');
  await page.locator('#cos-board-section circle.cos-loc', { has: page.locator('title', { hasText: /^Jerusalem$/ }) })
    .click({ force: true });
  await page.waitForFunction(() => /Collect 4 econ/.test(document.querySelector('#cos-ctl-trade')?.textContent || ''),
    null, { timeout: 20000 });
  await page.locator('#cos-selbar [data-act=cancel]').click();
  // the Relationship Board: 15 rows of powers, Jerusalem and Tripoli allied at +2
  await page.locator('#cos-rel-details > summary').click();
  await page.waitForSelector('#cos-rel-table td[data-a]', { timeout: 20000 });
  assert.equal(await page.locator('#cos-rel-table tbody tr').count(), 15, 'CoS: the powers on the Relationship Board');
  const jt = page.locator('#cos-rel-table td[data-a="jerusalem"][data-b="tripoli"]');
  assert.match(await jt.innerText(), /^\+2\s*A/, 'CoS: Jerusalem and Tripoli, +2 and allied');
  await jt.click();
  await page.waitForSelector('#cos-rel-cell:not([hidden]) .cos-rel-eff', { timeout: 20000 });
  assert.match(await page.locator('#cos-rel-cell').innerText(), /No harm allowed \(allies\)/, 'CoS: what the relation means');
}

// The turn's three tokens (30 Dec 2026): "Next" beside the Ruling and the Acting Player, "PASS"
// beside the Dominant Player, who alone ends the Action Phase, and only with the Acting token.
async function checkCosTokens(t, page) {
  const gid = M.games.cos.id;
  const g = () => api('p1', 'GET', `/games/${gid}`);
  const cos = async () => (await g()).game_variables.cos;
  const year = (who, faction, body) => api(who, 'POST', `/games/${gid}/cos/year?faction=${faction}`, body);
  const seats = (await g()).players.filter(p => p.faction !== 'moderator' && p.status === 'confirmed');
  const who = f => Object.keys(M.users).find(u => M.users[u].id === seats.find(p => p.faction === f)?.user_id);
  for (const p of seats) {
    const offers = ((await cos()).offers || {})[p.faction] || [];
    if (offers.length) await api(who(p.faction), 'POST', `/games/${gid}/cos/keep-offer?faction=${p.faction}`, { keep: offers[0] });
  }
  for (const p of seats) await year(who(p.faction), p.faction, { action: 'bid', n: 0 });
  for (let c = await cos(); c.stage === 'order'; c = await cos()) {
    const f = c.picks.queue.find(x => !c.picks.done.includes(x));
    await year(who(f), f, { action: 'pick' });
  }
  for (const p of seats) {
    const hand = await api(who(p.faction), 'GET', `/games/${gid}/hand?faction=${p.faction}`);
    await year(who(p.faction), p.faction, { action: 'main', card: (hand.find(i => i.deck_type === 'main' && !/Rarity:[^\n]*Mandatory/.test(i.card.description || '')) || hand.find(i => i.deck_type === 'main')).id });
  }
  let c = await cos();
  const dom = c.dominant;
  const row = name => page.locator('#cos-section .cos-tokens li', { has: page.locator('.cos-holder', { hasText: name }) });
  await row('Dominant Player').waitFor({ timeout: 20000 });
  assert.equal(await row('Ruling Player').locator('[data-cos-pass]').innerText(), 'Next');
  assert.ok(await row('Dominant Player').locator('[data-cos-pass=pass]').isDisabled(), 'CoS: no PASS before the Main Event is revealed');
  // 1110's Genoese are in Active Events with 3 turns left; an event there may be put on a noble (31 Dec 2026)
  const genoese = Object.values((await g()).game_variables.cos_timers || {});
  assert.deepEqual(genoese.map(x => [x.name, x.left]), [['Genoese Assistance Available', 3]], 'CoS: the timer of 1110');
  await page.locator('.cos-on-noble').first().click();
  await page.locator('#cos-nob-to').waitFor({ timeout: 10000 });
  await page.locator('dialog[open], [role=dialog]').filter({ has: page.locator('#cos-nob-to') }).getByRole('button', { name: /cancel|close|✕/i }).first().click();
  const other = c.order.find(f => f !== dom && who(f) !== who(dom));
  await year(who(other), other, { action: 'cp', n: 20, why: 'smoke' });
  await year(who(dom), dom, { action: 'reveal' });
  // the players with 20 CP are asked first whether they neutralize it (31 Dec 2026): one lets it be on
  // their own page, or the moderator goes on without the answer
  c = await cos();
  const asked = (c.event.ask || []).filter(f => c.cp[f] >= 20);
  assert.equal(asked.includes(other), !c.event.mandatory, 'CoS: who has 20 CP is asked, unless the event is mandatory');
  if (asked.length) {
    const goOn = page.locator('#cos-year-section [data-y=go_on]');
    await goOn.waitFor({ timeout: 20000 });
    assert.ok(await row('Acting Player').locator('[data-cos-pass]').isDisabled(), 'CoS: the turn waits for the answer');
    if (process.env.COS_SHOTS) {
      await page.locator('#cos-year-section').screenshot({ path: `${process.env.COS_SHOTS}/ask-mod.png` });
      await onPage(t, who(other), 'cos', async (ctx) => {
        await ctx.page.locator('.cos-year-ask').waitFor({ timeout: 20000 });
        await ctx.page.locator('#cos-year-section').screenshot({ path: `${process.env.COS_SHOTS}/ask.png` });
      });
    }
    await goOn.click();
  }
  await page.waitForFunction(() => !document.querySelector('#cos-section [data-cos-pass=pass]')?.disabled, null, { timeout: 20000 });
  assert.equal(await row('Acting Player').locator('[data-cos-pass]').innerText(), 'Next');
  if (process.env.COS_SHOTS) {
    await page.locator('#cos-section').screenshot({ path: `${process.env.COS_SHOTS}/tokens.png` });
    await page.locator('#cos-board-section [data-cos-tab]', { hasText: 'Nobles' }).click();
    await page.waitForTimeout(500);
    await page.locator('#cos-board-section').screenshot({ path: `${process.env.COS_SHOTS}/nobles.png` });
  }
  // a council, on its player's own page: 2 CP for the first token, which goes on a minor power;
  // the Acting token stays till Next (31 Dec 2026)
  await onPage(t, who(dom), 'cos', async (ctx) => {
    const year2 = ctx.page.locator('#cos-year-section');
    await ctx.page.selectOption('#active-faction-select, #faction-select', dom).catch(() => {});
    const had = (await cos()).cp[dom];
    const call = year2.locator('.cos-year-council');
    await call.waitFor({ timeout: 20000 });
    assert.match(await call.innerText(), /Call a council \(2 CP\)/, 'CoS: the first council costs 2 CP');
    const minor = await ctx.page.locator('#cos-council-on').inputValue();
    if (process.env.COS_SHOTS) await year2.screenshot({ path: `${process.env.COS_SHOTS}/council.png` });
    await call.locator('[data-act=civic]').click();
    c = await waitFor(async () => { const x = await cos(); return x.acted && x; }, 'the council to be called');
    assert.ok(minor && c.active === dom && c.cp[dom] === had - 2 && c.council_on[dom].civic === minor, 'CoS: the token is on the minor power');
    await ctx.page.waitForFunction(() => /Council tokens on the minor powers/.test(document.querySelector('#cos-year-section')?.textContent || ''), null, { timeout: 20000 });
    assert.equal(await call.count(), 0, 'CoS: one council each time');
    if (process.env.COS_SHOTS) await year2.screenshot({ path: `${process.env.COS_SHOTS}/council2.png` });
  });
  const cp = (await cos()).cp[dom];
  await row('Acting Player').locator('[data-cos-pass]').click();
  c = await waitFor(async () => { const x = await cos(); return (seats.length < 2 ? x : x.active !== dom && x); }, 'the Acting Player token to move');
  assert.ok(c.stage === 'player' && c.cp[dom] === cp, 'CoS: Next is not a pass');
  while ((c = await cos()).active !== dom) await year(who(c.active), c.active, { action: 'next' });
  await page.waitForFunction(() => { const b = document.querySelector('#cos-section [data-cos-pass=pass]'); return b && !b.disabled; }, null, { timeout: 20000 });
  await page.locator('#cos-section [data-cos-pass=pass]').click();
  await waitFor(async () => (await cos()).stage === 'interim', 'the Interim after the PASS');
}

describe('ie war', () => {
  test('ie: a war\'s march from the map (IE-5b)', async (t) => {
    await onPage(t, 'p1', 'ie_war', async (ctx) => { await checkIeWar(ctx.page); await checkIeArmyStep(ctx.page); });
  });
});

// The moderator sees whom the table waits for (never the cards), and may close the question.
async function checkIeWindowModerator(page) {
  await side(page, 'now');
  const w = page.locator('.ie-impulse .ie-ev-window');
  await w.waitFor({ timeout: 20000 });
  const text = await w.innerText();
  assert.ok(/Germany/.test(text) && !/Cossacks/.test(text), `IE: the moderator reads who is asked, never the card: ${text}`);
  assert.equal(await w.locator('button').count(), 1, 'IE: the moderator may close the question');
}

describe('ie events', () => {
  test('ie: the moderator sees whom a response card is asked of', async (t) => {
    await onPage(t, 'admin', 'ie_events', async (ctx) => { await checkIeWindowModerator(ctx.page); });
  });
  test('ie: a response card asked for in private, and an event\'s choice', async (t) => {
    await onPage(t, 'p1', 'ie_events', async (ctx) => { await checkIeEvents(ctx.page); });
  });
});

// 29.2: Germany chooses for the Triple Alliance in the Colonial War; Austria may ask to choose with it, and give it back.
async function checkIeGwSay(page) {
  await side(page, 'now');
  const b = page.locator('.ie-impulse .ie-gw-options button[data-kind=gw_say]');
  await b.waitFor({ timeout: 20000 });
  assert.match(await b.innerText(), /choose together with your alliance's leader/, 'IE GW: an ally may ask for a say');
  if (process.env.GW_SHOT) await page.locator('.ie-impulse .ie-gw').screenshot({ path: process.env.GW_SHOT });
  await b.click();
  await page.locator('.ie-impulse .ie-gw-options button[data-kind=gw_say]', { hasText: /leave the choices to your alliance's leader/ }).waitFor({ timeout: 20000 });
  const gw = (await api('admin', 'GET', `/games/${M.games.ie_gw.id}/ie/seq`)).seq.gw;
  assert.deepEqual(gw.say, ['austria'], 'IE GW: the say is kept (server)');
}

describe('ie great war', () => {
  test('ie: an ally asks for a say in the Colonial War', async (t) => {
    await onPage(t, 'p4', 'ie_gw', async (ctx) => { await checkIeGwSay(ctx.page); });
  });
  test('ie: the Great War panel and an Outbreak choice (IE-7)', async (t) => {
    await onPage(t, 'p1', 'ie_gw', async (ctx) => { await checkIeGw(ctx.page); await checkIeGwActions(ctx.page); });
  });
});

for (const code of ['vq', 'tm', 'ie', 'pip', 'cos']) {
  describe(code, () => {
    test(`${code}: a player's page loads, writes, and refuses a stale client`, async (t) => {
      const who = M.games[code].player;
      await onPage(t, who, code, async (ctx) => {
        await checkPanels(ctx.page, code, who);
        await checkChat(ctx.page, code, who);
        await checkMyTable(ctx.page, code, who);
        if (code === 'tm') await checkTmPlayerClosed(ctx.page);
        if (code === 'tm') await checkTmOdds(ctx.page, who);
        if (['tm', 'ie'].includes(code)) await checkPlayAnim(ctx.page, code);
        if (code === 'tm') await checkTmFormsSurvive(ctx.page);
        if (code === 'tm') await checkTmBadJournalLine(ctx.page, who);
        if (code === 'vq') await checkUnreadHand(ctx.page, code);
        if (code === 'pip') await checkPipMap(ctx.page, who);
        if (code === 'cos') await checkCosCalendar(ctx.page);
        if (code === 'ie') await checkIeEffects(ctx.page, who);
        if (code === 'ie') await checkIeShell(ctx.page, who);
        if (code === 'ie') await checkIeVp(ctx.page, who);
        if (code === 'ie') await checkIeReadyGate(ctx.page, who);
        if (code === 'ie') await checkIeInfluence(ctx.page, who);
        if (code === 'ie') await checkIeEnforced(ctx.page, who);
        if (code === 'ie') await checkIeBuild(ctx.page, who);
        if (code === 'ie') await checkIePlacePanel(ctx.page);
        if (code === 'ie') await checkIeStraits(ctx.page);
        if (code === 'ie') await checkIeMove(ctx.page, who);
        if (code === 'ie') await checkIeHandEdit(ctx.page, who);
        if (code === 'ie') await checkIeCardPictures(ctx.page);
        if (code === 'ie') await checkIeWarDeclare(ctx.page, who);
        await checkStaleGuard(ctx.page, ctx, code, who);
      });
    });
    test(`${code}: the moderator's page loads and writes`, async (t) => {
      await onPage(t, 'admin', code, async (ctx) => {
        await checkPanels(ctx.page, code, 'admin');
        await checkChat(ctx.page, code, 'admin');
        if (code === 'tm') await checkTmVpAndMap(ctx.page, 'admin');     // step 3: the map's corrections are the moderator's
        if (code === 'tm') await checkOldAnswer(ctx.page, 'admin');
        if (code === 'tm') await checkTmActingForAPlayer(ctx.page);
        if (code === 'ie') await checkIeShell(ctx.page, 'admin');
        if (code === 'ie') await checkIeClocks(ctx.page);
        if (code === 'ie') await checkIeVp(ctx.page, 'admin');
        if (code === 'ie') await checkIeEndChoice(ctx.page);
        if (code === 'ie') await checkIeWarAnswer(ctx.page);
        if (code === 'cos') await checkCosTokens(t, ctx.page);
      });
    });
  });
}

// IE without the sequence of play (a table's feedback, 29 Dec 2026): the Now tab says what there is
// to know, the discard pile opens from the hand, the last line of the journal is on top, beside the
// message box, and the hand's bar covers nothing of the map.
test('ie_events: a game without the sequence of play', async (t) => {
  const g = M.games.ie_events;
  await api('admin', 'POST', `/games/${g.id}/ie/seq/switch`, { on: false });
  for (const n of ['first line', 'last line']) await api('p2', 'POST', `/games/${g.id}/message`, { message: n });
  const ctx = await openGame(t, 'p1', 'ie_events');
  let failed = true;
  try {
    const page = ctx.page;
    await side(page, 'now');
    const box = page.locator('#tm-now .ie-free-now');
    await box.waitFor({ timeout: SETTLE_MS });
    assert.match(await box.innerText(), /Turn 1[\s\S]*Still in the turn: Germany, UK/);
    await box.locator('[data-go="journal"]').click();
    await page.locator('#msg-input').waitFor({ timeout: 10000 });
    const lines = await page.locator('#log-section .tmj-group.is-current .log-entry').allInnerTexts();
    const at = (x) => lines.findIndex(l => l.includes(x));
    assert.ok(at('last line') === 0 && at('first line') > 0, `newest first: ${lines.join(' | ').slice(0, 300)}`);
    await page.locator('#hand-discard-btn').click();
    await page.getByText(/^Discard Pile \(\d+\)/).waitFor({ timeout: 10000 });
    await page.keyboard.press('Escape');
    await page.locator('#close-pile').waitFor({ state: 'detached', timeout: 5000 });
    for (const [w, h] of [[1400, 1000], [1366, 650], [1101, 700]]) {
      await page.setViewportSize({ width: w, height: h });
      await page.evaluate(() => scrollTo(0, 0));
      await page.waitForFunction(() => document.querySelector('#ie-board-canvas svg').getBoundingClientRect().bottom
        <= document.querySelector('.tm-shell-hand').getBoundingClientRect().top + 1, null, { timeout: 5000 });
    }
    // a phone lying down (the player's photo): the map in the first screen, nothing floating over it when
    // the page scrolls, the bar at the side and the journal beside the map
    await page.setViewportSize({ width: 830, height: 262 });
    await page.evaluate(() => { document.querySelector('#tm-phone-nav [data-sheet=""]').click(); scrollTo(0, 0); });
    const box4 = (q) => page.locator(q).first().evaluate(n => { const r = n.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom].map(Math.round); });
    const [l, top] = await box4('#ie-board-canvas svg');
    assert.ok(top < 200, `the map begins in the first screen (${top})`);
    const nav = await box4('#tm-phone-nav');
    assert.deepEqual([nav[1], nav[2], nav[3]], [0, 830, 262], 'the bar at the side, as tall as the window');
    await page.evaluate(() => scrollTo(0, 250));
    await page.waitForFunction(() => scrollY > 200, null, { timeout: 5000 });
    const seen = await page.evaluate((x) => [20, 60, 100, 140].map(y => !!document.elementFromPoint(x + 40, y)?.closest('#ie-board-canvas')), l);
    assert.deepEqual(seen, [true, true, true, true], 'only the map where the map is');
    await page.locator('#tm-phone-nav [data-sheet="journal"]').click();
    const sheet = await box4('.tm-side-journal');
    assert.ok(sheet[0] > l + 100 && sheet[1] === 0 && sheet[3] === 262 && sheet[2] <= nav[0] + 1, `the journal beside the map: ${sheet}`);
    assert.deepEqual(ctx.problems, [], 'the page reported errors');
    failed = false;
  } finally { await ctx.done(failed); }
});

// The languages (static/js/i18n.js): the page in Spanish and in Chinese, with what the players wrote,
// their names and the values of the lists as they were.
describe('languages', { concurrency: true }, () => {
  for (const [lang, mine, dice] of [['es', 'Mis partidas', '¡Tirar!'], ['zh', '我的对局', '掷骰']]) {
    test(`tm in ${lang}: translated, names and messages left alone`, async (t) => {
      const text = `The deck and the hand (${lang})`;
      await api('p2', 'POST', `/games/${M.games.tm.id}/message`, { message: text });
      const ctx = await openGame(t, 'p1', 'tm');
      let failed = true;
      try {
        const values = () => ctx.page.evaluate(() => [...document.querySelectorAll('select:not([data-lang-pick]) option')].map(o => o.value).join('|'));
        const before = await values();
        await ctx.page.evaluate(l => localStorage.setItem('his_lang', l), lang);
        await ctx.page.reload();
        await settle(ctx.page, 'tm', 'p1');
        await ctx.page.waitForFunction(m => document.body.textContent.includes(m), mine, { timeout: SETTLE_MS });
        await ctx.page.waitForFunction(x => document.querySelector('#log-entries')?.textContent.includes(x), text, { timeout: SETTLE_MS });
        assert.match(await ctx.page.locator('#players-tbody').textContent(), /p2 Test/);
        assert.equal(await values(), before, 'the values the page sends are the English ones');
        assert.ok((await ctx.page.locator('body').textContent()).includes(dice));
        await ctx.page.waitForLoadState('networkidle', { timeout: SETTLE_MS });
        assert.deepEqual(ctx.problems, [], 'the page reported errors');
        failed = false;
      } finally { await ctx.done(failed); }
    });
  }
});
