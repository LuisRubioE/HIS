// The dictionaries against the texts in the code: node scripts/i18n/check.js [--missing es castle]
// Fails on a broken translation (a lost {0}, a lost tag); a missing one is only counted.
'use strict';
const L = require('./lib.js');
const m = process.argv.indexOf('--missing'); let bad = 0;
if (m > 0) { const [l, sc] = process.argv.slice(m + 1); const d = L.dict(l, sc); L.source(sc).filter(k => !d[k]).forEach(k => console.log(k)); process.exit(0); }
for (const l of L.LANGS) for (const sc of L.SCOPES) {
  const src = L.source(sc), set = new Set(src), d = L.dict(l, sc);
  for (const [k, v] of Object.entries(d)) { const p = L.problem(l, k, v); if (p) { bad++; console.log(l, sc, p, JSON.stringify(k), JSON.stringify(v)); } }
  const have = src.filter(k => d[k]).length;
  console.log(l, sc.padEnd(10), `${have}/${src.length}`, `${Math.floor(100 * have / src.length)}%`);
}
process.exit(bad ? 1 : 0);
