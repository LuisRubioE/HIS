// Puts finished "<id>\t<translation>" files into the dictionaries, checking each line:
//   node scripts/i18n/merge.js es DIR        (reads DIR/<scope>.<nn>.es.tsv)
'use strict';
const fs = require('fs'), path = require('path'), L = require('./lib.js');
const [lang, dir] = process.argv.slice(2);
let bad = 0;
for (const sc of L.SCOPES) {
  const files = fs.readdirSync(dir).filter(f => f.startsWith(sc + '.') && f.endsWith(`.${lang}.tsv`)).sort();
  if (!files.length) continue;
  const by = Object.fromEntries(L.source(sc).map(k => [L.id(k), k])), d = L.dict(lang, sc); let n = 0;
  for (const f of files) fs.readFileSync(path.join(dir, f), 'utf8').split('\n').forEach((l, i) => {
    if (!l.trim()) return;
    const [id, ...r] = l.split('\t'), tr = r.join(' ').trim(), en = by[id];
    const why = !en ? 'unknown id' : L.problem(lang, en, tr);
    if (why) { bad++; console.log(`${f}:${i + 1} ${id} ${why}\n   en: ${en || ''}\n   ${lang}: ${tr}`); return; }
    d[en] = tr; n++;
  });
  L.save(lang, sc, d); console.log(sc, n, 'merged;', L.source(sc).filter(k => !d[k]).length, 'still missing');
}
if (bad) { console.log(bad, 'lines refused'); process.exit(1); }
