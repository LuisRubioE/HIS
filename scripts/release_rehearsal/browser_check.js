// Release rehearsal, browser check: open each game as each seat in Chromium
// (Playwright), against the NEW code on the copy. Fails a page on an uncaught
// error, a server error from the API, or the game screen reporting "Error".
//
//   node browser_check.js <jobs.json> <result.json>
//
// jobs.json: {"base": "http://127.0.0.1:8792", "concurrency": 3,
//             "jobs": [{"game_id", "seat", "faction", "token", "screenshot"}]}
// The page logs in with the seat's token (the his_session cookie, and the
// castle_token the SPA keeps in localStorage). It only reads: the SPA writes
// nothing on load, and every request it makes is recorded in the result.
const fs = require('fs');
const { chromium } = require('playwright');

const [jobsPath, outPath] = process.argv.slice(2);
const cfg = JSON.parse(fs.readFileSync(jobsPath, 'utf8'));
const base = cfg.base.replace(/\/$/, '');
const host = new URL(base).hostname;

async function runJob(browser, job) {
  const res = { game_id: job.game_id, seat: job.seat, faction: job.faction, ok: false,
                page_errors: [], console_errors: [], api_errors: [], requests: [], writes: [] };
  const ctx = await browser.newContext({ viewport: { width: 1400, height: 1000 } });
  await ctx.addCookies([{ name: 'his_session', value: job.token, domain: host, path: '/' }]);
  await ctx.addInitScript((t) => { try { localStorage.setItem('castle_token', t); } catch (e) {} }, job.token);
  const page = await ctx.newPage();
  page.on('pageerror', (e) => res.page_errors.push(String(e && e.stack || e).slice(0, 800)));
  page.on('console', (m) => { if (m.type() === 'error') res.console_errors.push(m.text().slice(0, 400)); });
  page.on('response', (r) => {
    const u = new URL(r.url());
    if (!u.pathname.startsWith('/api/')) return;
    const m = r.request().method();
    const entry = `${m} ${u.pathname}${u.search}`;
    res.requests.push(`${entry} -> ${r.status()}`);
    if (m !== 'GET') {
      // What the page saved: the top-level keys of the body (game_variables keys spelled out)
      let what = '';
      try {
        const b = JSON.parse(r.request().postData() || '{}');
        what = Object.keys(b).map(k => (k === 'game_variables' || k === 'base') && b[k] && typeof b[k] === 'object'
          ? `${k}{${Object.keys(b[k]).join(',')}}` : k).join(' ');
      } catch (e) { what = '?'; }
      res.writes.push(`${entry} [${what}] -> ${r.status()}`);
    }
    if (r.status() >= 500) res.api_errors.push(`${entry} -> ${r.status()}`);
  });
  page.on('dialog', (d) => { res.console_errors.push(`dialog: ${d.message().slice(0, 200)}`); d.dismiss().catch(() => {}); });
  const t0 = Date.now();
  try {
    await page.goto(`${base}/castle/games/${job.game_id}`, { waitUntil: 'domcontentloaded', timeout: 60000 });
    // A user with more than one seat in the game is asked which one: pick this seat.
    const deadline = Date.now() + 45000;
    let title = '';
    while (Date.now() < deadline) {
      const pick = await page.$(`.overlay button[data-f="${job.faction}"]`);
      if (pick) { await pick.click(); }
      title = (await page.textContent('#game-detail-title').catch(() => '')) || '';
      if (title && title !== 'Loading…') break;
      await page.waitForTimeout(250);
    }
    res.title = title;
    await page.waitForLoadState('networkidle', { timeout: 20000 }).catch(() => {});
    await page.waitForTimeout(1500);   // panels that render after their own fetch (TM map, PIP board)
    res.meta = (await page.textContent('#game-detail-meta').catch(() => '')) || '';
    if (job.screenshot) await page.screenshot({ path: job.screenshot, fullPage: true });
    res.loaded = !!title && title !== 'Loading…' && title !== 'Error';
    res.ok = res.loaded && res.page_errors.length === 0 && res.api_errors.length === 0;
  } catch (e) {
    res.page_errors.push(`navigation: ${String(e).slice(0, 400)}`);
  }
  res.ms = Date.now() - t0;
  await ctx.close();
  return res;
}

(async () => {
  const browser = await chromium.launch();
  const queue = cfg.jobs.slice();
  const results = [];
  const workers = Array.from({ length: Math.max(1, cfg.concurrency || 3) }, async () => {
    while (queue.length) {
      const job = queue.shift();
      results.push(await runJob(browser, job));
    }
  });
  await Promise.all(workers);
  await browser.close();
  results.sort((a, b) => (a.game_id - b.game_id) || String(a.seat).localeCompare(String(b.seat)));
  fs.writeFileSync(outPath, JSON.stringify(results, null, 1));
})().catch((e) => { console.error(e); process.exit(2); });
