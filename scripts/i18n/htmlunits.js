// Canonical text units of a piece of HTML, the same way frontend/static/js/i18n.js sees them in
// the page: a run of text and inline tags between two block boundaries. Inline tags become
// <1>...</1> (or <1/> for one with nothing inside to read), expressions become {0}, {1}...
'use strict';
const INLINE = new Set(['a', 'abbr', 'b', 'bdi', 'cite', 'code', 'del', 'em', 'i', 'ins', 'kbd', 'mark', 'q', 's', 'small', 'span', 'strong', 'sub', 'sup', 'u']);
const ATOM = new Set(['br', 'img', 'input', 'select', 'button', 'textarea', 'svg', 'wbr', 'canvas']);
const SKIP = new Set(['script', 'style']);
const ATTRS = new Set(['title', 'placeholder', 'aria-label', 'alt', 'data-label', 'data-tip', 'data-title']);
const ENT = { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'", nbsp: ' ', mdash: '—', ndash: '–', hellip: '…', times: '×', rarr: '→', larr: '←', darr: '↓', uarr: '↑', middot: '·', bull: '•', copy: '©', laquo: '«', raquo: '»', rsquo: '’', lsquo: '‘', ldquo: '“', rdquo: '”', minus: '−', check: '✓', starf: '★', deg: '°', ge: '≥', le: '≤', trade: '™', reg: '®' };
const unent = s => s.replace(/&(#x?[0-9a-f]+|\w+);/gi, (m, e) => e[0] === '#'
  ? String.fromCodePoint(/^#x/i.test(e) ? parseInt(e.slice(2), 16) : parseInt(e.slice(1), 10)) : (ENT[e] ?? m));
const norm = s => s.replace(/[\s\u00a0]+/g, ' ').trim();

// `src` holds expressions as \uE000<index>\uE001
function units(src) {
  const out = [];
  const re = /<!--[\s\S]*?-->|<(\/?)([a-zA-Z][\w-]*)((?:"[^"]*"|'[^']*'|[^'">])*)>/g;
  let stack = [], buf = [], pos = 0, m;
  const flush = () => { if (buf.length) finish(buf, out); buf = []; };
  let skip = null;
  while ((m = re.exec(src))) {
    const text = src.slice(pos, m.index); pos = re.lastIndex;
    if (skip) { if (m[1] && m[2] && m[2].toLowerCase() === skip) skip = null; continue; }
    if (text) buf.push({ t: unent(text) });
    if (!m[2]) continue;
    const tag = m[2].toLowerCase(), close = !!m[1], self = /\/\s*$/.test(m[3]);
    if (!close) attrs(m[3], out);
    if (SKIP.has(tag)) { if (!close) skip = tag; continue; }
    if (INLINE.has(tag)) buf.push(close ? { c: tag } : { o: tag, self });
    else if (ATOM.has(tag) && !['button', 'select', 'textarea', 'svg'].includes(tag)) buf.push({ a: 1 });
    else if (ATOM.has(tag)) {              // read apart: its own unit, and one atom for the run around it
      if (!close) { stack.push(buf); buf = []; }
      else { const outer = stack.pop(); flush(); buf = outer || []; buf.push({ a: 1 }); }
    } else flush();
  }
  if (!skip && pos < src.length) buf.push({ t: unent(src.slice(pos)) });
  flush();
  while (stack.length) { buf = stack.pop(); flush(); }
  return out;
}
function attrs(s, out) {
  for (const m of s.matchAll(/([\w-]+)\s*=\s*("([^"]*)"|'([^']*)')/g))
    if (ATTRS.has(m[1].toLowerCase())) { const u = number(norm(unent(m[3] ?? m[4] ?? ''))); if (u) out.push(u); }
}
function finish(buf, out) {
  // drop unbalanced tags, then the wrappers round the whole run (the page reads their inside)
  const st = [], keep = new Array(buf.length).fill(true);
  buf.forEach((x, i) => {
    if (x.o) st.push(i);
    if (x.c) { const j = st.length ? st.pop() : -1; if (j < 0 || buf[j].o !== x.c) { keep[i] = false; if (j >= 0) st.push(j); } }
  });
  st.forEach(i => { keep[i] = false; });
  let n = 0, s = ''; const open = [];
  buf.forEach((x, i) => {
    if (!keep[i]) return;
    if (x.t !== undefined) s += x.t;
    else if (x.a) s += `<${++n}/>`;
    else if (x.o) { open.push(++n); s += `<${n}>`; }
    else s += `</${open.pop()}>`;
  });
  s = simplify(norm(s));
  if (s) out.push(number(s));
}
// the wrappers and edges that carry no text of the sentence
function simplify(s) {
  for (;;) {
    let t = s.replace(/<(\d+)>\s*<\/\1>/g, '<$1/>');
    t = t.replace(/^(?:<\d+\/>\s*)+|(?:\s*<\d+\/>)+$/g, '').trim();
    const w = /^<(\d+)>([\s\S]*)<\/\1>$/.exec(t);
    if (w) t = w[2].trim();
    if (t === s) break; s = t;
  }
  let n = 0; const map = {};
  return s.replace(/<(\/?)(\d+)(\/?)>/g, (m, a, k, b) => `<${a}${map[k] || (map[k] = ++n)}${b}>`);
}
// expressions renumbered in order of appearance
function number(s) {
  let n = 0; const map = {};
  return s.replace(/\uE000(\d+)\uE001/g, (m, k) => `{${map[k] ?? (map[k] = n++)}}`);
}
module.exports = { units, norm, number, simplify, unent };
