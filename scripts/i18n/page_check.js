// What a player still sees in English, on real pages: every game's page, the lists and the hub.
//   PYTHON=... node scripts/i18n/page_check.js [es|zh|pseudo] [DIR for screenshots]
// "pseudo" puts every known text between ⟦ ⟧ instead of translating it: what shows none is a text the
// extractor or i18n.js misses. Prints, per page: the share of the words translated, script errors, the time spent.
'use strict';
const fs = require('fs'), path = require('path'), { spawn } = require('child_process');
const { chromium } = require('playwright'), L = require('./lib.js');
const [lang = 'pseudo', dir] = process.argv.slice(2), ROOT = path.join(__dirname, '../..'), pseudo = lang === 'pseudo';
const port = 8800 + Math.floor(process.pid % 90), man = path.join(require('os').tmpdir(), `i18n-${port}.json`);
const sleep = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  try { fs.unlinkSync(man); } catch {}
  const srv = spawn(process.env.PYTHON || 'python3', [path.join(ROOT, 'e2e/castle/serve.py'), '--port', port, '--manifest', man], { cwd: path.join(ROOT, 'e2e/castle'), stdio: 'ignore' });
  let M; for (let i = 0; i < 120 && !M; i++) { await sleep(500); try { M = JSON.parse(fs.readFileSync(man)); if (!(await fetch(M.base_url + '/health')).ok) M = null; } catch { M = null; } }
  if (!M) { srv.kill(); throw new Error('the test server did not start: is PYTHON the one with the backend installed?'); }
  const browser = await chromium.launch();
  const pages = [...Object.keys(M.games).flatMap(g => [[`${g} player`, `/castle/games/${M.games[g].id}`, 'p1'], [`${g} moderator`, `/castle/games/${M.games[g].id}`, 'admin']]),
    ...['', 'all', 'manifest', 'new'].map(p => [`castle/${p}`, `/castle/${p}`, 'admin']), ...['ranking', 'games', 'tournaments', 'stats', 'achievements', 'help', 'links', 'profile', 'lobby', 'admin'].map(p => [`hub/${p}`, '/' + p, 'admin'])];
  const left = {}, rows = [];
  const one = async ([name, url, who]) => {
    const ctx = await browser.newContext({ viewport: { width: 1400, height: 1000 } }), errors = [];
    await ctx.addCookies([{ name: 'his_session', value: M.users[who].token, url: M.base_url }]);
    await ctx.addInitScript(([l, t]) => { localStorage.setItem('his_lang', l); localStorage.setItem('his_token', t); }, [pseudo ? 'es' : lang, M.users[who].token]);      // (the hub reads the token)
    const page = await ctx.newPage(); page.on('pageerror', e => errors.push(e.message)); page.on('console', m => /i18n:/.test(m.text()) && errors.push(m.text()));
    if (pseudo) await page.route('**/static/i18n/**', r => { const sc = /(\w[\w-]*)\.json/.exec(r.request().url())[1];
      return r.fulfill({ json: L.SCOPES.includes(sc) ? Object.fromEntries(L.source(sc).map(k => [k, `⟦${k}⟧`])) : {} }); });
    await page.goto(M.base_url + url); await page.waitForLoadState('networkidle').catch(() => {}); await sleep(2500);
    const texts = await page.evaluate(() => {
      const out = [], w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
      while (w.nextNode()) { const n = w.currentNode, e = n.parentElement; if (!e || e.closest('script,style,textarea,[translate=no],.log-note,svg') || !/[A-Za-z]{2}/.test(n.data)) continue;
        if (e.closest('[hidden]') || !e.getClientRects().length) continue; const b = e.closest('p,li,td,th,button,option,label,h1,h2,h3,h4,summary,div') || e; out.push([n.data.trim(), /⟦/.test(b.textContent)]); }
      return out;
    });
    const words = s => (s.match(/[A-Za-z]{2,}/g) || []).length; let all = 0, ok = 0;
    for (const [t, m] of texts) { const n = words(t); all += n; if (pseudo ? m : false) ok += n; else { const k = t.slice(0, 160); (left[k] ||= new Set()).add(name); } }
    if (dir) { fs.mkdirSync(dir, { recursive: true }); await page.screenshot({ path: path.join(dir, `${lang}-${name.replace(/\W+/g, '_')}.png`) }); }
    rows.push(`${name.padEnd(20)} ${String(all).padStart(6)} words ${pseudo ? Math.round(100 * ok / (all || 1)) + '% known' : ''} ${errors.length ? 'ERRORS ' + errors.slice(0, 2).join(' | ') : ''}`);
    await ctx.close();
  };
  const q = pages.slice(); await Promise.all([1, 2, 3, 4].map(async () => { while (q.length) { const p = q.shift(); try { await one(p); } catch (e) { rows.push(`${p[0]} FAILED ${e.message.split('\n')[0]}`); } } }));
  console.log(rows.sort().join('\n'));
  fs.writeFileSync(path.join(dir || require('os').tmpdir(), `left-${lang}.json`), JSON.stringify(Object.entries(left).map(([k, v]) => [k, [...v].join(', ')]), null, 0).replace(/\],\[/g, '],\n['));
  await browser.close(); srv.kill();
})().catch(e => { console.error(e); process.exit(1); });
