import { toast } from './toast.js?v=1';
// alert() no longer stops the page: a toast says the same (toast.js)
const alert = (m) => toast(m, 'notice');
// Castles of Sand boards (beta).
//
// The map, the six faction boards and the Agreement Board are the TTS module's
// pictures; the pieces are where the players put them. Nothing is enforced.
// The board state is game_variables.cos_board = {seq, pieces: [{id, p, b, x, y, f}]}
// and it changes only by operations the server applies one by one
// (POST /cos/board, castle/games/cos/board.py), so two players moving pieces
// at the same time never undo each other's moves.
//
// Board units are points: the map is 2016 x 3168, a faction board 612 x 792.

const NS = 'http://www.w3.org/2000/svg';
const IMG = '/castle/static/img/';
const TABS = ['map', 'jerusalem', 'antioch', 'artoquids', 'fatimids', 'byzantium', 'seljuk', 'trade', 'nobles'];
const TAB_LABEL = { map: 'Map', jerusalem: 'Jerusalem', antioch: 'Antioch', artoquids: 'Artoquids', fatimids: 'Fatimids',
  byzantium: 'Byzantium', seljuk: 'Seljuks', trade: 'Agreements', nobles: 'Nobles' };
// The Noble boards (Daniel Hartsig, 18 and 24 Dec 2026): a grid of slots a power, no
// picture; 'nobles-minors' is the one all the minors shared before, shown where it was
// used. KEEP IN SYNC with games/cos/nobles.py.
const MAJORS = ['jerusalem', 'antioch', 'artoquids', 'fatimids', 'byzantium', 'seljuk'];
const NOB = { cols: 3, w: 300, h: 230, slots: { byzantium: 15, antioch: 7, fatimids: 10, seljuk: 10, artoquids: 6, jerusalem: 6 }, minor: 6, shared: 18, head: 96 };
const SHARED = 'nobles-minors';
const isNobles = (b) => typeof b === 'string' && b.startsWith('nobles-');
const boardTabs = () => TABS.filter(t => t !== 'nobles').concat(nobleBoards());
const nobleBoards = () => [...MAJORS, ...MINOR_IDS].map(p => `nobles-${p}`)
  .concat(S && (S.tab === SHARED || Object.keys(nobles()[SHARED] || {}).length || S.pieces.some(m => m.b === SHARED)) ? [SHARED] : []);
const boardLabel = (t) => TAB_LABEL[t] || _def.boards[t]?.name || t;
const REACH = { major: 40, minor: 17 };     // a location's radius, for snapping and names

let _def = null;
let S = null;          // { gid, ctx, tab, pieces, seq, pick, sel, drag, saving, view: {root, ctrl, layer, selLayer} }

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
function svg(tag, attrs, parent) {
  const e = document.createElementNS(NS, tag);
  for (const k in attrs) if (attrs[k] != null) e.setAttribute(k, attrs[k]);
  if (parent) parent.appendChild(e);
  return e;
}

async function loadDef() {
  if (!_def) {
    const r = await fetch('/castle/static/data/cos-board.json?v=7');   // versioned: the browser may keep it
    if (!r.ok) throw new Error('CoS board ' + r.status);
    _def = await r.json();
    // how many the game has of the militia, the tokens and the religion markers (board.py _caps)
    try { const c = await fetch('/castle/static/data/cos-caps.json?v=2'); _def.capsTts = c.ok ? await c.json() : {}; }
    catch (e) { _def.capsTts = {}; }
    _def.byLoc = Object.fromEntries(_def.locations.map(l => [l.id, l]));
    const geom = (name, n) => ({ name, virtual: 'nobles', slots: n, w: NOB.cols * NOB.w, h: Math.ceil(n / NOB.cols) * NOB.h });
    MAJORS.forEach(p => { _def.boards[`nobles-${p}`] = geom(`${p === 'seljuk' ? 'Seljuks of Rum' : TAB_LABEL[p]}: nobles`, NOB.slots[p]); });
    MINOR_IDS.forEach(p => { _def.boards[`nobles-${p}`] = geom(`${MINOR_LABEL[p]}: nobles`, NOB.minor); });
    _def.boards[SHARED] = geom('Minor powers: nobles', NOB.shared);
  }
  return _def;
}

// The auto-refresh waits while a piece is in the hand or a save is out.
export function cosBusy() {
  return !!(S && (S.drag || S.saving > 0));
}

function nearLocation(x, y) {
  let best = null, bd = 1e9;
  for (const l of _def.locations) {
    const d = Math.hypot(l.x - x, l.y - y);
    if (d <= (REACH[l.kind] || 20) + 6 && d < bd) { best = l; bd = d; }
  }
  return best;
}
function slotAt(b, x, y) {
  const bd = _def.boards[b]; if (!bd || !bd.slots) return null;
  const k = Math.floor(y / NOB.h) * NOB.cols + Math.floor(x / NOB.w) + 1;
  return k >= 1 && k <= slotsOf(b) ? k : null;
}
// A board shows its slots, and any further one still in use (they were 12 a major until 24 Dec 2026)
function slotsOf(b) {
  const n = _def.boards[b].slots, shown = Math.ceil(n / NOB.cols);
  const row = Math.max(0, ...S.pieces.filter(m => m.b === b).map(m => Math.ceil(m.y / NOB.h)));
  return Math.max(n, ...Object.keys(nobles()[b] || {}).map(Number), row > shown ? row * NOB.cols : 0);
}
const boardH = (b) => (isNobles(b) ? Math.ceil(slotsOf(b) / NOB.cols) * NOB.h : _def.boards[b].h);
function whereText(m) {
  if (isNobles(m.b)) {
    const k = slotAt(m.b, m.x, m.y), nb = k && nobles()[m.b]?.[k];
    return `${_def.boards[m.b]?.name || m.b}${k ? `, slot ${k}${nb ? ` (${nb.name})` : ''}` : ''}`;
  }
  if (m.b !== 'map') return _def.boards[m.b]?.name || m.b;
  const l = nearLocation(m.x, m.y);
  return l ? l.name : 'the map';
}
const pieceName = (pid) => _def.pieces[pid]?.n || pid;
const nobles = () => ((S && S.game && S.game.game_variables) || {}).cos_nobles || {};

// ── entry point ──────────────────────────────────────────────────────────────
export async function renderCosBoard(game, ctx) {
  const host = document.getElementById('cos-board-section');
  if (!host) return;
  if (!game || game.game_type_code !== 'cos' || typeof window.PipBoard === 'undefined') {
    host.hidden = true; host.innerHTML = ''; S = null; return;
  }
  host.hidden = false;
  const def = await loadDef();
  const gv = game.game_variables || {};
  const st = gv.cos_board || { seq: 0, pieces: [] };
  if (!S || S.gid !== game.id) {
    S = { gid: game.id, ctx, tab: 'map', pieces: JSON.parse(JSON.stringify(st.pieces || [])), pick: null, sel: null,
      drag: null, saving: 0, view: null, group: def.groups[0].id, filter: '', game };
    build(host);
    showTab('map');
  } else {
    S.ctx = ctx; S.game = game;
    if (!cosBusy()) { S.pieces = JSON.parse(JSON.stringify(st.pieces || [])); drawPieces(); }
    drawSlots();
    renderExtra();
  }
}

// ── the page: tabs, the board, the palette, the bar for the chosen piece ────
function build(host) {
  const ro = S.ctx.readOnly();
  host.innerHTML = `
    <div class="pip-tabbar cos-tabbar">${TABS.map(t => `<button class="pip-tab" data-cos-tab="${t}">${esc(TAB_LABEL[t])}</button>`).join('')}</div>
    <div class="pip-board-head cos-board-head">
      <span class="text-muted text-xs cos-hint">drag to pan · scroll to zoom${ro ? '' : ' · pick a piece on the right, then click the board · drag a piece to move it'}</span>
      <div class="user-search-wrap pip-find cos-find" style="margin-left:auto">
        <input id="cos-loc-search" type="text" placeholder="Find a location…" autocomplete="off" />
        <div id="cos-loc-results" class="user-search-result hidden"></div>
      </div>
    </div>
    <div class="cos-board-wrap${ro ? ' cos-ro' : ''}">
      <div id="cos-board-canvas" class="cos-board-canvas"></div>
      ${ro ? '' : `<aside class="cos-palette">
        <select id="cos-pal-group">${_def.groups.map(g => `<option value="${esc(g.id)}">${esc(g.n)}</option>`).join('')}</select>
        <input id="cos-pal-filter" type="text" placeholder="Filter pieces…" autocomplete="off" />
        <div id="cos-pal-grid" class="cos-pal-grid"></div>
      </aside>`}
    </div>
    <div id="cos-selbar" class="cos-selbar" hidden></div>
    <div id="cos-extra" class="cos-extra"></div>`;
  host.querySelectorAll('[data-cos-tab]').forEach(b => b.addEventListener('click', () => showTab(b.dataset.cosTab)));
  wireSearch(host);
  if (!ro) {
    const sel = host.querySelector('#cos-pal-group');
    sel.value = S.group;
    sel.addEventListener('change', () => { S.group = sel.value; renderPalette(); });
    const fl = host.querySelector('#cos-pal-filter');
    fl.addEventListener('input', () => { S.filter = fl.value.trim().toLowerCase(); renderPalette(); });
    renderPalette();
  }
  if (!S.keyWired) {
    S.keyWired = true;
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && S && (S.pick || S.sel)) { S.pick = null; S.sel = null; renderPalette(); drawPieces(); renderSelbar(); }
    });
  }
}

function showTab(tab) {
  if (tab === 'nobles') {
    const me = S.ctx.faction && S.ctx.faction();
    tab = S.noblesTab || (MAJORS.includes(me) ? `nobles-${me}` : 'nobles-jerusalem');
  }
  if (isNobles(tab)) S.noblesTab = tab;
  S.tab = tab; S.sel = null;
  const host = document.getElementById('cos-board-section');
  host.querySelectorAll('[data-cos-tab]').forEach(b => b.classList.toggle('active', b.dataset.cosTab === tab || (b.dataset.cosTab === 'nobles' && isNobles(tab))));
  host.querySelector('.cos-find').hidden = tab !== 'map';
  renderBoard();
  renderSelbar();
  renderExtra();
}

// The game's counters are not unlimited (Daniel Hartsig, 18 Dec 2026): one of each
// counter of the sheets, 9 of each stack marker (8 for the land, 1 for its noble), the rest in cos-caps.json. KEEP IN SYNC with board.py CAP_BY_GROUP.
const CAP_BY_GROUP = { a1: 1, b1: 1, b2: 1, c1: 1, militia: 1, stacks: 9 };
let _capOf = null;
function capOf(pid) {
  if (!_capOf) {
    _capOf = {};
    _def.groups.forEach(g => { const n = CAP_BY_GROUP[g.id]; if (n) g.p.forEach(p => { _capOf[p] = n; }); });
    Object.assign(_capOf, (_def.capsTts || {}).militia, (_def.capsTts || {}).tokens);
  }
  return _capOf[pid] ?? null;
}
const usedOf = (pid) => S.pieces.reduce((n, m) => n + (m.p === pid ? 1 : 0), 0);

function renderPalette() {
  const grid = document.getElementById('cos-pal-grid');
  if (!grid) return;
  if (S.pick && capOf(S.pick) != null && usedOf(S.pick) >= capOf(S.pick)) S.pick = null;
  const ids = S.filter
    ? Object.keys(_def.pieces).filter(id => (_def.pieces[id].n || id).toLowerCase().includes(S.filter))
    : (_def.groups.find(g => g.id === S.group) || _def.groups[0]).p;
  grid.innerHTML = ids.slice(0, 400).map(id => {
    const pc = _def.pieces[id];
    const face = pc.f ? `<img loading="lazy" src="${IMG}cos/p/${esc(pc.f[0])}" alt="">` : drawnHtml(pc);
    const cap = capOf(id), used = cap != null ? usedOf(id) : 0, out = cap != null && used >= cap;
    const left = cap > 1 ? `<span class="cos-pal-left">${cap - used}</span>` : '';
    return `<button type="button" class="cos-pal-item${S.pick === id ? ' active' : ''}${out ? ' used' : ''}" data-pid="${esc(id)}"${out ? ' disabled' : ''}
      title="${esc(pc.n)}${out ? (cap > 1 ? ` · all ${cap} on the boards` : ' · on the boards (one counter)') : cap > 1 ? ` · ${cap - used} of ${cap} left` : ''}">${face}${left}</button>`;
  }).join('') || '<p class="text-muted text-xs">No piece by that name.</p>';
  grid.querySelectorAll('[data-pid]').forEach(b => b.addEventListener('click', () => {
    S.pick = S.pick === b.dataset.pid ? null : b.dataset.pid;
    S.sel = null;
    renderPalette(); drawPieces(); renderSelbar();
  }));
}
function drawnHtml(pc) {
  const d = pc.draw;
  return `<span class="cos-drawn" style="background:${esc(d.bg)};color:${esc(d.fg)};${d.ring ? `box-shadow:inset 0 0 0 3px ${esc(d.ring)}` : ''}">${esc(d.t)}</span>`;
}

// ── one board ────────────────────────────────────────────────────────────────
function renderBoard() {
  const canvas = document.getElementById('cos-board-canvas');
  if (S.view && S.view.cleanup) S.view.cleanup();
  canvas.innerHTML = '';
  canvas.style.position = 'relative';
  const b = _def.boards[S.tab];
  const vb = `0 0 ${b.w} ${boardH(S.tab)}`;
  const root = svg('svg', { class: 'pip-board-svg cos-board-svg', viewBox: vb, preserveAspectRatio: 'xMidYMid meet',
    width: '100%', style: 'display:block;background:#e9dfc6;cursor:grab' }, canvas);
  const small = S.tab === 'map' && (canvas.clientWidth || 0) * (window.devicePixelRatio || 1) < 1800 && b.image.small;
  const pic = b.image ? svg('image', { href: IMG + (small ? b.image.small : b.image.full), x: 0, y: 0, width: b.w, height: b.h,
    preserveAspectRatio: 'none', 'pointer-events': 'none' }, root) : null;
  const slots = b.virtual === 'nobles' ? svg('g', { class: 'cos-slots', 'pointer-events': 'none' }, root) : null;

  let down = null, moved = false;
  root.addEventListener('mousedown', e => { down = [e.clientX, e.clientY]; moved = false; });
  root.addEventListener('mousemove', e => { if (down && Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 6) moved = true; });
  root.addEventListener('click', e => {
    if (moved || !S.pick || S.ctx.readOnly()) return;
    const p = toBoard(root, e.clientX, e.clientY);
    placeAt(p.x, p.y);
  });

  const locs = svg('g', { class: 'cos-locs' }, root);
  if (S.tab === 'map') {
    _def.locations.forEach(l => {
      const c = svg('circle', { cx: l.x, cy: l.y, r: REACH[l.kind], class: 'cos-loc' }, locs);
      svg('title', {}, c).textContent = l.alt ? `${l.name} (${l.alt})` : l.name;
    });
  }
  const layer = svg('g', { class: 'cos-pieces' }, root);
  const selLayer = svg('g', { class: 'cos-selection', 'pointer-events': 'none' }, root);
  const ctrl = window.PipBoard.enablePanZoom(root, vb);
  let cleanup = ctrl.cleanup;
  if (small && typeof MutationObserver === 'function') {
    const mo = new MutationObserver(() => {
      const w = Number((root.getAttribute('viewBox') || '').split(/\s+/)[2]);
      if (w && w < b.w / 1.5) { pic.setAttribute('href', IMG + b.image.full); mo.disconnect(); }
    });
    mo.observe(root, { attributes: true, attributeFilter: ['viewBox'] });
    const prev = cleanup; cleanup = () => { mo.disconnect(); prev && prev(); };
  }
  window.PipBoard.addZoomControls(canvas, root, ctrl);
  S.view = { root, ctrl, layer, selLayer, locs, cleanup, slots };
  drawSlots();
  drawPieces();
}

// A Noble board: each slot a frame, the noble and its stats at the top (the
// totals, the printed stats and the cards that changed them in the tooltip of
// the panel below), the room under it for the noble's units and econ.
function drawSlots() {
  if (!S || !S.view || !S.view.slots) return;
  const g = S.view.slots; g.innerHTML = '';
  const b = _def.boards[S.tab]; if (!b || !b.slots) return;
  const st = nobles()[S.tab] || {}, minor = MINOR_IDS.includes(S.tab.slice(7));
  for (let k = 1, n = slotsOf(S.tab); k <= n; k++) {
    const x = ((k - 1) % NOB.cols) * NOB.w, y = Math.floor((k - 1) / NOB.cols) * NOB.h;
    const nb = st[k];
    svg('rect', { x: x + 5, y: y + 5, width: NOB.w - 10, height: NOB.h - 10, rx: 10, class: `cos-slot${nb ? ' cos-slot-full' : ''}` }, g);
    svg('line', { x1: x + 12, y1: y + NOB.head, x2: x + NOB.w - 12, y2: y + NOB.head, class: 'cos-slot-rule' }, g);
    const t = (tx, ty, txt, cls, size) => { const e = svg('text', { x: tx, y: ty, class: cls, 'font-size': size }, g); e.textContent = txt; return e; };
    t(x + 16, y + 28, `${k}.`, 'cos-slot-n', 16);
    const nx = x + (k >= 10 ? 50 : 40);
    if (!nb) { t(nx, y + 28, minor && k > 3 ? 'if played as a major power' : 'empty', 'cos-slot-empty', 15); continue; }
    t(nx, y + 28, clip(nb.name.replace(/\s*\(P[^)]*\)\s*$/i, ''), 26), 'cos-slot-name', 17);
    const tot = totalsOf(nb);
    t(x + 16, y + 56, tot ? `P ${tot.P}   S ${tot.S}   T ${tot.T}` : 'no stats', 'cos-slot-stats', 19);
    const sub = [nb.owner ? (MINOR_LABEL[nb.owner] || TAB_LABEL[nb.owner] || nb.owner) : '', (nb.mods || []).length ? `${nb.mods.length} card${nb.mods.length > 1 ? 's' : ''} on it` : '']
      .filter(Boolean).join(' · ');
    if (sub) t(x + 16, y + 80, clip(sub, 40), 'cos-slot-sub', 13);
    if (nb.note) t(x + 16, y + NOB.h - 14, clip(nb.note, 40), 'cos-slot-sub', 12);
  }
}
const clip = (s, n) => (s.length > n ? s.slice(0, n - 1) + '…' : s);
function totalsOf(nb) {
  if (!nb.base) return null;
  const t = { ...nb.base };
  (nb.mods || []).forEach(m => ['P', 'S', 'T'].forEach(k => { t[k] = (t[k] || 0) + ((m.d || {})[k] || 0); }));
  return t;
}

function toBoard(root, cx, cy) {
  const m = root.getScreenCTM();
  if (!m) return { x: 0, y: 0 };
  const p = new DOMPoint(cx, cy).matrixTransform(m.inverse());
  const b = _def.boards[S.tab];
  return { x: Math.min(Math.max(p.x, 0), b.w), y: Math.min(Math.max(p.y, 0), b.h) };
}

function pieceSize(m) { return (_def.pieces[m.p] || {}).s || 36; }

function drawPieces() {
  if (!S || !S.view) return;
  const { layer, selLayer } = S.view;
  layer.innerHTML = ''; selLayer.innerHTML = '';
  const ro = S.ctx.readOnly();
  S.pieces.filter(m => m.b === S.tab).forEach(m => {
    const pc = _def.pieces[m.p]; if (!pc) return;
    const s = pieceSize(m);
    const g = svg('g', { class: 'cos-piece', transform: `translate(${m.x} ${m.y})` }, layer);
    g.dataset.id = m.id;
    if (pc.f) {
      const f = pc.f[Math.min(m.f || 0, pc.f.length - 1)];
      svg('image', { href: `${IMG}cos/p/${f}`, x: -s / 2, y: -s / 2, width: s, height: s }, g);
    } else {
      const d = pc.draw;
      svg('rect', { x: -s / 2, y: -s / 2, width: s, height: s, rx: s * 0.18, fill: d.bg, stroke: d.ring || '#111', 'stroke-width': d.ring ? s * 0.1 : 1 }, g);
      const t = svg('text', { x: 0, y: s * 0.13, 'text-anchor': 'middle', 'font-size': s * (d.t.length > 1 ? 0.38 : 0.5),
        'font-weight': 700, fill: d.fg, 'font-family': 'sans-serif' }, g);
      t.textContent = d.t;
    }
    svg('title', {}, g).textContent = `${pc.n} · ${whereText(m)}`;
    if (S.sel === m.id) svg('rect', { x: m.x - s / 2 - 4, y: m.y - s / 2 - 4, width: s + 8, height: s + 8, rx: 6, class: 'cos-sel' }, selLayer);
    if (!ro) wireDrag(g, m);
  });
}

// Drag a piece to move it; a press without a drag chooses it.
function wireDrag(g, m) {
  if (m.pending) return;                      // not saved yet: it has no number to move it by
  const start = (cx, cy) => {
    S.drag = { id: m.id, x0: cx, y0: cy, moved: false, g };
  };
  const move = (cx, cy) => {
    const d = S.drag; if (!d) return;
    if (!d.moved && Math.hypot(cx - d.x0, cy - d.y0) < 5) return;
    d.moved = true;
    const p = toBoard(S.view.root, cx, cy);
    d.x = p.x; d.y = p.y;
    d.g.setAttribute('transform', `translate(${p.x} ${p.y})`);
    d.g.classList.add('cos-dragging');
  };
  const end = () => {
    const d = S.drag; S.drag = null;
    window.removeEventListener('mousemove', onMove); window.removeEventListener('mouseup', onUp);
    if (!d) return;
    if (!d.moved && S.pick && !S.ctx.readOnly()) {
      // placing: a click on a piece already there places the new one there (a
      // location soon fills with pieces); Done or Esc first to choose a piece
      const p = toBoard(S.view.root, d.x0, d.y0);
      placeAt(p.x, p.y);
      return;
    }
    if (!d.moved) { S.sel = S.sel === m.id ? null : m.id; S.pick = null; renderPalette(); drawPieces(); renderSelbar(); return; }
    const piece = S.pieces.find(x => x.id === m.id);
    if (piece) { piece.x = round1(d.x); piece.y = round1(d.y); S.pieces = S.pieces.filter(x => x !== piece).concat([piece]); }
    S.sel = m.id;
    drawPieces(); renderSelbar();
    send([{ op: 'move', id: m.id, x: round1(d.x), y: round1(d.y) }]);
  };
  const onMove = (e) => move(e.clientX, e.clientY);
  const onUp = () => end();
  g.addEventListener('mousedown', (e) => {
    if (e.button !== 0) return;
    e.stopPropagation(); e.preventDefault();
    start(e.clientX, e.clientY);
    window.addEventListener('mousemove', onMove); window.addEventListener('mouseup', onUp);
  });
  g.addEventListener('click', (e) => e.stopPropagation());
  g.addEventListener('touchstart', (e) => {
    if (e.touches.length !== 1) return;
    e.stopPropagation(); e.preventDefault();
    start(e.touches[0].clientX, e.touches[0].clientY);
  }, { passive: false });
  g.addEventListener('touchmove', (e) => {
    if (!S.drag || e.touches.length !== 1) return;
    e.stopPropagation(); e.preventDefault();
    move(e.touches[0].clientX, e.touches[0].clientY);
  }, { passive: false });
  g.addEventListener('touchend', (e) => { e.stopPropagation(); end(); });
}
const round1 = (v) => Math.round(v * 10) / 10;

// Where the server counts a piece as "on" a location (games/cos/control.py):
// within this distance of it, nearer to it than to any other location, and not
// on a square of a control block (those are read as markers).
const ON_LOC = { major: 46, minor: 24 };
const ON_SQUARE = 11, PITCH = 18.15;
let _squares = null;
function squaresAll() {
  if (!_squares) _squares = _def.locations.flatMap(l => l.blk ? [0, 1, 2].map(i => [l.blk[0] + i * PITCH, l.blk[1]]) : []);
  return _squares;
}
// Clearly nearer to l than to any other location (2 units to spare, so that
// rounding never hands the piece to a neighbour).
function clearlyAt(l, x, y) {
  const d = Math.hypot(l.x - x, l.y - y);
  return _def.locations.every(o => o === l || Math.hypot(o.x - x, o.y - y) > d + 2);
}
// The free spots of a location, from its centre outwards: every spot still
// counts as on the location, so a pile of devastation all counts.
export function locationSpots(l) {
  const R = ON_LOC[l.kind] || 24;
  const cand = [[l.x, l.y]];
  for (const [f, n] of [[0.38, 6], [0.72, 12], [0.9, 18]])
    for (let i = 0; i < n; i++) {
      const a = (i / n) * 2 * Math.PI + f;          // each ring a little turned, so the pieces show
      cand.push([l.x + Math.cos(a) * R * f, l.y + Math.sin(a) * R * f]);
    }
  return cand.filter(([x, y]) => clearlyAt(l, x, y)
    && !squaresAll().some(([sx, sy]) => Math.abs(sx - x) <= ON_SQUARE + 2 && Math.abs(sy - y) <= ON_SQUARE + 2));
}

// A new piece goes where the board was clicked; on a named location it goes
// onto the location, in its free spots (as many as "per click" says).
function placeAt(x, y) {
  const cap = capOf(S.pick);
  const room = cap != null ? cap - usedOf(S.pick) : 30;
  if (room <= 0) { S.pick = null; renderPalette(); renderSelbar(); return; }
  const n = Math.max(1, Math.min(30, S.pickN || 1, room));
  const ops = [];
  const l = S.tab === 'map' ? nearLocation(x, y) : null;
  if (l) {
    const spots = locationSpots(l);
    const taken = (sx, sy) => S.pieces.concat(ops).some(m => m.b === 'map' && Math.hypot(m.x - sx, m.y - sy) < 4);
    const free = spots.filter(([sx, sy]) => !taken(sx, sy));
    for (let k = 0; k < n; k++) {
      const [sx, sy] = free[k] || spots[k % spots.length];
      ops.push({ op: 'add', p: S.pick, b: 'map', x: round1(sx + (free[k] ? 0 : 1.5)), y: round1(sy + (free[k] ? 0 : 1.5)) });
    }
  } else {
    for (let k = 0; k < n; k++) ops.push({ op: 'add', p: S.pick, b: S.tab, x: round1(x + k * 7), y: round1(y - k * 7) });
  }
  ops.forEach((op, k) => S.pieces.push({ id: -Date.now() - k, p: op.p, b: op.b, x: op.x, y: op.y, f: 0, pending: true }));
  drawPieces();
  if (cap != null) { renderPalette(); renderSelbar(); }
  send(ops);
}

async function send(ops) {
  S.saving++;
  const gid = S.gid;
  try {
    const r = await S.ctx.api.cosBoard(gid, ops, S.ctx.faction());
    if (!S || S.gid !== gid) return;
    S.saving--;
    if (S.saving === 0 && !S.drag) { S.pieces = r.board.pieces; drawPieces(); renderSelbar(); }
    if (r.refused && r.refused.length) alert(r.refused.join('\n'));
  } catch (e) {
    if (S && S.gid === gid) S.saving--;
    alert(`The board was not saved: ${e.message || e}`);
    S.ctx.reload();
  }
}

// ── the chosen piece ─────────────────────────────────────────────────────────
function renderSelbar() {
  const bar = document.getElementById('cos-selbar');
  if (!bar) return;
  const m = S.sel != null ? S.pieces.find(x => x.id === S.sel) : null;
  if (S.pick && !m) {
    bar.hidden = false;
    bar.innerHTML = `<span>Placing <strong>${esc(pieceName(S.pick))}</strong>: click the board, as many times as you need.</span>
      <label class="text-xs" title="How many go down with each click: on a location they all count as on it">Per click
        <input type="number" id="cos-pick-n" min="1" max="30" step="1" value="${S.pickN || 1}" style="width:4rem"></label>
      <button class="btn-ghost btn-sm" data-act="cancel">Done</button>`;
    bar.querySelector('[data-act=cancel]').onclick = () => { S.pick = null; renderPalette(); renderSelbar(); };
    bar.querySelector('#cos-pick-n').onchange = (e) => {
      const v = Math.floor(Number(e.target.value));
      S.pickN = Number.isFinite(v) ? Math.max(1, Math.min(30, v)) : 1;
      e.target.value = S.pickN;
    };
    return;
  }
  if (!m) { bar.hidden = true; bar.innerHTML = ''; return; }
  const pc = _def.pieces[m.p] || {};
  const two = (pc.f || []).length > 1;
  const others = boardTabs().filter(t => t !== m.b);
  bar.hidden = false;
  bar.innerHTML = `<span><strong>${esc(pc.n || m.p)}</strong> · ${esc(whereText(m))}</span>
    ${two ? '<button class="btn-ghost btn-sm" data-act="flip">Flip</button>' : ''}
    <button class="btn-ghost btn-sm" data-act="copy" title="Put another one beside it">Another</button>
    <button class="btn-ghost btn-sm" data-act="top">To top</button>
    <select data-act="board" title="Send it to another board"><option value="">Send to…</option>${others.map(t => `<option value="${t}">${esc(boardLabel(t))}</option>`).join('')}</select>
    <button class="btn-ghost btn-sm" data-act="remove">Take off</button>`;
  const act = (a) => bar.querySelector(`[data-act=${a}]`);
  if (two) act('flip').onclick = () => { m.f = ((m.f || 0) + 1) % pc.f.length; drawPieces(); send([{ op: 'flip', id: m.id }]); };
  act('copy').onclick = () => {
    const op = { op: 'add', p: m.p, b: m.b, x: round1(m.x + 8), y: round1(m.y - 8), f: m.f || 0 };
    S.pieces.push({ id: -Date.now(), ...op, pending: true }); drawPieces(); send([op]);
  };
  act('top').onclick = () => { S.pieces = S.pieces.filter(x => x !== m).concat([m]); drawPieces(); send([{ op: 'top', id: m.id }]); };
  act('remove').onclick = () => {
    S.pieces = S.pieces.filter(x => x !== m); S.sel = null; drawPieces(); renderSelbar();
    send([{ op: 'remove', id: m.id }]);
  };
  act('board').onchange = (e) => {
    const t = e.target.value; if (!t) return;
    const b = _def.boards[t];
    // onto a Noble board: into the first slot with a noble, under its name
    const st = isNobles(t) ? nobles()[t] || {} : null;
    const k = st ? Number(Object.keys(st).sort((a, c) => a - c)[0] || 1) : 0;
    const at = st ? [((k - 1) % NOB.cols) * NOB.w + NOB.w / 2, Math.floor((k - 1) / NOB.cols) * NOB.h + NOB.head + 60] : [b.w / 2, b.h / 2];
    const op = { op: 'move', id: m.id, b: t, x: round1(at[0]), y: round1(at[1]) };
    Object.assign(m, { b: t, x: op.x, y: op.y }); S.sel = null;
    drawPieces(); renderSelbar(); send([op]);
  };
}

// ── under the board: the treasury and the 1110 situation, the set-up list ──
function renderExtra() {
  const box = document.getElementById('cos-extra');
  if (!box || !S) return;
  const cos = (S.game.game_variables || {}).cos || {};
  const b = _def.boards[S.tab];
  const ro = S.ctx.readOnly();
  if (S.tab === 'map') {
    const todo = cos.setup_todo || [];
    const done = new Set(cos.setup_done || []);
    const left = todo.length - todo.filter((_, i) => done.has(i)).length;
    box.innerHTML = todo.length ? `<details class="cos-todo" ${S.todoOpen ? 'open' : ''}><summary>1110 set-up to place by hand
        (${left ? `${left} of ${todo.length} to do` : 'all done ✓'})</summary>
      <p class="text-muted text-xs">The server has placed the year and turn, Baghdad's policy, the fervor, the Italian Quarters,
        Baalbek's breach and the Holy War targets, and set the treasuries, CP and VP. Tick an item when it is on the board: everyone sees it.</p>
      <ul>${todo.map((t, i) => `<li class="${done.has(i) ? 'cos-todo-done' : ''}"><label>
        <input type="checkbox" data-todo="${i}" ${done.has(i) ? 'checked' : ''} ${ro ? 'disabled' : ''}> ${esc(t)}</label></li>`).join('')}</ul></details>` : '';
    const det = box.querySelector('details');
    if (det) det.addEventListener('toggle', () => { S.todoOpen = det.open; });
    box.querySelectorAll('[data-todo]').forEach(cb => cb.addEventListener('change', async () => {
      cb.disabled = true;
      try { await S.ctx.api.cosYear(S.gid, { action: 'setup', n: Number(cb.dataset.todo) }, S.ctx.faction()); S.ctx.reload(); }
      catch (e) { alert(e.message || e); cb.checked = !cb.checked; cb.disabled = false; }
    }));
    return;
  }
  if (S.tab === 'trade') { box.innerHTML = ''; return; }
  if (isNobles(S.tab)) { renderNobles(box, b, ro); return; }
  const tr = (cos.treasury || {})[S.tab];
  box.innerHTML = `<div class="cos-treasury"><label>Treasury (econ)
      <input type="number" min="0" max="99999" id="cos-treasury-in" value="${tr ?? ''}" ${ro ? 'disabled' : ''}></label>
      ${ro ? '' : '<button class="btn-ghost btn-sm" id="cos-treasury-save">Save</button>'}</div>
    ${b.situation ? `<details class="cos-situation"><summary>The situation in 1110</summary><img loading="lazy" src="${IMG}${esc(b.situation)}" alt="The situation of ${esc(b.name)} in 1110"></details>` : ''}`;
  const save = box.querySelector('#cos-treasury-save');
  if (save) save.onclick = async () => {
    const v = Number(box.querySelector('#cos-treasury-in').value);
    if (!Number.isInteger(v) || v < 0) { alert('The treasury is a whole number, 0 or more.'); return; }
    save.disabled = true;
    try { await S.ctx.api.cosTreasury(S.gid, S.tab, v, S.ctx.faction()); S.ctx.reload(); }
    catch (e) { alert(e.message || e); }
    finally { save.disabled = false; }
  };
}

// ── the Noble boards: who sits where, the cards on them ─────────────────────
function renderNobles(box, b, ro) {
  const st = nobles()[S.tab] || {};
  const minors = S.tab === SHARED;
  const open = new Set(S.nobOpen || []);
  const full = Object.keys(st).map(Number).sort((a, c) => a - c);
  const empty = []; for (let k = 1; k <= b.slots; k++) if (!st[k]) empty.push(k);
  const statIn = (pfx) => ['P', 'S', 'T'].map(k => `<label class="cos-nob-stat">${k}<input type="number" min="-20" max="20" step="1" data-${pfx}="${k}"></label>`).join('');
  const sign = (n) => (n > 0 ? `+${n}` : `${n}`);
  box.innerHTML = `<div class="cos-nobles">
    <div class="cos-nob-head"><label>Board <select id="cos-nob-board">${nobleBoards()
      .map(t => `<option value="${t}"${t === S.tab ? ' selected' : ''}>${esc(_def.boards[t].name)}</option>`).join('')}</select></label>
      <span class="text-muted text-xs">A noble's units and econ go in its slot, under the line: pick them on the right, or send a piece here from the map.
        The 9th copy of a stack marker goes there too, to mark the noble that holds that title.
        The stats are read from the card's name, like "Eastern Noble (P7 S5 T2)"; the numbers, when given, win.</span></div>
    ${full.map(k => { const nb = st[k], tot = totalsOf(nb);
      return `<details class="cos-nob" data-slot="${k}"${open.has(k) ? ' open' : ''}><summary><strong>${k}. ${esc(nb.name)}</strong>
        ${tot ? `<span class="cos-nob-tot" title="${esc(`Printed: P ${nb.base.P} S ${nb.base.S} T ${nb.base.T}`)}">P ${tot.P} · S ${tot.S} · T ${tot.T}</span>` : '<span class="text-muted">no stats</span>'}
        ${nb.owner ? `<span class="text-muted">${esc(MINOR_LABEL[nb.owner] || TAB_LABEL[nb.owner] || nb.owner)}</span>` : ''}</summary>
        <ul class="cos-nob-mods">${(nb.mods || []).map((m, i) => `<li>${esc(m.name)} <span class="text-muted">(${['P', 'S', 'T'].map(x => `${x}${sign((m.d || {})[x] || 0)}`).join(' ')})</span>
          ${ro ? '' : `<button class="btn-ghost btn-xs" data-unmod="${i}" title="Take this card off the noble">✕</button>`}</li>`).join('') || '<li class="text-muted">No card on this noble yet.</li>'}</ul>
        ${ro ? (nb.note ? `<p class="text-xs">${esc(nb.note)}</p>` : '') : `<div class="cos-nob-row"><input type="text" maxlength="80" placeholder="A card on it: Faction Head (P+3 S+2 T+1)" data-mod-name>
          ${statIn('mod')}<button class="btn-ghost btn-sm" data-act="mod">Add</button></div>
        <div class="cos-nob-row"><input type="text" maxlength="160" placeholder="Note" value="${esc(nb.note || '')}" data-note>
          <button class="btn-ghost btn-sm" data-act="note">Save note</button>
          <button class="btn-ghost btn-sm" data-act="clear" title="The noble leaves the slot; its pieces stay where they are">Clear the slot</button></div>`}
      </details>`; }).join('') || '<p class="text-muted text-xs">No noble on this board yet.</p>'}
    ${ro || !empty.length ? '' : `<div class="cos-nob-row cos-nob-new"><strong>A noble into</strong>
      <select data-new-slot>${empty.map(k => `<option value="${k}">slot ${k}</option>`).join('')}</select>
      <input type="text" maxlength="80" placeholder="Eastern Noble (P7 S5 T2)" data-new-name>
      ${minors ? `<select data-new-owner><option value="">whose?</option>${MINOR_IDS.map(p => `<option value="${p}">${esc(MINOR_LABEL[p])}</option>`).join('')}</select>` : ''}
      ${statIn('new')}<button class="btn-ghost btn-sm" data-act="seat">Seat</button></div>`}
  </div>`;
  box.querySelector('#cos-nob-board').onchange = (e) => showTab(e.target.value);
  box.querySelectorAll('details.cos-nob').forEach(d => d.addEventListener('toggle', () => {
    const k = Number(d.dataset.slot), o = new Set(S.nobOpen || []);
    d.open ? o.add(k) : o.delete(k); S.nobOpen = [...o];
  }));
  if (ro) return;
  const stats = (root, pfx) => {
    const v = {}; let any = false;
    root.querySelectorAll(`[data-${pfx}]`).forEach(i => { if (i.value !== '') { v[i.dataset[pfx]] = Math.trunc(Number(i.value)); any = true; } });
    return any ? v : null;
  };
  const go = async (ops, btn) => {
    if (btn) btn.disabled = true;
    try {
      const r = await S.ctx.api.cosNobles(S.gid, ops, S.ctx.faction());
      if (r.refused && r.refused.length) alert(r.refused.join('\n'));
      S.game.game_variables = { ...(S.game.game_variables || {}), cos_nobles: r.nobles };
      drawSlots(); renderExtra(); drawPieces();
    } catch (e) { alert(e.message || e); if (btn) btn.disabled = false; }
  };
  const seat = box.querySelector('[data-act=seat]');
  if (seat) seat.onclick = () => {
    const row = seat.closest('.cos-nob-row');
    const name = row.querySelector('[data-new-name]').value.trim();
    if (!name) { alert('Name the noble.'); return; }
    const op = { op: 'seat', board: S.tab, slot: Number(row.querySelector('[data-new-slot]').value), name, stats: stats(row, 'new') };
    const ow = row.querySelector('[data-new-owner]'); if (ow && ow.value) op.owner = ow.value;
    go([op], seat);
  };
  box.querySelectorAll('details.cos-nob').forEach(d => {
    const slot = Number(d.dataset.slot), base = { board: S.tab, slot };
    d.querySelectorAll('[data-unmod]').forEach(x => { x.onclick = () => go([{ op: 'unmod', ...base, k: Number(x.dataset.unmod) }], x); });
    const a = (n) => d.querySelector(`[data-act=${n}]`);
    a('mod').onclick = () => {
      const name = d.querySelector('[data-mod-name]').value.trim();
      if (!name) { alert('Name the card.'); return; }
      go([{ op: 'mod', ...base, name, d: stats(d, 'mod') }], a('mod'));
    };
    a('note').onclick = () => go([{ op: 'note', ...base, note: d.querySelector('[data-note]').value }], a('note'));
    a('clear').onclick = () => { if (confirm(`Clear slot ${slot}?`)) go([{ op: 'clear', ...base }], a('clear')); };
  });
}
const MINOR_LABEL = { aleppo: 'Aleppo', damascus: 'Damascus', danishmends: 'Danishmends', edessa: 'Edessa', hethumids: "Het'umids",
  mosul: 'Mosul', rubenids: 'Rubenids', tripoli: 'Tripoli', vasilids: 'Vasilids' };
const MINOR_IDS = Object.keys(MINOR_LABEL);

// ── find a location ──────────────────────────────────────────────────────────
function wireSearch(host) {
  const inp = host.querySelector('#cos-loc-search');
  const res = host.querySelector('#cos-loc-results');
  const norm = (s) => String(s || '').normalize('NFKD').replace(/[̀-ͯ]/g, '').toLowerCase();
  inp.addEventListener('input', () => {
    const q = norm(inp.value.trim());
    if (q.length < 2) { res.classList.add('hidden'); res.innerHTML = ''; return; }
    const hits = _def.locations.filter(l => norm(l.name).includes(q) || norm(l.alt).includes(q)).slice(0, 12);
    res.innerHTML = hits.map(l => `<div class="user-search-item" data-loc="${esc(l.id)}">${esc(l.name)}${l.alt ? ` <span class="text-muted">(${esc(l.alt)})</span>` : ''}</div>`).join('')
      || '<div class="user-search-item text-muted">No location by that name</div>';
    res.classList.remove('hidden');
    res.querySelectorAll('[data-loc]').forEach(d => d.addEventListener('click', () => {
      res.classList.add('hidden'); inp.value = '';
      focusLocation(d.dataset.loc);
    }));
  });
  inp.addEventListener('blur', () => setTimeout(() => res.classList.add('hidden'), 200));
}
function focusLocation(id) {
  const l = _def.byLoc[id]; if (!l || !S.view) return;
  const { root, ctrl, selLayer } = S.view;
  const r = root.getBoundingClientRect();
  const w = Number((root.getAttribute('viewBox') || '').split(/\s+/)[2]);
  if (w > 700) ctrl.zoomAt(r.left + r.width / 2, r.top + r.height / 2, 600 / w);
  ctrl.centerOn(l.x, l.y);
  const ring = svg('circle', { cx: l.x, cy: l.y, r: REACH[l.kind] + 10, class: 'cos-flash' }, selLayer);
  setTimeout(() => ring.remove(), 2500);
}

export const _cos = { get state() { return S; }, place: (x, y) => placeAt(x, y), focus: focusLocation, showTab };
