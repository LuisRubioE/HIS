// The page in the player's language (Spanish, Simplified Chinese), for the hub and CASTLE.
// English is the source: the server, the journal, the rules and the tests speak it, and this file
// changes nothing of that. It reads what the page is about to show and puts the translation in
// its place, before the browser paints it. A text with no translation stays in English.
// In English none of this runs. Dictionaries: /static/i18n/<lang>/<scope>.json, keyed by the
// English text, made with scripts/i18n (its README has the format: {0} an expression, <1>..</1>
// an inline tag, {1?a|b} a when the expression is not empty, else b).
(function () {
  'use strict';
  var KEY = 'his_lang', LANGS = { en: 'English', es: 'Español', zh: '简体中文' }, HTML_LANG = { en: 'en', es: 'es', zh: 'zh-Hans' };
  var isPage = typeof window !== 'undefined' && typeof document !== 'undefined';

  // ── the texts (pure: node tests use it too) ───────────────────────────────
  var P = '\uE002', Q = '\uE003';                       // round a name or a message: never translated
  function norm(s) { return s.replace(/[\s\u00a0]+/g, ' ').trim(); }
  function esc(s) { return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'); }
  function Book() { this.exact = new Map(); this.byWord = new Map(); this.freq = new Map(); this.names = new Set(); this.cache = new Map(); this.caps = new Map(); this.left = new Map(); }
  var WORD = /[A-Za-z][A-Za-z'’]+/g;
  function litWords(k) { return k.replace(/\{\d+\}|<\/?\d+\/?>/g, ' ').match(WORD) || []; }
  // `rank`: a game's dictionary (1) goes before the shared one (0)
  // What a text also teaches: what each of its tags holds, and the text without its opening sign (the
  // page may show those apart). They go behind every text translated for itself.
  function lessons(k, v, out) {
    var m, re = /<(\d+)>([^<]*[A-Za-z]{2}[^<]*)<\/\1>/g, t;
    while ((m = re.exec(k))) {
      t = new RegExp('<' + m[1] + '>([^<]*)</' + m[1] + '>').exec(v);
      if (t && t[1].trim() && holes(m[2]) === holes(t[1])) out.push(renumber(m[2].trim(), t[1].trim()));
    }
    if ((m = /^[^\p{L}\p{N}<({]+ /u.exec(k)) && v.indexOf(m[0]) === 0) out.push([k.slice(m[0].length), v.slice(m[0].length)]);
  }
  function holes(s) { return Array.from(new Set((s.match(/\{\d+/g) || []))).sort().join(); }
  function renumber(k, v) {
    var ids = {}, n = 0; k.replace(/\{(\d+)/g, function (_, i) { if (!(i in ids)) ids[i] = n++; });
    function f(s) { return s.replace(/\{(\d+)/g, function (_, i) { return '{' + ids[i]; }); }
    return [f(k), f(v)];
  }
  Book.prototype.add = function (dict, rank, learnt) {
    var self = this, pats = [];
    if (!learnt) {
      var more = {}, out = [];
      Object.keys(dict).forEach(function (k) { if (dict[k]) lessons(k, dict[k], out); });
      out.forEach(function (p) { if (!(p[0] in dict) && !self.exact.has(p[0]) && !(p[0] in more)) more[p[0]] = p[1]; });
      this.add(more, (rank || 0) - 2, true);
    }
    Object.keys(dict).forEach(function (k) {
      var v = dict[k]; if (!v) return;
      if (!/\{\d+\}|<\d/.test(k)) { var o = self.exact.get(k); if (!o || rank >= o.r) { self.exact.set(k, { v: v, r: rank }); if (k.length < 60) self.caps.set(k.toUpperCase(), v); } return; }
      var ws = litWords(k).map(function (w) { return w.toLowerCase(); }); if (!ws.length && !/'s$/.test(k)) return;
      ws.forEach(function (w) { self.freq.set(w, (self.freq.get(w) || 0) + 1); });
      // a word a hole may lengthen ("card{1}": card, cards) is no use to look it up by
      var solid = litWords(k.replace(/[A-Za-z'’]+(?=\{)/g, ' ').replace(/(\})[A-Za-z'’]+/g, '$1')).map(function (w) { return w.toLowerCase(); });
      pats.push({ k: k, v: v, r: rank || 0, ws: ws, solid: solid, n: ws.join('').length, re: null });
    });
    pats.forEach(function (p) {
      p.w = p.solid.length ? p.solid.reduce(function (a, b) { return self.freq.get(b) < self.freq.get(a) ? b : a; }) : '*';
      if (!self.byWord.has(p.w)) self.byWord.set(p.w, []);
      self.byWord.get(p.w).push(p);
    });
    this.cache.clear(); this.left.clear();
  };
  function compile(p) {
    var seen = {}, tag = {}, first = true, prev = '';
    var src = p.k.split(/(\{\d+\}|<\/?\d+\/?>)/).map(function (x) {
      var m, before = prev; if (x) prev = x;
      if ((m = /^\{(\d+)\}$/.exec(x))) {
        first = false; if (seen[m[1]]) return '\\k<p' + m[1] + '>'; seen[m[1]] = 1;
        return '(?<p' + m[1] + '>' + (/[a-z]$/.test(before) ? "[a-z'’]*?|[^A-Za-z].*?" : '.*?') + ')';          // glued to a word ("card{1}"): its ending, or what follows it
      }
      if ((m = /^<(\/?)(\d+)(\/?)>$/.exec(x))) {
        first = false;
        if (m[1]) return '<\\/\\k<t' + m[2] + '>>';
        if (tag[m[2]]) return ''; tag[m[2]] = 1;
        return '<(?<t' + m[2] + '>\\d+)' + (m[3] ? '\\/' : '') + '>';
      }
      var e = esc(x);
      if (first && /^[A-Za-z]/.test(x)) e = '[' + x[0].toUpperCase() + x[0].toLowerCase() + ']' + e.slice(1);
      if (x) first = false;
      return e;
    }).join('');
    p.re = new RegExp('^' + src + '$', 'su');
  }
  function capAs(src, out) { return /^\p{Lu}/u.test(src) ? out.replace(/^\p{Ll}/u, function (c) { return c.toUpperCase(); }) : out; }
  var NAME = /^[^a-z]*$|^[\p{Lu}\d(][^ ]*( [\p{Lu}\d(][^ ]*)*$/u;
  function letters(x) { return NAME.test(x.trim()) ? 0 : x.replace(/[^A-Za-z]/g, '').length; }        // of a text left in English
  // `this.kept`: how many letters the last answer left in English
  Book.prototype.whole = function (s, depth, strict) {
    this.kept = 0;
    var e = this.exact.get(s); if (e) return e.v;
    if (s.length > 1 && !/\p{Ll}/u.test(s) && (e = this.caps.get(s))) return e.toUpperCase();      // GERMANY: Germany, in capitals
    var c0 = s[0], alt = c0.toLowerCase() === c0 ? c0.toUpperCase() : c0.toLowerCase();
    if (alt !== c0 && (e = this.exact.get(alt + s.slice(1)))) return capAs(s, e.v);
    var seen = new Set(), cand = [], self = this;
    (s.match(WORD) || []).forEach(function (w) {
      w = w.toLowerCase(); if (seen.has(w)) return; seen.add(w);
      (self.byWord.get(w) || []).forEach(function (p) { cand.push(p); });
    });
    (this.byWord.get('*') || []).forEach(function (p) { cand.push(p); });
    cand.sort(function (a, b) { return b.n - a.n || b.r - a.r; });
    for (var i = 0; i < cand.length; i++) {
      var p = cand[i], m;
      if (!p.ws.every(function (w) { return seen.has(w) || s.toLowerCase().indexOf(w) >= 0; })) continue;
      if (!p.re) compile(p);
      if (!(m = p.re.exec(s))) continue;
      var g = m.groups || {}, vals = Object.keys(g).filter(function (k) { return k[0] === 'p'; }).map(function (k) { return g[k]; });
      if (strict && p.n < 16 && vals.some(function (v) { return /: |, | · |; | — |[.!?] /.test(v); })) continue;       // a few letters do not explain several clauses
      // "{0} and {1}", "{0} in {1}": only between things it knows or names, one known at least; else a sentence would come out half and half
      if (p.n < 4 && !(vals.some(function (v) { return v !== self.text(v, depth + 1); })
        && vals.every(function (v) { return v !== self.text(v, depth + 1) || NAME.test(v); }))) continue;
      return this.fill(p, g, s, depth);
    }
    return null;
  };
  Book.prototype.fill = function (p, g, s, depth) {
    var self = this, left = 0;
    Object.keys(g).forEach(function (k) { if (k[0] === 'p' && g[k]) left += self.text(g[k], depth + 1) === g[k] ? letters(g[k]) : self.rest(g[k]); });
    var out = p.v.replace(/\{(\d+)(?:\?([^|}]*)\|([^}]*))?\}|<(\/?)(\d+)(\/?)>/g, function (all, n, a, b, c, t, d) {
      if (t !== undefined) return g['t' + t] === undefined ? all : '<' + c + g['t' + t] + d + '>';
      var v = g['p' + n]; if (v === undefined) return '';
      return a !== undefined ? (v ? a : b) : self.text(v, depth + 1);
    });
    this.kept = left;
    return capAs(s, out);
  };
  // one text: whole, then without its edges (marks, final stop), then sentence by sentence
  Book.prototype.text = function (raw, depth) {
    depth = depth || 0;
    if (depth > 6 || !/[A-Za-z]{2}/.test(raw)) return raw;
    var lead = /^[\s\u00a0]*/.exec(raw)[0], tail = /[\s\u00a0]*$/.exec(raw.slice(lead.length))[0];
    var s = raw.slice(lead.length, raw.length - tail.length), key = norm(s);
    if (key.charAt(0) === P && key.indexOf(Q) === key.length - 1 || this.names.has(key)) return raw;
    var hit = this.cache.get(key);
    if (hit === undefined) {
      hit = this.look(s, key, depth);
      if (this.cache.size > 30000) this.cache.clear(); this.left.clear();
      this.cache.set(key, hit);
    }
    return hit === null ? raw : lead + hit + tail;
  };
  var SEP = [/(\s*\n\s*)/, /( · | — | – | → | \| |; )/, /([.!?] )(?=[\p{Lu}<{(“"])/u, /(: )/, /(, )/];
  Book.prototype.edges = function (key, depth, strict) {
    var r = this.whole(key, depth, strict); if (r !== null) return r;
    var lead = /^[^\p{L}\p{N}<(\uE002]*/u.exec(key)[0], rest = key.slice(lead.length), self = this, out = null, m;
    for (var i = lead.indexOf(' ') + 1; i > 0 && i < lead.length; i = lead.indexOf(' ', i) + 1)        // some texts begin with their own sign
      if ((r = this.whole(key.slice(i), depth, strict)) !== null) return lead.slice(0, i) + r;
    if (lead && rest && (r = this.whole(rest, depth, strict)) !== null) return lead + r;
    // then with less and less of its end: a stop, a number, any sign
    [/[.:,;!?…]+$/, /\s+[+−-]?\d+$/, /[\s.:,;!?…)\]→↓↑▾▸»”"]+$/].some(function (re) {
      var t = re.exec(rest), core = t && rest.slice(0, t.index);
      if (core && (r = self.whole(core, depth, strict)) !== null) out = lead + (r.slice(-1) === t[0].charAt(0) ? r.slice(0, -1) : r) + t[0];
      return out !== null;
    });
    if (out !== null) return out;
    // "Ready (2 of 5)": the text and what it says between brackets; "the Ottoman Empire": the Ottoman Empire's name
    if ((m = /^(.*\S) \(([^()]+)\)([.:,;]?)$/.exec(rest)) && (r = this.edges(m[1], depth, strict)) !== null) {
      var kept = this.kept, inner = '(' + m[2] + ')', said = this.text(inner, depth + 1);
      this.kept = kept + (said === inner ? letters(m[2]) : this.rest(inner)); return lead + r + ' ' + said + m[3];
    }
    if (/^the /.test(rest) && (m = this.exact.get(rest.slice(4)))) { this.kept = 0; return lead + m.v; }
    return null;
  };
  Book.prototype.rest = function (x) { return this.left.get(norm(x)) || 0; };      // letters a text kept in English
  Book.prototype.look = function (s, key, depth) {
    var r = this.edges(key, depth, true), best = r, least = r === null ? Infinity : this.kept;
    if (least === 0) return r;
    if (r !== null) this.left.set(key, least);
    // cut it where the pieces are best known: the letters left as they were decide
    var self = this;
    function cut(parts) {
      if (parts.length < 2) return;
      var left = 0, any = false, out = parts.map(function (x, j) {
        if (j % 2 || !x) return x;
        var y = self.text(x, depth + 1); if (y !== x) { any = true; left += self.rest(x); } else left += letters(x);
        return y;
      }).join('').replace(/::/g, ':');
      if (any && left < least) { least = left; best = out; self.left.set(key, left); }
    }
    for (var i = 0; i < SEP.length && least > 0; i++) {
      var str = i ? key : s, parts = str.split(SEP[i]);
      cut(parts);
      if (parts.length > 3 && least > 0) cut([parts[0], parts[1], parts.slice(2).join('')]);      // only at the first
    }
    if (least > 0 && /<\d/.test(key)) cut(key.split(/(<\/?\d+\/?>)/));        // a hole that took in some tags
    if (best !== null) return best;
    if ((r = this.edges(key, depth)) !== null) { this.left.set(key, this.kept); return r; }
    return null;
  };
  if (!isPage) { module.exports = { Book: Book, norm: norm }; return; }

  // ── the choice ────────────────────────────────────────────────────────────
  function get() { try { var v = localStorage.getItem(KEY); return LANGS[v] ? v : 'en'; } catch (e) { return 'en'; } }
  function store(v) { try { localStorage.setItem(KEY, v); } catch (e) { /* private mode */ } }
  var lang = get(), book = new Book(), root = document.documentElement, castle = /^\/castle(\/|$)/.test(location.pathname);
  function set(v, quiet) {
    if (!LANGS[v] || v === get()) return;
    store(v);
    if (!quiet) document.dispatchEvent(new CustomEvent('his-lang', { detail: v }));
    setTimeout(function () { location.reload(); }, quiet ? 0 : 400);      // time for the account to be told
  }
  function pickers() {
    document.querySelectorAll('select[data-lang-pick]').forEach(function (sel) {
      if (sel.dataset.wired) return; sel.dataset.wired = '1';
      Object.keys(LANGS).forEach(function (k) { var o = document.createElement('option'); o.value = k; o.textContent = LANGS[k]; o.lang = HTML_LANG[k]; sel.appendChild(o); });
      sel.value = lang; sel.setAttribute('translate', 'no');
      sel.addEventListener('change', function () { set(sel.value); });
    });
  }
  var api = window.I18N = {
    lang: lang, set: set, t: function (s) { return lang === 'en' ? s : book.text(String(s)); },
    sync: function (v) { if (v && LANGS[v] && v !== get()) set(v, true); },       // the account's choice after sign-in
    game: function () {}, protect: function () {},
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', pickers); else pickers();
  if (lang === 'en') return;
  root.lang = HTML_LANG[lang];

  // ── the page ──────────────────────────────────────────────────────────────
  var INLINE = {}, ATTRS = ['title', 'placeholder', 'aria-label', 'alt', 'data-label', 'data-tip', 'data-title'];
  'A ABBR B BDI CITE CODE DEL EM I INS KBD MARK Q S SMALL SPAN STRONG SUB SUP U'.split(' ').forEach(function (t) { INLINE[t] = 1; });
  var ATOM = { BR: 1, IMG: 1, INPUT: 1, SELECT: 1, BUTTON: 1, TEXTAREA: 1, svg: 1, WBR: 1, CANVAS: 1 };
  var SKIP = { SCRIPT: 1, STYLE: 1, TEXTAREA: 1, NOSCRIPT: 1, META: 1, LINK: 1 };
  var NO = '[translate="no"],[contenteditable="true"],[onclick*="showPlayerProfile("],.log-note,#user-display,#nav-username';
  // what each text shows now (v), the English it came from (src) and the dictionaries of that moment (gen)
  var done = new WeakMap(), attrDone = new WeakMap(), obs = null, gen = 0;
  function isDone(n) { var d = done.get(n); return !!d && d.v === n.data && d.gen >= gen; }
  function back(n) {                      // drawn with fewer dictionaries: its English again
    if (n.nodeType === 1) { if (!kept(n) && !SKIP[n.tagName]) n.childNodes.forEach(back); return; }
    var d = n.nodeType === 3 && done.get(n); if (d && d.v === n.data && d.gen < gen) { done.delete(n); if (n.data !== d.src) n.data = d.src; }
  }
  function kept(el) { return el.matches && el.matches(NO); }
  function inline(el) {
    if (!INLINE[el.tagName]) return false;
    for (var c = el.firstElementChild; c; c = c.nextElementSibling) if (!ATOM[c.tagName] && !inline(c)) return false;
    return true;
  }
  function write(node, v) { var src = node.data; if (src !== v) node.data = v; done.set(node, { v: v, src: src, gen: gen }); }
  function attrs(el) {
    var d = attrDone.get(el);
    for (var i = 0; i < ATTRS.length; i++) {
      var a = ATTRS[i], v = el.getAttribute(a), o = d && d[a]; if (!v) continue;
      if (o && o.v === v) { if (o.gen >= gen) continue; v = o.src; }
      var t = book.text(v); if (t !== v) { d = d || {}; d[a] = { v: t, src: v, gen: gen }; attrDone.set(el, d); el.setAttribute(a, t); }
    }
  }
  // a run of text and inline tags as one text; els[n] is tag <n>
  function write1(nodes, els, texts) {
    return nodes.map(function (n) {
      if (n.nodeType === 3) { texts.push(n); return n.data; }
      if (n.nodeType !== 1) return '';
      els.push(n); var k = els.length;
      if (ATOM[n.tagName]) return '<' + k + '/>';
      if (kept(n)) return '<' + k + '>' + P + norm(n.textContent) + Q + '</' + k + '>';
      var inner = write1([].slice.call(n.childNodes), els, texts);
      return norm(inner) ? '<' + k + '>' + inner + '</' + k + '>' : '<' + k + '/>';
    }).join('');
  }
  function build(s, els, into, before, raw) {
    var re = /<(\d+)(\/?)>/g, pos = 0, m, order = [];
    function text(x) { if (x) { var t = document.createTextNode(x); if (!raw) done.set(t, { v: x, gen: Infinity }); order.push(t); } }
    while ((m = re.exec(s))) {
      text(s.slice(pos, m.index)); pos = re.lastIndex;
      var el = els[m[1] - 1]; if (!el) continue;
      if (!m[2]) {
        var end = s.indexOf('</' + m[1] + '>', pos), inner = s.slice(pos, end); pos = re.lastIndex = end + m[1].length + 3;
        if (!kept(el)) { var kids = build(inner, els, null, null, raw); while (el.firstChild) el.removeChild(el.firstChild); kids.forEach(function (k) { el.appendChild(k); }); }
      }
      order.push(el);
    }
    text(s.slice(pos));
    if (into) order.forEach(function (n) { into.insertBefore(n, before); });
    return order;
  }
  var made = new WeakMap();                // a run written with its tags turned round: its English, to try again
  function plain(s) { return s.replace(/[\uE002\uE003]/g, ''); }
  function shown(nodes) { return nodes.map(function (n) { return n.textContent; }).join('\n'); }
  function again(nodes) {
    var o = made.get(nodes[0]); if (!o || o.gen >= gen) return nodes;
    if (o.nodes.length !== nodes.length || o.nodes.some(function (n, i) { return n !== nodes[i]; }) || shown(nodes) !== o.shown) return nodes;      // the page changed it since
    var parent = nodes[0].parentNode, after = nodes[nodes.length - 1].nextSibling;
    nodes.forEach(function (x) { parent.removeChild(x); });
    return build(plain(o.s), o.els, parent, after, true);
  }
  function run(nodes) {
    var a = 0, b = nodes.length;
    function idle(n) { return n.nodeType === 3 ? !n.data.trim() : n.nodeType !== 1 || !!ATOM[n.tagName] || !n.textContent.trim(); }
    while (a < b && idle(nodes[a])) a++;
    while (b > a && idle(nodes[b - 1])) b--;
    nodes = nodes.slice(a, b); if (!nodes.length) return;
    nodes.forEach(back);
    nodes = again(nodes);
    if (nodes.length === 1) {
      var n = nodes[0];
      if (n.nodeType === 3) { if (!isDone(n)) write(n, book.text(n.data)); return; }
      element(n); return;
    }
    var els = [], texts = [], s = write1(nodes, els, texts);
    els.forEach(function (e) { if (ATOM[e.tagName]) element(e); else attrs(e); });        // a button inside a span
    if (texts.every(function (t) { return isDone(t) || !/[A-Za-z]{2}/.test(t.data); })) return;
    if (texts.some(function (t) { return isDone(t) && /\p{L}/u.test(t.data); })) els = [];      // part of it changed: only that part
    var t = els.length ? book.edges(norm(s), 0) : null;
    if (t !== null && els.every(function (e, i) { return t.indexOf('<' + (i + 1) + '>') >= 0 || t.indexOf('<' + (i + 1) + '/>') >= 0; })) {
      var parent = nodes[0].parentNode, after = nodes[nodes.length - 1].nextSibling;
      nodes.forEach(function (x) { parent.removeChild(x); });
      var now = build(plain(t), els, parent, after);
      if (now.length) made.set(now[0], { s: s, els: els, nodes: now, shown: shown(now), gen: gen });
      return;
    }
    nodes.forEach(function (x) {
      if (x.nodeType === 3) { if (!isDone(x)) write(x, book.text(x.data)); } else if (x.nodeType === 1) element(x);
    });
  }
  function element(el) {
    if (SKIP[el.tagName] || kept(el)) { if (el.tagName === 'TEXTAREA') attrs(el); return; }
    if (el.tagName === 'OPTION' && !el.hasAttribute('value')) el.setAttribute('value', el.value);    // its value was its text
    attrs(el);
    var nodes = [], kids = [].slice.call(el.childNodes);
    kids.forEach(function (n) {
      if (n.nodeType === 3 || n.nodeType === 1 && (ATOM[n.tagName] || inline(n))) { nodes.push(n); if (n.nodeType === 1 && ATOM[n.tagName]) element(n); return; }
      if (nodes.length) run(nodes); nodes = [];
      if (n.nodeType === 1) element(n);
    });
    if (nodes.length) run(nodes);
  }
  function up(el) { while (el && el.parentElement && INLINE[el.tagName]) el = el.parentElement; return el; }
  function outOfBounds(el) { return !el || !el.isConnected || el.closest(NO + ',script,style,textarea') || el.closest('head') && el.tagName !== 'TITLE'; }
  function changed(list) {
    var set = new Set();
    list.forEach(function (m) {
      if (m.type === 'attributes') { if (!outOfBounds(m.target)) attrs(m.target); return; }
      if (m.type === 'characterData') { if (!isDone(m.target)) set.add(m.target.parentElement); return; }
      if (!m.addedNodes.length) return;
      var direct = false;
      m.addedNodes.forEach(function (n) { if (n.nodeType === 1 && !INLINE[n.tagName] && !ATOM[n.tagName]) set.add(n); else if (n.nodeType === 1 || n.nodeType === 3 && !isDone(n)) direct = true; });
      if (direct) set.add(m.target);
    });
    var todo = Array.from(set).filter(function (e) { return !outOfBounds(e); }).map(up);
    todo = Array.from(new Set(todo));
    if (todo.length > 1 && todo.length < 400) todo = todo.filter(function (e) { return !todo.some(function (o) { return o !== e && o.contains(e); }); });
    todo.forEach(function (e) { try { element(e); } catch (err) { console.warn('i18n:', err); } });
    obs.takeRecords();
  }
  function all() { element(document.body); var t = document.querySelector('title'); if (t) element(t); if (obs) obs.takeRecords(); }

  ['alert', 'confirm', 'prompt'].forEach(function (f) {
    var native = window[f]; window[f] = function (msg) { var a = [].slice.call(arguments); if (msg !== undefined) a[0] = book.text(String(msg)); return native.apply(window, a); };
  });

  ['toLocaleString', 'toLocaleDateString', 'toLocaleTimeString'].forEach(function (f) {
    var native = Date.prototype[f];
    Date.prototype[f] = function (l, o) { return native.call(this, l === undefined || Array.isArray(l) && !l.length ? HTML_LANG[lang] : l, o); };
  });

  // ── the dictionaries ──────────────────────────────────────────────────────
  var loaded = {};
  function load(scope, rank) {
    if (loaded[scope]) return loaded[scope];
    return (loaded[scope] = fetch('/static/i18n/' + lang + '/' + scope + '.json?v=' + VERSION).then(function (r) { return r.ok ? r.json() : {}; })
      .then(function (d) { book.add(d, rank); gen++; }).catch(function () { delete loaded[scope]; }));
  }
  var VERSION = '1';
  api.protect = function (names) { (names || []).forEach(function (n) { n = n && norm(String(n)); if (n && !book.names.has(n)) { book.names.add(n); book.cache.clear(); } }); };
  api.game = function (code) {
    if (loaded[code] || !/^(tm|ie|cos|pip)$/.test(code || '')) return;
    Promise.all([load(code, 1), code === 'pip' ? null : load('cards-' + code, 1)]).then(function () { if (obs) all(); });
  };
  root.classList.add('i18n-wait');           // no flash of English while the dictionary comes (style in this file)
  var st = document.createElement('style'); st.textContent = '.i18n-wait body{visibility:hidden}'; document.head.appendChild(st);
  function show() { root.classList.remove('i18n-wait'); }
  setTimeout(show, 2500);
  var ready = document.readyState === 'loading' ? new Promise(function (r) { document.addEventListener('DOMContentLoaded', r); }) : Promise.resolve();
  Promise.all([load(castle ? 'castle' : 'site', 0), ready]).then(function () {
    obs = new MutationObserver(changed);
    all();
    obs.observe(root, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ATTRS });
    show();
  });
})();
