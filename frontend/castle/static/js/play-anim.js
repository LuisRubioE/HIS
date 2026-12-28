// What the others have just played, shown on the map: the card, their counters going from one place to
// the other, the dice, the outcome (the owner, 26 Dec 2026; the idea is the Twilight Struggle page's).
// TM and IE. It is told from the journal's lines, so it shows nothing that the journal does not, and with
// the game's own counters. It never asks for anything and never waits: a click on the map, or ⏭, ends it.
//
// beatsOf (the lines → what is shown) is pure and has its tests (e2e/castle/anim.test.js); animate draws it.

const KEY = 'castle-anim';
export const SPEEDS = { off: 0, slow: 1.7, normal: 1, fast: 0.55 };
export const animSpeed = () => { let v; try { v = localStorage.getItem(KEY); } catch (_) { /* private mode */ } return v in SPEEDS ? v : 'normal'; };
export const setAnimSpeed = (v) => { try { localStorage.setItem(KEY, v in SPEEDS ? v : 'normal'); } catch (_) { /* private mode */ } };
const calm = () => matchMedia('(prefers-reduced-motion: reduce)').matches;

// ── from a line of the journal to what is seen ───────────────────────────────────────────────────────
/** "4R Castile + 2M Castile + Isabella (1 stay)" → [{ n, unit, power }, { name }] */
export function unitsOf(what) {
  const s = Array.isArray(what) ? what.join(' + ') : String(what || '');
  return s.replace(/\([^)]*\)/g, '').split(/\s+\+\s+|,\s+/).map(x => x.trim()).filter(Boolean).map(x => {
    const m = /^(\d+)\s?(NS|corsairs?|[RMCA])\s+(.+)$/.exec(x);
    return m ? { n: +m[1], unit: m[2][0] === 'c' ? 'corsair' : m[2], power: m[3] } : { name: x };
  });
}
const dice = (label, x) => (x && Array.isArray(x.dice) && x.dice.length ? { label, dice: x.dice, hits: x.hits } : null);
// one line → its beats; `mem`: what an earlier line of the same fight said (where it is)
function tmBeats(e, d, mem) {
  const t = e.action_type;
  if (t === 'tm_move') return [{ t: 'move', from: d.from, to: d.to, units: unitsOf(d.parts) }];
  if (t === 'tm_engage_start' || t === 'tm_naval_start') { mem[d.id] = { at: d.to }; return [{ t: 'move', from: d.from, to: d.to, units: unitsOf(d.what), hold: true }]; }
  if (t === 'tm_naval_combat' || t === 'tm_battle_start' || t === 'tm_assault_start') { mem[d.id] = { at: d.place }; return [{ t: 'mark', at: [d.place], tone: 'fight' }]; }
  if (t === 'tm_engage_intercept' || t === 'tm_naval_intercept') {
    if (!d.tried) return [];
    const at = d.to || mem[d.id]?.at;
    return [{ t: 'dice', at: d.space, rows: [dice('', d)], total: d.total, ok: !!d.success }, ...(d.success && at ? [{ t: 'move', from: d.space, to: at, units: unitsOf(d.what), quick: true }] : [])];
  }
  if (t === 'tm_engage_avoid' || t === 'tm_naval_avoid') {
    if (!d.tried) return [];
    const at = mem[d.id]?.at;
    return [{ t: 'dice', at, rows: [dice('', d)], total: d.total, ok: !!d.success }, ...(d.success && at ? [{ t: 'move', from: at, to: d.to, units: unitsOf(d.what), quick: true }] : [])];
  }
  if (t === 'tm_battle_roll' || t === 'tm_assault_roll' || t === 'tm_naval_roll') {
    mem[d.id] = { at: d.place };
    return [{ t: 'dice', at: d.place, rows: [dice('Attacker', d.attacker), dice('Defender', d.defender)], big: true }];
  }
  if (t === 'tm_battle_result' || t === 'tm_naval_result') return [{ t: 'mark', at: [d.place || mem[d.id]?.at], tone: d.winner === 'att' ? 'att' : 'def' }];
  if (t === 'tm_assault_result') return [{ t: 'mark', at: [d.place], tone: d.success ? 'att' : 'def', units: d.success ? (d.captured || []).map(name => ({ name })) : [] }];
  if (t === 'tm_battle_retreat' || t === 'tm_naval_retreat') { const at = mem[d.id]?.at; return !d.to ? [] : d.what && at ? [{ t: 'move', from: at, to: d.to, units: unitsOf(d.what) }] : [{ t: 'arrow', from: at, to: d.to }]; }
  if (t === 'tm_engage_losses' || t === 'tm_naval_losses') { const at = d.place || mem[d.id]?.at; return d.lost && at ? [{ t: 'mark', at: [at], units: unitsOf(d.lost), tone: 'lost' }] : []; }
  if (t === 'tm_winter_home') return (d.moves || []).length ? [{ t: 'moves', list: d.moves.map(m => ({ from: m.from, to: m.to })) }] : [];
  if (t === 'tm_battle_capture') return [{ t: 'mark', at: [mem[d.id]?.at], units: (d.leaders || []).map(name => ({ name })), tone: 'def' }];
  if (t === 'tm_siege_start') return [{ t: 'mark', at: [d.place], tone: 'fight' }];
  if (t === 'tm_piracy_roll' || t === 'tm_piracy_defence') return [{ t: 'dice', at: mem[d.id]?.at, rows: [dice('', d)], big: true }];
  if (t === 'tm_piracy_start') { mem[d.id] = { at: d.zone }; return [{ t: 'mark', at: [d.zone], tone: 'fight' }]; }
  if (t === 'tm_foreign_war_start') return [{ t: 'say' }];
  if (t === 'tm_spring_deploy') return [{ t: 'move', from: d.from, to: d.to, units: [...springUnits(d.detail), ...(d.leaders || []).map(name => ({ name }))] }];
  if (t === 'tm_nao_voyage') return [{ t: 'move', from: d.from, to: d.to, units: (d.moved || []).map(nao => ({ nao })) }];
  if (t === 'tm_action') return [{ t: 'mark', at: 'text', text: d.where, act: d.action, tone: 'own' }];
  if (['tm_event', 'tm_settlement_founded', 'tm_dow', 'tm_minor_resolved', 'tm_deal_carried_out'].includes(t)) return [{ t: 'mark', at: 'line', tone: 'own' }];
  return [];
}
// "3 Nasrids regulars" → 3 R of Nasrids
const KIND = { regular: 'R', militia: 'M', cavalry: 'C', artillery: 'A', squadron: 'NS' };
const springUnits = (l) => (l || []).map(x => /^(\d+)\s+(.+?)\s+(regular|militia|cavalry|artillery|squadron)/i.exec(x)).filter(Boolean).map(m => ({ n: +m[1], unit: KIND[m[3].toLowerCase()], power: m[2] }));

function ieBeats(e, d) {
  const t = e.action_type, sp = (x) => String(x || '').split('|')[0];
  const ty = (l) => (l || []).filter(x => typeof x === 'string').map(type => ({ type }));
  if ((t === 'ie_move' || t === 'ie_war_move') && d.from && d.to) return [{ t: 'move', from: d.from, to: d.to, units: ty(d.units) }];
  if (t === 'ie_recruit') return [{ t: 'mark', at: [d.space], units: d.counter ? [{ type: d.counter }] : [], tone: 'own' }];
  if (t === 'ie_land_battle_start') return [{ t: 'arrow', from: sp(d.att), to: sp(d.dfn), tone: 'fight' }];
  if (t === 'ie_naval_start') return [{ t: 'mark', at: [sp(d.space)], tone: 'fight' }];
  if (t === 'ie_land_battle' || t === 'ie_naval_battle') {
    const die = (k) => { const v = d[`${k}_die`] ?? d.dice?.[k] ?? d[`${k === 'att' ? 'attacker' : 'defender'}_die`]; return v == null ? [] : [].concat(v); };
    return [{ t: 'dice', at: sp(d.dfn || d.space), rows: [dice('Attacker', { dice: die('att') }), dice('Defender', { dice: die('def') })], big: true }];
  }
  if (t === 'ie_land_battle_done' || t === 'ie_naval_done') return [{ t: 'mark', at: [sp(d.dfn || d.space)], tone: d.victor === 'att' ? 'att' : 'def' }];
  if (['ie_influence', 'ie_pacify', 'ie_war_declare', 'ie_war_end', 'ie_industrialization_roll'].includes(t)) return [{ t: 'mark', at: d.space ? [d.space] : 'line', tone: 'own' }];
  return [];
}

/** The beats of some lines of the journal (oldest first). At most `max`: of a long play, the end is kept. */
export function beatsOf(code, lines, { max = 16 } = {}) {
  const mem = {}, out = [];
  for (const e of lines) {
    const d = e.action_data || {}, t = e.action_type;
    if (t === 'play_event' || t === 'play_ops') { out.push({ t: 'card', nid: d.card_natural_id || null, e }); continue; }
    if (t === 'player_passed') { out.push({ t: 'say', e }); continue; }
    for (const b of (code === 'ie' ? ieBeats : tmBeats)(e, d, mem)) {
      if (b.rows) { b.rows = b.rows.filter(Boolean); if (!b.rows.length) continue; }
      const p = out[out.length - 1];
      // several builds in a row are one look at the map
      if (p && b.t === 'mark' && p.t === 'mark' && p.at === 'text' && b.at === 'text' && !p.more?.[3]) { (p.more = p.more || []).push({ ...b, e }); continue; }
      out.push({ ...b, e });
    }
  }
  if (out.length <= max) return out;
  const card = out.find(b => b.t === 'card');
  const tail = out.slice(-(card ? max - 1 : max));
  return card && !tail.includes(card) ? [card, ...tail] : tail;
}

// ── drawing ──────────────────────────────────────────────────────────────────────────────────────────
const NS = 'http://www.w3.org/2000/svg';
const el = (n, a, p) => { const x = document.createElementNS(NS, n); for (const k in a) x.setAttribute(k, a[k]); p?.appendChild(x); return x; };
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
// How much of the foot of the map is out of sight, under the window or under the hand (--foot, castle.css):
// what is written at the foot goes above it. On a phone the hand is a sheet, gone when it shuts, and what is
// always at the foot is the bar of the parts (audit 4, PAGEC-6)
let _host = null, _foot = 0;
export function atFoot(host) {
  if (host) _host = host;
  if (!_host?.isConnected) return;
  const m = _host.getBoundingClientRect(), d = document.querySelector(innerWidth > 1100 || _host.id !== 'tm-board-canvas' ? '.tm-shell-hand.is-dock' : '#tm-phone-nav')?.getBoundingClientRect();
  const end = d && d.height && d.left < m.right && d.top < innerHeight ? Math.min(innerHeight, d.top) : innerHeight;
  _host.style.setProperty('--foot', `${Math.round(Math.max(0, Math.min(m.height - 140, m.bottom - end)))}px`);
}
if (typeof window !== 'undefined') ['scroll', 'resize'].forEach(t => window.addEventListener(t, () => { if (!_foot) _foot = requestAnimationFrame(() => { _foot = 0; atFoot(); }); }, { passive: true }));

let R = null;
export const animOn = () => !!R;
export function stopAnim() {
  if (!R) return;
  const r = R; R = null;
  clearTimeout(r.timer); cancelAnimationFrame(r.raf); r.next = null;
  r.layer.remove(); r.box?.remove(); r.dim?.forEach(x => { x.style.opacity = ''; });
  document.removeEventListener('pointerdown', r.away, true);
  document.body.classList.remove('tm-anim-on');
  r.o.done?.();
}
export function skipBeat() { if (R) { clearTimeout(R.timer); cancelAnimationFrame(R.raf); R.next?.(); } }

/* o: { code, lines, kit (tm-map.js tmAnimKit, ie-map.js ieAnimKit: the map, its places and its counters), inText(text) → [ids],
 *      cardPic(nid) → src | null, lineHtml(e), dieHtml, who(e), color(e), done,
 *      quiet: no box of its own (the impulse is being told in tm-replay.js), diceAt() → where the dice are put then } */
export function animate(o) {
  stopAnim();
  const speed = SPEEDS[animSpeed()];
  const beats = speed ? beatsOf(o.code, o.lines, { max: o.quiet ? 8 : 14 }) : [];
  if (!beats.length) { o.done?.(); return false; }
  const k = o.kit, layer = el('g', { class: 'tm-anim', 'pointer-events': 'none' }, k.root());
  R = { o, k, beats, at: -1, speed, layer, dim: [] };
  if (!o.quiet) {
    const box = R.box = document.createElement('div');
    box.className = 'tm-anim-box'; box.setAttribute('role', 'status');
    ['mousedown', 'touchstart', 'wheel', 'click'].forEach(t => box.addEventListener(t, ev => ev.stopPropagation(), { passive: true }));
    box.innerHTML = `<div class="tm-anim-c"></div><div class="tm-anim-f"><i class="tm-anim-p"></i><button type="button" class="btn-ghost btn-sm" data-n title="The next thing that happened">⏭</button>
      <select title="How fast the plays of the others are shown" aria-label="How fast the plays of the others are shown">${[['slow', 'Slow'], ['normal', 'Normal'], ['fast', 'Fast'], ['off', 'Do not show them']].map(([v, t]) => `<option value="${v}"${v === animSpeed() ? ' selected' : ''}>${t}</option>`).join('')}</select>
      <button type="button" class="btn-ghost btn-sm" data-x title="Close" aria-label="Close">✕</button></div>`;
    box.querySelector('[data-n]').addEventListener('click', skipBeat);
    box.querySelector('[data-x]').addEventListener('click', stopAnim);
    box.querySelector('select').addEventListener('change', (ev) => { setAnimSpeed(ev.target.value); if (!SPEEDS[ev.target.value]) stopAnim(); else if (R) R.speed = SPEEDS[ev.target.value]; });
    // a phone: under the map, over the bar, as the impulses told one by one
    (matchMedia('(max-width: 700px)').matches && !document.body.classList.contains('tm-table-mode') ? document.body : k.host).appendChild(box);
  }
  // the map is touched: the player is at work, and the telling makes room
  R.away = (ev) => { if (R && !R.box?.contains(ev.target) && R.k.host.contains(ev.target)) stopAnim(); };
  document.addEventListener('pointerdown', R.away, true);
  document.body.classList.add('tm-anim-on');
  step();
  return true;
}
const wait = (ms) => { const r = R; r.next = step; r.timer = setTimeout(() => { if (R === r) step(); }, ms * r.speed); };
const LAST = 900;
function step() {
  if (!R) return;
  clearTimeout(R.timer); cancelAnimationFrame(R.raf);
  R.at++;
  R.layer.replaceChildren(); R.dim.forEach(x => { x.style.opacity = ''; }); R.dim = [];
  const b = R.beats[R.at];
  if (!b) { stopAnim(); return; }
  if (!R.k.root()?.isConnected) { stopAnim(); return; }
  if (!R.layer.isConnected) R.k.root().appendChild(R.layer);
  caption(b);
  const last = R.at === R.beats.length - 1 ? LAST : 0;
  if (b.t === 'card') wait((R.o.quiet ? 300 : 1700) + last);
  else if (b.t === 'move') slide(b, last);
  else if (b.t === 'arrow') { arrow(b); wait(1200 + last); }
  else if (b.t === 'dice') { ring([b.at], 'fight'); roll(b); wait((b.big ? 2300 : 1600) + last); }
  else if (b.t === 'moves') { b.list.forEach(arrow); wait(1700 + last); }
  else if (b.t === 'mark') { mark(b); wait(1400 + 350 * (b.more?.length || 0) + last); }
  else wait(1300 + last);
}
function caption(b) {
  const box = R.box; if (!box) return;
  atFoot(R.k.host);
  const o = R.o, pic = b.t === 'card' && b.nid ? o.cardPic(b.nid) : null;
  box.style.setProperty('--pc', o.color(b.e) || 'var(--leaf)');
  box.classList.toggle('has-card', !!pic);
  const lines = [b.e, ...(b.more || []).map(x => x.e)].map(e => `<div>${o.lineHtml(e)}</div>`).join('');
  const c = box.querySelector('.tm-anim-c');
  c.innerHTML = `${pic ? `<img src="${esc(pic)}" alt="">` : ''}<div class="tm-anim-t">${b.t === 'card' ? `<strong>${esc(o.who(b.e))}</strong>` : ''}${lines}</div>`;
  c.querySelectorAll('details, .log-card-desc').forEach(x => x.remove());
  // over the foot of the map, or over its head when it happens at the foot
  const v = (R.k.root().getAttribute('viewBox') || '').split(/\s+/).map(Number), p = at(b.to || (Array.isArray(b.at) ? b.at[0] : b.at !== 'text' && b.at !== 'line' ? b.at : null));
  if (p) box.classList.toggle('is-top', p.y > v[1] + v[3] * .6);
  box.querySelector('.tm-anim-p').style.width = `${Math.round((R.at + 1) / R.beats.length * 100)}%`;
}
const at = (x) => { const id = x == null ? null : R.k.idOf(x); return id ? R.k.place(id) : null; };
const px = () => { const v = (R.k.root().getAttribute('viewBox') || '0 0 1 1').split(/\s+/).map(Number), r = R.k.root().getBoundingClientRect(); return Math.max(v[2] / (r.width || 1), v[3] / (r.height || 1)); };      // board units in one pixel
// the place in sight: a map zoomed in goes to it
function see(...ps) {
  const v = (R.k.root().getAttribute('viewBox') || '').split(/\s+/).map(Number), q = ps.filter(Boolean);
  if (!q.length) return;
  const out = q.some(p => p.x < v[0] || p.y < v[1] || p.x > v[0] + v[2] || p.y > v[1] + v[3]);
  if (out) R.k.center(q.reduce((a, p) => a + p.x, 0) / q.length, q.reduce((a, p) => a + p.y, 0) / q.length);
}
function ring(ids, tone = 'own', delay = 0) {
  const ps = ids.map(at).filter(Boolean);
  see(...ps);
  ps.forEach(p => {
    const k = Math.max(1, 26 * px() / (p.r || 60)), y = p.kind === 'sea' ? p.y + 90 : p.y;
    const a = p.w && p.kind === 'box' ? el('rect', { x: p.x - p.w / 2 - 8, y: p.y - p.h / 2 - 8, width: p.w + 16, height: p.h + 16, rx: 12 }, R.layer) : el('circle', { cx: p.x, cy: y, r: (p.r || 60) * k + 14 }, R.layer);
    a.setAttribute('class', `tm-anim-r is-${tone}`); a.style.animationDelay = `${delay * R.speed}ms`;
    a.style.strokeWidth = String(Math.max(8, 4 * px()));
  });
  return ps;
}
// the counters of a force, one over the other as on the map; at least readable
function force(units, max = 6) {
  const arts = units.flatMap(u => R.k.art(u)).filter(Boolean), shown = arts.slice(0, max);
  const g = el('g', { class: 'tm-anim-u' }, R.layer);
  const big = Math.min(2.4, Math.max(1, 34 * px() / 84)), inner = el('g', { transform: `scale(${big.toFixed(3)})` }, g);
  shown.forEach((a, i) => el('image', { href: a.src, x: i * 15 - a.w / 2 - (shown.length - 1) * 7, y: -i * 15 - a.h / 2 + (shown.length - 1) * 7, width: a.w, height: a.h }, inner));
  return { g, n: shown.length };
}
const put = (g, x, y) => g.setAttribute('transform', `translate(${x.toFixed(1)},${y.toFixed(1)})`);
function arrow(b) {
  const a = at(b.from), z = at(b.to);
  if (z) ring([b.to], b.tone || 'own'); if (!a || !z) return;
  const dx = z.x - a.x, dy = z.y - a.y, l = Math.hypot(dx, dy) || 1, e = (z.r || 60) + 20;
  const w = Math.max(12, 5 * px()), tx = z.x - dx / l * e, ty = z.y - dy / l * e, h = w * 2.6;
  el('line', { x1: a.x, y1: a.y, x2: tx - dx / l * h, y2: ty - dy / l * h, class: 'tm-anim-l', 'stroke-width': w }, R.layer);
  el('polygon', { points: `${tx},${ty} ${tx - dx / l * h - dy / l * h * .6},${ty - dy / l * h + dx / l * h * .6} ${tx - dx / l * h + dy / l * h * .6},${ty - dy / l * h - dx / l * h * .6}`, class: 'tm-anim-h' }, R.layer);
}
function slide(b, last) {
  const a = at(b.from), z = at(b.to), r = R;
  if (!a || !z) { if (z || a) ring([b.to, b.from]); wait(1200 + last); return; }
  see(a, z);
  arrow({ from: b.from, to: b.to, tone: b.hold ? 'fight' : 'own' });
  const f = force(b.units || []);
  if (!f.n) { f.g.remove(); wait(1200 + last); return; }
  const y = (p) => (p.kind === 'sea' ? p.y + 70 : p.y);
  if (calm()) { put(f.g, z.x, y(z)); wait(1400 + last); return; }
  // they have already arrived on the map under it: that stack fades until these get there
  const there = R.k.root().querySelector(`.tm-stack[data-place="${CSS.escape(R.k.idOf(b.to))}"]`);
  if (there && !b.hold) { there.style.opacity = '.25'; R.dim.push(there); }
  put(f.g, a.x, y(a));
  const ms = Math.min(1700, Math.max(800, Math.hypot(z.x - a.x, z.y - a.y) / px() * 4)) * (b.quick ? .75 : 1);
  const lift = Math.min(60 * px(), Math.hypot(z.x - a.x, z.y - a.y) * .16);
  let t0 = null;
  const tick = (now) => {
    if (R !== r) return;
    t0 = t0 ?? now + 180 * r.speed;
    const k = Math.min(1, Math.max(0, (now - t0) / (ms * r.speed))), q = k < .5 ? 2 * k * k : 1 - (-2 * k + 2) ** 2 / 2;
    put(f.g, a.x + (z.x - a.x) * q, y(a) + (y(z) - y(a)) * q - Math.sin(Math.PI * q) * lift);
    if (k < 1) r.raf = requestAnimationFrame(tick);
    else { r.dim.forEach(x => { x.style.opacity = ''; }); wait(550 + last); }
  };
  r.next = step;
  r.raf = requestAnimationFrame(tick);
}
function mark(b) {
  [b, ...(b.more || [])].forEach((x, i) => {
    const o = R.o, ids = x.at === 'text' ? o.inText(x.text || '') : x.at === 'line' ? o.inText(plain(o.lineHtml(x.e))).slice(0, 12) : x.at;
    const ps = ring(ids.filter(Boolean), x.tone, i * 350), src = x.act ? R.k.action(x.act, x.e, x.text) : null;
    const arts = src ? [src] : (x.units || []).flatMap(u => R.k.art(u)).filter(Boolean).slice(0, 4);
    ps.slice(0, 1).forEach(p => arts.forEach((a, j) => {
      const k = Math.min(2.4, Math.max(1, 34 * px() / 84)), g = el('g', { transform: `translate(${p.x + j * 40 * k},${p.y - (p.r || 60) - 30 * k})` }, R.layer);
      const im = el('image', { href: a.src, x: -a.w * k / 2, y: -a.h * k / 2, width: a.w * k, height: a.h * k, class: `tm-anim-pop${x.tone === 'lost' ? ' is-lost' : ''}` }, g);
      im.style.animationDelay = `${i * 350 * R.speed}ms`;
    }));
  });
}
const plain = (h) => { const d = document.createElement('div'); d.innerHTML = h; d.querySelectorAll('details, .log-card-desc').forEach(x => x.remove()); return d.textContent; };
// the dice as they fell: on the caption, or on the box that tells the impulse
function roll(b) {
  const c = R.box?.querySelector('.tm-anim-t') || R.o.diceAt?.(); if (!c) return;
  c.querySelector('.tm-anim-d')?.remove();
  const d = document.createElement('div'); d.className = 'tm-anim-d';
  d.innerHTML = b.rows.map(r => `<div class="tm-anim-dr">${r.label ? `<span>${r.label}</span>` : ''}<span class="tm-dice-grp">${r.dice.map((v, i) => R.o.dieHtml(v, calm() ? '' : 'rolling', i * 0.07)).join('')}</span>${r.hits != null ? `<b>${r.hits}</b>` : b.total != null ? `<b>= ${b.total}</b>` : ''}</div>`).join('');
  c.appendChild(d);
}

// ── what is new ──────────────────────────────────────────────────────────────────────────────────────
// The lines that others wrote since the page last looked: on opening, the last play of what is new since the
// last visit; with the page open, each thing as it comes.
const _news = { gid: null, seen: 0, wait: [], timer: null };
/** o: { code, gameId, entries (oldest first), isNew(e): since the last visit, mine(e), isStruck(seq), groups() → the journal's, show(lines) → was it shown?, busy() } */
export function playNews(o) {
  const n = _news, max = o.entries.reduce((m, e) => Math.max(m, e.sequence_number || 0), 0);
  let lines;
  if (n.gid !== o.gameId) {
    stopAnim();
    Object.assign(n, { gid: o.gameId, wait: [] });
    const told = (g) => g.lines.filter(e => o.isNew(e) && !o.mine(e) && !o.isStruck(e.sequence_number));
    lines = o.groups().map(told).filter(l => beatsOf(o.code, l).some(b => b.t !== 'say')).pop() || [];
  } else lines = o.entries.filter(e => (e.sequence_number || 0) > n.seen);
  n.seen = max;
  lines = lines.filter(e => !o.mine(e) && !o.isStruck(e.sequence_number) && !n.wait.includes(e));
  if (lines.length) n.wait.push(...lines);
  n.o = o;
  if (n.wait.length) soon(700);       // the map is drawn first
}
function soon(ms) { clearTimeout(_news.timer); _news.timer = setTimeout(tell, ms); }
function tell() {
  const n = _news, o = n.o;
  if (!n.wait.length || !o) return;
  if (document.hidden) return;                      // told when the page is looked at again
  if (R && !R.o.quiet) return;                      // after this one (its end calls again)
  if (o.busy()) { n.wait = []; return; }            // the player is at work: the journal has it
  const lines = n.wait; n.wait = [];
  o.show(lines, () => soon(150));
}
if (typeof document !== 'undefined') document.addEventListener('visibilitychange', () => { if (!document.hidden && _news.wait.length) soon(900); });
