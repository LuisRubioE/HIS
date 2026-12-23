// The cards' names and texts (the catalogues in the code), a line at a time.
'use strict';
const fs = require('fs'), path = require('path');
const line = s => s.replace(/[\s\u00a0]+/g, ' ').trim();
function csv(t) {
  const rows = [[]]; let q = false, c = '';
  for (let i = 0; i < t.length; i++) {
    const x = t[i];
    if (q) { if (x === '"') { if (t[i + 1] === '"') { c += x; i++; } else q = false; } else c += x; }
    else if (x === '"') q = true; else if (x === ',') { rows.at(-1).push(c); c = ''; }
    else if (x === '\n') { rows.at(-1).push(c.replace(/\r$/, '')); c = ''; rows.push([]); } else c += x;
  }
  if (c || rows.at(-1).length) rows.at(-1).push(c); else rows.pop();
  const h = rows.shift(); return rows.map(r => Object.fromEntries(h.map((k, i) => [k, r[i] || ''])));
}
module.exports = (ROOT, add) => {
  const dir = path.join(ROOT, 'backend/app/castle/games');
  const cards = { 'cards-tm': JSON.parse(fs.readFileSync(dir + '/tm/catalog.json')), 'cards-ie': JSON.parse(fs.readFileSync(dir + '/ie/catalog.json')),
    'cards-cos': csv(fs.readFileSync(dir + '/cos/cards.csv', 'utf8').replace(/^\uFEFF/, '')) };
  for (const [sc, list] of Object.entries(cards)) for (const c of list)
    for (const s of [c.name, ...(c.description || '').split('\n'), c.home_card_condition || '', c.available_condition || ''].map(line)) if (/[A-Za-z]{2}/.test(s)) add(sc, s, sc);
};
