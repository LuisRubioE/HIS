// The FAQ of rules, cards and board for a game's author, from its Markdown to a PDF:
//   node scripts/faq/build.js docs/faq/TM_FAQ_es.md OUT.pdf
// Source: "# title / ## subtitle / fecha: / versión:", then "# section", "## subsection", "### question",
// "@ references | confirmar" (or "| autor": the author has answered), "R: answer", "P: why". New rulings go at the end of their section, so the numbers
// already quoted by somebody stay the same; "### -" is a question withdrawn, which keeps its number.
const fs = require('fs'), { chromium } = require('playwright');
const [src, out] = process.argv.slice(2);
const esc = s => s.replace(/[&<>]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]));
const md = s => esc(s).replace(/\*([^*]+)\*/g, '<i>$1</i>');
const meta = {}, secs = [];
let sec = null, q = null;
for (const l of fs.readFileSync(src, 'utf8').split('\n')) {
  let m;
  if (!l.trim() || l.startsWith('%')) continue;
  if ((m = l.match(/^(fecha|versión): (.*)/))) meta[m[1]] = m[2];
  else if ((m = l.match(/^# (.*)/))) { if (!meta.title) meta.title = m[1]; else { secs.push(sec = { t: m[1], items: [], rows: [] }); q = null; } }
  else if ((m = l.match(/^## (.*)/))) { if (!sec) meta.sub = m[1]; else sec.items.push({ h: m[1] }); }
  else if ((m = l.match(/^### (.*)/))) sec.items.push(q = { q: m[1] });
  else if ((m = l.match(/^@ (.*?)(?: \| (confirmar|autor))?$/))) { q.ref = m[1]; q.ask = m[2] === 'confirmar'; q.done = m[2] === 'autor'; }
  else if ((m = l.match(/^R: (.*)/))) q.r = m[1];
  else if ((m = l.match(/^P: (.*)/))) q.p = m[1];
  else if ((m = l.match(/^> (.*)/))) sec.note = m[1];
  else if (l.startsWith('|')) { if (!/^\|-/.test(l)) sec.rows.push(l.split('|').slice(1, -1).map(s => s.trim())); }
  else throw new Error('Line not understood: ' + l);
}
let total = 0; const ask = [];
secs.forEach((s, i) => { let n = 0; s.n = i + 1; s.items.forEach(x => { if (x.q === '-') n++; else if (x.q) { x.n = `${s.n}.${++n}`; total++; if (!x.r || !x.ref) throw new Error('No answer or reference: ' + x.q); if (x.ask) ask.push(x); } }); });
const open = secs.find(s => /abiertas/.test(s.t)), done = secs.flatMap(s => s.items).filter(x => x.done).length;
secs.forEach(s => { s.items = s.items.filter(x => x.q !== '-'); });
const item = x => x.h ? `<h3>${md(x.h)}</h3>` : `<article id="q${x.n}"><div class="n">${x.n}</div><div><h4>${md(x.q)}</h4>
  <p class="ref">${md(x.ref.replace(/^\w/, c => c.toUpperCase()))}${x.ask ? ' <b>Por confirmar</b>' : x.done ? ' <b class="ok">Respondida por el autor</b>' : ''}</p><p>${md(x.r)}</p>${x.p ? `<p class="why"><b>Por qué.</b> ${md(x.p)}</p>` : ''}</div></article>`;
const html = `<!doctype html><html lang="es"><meta charset="utf-8"><title>${meta.title}. ${meta.sub}</title><style>
  @page { size: A4; margin: 17mm 18mm 16mm }
  body { font: 10.3pt/1.45 "Liberation Serif", Georgia, serif; color: #1d1a16; margin: 0 }
  h1 { font-size: 30pt; margin: 0; color: #7a1f1f; line-height: 1.1 } .sub { font-size: 15pt; margin: 4pt 0 2pt } .date { color: #6b6257; margin: 0 0 14pt }
  h2 { font-size: 16pt; color: #7a1f1f; border-bottom: 1.2pt solid #c9a45c; padding-bottom: 3pt; margin: 22pt 0 8pt; break-after: avoid }
  h3 { font-size: 12pt; margin: 14pt 0 4pt; color: #5a4a2c; break-after: avoid }
  article { display: grid; grid-template-columns: 11mm 1fr; break-inside: avoid; margin: 0 0 9pt } .n { font-weight: bold; color: #7a1f1f; font-size: 10pt; padding-top: .6pt }
  h4 { font-size: 10.8pt; margin: 0 } article p { margin: 2pt 0 0 } .ref { font: 8.2pt/1.4 "Liberation Sans", sans-serif; color: #6b6257 }
  .ref b { background: #f3e2b8; color: #5b3d00; padding: .5pt 4pt; border-radius: 2pt; margin-left: 4pt } .ref b.ok { background: #dfe9d3; color: #2f4a1b } .why { color: #4b443b; font-size: 9.7pt }
  .toc { columns: 2; column-gap: 10mm; padding: 0; margin: 6pt 0 0; list-style: none } .toc li { margin: 0 0 3pt; break-inside: avoid } a { color: inherit; text-decoration: none }
  .box { border: .8pt solid #c9a45c; background: #fdf8ec; padding: 8pt 11pt; margin: 14pt 0 } .box h5 { margin: 0 0 4pt; font-size: 11.5pt; color: #7a1f1f } .box ol { margin: 0; padding: 0; list-style: none; font-size: 9.6pt }
  .box li { display: grid; grid-template-columns: 11mm 1fr; margin: 0 0 2pt } table { border-collapse: collapse; width: 100%; font-size: 9.3pt } th { text-align: left; background: #f6ecd2 } th, td { border: .6pt solid #cdbb94; padding: 3.5pt 5pt; vertical-align: top } tr { break-inside: avoid } td:first-child { width: 27% }
</style><h1>${meta.title}</h1><p class="sub">${meta.sub}</p><p class="date">Versión ${meta['versión']}, ${meta.fecha}</p>
<p>Este documento reúne las decisiones de reglas, cartas y tablero tomadas al programar <i>Tanto Monta</i> en CASTLE, la aplicación web que aplica las reglas durante la partida. Un programa no puede dejar una duda en el aire: ante cada caso que el reglamento no resuelve, o en el que dos textos no coinciden, hay que elegir una respuesta. Estas son las ${total} dudas y la respuesta que se aplica hoy en cada una.</p>
<p>PA son los puntos de acción, los CP del reglamento en inglés. «Natal» traduce <i>home</i>: es lo que las cartas españolas llaman «nacional» o «del reino». «Clave» es su «ciudad principal». Los números remiten a las secciones del reglamento y a los números de carta. ${ask.length ? `La marca <span class="ref"><b>Por confirmar</b></span> señala las respuestas en las que otra lectura también es defendible: ${ask.length}. ` : ''}${done ? `La marca <span class="ref"><b class="ok">Respondida por el autor</b></span> señala las que ya ha contestado el autor: ${done}. ` : ''} La sección ${open.n} reúne las preguntas que siguen abiertas y el apéndice compara las cartas con dos textos. Cualquier corrección del autor sustituye a lo que aquí se dice.</p>
<ol class="toc">${secs.map(s => `<li><a href="#s${s.n}"><b>${s.n}.</b> ${md(s.t)}</a></li>`).join('')}</ol>
<div class="box"><h5>${ask.length ? 'Lo que más conviene confirmar' : 'Lo que falta por contestar'}</h5><ol>${(ask.length ? ask : open.items).map(x => `<li><b>${x.n}</b><a href="#q${x.n}">${md(x.q)}</a></li>`).join('')}</ol></div>
${secs.map(s => `<section><h2 id="s${s.n}">${s.n}. ${md(s.t)}</h2>${s.note ? `<p>${md(s.note)}</p>` : ''}${s.items.map(item).join('')}${s.rows.length ? `<table><thead><tr>${s.rows[0].map(c => `<th>${md(c)}</th>`).join('')}</tr></thead><tbody>${s.rows.slice(1).map(r => `<tr>${r.map(c => `<td>${md(c)}</td>`).join('')}</tr>`).join('')}</tbody></table>` : ''}</section>`).join('')}</html>`;
(async () => {
  const b = await chromium.launch(), p = await b.newPage();
  await p.setContent(html);
  await p.pdf({ path: out, preferCSSPageSize: true, displayHeaderFooter: true, headerTemplate: '<span></span>', tagged: true, outline: true,
    footerTemplate: `<div style="font:7.5pt sans-serif;color:#6b6257;width:100%;padding:0 18mm;display:flex;justify-content:space-between"><span>${meta.title}. ${meta.sub}. Versión ${meta['versión']}</span><span class="pageNumber"></span></div>` });
  await b.close(); console.log(`${total} entries, ${ask.length} to confirm -> ${out}`);
})();
