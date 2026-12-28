// Sets the words of each job over its cleaned picture. Called by build.py: node render.js <folder> <fonts folder> <es|zh> <chinese fonts>
const fs = require('fs'), path = require('path');
const { chromium } = require('playwright');
const [dir, fonts, lang, cjk] = process.argv.slice(2);
const zh = lang === 'zh', HOST = 'http://fonts.test/';
const jobs = JSON.parse(fs.readFileSync(path.join(dir, 'jobs.json'), 'utf8'));
const face = [['400', 'normal'], ['400', 'italic'], ['600', 'normal']].flatMap(([w, s]) => ['latin', 'latin-ext'].map((r) =>
  `@font-face{font-family:G;font-weight:${w};font-style:${s};src:url(data:font/woff2;base64,${fs.readFileSync(path.join(fonts, `eb-garamond-${r}-${w}-${s}.woff2`)).toString('base64')});${r === 'latin-ext' ? 'unicode-range:U+0100-02FF,U+1E00-1EFF' : zh ? 'unicode-range:U+0020-007E,U+00A0-00FF,U+2013' : ''}}`)).join('')
  + (zh ? ['400', '700'].map((w) => fs.readFileSync(path.join(cjk, 'noto-serif-sc', `chinese-simplified-${w}.css`), 'utf8').replace(/unicode-range:[^;]+;/g, '').replace(/url\(\.\/([^)]+)\)/g, (_, f) => `url(${HOST}${f})`)).join('') : '');
const HOME_INK = { 5: 'linear-gradient(90deg,#2a2013 49.5%,#fff 49.5%)', 6: '#1d1814', 9: '#1d1814' };     // the strips one reads in black
const INK = { mandatory: '#c0262b', response: '#2a3f94', cp: '#9c3a33' };
const css = `${face}*{margin:0;box-sizing:border-box}body{width:560px;height:784px;position:relative;font-family:G,serif;color:#1d1814;overflow:hidden;font-kerning:normal}
img{position:absolute;inset:0}b{font-weight:600}
.cap{position:absolute;right:64px;top:37px;font-size:19px;line-height:24px;white-space:nowrap}
.ban{position:absolute;right:75px;top:71px;height:42px;line-height:42px;font-weight:600;color:#fff;letter-spacing:.055em;font-size:32px;white-space:nowrap}
.rib{position:absolute;left:47px;width:82px;top:150px;text-align:center;font-weight:600;font-size:17px;line-height:21.5px}.rib b{display:block;font-size:26px;line-height:32px}
.plq{position:absolute;left:62px;width:436px;display:flex;align-items:center;justify-content:center;font-weight:600;color:#fff;font-size:34px;white-space:nowrap}
.txt{position:absolute;left:48px;width:464px;text-align:center}
.t{font-weight:600;line-height:1.08;margin-bottom:.32em;text-wrap:balance}.x{hyphens:manual;text-wrap:pretty}.x p{margin:0}.or{font-weight:600}.red{color:#c0262b;font-style:italic;text-wrap:balance}
${zh ? `body{font-family:G,'Noto Serif SC',serif}b,.t,.or,.ban,.plq,.rib{font-weight:700}.red{font-style:normal}.x{text-align:center;line-break:strict}.rib{font-size:19px;line-height:25px;padding:0 14px}.rib b{margin:2px -14px 0}.ban{letter-spacing:.3em;padding-left:.3em}` : ''}`;
(async () => {
  const b = await chromium.launch(); const rep = [];
  const work = async (list) => {
    const pg = await b.newPage({ viewport: { width: 560, height: 784 } });
    if (zh) await pg.route(`${HOST}**`, (r) => r.fulfill({ path: path.join(cjk, 'noto-serif-sc', new URL(r.request().url()).pathname), contentType: 'font/woff2', headers: { 'access-control-allow-origin': '*' } }));
    for (const j of list) {
      const pic = fs.readFileSync(path.join(dir, `${j.n}.png`)).toString('base64');
      const top = j.plaque ? j.plaque[1] + 10 : j.cut + 6;
      await pg.setContent(`<style>${css}</style><img src="data:image/png;base64,${pic}">
<div class="cap" style="${j.strip ? `right:${560 - j.strip[0] + 3}px` : ''}">${j.caption}</div>${j.banner ? `<div class="ban" style="right:${560 - j.strip[0] + 11}px;top:${j.strip[1]}px;height:${j.strip[2] - j.strip[1]}px;line-height:${j.strip[2] - j.strip[1]}px">${j.banner}</div>` : ''}
${j.ribbon ? `<div class="rib">${j.ribbon}</div>` : ''}
${j.plaque ? `<div class="plq" style="top:${j.plaque[0]}px;height:${j.plaque[1] - j.plaque[0]}px"><span style="${/gradient/.test(HOME_INK[j.home] || '') ? `background:${HOME_INK[j.home]};-webkit-background-clip:text;color:transparent` : j.home ? `color:${HOME_INK[j.home] || '#fff'}` : ''}">${j.title}</span></div>` : ''}
<div class="txt" style="top:${top}px">${j.plaque ? '' : `<div class="t" style="color:${INK[j.kind] || '#1d1814'}">${j.title}</div>`}<div class="x">${j.body}</div></div>`);
      const r = await pg.evaluate(async ({ top, zh, home }) => {
        await document.fonts.ready;
        const q = (s) => document.querySelector(s);
        const cap = q('.cap'); for (let s = home ? 20 : 24; cap.innerHTML && (cap.style.fontSize = s + 'px', cap.offsetWidth > 205); s -= .5);
        const p = q('.plq span'); if (p) for (let s = 34; (p.style.fontSize = s + 'px', p.offsetWidth > 372); s -= .5);
        const t = q('.t'), x = q('.x'), box = q('.txt'); const max = 742 - top; let ts = 0;
        if (t) { // one line when it fits at a decent size, else two
          t.style.whiteSpace = 'nowrap'; t.style.display = 'inline-block';
          for (ts = 31; ts >= 25 && (t.style.fontSize = ts + 'px', t.offsetWidth > 464); ts -= .5);
          t.style.whiteSpace = ''; t.style.display = '';
          if (ts < 25) { ts = 28; t.style.fontSize = '28px'; }
        }
        let s = 25; for (; s > 12; s -= .25) { x.style.fontSize = s + 'px'; x.style.lineHeight = zh ? 1.42 : s > 21 ? 1.3 : s > 17 ? 1.24 : 1.18; if (box.offsetHeight <= max) break; }
        // Chinese: no paragraph ends in a line of one or two characters, as long as it takes no more lines
        if (zh) for (const p of x.children) {
          const last = () => { const g = document.createRange(); g.selectNodeContents(p); const rs = [...g.getClientRects()], y = Math.max(...rs.map((q) => q.bottom)); const l = rs.filter((q) => y - q.bottom < 8); return Math.max(...l.map((q) => q.right)) - Math.min(...l.map((q) => q.left)); };
          const h = p.offsetHeight; let k = 0;
          if (h > s * 2) while (last() < s * 4.5 && k < 50) { k += 4; p.style.padding = `0 ${k}px`; if (p.offsetHeight > h) { p.style.padding = `0 ${k - 4}px`; break; } }
        }
        // short texts breathe: some of the space left goes between the title and the text
        const left = max - box.offsetHeight; if (t && left > 20) t.style.marginBottom = Math.min(.32 * ts + left * .3, 26) + 'px';
        return { ts, s, h: box.offsetHeight, max };
      }, { top, zh, home: !!j.home });
      rep.push([j.n, r.ts, r.s, r.max - r.h]);
      await pg.screenshot({ path: path.join(dir, `${j.n}.out.png`) });
    }
  };
  await Promise.all([0, 1, 2, 3].map((k) => work(jobs.filter((_, i) => i % 4 === k))));
  await b.close();
  rep.sort((x, y) => x[2] - y[2]); console.log('smallest text:', rep.slice(0, 12).map((r) => `${r[0]}:${r[2]}px`).join(' '));
})();
