// Every English text a player can see, by dictionary ("scope"): node scripts/i18n/extract.js [--count]
// Writes scripts/i18n/source/<scope>.json. See scripts/i18n/README.md.
'use strict';
const fs = require('fs'), path = require('path'), cp = require('child_process');
let ts; try { ts = require('typescript'); } catch { ts = require(path.join(cp.execSync('npm root -g').toString().trim(), 'typescript')); }
const { units, norm, number, unent } = require('./htmlunits.js');
const ROOT = path.join(__dirname, '../..');
const files = cp.execSync('git ls-files -co --exclude-standard frontend backend/app', { cwd: ROOT }).toString().split('\n');
const { scopeOf } = require('./scopes.js');
const found = {};
const words = s => s.replace(/\{\d+\}|<\/?\d+\/?>/g, ' ').match(/[A-Za-z]{2,}/g) || [];
function human(s, html) {
  if (!s || s.length > 6000 || /[\u4e00-\u9fff]/.test(s)) return false;
  const w = words(s); if (!w.length) return false;
  if (/^(https?:|\/|\.|#|data:|--|@)/.test(s) || /^[\w.-]+\.(js|css|webp|png|json|svg|csv|html)\b/.test(s)) return false;
  if (/^[a-z0-9_:.{}/\-[\]=#*>+~,()?&%]+$/.test(s) && !(html && /^[a-z]+$/.test(s))) return false;      // keys, selectors, urls
  if (/^(SELECT|INSERT|UPDATE|DELETE|ALTER|CREATE) /.test(s)) return false;
  if (!html && !/\s/.test(s) && !/^[A-Z][a-z]+(['’-][A-Za-z]+)*[.!?:…]?$/.test(s)) return false;
  if (/^[\s\w.#\-[\]="':>~+*,()]+$/.test(s) && /(^|[\s,>+~])[.#[][a-z]/.test(s) && !/[.?!]$/.test(s)) return false;                          // css selectors
  if (/[;{]\s*[a-z-]+\s*:\s*[^;]+;|^[a-z-]+\s*:\s*[^ ]+(;|$)/.test(s) && !/[A-Z][a-z]+ /.test(s)) return false;     // inline css
  if (/\b(var\(--|rgba?\(|translate\(|px;|function\s*\()/.test(s)) return false;
  return true;
}
function add(file, s, html) {
  const sc = scopeOf(file); if (!sc) return;
  s = s.replace(/^(?:\{\d+\}[\s·:,;()\-–—|/]*)+(?=$)/, ''); if (!human(s, html)) return;
  ((found[sc] ||= new Map()).get(s) || found[sc].set(s, new Set()).get(s)).add(path.basename(file));
}
function word(file, s) {
  const sc = scopeOf(file); s = norm(s); if (!sc || !/^[a-z]{3,}$/.test(s)) return;
  ((found[sc] ||= new Map()).get(s) || found[sc].set(s, new Set()).get(s)).add(path.basename(file));
}
function piece(file, raw) {
  if (raw[0] === '\uE005') return word(file, raw.slice(1));
  if (/<\/?[a-zA-Z][^>]*>/.test(raw)) units(raw).forEach(u => add(file, u, true));
  else if (/^attachment; filename=/.test(raw)) return;
  else if (/^\s*(?:[\w-]+\s+)*[\w-]+="[^"]*"/.test(raw)) units(`<i ${raw}></i>`).forEach(u => add(file, u, true));       // attributes on their own
  else add(file, number(norm(unent(raw))), false);
}
function js(file) {
  const src = fs.readFileSync(path.join(ROOT, file), 'utf8');
  const sf = ts.createSourceFile(file, src, ts.ScriptTarget.Latest, true, ts.ScriptKind.JS);
  const K = ts.SyntaxKind, isStr = n => n.kind === K.StringLiteral || n.kind === K.NoSubstitutionTemplateLiteral;
  const flat = n => n.kind === K.ParenthesizedExpression ? flat(n.expression)
    : n.kind === K.BinaryExpression && n.operatorToken.kind === K.PlusToken ? [...flat(n.left), ...flat(n.right)] : [n];
  let k = 0; const hole = () => `\uE000${k++}\uE001`;
  // ${on ? 'marked' : 'cleared'}: words the sentence chooses from
  const chosen = n => {
    if (n.kind === K.ParenthesizedExpression) chosen(n.expression);
    else if (n.kind === K.ConditionalExpression) for (const b of [n.whenTrue, n.whenFalse]) { if (isStr(b)) word(file, b.text); else chosen(b); }
  };
  const lit = n => {
    if (isStr(n)) return n.text;
    if (n.kind === K.TemplateExpression) return n.templateSpans.reduce((t, s) => { if (!/<[^>]*$/.test(t)) chosen(s.expression); walk(s.expression); return t + hole() + s.literal.text; }, n.head.text);
    walk(n); return hole();
  };
  const walk = n => {
    if (n.kind === K.ImportDeclaration) return;
    if (n.kind === K.CallExpression && /^(qs|qsa|console\.\w+|\w+(\.\w+)*\.(querySelector(All)?|closest|matches|getElementById|addEventListener|getItem|setItem|removeItem|classList\.\w+|startsWith|endsWith|includes|indexOf|test|exec|split|dispatchEvent|hasAttribute|getAttribute))$/.test(n.expression.getText(sf))) {
      n.arguments.forEach(a => { if (!isStr(a)) ts.forEachChild(a, walk); }); walk(n.expression); return;
    }
    if (n.kind === K.BinaryExpression && n.operatorToken.kind === K.PlusToken) {
      const p = flat(n); if (p.some(x => isStr(x) || x.kind === K.TemplateExpression)) { const o = k; k = 0; const t = p.map(lit).join(''); k = o; piece(file, t); return; }
    }
    if (isStr(n) || n.kind === K.TemplateExpression) {
      const p = n.parent;
      if (p && (p.kind === K.PropertyAssignment || p.kind === K.ElementAccessExpression) && p.name === n) return;
      if (p && p.kind === K.CaseClause) return;
      if (p && p.kind === K.BinaryExpression && [K.EqualsEqualsEqualsToken, K.ExclamationEqualsEqualsToken, K.EqualsEqualsToken, K.ExclamationEqualsToken].includes(p.operatorToken.kind)) return;
      { const o = k; k = 0; const t = lit(n); k = o; piece(file, t); } return;
    }
    ts.forEachChild(n, walk);
  };
  walk(sf);
}
const put = (sc, s, f) => { ((found[sc] ||= new Map()).get(s) || found[sc].set(s, new Set()).get(s)).add(f); };
require('./extract_data.js').first(put);
for (const f of files) {
  if (!scopeOf(f)) continue;
  if (f.endsWith('.js')) js(f);
  if (f.endsWith('.html')) units(fs.readFileSync(path.join(ROOT, f), 'utf8')).forEach(u => add(f, u, true));
}
const py = JSON.parse(cp.execSync(`python3 ${path.join(__dirname, 'extract_py.py')}`, { cwd: ROOT, maxBuffer: 1 << 28, input: files.filter(f => f.endsWith('.py') && scopeOf(f)).join('\n') }).toString());
for (const [f, s] of py) piece(f, s);
require('./extract_data.js')(ROOT, put);
// a text in the shared dictionary is not repeated in a game's
const shared = { tm: 'castle', ie: 'castle', cos: 'castle', pip: 'castle' };
const OUT = process.env.I18N_SOURCE || path.join(__dirname, 'source');
fs.mkdirSync(OUT, { recursive: true });
let total = 0;
for (const sc of Object.keys(found).sort()) {
  const e = [...found[sc]].filter(([s]) => !(shared[sc] && found[shared[sc]] && found[shared[sc]].has(s)));
  const chars = e.reduce((a, [s]) => a + s.length, 0); total += chars;
  console.log(sc.padEnd(10), String(e.length).padStart(6), 'texts', String(chars).padStart(8), 'chars');
  if (!process.argv.includes('--count')) fs.writeFileSync(path.join(OUT, sc + '.json'), JSON.stringify(e.map(([s]) => s), null, 0).replace(/","/g, '",\n"') + '\n');
}
console.log('total', total);
