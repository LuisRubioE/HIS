'use strict';
const fs = require('fs'), path = require('path'), crypto = require('crypto');
const ROOT = path.join(__dirname, '../..');
const SRC = process.env.I18N_SOURCE || path.join(__dirname, 'source');
exports.SCOPES = fs.readdirSync(SRC).map(f => f.replace('.json', '')).sort();
exports.LANGS = ['es', 'zh'];
exports.id = s => crypto.createHash('sha1').update(s).digest('hex').slice(0, 8);
exports.source = sc => JSON.parse(fs.readFileSync(path.join(SRC, sc + '.json')));
const file = exports.file = (l, sc) => path.join(ROOT, 'frontend/static/i18n', l, sc + '.json');
exports.dict = (l, sc) => fs.existsSync(file(l, sc)) ? JSON.parse(fs.readFileSync(file(l, sc))) : {};
exports.save = (l, sc, d) => {
  fs.mkdirSync(path.dirname(file(l, sc)), { recursive: true });
  const order = exports.source(sc).filter(k => d[k]);
  fs.writeFileSync(file(l, sc), '{\n' + order.map(k => JSON.stringify(k) + ':' + JSON.stringify(d[k])).join(',\n') + '\n}\n');
};
// what is wrong with one translation, or null
exports.problem = (lang, en, tr) => {
  if (typeof tr !== 'string' || !tr.trim()) return 'empty';
  const holes = s => new Set([...s.matchAll(/\{(\d+)(?:\?[^|}]*\|[^}]*)?\}/g)].map(m => m[1]));
  const a = holes(en), b = holes(tr);
  for (const x of b) if (!a.has(x)) return `{${x}} is not in the English`;
  for (const x of a) if (!b.has(x)) return `{${x}} is missing`;
  const tags = s => (s.match(/<\/?\d+\/?>/g) || []).sort().join('');
  if (tags(en) !== tags(tr)) return `tags differ: ${tags(en)} / ${tags(tr)}`;
  const st = []; for (const m of tr.matchAll(/<(\/?)(\d+)(\/?)>/g)) { if (m[3]) continue; if (!m[1]) st.push(m[2]); else if (st.pop() !== m[2]) return 'tags cross'; }
  if (/<[a-zA-Z/]/.test(tr.replace(/<\/\d+>/g, '')) && !/<[a-zA-Z/]/.test(en.replace(/<\/\d+>/g, ''))) return 'HTML';
  if (/[\uE000-\uE004\t\n]/.test(tr)) return 'control characters';
  if (lang === 'es' && /[\u4e00-\u9fff]/.test(tr)) return 'Chinese in Spanish';
  return null;
};
