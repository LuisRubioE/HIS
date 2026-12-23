// What is still to translate, in files of "<id>\t<English>" to work from:
//   node scripts/i18n/chunk.js es DIR scope [scope...]      (chunks of about 16,000 characters)
'use strict';
const fs = require('fs'), path = require('path'), L = require('./lib.js');
const [lang, dir, ...scopes] = process.argv.slice(2);
fs.mkdirSync(dir, { recursive: true });
for (const sc of scopes) {
  const d = L.dict(lang, sc), todo = L.source(sc).filter(k => !d[k]);
  let part = [], size = 0, n = 0;
  const out = () => { if (part.length) fs.writeFileSync(path.join(dir, `${sc}.${String(++n).padStart(2, '0')}.en.tsv`), part.join('\n') + '\n'); part = []; size = 0; };
  for (const k of todo) { part.push(`${L.id(k)}\t${k}`); size += k.length; if (size > 16000) out(); }
  out(); console.log(sc, todo.length, 'texts in', n, 'files');
}
