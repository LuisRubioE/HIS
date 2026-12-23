// The page in the player's language (Spanish, Simplified Chinese), for the hub and CASTLE.
// English is the source: the server, the journal, the rules and the tests speak it, and this file
// changes nothing of that. It reads what the page is about to show and puts the translation in
// its place, before the browser paints it. A text with no translation stays in English.
// In English none of this runs. Dictionaries: /static/i18n/<lang>/<scope>.json, keyed by the
// English text, made with scripts/i18n (its README has the format: {0} an expression, <1>..</1>
// an inline tag, {1?a|b} a when the expression is not empty, else b).
(function () {
  'use strict';
  var KEY = 'his_lang', HTML_LANG = { en: 'en', es: 'es', zh: 'zh-Hans' };
  var isPage = typeof window !== 'undefined' && typeof document !== 'undefined';

  // ── the texts (pure: node tests use it too) ───────────────────────────────
  var P = '\uE002', Q = '\uE003';                       // round a name or a message: never translated
  function norm(s) { return s.replace(/[\s\u00a0]+/g, ' ').trim(); }
  function esc(s) { return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'); }
  function Book() { this.exact = new Map(); this.byWord = new Map(); this.freq = new Map(); this.names = new Set(); this.cache = new Map(); this.list = []; }
  var WORD = /[A-Za-z][A-Za-z'’]+/g;
  function litWords(k) { return k.replace(/\{\d+\}|<\/?\d+\/?>/g, ' ').match(WORD) || []; }
  // `rank`: a game's dictionary (1) goes before the shared one (0)
  Book.prototype.add = function (dict, rank) {
    var self = this, pats = [];
    Object.keys(dict).forEach(function (k) {
      var v = dict[k]; if (!v) return;
      if (!/\{\d+\}|<\d/.test(k)) { var o = self.exact.get(k); if (!o || rank >= o.r) self.exact.set(k, { v: v, r: rank }); return; }
      var ws = litWords(k).map(function (w) { return w.toLowerCase(); }); if (!ws.length) return;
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
    this.cache.clear();
  };
  function compile(p) {
    var seen = {}, tag = {}, first = true;
    var src = p.k.split(/(\{\d+\}|<\/?\d+\/?>)/).map(function (x) {
      var m;
      if ((m = /^\{(\d+)\}$/.exec(x))) { first = false; if (seen[m[1]]) return '\\k<p' + m[1] + '>'; seen[m[1]] = 1; return '(?<p' + m[1] + '>.*?)'; }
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
  Book.prototype.whole = function (s, depth) {
    var e = this.exact.get(s); if (e) return e.v;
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
      if (p.n < 4 && depth > 1) continue;
      return this.fill(p, m.groups || {}, s, depth);
    }
    return null;
  };
  Book.prototype.fill = function (p, g, s, depth) {
    var self = this;
    var out = p.v.replace(/\{(\d+)(?:\?([^|}]*)\|([^}]*))?\}|<(\/?)(\d+)(\/?)>/g, function (all, n, a, b, c, t, d) {
      if (t !== undefined) return g['t' + t] === undefined ? all : '<' + c + g['t' + t] + d + '>';
      var v = g['p' + n]; if (v === undefined) return '';
      return a !== undefined ? (v ? a : b) : self.text(v, depth + 1);
    });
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
      if (this.cache.size > 30000) this.cache.clear();
      this.cache.set(key, hit);
    }
    return hit === null ? raw : lead + hit + tail;
  };
  var SEP = [/(\s*\n\s*)/, /( · | — | \| |; )/, /([.!?] )(?=[\p{Lu}<{(“"])/u, /(: )/, /(, )/];
  Book.prototype.look = function (s, key, depth) {
    var r = this.whole(key, depth); if (r !== null) return r;
    var m = /^([^\p{L}\p{N}<\uE002]*)([\s\S]*?)([\s.:,;!?…)\]→↓↑▾▸»”"]*)$/u.exec(key);
    if (m && m[2] && m[2] !== key && (r = this.whole(m[2], depth)) !== null) return m[1] + r + m[3];
    for (var i = 0; i < SEP.length; i++) {
      var parts = (i ? key : s).split(SEP[i]); if (parts.length < 2) continue;
      var any = false, self = this;
      var out = parts.map(function (x, j) {
        if (j % 2) return x;
        var y = x && self.text(x, depth + 1); if (y !== x) any = true; return y;
      }).join('');
      if (any) return out;
    }
    return null;
  };
  if (!isPage) { module.exports = { Book: Book, norm: norm }; return; }

  // ── the choice ────────────────────────────────────────────────────────────
  function chosen() { try { var v = localStorage.getItem(KEY); return HTML_LANG[v] ? v : null; } catch (e) { return null; } }      // null: nobody chose here
  function get() { return chosen() || 'en'; }
  function store(v) { try { localStorage.setItem(KEY, v); } catch (e) { /* private mode */ } }
  var lang = get(), book = new Book(), root = document.documentElement, castle = /^\/castle(\/|$)/.test(location.pathname);
  // Someone chose `v`: the page loads again in it, once the account (if there is one) has it
  function set(v) {
    if (!HTML_LANG[v] || v === get()) return Promise.resolve();
    store(v); keep(WAIT, (me ? me.id : '') + ':' + v);
    var again = function () { if (get() === v) location.reload(); again = function () {}; };      // nothing kept (private mode): no use
    setTimeout(function () { again(); }, 5000);                    // the save is taking too long: the next page tries again
    return tell(v).then(function () { again(); });
  }

  // The account keeps the choice too (users.lang_pref; null: never chose). A choice made here waits in WAIT,
  // "<user id>:<lang>" (no id: made before signing in), until the account has it: while it waits the account's
  // older answer does not undo it, and it is sent again on the next page if the save was lost with this one.
  var WAIT = KEY + '_unsaved', me = null;
  function keep(k, v) { try { if (v === null) localStorage.removeItem(k); else localStorage.setItem(k, v); } catch (e) { /* private mode */ } }
  function tell(v) {
    if (!me) return Promise.resolve();
    var mine = me.id + ':' + v;
    return Promise.resolve(me.save(v)).then(function () { if (waiting() === mine || waiting() === ':' + v) keep(WAIT, null); }, function () { /* the next page tries again */ });
  }
  function waiting() { try { return localStorage.getItem(WAIT) || ''; } catch (e) { return ''; } }
  // After sign-in (and with no id after signing out): the account's choice, and how to save one, which must survive a reload.
  function account(id, saved, save) {
    me = id ? { id: String(id), save: save } : null; if (!me) return;
    var w = /^(\d*):(\w+)$/.exec(waiting());
    if (w && w[2] === get() && w[2] !== saved && (w[1] === me.id || !w[1] && !saved)) { tell(w[2]); return; }
    keep(WAIT, null);
    sync(saved);
  }
  // The page takes the account's language and reloads, at most once in a tab for one choice: window.name lives through
  // the reload, and a second reload for the same choice needs the browser to have held it in between.
  function sync(v) {
    if (!HTML_LANG[v]) return;                         // never chose: the browser's language stays
    var tag = 'his-lang:' + v;
    if (v === get()) { if (window.name === tag) window.name = ''; return; }
    if (window.name === tag) return;
    store(v); if (get() !== v) return;                 // nothing is kept here (private mode): no use reloading
    window.name = tag;
    setTimeout(function () { location.reload(); }, 0);
  }
  var api = window.I18N = {
    lang: lang, set: set, t: function (s) { return lang === 'en' ? s : book.text(String(s)); },
    chosen: chosen, sync: sync, account: account,
    game: function () {}, protect: function () {},
  };
  if (lang === 'en') return;
  root.lang = HTML_LANG[lang];

  // ── the page ──────────────────────────────────────────────────────────────
  var INLINE = {}, ATTRS = ['title', 'placeholder', 'aria-label', 'alt', 'data-label', 'data-tip', 'data-title'];
  'A ABBR B BDI CITE CODE DEL EM I INS KBD MARK Q S SMALL SPAN STRONG SUB SUP U'.split(' ').forEach(function (t) { INLINE[t] = 1; });
  var ATOM = { BR: 1, IMG: 1, INPUT: 1, SELECT: 1, BUTTON: 1, TEXTAREA: 1, svg: 1, WBR: 1, CANVAS: 1 };
  var SKIP = { SCRIPT: 1, STYLE: 1, TEXTAREA: 1, NOSCRIPT: 1, META: 1, LINK: 1 };
  var NO = '[translate="no"],[contenteditable="true"],[onclick*="showPlayerProfile("],.log-note,#user-display,#nav-username';
  var done = new WeakMap(), attrDone = new WeakMap(), obs = null;
  function kept(el) { return el.matches && el.matches(NO); }
  function inline(el) {
    if (!INLINE[el.tagName]) return false;
    for (var c = el.firstElementChild; c; c = c.nextElementSibling) if (!ATOM[c.tagName] && !inline(c)) return false;
    return true;
  }
  function write(node, v) { if (node.data !== v) node.data = v; done.set(node, v); }
  function attrs(el) {
    var d = attrDone.get(el);
    for (var i = 0; i < ATTRS.length; i++) {
      var a = ATTRS[i], v = el.getAttribute(a); if (!v || d && d[a] === v) continue;
      var t = book.text(v); if (t !== v) { d = d || {}; d[a] = t; attrDone.set(el, d); el.setAttribute(a, t); }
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
  function build(s, els, into, before) {
    var re = /<(\d+)(\/?)>/g, pos = 0, m, order = [];
    function text(x) { if (x) { var t = document.createTextNode(x); done.set(t, x); order.push(t); } }
    while ((m = re.exec(s))) {
      text(s.slice(pos, m.index)); pos = re.lastIndex;
      var el = els[m[1] - 1]; if (!el) continue;
      if (!m[2]) {
        var end = s.indexOf('</' + m[1] + '>', pos), inner = s.slice(pos, end); pos = re.lastIndex = end + m[1].length + 3;
        if (!kept(el)) { var kids = build(inner, els, null); while (el.firstChild) el.removeChild(el.firstChild); kids.forEach(function (k) { el.appendChild(k); }); }
      }
      order.push(el);
    }
    text(s.slice(pos));
    if (into) order.forEach(function (n) { into.insertBefore(n, before); });
    return order;
  }
  function run(nodes) {
    var a = 0, b = nodes.length;
    function idle(n) { return n.nodeType === 3 ? !n.data.trim() : n.nodeType !== 1 || !!ATOM[n.tagName] || !n.textContent.trim(); }
    while (a < b && idle(nodes[a])) a++;
    while (b > a && idle(nodes[b - 1])) b--;
    nodes = nodes.slice(a, b); if (!nodes.length) return;
    if (nodes.length === 1) {
      var n = nodes[0];
      if (n.nodeType === 3) { if (done.get(n) !== n.data) write(n, book.text(n.data)); return; }
      element(n); return;
    }
    var els = [], texts = [], s = write1(nodes, els, texts);
    if (texts.every(function (t) { return done.get(t) === t.data || !/[A-Za-z]{2}/.test(t.data); })) return;
    if (texts.some(function (t) { return done.get(t) === t.data && /\p{L}/u.test(t.data); })) els = [];      // part of it changed: only that part
    var t = els.length ? book.whole(norm(s), 0) : null;
    if (t !== null && els.every(function (e, i) { return t.indexOf('<' + (i + 1) + '>') >= 0 || t.indexOf('<' + (i + 1) + '/>') >= 0; })) {
      var parent = nodes[0].parentNode, after = nodes[nodes.length - 1].nextSibling;
      nodes.forEach(function (x) { parent.removeChild(x); });
      build(t.replace(/[\uE002\uE003]/g, ''), els, parent, after);
      els.forEach(function (e) { if (e.isConnected) attrs(e); });
      return;
    }
    nodes.forEach(function (x) {
      if (x.nodeType === 3) { if (done.get(x) !== x.data) write(x, book.text(x.data)); } else if (x.nodeType === 1) element(x);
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
      if (m.type === 'characterData') { if (done.get(m.target) !== m.target.data) set.add(m.target.parentElement); return; }
      if (!m.addedNodes.length) return;
      var direct = false;
      m.addedNodes.forEach(function (n) { if (n.nodeType === 1 && !INLINE[n.tagName] && !ATOM[n.tagName]) set.add(n); else if (n.nodeType === 1 || n.nodeType === 3 && done.get(n) !== n.data) direct = true; });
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

  // ── the dictionaries ──────────────────────────────────────────────────────
  var loaded = {};
  function load(scope, rank) {
    if (loaded[scope]) return loaded[scope];
    return (loaded[scope] = fetch('/static/i18n/' + lang + '/' + scope + '.json?v=' + VERSION).then(function (r) { return r.ok ? r.json() : {}; })
      .then(function (d) { book.add(d, rank); }).catch(function () { delete loaded[scope]; }));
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
