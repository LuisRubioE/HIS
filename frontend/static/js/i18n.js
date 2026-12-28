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
    // what a roll is for, "TM 14 field battle: attacker": the dice tray shows it with no rule number, or only its first part
    if ((m = /^(?:TM|IE) (?:\d+(?:\.\d+)*:? )?/.exec(k)) && v.indexOf(m[0].replace(/:? $/, '')) === 0) {
      var a = k.slice(m[0].length), b = v.slice(m[0].length - (/: $/.test(m[0]) ? 2 : 1)).replace(/^[:：]?\s*/, ''), i = a.indexOf(': '), j = b.search(/[:：]/);
      out.push([a, b]);
      if (i > 0 && j > 0 && holes(a.slice(0, i)) === holes(b.slice(0, j))) out.push(renumber(a.slice(0, i), b.slice(0, j)));
    }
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
  // Its fixed parts, one after another, the last at the end: cheap, and without it a long text would
  // keep the regular expressions busy for minutes
  function fits(p, low) {
    if (!p.parts) p.parts = p.k.toLowerCase().split(/\{\d+\}|<\/?\d+\/?>/);
    var at = 0, n = p.parts.length;
    if (low.lastIndexOf(p.parts[0], 0) !== 0) return false;
    for (var i = 0; i < n - 1; i++) { var j = low.indexOf(p.parts[i], at); if (j < 0) return false; at = j + p.parts[i].length; }
    var z = p.parts[n - 1]; return low.length - z.length >= at && low.slice(low.length - z.length) === z;
  }
  function compile(p) {
    var seen = {}, tag = {}, first = true, prev = '';
    var src = p.k.split(/(\{\d+\}|<\/?\d+\/?>)/).map(function (x) {
      var m, before = prev; if (x) prev = x;
      if ((m = /^\{(\d+)\}$/.exec(x))) {
        first = false; if (seen[m[1]]) return '\\k<p' + m[1] + '>'; seen[m[1]] = 1;
        return '(?<p' + m[1] + '>' + (/[a-z]$/.test(before) ? "[a-z'’]{0,3}|[^A-Za-z].*?" : '.*?') + ')';          // glued to a word ("card{1}"): its ending, or what follows it
      }
      if ((m = /^<(\/?)(\d+)(\/?)>$/.exec(x))) {
        first = false;
        if (m[1]) return '\uE003?<\\/\\k<t' + m[2] + '>>';       // (\uE003: the end of a name, see P and Q)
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
  var LINK = /^(and|or|in|at|of|to|on|for|the|by|as|vs|is|a|an|no|not|per)$/;
  var TAIL = /^\{\d+\}[^{}]*$/;                       // "{0} left": what comes before is not all its own
  var NAME = /^[^a-z]*$|^[\p{Lu}\d(][^ ]*( (of )?[\p{Lu}\d(][^ ]*)*$/u;
  // of a text left in English; a name is little (it may be a word that opens a sentence), a number nothing
  function letters(x) { var n = x.replace(/<[^>]*>|[^A-Za-z]/g, '').length; return NAME.test(x.trim()) ? n / (/ of /.test(x) ? 20 : 10) : n; }          // ("Gulf of Cadiz" is one name, not two)
  // `this.kept`: how many letters the last answer left in English
  // A hole never takes half of a tag: "{0} resource{1}" is no way to read "<1>caravan resource</1> for 2 CP"
  function halves(g) {
    return Object.keys(g).some(function (k) {
      if (k[0] !== 'p' || !g[k] || g[k].indexOf('<') < 0) return false;
      var open = [], bad = false;
      g[k].replace(/<(\/?)(\d+)>/g, function (_, c, n) { if (!c) open.push(n); else if (open.pop() !== n) bad = true; });
      return bad || open.length > 0;
    });
  }
  Book.prototype.whole = function (s, depth, strict) {
    this.kept = 0;
    var e = this.exact.get(s); if (e) return e.v;
    if (s.length > 1 && !/\p{Ll}/u.test(s) && (e = this.caps.get(s))) return e.toUpperCase();      // GERMANY: Germany, in capitals
    var c0 = s[0], alt = c0.toLowerCase() === c0 ? c0.toUpperCase() : c0.toLowerCase();
    if (alt !== c0 && (e = this.exact.get(alt + s.slice(1)))) return capAs(s, e.v);
    var seen = new Set(), cand = [], self = this;
    var low = s.toLowerCase();
    (s.match(WORD) || []).forEach(function (w) {
      w = w.toLowerCase(); if (seen.has(w)) return; seen.add(w);
      (self.byWord.get(w) || []).forEach(function (p) { cand.push(p); });
    });
    (this.byWord.get('*') || []).forEach(function (p) { cand.push(p); });
    cand.sort(function (a, b) { return b.n - a.n || b.r - a.r; });
    var best = null, least = Infinity, tried = 0;
    function take(v) { if (self.kept < least) { least = self.kept; best = v; } return least === 0; }
    for (var i = 0; i < cand.length && tried < 6; i++) {
      var p = cand[i], m;
      if (!fits(p, low)) continue;
      if (!p.re) compile(p);
      if (!(m = p.re.exec(s)) || m.groups && halves(m.groups)) continue;
      var g = m.groups || {}, vals = Object.keys(g).filter(function (k) { return k[0] === 'p'; }).map(function (k) { return g[k]; });
      if (p.n < (strict ? 16 : TAIL.test(p.k) ? 8 : 0) && vals.some(function (v) { return /: |, | · |; | — |[.!?] /.test(v); })) continue;       // a few letters do not explain several clauses ("{0} left": "built a fort · 1 CP · 2 CP left")
      // "{0} and {1}", "{0} in {1}": only between things it knows or names, one known at least; else a sentence would come out half and half
      if (p.n < 4 && !((!p.ws.every(function (w) { return LINK.test(w); }) || vals.some(function (v) { return self.exact.has(v) || v !== self.text(v, depth + 1); }))      // (Portugal is known, and the same in Spanish)
        && vals.every(function (v) { return v !== self.text(v, depth + 1) || NAME.test(v); }))) continue;
      tried++;
      if (take(this.fill(p, g, s, depth))) break;
      // "{0} {1} influence", two holes side by side: "United | Kingdom's neutral", or "United Kingdom's | neutral"
      if (s.length < 200 && splits(p).some(function (re) { m = re.exec(s); return m && !halves(m.groups) && take(self.fill(p, m.groups, s, depth)); })) break;
    }
    this.kept = best === null ? 0 : least;
    return best;
  };
  function splits(p) {
    if (!p.alt) {
      p.alt = [];
      if (/\{\d+\} \{\d+\}/.test(p.k)) [1, 2, 3].forEach(function (n) {
        var src = p.re.source.replace(/\.\*\?(?=\) \(\?<p)/, '\\S+(?: \\S+){' + n + '}');
        if (src !== p.re.source) p.alt.push(new RegExp(src, 'su'));
      });
    }
    return p.alt;
  }
  Book.prototype.fill = function (p, g, s, depth) {
    var self = this, left = p.k.charAt(0) === '{' && /^[^\p{L}\p{N}<(]+ /u.test(s) ? 1 : 0;       // "+ France influence": the sign is not the hole's
    Object.keys(g).forEach(function (k) { if (k[0] === 'p' && g[k]) left += self.text(g[k], depth + 1) === g[k] ? letters(g[k]) : self.rest(g[k]); });
    // "IE card 19: CP: Germany's war is under way": the hole before "'s war" took in clauses that are not its own
    Object.keys(g).forEach(function (k) { if (k[0] === 'p' && g[k] && p.k.indexOf('{' + k.slice(1) + "}'s") >= 0 && /: |; |[.!?] /.test(g[k])) left += 3; });
    var out = p.v.replace(/\{(\d+)(?:\?([^|}]*)\|([^}]*))?\}|<(\/?)(\d+)(\/?)>/g, function (all, n, a, b, c, t, d) {
      if (t !== undefined) return g['t' + t] === undefined ? all : '<' + c + g['t' + t] + d + '>';
      var v = g['p' + n]; if (v === undefined) return '';
      return a !== undefined ? (v ? a : b) : self.text(v, depth + 1);
    });
    this.kept = left;
    out = out.replace(/([a-záéíóúñ]) y (?=(?:[IiÍí]|[Hh][iIíÍ](?!e)))/g, '$1 e ')
      .replace(/(^|[^\p{L}])([Dd]e|[Aa]) (?=(?:Imperio otomano|Reino Unido)(?!\p{L}))/gu, function (x, a, b) { return a + b + 'l '; }).replace(/的的/g, '的');         // "de Imperio otomano": del; "Rusia e Imperio otomano"; Chinese: one 的
    return capAs(s, out);
  };
  // one text: whole, then without its edges (marks, final stop), then sentence by sentence
  Book.prototype.text = function (raw, depth) {
    depth = depth || 0;
    if (depth > 8 || !/[A-Za-z]{2}/.test(raw)) return raw;
    var lead = /^[\s\u00a0]*/.exec(raw)[0], tail = /[\s\u00a0]*$/.exec(raw.slice(lead.length))[0];
    var s = raw.slice(lead.length, raw.length - tail.length), key = norm(s);
    if (key.charAt(0) === P && key.indexOf(Q) === key.length - 1 || this.names.has(key)) return raw;
    var hit = this.cache.get(key);
    if (hit === undefined) {
      hit = this.look(s, key, depth);
      if (this.cache.size > 30000) { this.cache.clear(); this.left.clear(); }
      this.cache.set(key, hit);
    }
    return hit === null ? raw : lead + hit + tail;
  };
  var SEP = [/(\s*\n\s*)/, /( · )/, /( · | — | – | → | \| |; )/, /([.!?] )(?=[\p{Lu}<{(“"])/u, /(: )/, /(, )/, /( \+ )/];
  // the text without what surrounds it (signs before, a stop, a number, brackets): the way that leaves least in English
  Book.prototype.edges = function (key, depth, strict) {
    var self = this, best = null, least = Infinity, m;
    function keep(v, left) { if (v !== null && left < least) { best = v; least = left; } return least === 0; }
    function end() { self.kept = best === null ? 0 : least; return best; }
    if (keep(this.whole(key, depth, strict), this.kept)) return end();
    var lead = /^[^\p{L}\p{N}<(\uE002]*/u.exec(key)[0], rest = key.slice(lead.length), r;
    for (var i = lead.indexOf(' ') + 1; i > 0 && i < lead.length; i = lead.indexOf(' ', i) + 1)        // some texts begin with their own sign
      if ((r = this.whole(key.slice(i), depth, strict)) !== null && keep(lead.slice(0, i) + r, this.kept)) return end();
    if (lead && rest && (r = this.whole(rest, depth, strict)) !== null && keep(lead + r, this.kept)) return end();
    // then with less and less of its end: a stop, a number, any sign
    [/[.:,;!?…]+$/, /\s+[+−×-]?\d+(\/\d+)?$/, /\s·$/, /[\s.:,;!?…)\]→↓↑▾▸»”"]+$/].some(function (re) {
      var t = re.exec(rest), core = t && rest.slice(0, t.index);
      return core && (r = self.whole(core, depth, strict)) !== null && keep(lead + (r.slice(-1) === t[0].charAt(0) ? r.slice(0, -1) : r) + t[0], self.kept);
    });
    if (least === 0) return end();
    // "Ready (2 of 5)": the text and what it says between brackets; "the Ottoman Empire": the Ottoman Empire's name
    if ((m = /^(.*?\S) \(((?:[^()]|\([^()]*\))+)\)([.:,;]?)$/.exec(rest))) {
      var inner = '(' + m[2] + ')', said = this.text(inner, depth + 1), kept;
      r = this.edges(m[1], depth, strict); kept = this.kept;
      if (r === null && said !== inner && NAME.test(m[1])) { r = m[1]; kept = letters(r); }        // "Barcelona (Catalonia)"
      var one = /^(.*\))( [+−-]\d+)$/.exec(m[1]), more = r === null && one ? this.text(one[1], depth + 1) : null;        // "4 +1 (…) +1 (…)"
      if (more !== null && more !== one[1]) { r = more + one[2]; kept = this.rest(one[1]); }
      if (r !== null) keep(lead + r + ' ' + said + m[3], kept + (said === inner ? letters(m[2]) : this.rest(inner)));
    }
    if ((m = /^\(((?:[^()]|\([^()]*\))+)\)$/.exec(key)) && (r = this.text(m[1], depth + 1)) !== m[1]) keep('(' + r + ')', this.rest(m[1]));
    if ((m = /^(\d+[A-Z]{0,3} )(\D+)$/.exec(rest)) && (r = this.whole(m[2], depth, strict)) !== null) keep(lead + m[1] + r, this.kept);        // "2R Castile"
    if (/^the /.test(rest) && (m = this.exact.get(rest.slice(4)))) keep(lead + m.v, 0);
    return end();
  };
  Book.prototype.rest = function (x) { return this.left.get(norm(x)) || 0; };      // letters a text kept in English
  Book.prototype.english = function (x) { return this.text(x) === x ? letters(x) : this.rest(x); };       // how much of a text would stay so
  Book.prototype.look = function (s, key, depth) {
    var r = this.edges(key, depth, true), best = r, least = r === null ? Infinity : this.kept;
    if (least === 0) return r;
    if (r !== null) this.left.set(key, least);
    // "[GERMANY] marched …": who, then what (the journal's lines), when no text has the two
    var tag = /^([^\p{L}[]*\[[A-Z][A-Z -]*\])( )([^ ].*)$/su.exec(key);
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
    if (tag) cut(tag.slice(1));
    for (var i = 0; i < SEP.length && least > 0; i++) {
      var str = i ? key : s, parts = str.split(SEP[i]);
      cut(parts);
      if (key.length > 600 && best !== null) break;             // a long one: the first cut that says something
      if (parts.length > 3 && key.length <= 600 && least > 0) cut([parts[0], parts[1], parts.slice(2).join('')]);      // only at the first
    }
    if (least > 0 && /<\d/.test(key)) cut(key.split(/(<\/?\d+\/?>)/));        // a hole that took in some tags
    if (least > 0 && (r = this.edges(key, depth)) !== null && this.kept < least) { this.left.set(key, this.kept); return r; }
    return best;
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
        var end = s.indexOf('</' + m[1] + '>', pos); if (end < 0) continue;          // half a tag: what it held stays outside, never a loop
        var inner = s.slice(pos, end); pos = re.lastIndex = end + m[1].length + 3;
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
  function words(from, to) {               // the letters of a text's own words that its translation still has
    var has = {}, n = 0, re = /\p{Script=Latin}{3,}/gu;
    (to.match(re) || []).forEach(function (w) { has[w] = (has[w] || 0) + 1; });
    (from.match(re) || []).forEach(function (w) { if (has[w] > 0) { has[w]--; n += w.length; } });
    return n;
  }
  function run(nodes) {
    var a = 0, b = nodes.length;
    function idle(n) { return n.nodeType === 3 ? !n.data.trim() : n.nodeType !== 1 || !!ATOM[n.tagName] || !n.textContent.trim(); }
    while (a < b && idle(nodes[a])) a++;
    while (b > a && idle(nodes[b - 1])) b--;
    nodes = nodes.slice(a, b); if (!nodes.length) return;
    nodes = again(nodes);                  // (first: it knows the run by what it shows now, its buttons' words too)
    nodes.forEach(back);
    if (nodes.length === 1) {
      var n = nodes[0];
      if (n.nodeType === 3) { if (!isDone(n)) write(n, book.text(n.data)); return; }
      element(n); return;
    }
    var els = [], texts = [], s = write1(nodes, els, texts);
    els.forEach(function (e) { if (ATOM[e.tagName]) element(e); else attrs(e); });        // a button inside a span
    if (texts.every(function (t) { return isDone(t) || !/[A-Za-z]{2}/.test(t.data); })) return;
    if (texts.some(function (t) { return isDone(t) && /\p{L}/u.test(t.data); })) els = [];      // part of it changed: only that part
    // three ways: as one text that says exactly this, piece by piece, or as one that fits it only loosely. The one that
    // leaves fewest of its words in English; when they are as many, in that order
    var t = null;
    if (els.length) {
      var all1 = norm(s), sure = book.edges(all1, 0, true), full = sure !== null && !(book.kept > 0), loose = full ? null : book.edges(all1, 0);
      if (full) t = sure;
      else if (sure !== null || loose !== null) {
        var one = words(s, texts.map(function (x) { return book.text(x.data); }).join(' '));
        var a1 = sure === null ? Infinity : words(s, sure), a2 = loose === null ? Infinity : words(s, loose);
        if (a1 <= one && a1 <= a2) t = sure; else if (a2 < one) t = loose;
      }
    }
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
  var VERSION = '27';
  api.protect = function (names) { (names || []).forEach(function (n) { n = n && norm(String(n)); if (n && !book.names.has(n)) { book.names.add(n); book.cache.clear(); } }); };
  api.game = function (code) {
    if (!/^(tm|ie|cos|pip)$/.test(code || '')) return;
    if (loaded[code]) return loaded[code];
    return Promise.all([load(code, 1), code === 'pip' ? null : load('cards-' + code, 1)]).then(function () { if (obs) all(); });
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
