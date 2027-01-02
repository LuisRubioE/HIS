import { toast, onlyLost } from './toast.js?v=3';
import { cardsAsText } from './card-text.js?v=1';
import { nowHost, shellPart, shellShow, shellSheet, shellNarrow, toolsHost, shellFullScreen } from './tm-shell.js?v=15';
import { dieHtml } from './tm-dice.js?v=16';       // the same version as castle-app.js
import { fightOddsHtml } from './tm-odds.js?v=3';
// alert() no longer stops the page: a toast says the same (toast.js)
const alert = (m) => toast(m, 'notice');
// Tanto Monta map for CASTLE: state, moves and the place panel.
//
// The board state is game_variables.tm_markers, one entry per physical piece:
//   { kind:'unit',    space, ctype, v, face? }   a counter of the force pool
//   { kind:'leader',  space, id }
//   { kind:'nao',     space, id, damaged? }
//   { kind:'control', space, power, shape }      square / triangle / hex
//   { kind:'status',  space, type }              fortress, unrest, plague…
//   { kind:'mesta',   space }
// One entry per counter means the server's three-way merge composes moves by
// different players for free: moving a "4" removes one counter and adds one.
//
// Land units come in denominations (1, 2, 4, 6; cavalry and minor regulars
// carry a different value on each face) and the pool is limited, so every
// change goes through `solve`: it finds counters for the strengths wanted,
// from those in the stack plus those left in the pool, using as few counters
// as it can. If no set of counters makes the number, the move is refused —
// as at the table.

const ESC = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const J = (x) => JSON.parse(JSON.stringify(x === undefined ? null : x));
const canon = (x) => Array.isArray(x) ? '[' + x.map(canon).join(',') + ']'
  : (x && typeof x === 'object') ? '{' + Object.keys(x).sort().map(k => JSON.stringify(k) + ':' + canon(x[k])).join(',') + '}'
  : JSON.stringify(x === undefined ? null : x);
const same = (a, b) => canon(a) === canon(b);
const UNIT_LABEL = { inf: 'infantry', cav: 'cavalry', art: 'siege artillery', reg: 'regulars', order: 'Military Orders', ns: 'naval squadrons' };
const FACE_LABEL = { R: 'regulars', M: 'militia', S: 'squadrons', C: 'corsairs' };
const FACE_SHORT = { R: 'R', M: 'M', S: 'NS', C: 'corsair' };
const UNIT_SHORT = { cav: 'C', art: 'A', reg: 'R', order: 'MO' };
// Markers a player places by hand. Settlement and resource markers are not
// among them: the map draws those from the Settlements & Caravans panel.
const STATUS = [['fortress', 'Fortress'], ['unrest', 'Unrest'], ['plague', 'Plague'], ['mesta', 'Mesta']];
const STATUS_LABEL = Object.fromEntries([...STATUS, ['settlement_portugal', 'Portuguese settlement'], ['settlement_spain', 'Spanish settlement'],
  ['settlement_france', 'French settlement'], ['settlement_muslim', 'Muslim settlement'],
  ['resource_caravan', 'Caravan resource'], ['resource_naval', 'Naval resource']]);

let S = null;   // { def, game, ctx, markers, base, dirty, ctrl, place, saving, queue }

// ── counters and the pool ─────────────────────────────────────────────────
function cat(ct) { return S.def.catalog[ct]; }
function clsOf(m) {   // stack class of a unit marker: owner, unit type, face where faces differ in kind
  const c = cat(m.ctype); if (!c) return null;
  const face = (c.unit === 'inf' || c.unit === 'ns') ? (m.face || c.default_face || (c.unit === 'ns' ? 'S' : 'R')) : '';
  // a squadron on loan (9.2): the receiver's to move and fight, its own counter kept (4th part)
  return m.lent_to && c.unit === 'ns' ? `${m.lent_to}|ns|${face}|${m.ctype}` : `${c.power}|${c.unit}|${face}`;
}
function unitPower(m) { return m.lent_to || cat(m.ctype)?.power; }
function clsParts(cls) { const [power, unit, face, ct] = cls.split('|'); return { power, unit, face, ct }; }
function lentNote(ct) { return ct ? ` (lent by ${S.def.powers[cat(ct)?.power]?.name || cat(ct)?.power})` : ''; }
function clsLabel(cls) {
  const { power, unit, face, ct } = clsParts(cls);
  return `${S.def.powers[power]?.name || power} ${face ? FACE_LABEL[face] : UNIT_LABEL[unit]}${lentNote(ct)}`;
}
function clsShort(cls, n) {
  const { power, unit, face, ct } = clsParts(cls);
  return `${n}${face ? FACE_SHORT[face] : (UNIT_SHORT[unit] || unit)} ${S.def.powers[power]?.name || power}${lentNote(ct)}`;
}
function kindsFor(cls) {   // counter kinds a class can be made of
  const { power, unit, face, ct: lentCt } = clsParts(cls);
  if (lentCt) return [{ ct: lentCt, values: [1] }];
  let ks = Object.entries(S.def.catalog).filter(([, c]) => c.power === power && c.unit === unit
    && (unit !== 'ns' || c.faces.some(f => f.face === face)));
  const plain = ks.filter(([, c]) => !c.special);
  // 20.2: only events bring the Ottomans, so all their counters make change, the crossed swords ones last
  if (plain.length) ks = power === 'ottoman' ? [...ks.filter(([, c]) => c.special), ...plain] : plain;
  return ks.map(([ct, c]) => ({ ct, values: [...new Set(c.faces.filter(f => !face || !f.face || f.face === face).map(f => f.v))] }));
}
const SET_ASIDE = 'set_aside';   // the scenario's counters not yet available (games/tm/set_aside.py)
const SET_ASIDE_WHEN = { turn4: 'at the start of Turn 4', zahara: 'with Muley Hacén Seizes Zahara', algiers: 'with the Algiers Regency' };
// Counters no power builds: only events bring them (Scenario Book, 1470 setup; the
// events place them, games/tm/events.py and ov_war.py). The Force pool says so.
const EVENT_ONLY = {
  'castile.order.1': 'Cardinal Cisneros Regent',
  'spain.nsw': 'the Ottoman-Venetian War', 'aragon.reg.1w': 'the Ottoman-Venetian War',
  'venice.nsw': 'the Ottoman-Venetian War', 'venice.reg.1w': 'the Ottoman-Venetian War',
  'ottoman.reg.1': 'Ottomans Seize Otranto, the Algiers Regency, the Ottoman-Venetian War',
  'ottoman.reg.1w': 'the Ottoman-Venetian War', 'ottoman.ns': 'the Ottoman-Venetian War',
};
function onBoard(ct, list = S.markers) { return list.filter(m => m.kind === 'unit' && m.ctype === ct).length; }
function poolLeft(ct, list = S.markers) { return (cat(ct)?.count || 0) - onBoard(ct, list); }
function stackAt(place, cls, list = S.markers) { return list.filter(m => m.kind === 'unit' && m.space === place && clsOf(m) === cls); }
const sum = (ms) => ms.reduce((t, m) => t + (m.v || 0), 0);

// Find counters for each target strength, drawing at most avail[k] counters of
// kind k in all. Returns [[{ct,v}…] per target] using the fewest counters, or null.
function solve(kinds, avail, targets) {
  const memo = new Map();
  const n = kinds.length;
  function rec(i, rem) {
    if (rem.every(r => r === 0)) return { cost: 0, picks: [] };
    if (i === n) return null;
    const key = i + ':' + rem.join(',');
    if (memo.has(key)) return memo.get(key);
    const { values } = kinds[i];
    const cap = avail[i];
    let best = rec(i + 1, rem);
    // enumerate how many counters of this kind go to each target, at each face
    const slots = [];
    rem.forEach((_, t) => values.forEach(v => slots.push([t, v])));
    const cnt = new Array(slots.length).fill(0);
    function walk(si, used, r) {
      if (si === slots.length) {
        if (used === 0) return;
        const sub = rec(i + 1, r);
        if (sub && (!best || sub.cost + used < best.cost)) {
          const picks = sub.picks.slice();
          slots.forEach(([t, v], k) => { for (let c = 0; c < cnt[k]; c++) picks.push([t, kinds[i].ct, v]); });
          best = { cost: sub.cost + used, picks };
        }
        return;
      }
      const [t, v] = slots[si];
      for (let c = 0; used + c <= cap && c * v <= r[t]; c++) {
        cnt[si] = c;
        const r2 = r.slice(); r2[t] -= c * v;
        walk(si + 1, used + c, r2);
      }
      cnt[si] = 0;
    }
    walk(0, 0, rem);
    memo.set(key, best);
    return best;
  }
  const res = rec(0, targets);
  if (!res) return null;
  const out = targets.map(() => []);
  res.picks.forEach(([t, ct, v]) => out[t].push({ ct, v }));
  return out;
}
// Re-make the class stacks at the given places so they hold the given totals.
// `plan` = [{place, total}]; counters come from those stacks plus the pool, then from
// the class's stacks elsewhere, then from those of the other face (spring._remake).
function remake(cls, plan) { return remakeClass(cls, plan) || remakeShared(cls, plan); }
function remakeClass(cls, plan) {
  const kinds = kindsFor(cls);
  const current = S.markers.filter(m => m.kind === 'unit' && clsOf(m) === cls && plan.some(p => p.place === m.space));
  const { face, power, ct: lentCt } = clsParts(cls);
  // lent squadrons only rearrange themselves: none comes from the lender's pool
  const avail = kinds.map(k => (lentCt ? 0 : poolLeft(k.ct)) + current.filter(m => m.ctype === k.ct).length);
  const sets = solve(kinds, avail, plan.map(p => p.total));
  if (!sets) return remakeAnywhere(cls, plan);
  const next = S.markers.filter(m => !current.includes(m));
  const taken = current.filter(m => m.boarded && m.orig);       // TM-049: captured
  plan.forEach((p, i) => sets[i].forEach(({ ct, v }) => {
    const m = { kind: 'unit', space: p.place, ctype: ct, v };
    if (face) m.face = face;
    if (lentCt) m.lent_to = power;
    if (v === 1 && taken.length) { const b = taken.pop(); m.boarded = b.boarded; m.orig = b.orig; }
    next.push(m);
  }));
  return next;
}
// 5.3: when the stacks of the plan and the pool cannot do it, change is made
// with the class's stacks everywhere (at builds, losses and moves alike): every
// other stack keeps its total, its counters may change; the largest stacks are
// made first, each with the fewest counters. The server's spring._remake_plan_anywhere.
function remakeAnywhere(cls, plan) {
  const kinds = kindsFor(cls);
  const { face, ct: lentCt } = clsParts(cls);
  if (lentCt) return null;
  // the counters set aside (not yet available) are those counters: they never make change
  const fixed = !plan.some(p => p.place === SET_ASIDE);
  const mine = S.markers.filter(m => m.kind === 'unit' && clsOf(m) === cls && !(fixed && m.space === SET_ASIDE));
  const totals = new Map();
  mine.forEach(m => totals.set(m.space, (totals.get(m.space) || 0) + (m.v || 1)));
  plan.forEach(p => totals.set(p.place, p.total));
  const other = (ct) => S.markers.filter(m => m.kind === 'unit' && m.ctype === ct && !mine.includes(m)).length;
  const avail = kinds.map(k => Math.max(0, (cat(k.ct)?.count || 0) - other(k.ct)));
  const next = S.markers.filter(m => !mine.includes(m));
  const order = [...totals.entries()].sort((a, b) => (b[1] - a[1]) || (String(a[0]) < String(b[0]) ? -1 : String(a[0]) > String(b[0]) ? 1 : 0));
  for (const [place, t] of order) {
    if (t <= 0) continue;
    const sets = solve(kinds, avail, [t]);
    if (!sets) return null;
    for (const { ct, v } of sets[0]) {
      avail[kinds.findIndex(k => k.ct === ct)] -= 1;
      const m = { kind: 'unit', space: place, ctype: ct, v };
      if (face) m.face = face;
      next.push(m);
    }
  }
  return next;
}
// 5.3 exactly (the server's spring.make_change): counters for every one of these stacks at
// once, or null when no choice of counters shows them all. values = the faces of each counter
// type, avail = how many there are, totals = the stacks; per stack, [[type index, value], ...].
export function makeChange(values, avail, totals) {
  const small = [], big = [];
  values.forEach((v, i) => (v.length === 1 && v[0] === 1 ? small : big).push(i));
  const ones = small.reduce((n, i) => n + avail[i], 0);
  if (values.reduce((n, v, i) => n + Math.max(0, ...v) * avail[i], 0) < totals.reduce((a, b) => a + b, 0)) return null;
  const options = new Map();
  const ways = (t) => {     // [{use, ones, picks}] for a stack of t; per use, the fewest 1s
    if (options.has(t)) return options.get(t);
    const found = new Map([[`${big.map(() => 0)}|${t}`, { use: big.map(() => 0), ones: t, picks: [] }]]);
    big.forEach((i, j) => [...values[i]].sort((a, b) => b - a).forEach(v => {
      for (const w of [...found.values()]) {
        for (let k = 1; k * v <= w.ones && w.use[j] + k <= avail[i]; k++) {
          const use = w.use.slice(); use[j] += k;
          const key = `${use}|${w.ones - k * v}`;
          if (!found.has(key)) found.set(key, { use, ones: w.ones - k * v, picks: w.picks.concat(Array.from({ length: k }, () => [i, v])) });
        }
      }
    }));
    const best = new Map();
    for (const w of found.values()) { const b = best.get(String(w.use)); if (!b || w.ones < b.ones) best.set(String(w.use), w); }
    const out = [...best.values()];
    options.set(t, out);
    return out;
  };
  const memo = new Map();
  const rec = (n, left) => {   // the stacks from the nth on, with these others left
    if (n === totals.length) return { ones: 0, cost: 0 };
    const key = `${n}|${left}`;
    if (memo.has(key)) return memo.get(key);
    let best = null;
    for (const w of ways(totals[n])) {
      const rest = left.map((x, j) => x - w.use[j]);
      if (w.ones > ones || rest.some(x => x < 0)) continue;
      const sub = rec(n + 1, rest);
      if (!sub || w.ones + sub.ones > ones) continue;
      const c = { ones: w.ones + sub.ones, cost: w.ones + w.use.reduce((a, b) => a + b, 0) + sub.cost, w, rest };
      if (!best || c.ones < best.ones || (c.ones === best.ones && c.cost < best.cost)) best = c;
    }
    memo.set(key, best);
    return best;
  };
  let at = rec(0, big.map(i => avail[i]));
  if (!at) return null;
  const pure = small.flatMap(i => Array.from({ length: avail[i] }, () => i));
  return totals.map((_, n) => {
    const { w, rest } = at;
    at = rec(n + 1, rest);
    return w.picks.concat(Array.from({ length: w.ones }, () => [pure.shift(), 1]));
  });
}
// 5.3: "on the reverse side of the same counter": change made with the stacks of both faces
function remakeShared(cls, plan) {
  if (clsParts(cls).unit === 'ns') return null;          // a squadron is one counter: no change to make
  const cts = kindsFor(cls).map(k => k.ct);
  const same = new Map();
  const shares = (c) => { if (!same.has(c)) same.set(c, !!c && String(kindsFor(c).map(k => k.ct)) === String(cts)); return same.get(c); };
  const fixed = !plan.some(p => p.place === SET_ASIDE);
  const mine = S.markers.filter(m => m.kind === 'unit' && cts.includes(m.ctype) && shares(clsOf(m)) && !(fixed && m.space === SET_ASIDE));
  const totals = new Map();                               // 'place\nclass': units
  mine.forEach(m => { const k = `${m.space}\n${clsOf(m)}`; totals.set(k, (totals.get(k) || 0) + (m.v || 1)); });
  plan.forEach(p => totals.set(`${p.place}\n${cls}`, p.total));
  const others = S.markers.filter(m => !mine.includes(m));
  const avail = cts.map(ct => Math.max(0, poolLeft(ct, others)));
  const order = [...totals.entries()].filter(([, t]) => t > 0).sort((a, b) => b[1] - a[1]);
  const sets = makeChange(kindsFor(cls).map(k => k.values), avail, order.map(([, t]) => t));
  if (!sets) return null;
  return others.concat(order.flatMap(([k], n) => {
    const [space, c] = k.split('\n');
    const { face } = clsParts(c);
    return sets[n].map(([i, v]) => ({ kind: 'unit', space, ctype: cts[i], v, ...(face ? { face } : {}) }));
  }));
}
// ── places, adjacency ─────────────────────────────────────────────────────
function placeName(id) {
  const p = S.ctrl?.place(id);
  if (p) return p.name;
  const vb = S.def.virtualBoxes.find(b => b.id === id);
  return vb ? vb.name : id;
}
function isSea(id) { return S.def.seas.some(z => z.id === id); }
function isOcean(id) { return S.def.seas.some(z => z.id === id && z.kind === 'ocean'); }
// Exploration Map (16.6). An explored Ocean Zone carries that player's hexagonal
// control marker (a North African one for the Muslim player); each zone's box
// starts with two 1 VP Cartography markers (Zones 1-4, A, B) or one (5-8),
// won by the first players to roll "Gain VP", never two by the same player.
const EXPLORER_POWER = { muslim: 'north_africa', portugal: 'portugal', spain: 'spain', france: 'france' };
const cartTotal = (zone) => (/^ocean_[1-4AB]$/.test(zone) ? 2 : 1);
const cartType = (zone) => `cart_${zone}`;
// the Cartography counters still in each zone's box on the map (drawn, not stored)
function cartMarkers() {
  if (!S.vars?.vp?.cur) return [];
  return S.def.seas.filter(z => z.kind === 'ocean').flatMap(z => {
    const left = Math.max(0, cartTotal(z.id) - cartHolders(z.id).length);
    return Array.from({ length: left }, () => ({ kind: 'piece', type: cartType(z.id), space: `cart.${z.id}`, derived: true }));
  });
}
const exploredBy = (zone, p) => S.markers.some(m => m.kind === 'control' && m.space === zone && m.power === EXPLORER_POWER[p]);
const cartHolders = (zone) => PLAYERS.filter(p => (S.vars.vp.cur.store[p] || []).some(x => x.type === cartType(zone)));
// Step 3: in Tanto Monta the board changes through the game's actions; editing it by
// hand (adding, removing, flipping, setting control, the VP, influence, dowries) is the
// moderator's correction. The server refuses it to the players' seats too.
const freeEdit = () => !!S && !S.ctx.readOnly() && S.ctx.canEnable();
function oceanRows(zone, ro) {
  const zname = placeName(zone);
  const ex = PLAYERS.filter(p => exploredBy(zone, p)), not = PLAYERS.filter(p => !ex.includes(p));
  let h = `<div class="tm-row"><span class="tm-lbl">Explored by</span><span class="tm-ctrs">${ex.length ? ex.map(p =>
    `<span class="tm-chip-x">${ctrImg({ kind: 'control', power: EXPLORER_POWER[p], shape: 'hex' }, 28)} ${ESC(PLAYER_LABEL[p])}${!freeEdit() ? '' : ` <button class="btn-ghost btn-sm" data-act="unexplore" data-p="${p}" title="Remove ${ESC(PLAYER_LABEL[p])}'s exploration marker">✕</button>`}</span>`).join(' ')
    : '<span class="text-muted text-xs">nobody yet (Terra Incognita)</span>'}</span>`;
  if (freeEdit() && not.length) h += `<span class="tm-acts"><select id="tm-explore-p">${not.map(p => `<option value="${p}">${ESC(PLAYER_LABEL[p])}</option>`).join('')}</select>
    <button class="btn-secondary btn-sm" data-act="explore" title="A Nao passed the Terra Incognita check (9+): place this player's control marker here">Mark explored</button></span>`;
  h += `</div>`;
  const tot = cartTotal(zone), holders = cartHolders(zone), left = Math.max(0, tot - holders.length);
  const can = ex.filter(p => !holders.includes(p));
  h += `<div class="tm-row"><span class="tm-lbl">Cartography</span><span class="text-xs"><strong>${left} of ${tot}</strong> 1 VP marker${tot === 1 ? '' : 's'} left in the box${holders.length ? ` · won by ${holders.map(p => ESC(PLAYER_LABEL[p])).join(', ')}` : ''}</span>`;
  const mod = S.ctx.faction() === 'moderator';
  const naoHere = (p) => S.markers.some(m => m.kind === 'nao' && m.space === zone && (m.boarded || playerOf(naoPower(m.id))) === p);
  const rollers = can.filter(naoHere);
  if (!ro && left && (rollers.length || (mod && can.length))) h += `<span class="tm-acts">${rollers.map(p => `<button class="btn-primary btn-sm" data-act="cart" data-p="${p}" title="A Nao of ${ESC(PLAYER_LABEL[p])} in this zone uses its naval move (1 CP) to roll on the Cartography table: 2D6 + crew, 11+ the VP, 2-5 sunk">🎲 Cartography roll: ${ESC(PLAYER_LABEL[p])}</button>`).join(' ')}${mod ? can.map(p => ` <button class="btn-ghost btn-sm" data-act="cartaward" data-p="${p}" title="Moderator correction: the marker without a roll">＋1 VP ${ESC(PLAYER_LABEL[p])} (correction)</button>`).join('') : ''}</span>`;
  h += `</div><div class="text-muted text-xs" style="margin:-.1rem 0 .3rem">When a player's Nao sails into a zone it has not explored, the server rolls Terra Incognita (2D6 + crew: 9-10 explored, 11+ explored and 1 Cartography VP) and the Navigation Checks of the Hazardous Passages. Later, a Nao in a zone its player explored may roll on the Cartography table instead of moving (16.6): 11+ for the VP, 2-5 sunk. One marker per player per zone.</div>`;
  return h;
}
// 17.4: with two Naos on the Exploration Map a player removes one to sail a third (exploration.withdraw_problem)
function mayWithdraw(m) {
  if (freeEdit() || !myImpulseOpen()) return false;
  const me = S.ctx.faction(), special = ['columbus', 'vasco_da_gama'];
  const mine = S.markers.filter(x => x.kind === 'nao' && !special.includes(x.id) && (x.boarded || playerOf(naoPower(x.id))) === me);
  const onMap = mine.filter(x => isOcean(x.space) || (S.def.settlements || []).some(s => s.id === x.space));
  return onMap.length >= 2 && onMap.includes(m) && mine.some(x => x.space === 'built_naos');
}
function neighbours(id, naval) {
  const out = [];
  const add = (to, how) => { if (to !== id && !out.some(o => o.id === to)) out.push({ id: to, how }); };
  S.def.edges.forEach(e => {
    if (naval) return;
    if (e.a === id) add(e.b, e.kind); else if (e.b === id) add(e.a, e.kind);
  });
  // 16.8: Seville, an inland river port, reaches the Gulf of Cadiz only with Jerez (the server warns otherwise)
  const portTag = (s) => s.riverPort ? `port (only with ${placeName(s.riverPort)}, 16.8)` : 'port';
  const sp = S.def.spaces.find(s => s.id === id);
  if (sp && naval) (sp.ports || []).forEach(z => add(z, portTag(sp)));
  // 16.1: the Built Naos box is adjacent to Ocean Zone 1 (exploration.border on the server); a
  // Portuguese player's new Nao had nowhere to go (22 Dec 2026)
  if (id === 'built_naos' && naval) add('ocean_1', 'sea');
  if (isSea(id)) {
    S.def.spaces.forEach(s => { if ((s.ports || []).includes(id)) add(s.id, portTag(s)); });
    S.def.seaAdjacency.forEach(a => {
      const tag = a.border === 'conditional' ? 'strait (conditional)' : 'sea';
      if (a.a === id) add(a.b, tag); else if (a.b === id) add(a.a, tag);
    });
  }
  return out;
}
// 16.1, a Nao's moves (exploration.adjacent_problem on the server): between adjacent Ocean Zones, the
// Built Naos box and Ocean Zone 1, a settlement and its own Ocean Zone
function settlementZone(id) { const t = S.def.settlements.find(x => x.id === id); return t ? 'ocean_' + t.ocean : null; }
function naoNeighbours(id) {
  if (settlementZone(id)) return [{ id: settlementZone(id), how: 'sea' }];
  const out = neighbours(id, true);
  if (id === 'ocean_1') out.push({ id: 'built_naos', how: 'sea' });
  return out;
}
function naoReaches(from, to) { return settlementZone(to) === from || naoNeighbours(from).some(o => o.id === to); }

// ── saving: three-way merge against the server, one request at a time ────
function persist(label) {
  if (!freeEdit()) return;
  S.dirty = true;
  draw();
  if (label) S.ctx.log(label);
  // Control, unrest and plague change the VP: keep the game's VP standings in
  // step with the map, not only when the VP tab happens to be open.
  if (S.vars && S.vars.vp && S.vars.vp.cur) pushVP(computeVP());
  S.queue = (S.queue || Promise.resolve()).then(async () => {
    const gid = S.game.id, mine = J(S.markers), base = J(S.base);
    if (same(mine, base)) { S.dirty = false; return; }
    S.saving++;
    S.base = mine;
    try {
      await S.ctx.api.updateVariables(gid, { game_variables: { tm_markers: mine }, base: { tm_markers: base } }, S.ctx.faction());
    } catch (e) {
      S.base = base;
      S.ctx.notify('Map not saved: ' + e.message);
    } finally {
      S.saving--;
      if (same(J(S.markers), S.base)) S.dirty = false;
    }
  });
}

// ── actions ───────────────────────────────────────────────────────────────
// Split n off the class stack at `from` and add them to the stack at `to`. The
// counters on both sides are re-made from those stacks plus the pool, so a 6
// can leave a 4 behind and send a 2. Returns an error text, or null with
// S.markers updated; the caller saves.
// Counters of the stack whose values add up to n exactly (fewest first), or null.
function subsetOf(stack, n) {
  const best = new Map([[0, []]]);
  for (const m of [...stack].sort((a, b) => (b.v || 0) - (a.v || 0))) {
    for (const [s, picked] of [...best]) {
      const k = s + (m.v || 0);
      if (k <= n && !best.has(k)) best.set(k, picked.concat([m]));
    }
  }
  return best.get(n) || null;
}
function shiftUnits(from, cls, n, to) {
  const T = sum(stackAt(from, cls));
  if (n < 1 || n > T) return 'Nothing to move.';
  const D = sum(stackAt(to, cls));
  const plan = [{ place: from, total: T - n }, { place: to, total: D + n }];
  let next = remakeClass(cls, plan);
  if (!next) {
    // no change can be made (the class may be overdrawn): the very counters that add up to n still move
    const moving = subsetOf(stackAt(from, cls), n);
    if (moving) next = S.markers.map(m => moving.includes(m) ? { ...m, space: to } : m);
  }
  if (!next) next = remakeShared(cls, plan);
  if (!next) {
    return `${clsLabel(cls)}: the pool has no counters left to split ${n} off ${T}. `
      + `Amounts that can move: ${splitOptions(from, cls).join(', ') || 'none'}.`;
  }
  S.markers = next;
  return null;
}
// How the stack at `from` would be re-made to send n away: [stay values, go values], or null.
function splitPreview(from, cls, n) {
  const T = sum(stackAt(from, cls));
  const plan = [{ place: from, total: T - n }, { place: '__away__', total: n }];
  let next = remakeClass(cls, plan);
  if (!next) {
    const moving = subsetOf(stackAt(from, cls), n);
    if (moving) next = S.markers.map(m => moving.includes(m) ? { ...m, space: '__away__' } : m);
  }
  if (!next) next = remakeShared(cls, plan);
  if (!next) return null;
  const vals = (p) => next.filter(m => m.kind === 'unit' && m.space === p && clsOf(m) === cls).map(m => m.v).sort((a, b) => b - a);
  return [vals(from), vals('__away__')];
}
function splitOptions(from, cls) {
  const T = sum(stackAt(from, cls));
  return [...Array(T).keys()].map(i => i + 1).filter(k => splitPreview(from, cls, k));
}
function setStrength(place, cls, total, verb) {
  const T = sum(stackAt(place, cls));
  const next = remake(cls, [{ place, total }]);
  if (!next) return `The pool can't make ${total} ${clsLabel(cls)} here.`;
  S.markers = next;
  const d = total - T;
  persist(`${d > 0 ? '＋' : '✕'} ${placeName(place)}: ${verb || (d > 0 ? 'added' : 'removed')} ${clsShort(cls, Math.abs(d))} (now ${total})`);
  return null;
}

// ── settlements and caravans: the server's colonies are the master ────────
// game_variables.colonies (owner, resource) is what the Settlements & Caravans
// panel edits; the map only shows it: the owner's settlement marker on each
// settlement circle, a resource marker where one waits to be collected.
const CARAVAN_BOX = { fez: 'fez_caravan', marrakech: 'marrakech_caravan', tlemcen: 'tlemcen_caravan' };
const FACTIONS = ['muslim', 'portugal', 'spain', 'france'];
const FACTION_POWER = { muslim: 'north_africa', portugal: 'portugal', spain: 'spain', france: 'france' };
function colonies() { return (S.game.game_variables || {}).colonies || {}; }
function colonyAt(place) {
  if (S.def.settlements.some(t => t.id === place)) return [place, colonies()[place]];
  const name = Object.keys(CARAVAN_BOX).find(k => CARAVAN_BOX[k] === place);
  return name ? [name, colonies()[name]] : null;
}
function derivedMarkers() {
  const out = [];
  // the Turn marker on the Turn Track, from the game's turn (it stays once the game is over)
  const t = Math.max(1, Math.min(7, S.game.current_turn || 1));
  if (S.def.pieces.turn && S.def.boxes.some(b => b.id === `turn.${t}`)) out.push({ kind: 'piece', type: 'turn', space: `turn.${t}`, derived: true, title: `Turn ${t}` });
  out.push(...depotPieces());
  Object.entries(colonies()).forEach(([name, c]) => {
    const where = c.type === 'caravan' ? CARAVAN_BOX[name] : name;
    if (!where) return;
    if (c.type !== 'caravan' && FACTIONS.includes(c.owner)) out.push({ kind: 'status', space: where, type: 'settlement_' + c.owner });
    if (c.resource_id != null) out.push(resourcePiece(c.type, ((S.faces || {}).settlements || {})[name], where,
      `${placeName(where)}: `));
  });
  // a Nao's loot (ocean piracy) rides on the Nao, wherever it sails (the moderator, 17 Dec 2026)
  Object.entries((S.faces || {}).naos || {}).forEach(([nid, rows]) => {
    const nao = S.markers.find(m => m.kind === 'nao' && m.id === nid);
    if (!nao) return;
    rows.forEach(r => out.push(resourcePiece(r.deck_type, r.hidden ? null : r, nao.space,
      `Loot of ${itemName({ kind: 'nao', id: nid })}: `)));
  });
  return out;
}
// the loot a Nao carries, as small counters for its row in the place panel
function naoLoot(nid) {
  const rows = (((S.faces || {}).naos || {})[nid]) || [];
  if (!rows.length) return '';
  return ` <span class="text-xs text-muted" title="The loot this Nao carries home to its Warehouse (18.8)">loot:</span> ${rows.map(r =>
    ctrImg(resourcePiece(r.deck_type, r.hidden ? null : r, null, 'Loot: '), 24)).join('')}`;
}
// An entry of the impulses' record that may be the one under way: not a response, nor the CP an event gave
// another player (Algiers Regency, Holy War) once that player has ended them (games/tm/impulses.py)
export const liveImpulse = (e) => e.kind !== 'response' && !(e.kind === 'granted' && e.done);
// ── the resources' faces (the moderator, 15 Dec 2026): a player sees his own face
// up, on his settlements and caravans and in his Warehouse; the others face down.
// The moderator and the observers see them all face down. The server decides
// (GET tm/colonies/faces); the pictures are the printed counters (img/tm-res).
export function resFace(r) {
  const n = String(r.name || '');
  let m;
  if ((m = /^\+?\s*(\d)\s*VP$/i.exec(n)) && (m[1] === '1' || m[1] === '2')) return 'vp' + m[1];
  if ((m = /^(\d)\s*CP$/i.exec(n)) && +m[1] >= 2 && +m[1] <= 5) return 'cp' + m[1];
  if (/regular/i.test(n)) return 'regular';
  if (/militia/i.test(n)) return 'militias';
  if (/cavalry/i.test(n)) return 'cavalry';
  if (/draw\s*card/i.test(n)) return 'card';
  return null;
}
function resourcePiece(type, face, space, where, solid) {
  const back = type === 'caravan' ? 'resource_caravan' : 'resource_naval';
  const kind = type === 'caravan' ? 'caravan resource' : 'naval resource';
  const f = face && resFace(face);
  return f
    ? { kind: 'status', img: `tm-res/${f}.png?v=2`, space, derived: true, solid, title: `${where || ''}${face.name} (${kind}${S?.ctx.openHands ? '' : '; only you see it'})` }
    : { kind: 'status', type: back, space, derived: true, solid, title: `${where || ''}a ${kind}, face down${face ? ': ' + face.name : ''}` };
}
function loadFaces() {
  if (!S || S._facesFor === S.game) return;
  const g = S._facesFor = S.game;
  if (!S.ctx.api.tmColonyFaces) return;
  S.ctx.api.tmColonyFaces(g.id).then(f => {
    if (!S || S._facesFor !== g) return;
    const was = JSON.stringify(S.faces || null);
    S.faces = f || null;
    if (JSON.stringify(S.faces) !== was) draw();
  }).catch(() => {});
}
// The VP depot (the 3 × 7 boxes under the crown) holds the 21 one-time VP markers of
// the map's spaces. Each has its own box for the whole game, so a box is empty only
// while its marker is held (on a Power Board, or a conditional VP in force), and
// comes back to the same box if it is lost. A space's markers (one per power that
// can take it) sit side by side in one row; Ragusa's four take a row and a half.
// Read row by row: depot.1 is the top left box. Within a space, impulse order.
const DEPOT_LAYOUT = [
  'vp_ragusa_m', 'vp_ragusa_p', 'vp_ragusa_s',
  'vp_ragusa_f', 'vp_naples_s', 'vp_naples_f',
  'vp_roussillon_s', 'vp_roussillon_f', 'vp_milan_f',
  'vp_oran_m', 'vp_oran_s', 'vp_metz_f',
  'vp_bejaia_m', 'vp_bejaia_s', 'vp_tunis',
  'vp_anfa_m', 'vp_anfa_p', 'vp_gibraltar',
  'vp_granada', 'vp_zahara', 'vp_otranto',
];
function depotPieces() {
  const V = S.vars?.vp?.cur;
  if (!V || !S.def.boxes.some(b => b.id === 'depot.1')) return [];
  const held = new Set();
  PLAYERS.forEach(p => {
    (V.store[p] || []).forEach(it => it.type && held.add(it.type));
    condVP(p).forEach(x => x.type && held.add(x.type));
  });
  const rous = roussillonHolder();   // worked out from Perpignan and Céret, not kept in a store
  if (rous) held.add(rous === 'spain' ? 'vp_roussillon_s' : 'vp_roussillon_f');
  return DEPOT_LAYOUT.map((t, i) => [t, `depot.${i + 1}`])
    .filter(([t]) => S.def.pieces[t] && !held.has(t))
    .map(([t, box]) => ({ kind: 'piece', type: t, space: box, derived: true, title: `${S.def.pieces[t].name}: still in the VP depot` }));
}
function colonyAtId(place) { return S.def.settlements.some(t => t.id === place) || Object.values(CARAVAN_BOX).includes(place); }
// 18.7 and events such as Lion of the Seas: a settlement holds at most one Nao,
// of the power that owns the settlement. Null when the move is allowed.
const naoPower = (id) => S.def.naos.find(n => n.id === id)?.power;
function naoSettlementBlock(to, picks) {
  if (!S.def.settlements.some(t => t.id === to)) return 'Caravan boxes hold markers only; set them in the caravan panel.';
  if (picks.some(p => p.item?.kind !== 'nao')) return 'Only a Nao may go to a settlement; set its owner in the settlement panel.';
  const owner = FACTION_POWER[(colonies()[to] || {}).owner];
  if (!owner) return `${placeName(to)} has no owner: found the settlement first.`;
  if (picks.some(p => naoPower(p.item.id) !== owner)) return `Only ${powerName(owner)}'s Naos may go to ${placeName(to)}, its settlement.`;
  if (picks.length > 1 || S.markers.some(m => m.kind === 'nao' && m.space === to)) return `A settlement holds at most one Nao (18.7).`;
  return null;
}
// The map without its units (Georgios, 14 Dec): units, leaders and Naos hidden from the
// map only, a choice of this browser's; control markers and the boards stay.
const HIDE_KEY = 'castle.tm.hideUnits';
const UNIT_KINDS = new Set(['unit', 'leader', 'nao']);
function unitsHidden() { try { return localStorage.getItem(HIDE_KEY) === '1'; } catch (_) { return false; } }
function unitsToggle() {
  const tools = toolsHost(), head = tools || document.querySelector('#tm-board-section .pip-board-head');
  if (!head || head.querySelector('#tm-units-toggle')) return;
  document.getElementById('tm-units-toggle')?.closest('label').remove();
  const lab = document.createElement('label');
  lab.className = tools ? 'text-sm tm-tools-sec' : 'text-xs'; lab.style.marginLeft = tools ? '' : 'auto'; lab.style.cursor = 'pointer';
  lab.title = 'Hide the units, leaders and Naos to see the map beneath (only on this screen; nothing changes in the game)';
  lab.innerHTML = '<input type="checkbox" id="tm-units-toggle"> Show units on the map';
  if (!tools) { head.style.display = 'flex'; head.style.alignItems = 'baseline'; head.style.gap = '.4rem'; }
  head.appendChild(lab);
  const box = lab.querySelector('input');
  box.checked = !unitsHidden();
  box.addEventListener('change', () => {
    try { localStorage.setItem(HIDE_KEY, box.checked ? '0' : '1'); } catch (_) { /* private mode */ }
    if (S) draw();
  });
}
function draw() {
  const hide = unitsHidden();
  S.ctrl && S.ctrl.setMarkers(shownMarkers().filter(m => !(m.space === 'pope' && m.kind === 'control') && !(hide && UNIT_KINDS.has(m.kind)))
    .concat(derivedMarkers(), papalMarker(), cartMarkers()));
  drawBoards();
}

// ── political control ─────────────────────────────────────────────────────
// With no marker a space is held by its home power (the bottom colour of a
// split space, 2.4). A marker takes the shape of its space: square on a key,
// triangle on a strategic space, hex anywhere else.
const SHAPE_OF = { key: 'square', strategic: 'triangle' };
const TYPE_LABEL = { key: 'key', strategic: 'strategic space', fortified: 'fortified space', simple: 'simple space' };
function spaceOf(id) { return S.def.spaces.find(s => s.id === id); }
// as the server (deck_engine.tm_space_type): Gaeta, Cerignola, Garigliano simple until the Death of Ferrante (21.7)
function typeNow(sp) {
  if (sp.id === 'tui' && tuiKey('portugal')) return 'key';              // 20.4, TM-107
  return ['gaeta', 'cerignola', 'garigliano'].includes(sp.id) && !S.game?.game_variables?.naples_dissolved ? 'simple' : sp.type;
}
function powerName(p) { return S.def.powers[p]?.name || p; }
function controlMarker(place) { return S.markers.find(m => m.kind === 'control' && m.space === place); }
// Castile and Aragon have no control markers of their own, only Spain's. A
// Spanish-held space reads as Castile on a Castilian home space, Aragon on an
// Aragonese one, and Spain anywhere else.
const SPANISH = new Set(['castile', 'aragon', 'spain']);
function spanishSide(sp) {
  const hs = homesNow(sp);
  return hs.includes('castile') ? 'castile' : hs.includes('aragon') ? 'aragon' : 'spain';
}
// The powers whose home space it is now (deck_engine._tm_homes): after the Nasrid surrender every
// space of the Nasrid colour is Castilian (22.1); Algiers North African after the Regency (20.2).
function homesNow(sp) {
  const gv = S.game?.game_variables || {}, hs = [sp.home, sp.home2].filter(Boolean);
  if (hs.includes('nasrid') && gv.nasrids_surrender) return ['castile'];
  return sp.id === 'algiers' && !gv.algiers_regency ? hs.filter(h => h !== 'north_africa') : hs;
}
// After the Catalan surrender (22.1) a Catalan home space is Aragon's with no marker
// (all five are Aragonese homes too; the owner, 14 Dec 2026).
function homeNow(sp) {
  if (sp?.home === 'catalonia' && sp.home2 === 'aragon' && S.game?.game_variables?.catalans_surrender) return 'aragon';
  return sp?.home || null;
}
function controllerOf(place) {
  const sp = spaceOf(place);
  if (place === 'algiers' && !S.game?.game_variables?.algiers_regency) return 'independent';   // 20.2: nobody's until the Regency
  let p = controlMarker(place)?.power || homeNow(sp) || null;
  if (p === 'naples' && S.game?.game_variables?.naples_dissolved) p = 'independent';   // 21.7: after Ferrante's death
  return p && sp && SPANISH.has(p) ? spanishSide(sp) : p;
}
function controlChoices(sp) {
  const ps = [sp.home, sp.home2, ...Object.keys(S.def.control)].filter(Boolean)
    .map(p => SPANISH.has(p) ? spanishSide(sp) : p);
  return [...new Set(ps)];
}
function isHomeOf(sp, power) {
  if (power === 'nasrid' && nasridHomeSpace(sp)) return !nasridHomeLost(sp);
  const home = homeNow(sp);
  return power === home || (SPANISH.has(power) && SPANISH.has(home));
}
// Reconquista (Control Markers in Nasrid Home Spaces): a Nasrid non-key home
// space keeps its home property under no marker or another power's marker
// (the Nasrids get it back by retaking it). The special Spanish marker (the
// Arabic seal) shows Spain took it from the Nasrids this Action Phase; in the
// Winter Phase it turns to the normal face and the home property is lost
// (18.2). A Nasrid marker shows the Nasrids hold it without the home property.
// The keys never lose it. Zahara and Gibraltar, also Castilian, are left out.
function nasridHomeSpace(sp) { return !!sp && sp.home === 'nasrid' && !sp.home2 && sp.type !== 'key'; }
function nasridHomeLost(sp) {
  const m = controlMarker(sp.id);
  return !!m && (m.power === 'nasrid' || (m.power === 'spain' && !m.special));
}
function setNasridHomeControl(sp, power) {
  const place = sp.id, before = controllerOf(place), old = controlMarker(place);
  const marker = SPANISH.has(power) ? 'spain' : power, shape = SHAPE_OF[sp.type] || 'hex';
  let next = null, note = '';
  if (marker === 'spain') {
    if (old?.power === 'spain') next = old;
    else if (!old && (S.game.game_variables || {}).nasrids_surrender) next = { kind: 'control', space: place, power: 'spain', shape };   // 20.1: no special ones after the surrender
    else if (!old) { next = { kind: 'control', space: place, power: 'spain', shape, special: true }; note = ' (special marker: lost as a Nasrid home space in the Winter Phase unless retaken)'; }
    else { next = { kind: 'control', space: place, power: 'spain', shape }; note = ' (no longer a Nasrid home space)'; }
  } else if (marker === 'nasrid') {
    if (old?.power === 'nasrid') next = old;
    else if (old?.power === 'spain' && !old.special) { next = { kind: 'control', space: place, power: 'nasrid', shape, lost: true }; note = ' (Nasrid marker: not a home space any more)'; }
    else note = ' (home)';
  } else if (S.def.control[marker]) next = { kind: 'control', space: place, power: marker, shape };
  S.markers = S.markers.filter(m => !(m.kind === 'control' && m.space === place));
  if (next) S.markers.push(next);
  persist(`🏳 ${placeName(place)}: ${powerName(power)} control${note}${before && before !== power ? ` (was ${powerName(before)})` : ''}`);
}
// The panel's flip: the Spanish marker to its other face, or the Nasrid home
// property kept / lost (Morisco uprisings, corrections).
function flipNasridHome(sp) {
  const m = controlMarker(sp.id);
  if (m?.power === 'spain') {
    m.special = !m.special;
    if (!m.special) delete m.special;
    persist(`🏳 ${placeName(sp.id)}: Spanish marker turned to its ${m.special ? 'special' : 'normal'} side`);
  } else if (m?.power === 'nasrid') {
    S.markers = S.markers.filter(x => x !== m);
    persist(`🏳 ${placeName(sp.id)}: Nasrid home space again (marker removed)`);
  } else if (!m && controllerOf(sp.id) === 'nasrid') {
    S.markers.push({ kind: 'control', space: sp.id, power: 'nasrid', shape: SHAPE_OF[sp.type] || 'hex', lost: true });
    persist(`🏳 ${placeName(sp.id)}: Nasrid control marker placed (not a home space any more)`);
  }
}
function setController(place, power, quiet) {
  const sp = spaceOf(place); if (!sp || !power) return;
  if (nasridHomeSpace(sp)) return setNasridHomeControl(sp, power);
  const before = controllerOf(place);
  const marker = SPANISH.has(power) ? 'spain' : power;
  S.markers = S.markers.filter(m => !(m.kind === 'control' && m.space === place));
  // Every key and every strategic space held by a major power carries that
  // power's square or triangle, its home spaces included; elsewhere the home
  // power needs no marker.
  const major = !!S.def.powers[power]?.player;
  const home = isHomeOf(sp, power);
  const needs = !!S.def.control[marker] && (!home || (!!SHAPE_OF[sp.type] && major));
  if (needs) S.markers.push({ kind: 'control', space: place, power: marker, shape: SHAPE_OF[sp.type] || 'hex' });
  persist(quiet ? null : `🏳 ${placeName(place)}: ${powerName(power)} control${home ? ' (home)' : ''}${before && before !== power ? ` (was ${powerName(before)})` : ''}`);
}
// Whose troops a space builds by default: its controller's (Spain builds
// Castilian outside Aragon's home spaces); off-board boxes their own power's.
function buildPower(place) {
  const sp = spaceOf(place);
  if (!sp) return S.def.virtualBoxes.find(b => b.id === place)?.power || null;
  const who = controllerOf(place);
  if (who === 'spain') return 'castile';
  return Object.values(S.def.catalog).some(c => c.power === who) ? who : sp.home;
}

// ── the place panel ───────────────────────────────────────────────────────
// _moving: { from, picks: [{ cls, n } | { item: { kind, id } }] } while units
// are picked for a move. As in PIP, tick several stacks and leaders to move
// them together, and choose how many of a stack go.
let _moving = null;
function leaderOf(id) { return S.def.leaders.find(l => l.id === id); }
// Columbus's and Vasco da Gama's naos are built by name, never at random
let _naoPower = null;   // the navy last chosen in the Built Naos box
const NAMED_NAOS = { columbus: 'Columbus', vasco_da_gama: 'Vasco da Gama' };
function naosOffMap(power) { return S.def.naos.filter(n => n.power === power && !S.markers.some(m => m.kind === 'nao' && m.id === n.id)); }
function naoOf(id) { return S.def.naos.find(n => n.id === id); }
function ctrImg(m, h = 34) { const a = S.ctrl.artOf(m); return a ? `<img src="${a.src}" alt="" style="height:${h}px;width:auto;vertical-align:middle">` : ''; }
// n units of a class as the game's own counters, the largest that fit first (the owner, 25 Dec 2026:
// never an invented sign for what has its marker)
function unitCtrs(cls, n, h = 26) {
  const { power, unit, face, ct } = clsParts(cls), fs = [];
  Object.entries(S.def.catalog).filter(([id, c]) => ct ? id === ct : c.power === power && c.unit === unit)
    .forEach(([id, c]) => c.faces.forEach(f => { if (!face || !f.face || f.face === face) fs.push({ ctype: id, v: f.v, face: f.face }); }));
  fs.sort((a, b) => b.v - a.v);
  const out = []; let left = Number(n) || 0;
  while (left > 0 && out.length < 12) { const f = fs.find(x => x.v <= left); if (!f) break; out.push(f); left -= f.v; }
  return out.length ? `<span class="tm-uc">${out.map(f => ctrImg({ kind: 'unit', ...f }, h)).join('')}</span>` : swatch(power);
}
function swatch(p) { return `<span class="tm-swatch" style="background:${S.def.powers[p]?.color || '#888'}"></span>`; }
function pickCat(p) {
  if (p.cls) return clsParts(p.cls).unit === 'ns' ? 'naval' : 'land';
  if (p.item.kind === 'nao') return 'naval';
  return leaderOf(p.item.id)?.naval ? 'naval' : 'land';
}
// what a move carries, in a few words, for its confirmation
function moveWhat(mv) {
  const parts = (mv.picks || []).map(p => p.cls ? `${p.n || 1} ${clsLabel(p.cls)}` : itemName(p.item));
  return parts.length ? parts.join(', ') : 'the formation';
}
function itemName(it) {
  if (it.kind === 'leader') return leaderOf(it.id)?.name || it.id;
  const n = naoOf(it.id);
  return `nao C${n?.crew}·P${n?.piracy}`;
}
// Naos and naval leaders eliminated wait on the Turn Track (back to the pool
// at the next turn); from the Turn Track itself ✕ returns them to the pool.
function toTurnTrack(it, place) {
  return place !== 'turn_track' && (it.kind === 'nao' || (it.kind === 'leader' && !!leaderOf(it.id)?.naval));
}
function picksHere() { return _moving && _moving.from === S.place ? _moving.picks : []; }
// "Select all" (asked by the players, 4 Dec 2026): every land, or every naval,
// stack, leader and Nao in the space that the acting player may move (all of
// them for the moderator), picked at once, whole stacks; the move then goes
// through the server as any other.
const minePower = (power) => {
  const me = S.ctx.faction?.();
  return !me || me === 'moderator' || commanderOf(power) === me || (power === 'guanche' && guanchePlayer() === me);
};
// the leaders and Naos too: Borgia is the player's he serves (21.7), a Nao boarded its captor's (TM-049)
const mineItem = (m) => (m.kind === 'nao' && m.boarded ? [undefined, 'moderator', m.boarded].includes(S.ctx.faction?.() || undefined)
  : m.id === 'borgia' && (S.game.game_variables || {}).tm_borgia_by === S.ctx.faction?.() || minePower(m.kind === 'leader' ? leaderOf(m.id)?.power : naoPower(m.id)));
function movablePicks(place, cat) {
  const out = [];
  const here = S.markers.filter(m => m.space === place);
  [...new Set(here.filter(m => m.kind === 'unit').map(clsOf))].sort().forEach(cls => {
    const p = { cls, n: sum(stackAt(place, cls)) };
    if (String(place).startsWith('ocean_') && !freeEdit()) return;      // 16.1: only Naos move there; the squadrons are their escorts
    if (pickCat(p) === cat && minePower(clsParts(cls).power)) out.push(p);
  });
  here.filter(m => m.kind === 'leader' || m.kind === 'nao').forEach(m => {
    const p = { item: { kind: m.kind, id: m.id } };
    if (pickCat(p) === cat && mineItem(m)) out.push(p);
  });
  return out;
}
// 21.8: the player of the impulse whose event gives the Guanches (backend engagement.guanche_player)
function guanchePlayer() {
  const last = (((S.game?.game_variables || {}).tm_impulse || {}).log || []).filter(liveImpulse).slice(-1)[0];
  const g = last && !last.done && last.grants;
  return g && (g.guanche_ok || g.guanche_move) ? last.player : null;
}
function findPick(key) { return picksHere().find(p => (p.cls ? 'u:' + p.cls : 'i:' + p.item.kind + ':' + p.item.id) === key); }
function pickKey(p) { return p.cls ? 'u:' + p.cls : 'i:' + p.item.kind + ':' + p.item.id; }

function renderPanel() {
  const box = document.getElementById('tm-place-panel');
  if (!box) return;
  const now = nowHost(), full = document.querySelector('#tm-board-section:is(:fullscreen, .map-max)');
  const home = now && !full && !shellNarrow() ? now : document.getElementById('tm-board-body');
  if (home && box.parentNode !== home) home.prepend(box);
  if (!_moving) dropMoveHint();
  const place = S.place;
  if (!place) {
    box.classList.add('hidden'); box.innerHTML = ''; S.ctrl?.select(null);
    if (_moving) lightMove(warReturn(_moving.from, _moving.picks));             // its panel shut on a phone, the move goes on (_shutPanel)
    else if (_moveShown) moveLights([]);                                        // the places of a move go with it (audit 4, PAGEC-7)
    return;
  }
  S.ctrl?.select(place);
  if (colonyAtId(place)) { S.ctrl?.targets([]); return renderColonyPanel(box, place); }
  const watch = S.ctx.readOnly();
  const here = shownMarkers().filter(m => m.space === place && !(place === 'pope' && m.kind === 'control'));
  const classes = [...new Set(here.filter(m => m.kind === 'unit').map(clsOf))].sort();
  const sp = spaceOf(place);
  const picks = picksHere();
  const cat = picks.length ? pickCat(picks[0]) : null;
  let h = `<div class="tm-panel-head"><strong>${ESC(placeName(place))}</strong>`;
  if (sp) h += ` <span class="text-muted text-xs">${TYPE_LABEL[typeNow(sp)] || ''} · ${ESC(powerName(sp.home))}${sp.home2 ? ' / ' + ESC(powerName(sp.home2)) : ''} home</span>`;
  if (sp?.ports?.length) h += ` <span class="text-muted text-xs">⚓ ${sp.ports.map(z => ESC(placeName(z))).join(' · ')}${sp.riverPort ? ' (with Jerez yours, or if its holder lets you through)' : ''}</span>`;
  // (13 Dec 2026) no free combat form any more: moves into the enemy, sieges and assaults are the server's
  h += `<button class="btn-ghost btn-sm" data-act="close" style="margin-left:auto">✕</button></div>`;

  // control: who holds it, and a picker that sets the right marker
  if (sp) {
    const ctl = controlMarker(place), who = controllerOf(place);
    h += `<div class="tm-row"><span class="tm-lbl">Controlled by</span>${ctl ? ctrImg(ctl, 30) : swatch(who)} <strong>${ESC(powerName(who))}</strong>
      <span class="text-muted text-xs">${ctl ? `${ctl.shape} marker` : 'home space, no marker'}</span>`;
    if (freeEdit()) h += `<select id="tm-ctl-power" title="Change who controls ${ESC(sp.name)}" style="margin-left:auto">${controlChoices(sp).map(p =>
      `<option value="${p}" ${who === p ? 'selected' : ''}>${ESC(powerName(p))}${isHomeOf(sp, p) ? ' (home)' : ''}</option>`).join('')}</select>`;
    h += `</div>`;
    if (nasridHomeSpace(sp)) {
      const st = ctl?.power === 'spain' ? (ctl.special ? ['Special Spanish marker: taken from the Nasrids this Action Phase; still a Nasrid home space if they retake it before its end', 'Turn to the normal side']
        : ['Normal Spanish marker: no longer a Nasrid home space', 'Turn to the special side'])
        : ctl?.power === 'nasrid' ? ['Nasrid marker: held by the Nasrids, but no longer a home space', 'Make it a home space again']
        : ctl ? ['Another power holds it: a Nasrid home space again if the Nasrids retake it', null]
        : ['Nasrid home space', who === 'nasrid' ? 'Mark the home property lost' : null];
      h += `<div class="tm-row"><span class="tm-lbl">Reconquista</span><span class="text-xs">${ESC(st[0])}</span>${freeEdit() && st[1] ? ` <button class="btn-secondary btn-sm" data-act="nasrid-flip" style="margin-left:auto">${ESC(st[1])}</button>` : ''}</div>`;
    }
  }

  // Ocean Zones (16.6): who has explored it, and its Cartography VP markers
  if (isOcean(place)) h += oceanRows(place, watch);

  // select everything of one kind at once
  if (!watch) {
    const all = ['land', 'naval'].map(c => [c, movablePicks(place, c)]).filter(([, ps]) => ps.length > 1);
    if (all.length) h += `<div class="tm-row"><span class="tm-lbl">Move together</span>${all.map(([c, ps]) => {
      const on = picks.length && picks.length === ps.length && ps.every(p => findPick(pickKey(p)));
      return `<button class="btn-ghost btn-sm" data-act="selall" data-cat="${c}" title="Pick every ${c} stack${c === 'naval' ? ', naval leader and Nao' : ' and leader'} here that you can move, whole">${on ? '☑' : '☐'} All ${c} (${ps.length})</button>`;
    }).join(' ')}</div>`;
  }
  // unit stacks
  classes.forEach(cls => {
    const ms = stackAt(place, cls).sort((a, b) => b.v - a.v), T = sum(ms);
    const naval = clsParts(cls).unit === 'ns';
    const pk = findPick('u:' + cls);
    const off = cat && cat !== (naval ? 'naval' : 'land');
    const ro = watch || !minePower(clsParts(cls).power);         // the pieces of others are only seen (audit 4, PAGEC-8)
    h += `<div class="tm-row tm-stack-row ${pk ? 'picked' : ''}" data-cls="${cls}">`;
    if (!ro) h += `<input type="checkbox" class="tm-pick" data-key="u:${cls}" ${pk ? 'checked' : ''} ${off ? 'disabled' : ''} title="Add to the move">`;
    h += `<span class="tm-lbl">${ESC(clsLabel(cls))}</span><span class="tm-ctrs">${ms.map(m => ctrImg(m)).join('')}</span>
      <strong class="tm-stack-t">${T}</strong> <span class="tm-stack-of text-muted text-xs">(${ms.map(m => m.v).join('+')})</span>`;
    if (!ro && pk) {
      const pv = splitPreview(place, cls, pk.n);
      h += `<span class="tm-acts tm-qty"><span class="text-muted text-xs">move</span>
        <button class="btn-ghost btn-sm" data-act="qdec" aria-label="Move fewer">−</button>
        <input type="number" class="tm-qn" min="1" max="${T}" value="${pk.n}">
        <button class="btn-ghost btn-sm" data-act="qinc" aria-label="Move more">＋</button>
        <span class="text-muted text-xs">of ${T}</span></span>
        <span class="tm-split text-xs ${pv ? 'text-muted' : 'tm-warn'}${pv && !pv[0].length ? ' is-all' : ''}">${pv
          ? (pv[0].length ? `${pv[0].join('+')} stay · ` : '') + `${pv[1].join('+')} go`
          : `no counters for that split; can move ${splitOptions(place, cls).join(', ') || 'none'}`}</span>`;
    } else if (!ro) {
      h += `<span class="tm-acts"><button class="btn-secondary btn-sm" data-act="move" title="Move some or all of this stack">⤳ Move</button>
        ${freeEdit() ? `<button class="btn-ghost btn-sm" data-act="minus" title="${naval && place !== 'turn_track' ? 'One squadron eliminated: to the Turn Track' : 'Remove one (back to the pool)'}">−1</button>
        <button class="btn-ghost btn-sm" data-act="plus" title="Add one from the pool">＋1</button>` : ''}
        ${clsParts(cls).unit === 'cav' && (S.game.status === 'active' || freeEdit()) ? `<button class="btn-ghost btn-sm" data-act="dismount" title="Dismount cavalry (5.3): swap them for regulars of the same power, at any time, irreversibly. In an assault cavalry rolls no dice; regulars do.">Dismount</button>` : ''}
        ${freeEdit() && naval && (S.def.catalog[ms[0].ctype]?.faces || []).length > 1 ? `<button class="btn-ghost btn-sm" data-act="flipns" title="Flip one counter: squadron ⇄ corsair">⇄</button>` : ''}</span>`;
    }
    h += `</div>`;
  });

  // leaders and naos
  here.filter(m => m.kind === 'leader' || m.kind === 'nao').forEach(m => {
    const it = { kind: m.kind, id: m.id }, key = 'i:' + m.kind + ':' + m.id;
    const pk = findPick(key);
    const off = cat && cat !== pickCat({ item: it });
    const ro = watch || !mineItem(m);
    const name = m.kind === 'leader' ? leaderOf(m.id)?.name : itemName(it) + (m.damaged ? ' (damaged)' : '');
    h += `<div class="tm-row ${pk ? 'picked' : ''}" data-item="${m.kind}:${m.id}">`;
    if (!ro) h += `<input type="checkbox" class="tm-pick" data-key="${key}" ${pk ? 'checked' : ''} ${off ? 'disabled' : ''} title="Add to the move">`;
    h += `${ctrImg(m, 38)} <span>${ESC(name)}</span>${m.kind === 'nao' ? naoLoot(m.id) : ''}`;
    if (m.kind === 'leader' && m.loaned && m.loan !== 'command') {
      h += ` <span class="text-muted text-xs" title="${m.loan === 'aid' ? 'North African Aid (TM-113): a Nasrid naval leader until a Card Draw Phase in which he goes back' : 'Admiralty: loaned to the Nasrids for the rest of the turn'}">loaned to the ${ESC(powerName(m.loaned))}${m.loan === 'aid' && m.back ? ', back to the North Africans at the next Card Draw' : ''}</span>`;
      if (!ro && m.loan === 'aid') h += ` <button class="btn-ghost btn-sm" data-act="kemal-back" data-back="${m.back ? '0' : '1'}" title="In the next Card Draw Phase he goes back to the North Africans, placed as if returning from the Turn Track">${m.back ? 'Keep him with the Nasrids' : 'Send him back at the next Card Draw'}</button>`;
    }
    if (!ro && !pk) h += `<span class="tm-acts"><button class="btn-secondary btn-sm" data-act="moveitem">⤳ Move</button>
      ${m.kind === 'nao' && mayWithdraw(m) ? `<button class="btn-ghost btn-sm" data-act="withdraw" title="You have two Naos on the Exploration Map: remove this one to sail a third from the Built Naos box (17.4). It goes to the Turn Track, its cargo lost.">Remove</button>` : ''}
      ${freeEdit() && m.kind === 'nao' ? `<button class="btn-ghost btn-sm" data-act="damage">${m.damaged ? 'Repair' : 'Damage'}</button>` : ''}
      ${freeEdit() ? `<button class="btn-ghost btn-sm" data-act="delitem" title="${toTurnTrack(it, place) ? 'Eliminated: to the Turn Track' : place === 'turn_track' ? 'Back to the pool' : 'Off the map'}">✕</button>` : ''}</span>`;
    h += `</div>`;
  });
  // status markers
  here.filter(m => m.kind === 'status' || m.kind === 'mesta').forEach(m => {
    const type = m.type || 'mesta';
    h += `<div class="tm-row" data-status="${type}">${ctrImg(m, 30)} <span>${ESC(STATUS_LABEL[type] || type)}</span>`;
    if (freeEdit()) h += `<button class="btn-ghost btn-sm" data-act="delstatus" style="margin-left:auto">✕</button>`;
    h += `</div>`;
  });

  if (place === 'pope') {
    const ally = papalAlly();
    h += `<div class="tm-row"><span class="tm-lbl">Ally of the Papacy</span>${ally ? ctrImg({ kind: 'control', power: ally, shape: 'hex' }, 30) + ' <strong>' + ESC(powerName(ally)) + '</strong>' : '<strong>none</strong>'}
      <span class="text-muted text-xs" style="margin-left:auto">set on the Minor Powers tab (the Papacy's Control)</span></div>`;
  }
  // board pieces (noble houses, VP depot…)
  here.filter(m => m.kind === 'piece').forEach(m => {
    h += `<div class="tm-row" data-pidx="${S.markers.indexOf(m)}">${ctrImg(m, 34)} <span>${ESC(pieceName(m))}</span>`;
    if (m.derived) h += `<span class="text-muted text-xs" style="margin-left:auto">it follows Navarre by itself: 5 allied with France, 3 with Pamplona taken by France</span>`;
    else if (freeEdit()) h += `<span class="tm-acts"><select class="tm-p-dest" style="max-width:13rem">${allDestinations(place, m)}</select>
      <button class="btn-secondary btn-sm" data-act="pmove">Move</button>
      ${pieceDef(m.type).back ? `<button class="btn-ghost btn-sm" data-act="pflip" title="Turn it over">⇄</button>` : ''}
      <button class="btn-ghost btn-sm" data-act="pdel" title="Take it off">✕</button></span>`;
    h += `</div>`;
  });

  // the move bar: what goes, and where
  if (picks.length) {
    const naval = cat === 'naval';
    const warGoes = !freeEdit() && WAR_HOME[place] && picks.some(p => p.cls) && warOn(place);   // 20.9: no unit leaves yet
    const back = warGoes ? [] : warReturn(place, picks);
    const opts = back ? back.map(id => ({ id, how: 'Back from the foreign war (20.9)' })) : picks.every(p => p.item?.kind === 'nao') ? naoNeighbours(place) : neighbours(place, naval);
    const groups = {};
    opts.forEach(o => { (groups[o.how] = groups[o.how] || []).push(o); });
    if (!back && picks.length === 1 && picks[0].item?.kind === 'nao') {
      const homes = S.def.settlements.filter(t => t.id !== place && (freeEdit() || naoReaches(place, t.id)) && !naoSettlementBlock(t.id, picks));
      if (homes.length) groups['Settlements of its power (one Nao each)'] = homes.map(t => ({ id: t.id }));
    }
    const all = back ? [] : [...S.def.spaces.map(s => ({ id: s.id, name: s.name })), ...S.def.seas.map(z => ({ id: z.id, name: z.name })),
      ...S.def.boxes, ...S.def.virtualBoxes].filter(p => p.id !== place && !opts.some(o => o.id === p.id) && holdsUnits(p.id)
        && (p.id !== 'built_naos' || picks.every(k => k.item?.kind === 'nao'))).sort((a, b) => a.name.localeCompare(b.name));
    const what = picks.map(p => {
      if (!p.cls) return ESC(itemName(p.item));
      const rest = sum(stackAt(place, p.cls)) - p.n;
      return `<strong>${ESC(clsShort(p.cls, p.n))}</strong>${rest > 0 ? ` <span class="text-muted">(${rest} stay)</span>` : ''}`;
    }).join(' + ');
    h += `<div class="tm-move-bar"><div class="tm-move-what">⤳ Moving ${what}</div>
      <div class="tm-move-to"><label for="tm-move-dest">to</label>
      <select id="tm-move-dest"><option value="">choose a destination…</option>${Object.entries(groups).map(([how, os]) => `<optgroup label="${ESC(how)}">${os.map(o => { const off = back ? null : moveRefusal({ from: place, picks }, o.id, true) || notYet(o.id); return `<option value="${o.id}"${off ? ` disabled data-lit="1" title="${ESC(off)}"` : ''}>${ESC(placeName(o.id))}${off ? ` · ✕ ${ESC(off.length > 70 ? 'the reason is below' : off)}` : ''}</option>`; }).join('')}</optgroup>`).join('')}
      ${all.length && freeEdit() ? `<optgroup label="anywhere else (moderator)">${all.map(p => `<option value="${p.id}">${ESC(p.name)}</option>`).join('')}</optgroup>` : ''}</select>
      ${warGoes ? '<span class="tm-warn text-xs">The war goes on: no unit leaves the card until every independent unit there is eliminated (20.9).</span>' : back && !back.length ? '<span class="tm-warn text-xs">Portugal controls no home key: these units stay here until it regains one (20.9).</span>' : ''}
      <button class="btn-primary btn-sm" data-act="go" disabled>Move</button>
      <span class="text-muted text-xs">or click it on the map</span>
      <a href="#" data-act="cancel" class="text-xs">cancel</a></div><details class="tm-move-off text-xs" id="tm-move-off" hidden></details></div>`;
    // a player's: those the server says, once it answers (audit 4, CORG-7)
    const near = () => moveLights(opts.map(o => o.id).filter(id => back || !(moveRefusal({ from: place, picks }, id, true) || notYet(id))));
    if (back || !asksServer()) near();
    else if (!_moveLit.list) moveLights([]);
    queueMicrotask(() => lightMove(back, near));      // once this panel is in the page: it writes in its list
  } else { moveLights([]); _moveLit = { key: null, list: null }; }

  // add: naos only in the Built Naos box, and nothing else there (the moderator's correction)
  if (freeEdit() && !picks.length) {
    const opt = (k, n, sel) => `<option value="${k}" ${sel ? 'selected' : ''}>${ESC(n)}</option>`;
    const def0 = buildPower(place);
    const bk = S.def.boxes.find(b => b.id === place)?.kind;
    if (place === 'pope') {
      // nothing to add here: the ally is set on the Minor Powers tab
    } else if (bk === 'noble') {
      // a loyalty track holds only its house's marker, which moves along it
    } else if (bk === 'depot') {
      const opts = addablePieces(null);
      h += `<details class="tm-add"><summary>Add a piece…</summary>
        <div class="tm-row"><span class="tm-lbl">Piece</span><select id="tm-add-piece">${opts.filter(([, pc]) => pc.group === 'vp').map(([t, pc]) => opt(t, pc.name)).join('')}</select>
          <button class="btn-secondary btn-sm" data-act="addpiece">Add</button></div></details>`;
    } else if (place === 'built_naos') {
      const navies = [...new Set(S.def.naos.map(n => n.power))];
      const np0 = navies.includes(_naoPower) ? _naoPower : navies[0];
      h += `<details class="tm-add" open><summary>Build a nao</summary>
        <div class="tm-row"><span class="tm-lbl">Nao</span><select id="tm-add-naopower">${navies.map(p => opt(p, powerName(p), p === np0)).join('')}</select>
          <button class="btn-secondary btn-sm" data-act="addnao" data-nao="random">Add random nao</button>
          <span id="tm-nao-named"></span></div>
        <div id="tm-add-hint" class="text-muted text-xs"></div></details>`;
    } else {
      const withLeaders = [...new Set(S.def.leaders.map(l => l.power))];
      const pw = Object.keys(S.def.powers).filter(p => Object.values(S.def.catalog).some(c => c.power === p));
      h += `<details class="tm-add"><summary>Add…</summary>
        <div class="tm-row"><span class="tm-lbl">Units</span>
          <select id="tm-add-power">${pw.map(p => opt(p, powerName(p), p === def0)).join('')}</select>
          <select id="tm-add-unit"></select>
          <input type="number" id="tm-add-n" min="1" value="1" style="width:4.2rem">
          <button class="btn-secondary btn-sm" data-act="add">Add</button></div>
        <div class="tm-row"><span class="tm-lbl">Leader</span>
          <select id="tm-add-lpower">${withLeaders.map(p => opt(p, powerName(p), p === def0)).join('')}</select>
          <select id="tm-add-leader"></select>
          <button class="btn-secondary btn-sm" data-act="addleader">Add</button></div>
        ${isSea(place) ? '' : `<div class="tm-row"><span class="tm-lbl">Marker</span><select id="tm-add-status">${STATUS.map(([k, n]) => opt(k, n)).join('')}</select>
          <button class="btn-secondary btn-sm" data-act="addstatus">Add</button></div>`}
        <div id="tm-add-hint" class="text-muted text-xs"></div></details>`;
    }
  }
  h += `<div id="tm-msg" class="tm-msg"></div>`;
  box.innerHTML = h;
  box.classList.remove('hidden');
  wirePanel(box);
}

// A settlement circle or caravan box: who holds it and whether a resource
// waits there, straight from the Settlements & Caravans panel; changing the
// owner here changes it there.
const FACTION_NAME = { muslim: 'Muslim', portugal: 'Portugal', spain: 'Spain', france: 'France' };
function renderColonyPanel(box, place) {
  const ro = S.ctx.readOnly();
  const [name, c] = colonyAt(place);
  const st = S.def.settlements.find(t => t.id === place);
  const caravan = !st;
  let h = `<div class="tm-panel-head"><strong>${ESC(placeName(place))}</strong>
    <span class="text-muted text-xs">${caravan ? 'caravan' : `settlement · Ocean Zone ${st.ocean}`}</span>
    <button class="btn-ghost btn-sm" data-act="close" style="margin-left:auto">✕</button></div>`;
  if (!c) h += `<div class="tm-row text-muted">No record in Settlements &amp; Caravans yet (they are set up when the game starts).</div>`;
  else {
    const own = FACTIONS.includes(c.owner) ? c.owner : 'none';
    const mark = own === 'none' ? '' : caravan ? swatch(FACTION_POWER[own]) : ctrImg({ kind: 'status', type: 'settlement_' + own }, 30);
    h += `<div class="tm-row"><span class="tm-lbl">Controlled by</span>${mark} <strong>${own === 'none' ? 'nobody' : FACTION_NAME[own]}</strong>`;
    if (freeEdit() && !caravan) h += `<select id="tm-col-owner" style="margin-left:auto">${['none', ...FACTIONS].map(f =>
      `<option value="${f}" ${f === own ? 'selected' : ''}>${f === 'none' ? '— nobody —' : FACTION_NAME[f]}</option>`).join('')}</select>`;
    // 16.6: a Nao of the player in this Ocean Zone founds the settlement (the server checks it and draws the resource)
    if (!ro && !caravan && own === 'none') {
      const zone = 'ocean_' + st.ocean;
      const holder = (m) => m.boarded || playerOf(naoPower(m.id)), me = S.ctx.faction();      // a boarded one is its captor's
      const naos = S.markers.filter(m => m.kind === 'nao' && m.space === zone && (!PLAYERS.includes(me) || holder(m) === me));
      h += `</div><div class="tm-row"><span class="tm-lbl">Found it</span>${naos.length
        ? `<select id="tm-found-nao">${naos.map(m => `<option value="${ESC(m.id)}">${PLAYERS.includes(me) ? '' : `${ESC(PLAYER_LABEL[holder(m)] || '')}: `}${ESC(itemName({ kind: 'nao', id: m.id }))}</option>`).join('')}</select>
           <button class="btn-primary btn-sm" data-act="found" style="margin-left:auto">Found settlement</button><div class="text-xs text-muted" id="tm-found-why" style="flex-basis:100%"></div>`
        : `<span class="text-muted text-xs">a Nao of yours in Ocean Zone ${st.ocean} founds it (16.6)</span>`}`;
    }
    const face = ((S.faces || {}).settlements || {})[name], up = face && resFace(face);
    h += `</div><div class="tm-row"><span class="tm-lbl">${caravan ? 'Caravan resource' : 'Naval resource'}</span>${c.resource_id != null
      ? ctrImg(resourcePiece(c.type, face, place), 30) + (up ? ` <strong>${ESC(face.name)}</strong> <span class="text-muted text-xs">only you see it</span>` : ' face down, waiting to be collected')
      : '<span class="text-muted">none</span>'}</div>`;
    // the moderator's hand corrections of the resource (they were the Settlements &
    // Caravans panel's; the moderator, 17 Dec 2026)
    if (freeEdit()) {
      const others = FACTIONS.filter(f => f !== own);
      const b = (act, label, tgt, title) => `<button class="btn-ghost btn-xs" data-colact="${act}"${tgt ? ` data-target="${tgt}"` : ''} title="${title || 'Moderator correction'}">${label}</button>`;
      let acts = '';
      if (c.resource_id != null) {
        if (own !== 'none') acts += b('take', `→ ${FACTION_NAME[own]}'s Warehouse`);
        acts += b('discard', 'Discard');
        acts += others.map(f => caravan ? b('send-hand', `→ ${FACTION_NAME[f]}`, f) : b('loot', `→ ${FACTION_NAME[f]} loot`, f)).join('');
      } else if (own !== 'none') acts += b('refill', 'Refill', null, 'Draw a resource onto it (moderator correction)');
      if (acts) h += `<div class="tm-row"><span class="tm-lbl">Correct</span><span class="tm-acts" style="flex-wrap:wrap">${acts}</span></div>`;
    }
    // A fortress may be built in a settlement (TM 17.5, Build Fortress (Settlement), 2 CP).
    if (!caravan) {
      const fort = S.markers.find(m => m.kind === 'status' && m.type === 'fortress' && m.space === place);
      h += `<div class="tm-row"><span class="tm-lbl">Fortress</span>${fort ? ctrImg(fort, 30) + ' <strong>built</strong>' : '<span class="text-muted">none</span>'}`;
      if (freeEdit() && fort) h += `<button class="btn-ghost btn-sm" data-act="delfort" style="margin-left:auto" title="Remove the fortress (moderator correction)">✕</button>`;
      else if (freeEdit() && own !== 'none') h += `<button class="btn-secondary btn-sm" data-act="addfort" style="margin-left:auto" title="Moderator correction">Build fortress</button>`;
      else if (!ro && !fort && own !== 'none') h += `<span class="text-muted text-xs" style="margin-left:auto">Build Fortress (Settlement), 2 CP, from the Player Card actions</span>`;
      else if (!ro && !fort) h += `<span class="text-muted text-xs" style="margin-left:auto">found a settlement first</span>`;
      h += `</div>`;
      // its Nao (18.7: at most one, of the settlement's power)
      const nao = S.markers.find(m => m.kind === 'nao' && m.space === place);
      h += `<div class="tm-row"><span class="tm-lbl">Nao</span>${nao ? ctrImg(nao, 34) + ` <strong>${ESC(itemName({ kind: 'nao', id: nao.id }))}</strong>` + naoLoot(nao.id) : '<span class="text-muted">none</span>'}`;
      if (!ro && nao && mineItem(nao) && _moving?.from !== place) h += `<button class="btn-secondary btn-sm" data-act="naomove" style="margin-left:auto">⤳ Move</button>`;
      else if (!ro && !nao && own !== 'none') h += `<span class="text-muted text-xs" style="margin-left:auto">move one here from its Ocean Zone (16.1)</span>`;
      h += `</div>`;
      if (!ro && nao && _moving?.from === place) {
        const dests = !freeEdit() ? naoNeighbours(place).map(o => [o.id, placeName(o.id)]) : [['built_naos', 'Built Naos box'], ...S.def.seas.filter(z => z.kind === 'ocean').map(z => [z.id, z.name]),
          ...S.def.settlements.filter(t => t.id !== place && !naoSettlementBlock(t.id, _moving.picks)).map(t => [t.id, t.name + ' (settlement)'])];
        h += `<div class="tm-move-bar"><div class="tm-move-what">⤳ Moving ${ESC(itemName({ kind: 'nao', id: nao.id }))}</div>
          <div class="tm-move-to"><label for="tm-col-dest">to</label><select id="tm-col-dest"><option value="">choose a destination…</option>
          ${dests.map(([v, n]) => `<option value="${v}">${ESC(n)}</option>`).join('')}</select>
          <button class="btn-primary btn-sm" data-act="naogo">Move</button>
          <span class="text-muted text-xs">or click it on the map</span> <a href="#" data-act="naocancel" class="text-xs">cancel</a></div><details class="tm-move-off text-xs" id="tm-move-off" hidden></details></div>`;
        queueMicrotask(() => lightMove());      // the server's answer for each place (16.1, 16.6)
      }
    }
  }
  h += `<div id="tm-msg" class="tm-msg"></div>`;
  box.innerHTML = h;
  box.classList.remove('hidden');
  box.querySelector('[data-act="close"]').addEventListener('click', () => { shutPanel(); renderPanel(); });
  const pick = box.querySelector('#tm-found-nao');
  if (pick && enforced() && !S.ctx.canEnable()) {      // 16.6: which of these Naos may found it now, and why the others may not
    const go = box.querySelector('[data-act="found"]');
    go.disabled = true;
    S.ctx.api.tmFoundOptions(S.game.id, place, S.ctx.faction()).then(r => {
      if (!pick.isConnected) return;
      const why = Object.fromEntries((r.naos || []).map(x => [x.nao, x.why]));
      [...pick.options].forEach(o => { o.disabled = !!why[o.value]; });
      const ok = [...pick.options].find(o => !o.disabled);
      if (ok) pick.value = ok.value;
      go.disabled = !ok;
      box.querySelector('#tm-found-why').innerHTML = [...pick.options].filter(o => o.disabled).map(o => `<div>${ESC(o.textContent)}: <span>${ESC(why[o.value])}</span></div>`).join('');
    }).catch(() => { go.disabled = false; });          // the server says it on the click
  }
  box.querySelector('[data-act="found"]')?.addEventListener('click', async () => {
    const nao = box.querySelector('#tm-found-nao')?.value;
    if (!nao) return;
    try {
      const r = await S.ctx.api.tmFoundSettlement(S.game.id, { nao, colony: place }, S.ctx.faction());
      if ((r.warnings || []).length) alert('Founded, with a warning:\n' + r.warnings.join('\n'));
      S.ctx.reload();
    } catch (e) { alert('Not founded: ' + e.message); }
  });
  box.querySelector('[data-act="naomove"]')?.addEventListener('click', () => {
    const nao = S.markers.find(m => m.kind === 'nao' && m.space === place);
    if (nao) { _moving = { from: place, picks: [{ item: { kind: 'nao', id: nao.id } }] }; renderPanel(); }
  });
  box.querySelector('[data-act="naocancel"]')?.addEventListener('click', (e) => { e.preventDefault(); _moving = null; renderPanel(); });
  box.querySelector('[data-act="naogo"]')?.addEventListener('click', () => {
    const to = box.querySelector('#tm-col-dest')?.value; if (!to) return;
    finishMove(to).then(err => {
      if (err) { msg(err); return; }
      S.place = to; renderPanel(); renderBoxes();
    });
  });
  box.querySelector('[data-act="addfort"]')?.addEventListener('click', () => {
    S.markers.push({ kind: 'status', space: place, type: 'fortress' });
    persist(`＋ ${placeName(place)}: fortress`);
    renderPanel();
  });
  box.querySelector('[data-act="delfort"]')?.addEventListener('click', () => {
    S.markers = S.markers.filter(m => !(m.kind === 'status' && m.type === 'fortress' && m.space === place));
    persist(`✕ ${placeName(place)}: fortress removed`);
    renderPanel();
  });
  box.querySelectorAll('[data-colact]').forEach(btn => btn.addEventListener('click', async () => {
    const api = S.ctx.api, gid = S.game.id, fac = S.ctx.faction(), act = btn.dataset.colact, tgt = btn.dataset.target;
    try {
      if (act === 'take') await api.tmColonyTakeToHand(gid, name, fac);
      else if (act === 'discard') { if (!confirm(`Discard the resource of ${placeName(place)}?`)) return; await api.tmColonyDiscard(gid, name, fac); }
      else if (act === 'refill') await api.tmRefillColony(gid, name, fac);
      else if (act === 'send-hand') await api.tmColonySendToHand(gid, name, tgt, fac);
      else if (act === 'loot') {
        const container = S.ctx.lootContainer ? await S.ctx.lootContainer(tgt, `Send to ${FACTION_NAME[tgt]}'s loot`) : 1;
        if (container == null) return;
        await api.tmColonySendToLoot(gid, name, tgt, container, fac);
      }
      S.ctx.reload();
    } catch (err) { msg('Not done: ' + err.message); }
  }));
  box.querySelector('#tm-col-owner')?.addEventListener('change', async (e) => {
    // the server drops the fortress of a settlement left without an owner; mirror it here
    if (e.target.value === 'none') S.markers = S.markers.filter(m => !(m.kind === 'status' && m.type === 'fortress' && m.space === place));
    try { await S.ctx.api.tmSetColonyOwner(S.game.id, name, e.target.value, S.ctx.faction()); S.ctx.reload(); }
    catch (err) { msg('Not saved: ' + err.message); }
  });
}

function unitOptions(power) {
  const opts = [];
  const seen = new Set();
  // Castile and Aragon put to sea in Spain's (joint) naval squadrons
  const navy = (power === 'castile' || power === 'aragon') ? 'spain' : null;
  Object.entries(S.def.catalog).forEach(([, c]) => {
    if (navy && c.power === navy && c.unit === 'ns') {
      c.faces.forEach(f => { const k = `${navy}|ns|${f.face}`; if (!seen.has(k)) { seen.add(k); opts.push([k, FACE_LABEL[f.face] + ' (Spain)']); } });
      return;
    }
    if (c.power !== power) return;
    if (c.unit === 'inf') { ['R', 'M'].forEach(f => { const k = `${power}|inf|${f}`; if (!seen.has(k)) { seen.add(k); opts.push([k, FACE_LABEL[f]]); } }); }
    else if (c.unit === 'ns') c.faces.forEach(f => { const k = `${power}|ns|${f.face}`; if (!seen.has(k)) { seen.add(k); opts.push([k, FACE_LABEL[f.face]]); } });
    else { const k = `${power}|${c.unit}|`; if (!seen.has(k)) { seen.add(k); opts.push([k, UNIT_LABEL[c.unit]]); } }
  });
  return opts;
}

// The panels that ask something live in the page's one place for it (#tm-now, tm-shell.js), beside
// the map; without that layout, over the map as before. `cls`/`tag` make it the first time.
function askPanel(id, cls, tag) {
  const sec = document.getElementById('tm-board-section');
  let el = document.getElementById(id);
  if (!sec) return el;
  if (!el) { el = document.createElement(tag || 'div'); el.id = id; if (cls) el.className = cls; }
  const now = nowHost();
  if (now) { if (el.parentNode !== now) now.appendChild(el); }
  else if (!el.isConnected || !sec.contains(el)) sec.insertBefore(el, document.getElementById('tm-board-body'));
  return el;
}
function msg(t) { const e = document.getElementById('tm-msg'); if (e) e.textContent = onlyLost(t) || ''; }

function wirePanel(box) {
  const place = S.place;
  const setQty = (cls, v) => {
    const pk = findPick('u:' + cls); if (!pk) return;
    const T = sum(stackAt(place, cls));
    pk.n = Math.max(1, Math.min(T, parseInt(v, 10) || 1));
    renderPanel();
    box.querySelector(`.tm-stack-row[data-cls="${cls}"] .tm-qn`)?.focus();
  };
  box.querySelectorAll('.tm-pick').forEach(cb => cb.addEventListener('change', () => {
    const key = cb.dataset.key;
    const rest = picksHere().filter(p => pickKey(p) !== key);
    let picks = rest;
    if (cb.checked) {
      if (key.startsWith('u:')) { const cls = key.slice(2); picks = [...rest, { cls, n: sum(stackAt(place, cls)) }]; }
      else { const [, kind, id] = key.split(':'); picks = [...rest, { item: { kind, id } }]; }
    }
    _moving = picks.length ? { from: place, picks } : null;
    renderPanel();
  }));
  box.querySelectorAll('.tm-qn').forEach(inp => inp.addEventListener('change', () => setQty(inp.closest('.tm-stack-row').dataset.cls, inp.value)));
  const dest = box.querySelector('#tm-move-dest'), go = box.querySelector('[data-act="go"]');
  dest?.addEventListener('change', () => { if (go) go.disabled = !dest.value; });
  box.querySelector('#tm-ctl-power')?.addEventListener('change', (e) => { setController(place, e.target.value); renderPanel(); });
  box.querySelectorAll('[data-act]').forEach(b => b.addEventListener('click', (ev) => {
    const act = b.dataset.act;
    if (act === 'addnao' && b.dataset.nao !== 'random') return;   // Columbus / Vasco da Gama: wired below
    if (act === 'go' && b.disabled) return;
    ev.preventDefault();
    if (act === 'go') {
      const to = dest.value;
      finishMove(to).then(err => { if (!err) S.place = to; renderPanel(); renderBoxes(); if (err) msg(err); });
      return;
    }
    const row = b.closest('.tm-stack-row'), cls = row?.dataset.cls;
    const item = b.closest('[data-item]')?.dataset.item;
    let err = null;
    if (act === 'close') shutPanel();
    else if (act === 'cancel') { _moving = null; }
    else if (act === 'move') { _moving = { from: place, picks: [{ cls, n: sum(stackAt(place, cls)) }] }; }
    else if (act === 'selall') {
      const ps = movablePicks(place, b.dataset.cat);
      const on = picksHere().length === ps.length && ps.every(p => findPick(pickKey(p)));
      _moving = on || !ps.length ? null : { from: place, picks: ps };
    }
    else if (act === 'qdec' || act === 'qinc') { const pk = findPick('u:' + cls); if (pk) return setQty(cls, pk.n + (act === 'qinc' ? 1 : -1)); }
    else if (act === 'minus') {
      // a naval squadron lost goes to the Turn Track, back to the pool next turn
      if (clsParts(cls).unit === 'ns' && place !== 'turn_track') {
        err = shiftUnits(place, cls, 1, 'turn_track');
        if (!err) persist(`⚓ ${placeName(place)}: 1 ${powerName(clsParts(cls).power)} squadron eliminated → Turn Track`);
      } else err = setStrength(place, cls, sum(stackAt(place, cls)) - 1);
    }
    else if (act === 'plus') err = setStrength(place, cls, sum(stackAt(place, cls)) + 1);
    else if (act === 'dismount') {
      const T = sum(stackAt(place, cls)), power = clsParts(cls).power;
      const n = parseInt(window.prompt(`Dismount how many ${powerName(power)} cavalry in ${placeName(place)} (of ${T})? They become regulars of the same power. This cannot be undone (5.3).`, String(T)), 10);
      if (!n) return;
      S.ctx.api.tmDismount(S.game.id, { space: place, power, n }, S.ctx.faction()).then(() => S.ctx.reload()).catch(e => alert('Not dismounted: ' + e.message));
      return;
    }
    else if (act === 'flipns') {
      const { power, face } = clsParts(cls);
      const to = face === 'C' ? 'S' : 'C';
      const m = stackAt(place, cls)[0];
      if (m) { m.face = to; persist(`⇄ ${placeName(place)}: 1 ${powerName(power)} ${FACE_LABEL[face].replace(/s$/, '')} → ${FACE_LABEL[to].replace(/s$/, '')}`); }
    }
    else if (act === 'kemal-back') {
      S.ctx.api.tmKemalBack(S.game.id, b.dataset.back === '1', S.ctx.faction()).then(() => S.ctx.reload()).catch(e => alert('Not changed: ' + e.message));
      return;
    }
    else if (act === 'moveitem') { const [kind, id] = item.split(':'); _moving = { from: place, picks: [{ item: { kind, id } }] }; }
    else if (act === 'withdraw') {
      const [, id] = item.split(':');
      S.ctx.api.tmMove(S.game.id, { from: place, to: 'turn_track', picks: [{ item: { kind: 'nao', id } }] }, S.ctx.faction())
        .then(() => S.ctx.reload()).catch(e => toast(e.message, 'notice'));
      return;
    }
    else if (act === 'damage') {
      const [, id] = item.split(':'); const m = S.markers.find(x => x.kind === 'nao' && x.id === id);
      m.damaged = !m.damaged; persist(`⚓ ${placeName(place)}: nao ${m.damaged ? 'damaged' : 'repaired'}`);
    }
    else if (act === 'delitem') {
      const [kind, id] = item.split(':');
      if (toTurnTrack({ kind, id }, place)) {
        S.markers.find(x => x.kind === kind && x.id === id).space = 'turn_track';
        persist(`⚓ ${placeName(place)}: ${itemName({ kind, id })} eliminated → Turn Track`);
      } else {
        S.markers = S.markers.filter(x => !(x.kind === kind && x.id === id));
        persist(`✕ ${placeName(place)}: ${itemName({ kind, id })} ${place === 'turn_track' ? 'back to the pool' : 'taken off the map'}`);
      }
    }
    else if (act === 'delstatus') {
      const type = b.closest('[data-status]').dataset.status;
      S.markers = S.markers.filter(x => !(x.space === place && ((x.kind === 'status' && x.type === type) || (type === 'mesta' && x.kind === 'mesta'))));
      persist(`✕ ${placeName(place)}: ${type.replace(/_/g, ' ')} removed`);
    }
    else if (act === 'add') {
      const k = document.getElementById('tm-add-unit').value, n = +document.getElementById('tm-add-n').value || 0;
      if (k && n > 0) err = setStrength(place, k, sum(stackAt(place, k)) + n, 'added');
    }
    else if (act === 'addleader') {
      const id = document.getElementById('tm-add-leader').value;
      if (id) { S.markers.push({ kind: 'leader', space: place, id }); persist(`＋ ${placeName(place)}: ${leaderOf(id).name}`); }
    }
    else if (act === 'addnao') {
      const power = document.getElementById('tm-add-naopower').value;
      let id = b.dataset.nao;
      const build = (nid) => {
        S.markers.push({ kind: 'nao', space: place, id: nid });
        persist(`⚓ ${placeName(place)}: ${powerName(power)} builds ${NAMED_NAOS[nid] ? NAMED_NAOS[nid] + "'s nao" : 'a nao'} (${itemName({ kind: 'nao', id: nid })})`);
      };
      if (id === 'random') {
        const free = naosOffMap(power).filter(n => !NAMED_NAOS[n.id]);
        if (!free.length) err = `${powerName(power)} has no naos left to build.`;
        else if (free.length === 1) id = free[0].id;
        else {
          // Which nao: the server's die (verifiable, in the journal), never the browser's.
          const pick = free.map(n => n.id);
          serverRoll(pick.length, 1, `${powerName(power)} builds a nao (${placeName(place)}): which of ${pick.length}`)
            .then(([r]) => {
              const nid = pick[r - 1];
              if (S.markers.some(m => m.kind === 'nao' && m.id === nid)) { msg('That nao was built meanwhile — try again.'); return; }
              build(nid); renderPanel(); renderBoxes();
            })
            .catch(e => msg('Nao not built: ' + (e && e.message ? e.message : e)));
          return;
        }
      }
      if (!err && id) build(id);
    }
    else if (act === 'pmove' || act === 'pflip' || act === 'pdel') {
      const m = S.markers[+b.closest('[data-pidx]').dataset.pidx];
      if (m && act === 'pmove') { const to = b.closest('[data-pidx]').querySelector('.tm-p-dest').value; if (to) movePiece(m, to); }
      else if (m && act === 'pflip') { if (m.face === 'back') delete m.face; else m.face = 'back'; persist(`⇄ ${pieceName(m)} (${where(place)})`); }
      else if (m) { S.markers = S.markers.filter(x => x !== m); persist(`✕ ${pieceName(m)} taken off (${where(place)})`); }
    }
    else if (act === 'addpiece') {
      const t = document.getElementById('tm-add-piece').value;
      if (t) { const m = { kind: 'piece', type: t, space: place }; S.markers.push(m); persist(`＋ ${pieceName(m)} → ${where(place)}`); }
    }
    else if (act === 'nasrid-flip') flipNasridHome(spaceOf(place));
    else if (act === 'explore' || act === 'unexplore') {
      const p = act === 'explore' ? document.getElementById('tm-explore-p').value : b.dataset.p, power = EXPLORER_POWER[p];
      if (act === 'explore' && p && !exploredBy(place, p)) {
        S.markers.push({ kind: 'control', space: place, power, shape: 'hex' });
        persist(`🧭 ${placeName(place)} explored by ${PLAYER_LABEL[p]}`);
      } else if (act === 'unexplore') {
        S.markers = S.markers.filter(x => !(x.kind === 'control' && x.space === place && x.power === power));
        persist(`✕ ${placeName(place)}: ${PLAYER_LABEL[p]}'s exploration marker removed`);
      }
    }
    else if (act === 'cart' || act === 'cartaward') {
      // the server rolls (or, for the moderator, awards) it (backend castle/games/tm/exploration.py)
      S.ctx.api.tmCartography(S.game.id, { zone: place, player: b.dataset.p, award: act === 'cartaward' }, S.ctx.faction())
        .then(r => { if (r && r.result) msg(`🎲 ${r.dice.join('+')} + ${r.crew} crew${r.mods ? ` + ${r.mods}` : ''} = ${r.total}: ${r.result === 'cartography' ? 'the Cartography VP' : r.result === 'sunk' ? 'the Nao is sunk' : 'no effect'}`); S.ctx.reload(); },
              e => msg('Not done: ' + e.message));
    }
    else if (act === 'addstatus') {
      const type = document.getElementById('tm-add-status').value;
      if (type === 'mesta') { S.markers = S.markers.filter(x => x.kind !== 'mesta'); S.markers.push({ kind: 'mesta', space: place }); }
      else S.markers.push({ kind: 'status', space: place, type });
      persist(`＋ ${placeName(place)}: ${type.replace(/_/g, ' ')}`);
    }
    renderPanel(); renderBoxes();
    if (err) msg(err);
  }));
  const lp = document.getElementById('tm-add-lpower'), ls = document.getElementById('tm-add-leader');
  if (lp && ls) {
    const fillL = () => {
      // Ferdinand is one counter with two sides (20.5): the two-colour one, and the red one after Isabella Dies
      const SIDES = ['ferdinand', 'ferdinand_aragon'];
      const onMap = (id) => S.markers.some(m => m.kind === 'leader' && (m.id === id || (SIDES.includes(id) && SIDES.includes(m.id))));
      const free = S.def.leaders.filter(l => l.power === lp.value && !onMap(l.id));
      ls.innerHTML = free.length ? free.map(l => `<option value="${l.id}">${ESC(l.name)}</option>`).join('') : '<option value="">(all on the map)</option>';
    };
    lp.addEventListener('change', fillL); fillL();
  }
  const np = document.getElementById('tm-add-naopower'), nn = document.getElementById('tm-nao-named');
  if (np && nn) {
    const fillN = () => {
      const named = naosOffMap(np.value).filter(n => NAMED_NAOS[n.id]);
      nn.innerHTML = named.map(n => `<button class="btn-ghost btn-sm" data-act="addnao" data-nao="${n.id}">${ESC(NAMED_NAOS[n.id])}</button>`).join(' ');
      nn.querySelectorAll('[data-act]').forEach(x => x.addEventListener('click', () => addNamed(x.dataset.nao)));
      const left = naosOffMap(np.value).filter(n => !NAMED_NAOS[n.id]).length;
      const hint = document.getElementById('tm-add-hint'); if (hint) hint.textContent = `${powerName(np.value)}: ${left} nao${left === 1 ? '' : 's'} left for a random build.`;
    };
    const addNamed = (id) => {
      S.markers.push({ kind: 'nao', space: place, id });
      persist(`⚓ ${placeName(place)}: ${powerName(np.value)} builds ${NAMED_NAOS[id]}'s nao (${itemName({ kind: 'nao', id })})`);
      renderPanel(); renderBoxes();
    };
    np.addEventListener('change', () => { _naoPower = np.value; fillN(); }); fillN();
  }
  const pw = document.getElementById('tm-add-power'), un = document.getElementById('tm-add-unit');
  if (pw && un) {
    const fill = () => {
      un.innerHTML = unitOptions(pw.value).map(([k, l]) => `<option value="${k}">${ESC(l)}</option>`).join('');
      hint();
    };
    const hint = () => {
      const k = un.value, el = document.getElementById('tm-add-hint');
      if (!k || !el) return;
      const left = kindsFor(k).map(x => `${x.values.join('/')}×${poolLeft(x.ct)}`).join(', ');
      el.textContent = `Pool left (value×counters): ${left}`;
    };
    pw.addEventListener('change', fill); un.addEventListener('change', hint);
    fill();
  }
}

// Carry out the picked move to `to`: stacks first (they may be refused for
// want of counters, and then nothing moves), leaders and naos after.
// boxes that hold pieces, never units: the noble houses' loyalty tracks, the
// VP depot and the Papal Curia (the Pope's box follows the Papacy's ally)
function holdsUnits(id) {
  const box = S.def.boxes.find(b => b.id === id);
  return !box || (box.kind !== 'noble' && box.kind !== 'depot' && box.kind !== 'cart' && box.kind !== 'turn' && id !== 'pope');
}

// 20.9: when a foreign war is over, France's units on the card go back to
// Paris, Portugal's to a home key it controls (none: they stay on the card).
const WAR_HOME = { war_burgundy: 'france', war_brittany: 'france', tribal_insurrection: 'portugal' };
function warReturn(from, picks) {
  const pw = WAR_HOME[from];
  if (!pw || !picks.some(p => (p.cls ? clsParts(p.cls).power : leaderOf(p.item?.id)?.power) === pw)) return null;
  return pw === 'france' ? ['paris']
    : S.def.spaces.filter(sp => sp.home === 'portugal' && sp.type === 'key' && controllerOf(sp.id) === 'portugal').map(sp => sp.id);
}
// The server makes the move (backend castle/games/tm/moves.py: the checks and
// the counter solver finishMove used to run here, the same word for word),
// after any save still on its way, so it moves what the player sees. Returns
// the reason it was refused, or null.
let _moveBusy = false;
// ── Moving from the map (the owner, 21 Dec 2026): in your impulse, the places the chosen
// pieces may reach light up as the server sees them (games/tm/movecheck.targets: the same
// checks the move gets), each with its CP; the select names the cost or why not, and adds
// the ports a naval transport reaches. A click on a place the move cannot go says why.
let _moveLit = { key: null, list: null };
function moveLeft() { const b = _menu.data && _menu.data.budget; return b ? b.left : null; }
function moveOff(t) {
  if (t.why) return t.why;
  const left = moveLeft();
  return t.cost != null && left != null && t.cost > left ? `needs ${t.cost} CP, ${left} left` : null;
}
// what a legal move starts there (movecheck.fight): for the list, the hint and the confirmation
const FIGHT_WORD = { battle: 'a battle', siege: 'a siege', inside: 'no siege: they shut themselves in', naval: 'a naval combat', capture: 'enemy leaders alone' };
function fightText(f) {
  if (!f) return '';
  const vs = (f.against || []).join(', ');
  const what = f.kind === 'battle' ? `⚔ battle against ${vs} (unless they avoid it or withdraw inside, 13.3, 13.4)`
    : f.kind === 'inside' ? `🏰 no battle and no siege: ${vs} (${f.withdraws}) always withdraw inside (21.1), and your units do not outnumber them; they go back or move on (13.4)`
    : f.kind === 'siege' && f.withdraws ? `🏰 lays siege to it: no battle, ${vs} (${f.withdraws}) always withdraw inside (21.1)`
    : f.kind === 'siege' ? `🏰 lays siege to it${vs ? ` (held by ${vs})` : ''} (15)`
    : f.kind === 'naval' ? `⚓ naval combat against ${vs} (16.1)`
    : f.kind === 'capture' ? `enemy leaders alone there (${vs}): captured (13.1)` : '';
  const ic = (f.intercept || []).length ? `may be intercepted by ${f.intercept.map(p => PLAYER_LABEL[p] || p).join(', ')}` : '';
  return [what, ic].filter(Boolean).join('; ');
}
// The odds of a fight (tm-odds.js), as the server counts them: with the move's targets, for an assault
// as its formation is chosen, and in the battle panel while its cards are
const oddsLook = {
  name: (p) => PLAYER_LABEL[p] || (p ? powerName(p) : ''), me: () => S.ctx.faction(), place: (id) => placeName(id),
  counters: (picks) => (picks || []).map(p => (p.cls ? unitCtrs(p.cls, p.n, 24) : ctrImg(p.item, 24))).join(''),
};
// The table of a fight not yet begun, asked for while its question is on the screen (the slot of oddsSlot)
const oddsSlot = '<div data-odds-ahead><div class="text-xs text-muted">Counting every outcome…</div></div>';
function fillOddsAhead(asked, when) {
  const slot = document.querySelector('[data-odds-ahead]');
  if (!slot) return;
  asked().then(r => { slot.innerHTML = fightOddsHtml(r?.odds, oddsLook, when); }).catch(() => { slot.innerHTML = ''; });
}
const oddsWin = (f) => (f && f.odds && f.odds.length === 1 ? f.odds[0].win : null);
function fightTag(t) {
  const f = t.fight;
  if (!f) return '';
  const k = f.kind === 'battle' ? ` ⚔ ${(f.against || []).join(', ')}` : f.kind === 'siege' ? ' 🏰 siege' : f.kind === 'inside' ? ' 🏰 no siege' : f.kind === 'naval' ? ` ⚓ ${(f.against || []).join(', ')}` : f.kind === 'capture' ? ' ⚔ leaders' : '';
  return k + (oddsWin(f) != null ? ` · dice won ${oddsWin(f)}%` : '') + ((f.intercept || []).length ? ' · interception?' : '');
}
// The reasons whole: a long one does not fit in the list, and a phone has no pointer to rest on it (audit 3, PAGEA-17)
function whyNotThere() {
  const box = document.getElementById('tm-move-off');
  const no = [...((document.getElementById('tm-move-dest') || document.getElementById('tm-col-dest'))?.options || [])].filter(o => o.disabled && o.title);
  if (!box) return;
  box.hidden = !no.length;
  box.innerHTML = no.length ? `<summary>Where they may not go, and why</summary>${no.map(o => `<div><strong>${ESC(placeName(o.value))}</strong>: <span>${ESC(o.title)}</span></div>`).join('')}` : '';
}
let _moveShown = false;          // the places lit on the map are those of a move
const moveLights = (ids, fights) => { _moveShown = !!ids.length; S.ctrl?.targets(ids, fights); };
// the server says where a player's pieces may go, or why nowhere now (gameplay._tm_no_move_now); the
// moderator's go anywhere, and the Winter's moves by hand have their own places (18.5, 18.7)
const asksServer = () => {
  const gv = S.game.game_variables || {};
  return myImpulseOpen() || (!freeEdit() && !S.ctx.readOnly() && S.game.status === 'active' && PLAYERS.includes(S.ctx.faction())
    && gv.tm_winter_started_turn !== (S.game.current_turn || 1));
};
// The panel shuts: the move goes with it, but on a phone, where the panel covers the map, it goes on
// with its line and its places, to touch one (audit 4, PAGEC-7)
function shutPanel() {
  if (!(shellNarrow() && document.getElementById('tm-map-hint')?.dataset.kind === 'move')) _moving = null;
  S.place = null;
}
// what holds the move is his own Headline to play, or his event's form: that is brought into view
function showFirst() {
  const b = document.getElementById('headlines-play-btn') || document.querySelector('#tm-event:not([hidden]) [data-ev="go"]');
  if (!b) return;
  if (shellNarrow()) { S.place = null; renderPanel(); shellSheet('now'); } else shellPart('now');
  b.scrollIntoView({ block: 'center', behavior: 'smooth' });
  b.focus({ preventScroll: true });
}
function lightMove(back, near) {
  whyNotThere();
  if (!_moving) dropMoveHint();
  if (!_moving || back || !asksServer()) { _moveLit = { key: null, list: null }; return; }
  const key = `${S.game.id}:${_moving.from}:${JSON.stringify(_moving.picks)}:${S.game.sync_token || ''}:${moveLeft()}`;
  const apply = () => {
    if (!_moving) return;
    const list = _moveLit.list || [], ok = list.filter(t => !moveOff(t));
    const fights = ok.filter(t => t.fight && t.fight.kind);
    moveLights(ok.map(t => t.to), fights.map(t => t.to));
    const sel = document.getElementById('tm-move-dest') || document.getElementById('tm-col-dest');
    if (sel) {
      [...sel.options].forEach(o => {
        const t = list.find(x => x.to === o.value); if (!t || o.dataset.lit) return;
        const off = moveOff(t); o.dataset.lit = '1';
        o.textContent += off ? ` · ✕ ${off.length > 70 ? 'the reason is below' : off}` : `${t.cost != null ? ` (${t.cost} CP)` : ''}${fightTag(t)}${(t.warnings || []).length ? ` ⚠ ${t.warnings.join('; ')}` : ''}`;
        if (off) { o.disabled = true; o.title = off; }
      });
      whyNotThere();
      const far = ok.filter(t => t.transport);
      if (far.length && !sel.querySelector('optgroup[data-far]')) {
        const g = document.createElement('optgroup'); g.label = 'By naval transport (16.3)'; g.dataset.far = '1';
        far.forEach(t => { const o = document.createElement('option'); o.value = t.to; o.dataset.lit = '1'; o.textContent = `${placeName(t.to)}${t.cost != null ? ` (${t.cost} CP)` : ''}${fightTag(t)}`; g.appendChild(o); });
        sel.appendChild(g);
      }
    }
    const costs = {};
    ok.forEach(t => { const k = t.cost == null ? '?' : t.cost; costs[k] = (costs[k] || 0) + 1; });
    const nf = fights.length ? ` Red ring: ${fights.length === 1 ? 'the move fights there' : `${fights.length} where the move fights`} (${[...new Set(fights.map(t => FIGHT_WORD[t.fight.kind]))].join(', ')}).` : '';
    mapHint(ok.length ? `Click where they go: ${ok.length} place${ok.length === 1 ? '' : 's'} lit up (${Object.entries(costs).sort().map(([c, n]) => `${n} for ${c} CP`).join(', ')}).${nf} ✕ to stop.`
      : 'Nowhere these pieces may move now (the reasons are in the list of destinations). ✕ to stop.', 'move');
  };
  if (_moveLit.key === key) { if (_moveLit.list) apply(); return; }
  _moveLit = { key, list: null };
  S.ctx.api.tmMoveTargets(S.game.id, _moving.from, _moving.picks, S.ctx.faction())
    .then(d => {
      if (_moveLit.key !== key) return;
      _moveLit.list = (d && d.targets) || [];
      // not now, wherever they go: the reason, and the pieces are not in hand any more, nor is the page held (audit 4, CORG-7, -8)
      if (d && d.why) {
        const asked = !_moving?.lit;
        _moving = null; renderPanel(); moveLights([]);
        if (asked) toast(d.why, 'notice');
        msg(d.why);
        if (asked) showFirst();
        return;
      }
      if (!_moveLit.list.length && !myImpulseOpen()) { near?.(); return; }      // by hand (the moderator acting for a player, the rules off)
      if (_moving) _moving.lit = true;
      apply(); showLit(_moveLit.list.filter(t => !moveOff(t)).map(t => t.to));
    })
    .catch(() => { if (_moveLit.key === key) { _moveLit.list = []; near?.(); } });      // not known: the server says it on the click
}
// A destination the move can never reach, said before the "cannot be undone" dialog (22 Dec 2026:
// a click on the Built Naos box with squadrons from Lisbon asked for confirmation; the server refused
// only afterwards). The same reasons as the server's (gameplay._tm_enforce_box_move), and a space or
// Sea Zone the targets list (movecheck.targets: every place in reach) does not hold.
const notYet = (id) => { const sp = spaceOf(id); return sp && !inPlay(sp) && !freeEdit() ? 'not in play before Turn 4 (2.4)' : null; };
function moveRefusal(mv, to, still = false) {      // still: without the server's list, which may be on its way
  if (freeEdit()) return null;                       // the moderator moves anything anywhere
  const picks = mv.picks, naos = picks.filter(p => p.item?.kind === 'nao').length;
  const expl = (x) => String(x || '').startsWith('ocean_') || x === 'built_naos';
  const colony = (x) => S.def.settlements.some(t => t.id === x);
  if ((expl(to) || expl(mv.from)) && naos < picks.length) {
    return 'Only Naos move on the Exploration Map (16.1); squadrons go to an Ocean Zone and back as escorts (the Send Naval Escort action, the Spring\'s Naval Escort Segment)';
  }
  if (naos && !((expl(to) || colony(to)) && (expl(mv.from) || colony(mv.from)))) {
    return 'Naos move between the Built Naos box, the Ocean Zones and the settlements (16.1)';
  }
  // the printed boxes (Djerba, Overseas Voyages, the Turn Track...): no player's move enters or leaves them
  const boxed = [mv.from, to].find(x => !naos && !expl(x) && !WAR_HOME[x] && !S.def.spaces.some(p => p.id === x) && !S.def.seas.some(z => z.id === x));
  if (boxed && enforced()) return `${placeName(boxed)}: its counters are moved by the server or by the moderator, not by a player's move`;
  if (naos && !naoReaches(mv.from, to)) return `${placeName(to)} is out of reach of these pieces in one move`;
  if (still) return null;
  if (notYet(to)) return notYet(to);
  const list = _moveLit.list;
  const onMap = S.def.spaces.some(x => x.id === to) || S.def.seas.some(z => z.id === to);
  const said = list && list.find(t => t.to === to);
  if (said && said.why) return said.why;
  if (!naos && list && list.length && onMap && !list.some(t => t.to === to)) {
    return `${placeName(to)} is out of reach of these pieces in one move`;
  }
  return null;
}
async function finishMove(to) {
  const mv = _moving;
  if (!mv || !to || to === mv.from || _moveBusy) return null;
  const refused = moveRefusal(mv, to);
  if (refused) { toast(`${placeName(to)}: ${refused}`, 'notice'); return `Not moved: ${refused}`; }
  // a move in one's own impulse spends CP and is never undone: one more click (21 Dec 2026)
  const goes = _moveLit.list && _moveLit.list.find(x => x.to === to), fights = goes && fightText(goes.fight);
  if (myImpulseOpen() && S.ctx.confirmIrreversible) {
    const counted = !!goes?.fight?.odds?.length;
    const asked = S.ctx.confirmIrreversible(`Move ${moveWhat(mv)} from ${placeName(mv.from)} to ${placeName(to)}`, fights ? `<div class="text-sm">${ESC(fights)}</div>
        <div class="text-xs text-muted">The server runs it now, and stops for the Response and Combat cards of whoever asked to be asked.</div>
        ${counted ? oddsSlot : ''}` : '');
    if (counted) fillOddsAhead(() => S.ctx.api.tmMoveOdds(S.game.id, mv.from, to, mv.picks, S.ctx.faction()), 'move');
    if (!(await asked)) return 'Not moved: pick the destination again, or untick what stays.';
  }
  _moveBusy = true;
  try {
    await (S.queue || Promise.resolve());
    await S.ctx.api.tmMove(S.game.id, { from: mv.from, to, picks: mv.picks }, S.ctx.faction());
    _moving = null;
    S.ctx.reload();
    return null;
  } catch (e) {
    return e.message;
  } finally {
    _moveBusy = false;
  }
}

// What was being chosen on the map is dropped: the order may be done already (audit 4, PAGEC-1)
export function tmDropChoice() {
  if (!S) return;
  closeRadial(); stopActPick(true); _menuSel._open = null; _menu.err = '';
  if (_springPick) { _springPick = null; mapHint(''); }
  if (_moving) { _moving = null; renderPanel(); }
  S.ctrl?.targets([]);
}
// The journal told on the map (tm-replay.js): the places to light up, and the names it looks for
export function tmSpot(ids) {
  if (!S || !S.ctrl) return;
  if (_actPick) stopActPick(true);
  if (_moving) { _moving = null; renderPanel(); }
  S.ctrl.targets(ids || []);
}
export function tmSpotLow(ids) {      // most of them in the lower half of what is in sight
  const [, y, , h] = (S?.ctrl?.root.getAttribute('viewBox') || '0 0 1 1').split(/\s+/).map(Number);
  const ps = ids.map(i => S.ctrl.place(i)).filter(Boolean);
  return ps.length > 0 && ps.filter(p => p.y > y + h * 0.52).length * 2 >= ps.length;
}
export function tmSpotHost() { return S && _tab === 'map' ? document.getElementById('tm-board-canvas') : null; }
let _spotNames = null;
export function tmSpotPlaces() {
  if (!_spotNames && S) _spotNames = [...S.def.spaces, ...S.def.seas, ...(S.def.settlements || [])].map(p => ({ id: p.id, name: p.name }));
  return _spotNames || [];
}
// What the plays of the others need to be drawn on the map (play-anim.js): the places by their names or
// ids, and the game's own counters for what the journal names.
const plain = (s) => String(s || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().trim();
let _byName = null;
function namedPlace(x) {
  if (!S || x == null) return null;
  if (S.ctrl.place(x)) return x;
  if (!_byName) { _byName = new Map(); [...S.def.boxes, ...(S.def.settlements || []), ...S.def.seas, ...S.def.spaces].forEach(p => _byName.set(plain(p.name), p.id)); }
  return _byName.get(plain(x)) || _byName.get(plain(String(x).replace(/\s*\(.*$/, ''))) || null;
}
const JOURNAL_UNIT = { R: ['inf', 'R'], M: ['inf', 'M'], C: ['cav'], A: ['art'], NS: ['ns', 'S'], corsair: ['ns', 'C'] };
function journalArt(u) {
  if (u.nao) return [S.ctrl.artOf({ kind: 'nao', id: u.nao })];
  if (u.name) {
    const n = plain(u.name), l = S.def.leaders.find(x => plain(x.name) === n || x.id === n.replace(/ /g, '_')) || S.def.leaders.find(x => n.endsWith(plain(x.name).replace(/^.*[. ]/, '')));
    return l ? [S.ctrl.artOf({ kind: 'leader', id: l.id })] : [];
  }
  const p = Object.entries(S.def.powers).find(([, v]) => plain(v.name) === plain(u.power)), [unit, face] = JOURNAL_UNIT[u.unit] || [];
  if (!p || !unit) return [];
  const fs = [], from = (kind) => Object.entries(S.def.catalog).filter(([, c]) => c.power === (p[0] === 'spain' && kind !== 'reg' ? 'castile' : p[0]) && c.unit === kind)
    .forEach(([id, c]) => c.faces.forEach(f => { if (!face || !f.face || f.face === face) fs.push({ ctype: id, v: f.v, face: f.face }); }));
  from(unit); if (!fs.length && unit === 'inf') from('reg');
  fs.sort((a, b) => b.v - a.v);
  const out = [];
  let n = u.n;
  while (n > 0 && fs.length && out.length < 6) { const f = fs.find(x => x.v <= n) || fs[fs.length - 1]; out.push(S.ctrl.artOf({ kind: 'unit', ...f })); n -= f.v; }
  return out;
}
export function tmAnimKit() {
  const host = tmSpotHost();
  return host && S.ctrl && !host.closest('[hidden]') ? { host, root: () => S && S.ctrl.root, place: (id) => S.ctrl.place(id), idOf: namedPlace, center: (x, y) => S.ctrl.centerOn(x, y), art: journalArt,
    action: (key, e) => { const src = counterSrc(key, e.action_data?.faction); return src ? { src, w: 84, h: ['squadron', 'corsair', 'escort', 'naval_move'].includes(key) ? 42 : 84 } : null; } } : null;
}
const picking = () => document.dispatchEvent(new Event('tm:pick'));      // a choice on the map begins: the telling makes room

// ── The place under the pointer: whose it is, who is there and, while a move or an action is
// being chosen, what going there costs and whether it fights (25 Dec 2026).
let _pcAt = null, _pcT = 0;
function placeCard(id, ev) {
  let box = document.getElementById('tm-pcard');
  const off = () => { clearTimeout(_pcT); _pcAt = null; if (box) box.hidden = true; };
  if (!id || !S || document.querySelector('.tm-radial')) { off(); return; }
  const put = () => {
    if (!box || box.hidden) return;
    const w = box.offsetWidth, h = box.offsetHeight, x = ev.clientX, y = ev.clientY;
    box.style.left = `${Math.max(6, x + 18 + w > innerWidth ? x - w - 14 : x + 18)}px`;
    box.style.top = `${Math.max(6, Math.min(y + 16, innerHeight - h - 8))}px`;
  };
  if (id === _pcAt) { put(); return; }
  clearTimeout(_pcT); if (box) box.hidden = true;
  _pcAt = id;
  _pcT = setTimeout(() => {
    if (_pcAt !== id || !S) return;
    if (!box) { box = document.createElement('div'); box.id = 'tm-pcard'; box.className = 'tm-pcard'; box.setAttribute('role', 'tooltip'); document.body.appendChild(box); }
    box.innerHTML = placeCardHtml(id); box.hidden = false; put();
  }, 140);
}
function placeCardHtml(id) {
  const sp = spaceOf(id), who = sp ? controllerOf(id) : null, by = {};
  const of = (p) => (by[p] = by[p] || { u: {}, l: [], n: 0 });
  S.markers.filter(m => m.space === id).forEach(m => {
    if (m.kind === 'unit') { const k = clsOf(m); if (k) { const g = of(clsParts(k).power); g.u[k] = (g.u[k] || 0) + (Number(m.v) || 1); } }
    else if (m.kind === 'leader') { const l = leaderOf(m.id); if (l) of(l.power).l.push(l); }
    else if (m.kind === 'nao') of(naoPower(m.id) || naoOf(m.id)?.power).nao = [...(of(naoPower(m.id) || naoOf(m.id)?.power).nao || []), m];
  });
  const lines = Object.entries(by).map(([p, g]) => {
    return `<div class="tm-pc-l"><div><strong>${ESC(powerName(p))}</strong>${
      Object.entries(g.u).map(([k, n]) => `<div class="tm-pc-u">${unitCtrs(k, n, 30)}<span>${unitWords(k, n)}</span></div>`).join('')}${
      (g.nao || []).map(m => `<div class="tm-pc-u">${ctrImg(m, 30)}<span>${ESC(itemName({ kind: 'nao', id: m.id }))}</span></div>`).join('')}${
      g.l.map(l => `<div class="tm-pc-u">${ctrImg({ kind: 'leader', id: l.id }, 30)}<span>${ESC(l.name)}</span>${l.battle != null ? ` <span class="tm-pc-r">battle ${l.battle}</span>` : ''}${l.command != null ? ` <span class="tm-pc-r">command ${l.command}</span>` : ''}</div>`).join('')}</div></div>`;
  });
  let go = '';
  if (_moving && id !== _moving.from) {
    const t = _moveLit.list && _moveLit.list.find(x => x.to === id), no = t && moveOff(t);
    go = !_moveLit.list ? '' : !t ? '<div class="tm-pc-go is-no">Your move does not reach it</div>'
      : no ? `<div class="tm-pc-go is-no">${ESC(no)}</div>`
      : `<div class="tm-pc-go">${t.cost != null ? `<strong>${t.cost} CP</strong>` : 'Your move reaches it'}${t.fight?.kind ? ` · <span class="tm-pc-f">${FIGHT_WORD[t.fight.kind]}</span>` : ''}${oddsWin(t.fight) != null ? `<div class="tm-pc-odds">You win the dice ${oddsWin(t.fight)}% of the time</div>${t.fight.odds[0].holds ? '<div class="tm-pc-w">⚠ If any of them is left, you must retreat even if you win (21.8)</div>' : ''}` : ''}</div>${(t.warnings || []).map(w => `<div class="tm-pc-w">⚠ ${ESC(w)}</div>`).join('')}`;
  } else if (_actPick) go = _actPick.places[id] ? `<div class="tm-pc-go">${ESC(_actPick.label)}: click</div>` : '';
  const siege = (S.game.game_variables?.tm_sieges || {})[id];
  return `<div class="tm-pc-h"><strong>${ESC(placeName(id))}</strong>${sp ? `<span>${TYPE_LABEL[typeNow(sp)] || ''}</span>` : ''}</div>
    ${sp ? `<div class="tm-pc-c">${swatch(who)}<span>${ESC(powerName(who))}</span>${sp.home && !isHomeOf(sp, who) ? ` <span class="text-muted">home of ${ESC(powerName(homeNow(sp)))}</span>` : ''}</div>` : ''}
    ${siege ? '<div class="tm-pc-s">🏰 Under siege</div>' : ''}${lines.join('')}${go}`;
}
function onPlaceClick(id, ev) {
  placeCard(null);
  if (/^cart\.ocean_/.test(id)) id = id.slice(5);   // a Cartography box opens its Ocean Zone
  closeRadial();
  if (_actPick) { actPickPlace(id, ev); return; }                // an action chosen in the menu: where it is done
  if (_springPick && ev && springDest(id, ev)) return;  // the Spring deployment chosen on the map: where it goes
  if (!_moving && ev && eventRadial(id, ev)) return;    // your event asks for a place, and this is one of them
  if (!_moving && ev && (springRadial(id, ev) || openRadial(id, ev))) return;   // your Spring deployment, or your impulse's CP
  if (_moving && id !== _moving.from) {
    const lit = _moveLit.list && _moveLit.list.find(t => t.to === id), off = lit && moveOff(lit);
    if (off) { toast(`${placeName(id)}: ${off}`, 'notice'); return; }
    mapHint('');
    finishMove(id).then(err => {
      if (!err) S.place = id;
      renderPanel(); renderBoxes();
      if (err) msg(err);
    });
    return;
  }
  S.place = id;
  renderPanel();
  if (nowHost()) shellPart('now');                               // the place is read there, whatever tab was open
}

// ── off-board boxes (foreign wars, the tribal insurrection…) ──────────────
// The dungeons and the Garrison against England are drawn on the Power Boards
// (a click there opens the box here); the move list still offers them.
const ON_POWER_BOARD = (id) => /^dungeon\./.test(id) || id === 'england_garrison';
// A war's card on the table (the moderator, 17 Dec 2026): its box becomes the card, with
// the troops laid over it, as at the table. Which cards are on the table: the active
// events (fetched with each load of the game: loadOnTable).
const WAR_CARD = { war_burgundy: 'TM-016', war_brittany: 'TM-017', tribal_insurrection: 'TM-024', ottoman_venetian_war: 'TM-129' };
let _onTable = { game: null, nids: new Set() };
function loadOnTable() {
  const gid = S.game?.id;
  S.ctx?.api?.getActiveEvents?.(gid).then(evs => {
    const nids = new Set((evs || []).map(e => e.card?.card_natural_id).filter(Boolean));
    const was = [..._onTable.nids].sort().join(), now = [...nids].sort().join();
    _onTable = { game: gid, nids };
    if (was !== now) renderBoxes();
  }).catch(() => {});
}
function renderBoxes() {
  if (_poolOpen) renderPool();
  const host = document.getElementById('tm-boxes');
  if (!host) return;
  const onTable = _onTable.game === S.game?.id ? _onTable.nids : new Set();
  host.innerHTML = S.def.virtualBoxes.filter(b => !ON_POWER_BOARD(b.id)).map(b => {
    const ms = S.markers.filter(m => m.space === b.id);
    const ctrs = ms.length ? ms.map(m => ctrImg(m, 30)).join('') : '<span class="text-muted text-xs">empty</span>';
    const nid = WAR_CARD[b.id];
    if (nid && onTable.has(nid) && !cardsAsText()) {
      return `<div class="tm-vbox-wrap"><button class="tm-vbox tm-vbox-card ${S.place === b.id ? 'active' : ''}" data-box="${b.id}"
        title="${ESC(b.name)} (${nid}): on the table">
        <img class="tm-vbox-face" data-tmcard="${nid}" src="${window.tmCardPic(nid)}" alt="${ESC(b.name)}" loading="lazy">
        <span class="tm-vbox-ctrs">${ms.length ? ms.map(m => ctrImg(m, 30)).join('') : ''}</span></button>${fwDeployBtn(b.id)}</div>`;
    }
    const said = nid && onTable.has(nid);        // its card is on the table: read when the mouse is over its name
    return `${said ? '<div class="tm-vbox-wrap">' : ''}<button class="tm-vbox ${S.place === b.id ? 'active' : ''}" data-box="${b.id}"${said ? ` data-tmcard="${nid}"` : ''}>
      <span class="tm-vbox-name">${ESC(b.name)}</span>
      <span class="tm-vbox-ctrs">${ctrs}</span></button>${said ? `${fwDeployBtn(b.id)}</div>` : ''}`;
  }).join('');
  host.querySelectorAll('[data-box]').forEach(b => b.addEventListener('click', (ev) => onPlaceClick(b.dataset.box, ev)));
  host.querySelectorAll('[data-fw-deploy]').forEach(b => b.addEventListener('click', async () => {
    b.disabled = true;
    try { await S.ctx.api.tmForeignWarDeploy(S.game.id, b.dataset.fwDeploy); S.ctx.reload(); }
    catch (e) { b.disabled = false; alert('Not possible: ' + e.message); }
  }));
}
// A Foreign War goes on while an independent unit is left on its card (20.9).
function warOn(box) { return S.markers.some(m => m.space === box && m.kind === 'unit' && /^(independent|tribal)\./.test(m.ctype || '')); }
// 20.9: a war begun before CASTLE asked its power for the units off the map (the French
// player's report of 17 Dec 2026): a button under its card, once, while the power has
// nothing on the card (the server decides: events.fw_deploy_due).
const FW_POWER = { war_burgundy: 'france', war_brittany: 'france', tribal_insurrection: 'portugal' };
function fwDeployBtn(box) {
  const power = FW_POWER[box], me = S.ctx.faction();
  if (!power || S.ctx.readOnly() || !(me === power || me === 'moderator')) return '';
  const gv = S.game.game_variables || {};
  if ((gv.tm_fw_deployed || {})[box] !== undefined) return '';
  const here = S.markers.filter(m => m.space === box && m.kind === 'unit');
  if (!here.some(m => /^(independent|tribal)\./.test(m.ctype || '')) || here.some(m => (m.ctype || '').startsWith(power + '.'))) return '';
  return `<button class="btn-primary btn-sm tm-fw-deploy" data-fw-deploy="${box}" title="20.9: the units (and a leader, if you wish) taken off the map onto this card">
    Send ${PLAYER_LABEL[power]}'s units onto the card${me === 'moderator' ? ' (for the player)' : ''}</button>`;
}

// ── the other boards, in tabs like PIP's ─────────────────────────────────
// Map | Minor Powers | Weddings · Diplomacy | Victory Points. The section nodes
// are MOVED into the tab panels, so the map keeps its pan and zoom.
// One master datum, several views:
//   · game_variables.tm_minors: influence and the resolved flag of each minor,
//     and the control of every minor but the Papacy, whose ally is papacy_ally
//     (the server deals the Papal Bull from it). The graphic Minor Powers board,
//     the Allied pieces on the Diplomatic Status Display and the hex under the
//     Pope's portrait are drawn from them;
//   · game_variables.tm_vp: what sat on the power cards (VP markers, card
//     markers, fortresses still to place, the corsair track, the card boxes);
//   · the VP markers on the Victory Track: the VP from the map plus tm_vp.
const PLAYERS = ['muslim', 'portugal', 'spain', 'france'];
const PLAYER_LABEL = { muslim: 'Muslim', portugal: 'Portugal', spain: 'Spain', france: 'France' };
// 14.1, 15.3: what a retreat's spaces are closed to, and what comes of it when none suits them all
const shutNotes = (p) => Object.entries(p.shut || {}).map(([s, qs]) => `<div class="tmb-note">${ESC(placeName(s))} is closed to the units of ${ESC(qs.map(powerName).join(', '))} (14.1)</div>`).join('');
const NONE_FITS = '<div class="tmb-note">If no space suits all the units that leave, those of the powers it is closed to are eliminated and their leaders captured (14.1).</div>';
const MAIN_POWER = { muslim: 'north_africa', portugal: 'portugal', spain: 'spain', france: 'france' };
const MAIN_HOME_KEYS = { muslim: ['marrakech', 'fez', 'tangier', 'tlemcen', 'algiers'], portugal: ['ceuta', 'coimbra', 'oporto', 'lisbon'],
  france: ['bordeaux', 'orleans', 'lyon', 'marseille'], spain: [] };
const SQ_BOXES = { muslim: 7, spain: 15, france: 8, portugal: 7 };   // square boxes on each card, the last one Autowin
const MINORS = ['papacy', 'navarre', 'venice', 'genoa', 'florence', 'naples'];
// Activate lines in priority order, the Deactivate player, and which Muslim
// power a Muslim win activates (Diplomatic Influence Table).
const MINOR_LINES = {
  papacy: { act: ['spain', 'france', 'portugal'], deact: 'muslim' },
  navarre: { act: ['spain', 'france', 'portugal'], deact: 'muslim' },
  venice: { act: ['france', 'spain', 'muslim'], deact: 'portugal', muslim: 'north_africa' },
  genoa: { act: ['france', 'spain', 'muslim'], deact: 'portugal', muslim: 'nasrid' },
  florence: { act: ['france', 'portugal', 'spain'], deact: 'muslim' },
  naples: { act: ['spain', 'portugal', 'muslim'], deact: 'france', muslim: 'north_africa' },
};
const INFL_START = { papacy: { portugal: 1 }, navarre: { spain: 1 }, venice: { muslim: 1, france: 2 }, genoa: { portugal: 2 },
  florence: { france: 1, muslim: 2 }, naples: { portugal: 1, spain: 3 } };
// Royal Wedding Table: brides, suitors in order, and the death table (a roll
// in the range kills; on Turn 7 they all die without a roll, as the phase ends).
const BRIDES = { isabella: ['afonso', 'manuel'], john: ['margaret'], joanna: ['philip'], maria: ['manuel'], catherine: ['arthur', 'henry'] };
const DEATH = { isabella: { 3: [1, 1], 4: [1, 1], 5: [1, 5], 6: [1, 5] }, afonso: { 3: [1, 1], 4: [1, 5], 5: [1, 5], 6: [1, 5] },
  john: { 4: [1, 1], 5: [1, 4], 6: [1, 5] }, philip: { 4: [1, 1], 5: [1, 1], 6: [1, 4] }, arthur: { 5: [1, 4], 6: [1, 5] } };

let _sel = null, _slot = null;
function turnNow() { return S.game.current_turn || 1; }
function inPlay(sp) { return !(sp.berber && turnNow() < 4); }
function playerOf(power) { return power ? (SPANISH.has(power) ? 'spain' : (S.def.powers[power]?.player || null)) : null; }
function panelOf(id) { return S.def.panels.find(p => p.id === id); }
function slotOf(id) { for (const p of S.def.panels) { const b = p.slots.find(x => x.id === id); if (b) return [p, b]; } return null; }
function pieceDef(t) { return S.def.pieces[t] || {}; }
function pieceName(m) {
  if (m.kind === 'piece') return pieceDef(m.type).name + (m.type === 'allied' ? (m.face === 'back' ? ': at war' : ': allied') : '');
  if (m.kind === 'status') return STATUS_LABEL[m.type] || m.type;
  if (m.kind === 'leader') return leaderOf(m.id)?.name || m.id;
  if (m.kind === 'unit') return clsShort(clsOf(m), m.v);
  return m.kind;
}
function where(id) {
  const ps = slotOf(id); if (ps) return `${ps[0].name}: ${ps[1].name}`;
  return placeName(id);
}
function inkOn(hex) {
  const c = /^#?([0-9a-f]{6})$/i.exec(hex || ''); if (!c) return '#111';
  const n = parseInt(c[1], 16), l = 0.299 * (n >> 16) + 0.587 * ((n >> 8) & 255) + 0.114 * (n & 255);
  return l > 150 ? '#1b140c' : '#fff8ec';
}
function pswatch(p) { return `<span class="pip-swatch" style="background:${S.def.powers[MAIN_POWER[p] || p]?.color || '#888'}"></span>`; }
// ── A move into the enemy, resolved by the server (13.1-14; PR 4a) ─────────
// The server runs the sequence (backend castle/games/tm/engagement.py and
// battle.py) and keeps it in game_variables.tm_engagement; this panel shows
// where it stands and gives whoever must answer the controls for it. Every
// eligible player sees the same card buttons whether or not they hold the
// card, so nothing gives a hand away; the server refuses a card not held.
const ENG_CARD = { 'TM-059': 'Torrential Rains', 'TM-048': 'Ambush', 'TM-054': 'Organized Retreat', 'TM-050': 'Cavalry Pursuit',
  'TM-053': 'Nobles Return Home', 'TM-061': 'Mercenary Militias', 'TM-051': 'Leadership', 'TM-062': 'Witchcraft',
  'TM-042': 'Arquebusiers', 'TM-043': 'Favorable Terrain', 'TM-044': 'Fierce Defense', 'TM-045': 'Heavy Cavalry', 'TM-046': 'Surprise Attack',
  'TM-052': 'Master of Siege Artillery', 'TM-056': 'Sack', 'TM-057': 'Sea Fog', 'TM-047': 'Admiralty', 'TM-049': 'Boarding and Capture', 'TM-001': 'The Alhambra of Granada' };
// Nobles Return Home (53) and Mercenary Militias (61) in a battle's or an assault's window:
// what each card's text allows (the server checks it again, battle.check_resp; 22 Dec 2026)
function militiaStacks() {     // [{space, cls, power, n}] of every stack with militia
  const out = {};
  S.markers.filter(m => m.kind === 'unit' && m.face === 'M').forEach(m => {
    const k = `${m.space}#${clsOf(m)}`;
    out[k] = out[k] || { space: m.space, cls: clsOf(m), power: (cat(m.ctype) || {}).power, n: 0 };
    out[k].n += Number(m.v) || 0;
  });
  return Object.values(out).filter(x => x.cls && x.cls.endsWith('|M'));
}
function respForm(st, cards, who) {
  const stacks = militiaStacks().sort((x, y) => (y.space === st.to) - (x.space === st.to)), b = st.battle || {};      // the place of the fight first
  // the stacks as the server counts them (friendly powers in a space are one), and which militia go
  const nrhOpt = (k) => ((_engMine?.nobles || {})[k] || []).slice().sort((x, y) => (y.space === st.to) - (x.space === st.to))
    .map(x => `<option value="${ESC(x.value)}">${ESC(x.label)}</option>`).join('');
  let h = '';
  if (cards.includes('TM-053')) {
    h += `<details class="tmb-form" data-fold="TM-053"${_tmbOpen['TM-053'] ? ' open' : ''}><summary data-tmcard="TM-053">Nobles Return Home</summary>
      <label><span>Half its militia go home (rounded up)</span> <select id="tm-nrh-1">${nrhOpt('first')}</select></label>
      <label><span>And up to two militia of a second stack</span> <select id="tm-nrh-2"><option value="">(no second stack)</option>${nrhOpt('second')}</select></label>
      <span class="tmb-btns"><button class="btn-primary btn-sm" data-eng="card" data-nid="TM-053">Play Nobles Return Home</button></span></details>`;
  }
  if (cards.includes('TM-061')) {
    const mine = Object.keys(S.def.powers).filter(q => playerOf(q) === who), own = mine.filter(q => !['spain', 'ottoman'].includes(q));      // those two have no militia counters
    const places = [...new Set([st.to, ...S.markers.filter(m => m.kind === 'unit' && mine.includes((cat(m.ctype) || {}).power)).map(m => m.space)])].filter(Boolean);
    const side = b.att && b.att.player === who ? 'att' : (b.def && (b.def.players || []).includes(who) ? 'def' : null);
    const canSwitch = st.step === 'b_resp' && side;
    const foes = canSwitch ? stacks.filter(x => x.space === st.to && (b[side === 'att' ? 'def' : 'att'].powers || []).includes(x.power)) : [];
    let myBattle = canSwitch ? (b[side].powers || []).filter(q => mine.includes(q)) : [];
    if (myBattle.length && myBattle.every(q => q === 'ottoman')) myBattle = ['north_africa'];     // there are no Ottoman militia: they serve North Africa (20.2)
    const sw = canSwitch && foes.length && myBattle.length;
    h += `<details class="tmb-form" data-fold="TM-061"${_tmbOpen['TM-061'] ? ' open' : ''}><summary data-tmcard="TM-061">Mercenary Militias</summary>
      <label class="tmb-radio"><input type="radio" name="tm-mm" value="add" checked${sw ? '' : ' hidden'}> <span>Add 4 militia</span></label>
      <span class="tmb-sub"><select id="tm-mm-pw" aria-label="Power">${own.map(q => `<option value="${q}">${ESC(powerName(q))}</option>`).join('')}</select>
        <select id="tm-mm-sp" aria-label="Space">${places.map(x => `<option value="${ESC(x)}">${ESC(placeName(x))}</option>`).join('')}</select>
        </span><div class="tmb-note">(a space you control, or with your units not under siege)</div>
      ${sw ? `<label class="tmb-radio"><input type="radio" name="tm-mm" value="switch"> <span>Win over up to five enemy militia of this battle</span></label>
      <div class="tmb-picks">${foes.map(x => `<div class="tmb-pick"><div>${ESC(powerName(x.power))} (${x.n} militia)</div>${stepper(Math.min(5, x.n), 0, `data-mmfoe="${ESC(x.cls)}"`)}</div>`).join('')}</div>
      <span class="tmb-sub"><select id="tm-mm-mine" aria-label="To">${myBattle.map(q => `<option value="${q}">${ESC(powerName(q))}</option>`).join('')}</select></span><div data-mmdear></div>` : ''}
      <span class="tmb-btns"><button class="btn-primary btn-sm" data-eng="card" data-nid="TM-061">Play Mercenary Militias</button></span></details>`;
  }
  return h;
}
const mmFoes = (box) => [...box.querySelectorAll('[data-mmfoe]')].map(x => ({ cls: x.dataset.mmfoe, n: parseInt(x.value, 10) || 0 })).filter(x => x.n > 0);
function respData(box, st, nid) {
  const v = (id) => box.querySelector(id)?.value || '';
  if (nid === 'TM-053') return { remove: ['#tm-nrh-1', '#tm-nrh-2'].flatMap(x => JSON.parse(v(x) || '[]')), add: [] };
  if (nid === 'TM-061') {
    if (box.querySelector('input[name="tm-mm"]:checked')?.value === 'switch') {
      const foes = mmFoes(box).map(x => Object.assign({ space: st.to }, x));      // of any of the opponent's powers, up to five in all
      return { option: 'switch', remove: foes, add: [{ space: st.to, power: v('#tm-mm-mine'), n: foes.reduce((n, x) => n + x.n, 0) }] };
    }
    return { option: 'add', remove: [], add: [{ space: v('#tm-mm-sp'), power: v('#tm-mm-pw'), n: 4 }] };
  }
  return {};
}
const ENG_WINDOW_CARD = { rains: ['TM-059'], ambush: ['TM-048'], organized: ['TM-054'], pursuit: ['TM-050'] };
const ENG_STEP = { rains: 'Torrential Rains? (the other players, 13.1 step 4)', intercept: 'Interception (13.2)',
  ambush: 'The interception failed: Ambush? (any player)', avoid: 'Avoid battle (13.3)',
  organized: 'The avoid battle failed: Organized Retreat? (any player)', pursuit: 'They avoided battle: Cavalry Pursuit? (the mover)',
  withdraw_ask: 'Withdraw into the fortification? (13.4, no dice)', after_withdraw: 'They withdrew inside: go back, or move on',
  losses: 'Losses', b_resp: 'Before the battle: Nobles Return Home or Mercenary Militias? (any player, 14 step 1)',
  b_charge_att: 'Attacker: cavalry charge?', b_charge_def: 'Defender: cavalry charge?', b_catt: "Attacker's Combat cards (14 step 4)",
  b_cdef: "Defender's Combat cards (14 step 5)", b_cancel: 'A Combat card was played: cancel it? (Ambush, Witchcraft)',
  b_trade: 'Holy War: the trade of a unit? (the Muslim player)', a_trade: 'Holy War: the trade of a unit? (the Muslim player)',
  b_after: 'Leadership? (either side, after the roll)', b_losses: 'Casualties (14 step 8)', b_pursuit: 'Cavalry Pursuit? (the winner)',
  b_relief_ask: 'Relief force (15.2): which units inside join the battle?', m_refuge: 'Maximilian attacks (20.7): France takes refuge inside or fights in the field', b_retreat_ask: 'Retreat (14.1)', b_break_ask: 'The siege is broken: the attacker leaves (15.3)',
  a_formation: 'Assault by a Response card: the besieger chooses the formation (5.1, 15.1)',
  a_rains: 'Assault: Torrential Rains? (the other players; it prohibits the assault)', a_resp: 'Assault: Nobles Return Home or Mercenary Militias? (any player)',
  a_catt: "Assault: the attacker's Combat cards", a_cdef: "Assault: the defender's Combat cards", a_cancel: 'A Combat card was played: cancel it? (Ambush, Witchcraft)',
  a_alhambra: 'Assault: The Alhambra of Granada? (the Nasrid defender, after the roll)', a_after: 'Assault: Leadership or Master of Siege Artillery? (after the roll)', a_losses: 'Assault: casualties (15.1 step 8)', a_control: 'The space is taken: whose control marker? (the attacker, 12.2)', a_sack: 'The space is taken: Sack? (the attacker)',
  n_gather: 'Naval move: the other ships of the same Naval Move (16.1 step 2)', n_place: 'Naval combats in several places: where to fight first (16.1 step 9)',
  n_rains: 'Naval move: Torrential Rains? (the other players)', n_intercept: 'Naval interception (16.1 step 4)',
  n_fog_i: 'The naval interception succeeded: Sea Fog? (any player)', n_avoid: 'Naval avoid battle (16.1 step 6)',
  n_fog_a: 'The naval avoid battle failed: Sea Fog? (any player)', n_order: 'Several enemies: whom to fight first (16.1 step 9)',
  n_catt: "Naval combat: the attacker's Combat cards", n_cdef: "Naval combat: the defender's Combat cards",
  n_board: 'Before the naval combats: Boarding and Capture?',
  n_cancel: 'A Combat card was played: Witchcraft?', n_adm_before: 'Naval combat: Admiralty for the Nasrid? (before the roll)',
  n_after: 'Naval combat: Admiralty? (after the roll, 5 dice for either side)', n_losses: 'Naval casualties (16.2 step 8)',
  n_retreat: 'Naval retreat (16.2 step 9)',
  p_losses: 'Piracy: the pirate chooses the squadrons lost (16.4 step 3)',
  p_rains: 'Piracy: Torrential Rains? (the other players; it prohibits it)', p_awards: 'Piracy: the target chooses the awards (16.4 step 5)',
  x_rains: 'Nao piracy: Torrential Rains? (the other players; it prohibits it)', x_awards: 'Nao piracy: the target chooses the awards (16.5 step 5)',
  x_keep: 'A Nao over its capacity: which resources it keeps (5.2, 16.5 step 6)', x_home: 'Nao piracy: does the Nao return home now? (16.5 step 7)' };
// what the battle asks now, in words, for the top bar and its pop-up: where and which decision
export function tmBattleAsk() {
  const st = S && engState(); if (!st || !ENG_STEP[st.step]) return '';
  return `${st.to ? `${placeName(st.to)}: ` : ''}${ENG_STEP[st.step]}`;
}
function engState() { const st = (S.game.game_variables || {}).tm_engagement; return st && st.step !== 'done' ? st : null; }
// The numbers chosen in a picker survive the page redrawing itself (another
// player's move, the 30-second poll): kept here by picker, class and size until
// the question changes (pickDraftScope). On a phone, − and + buttons, as number
// boxes there show no arrows (2 December 2026, a player could not set his losses).
const PICK_DRAFT = {};
let PICK_SCOPE = null;
function pickDraftScope(sig) { if (sig !== PICK_SCOPE) { PICK_SCOPE = sig; Object.keys(PICK_DRAFT).forEach(k => delete PICK_DRAFT[k]); } }
// "2 militia (Castile)", not "2M Castile": the kind of unit in words, its power aside
function unitWords(cls, n) {
  const { unit, face } = clsParts(cls), one = n === 1;
  if (face === 'M') return n === 1 ? '1 militia' : `${n} militia`;      // the same word in English, not in Spanish
  if (face === 'C') return one ? '1 corsair' : `${n} corsairs`;
  if (unit === 'ns') return one ? '1 squadron' : `${n} squadrons`;
  if (unit === 'cav') return `${n} cavalry`;
  if (unit === 'art') return `${n} siege artillery`;
  if (unit === 'order') return one ? '1 Military Order' : `${n} Military Orders`;
  return one ? '1 regular' : `${n} regulars`;
}
function unitName(cls, n) {
  const { power, ct } = clsParts(cls);
  return `${unitCtrs(cls, n)}<span class="tmb-un">${unitWords(cls, n)}</span> <span class="tmb-pw">(${ESC(powerName(power))}${ESC(lentNote(ct))})</span>`;
}
const stepper = (max, v, attrs) => `<span class="tm-stepper"><button type="button" class="tm-step" data-step="-1" aria-label="one less">−</button><input type="number" inputmode="numeric" min="0" max="${max}" value="${v}" ${attrs}><button type="button" class="tm-step" data-step="1" aria-label="one more">+</button></span>`;
function picksEditor(avail, name, full = true) {
  // blocks, not spans: the page's translator (i18n.js) reads a run of inline elements as one text, and a long one stops the page
  return `<div class="tmb-picks">${(avail || []).map((p, i) => {
    if (!p.cls) {
      const k = name === 'englead' ? `${name}|${p.item.id}` : '';
      const br = p.item.kind === 'leader' ? leaderOf(p.item.id)?.battle : null;
      return `<label class="tmb-pick"><input type="checkbox" ${(k && k in PICK_DRAFT ? PICK_DRAFT[k] : full) ? 'checked' : ''} data-${name}="${i}"${k ? ` data-draft="${ESC(k)}"` : ''}> <span class="tmb-un">${ESC(itemName(p.item))}</span>${br != null ? ` <span class="tmb-br" title="Battle Rating">★${br}</span>` : ''}</label>`;
    }
    const key = ['eng', 'engin', 'pl'].includes(name) ? `${name}|${p.cls}|${p.n}` : '';   // the panels that redraw themselves
    const v = key && key in PICK_DRAFT ? PICK_DRAFT[key] : (full ? p.n : (p.least || 0));
    return `<div class="tmb-pick"><div>${unitName(p.cls, p.n)}</div>${stepper(p.n, v, `data-${name}="${i}"${key ? ` data-draft="${ESC(key)}"` : ''}`)}</div>`;
  }).join('')}</div>`;
}
// the − and + of a number field. Only these buttons: "tm-step" is also the class of the
// panels' boxes (the Spring deployments, the turn's steps), and catching any click in
// them cancelled every tick of a checkbox there (a player could not leave the Lion of the
// Seas behind in a Spring deployment, 18 Dec 2026)
document.addEventListener('click', (e) => {
  const b = e.target.closest && e.target.closest('button.tm-step[data-step]');
  if (!b) return;
  e.preventDefault();
  const inp = b.parentElement.querySelector('input[type="number"]');
  if (!inp) return;
  const lo = +inp.min || 0, hi = inp.max === '' ? Infinity : +inp.max;
  inp.value = Math.max(lo, Math.min(hi, (parseInt(inp.value, 10) || 0) + (+b.dataset.step)));
  inp.dispatchEvent(new Event('input', { bubbles: true }));
});
document.addEventListener('input', (e) => {
  const t = e.target;
  if (t && t.dataset && t.dataset.draft) PICK_DRAFT[t.dataset.draft] = t.type === 'checkbox' ? t.checked : t.value;
});
function readPicks(box, avail, name) {
  const out = [];
  (avail || []).forEach((p, i) => {
    const el = box.querySelector(`[data-${name}="${i}"]`); if (!el) return;
    if (p.cls) { const n = Math.max(0, Math.min(p.n, parseInt(el.value, 10) || 0)); if (n) out.push({ cls: p.cls, n }); }
    else if (el.checked) out.push({ item: p.item });
  });
  return out;
}
const fitPicks = (box, avail, name) => (fit) => avail.forEach((p, i) => {
  const el = p.cls && box.querySelector(`[data-${name}="${i}"]`); if (el) el.value = Math.min(+el.value || 0, fit[p.cls] || 0);
});
let _engMine = null;   // whether I am asked in the card window now open (private answer)
// Response cards management (was "My card windows"): when the windows stop for me (private; backend games/tm/windows.py).
// Each group has a mode and, if wanted, finer conditions: a list of rules, any of
// which is enough; each rule asks all its parts at once (who moves, into which
// spaces, into a space of mine or my ally's, a formation of more than N units).
const WIN_LBL = { never: 'never', held: 'only when I hold a card that fits', ask: 'always (bluff: a pause says nothing about my hand)' };
function winRuleText(r) {
  const parts = [];
  if ((r.movers || []).length) parts.push(`${r.movers.map(p => PLAYER_LABEL[p] || p).join(' or ')} moves`);
  if ((r.to || []).length) parts.push(`into ${r.to.map(placeName).join(' or ')}`);
  if (r.mine) parts.push('into a space of mine or my ally\'s');
  if (r.min_units) parts.push(`more than ${r.min_units} units`);
  if (r.fight) parts.push('just before a naval combat');
  return parts.join(', ') || 'any move';
}
async function openWindowConfig(focus) {
  const me = S.ctx.faction();
  let cfg;
  try { cfg = await S.ctx.api.tmWindowConfig(S.game.id, me); } catch (e) { alert('Not available: ' + e.message); return; }
  const modes = Object.assign({}, cfg.settings), rules = JSON.parse(JSON.stringify(cfg.conditions || {}));
  const open = new Set(focus ? [focus] : []);
  const places = [...S.def.spaces.map(s => ({ id: s.id, name: s.name })), ...S.def.seas.map(z => ({ id: z.id, name: z.name }))]
    .sort((x, y) => x.name.localeCompare(y.name));
  const byName = Object.fromEntries(places.map(p => [p.name.toLowerCase(), p.id]));
  // the parts of a condition that mean something for a group (cond_parts; none listed: all four)
  const parts = (g) => (cfg.cond_parts || {})[g] || ['movers', 'to', 'mine', 'min_units'];
  const gateG = new Set(cfg.gate_groups || []);
  const ruleHtml = (g, r, i) => `<div class="tm-win-rule" style="border:1px solid var(--border,#ccc);border-radius:4px;padding:.35rem .5rem;margin:.3rem 0">
      <div class="tm-row"><strong style="flex:1">Condition ${i + 1}</strong><button class="btn-ghost btn-sm" data-rdel="${g}:${i}" title="Remove this condition">✕</button></div>
      ${parts(g).includes('fight') ? `<div><label><input type="checkbox" data-rfight="${g}:${i}" ${r.fight ? 'checked' : ''}> just before a naval combat (and at no other moment)</label></div>` : ''}
      <div>${gateG.has(g) ? 'Whose impulse begins' : 'Who moves'}: ${cfg.players.map(p => `<label style="margin-right:.5rem"><input type="checkbox" data-rmov="${g}:${i}:${p}" ${(r.movers || []).includes(p) ? 'checked' : ''}> ${ESC(PLAYER_LABEL[p] || p)}</label>`).join('')}<span class="text-muted">(none ticked: anyone)</span></div>
      ${parts(g).includes('to') ? `<div>Into: ${(r.to || []).map((sid, k) => `<span class="tm-chip" style="display:inline-block;border:1px solid var(--border,#ccc);border-radius:9px;padding:0 .4rem;margin:.1rem">${ESC(placeName(sid))} <a href="#" data-rto-del="${g}:${i}:${k}" title="Remove">✕</a></span>`).join('')}
        <input list="tm-win-places" data-rto-in="${g}:${i}" placeholder="a space or Sea Zone" style="width:12rem"> <button class="btn-ghost btn-sm" data-rto-add="${g}:${i}">Add</button> <span class="text-muted">(none: anywhere)</span></div>
      <div><label><input type="checkbox" data-rmine="${g}:${i}" ${r.mine ? 'checked' : ''}> into a space of mine or my ally's (controlled by us, or with our units in it)</label></div>
      <div>A formation of more than <input type="number" min="0" max="99" data-rmin="${g}:${i}" value="${r.min_units || ''}" style="width:4rem"> units <span class="text-muted">(empty: any size)</span></div>` : ''}
    </div>`;
  const groupHtml = (g, label) => {
    const rs = rules[g] || [], on = open.has(g);
    return `<div class="tm-win-group" data-group="${g}" style="border-bottom:1px solid var(--border,#ddd);padding:.25rem 0">
      <div class="tm-row text-xs"><span style="flex:1">${ESC(label)}${rs.length ? `<br><span class="text-muted">only when: ${rs.map(winRuleText).map(ESC).join(' · or · ')}</span>` : ''}</span>
        <select data-g="${g}">${cfg.modes.map(m => `<option value="${m}" ${modes[g] === m ? 'selected' : ''}>${ESC(WIN_LBL[m] || m)}</option>`).join('')}</select>
        ${parts(g).length ? `<button class="btn-ghost btn-sm" data-gopen="${g}" title="${gateG.has(g) ? 'Ask only before the impulses of some players' : 'Ask only in some moves: who moves, where, how big'}">Conditions${rs.length ? ` (${rs.length})` : ''} ${on ? '▴' : '▾'}</button>` : ''}</div>
      ${on ? `<div class="text-xs" style="margin:.2rem 0 .3rem 1rem">
        ${modes[g] === 'never' ? '<div class="text-muted">This group is set to never: its conditions count only once you choose another mode.</div>' : ''}
        ${rs.length ? '<div class="text-muted">Any one condition is enough; the parts of a condition must all hold.</div>' : '<div class="text-muted">No conditions: the mode applies to every move.</div>'}
        ${rs.map((r, i) => ruleHtml(g, r, i)).join('')}
        <button class="btn-ghost btn-sm" data-radd="${g}">+ Add a condition</button></div>` : ''}
    </div>`;
  };
  const alertsHtml = () => {
    const all = winAlertsByCard(cfg.alerts), muted = winMuted();
    const live = all.filter(a => !muted.includes(a.card)), quiet = all.filter(a => muted.includes(a.card));
    return (live.length ? `<div class="tm-win-warn text-xs" style="background:#fff3cd;color:#5c4400;border:1px solid #e0c36a;border-radius:4px;padding:.4rem .5rem;margin-bottom:.5rem">
      ⚠ You hold ${live.map(a => `<strong>${ESC(a.name)}</strong> (${a.labels.map(ESC).join('; ')})`).join(', ')}, set to never: the game will not stop for you. Choose another mode below.</div>` : '')
      + (quiet.length ? `<div class="text-xs text-muted" style="margin-bottom:.5rem">🔕 Set to never, and you asked not to be warned: ${quiet.map(a => `<strong>${ESC(a.name)}</strong> <button class="btn-ghost btn-sm" data-win-unmute="${ESC(a.card)}">Warn me again</button>`).join(' · ')}</div>` : '');
  };
  const [box, close] = modal(`<div class="section-title" style="margin-bottom:.4rem">Response cards management (${ESC(PLAYER_LABEL[me])})</div>
    <div class="text-muted text-xs" style="margin-bottom:.5rem;max-width:52rem">When a move, a battle, an assault or the moment before an impulse reaches a card window, it waits only for the players who want to be asked. <strong>Only when I hold a card that fits</strong> asks you only when one of your cards could be played right then. Everything starts at never (The Power of the Crown: only when held). Nobody else sees these settings, nor who a window waits for.</div>
    ${Object.keys(cfg.always || {}).length ? `<div class="text-xs" style="margin-bottom:.5rem;max-width:52rem">⚔ The Combat cards are not response cards: they have their own setting, under <strong>Combat cards management</strong>.</div>` : ''}
    <div id="tm-win-alerts">${alertsHtml()}</div>
    <datalist id="tm-win-places">${places.map(p => `<option value="${ESC(p.name)}"></option>`).join('')}</datalist>
    <div id="tm-win-groups" style="max-width:52rem"></div>
    <div style="margin-top:.6rem;text-align:right"><span class="text-xs" id="tm-win-err" style="color:#b00;margin-right:.5rem"></span><button class="btn-ghost btn-sm" data-cancel>Cancel</button> <button class="btn-primary btn-sm" id="tm-win-save">Save</button></div>`);
  const list = box.querySelector('#tm-win-groups');
  const draw = () => {
    // only the groups with a card already in play (Holy Inquisition from Turn 2, Witchcraft and Mercenary Militias from Turn 3)
    const ft = cfg.group_from_turn || {}, now = cfg.turn || 1;
    const later = Object.entries(cfg.groups).filter(([g]) => (ft[g] || 1) > now);
    const hand = (cfg.from_hand || []).filter(c => c.now);
    const lbl = (g, l) => (cfg.group_labels || {})[g] || l;
    list.innerHTML = Object.entries(cfg.groups).filter(([g]) => (ft[g] || 1) <= now).map(([g, label]) => groupHtml(g, lbl(g, label))).join('')
      + (later.length ? `<div class="text-muted text-xs" style="margin-top:.3rem">Later in the game: ${later.map(([g, l]) => `${ESC(l)} (from Turn ${ft[g]})`).join('; ')}.</div>` : '')
      + (hand.length ? `<div class="section-title" style="margin:.7rem 0 .2rem;font-size:.85rem">With a setting of its own</div>
        ${hand.map(c => `<div class="tm-row text-xs" style="padding:.15rem 0"><span style="flex:1"><strong>${ESC(c.name)}</strong>: ${ESC(c.when)}</span>
          ${c.own_setting && S.ctx.witchcraftConfig ? `<button class="btn-ghost btn-sm" data-own="${ESC(c.nid)}">Set up ${ESC(c.name)}…</button>` : ''}</div>`).join('')}` : '');
    if (focus) { list.querySelector(`[data-group="${focus}"]`)?.scrollIntoView({ block: 'center' }); focus = null; }
  };
  const at = (k) => { const [g, i, x] = k.split(':'); return [g, +i, x]; };
  list.addEventListener('change', (e) => {
    const t = e.target;
    if (t.dataset.g) { modes[t.dataset.g] = t.value; draw(); return; }
    if (t.dataset.rmov) { const [g, i, p] = at(t.dataset.rmov); const r = rules[g][i]; const s = new Set(r.movers || []); t.checked ? s.add(p) : s.delete(p); r.movers = [...s]; draw(); return; }
    if (t.dataset.rmine) { const [g, i] = at(t.dataset.rmine); rules[g][i].mine = t.checked; draw(); return; }
    if (t.dataset.rfight) { const [g, i] = at(t.dataset.rfight); rules[g][i].fight = t.checked; draw(); return; }
    if (t.dataset.rmin) { const [g, i] = at(t.dataset.rmin); rules[g][i].min_units = Math.max(0, parseInt(t.value, 10) || 0); draw(); }
  });
  const addPlace = (k) => {
    const [g, i] = at(k), inp = list.querySelector(`[data-rto-in="${k}"]`), v = (inp?.value || '').trim();
    const sid = byName[v.toLowerCase()] || places.find(p => p.id === v)?.id;
    if (!sid) { box.querySelector('#tm-win-err').textContent = v ? `No space called "${v}"` : ''; return; }
    box.querySelector('#tm-win-err').textContent = '';
    const r = rules[g][i]; r.to = [...new Set([...(r.to || []), sid])]; draw();
  };
  list.addEventListener('keydown', (e) => { if (e.key === 'Enter' && e.target.dataset.rtoIn) { e.preventDefault(); addPlace(e.target.dataset.rtoIn); } });
  list.addEventListener('click', (e) => {
    const t = e.target.closest('button, a'); if (!t) return;
    if (t.dataset.gopen) { const g = t.dataset.gopen; open.has(g) ? open.delete(g) : open.add(g); draw(); }
    else if (t.dataset.radd) { const g = t.dataset.radd; (rules[g] = rules[g] || []).push({}); draw(); }
    else if (t.dataset.rdel) { const [g, i] = at(t.dataset.rdel); rules[g].splice(i, 1); draw(); }
    else if (t.dataset.own) S.ctx.witchcraftConfig();
    else if (t.dataset.rtoAdd) addPlace(t.dataset.rtoAdd);
    else if (t.dataset.rtoDel) { e.preventDefault(); const [g, i, k] = at(t.dataset.rtoDel); rules[g][i].to.splice(+k, 1); draw(); }
  });
  draw();
  box.querySelector('#tm-win-alerts').addEventListener('click', (e) => {
    const b = e.target.closest('[data-win-unmute]'); if (!b) return;
    setWinMuted(b.dataset.winUnmute, false); box.querySelector('#tm-win-alerts').innerHTML = alertsHtml(); renderWinAlert();
  });
  box.querySelector('#tm-win-save').addEventListener('click', async () => {
    try {
      const out = await S.ctx.api.tmWindowConfigSet(S.game.id, me, modes, rules);
      _winAlert = Object.assign({}, _winAlert, { alerts: out.alerts || [] }); renderWinAlert(); close();
    } catch (e) { box.querySelector('#tm-win-err').textContent = onlyLost('Not saved: ' + e.message); }
  });
}
// Combat cards management (the moderator's request of 17 Dec 2026): when the Combat card
// step of a battle stops for me (private; backend windows.combat_entry). Like the response
// cards: a mode, and conditions, any one of which is enough; a condition may also ask
// the side I fight on and one of the Combat cards I hold.
const COMBAT_LBL = { ask: 'in every battle of mine (bluff: a pause says nothing about my hand)', held: 'only when I hold a Combat card I could play there', never: 'never' };
function combatRuleText(r, names) {
  const parts = [];
  if (r.side) parts.push(r.side === 'att' ? 'I attack' : 'I defend');
  if ((r.cards || []).length) parts.push(`I hold ${r.cards.map(c => names[c] || c).join(' or ')}`);
  if ((r.movers || []).length) parts.push(`${r.movers.map(p => PLAYER_LABEL[p] || p).join(' or ')} attacks`);
  if ((r.to || []).length) parts.push(`in ${r.to.map(placeName).join(' or ')}`);
  if (r.mine) parts.push('in a space of mine or my ally\'s');
  if (r.min_units) parts.push(`more than ${r.min_units} attacking units`);
  return parts.join(', ') || 'any battle';
}
async function openCombatConfig() {
  const me = S.ctx.faction();
  let cfg;
  try { cfg = await S.ctx.api.tmWindowConfig(S.game.id, me); } catch (e) { alert('Not available: ' + e.message); return; }
  const cb = cfg.combat || { mode: 'ask', when: [], cards: [], held: [] };
  let mode = cb.mode || 'ask';
  const rules = JSON.parse(JSON.stringify(cb.when || []));
  const names = Object.fromEntries((cb.cards || []).map(c => [c.nid, c.name]));
  const places = [...S.def.spaces.map(s => ({ id: s.id, name: s.name })), ...S.def.seas.map(z => ({ id: z.id, name: z.name }))]
    .sort((x, y) => x.name.localeCompare(y.name));
  const byName = Object.fromEntries(places.map(p => [p.name.toLowerCase(), p.id]));
  const ruleHtml = (r, i) => `<div class="tm-win-rule" style="border:1px solid var(--border,#ccc);border-radius:4px;padding:.35rem .5rem;margin:.3rem 0">
      <div class="tm-row"><strong style="flex:1">Condition ${i + 1}</strong><button class="btn-ghost btn-sm" data-rdel="${i}" title="Remove this condition">✕</button></div>
      <div>I fight as: <label style="margin-right:.5rem"><input type="radio" name="tm-cc-side-${i}" data-rside="${i}" value="" ${!r.side ? 'checked' : ''}> either</label>
        <label style="margin-right:.5rem"><input type="radio" name="tm-cc-side-${i}" data-rside="${i}" value="att" ${r.side === 'att' ? 'checked' : ''}> attacker</label>
        <label><input type="radio" name="tm-cc-side-${i}" data-rside="${i}" value="def" ${r.side === 'def' ? 'checked' : ''}> defender</label></div>
      <div>I hold one of: ${(cb.cards || []).map(c => `<label style="margin-right:.5rem"><input type="checkbox" data-rcard="${i}:${ESC(c.nid)}" ${(r.cards || []).includes(c.nid) ? 'checked' : ''}> ${ESC(c.name)}</label>`).join('')}<span class="text-muted">(none ticked: whatever I hold)</span></div>
      <div>The attacker is: ${cfg.players.map(p => `<label style="margin-right:.5rem"><input type="checkbox" data-rmov="${i}:${p}" ${(r.movers || []).includes(p) ? 'checked' : ''}> ${ESC(PLAYER_LABEL[p] || p)}</label>`).join('')}<span class="text-muted">(none ticked: anyone)</span></div>
      <div>In: ${(r.to || []).map((sid, k) => `<span class="tm-chip" style="display:inline-block;border:1px solid var(--border,#ccc);border-radius:9px;padding:0 .4rem;margin:.1rem">${ESC(placeName(sid))} <a href="#" data-rto-del="${i}:${k}" title="Remove">✕</a></span>`).join('')}
        <input list="tm-cc-places" data-rto-in="${i}" placeholder="a space or Sea Zone" style="width:12rem"> <button class="btn-ghost btn-sm" data-rto-add="${i}">Add</button> <span class="text-muted">(none: anywhere)</span></div>
      <div><label><input type="checkbox" data-rmine="${i}" ${r.mine ? 'checked' : ''}> in a space of mine or my ally's (controlled by us, or with our units in it)</label></div>
      <div>The attacking formation has more than <input type="number" min="0" max="99" data-rmin="${i}" value="${r.min_units || ''}" style="width:4rem"> units <span class="text-muted">(empty: any size)</span></div>
    </div>`;
  const [box, close] = modal(`<div class="section-title" style="margin-bottom:.4rem">Combat cards management (${ESC(PLAYER_LABEL[me])})</div>
    <div class="text-muted text-xs" style="margin-bottom:.5rem;max-width:52rem">Every battle, assault and naval combat has a step where each side may play Combat cards. By default CASTLE stops there for you in every battle of yours. Here you choose when it should stop for you, so the table does not wait on every battle. Nobody else sees this setting. With an empty hand, or only your Home Card, it never stops for you.</div>
    <datalist id="tm-cc-places">${places.map(p => `<option value="${ESC(p.name)}"></option>`).join('')}</datalist>
    <div id="tm-cc-body" style="max-width:52rem" class="text-xs"></div>
    <div style="margin-top:.6rem;text-align:right"><span class="text-xs" id="tm-cc-err" style="color:#b00;margin-right:.5rem"></span><button class="btn-ghost btn-sm" data-cancel>Cancel</button> <button class="btn-primary btn-sm" id="tm-cc-save">Save</button></div>`);
  const body = box.querySelector('#tm-cc-body');
  const draw = () => {
    const held = (cb.held || []).map(c => names[c] || c);
    body.innerHTML = `<div class="tm-row"><span style="flex:1">Stop for my Combat cards:</span>
        <select data-mode>${(cfg.modes || ['held', 'ask', 'never']).map(m => `<option value="${m}" ${mode === m ? 'selected' : ''}>${ESC(COMBAT_LBL[m] || m)}</option>`).join('')}</select></div>
      <div class="text-muted" style="margin:.2rem 0">${held.length ? `You hold now: ${held.map(ESC).join(', ')}.` : 'You hold no Combat card now.'}</div>
      ${mode === 'never' ? '<div class="text-muted">Set to never: CASTLE never waits for you; you may still play a Combat card while the step waits for your opponent. The conditions count only once you choose another mode.</div>' : ''}
      ${rules.length ? `<div style="margin:.2rem 0"><strong>Only when</strong> ${rules.map(r => ESC(combatRuleText(r, names))).join(' · or · ')}</div><div class="text-muted">Any one condition is enough; the parts of a condition must all hold.</div>`
        : '<div class="text-muted">No conditions: the mode applies to every battle of yours.</div>'}
      ${rules.map(ruleHtml).join('')}
      <button class="btn-ghost btn-sm" data-radd>+ Add a condition</button>`;
  };
  body.addEventListener('change', (e) => {
    const t = e.target;
    if (t.dataset.mode !== undefined) { mode = t.value; draw(); return; }
    if (t.dataset.rside !== undefined) { const r = rules[+t.dataset.rside]; if (t.value) r.side = t.value; else delete r.side; draw(); return; }
    if (t.dataset.rcard) { const [i, c] = t.dataset.rcard.split(':'); const r = rules[+i]; const st = new Set(r.cards || []); t.checked ? st.add(c) : st.delete(c); r.cards = [...st]; draw(); return; }
    if (t.dataset.rmov) { const [i, p] = t.dataset.rmov.split(':'); const r = rules[+i]; const st = new Set(r.movers || []); t.checked ? st.add(p) : st.delete(p); r.movers = [...st]; draw(); return; }
    if (t.dataset.rmine) { rules[+t.dataset.rmine].mine = t.checked; draw(); return; }
    if (t.dataset.rmin) { rules[+t.dataset.rmin].min_units = Math.max(0, parseInt(t.value, 10) || 0); draw(); }
  });
  const addPlace = (i) => {
    const inp = body.querySelector(`[data-rto-in="${i}"]`), v = (inp?.value || '').trim();
    const sid = byName[v.toLowerCase()] || places.find(p => p.id === v)?.id;
    if (!sid) { box.querySelector('#tm-cc-err').textContent = v ? `No space called "${v}"` : ''; return; }
    box.querySelector('#tm-cc-err').textContent = '';
    const r = rules[+i]; r.to = [...new Set([...(r.to || []), sid])]; draw();
  };
  body.addEventListener('keydown', (e) => { if (e.key === 'Enter' && e.target.dataset.rtoIn !== undefined) { e.preventDefault(); addPlace(e.target.dataset.rtoIn); } });
  body.addEventListener('click', (e) => {
    const t = e.target.closest('button, a'); if (!t) return;
    if (t.dataset.radd !== undefined) { rules.push({}); draw(); }
    else if (t.dataset.rdel !== undefined) { rules.splice(+t.dataset.rdel, 1); draw(); }
    else if (t.dataset.rtoAdd !== undefined) addPlace(t.dataset.rtoAdd);
    else if (t.dataset.rtoDel) { e.preventDefault(); const [i, k] = t.dataset.rtoDel.split(':'); rules[+i].to.splice(+k, 1); draw(); }
  });
  draw();
  box.querySelector('#tm-cc-save').addEventListener('click', async () => {
    try {
      await S.ctx.api.tmWindowConfigSet(S.game.id, me, {}, null, { mode, when: rules });
      close();
    } catch (e) { box.querySelector('#tm-cc-err').textContent = onlyLost('Not saved: ' + e.message); }
  });
}
// 16.1: a Naval Move action under way in my impulse (the last thing it spent CP on): every ship
// and Nao of that navy moves one space on the map, all as part of it, at no further CP. A ship
// that already moved needs the next Naval Move, which a free one of an event pays by itself
// (impulses.spend). The menu said only "free (1 left)" and read as one move left (22 Dec 2026).
function navalUnderWay() {
  const st = (S.game.game_variables || {}).tm_impulse, me = S.ctx.faction();
  const last = st && (st.log || []).filter(liveImpulse).slice(-1)[0];
  const sp = last && last.player === me && !last.done ? (last.spent || []).slice(-1)[0] : null;
  if (!sp || sp.action !== 'naval_move') return '';
  if (sp.closed) return `<div class="text-xs" style="margin:.2rem 0">⚓ This Naval Move has been resolved: only your Naos may still move as part of it. Moving ships again is another Naval Move (16.1).</div>`;
  const n = sp.moves || 0;
  return `<div class="text-xs" style="margin:.2rem 0">⚓ <strong>Naval Move under way</strong>${n ? ` (${n} stack${n === 1 ? '' : 's'} moved so far)` : ''}: move each of your ships and Naos one space on the map now; all of them are this one Naval Move, at no further CP (16.1). A ship that has already moved starts the next Naval Move.</div>`;
}
// Battle orders (the owner's request of 22 Dec 2026; backend games/tm/orders.py): decisions
// given ahead, in private. When the battle comes to one, the server answers for me through
// the same checks as the button; the journal shows the decision like any other.
async function openBattleOrders() {
  const me = S.ctx.faction();
  let cfg;
  try { cfg = await S.ctx.api.tmBattleOrders(S.game.id, me); } catch (e) { alert('Not available: ' + e.message); return; }
  const SCOPE = { next: 'next time only', always: 'until I change it' };
  const row = (k) => {
    const o = (cfg.orders || {})[k] || {};
    return `<div class="tm-row" style="gap:.5rem;flex-wrap:wrap"><span style="flex:1;min-width:14rem">${ESC(cfg.labels[k])}</span>
      <select data-ov="${k}"><option value="">ask me</option>${cfg.choices[k].map(v => `<option value="${v}" ${o.v === v ? 'selected' : ''}>${ESC(cfg.choice_labels[v] || v)}</option>`).join('')}</select>
      <select data-os="${k}">${cfg.scopes.map(sc => `<option value="${sc}" ${(o.scope || 'next') === sc ? 'selected' : ''}>${ESC(SCOPE[sc] || sc)}</option>`).join('')}</select></div>`;
  };
  const c = (cfg.orders || {}).combat || {};
  const cur = c.skip ? 'skip' : (c.card || '');
  const lost = c.card && !(cfg.combat_held || []).some(x => x.nid === c.card);
  const [box, close] = modal(`<div class="section-title" style="margin-bottom:.4rem">Battle orders ⚡ (${ESC(PLAYER_LABEL[me])})</div>
    <div class="text-muted text-xs" style="margin-bottom:.5rem;max-width:46rem">Decide now, so the battle does not wait for your visit. When a battle reaches one of these questions, CASTLE answers for you, with the same checks as your button, and the journal shows your decision like any other. Nobody else sees these orders. “Ask me” leaves the question to you, as usual.</div>
    <div class="text-xs" style="max-width:46rem">
      ${Object.keys(cfg.choices).map(row).join('')}
      <div class="tm-row" style="gap:.5rem;flex-wrap:wrap"><span style="flex:1;min-width:14rem">${ESC(cfg.labels.combat)}</span>
        <select data-oc><option value="">as my Combat cards management says</option>
          <option value="skip" ${cur === 'skip' ? 'selected' : ''}>do not stop for my Combat cards</option>
          ${(cfg.combat_held || []).map(x => `<option value="${ESC(x.nid)}" ${cur === x.nid ? 'selected' : ''}>play ${ESC(x.name)}</option>`).join('')}
        </select></div>
      <div class="text-muted">${(cfg.combat_held || []).length ? 'A card ordered is played in your next battle where it may be played (Fierce Defense waits for a battle where you defend); after it, CASTLE does not stop for another Combat card of yours in that step. Your opponents may still cancel it.' : 'You hold no Combat card now.'}${lost ? ' The card you had ordered is no longer in your hand.' : ''}</div>
    </div>
    <div style="margin-top:.6rem;text-align:right"><span class="text-xs" id="tm-ord-err" style="color:#b00;margin-right:.5rem"></span><button class="btn-ghost btn-sm" data-cancel>Cancel</button> <button class="btn-primary btn-sm" id="tm-ord-save">Save</button></div>`);
  box.querySelector('#tm-ord-save').addEventListener('click', async () => {
    const orders = {};
    box.querySelectorAll('[data-ov]').forEach(sel => {
      if (sel.value) orders[sel.dataset.ov] = { v: sel.value, scope: box.querySelector(`[data-os="${sel.dataset.ov}"]`).value };
    });
    const oc = box.querySelector('[data-oc]').value;
    if (oc === 'skip') orders.combat = { skip: true }; else if (oc) orders.combat = { card: oc };
    try {
      await S.ctx.api.tmBattleOrdersSet(S.game.id, me, orders);
      close();
      toast('Battle orders saved.');
    } catch (e) { box.querySelector('#tm-ord-err').textContent = onlyLost('Not saved: ' + e.message); }
  });
}
// A response card in my hand whose window is set to never: the game would not stop
// for me. A line above the map says so while it lasts, and a pop-up asks once per
// card and group whether to change it (backend windows.alerts).
let _winAlert = { key: null, alerts: [] };
// A card the player chose to keep at never without being warned again: per game and
// power, in this browser only (the table, 14 Dec 2026). Response cards management
// lists them and can bring the warning back.
const winMuteKey = () => `tm-win-mute:${S.game.id}:${S.ctx.faction()}`;
function winMuted() {
  try { const v = JSON.parse(localStorage.getItem(winMuteKey()) || '[]'); return Array.isArray(v) ? v : []; } catch (_) { return []; }
}
function setWinMuted(card, on) {
  const s = new Set(winMuted()); if (on) s.add(card); else s.delete(card);
  try { localStorage.setItem(winMuteKey(), JSON.stringify([...s])); } catch (_) { /* private mode */ }
}
function winAlertsByCard(alerts) {      // [{name, labels, groups}]: a card may fit two groups
  const out = new Map();
  (alerts || []).forEach(a => a.cards.forEach((c, i) => {
    const e = out.get(c) || { card: c, name: a.names[i] || c, labels: [], groups: [] };
    e.labels.push(a.label); e.groups.push(a.group); out.set(c, e);
  }));
  return [...out.values()];
}
function refreshWinAlert() {
  const me = S.ctx.faction();
  if (S.ctx.readOnly() || !PLAYERS.includes(me)) { _winAlert = { key: null, alerts: [] }; renderWinAlert(); return; }
  const key = `${S.game.id}:${me}`;
  S.ctx.api.tmWindowConfig(S.game.id, me).then(r => {
    if (S.ctx.faction() !== me) return;
    const had = (_winAlert.assault_cards || []).join();
    _winAlert = { key, alerts: r.alerts || [], assault_cards: r.assault_cards || [], gate: r.gate || null }; renderWinAlert(); popWinAlert(me);
    if (had !== _winAlert.assault_cards.join()) { renderEngage(); renderImpulse(); }   // the siege rows and the menu offer the cards held
  }).catch(() => {});
}
function renderWinAlert() {
  const el = askPanel('tm-win-alert');
  if (!el) return;
  const gt = _winAlert.gate;
  const gateHtml = gt ? `<div class="tm-row text-xs" style="background:#e8f4ff;color:#123;border:1px solid #8bb8e8;border-radius:4px;padding:.35rem .5rem;margin:.3rem 0">
    <span style="flex:1">⏳ <strong>${gt.kind === 'action' ? `${ESC(PLAYER_LABEL[gt.next] || gt.next)} has just taken an action; the impulse waits.` : `${ESC(PLAYER_LABEL[gt.next] || gt.next)}'s impulse is about to begin.`}</strong> ${(gt.cards || []).length
      ? `You may play ${gt.cards.map(c => `<strong>${ESC(c.name)}</strong>`).join(' or ')} now${gt.cards.some(c => ['TM-052', 'TM-055'].includes(c.nid)) ? ' (an immediate assault: its button in the siege list; the rest from your hand)' : ', from your hand'}.`
      : 'You asked to be asked here (Response cards management).'} Nobody else sees that CASTLE waits for you.</span>
    <span class="tm-acts"><button class="btn-primary btn-sm" id="tm-gate-go">${gt.kind === 'action' ? 'Let it go on' : 'Let it begin'}</button></span></div>` : '';
  const muted = winMuted();
  const al = winAlertsByCard(_winAlert.alerts).filter(a => !muted.includes(a.card));
  el.innerHTML = al.length ? `<div class="tm-row text-xs" style="background:#fff3cd;color:#5c4400;border:1px solid #e0c36a;border-radius:4px;padding:.35rem .5rem;margin:.3rem 0">
    <span style="flex:1">⚠ You hold ${al.map(a => `<strong>${ESC(a.name)}</strong><button class="btn-ghost btn-sm" data-win-mute="${ESC(a.card)}" title="Keep it at never and stop warning me about this card" aria-label="Stop warning me about ${ESC(a.name)}" style="padding:0 .25rem;margin-left:.1rem">✕</button>`).join(', ')}, but ${al.length === 1 ? 'it is' : 'they are'} set to <strong>never</strong> in Response cards management: the game will not stop for you.</span>
    <button class="btn-secondary btn-sm" data-win-fix="${ESC(al[0].groups[0])}">Change…</button></div>` : '';
  el.innerHTML = gateHtml + el.innerHTML;
  el.querySelector('[data-win-fix]')?.addEventListener('click', (e) => openWindowConfig(e.currentTarget.dataset.winFix));
  el.querySelectorAll('[data-win-mute]').forEach(b => b.addEventListener('click', (e) => { setWinMuted(e.currentTarget.dataset.winMute, true); renderWinAlert(); }));
  el.querySelector('#tm-gate-go')?.addEventListener('click', async (e) => {
    e.currentTarget.disabled = true;
    try { await S.ctx.api.tmImpulseGate(S.game.id, { action: 'pass' }, S.ctx.faction()); } catch (err) { alert(err.message); }
    S.ctx.reload();
  });
}
function popWinAlert(me) {
  const seenKey = `tm-win-alert:${S.game.id}:${me}`;
  let seen = [];
  try { seen = JSON.parse(localStorage.getItem(seenKey) || '[]'); } catch (_) { seen = []; }
  const muted = winMuted();
  const fresh = (_winAlert.alerts || []).filter(a => a.cards.some(c => !muted.includes(c) && !seen.includes(`${a.group}:${c}`)));
  if (!fresh.length || document.getElementById('tm-win-pop')) return;
  const mark = () => {
    const all = new Set(seen); (_winAlert.alerts || []).forEach(a => a.cards.forEach(c => all.add(`${a.group}:${c}`)));
    try { localStorage.setItem(seenKey, JSON.stringify([...all])); } catch (_) { /* private mode */ }
  };
  const [box, close] = modal(`<div id="tm-win-pop"><div class="section-title" style="margin-bottom:.4rem">⚠ A response card set to never</div>
    <div class="text-xs" style="max-width:34rem">${winAlertsByCard(fresh).filter(a => !muted.includes(a.card)).map(a => `<strong>${ESC(a.name)}</strong><br>You hold this card, and in the moments below you are set to “never”: the game will not stop for you to play it.<br><em>${a.labels.map(ESC).join('</em><br><em>')}</em>
      <br><label class="text-muted"><input type="checkbox" data-win-mute-pop="${ESC(a.card)}"> Keep it at never and don't warn me about this card again</label>`).join('<br>')}
    <br><br>Do you want to change it? You can ask to be asked only when you hold it, always, or only in some moves (who moves, where, how big).</div>
    <div style="margin-top:.7rem;text-align:right"><button class="btn-ghost btn-sm" data-cancel id="tm-win-keep">Keep never</button> <button class="btn-primary btn-sm" id="tm-win-change">Change it…</button></div></div>`);
  mark();                          // asked once; the line above the map stays while it lasts
  box.querySelector('#tm-win-keep').addEventListener('click', () => {
    box.querySelectorAll('[data-win-mute-pop]:checked').forEach(c => setWinMuted(c.dataset.winMutePop, true));
    renderWinAlert();
  });
  box.querySelector('#tm-win-change').addEventListener('click', () => { close(); openWindowConfig(fresh[0].group); });
}
// Sieges (backend castle/games/tm/sieges.py): who besieges what, and a
// broken siege's retreat for its besieger to choose (15.3).
// The odds of the assault as chosen in its dialog, asked again when the choice changes
function liveAssaultOdds(box, read, faction, fit = null) {
  const slot = box.querySelector('[data-assault-odds]');
  let last = null, wait = 0, first = true;
  const ask = () => {
    const body = read(), key = JSON.stringify(body);
    if (key === last) return;
    last = key;
    S.ctx.api.tmOdds(S.game.id, body, faction)
      .then(r => {
        if (last !== key || !slot.isConnected) return;
        const z = r?.size, over = z && body.picks.some(p => p.cls && (z.fit[p.cls] || 0) < p.n);
        // it opens with no more than the leaders there allow (5.1), not with every unit (audit 3, PAGEA-5)
        if (over && fit && first) { first = false; fit(z.fit); return soon(); }
        first = false;
        slot.innerHTML = (z ? `<div class="text-xs${over ? '' : ' text-muted'}" style="margin-top:.4rem">${over ? '⚠ ' : ''}<span>With these leaders the formation has ${z.limit} units at most (5.1).</span></div>` : '') + fightOddsHtml(r?.odds, oddsLook, 'assault');
      })
      .catch(() => { if (last === key) { slot.innerHTML = ''; last = null; } });
  };
  const soon = () => { clearTimeout(wait); wait = setTimeout(ask, 150); };
  ['input', 'change', 'click'].forEach(e => box.addEventListener(e, soon));      // the steppers change the number by themselves
  ask();
}
// The army leaders for an assault: the besieging powers', and one of the player's other power, who lends his command (5.1)
const mayLead = (m, siege) => m.kind === 'leader' && !!leaderOf(m.id) && !leaderOf(m.id).naval
  && ((siege.powers || []).includes(leaderOf(m.id).power) || commanderOf(leaderOf(m.id).power) === siege.besieger);
// The assault (backend castle/games/tm/assault.py): the formation, then the server.
function openAssault(sid, siege) {
  const powers = siege.powers || [];
  const classes = {};
  S.markers.filter(m => m.kind === 'unit' && m.space === sid && powers.includes(cat(m.ctype)?.power) && cat(m.ctype)?.unit !== 'ns')
    .forEach(m => { const c = clsOf(m); classes[c] = (classes[c] || 0) + (Number(m.v) || 0); });
  const avail = Object.entries(classes).map(([cls, n]) => ({ cls, n }))
    .concat(S.markers.filter(m => m.space === sid && mayLead(m, siege))
      .map(m => ({ item: { kind: 'leader', id: m.id } })));
  const [box, close] = modal(`<div class="section-title" style="margin-bottom:.4rem">Assault ${ESC(placeName(sid))} (15.1)</div>
    <div class="text-muted text-xs" style="margin-bottom:.5rem">A single formation of the besiegers there. The server checks the requirements (siege laid in an earlier impulse, one assault per impulse, line of communication, naval blockade, formation size)${enforced() && !S.ctx.canEnable() ? ' and refuses what they forbid.' : ': what they forbid is noted in the journal.'}</div>
    <div class="text-xs">${picksEditor(avail, 'asl')}</div>
    ${avail.filter(p => p.cls && clsParts(p.cls).unit === 'cav').map(p => `<div class="text-xs" style="margin-top:.4rem">🐎 Dismount <input type="number" data-dis="${ESC(clsParts(p.cls).power)}" min="0" max="${p.n}" value="0" style="width:3rem"> of the ${p.n} ${ESC(powerName(clsParts(p.cls).power))} cavalry first: in an assault cavalry rolls no dice, regulars do (15.1 step 3). Irreversible.</div>`).join('')}
    <div data-assault-odds></div>
    <div style="margin-top:.6rem;text-align:right"><button class="btn-ghost btn-sm" data-cancel>Cancel</button> <button class="btn-primary btn-sm" id="tm-asl-go">Assault →</button></div>`);
  liveAssaultOdds(box, () => {
    const dismount = {};
    box.querySelectorAll('[data-dis]').forEach(i => { const n = parseInt(i.value, 10) || 0; if (n > 0) dismount[i.dataset.dis] = n; });
    return { space: sid, picks: readPicks(box, avail, 'asl'), dismount };
  }, siege.besieger, fitPicks(box, avail, 'asl'));
  box.querySelector('#tm-asl-go').addEventListener('click', async () => {
    const picks = readPicks(box, avail, 'asl');
    const dismount = {};
    box.querySelectorAll('[data-dis]').forEach(i => { const n = parseInt(i.value, 10) || 0; if (n > 0) dismount[i.dataset.dis] = n; });
    if (Object.keys(dismount).length && !confirm('Dismount ' + Object.entries(dismount).map(([p, n]) => `${n} ${powerName(p)} cavalry`).join(', ') + '? They become regulars for good.')) return;
    try { await S.ctx.api.tmAssault(S.game.id, { space: sid, picks, dismount }, siege.besieger); close(); S.ctx.reload(); }
    catch (e) { alert('No assault: ' + e.message); }
  });
}
// The player in turn, his impulse not begun yet (impulses.before_own): a response card may be his impulse or a response
function beforeMyImpulse(me) {
  const st = (S.game.game_variables || {}).tm_impulse;
  if (!st || st.turn !== (S.game.current_turn || 1) || st.current !== me) return false;
  const last = (st.log || []).filter(liveImpulse).slice(-1)[0];
  return !last || !!last.done || ['pass', 'headline_end', 'skipped'].includes(last.kind);
}
// Immediate assaults (backend assault.IMMEDIATE): a Response card played by
// anyone who holds it, for the besieger. The server checks the hand.
function openImmediateAssault(sid, siege, pick) {
  const me = S.ctx.faction(), mod = S.ctx.canEnable();
  const held = _winAlert.assault_cards || [];
  // a player sees only the response cards held; Treachery! is an event, played from the hand (or the menu once played)
  // only the cards in the hand of the power played (the moderator too: he plays them acting for that power)
  const offer = (nid) => held.includes(nid);
  const first = pick || ['TM-052', 'TM-055', 'TM-095'].find(offer);
  const port = !!(spaceOf(sid)?.ports || []).length;
  const players = Object.keys(PLAYER_LABEL).filter(p => p !== 'moderator');
  const [box, close] = modal(`<div class="section-title" style="margin-bottom:.4rem">Immediate assault on ${ESC(placeName(sid))}</div>
    <div class="text-muted text-xs" style="margin-bottom:.5rem">${me === siege.besieger ? 'You assault with the formation below: a single one (5.1).' : `${ESC(PLAYER_LABEL[siege.besieger] || siege.besieger)} assaults. If the besieging units are more than one formation (5.1), that player is asked which of them assault.`}</div>
    ${offer('TM-052') ? `<label class="text-xs" style="display:block"><input type="radio" name="tm-imm" value="TM-052" ${first === 'TM-052' ? 'checked' : ''}> <strong>Master of Siege Artillery</strong> (second option): a space besieged this same impulse; the attacker adds 1 die</label>` : ''}
    ${offer('TM-055') ? `<label class="text-xs" style="display:block;${port ? '' : 'opacity:.5'}"><input type="radio" name="tm-imm" value="TM-055" ${port ? '' : 'disabled'} ${first === 'TM-055' && port ? 'checked' : ''}> <strong>Sabotaged Port Entrance</strong>: a port; regardless of naval squadrons, of the siege being laid this impulse, and of whose impulse it is${port ? '' : ' (not a port)'}</label>` : ''}
    ${mod && !players.includes(me) ? `<div class="text-xs" style="margin-top:.4rem">Played by <select id="tm-imm-by">${players.map(p => `<option value="${p}">${ESC(PLAYER_LABEL[p])}</option>`).join('')}</select></div>` : ''}
    ${beforeMyImpulse(me) ? `<fieldset class="text-xs" style="margin-top:.4rem"><legend>Your impulse has not begun: how do you play it? (6.1, 11.0)</legend>
      <label style="display:block"><input type="radio" name="tm-imm-as" value="impulse"> As the card of your impulse</label>
      <label style="display:block"><input type="radio" name="tm-imm-as" value="response"> As a response: then you still play another card in this impulse</label></fieldset>` : ''}
    <div id="tm-imm-picks" class="text-xs" style="margin-top:.4rem"></div>
    <div data-assault-odds></div>
    <div style="margin-top:.6rem;text-align:right"><button class="btn-ghost btn-sm" data-cancel>Cancel</button> <button class="btn-primary btn-sm" id="tm-imm-go">Play it and assault →</button></div>`);
  if (!box.querySelector('input[name="tm-imm"]:checked')) box.querySelector('#tm-imm-go').disabled = true;       // no card that fits here
  const powers = siege.powers || [], classes = {};      // the besieger, playing his own card, chooses the formation
  S.markers.filter(m => m.kind === 'unit' && m.space === sid && powers.includes(cat(m.ctype)?.power) && cat(m.ctype)?.unit !== 'ns')
    .forEach(m => { const c = clsOf(m); classes[c] = (classes[c] || 0) + (Number(m.v) || 0); });
  const avail = Object.entries(classes).map(([cls, n]) => ({ cls, n }))
    .concat(S.markers.filter(m => m.space === sid && mayLead(m, siege))
      .map(m => ({ item: { kind: 'leader', id: m.id } })));
  const by = () => box.querySelector('#tm-imm-by')?.value || me, own = () => by() === siege.besieger, chosen = () => (own() ? readPicks(box, avail, 'imm') : []);
  const pickBox = box.querySelector('#tm-imm-picks');
  pickBox.innerHTML = picksEditor(avail, 'imm');
  const showPicks = () => { pickBox.hidden = !own(); }; showPicks();       // the besieger alone chooses his formation (28 Dec 2026)
  box.querySelector('#tm-imm-by')?.addEventListener('change', showPicks);
  liveAssaultOdds(box, () => ({ space: sid, picks: chosen(), card: box.querySelector('input[name="tm-imm"]:checked')?.value }), siege.besieger, fitPicks(box, avail, 'imm'));
  box.querySelector('#tm-imm-go').addEventListener('click', async () => {
    const card = box.querySelector('input[name="tm-imm"]:checked')?.value;
    const body = { space: sid, card, picks: chosen() };
    const how = box.querySelector('input[name="tm-imm-as"]:checked')?.value;
    if (box.querySelector('input[name="tm-imm-as"]') && !how) { toast('Say how you play it: as the card of your impulse, or as a response', 'notice'); return; }
    if (how) body.tm_as = how;
    try { await S.ctx.api.tmAssault(S.game.id, body, by()); close(); S.ctx.reload(); }
    catch (e) { alert('No assault: ' + e.message); }
  });
}
// Piracy on the main map (backend castle/games/tm/piracy.py, 16.4). The target is a
// major power: Spain (Castile and Aragon, one foreign policy), Portugal, the
// Beltranejos, France, Catalonia, the Nasrids or North Africa.
const PIRACY_TARGETS = [['spain', 'castile'], ['portugal', 'portugal'], ['beltranejos', 'beltranejos'], ['france', 'france'],
  ['catalonia', 'catalonia'], ['nasrid', 'nasrid'], ['north_africa', 'north_africa']];
// the rules refused to a player who breaks them (the moderator's switch): not said to the moderator himself
function enforced() { return ((S.game.game_variables || {}).tm_rules || {}).enforce !== false; }
const oceanSettlers = (zone, pl) => [...new Set(Object.values((S.game.game_variables || {}).colonies || {}).filter(c => c && c.ocean === zone && PLAYERS.includes(c.owner) && c.owner !== pl).map(c => c.owner))];
const canPirate = (pl) => S.markers.some(m => (m.kind === 'unit' && cat(m.ctype)?.unit === 'ns' && commanderOf(unitPower(m)) === pl && isSea(m.space) && !String(m.space).startsWith('ocean_'))
  || (m.kind === 'nao' && playerOf(S.def.naos.find(n => n.id === m.id)?.power) === pl && oceanSettlers(m.space, pl).length));
function openPiracy(pre = null) {     // pre: {zone} or {nao}, from the radial menu on the map
  const me = S.ctx.faction(), mod = S.ctx.canEnable();
  const players = PLAYERS.includes(me) ? [me] : PLAYERS.slice();
  const zonesOf = (pl) => [...new Set(S.markers.filter(m => m.kind === 'unit' && cat(m.ctype)?.unit === 'ns' && commanderOf(unitPower(m)) === pl
    && (S.def.seas || []).some(z => z.id === m.space && !String(z.id).startsWith('ocean_'))).map(m => m.space))];
  const [box, close] = modal(`<div class="section-title" style="margin-bottom:.4rem">☠ Initiate Piracy (16.4, 16.5)</div>
    <div class="text-muted text-xs" style="margin-bottom:.5rem">The server rolls the target's dice against your ships, then yours; the target chooses the awards. A declaration against the rules (not at war, the marker limits) is refused.</div>
    ${players.length > 1 ? `<div class="text-xs">Pirate <select id="tm-pi-who">${players.map(p => `<option value="${p}">${ESC(PLAYER_LABEL[p])}</option>`).join('')}</select></div>` : ''}
    <div class="tm-row text-xs"><span class="tm-lbl">Where</span><select id="tm-pi-mode"><option value="main">Main map: squadrons or corsairs in a Sea Zone (16.4)</option><option value="nao">Exploration Map: a Nao in an Ocean Zone (16.5)</option></select></div>
    <div class="tm-row text-xs" id="tm-pi-zone-row"><span class="tm-lbl">Sea Zone</span><select id="tm-pi-zone"></select></div>
    <div class="tm-row text-xs" id="tm-pi-power-row" style="display:none"><span class="tm-lbl">Power</span><select id="tm-pi-power" title="One power pirates: only its ships roll, and only its wars count (16.4)"></select></div>
    <div class="tm-row text-xs" id="tm-pi-nao-row" style="display:none"><span class="tm-lbl">Nao</span><select id="tm-pi-nao"></select></div>
    <div class="tm-row text-xs"><span class="tm-lbl">Target</span><select id="tm-pi-target"></select></div>
    ${mod || !enforced() ? '<label class="text-xs"><input type="checkbox" id="tm-pi-event"> by hand: no CP and no piracy marker (Barbary Pirates of Tlemcen, Algiers Regency)</label>' : ''}
    <div style="margin-top:.6rem;text-align:right"><button class="btn-ghost btn-sm" data-cancel>Cancel</button> <button class="btn-primary btn-sm" id="tm-pi-go">Piracy →</button></div>`);
  const who = () => box.querySelector('#tm-pi-who')?.value || players[0];
  const naoMode = () => box.querySelector('#tm-pi-mode').value === 'nao';
  const naosOf = (pl) => S.markers.filter(m => m.kind === 'nao' && String(m.space || '').startsWith('ocean_') && playerOf(S.def.naos.find(n => n.id === m.id)?.power) === pl);
  const settlers = (zone) => oceanSettlers(zone, who());
  // with nobody to pirate, or nothing to do it with, the button is off (PAGEA-10, PAGEB-10)
  const ready = () => { box.querySelector('#tm-pi-go').disabled = !box.querySelector(naoMode() ? '#tm-pi-nao' : '#tm-pi-zone').value || !box.querySelector('#tm-pi-target').value; };
  // 16.4: the power that pirates, where the player has ships of two in the zone (impulses.fleet_of on the
  // server: the Muslim's two, and France's and Catalonia's, one force on Turn 1)
  const navyOf = (pl, pw) => pl === 'muslim' ? (pw === 'nasrid' ? pw : 'north_africa') : pl === 'france' ? (pw === 'catalonia' && Number(S.game.current_turn) > 1 ? pw : 'france') : pl;
  const fillPower = () => {
    const z = box.querySelector('#tm-pi-zone').value;
    const ps = naoMode() ? [] : [...new Set(S.markers.filter(m => m.kind === 'unit' && m.space === z && cat(m.ctype)?.unit === 'ns' && playerOf(unitPower(m)) === who())
      .map(m => navyOf(who(), unitPower(m))))];
    box.querySelector('#tm-pi-power-row').style.display = ps.length > 1 ? '' : 'none';
    box.querySelector('#tm-pi-power').innerHTML = ps.length > 1 ? ps.map(p => `<option value="${p}">${ESC(powerName(p))}</option>`).join('') : '';
  };
  const fill = () => {
    box.querySelector('#tm-pi-zone-row').style.display = naoMode() ? 'none' : ''; box.querySelector('#tm-pi-nao-row').style.display = naoMode() ? '' : 'none';
    if (naoMode()) {
      const ns = naosOf(who()), keep = box.querySelector('#tm-pi-nao').value;      // the one chosen stays chosen
      box.querySelector('#tm-pi-nao').innerHTML = ns.map(m => `<option value="${m.id}">${ESC(itemName({ kind: 'nao', id: m.id }))} in ${ESC(placeName(m.space))}${m.damaged ? ' (damaged)' : ''}</option>`).join('') || '<option value="">(no Nao of yours in an Ocean Zone)</option>';
      if (ns.some(m => m.id === keep)) box.querySelector('#tm-pi-nao').value = keep;
      const z = ns.find(m => m.id === box.querySelector('#tm-pi-nao').value)?.space;
      box.querySelector('#tm-pi-target').innerHTML = settlers(z).map(p => `<option value="${p}">${ESC(PLAYER_LABEL[p])}</option>`).join('') || '<option value="">(no settlement of another player there)</option>';
      fillPower(); ready();
      return;
    }
    const zs = zonesOf(who());
    box.querySelector('#tm-pi-zone').innerHTML = zs.map(z => `<option value="${z}">${ESC(placeName(z))}</option>`).join('') || '<option value="">(no ships of yours at sea)</option>';
    fillPower();
    box.querySelector('#tm-pi-target').innerHTML = PIRACY_TARGETS.filter(([, pw]) => playerOf(pw) !== who())
      .map(([t]) => `<option value="${t}">${ESC(t === 'spain' ? 'Spain (Castile and Aragon)' : powerName(t))}</option>`).join('');
    ready();
  };
  box.querySelector('#tm-pi-who')?.addEventListener('change', fill);
  box.querySelector('#tm-pi-mode').addEventListener('change', fill);
  box.querySelector('#tm-pi-zone').addEventListener('change', fillPower);
  box.querySelector('#tm-pi-nao').addEventListener('change', fill); fill();
  if (pre && pre.nao) { box.querySelector('#tm-pi-mode').value = 'nao'; fill(); box.querySelector('#tm-pi-nao').value = pre.nao; fill(); }
  else if (pre && pre.zone) { box.querySelector('#tm-pi-zone').value = pre.zone; fillPower(); }
  box.querySelector('#tm-pi-go').addEventListener('click', async () => {
    const event = !!box.querySelector('#tm-pi-event')?.checked, target = box.querySelector('#tm-pi-target').value;
    try {
      if (naoMode()) await S.ctx.api.tmNaoPiracy(S.game.id, { nao: box.querySelector('#tm-pi-nao').value, target, event }, who());
      else await S.ctx.api.tmPiracy(S.game.id, { zone: box.querySelector('#tm-pi-zone').value, target, event, power: box.querySelector('#tm-pi-power').value || null }, who());
      close(); S.ctx.reload();
    }
    catch (e) { alert('No piracy: ' + e.message); }
  });
}
// every player's siege of each space: [space, siege], an ally's own siege of the same space after
// the first (15: two allied powers may besiege it at once; sieges.parties)
function siegeList() {
  return Object.entries((S.game.game_variables || {}).tm_sieges || {}).flatMap(([sid, x]) => [x, ...(x.allies || [])].map(y => [sid, y]));
}
function siegeBy(sid, player) { return (siegeList().find(([s, x]) => s === sid && x.besieger === player) || [])[1]; }
// the player who commands a power's units: an active minor's are its ally's (21.3), Papal ones its ally's (21.7)
// Leadership (TM-051): "one of your participating leaders", not an ally's
function ownLeader(id, player) {
  const m = S.markers.find(x => x.kind === 'leader' && x.id === id), c = m && commanderOf(leaderPower(m));
  return !c || c === player;
}
function commanderOf(power) {
  if (power !== 'papacy') return playerOf(power) || playerOf(((S.game.game_variables || {}).tm_minors || {})[power]?.control);
  return (S.game.game_variables || {}).tm_papal_muslim ? 'muslim' : papacyAllyPlayer();
}
// a stack of this player's in another power's fortified space with no siege recorded
// (it got there before the war, or by hand): the siege may be begun (sieges.begin)
function unrecordedSieges(me) {
  const sg = (S.game.game_variables || {}).tm_sieges || {};
  return [...new Set(S.markers.filter(m => m.kind === 'unit' && cat(m.ctype)?.unit !== 'ns' && commanderOf(cat(m.ctype)?.power) === me)
    .map(m => m.space))].filter(sid => !sg[sid] && ['key', 'fortified'].includes(typeNow(spaceOf(sid) || {}))
      && controllerOf(sid) && playerOf(controllerOf(sid)) !== me
      && playerOf(((S.game.game_variables || {}).tm_minors || {})[controllerOf(sid)]?.control) !== me);   // not my allied minor's
}
// Passage through a strait or the Guadalquivir (2.4, 16.8; backend games/tm/passage.py): a player
// asks, those who may grant it answer yes or no; one yes opens it for the rest of the turn
const PASSAGE_NAME = { gibraltar: 'the Strait of Gibraltar (Alboran Sea and Gulf of Cadiz)',
  messina: 'the Strait of Messina (Tyrrhenian Sea and Central Mediterranean)', jerez: 'the Guadalquivir (Seville and the Gulf of Cadiz, through Jerez)' };
function renderPassage(box, tools) {
  const gv = S.game.game_variables || {}, turn = S.game.current_turn || 1, me = S.ctx.faction(), ro = S.ctx.readOnly();
  const st = gv.tm_passage && gv.tm_passage.turn === turn ? gv.tm_passage : { requests: [] };
  const reqs = st.requests || [];
  const mine = PLAYERS.includes(me) && !ro;
  tools = tools || toolsHost();
  document.getElementById('tm-passage-ask')?.remove();
  if (!mine && !reqs.length) return;
  const nm = (p) => ESC(PLAYER_LABEL[p] || p);
  const rows = reqs.map(r => {
    const where = ESC(PASSAGE_NAME[r.passage] || r.passage);
    const ans = r.answers || {};
    const state = r.status === 'granted' ? `granted by ${Object.entries(ans).filter(([, y]) => y).map(([p]) => nm(p)).join(', ')} for this turn`
      : r.status === 'refused' ? 'refused' : `waiting for ${(r.holders || []).filter(h => !(h in ans)).map(nm).join(' or ')}`;
    if (mine && r.status === 'open' && (r.holders || []).includes(me) && !(me in ans))
      return `<div class="tm-row text-xs tm-waiting-mine" style="padding:.2rem .4rem">⚓ <strong>${nm(r.asker)}</strong> asks you for passage through ${where}
        <span class="tm-acts"><button class="btn-primary btn-sm" data-pass-yes="${r.id}">Yes, let them through</button> <button class="btn-secondary btn-sm" data-pass-no="${r.id}">No</button></span></div>`;
    return `<div class="tm-row text-xs">⚓ ${nm(r.asker)}: passage through ${where}, ${state}${mine && r.asker === me && r.status === 'open' ? ` <button class="btn-ghost btn-sm" data-pass-drop="${r.id}">Withdraw</button>` : ''}</div>`;
  });
  const ask = mine ? `<div class="tm-tools-t">⚓ Ask for passage</div><div class="text-muted text-xs">A strait or the Guadalquivir held by another player (2.4, 16.8)</div><div class="tm-tools-btns">
      <select id="tm-pass-which">${Object.entries(PASSAGE_NAME).map(([k, v]) => `<option value="${k}">${ESC(v)}</option>`).join('')}</select>
      <button class="btn-secondary btn-sm" id="tm-pass-ask">Ask</button>
      </div><div class="text-muted text-xs">The players who may grant it are asked; one yes opens it for you until the end of the turn.</div>` : '';
  const div = document.createElement('div');
  div.className = 'tm-passage';
  div.innerHTML = rows.join('');
  if (rows.length) box.appendChild(div);
  const askBox = document.createElement('div');
  askBox.id = 'tm-passage-ask'; askBox.className = 'tm-tools-sec text-sm'; askBox.innerHTML = ask;
  if (ask) (tools || box).appendChild(askBox);
  const send = async (body) => {
    try { await S.ctx.api.tmPassage(S.game.id, body, me); S.ctx.reload(); } catch (e) { alert('Passage: ' + e.message); }
  };
  askBox.querySelector('#tm-pass-ask')?.addEventListener('click', () => send({ action: 'ask', passage: askBox.querySelector('#tm-pass-which').value }));
  div.querySelectorAll('[data-pass-yes]').forEach(b => b.addEventListener('click', () => send({ action: 'answer', id: +b.dataset.passYes, yes: true })));
  div.querySelectorAll('[data-pass-no]').forEach(b => b.addEventListener('click', () => send({ action: 'answer', id: +b.dataset.passNo, yes: false })));
  div.querySelectorAll('[data-pass-drop]').forEach(b => b.addEventListener('click', () => send({ action: 'withdraw', id: +b.dataset.passDrop })));
}
let _siegesOpen = false;
function renderSieges(box) {
  const gv = S.game.game_variables || {}, sg = gv.tm_sieges || {}, pend = gv.tm_siege_retreats || [], ports = gv.tm_port_retreats || [];
  const me = S.ctx.faction(), mod = S.ctx.canEnable(), ro = S.ctx.readOnly();
  const count = (sid, powers, not) => S.markers.filter(m => m.kind === 'unit' && m.space === sid && cat(m.ctype)?.unit !== 'ns'
    && (not ? !(powers || []).includes(cat(m.ctype)?.power) : (powers || []).includes(cat(m.ctype)?.power)))
    .reduce((t, m) => t + (Number(m.v) || 0), 0);
  const busy = !!openQuestion() && !(S.ctx.canEnable() && !engState());
  // the response cards held (private, windows-config): Treachery! is an event, played from the hand, so not here.
  // In the player's own impulse their own sieges are assaulted from the action menu; the row button stays only
  // for a response played out of it (Sabotaged Port Entrance works whatever the impulse)
  const immCards = (_winAlert.assault_cards || []).filter(c => c !== 'TM-095');
  const imp = gv.tm_impulse, lastImp = ((imp && imp.log) || []).filter(liveImpulse).slice(-1)[0];
  const myImpulse = !!(lastImp && lastImp.player === me && imp.turn === (S.game.current_turn || 1));
  // the owner's ruling (14 Dec 2026): no button on the moderator's own seat; acting for a power he sees that power's cards
  const respBtn = (sid, x) => PLAYERS.includes(me) && immCards.some(c => c !== 'TM-055' || (spaceOf(sid)?.ports || []).length) && !(myImpulse && x.besieger === me);
  // inside: who is on no besieger's side; a card for a space with two sieges is played for one's own, or the first's
  const out = (sid) => [sg[sid], ...(sg[sid].allies || [])].flatMap(x => x.powers || []);
  const byCard = (sid, x) => x === (siegeBy(sid, me) || sg[sid]);
  const rows = siegeList().map(([sid, x]) => `<div class="tm-row tm-sg text-xs">${!ro && !busy && byCard(sid, x) && respBtn(sid, x) ? `<span class="tm-acts" style="order:2"><button class="btn-secondary btn-sm" data-imm="${sid}" title="Master of Siege Artillery (second option) or Sabotaged Port Entrance: an immediate assault by the besieger">Response card: immediate assault</button></span>` : ''}🏰 <strong>${ESC(placeName(sid))}</strong>: ${ESC(PLAYER_LABEL[x.besieger] || x.besieger)} besieges
    ${engState()?.to === sid ? 'it: a battle there is being resolved (see above)' : `${count(sid, out(sid), true) ? 'the fortification' : 'an empty fortification'} · ${count(sid, out(sid), true)} inside, ${count(sid, x.powers)} outside`}</div>`);
  // a stack of mine in another power's fortified space with no siege recorded (it got
  // there before the war, or by hand): its player may begin the siege (sieges.begin)
  if (!ro && !busy && me && (myImpulseOpen() || !PLAYERS.includes(me))) {      // a player: on their own impulse only
    const cand = unrecordedSieges(me);
    cand.forEach(sid => rows.push(`<div class="tm-row tm-sg text-xs"><span class="tm-acts" style="order:2"><button class="btn-secondary btn-sm" data-begin="${sid}" title="Your units are in a fortified space of another power but no siege is recorded (they got there before the war, or by hand). If that power is your enemy and you outnumber those inside, the siege begins now and counts from an earlier impulse: you may assault at once.">Begin siege</button></span>🏰 <strong>${ESC(placeName(sid))}</strong>: your units are there, no siege recorded</div>`));
  }
  // (the foreign wars, 20.9, are fought from the action menu, "Fight foreign war", 1 CP:
  // no row here; the moderator, 17 Dec 2026)
  pend.forEach((p, i) => {
    const mine = p.player === me || mod;
    rows.push(`<div class="tm-row text-xs">⚠ The siege of <strong>${ESC(placeName(p.space))}</strong> is broken: ${ESC(PLAYER_LABEL[p.player] || p.player)} must retreat (15.3)
      ${mine && !ro ? `<span class="tm-acts"><select data-sr="${i}">${p.destinations.map(d => `<option value="${d}">${ESC(placeName(d))}</option>`).join('')}</select>
      <button class="btn-primary btn-sm" data-srgo="${i}">Retreat</button></span>${p.shut ? shutNotes(p) + NONE_FITS : ''}` : ''}</div>`);
  });
  // 12.2: a port taken with the Control action; the ships' owner chooses the free Sea Zone (ruling of 17 Dec 2026)
  ports.forEach((p, i) => {
    const mine = p.player === me || mod;
    rows.push(`<div class="tm-row text-xs">⚓ <strong>${ESC(placeName(p.space))}</strong> was taken: the naval units of ${ESC(PLAYER_LABEL[p.player] || p.player)} there must leave for a Sea Zone free of enemy ships (12.2)
      ${mine && !ro ? `<span class="tm-acts"><select data-pr="${i}">${p.destinations.map(d => `<option value="${d}">${ESC(placeName(d))}</option>`).join('')}</select>
      <button class="btn-primary btn-sm" data-prgo="${i}">Retreat</button></span>` : ''}</div>`);
  });
  if (!rows.length) return;
  const div = document.createElement('details');
  div.id = 'tm-sieges-box'; div.className = 'tm-sieges text-sm';
  const n = siegeList().length, asks = rows.some(r => r.includes('<button'));
  div.open = asks || _siegesOpen;
  div.innerHTML = `<summary>🏰 <strong>Sieges</strong> <span class="text-muted">${n}</span></summary>${rows.join('')}`;
  div.addEventListener('toggle', () => { if (!asks) _siegesOpen = div.open; });
  box.appendChild(div);
  div.querySelectorAll('[data-prgo]').forEach(b => b.addEventListener('click', async () => {
    const p = ports[+b.dataset.prgo], to = div.querySelector(`[data-pr="${b.dataset.prgo}"]`).value;
    b.disabled = true;
    try { await S.ctx.api.tmPortRetreat(S.game.id, { space: p.space, power: p.power, to }, S.ctx.faction()); S.ctx.reload(); }
    catch (e) { alert('Not done: ' + e.message); b.disabled = false; }
  }));
  div.querySelectorAll('[data-assault]').forEach(b => b.addEventListener('click', () => openAssault(b.dataset.assault, sg[b.dataset.assault])));
  div.querySelectorAll('[data-imm]').forEach(b => b.addEventListener('click', () => openImmediateAssault(b.dataset.imm, siegeBy(b.dataset.imm, me) || sg[b.dataset.imm])));
  div.querySelectorAll('[data-begin]').forEach(b => b.addEventListener('click', async () => {
    b.disabled = true;
    try { await S.ctx.api.tmSiegeBegin(S.game.id, { space: b.dataset.begin }, S.ctx.faction()); S.ctx.reload(); }
    catch (e) { alert('No siege: ' + e.message); b.disabled = false; }
  }));
  div.querySelectorAll('[data-srgo]').forEach(b => b.addEventListener('click', async () => {
    const p = pend[+b.dataset.srgo], to = div.querySelector(`[data-sr="${b.dataset.srgo}"]`).value;
    b.disabled = true;
    try { await S.ctx.api.tmSiegeRetreat(S.game.id, { space: p.space, to, player: p.player }, S.ctx.faction()); S.ctx.reload(); }
    catch (e) { alert('Not done: ' + e.message); b.disabled = false; }
  }));
}
// ── the battle panel: who fights, with what, the dice, and what is asked now ──
// Everything here is read from the state (game_variables.tm_engagement and the markers); the
// dice counted before a roll follow battle.side_dice, assault.attacker_dice/defender_dice and
// naval.side_dice. A window for a response card never says who it waits for (st.hidden_wait).
const RULE_OF = { rains: '13.1', intercept: '13.2', ambush: '13.2', avoid: '13.3', organized: '13.3', pursuit: '13.3', withdraw_ask: '13.4', after_withdraw: '13.4',
  losses: '13.1', b_resp: '14', b_charge_att: '14', b_charge_def: '14', b_catt: '14', b_cdef: '14', b_cancel: '14', b_after: '14', b_trade: '14', b_losses: '14', b_pursuit: '14',
  b_relief_ask: '15.2', m_refuge: '20.7', b_retreat_ask: '14.1', b_break_ask: '15.3', a_formation: '15.1', a_rains: '15.1', a_resp: '15.1', a_catt: '15.1', a_cdef: '15.1', a_cancel: '15.1',
  a_alhambra: '15.1', a_after: '15.1', a_trade: '15.1', a_losses: '15.1', a_control: '12.2', a_sack: '15.1', n_gather: '16.1', n_place: '16.1', n_rains: '16.1', n_intercept: '16.1', n_fog_i: '16.1', n_avoid: '16.1',
  n_fog_a: '16.1', n_order: '16.1', n_board: '16.2', n_catt: '16.2', n_cdef: '16.2', n_cancel: '16.2', n_adm_before: '16.2', n_after: '16.2', n_losses: '16.2', n_retreat: '16.2',
  p_losses: '16.4', p_rains: '16.4', p_awards: '16.4', x_rains: '16.5', x_awards: '16.5', x_keep: '5.2', x_home: '16.5' };
// the stages of each kind of fight, and the one each step belongs to
const STAGES = { land: ['Interception', 'Avoid battle', 'Battle', 'Losses', 'Retreat'], naval: ['Interception', 'Avoid battle', 'Combat', 'Losses', 'Retreat'],
  assault: ['Before the assault', 'Combat cards', 'Dice', 'Losses', 'Outcome'] };
const STAGE_OF = { rains: 0, intercept: 0, ambush: 0, losses: 0, avoid: 1, organized: 1, pursuit: 1, withdraw_ask: 1, after_withdraw: 1,
  b_relief_ask: 2, b_resp: 2, b_charge_att: 2, b_charge_def: 2, b_catt: 2, b_cdef: 2, b_cancel: 2, b_after: 2, b_trade: 2, m_refuge: 2, b_losses: 3, b_pursuit: 4, b_retreat_ask: 4, b_break_ask: 4,
  n_gather: 0, n_place: 0, n_rains: 0, n_intercept: 0, n_fog_i: 0, n_avoid: 1, n_fog_a: 1, n_order: 2, n_board: 2, n_catt: 2, n_cdef: 2, n_cancel: 2, n_adm_before: 2, n_after: 2, n_losses: 3, n_retreat: 4,
  a_formation: 0, a_rains: 0, a_resp: 0, a_trade: 0, a_catt: 1, a_cdef: 1, a_cancel: 1, a_alhambra: 2, a_after: 2, a_losses: 3, a_control: 4, a_sack: 4 };
const chargeDice = (cav) => cav >= 1 ? 1 + Math.floor((cav - 1) / 2) : 0;
const isLand = (m) => m.kind === 'unit' && cat(m.ctype) && cat(m.ctype).unit !== 'ns';
const isShip = (m) => m.kind === 'unit' && cat(m.ctype)?.unit === 'ns';
const leaderPower = (m) => m.loaned || leaderOf(m.id)?.power;
// the fleet a power's ships sail with (naval.fleet)
function fleetName(q) {
  const gv = S.game.game_variables || {};
  if (!q || ['independent', 'ragusa', 'tunis', 'guanche'].includes(q) || (q === 'papacy' && gv.tm_papal_muslim)) return q;   // 21.7: a power of its own
  if (!playerOf(q)) {
    const pl = commanderOf(q); if (!pl) return q;
    const c = q === 'papacy' ? '' : ((gv.tm_minors || {})[q] || {}).control;
    q = c && c !== 'muslim' && playerOf(c) ? c : MAIN_POWER[pl];
  }
  if (q === 'catalonia' && turnNow() === 1) return 'france';
  if ((q === 'nasrid' || q === 'morisco') && gv.nasrids_surrender) return 'north_africa';
  return { castile: 'spain', aragon: 'spain', beltranejos: 'portugal', ottoman: 'north_africa' }[q] || q;
}
// the pieces of these powers in a place, by class: { units: [{cls, n}], leaders: [ids] }
function forceAt(space, powers, naval = false) {
  const here = S.markers.filter(m => m.space === space), units = {};
  here.filter(m => (naval ? isShip(m) : isLand(m)) && powers.includes(unitPower(m)))
    .forEach(m => { const c = clsOf(m); units[c] = (units[c] || 0) + (Number(m.v) || 0); });
  const fl = naval ? new Set(powers.map(fleetName)) : null;
  const leaders = here.filter(m => m.kind === 'leader' && !!leaderOf(m.id)?.naval === naval
    && (naval ? fl.has(fleetName(leaderPower(m))) : powers.includes(leaderPower(m)))).map(m => m.id);
  return { units: Object.entries(units).map(([cls, n]) => ({ cls, n })), leaders };
}
const forceOf = (picks) => ({ units: (picks || []).filter(p => p.cls).map(p => ({ cls: p.cls, n: p.n })),
  leaders: (picks || []).filter(p => p.item?.kind === 'leader').map(p => p.item.id) });
// how a side's units count in a land battle (battle._kind, battle.forces)
function tally(f, space) {
  const bencomo = S.markers.some(m => m.kind === 'leader' && m.id === 'bencomo' && m.space === space), t = { reg: 0, mil: 0, cav: 0, art: 0 };
  f.units.forEach(({ cls, n }) => {
    const { power, unit, face } = clsParts(cls);
    t[power === 'tribal' ? 'mil' : unit === 'cav' ? 'cav' : unit === 'art' ? 'art' : face === 'M' || (power === 'guanche' && !bencomo) ? 'mil' : 'reg'] += n;
  });
  return t;
}
function bestLeader(ids) {
  return (ids || []).map(id => ({ id, br: leaderOf(id)?.battle || 0 })).sort((a, b) => b.br - a.br)[0] || { id: null, br: 0 };
}
// the dice a side rolls and where they come from: [[number, text]…]; text null when nothing adds
function landDice(st, side, f, foe, bt) {
  const t = tally(f, st.to), L = bestLeader(f.leaders), mine = bt.cards?.[side] || [], theirs = bt.cards?.[side === 'att' ? 'def' : 'att'] || [], out = [];
  if (st.kind === 'assault') {
    const inf = t.reg + t.mil, art = Math.min(t.art, inf);
    if (side === 'att') {
      const defended = foe.units.length > 0;
      out.push([defended ? Math.ceil(inf / 2) : inf, defended ? 'infantry (half, rounded up)' : 'infantry units']);
      if (art) out.push([defended ? art : 2 * art, 'siege artillery']);
      if (L.br) out.push([L.br, leaderOf(L.id).name]);
      if (mine.includes('TM-042')) out.push([2 + (f.leaders.includes('gran_capitan') ? 1 : 0), ENG_CARD['TM-042']]);
      if (bt.immediate === 'TM-052') out.push([1, ENG_CARD['TM-052']]);
    } else {
      out.push([inf, 'infantry units']);
      if (L.br) out.push([L.br, leaderOf(L.id).name]);
      out.push([1, 'as the defender']);
      if (mine.includes('TM-042')) out.push([2 + (f.leaders.includes('gran_capitan') ? 1 : 0), ENG_CARD['TM-042']]);
      if (mine.includes('TM-044')) out.push([inf, ENG_CARD['TM-044']]);
    }
    return out;
  }
  const units = t.reg + t.mil + t.cav;
  out.push([units, units === 1 ? 'unit that fights' : 'units that fight']);
  if (L.br) out.push([L.br, leaderOf(L.id).name]);
  if (side === 'def' && !st.foreign_war) { out.push([1, 'as the defender']); if (bt.strategic) out.push([1, 'strategic space']); }
  if (bt.charge?.[side] && !theirs.includes('TM-042') && t.cav) out.push([chargeDice(t.cav), 'cavalry charge']);
  if (mine.includes('TM-042')) out.push([3 + (f.leaders.includes('gran_capitan') ? 1 : 0), ENG_CARD['TM-042']]);
  if (mine.includes('TM-043') && side === 'att') out.push([st.mover === 'muslim' && t.cav ? 6 : 4, ENG_CARD['TM-043']]);
  if (mine.includes('TM-044') && side === 'def') out.push([Math.ceil(units / 2), ENG_CARD['TM-044']]);
  return out;
}
function navalDice(st, side, f, fight) {
  const c = f.units.reduce((t, u) => { t[clsParts(u.cls).face === 'C' ? 1 : 0] += u.n; return t; }, [0, 0]), L = bestLeader(f.leaders), out = [];
  if (c[0]) out.push([2 * c[0], 'squadrons (two each)']);
  if (c[1]) out.push([c[1], 'corsairs (one each)']);
  if (L.br) out.push([L.br, leaderOf(L.id).name]);
  const arq = (fight.cards?.[side] || []).filter(x => x === 'TM-042').length;
  if (arq) out.push([3 * arq, ENG_CARD['TM-042']]);
  if (fight.extra?.[side]) out.push([fight.extra[side], 'from cards']);
  if (side === 'def' && spaceOf(st.to)) out.push([st.to === 'ragusa' ? 2 : 1, 'in port']);
  return out;
}
// both sides of the fight as they stand: { att, def }, each { player, name, powers, units, leaders, dice, roll, … }
function fightSides(st) {
  const who = (p) => PLAYER_LABEL[p] || (p ? powerName(p) : '');
  const names = (ps) => [...new Set(ps)].map(who).filter(Boolean).join(' + ');
  const att = { role: 'Attacker', name: who(st.mover), powers: st.powers || [], units: [], leaders: [] }, def = { role: 'Defender', name: '', powers: [], units: [], leaders: [] };
  const pack = (side, f) => Object.assign(side, { units: f.units, leaders: f.leaders });
  if (['piracy', 'ocean_piracy', 'nao_cargo', 'nao_voyage'].includes(st.kind)) {
    att.role = ['nao_cargo', 'nao_voyage'].includes(st.kind) ? 'Nao' : 'Pirate'; def.role = 'Target';
    if (st.kind === 'piracy') {
      const fl = st.power ? fleetName(st.power) : null;
      const ps = [...new Set(S.markers.filter(m => m.space === st.to && isShip(m) && commanderOf(unitPower(m)) === st.mover && (!fl || fleetName(unitPower(m)) === fl)).map(unitPower))];
      pack(att, forceAt(st.to, ps, true));
    } else {
      const m = S.markers.find(x => x.kind === 'nao' && x.id === st.nao);
      const n = naoOf(st.nao);
      att.lines = n ? [`Nao: crew ${n.crew}, piracy ${n.piracy}`] : []; if (m?.damaged) att.notes = ['damaged'];
    }
    def.name = who(st.target_player || st.target);
    if (st.target && st.target !== (st.target_player || st.target)) def.lines = [powerName(st.target)];
    if (st.defence) { def.roll = { dice: st.defence.dice, hits: st.defence.hits };
      const F = st.defence.from || {}; def.dice = [[F.in_zone, 'ships in the zone (two each)'], [F.ships, 'squadrons nearby'], [F.fortresses, 'fortresses nearby'], [F.order, 'Military Orders']].filter(x => x[0]); }
    if (st.roll) { att.roll = { dice: st.roll.dice, hits: st.roll.hits };
      if (st.roll.base != null) att.dice = [[st.roll.base, 'for the piracy'], [st.roll.rating, 'naval leader']].filter(x => x[0]); }
    return { att, def: st.target ? def : null };
  }
  if (st.kind === 'naval' || st.kind === 'ov_war') {
    const F = st.fight;
    if (F) {
      pack(att, forceAt(st.to, F.att_powers || st.powers || [], true)); pack(def, forceAt(st.to, F.def_powers || [F.def_power], true));
      def.name = who(F.def_player); def.powers = F.def_powers || [];
      const r = F.roll || {};
      ['att', 'def'].forEach(k => { const x = k === 'att' ? att : def;
        x.cards = F.cards?.[k] || [];
        if (r[k]) x.roll = { dice: r[k].dice, hits: r[k].hits, more: r[k].more };
        else x.dice = navalDice(st, k, x, F);
        if (F.winner) x.won = F.winner === k;
        const p = F.plan?.[k]; if (p && (p.ks || p.kc)) x.loses = [p.ks ? unitWords('spain|ns|S', p.ks) : '', p.kc ? unitWords('spain|ns|C', p.kc) : ''].filter(Boolean); });
    } else {
      const stacks = st.stacks?.length ? st.stacks.filter(x => x.to === st.to).flatMap(x => x.picks || []) : st.picks;
      pack(att, forceOf(stacks));
      const ps = [...new Set(S.markers.filter(m => m.space === st.to && isShip(m) && commanderOf(unitPower(m)) !== st.mover).map(unitPower))];
      const f = forceAt(st.to, ps, true); pack(def, f); def.role = 'Ships there'; def.powers = ps;
      def.name = names(ps.map(p => commanderOf(p) || p)) || '';
      if (!f.units.length) def.lines = ['no enemy ships'];
    }
    return { att, def };
  }
  const bt = st.battle;
  if (bt) {
    att.name = who(bt.att?.player) || att.name; att.powers = bt.att?.powers || att.powers; def.powers = bt.def?.powers || [];
    def.name = names((bt.def?.players || []).length ? bt.def.players : def.powers);
    if (st.maximilian) att.name = 'Maximilian';
    const all = forceAt(st.to, att.powers);
    if (st.kind === 'assault' || st.step === 'b_relief_ask') {     // only the formation chosen, as many as are left
      const f = forceOf(st.picks), left = Object.fromEntries(all.units.map(u => [u.cls, u.n]));
      pack(att, { units: f.units.map(u => ({ cls: u.cls, n: Math.min(u.n, left[u.cls] || 0) })).filter(u => u.n), leaders: f.leaders.filter(l => all.leaders.includes(l)) });
    } else pack(att, all);
    pack(def, forceAt(st.to, def.powers));
    const r = bt.roll || {}, lose = { att: 0, def: 0 };
    (st.loss_queue || []).forEach(x => { if (x.side in lose) lose[x.side] += Number(x.n) || 0; });
    ['att', 'def'].forEach(k => { const x = k === 'att' ? att : def, o = k === 'att' ? def : att;
      x.cards = bt.cards?.[k] || [];
      if (r[k] && !bt.no_battle) { const di = r.dice_info?.[k] || {}; x.roll = { dice: r[k].dice, hits: r[k].hits, src: di.src ?? r[k].src ?? 0, min: di.min || 5 }; }
      else if (!bt.winner) {
        x.dice = landDice(st, k, x, o, bt);
        const cav = tally(x, st.to).cav, asked = k === 'att' ? ['b_relief_ask', 'b_resp', 'b_charge_att'] : ['b_relief_ask', 'b_resp', 'b_charge_att', 'b_charge_def'];
        if (st.kind !== 'assault' && cav && !bt.charge?.[k] && asked.includes(st.step)) x.maybe = chargeDice(cav);
      }
      if (bt.winner && r[k]) x.won = bt.winner === k;
      if (lose[k]) x.loses = lose[k] === 1 ? ['1 unit'] : [`${lose[k]} units`]; });
  } else {
    pack(att, forceOf(st.picks));
    if (st.maximilian) att.name = 'Maximilian';
    const av = (st.avoiders || []).flatMap(a => a.powers || []);
    const ps = av.length ? av : [...new Set(S.markers.filter(m => m.space === st.to && (isLand(m) || (m.kind === 'leader' && !leaderOf(m.id)?.naval))).map(m => m.kind === 'unit' ? unitPower(m) : leaderPower(m)))]
      .filter(q => !(st.powers || []).includes(q) && commanderOf(q) !== st.mover);
    pack(def, forceAt(st.to, ps)); def.powers = ps; def.name = names(ps.map(p => commanderOf(p) || p));
    if (!av.length) def.role = 'In the space';
    if (['avoid', 'organized'].includes(st.step) && av.length && def.units.length) {
      const b0 = { strategic: typeNow(spaceOf(st.to) || {}) === 'strategic' && ps.some(q => commanderOf(q) && commanderOf(q) === commanderOf(controllerOf(st.to))) };
      att.dice = landDice(st, 'att', att, def, b0); def.dice = landDice(st, 'def', def, att, b0);
      att.ifFight = def.ifFight = true;
    }
    if (!def.units.length && !def.leaders.length) def.lines = ['nobody'];
  }
  return { att, def };
}
// the dice drawn, those that hit marked: 5 and 6 (only 6 against Favorable Terrain), and as many 4s as the rules let hit
function rollHtml(r) {
  const min = r.min || 5; let fours = min === 6 ? 0 : (r.src >= 2 ? 1 : 0) + (r.src >= 4 ? 1 : 0);
  const dice = (r.dice || []).map(v => ({ v, hit: v >= min || (v === 4 && fours-- > 0) })).sort((a, b) => b.hit - a.hit || b.v - a.v);
  return `<div class="tmb-dice">${dice.map(d => dieHtml(d.v, d.hit ? 'hit' : 'miss')).join('')}${r.more ? `<span class="tmb-note">+${r.more} Admiralty</span>` : ''}</div>
    <div class="tmb-hits">${r.hits === 1 ? `<b>${r.hits}</b> hit` : `<b>${r.hits}</b> hits`}</div>`;
}
function sideHtml(x, cls) {
  const dice = (x.dice || []).filter(d => d[0]), n = dice.reduce((t, d) => t + d[0], 0);
  const color = S.def.powers[(x.units[0] && clsParts(x.units[0].cls).power) || x.powers[0]]?.color || 'var(--line-strong)';
  return `<section class="tmb-side ${cls}${x.won === true ? ' won' : ''}" style="--side:${color}">
    <div class="tmb-role"><div>${ESC(x.role)}</div>${x.won === true ? '<div class="tmb-won">wins</div>' : ''}</div>
    <div class="tmb-name">${ESC(x.name || '')}</div>
    <ul class="tmb-force">${x.units.map(u => `<li>${unitName(u.cls, u.n)}</li>`).join('')}
      ${x.leaders.map(id => `<li class="tmb-leader">${ctrImg({ kind: 'leader', id }, 30)}<span>${ESC(leaderOf(id)?.name || id)}</span>${leaderOf(id)?.battle != null ? `<span class="tmb-br" title="Battle Rating">★${leaderOf(id).battle}</span>` : ''}</li>`).join('')}
      ${(x.lines || []).map(t => `<li>${ESC(t)}</li>`).join('')}${(x.notes || []).map(t => `<li class="tmb-note">${ESC(t)}</li>`).join('')}</ul>
    ${(x.cards || []).length ? `<div class="tmb-cards">${x.cards.map(c => `<div class="tmb-card" data-tmcard="${c}">${ESC(ENG_CARD[c] || c)}</div>`).join('')}</div>` : ''}
    ${x.roll ? rollHtml(x.roll) : ''}
    ${!x.roll && dice.length ? `<div class="tmb-count"><div class="tmb-n">${n}</div><div>${x.ifFight ? 'dice if you fight now' : n === 1 ? 'die' : 'dice'}</div></div>` : ''}
    ${dice.length ? `<ul class="tmb-from">${dice.map(([k, t]) => `<li><b>${k}</b><div>${ESC(t)}</div></li>`).join('')}${x.maybe ? `<li class="tmb-maybe"><b>+${x.maybe}</b><div>if the cavalry charges</div></li>` : ''}</ul>` : ''}
    ${x.loses ? `<div class="tmb-loses"><div>Loses</div>${x.loses.map(t => `<div><b>${ESC(t)}</b></div>`).join('')}</div>` : ''}
  </section>`;
}
// what is asked now, as one question anybody at the table understands
function fightQuestion(st, pend) {
  const to = ESC(placeName(st.to)), n = pend.n, sp = ESC(placeName(pend.space));
  const card = pend.card && !/^[a-z]/.test(pend.card) ? ESC(pend.card) : '';
  switch (st.step) {
    case 'rains': return st.transport ? 'Does anyone play Torrential Rains? It would stop the naval transport.' : 'Does anyone play Torrential Rains against this move?';
    case 'intercept': return `Do the units in ${sp} try to intercept before the enemy enters?`;
    case 'ambush': return 'The interception failed. Does anyone play Ambush?';
    case 'losses': return n === 1 ? 'The Plague takes a unit of those that intercept. Which one?' : `The Plague takes ${n} units of those that intercept. Which ones?`;
    case 'avoid': return st.refuge?.now ? `Avoid the battle, withdraw inside the walls of ${to}, or fight outside?` : `Fight in ${to}, or try to avoid the battle?`;
    case 'organized': return 'They could not avoid the battle. Does anyone play Organized Retreat?';
    case 'pursuit': return 'They avoided the battle. Does the attacker play Cavalry Pursuit?';
    case 'withdraw_ask': return `Withdraw inside the walls of ${to}, or fight outside?`;
    case 'after_withdraw': return 'The defenders are inside the walls. Go back, or move on?';
    case 'b_relief_ask': return 'Which of the besieged come out to fight?';
    case 'm_refuge': return 'Take refuge inside the walls, or fight in the field?';
    case 'b_resp': case 'a_resp': return 'Before the dice: does anyone play Nobles Return Home or Mercenary Militias?';
    case 'b_charge_att': return "Does the attacker's cavalry charge?";
    case 'b_charge_def': return "Does the defender's cavalry charge?";
    case 'b_catt': case 'a_catt': case 'n_catt': return 'Does the attacker play a Combat card?';
    case 'b_cdef': case 'a_cdef': case 'n_cdef': return 'Does the defender play a Combat card?';
    case 'b_cancel': case 'a_cancel': case 'n_cancel': return card ? `${card} was played. Does anyone cancel it?` : 'A Combat card was played. Does anyone cancel it?';
    case 'b_trade': case 'a_trade': return 'Holy War: does the Muslim player trade a unit for one of the enemy?';
    case 'b_after': return pend.first ? 'Surprise Attack rolled first. Does that side play Leadership before the enemy rolls?' : 'The dice are on the table. Does either side play Leadership?';
    case 'a_alhambra': return 'The dice are on the table. Does the Nasrid defender play The Alhambra of Granada, so that the attacker rolls again with three dice fewer?';
    case 'a_after': return pend.first ? 'Surprise Attack rolled first. Does that side play Leadership before the enemy rolls?' : 'The dice are on the table. Does anyone play a card before the losses?';
    case 'n_after': return 'The dice are on the table. Does anyone play Admiralty?';
    case 'n_board': return 'Before the naval combat: does anyone play Boarding and Capture?';
    case 'n_adm_before': return 'Before the dice: does anyone play Admiralty for the Nasrids?';
    case 'b_losses': case 'a_losses': return n === 1 ? 'Which unit is lost?' : `Which ${n} units are lost?`;
    case 'n_losses': case 'p_losses': return n === 1 ? 'Which squadron is lost?' : `Which ${n} squadrons are lost?`;
    case 'b_pursuit': return 'The battle is won. Does the winner play Cavalry Pursuit?';
    case 'b_retreat_ask': case 'n_retreat': return 'Where does the beaten side retreat?';
    case 'b_break_ask': return 'The siege is broken. Where does the besieger go?';
    case 'a_formation': return `Which units assault ${to}?`;
    case 'a_rains': return 'Does anyone play Torrential Rains? It would stop the assault.';
    case 'p_rains': case 'x_rains': return 'Does anyone play Torrential Rains? It would stop the piracy.';
    case 'a_control': return `${to} has fallen. Which power takes control?`;
    case 'a_sack': return `${to} has fallen. Does the attacker play Sack?`;
    case 'n_gather': return 'Have all the ships of this Naval Move been moved?';
    case 'n_place': return 'There are several naval combats. Where is the first?';
    case 'n_rains': return 'Does anyone play Torrential Rains against this Naval Move?';
    case 'n_intercept': return `Do the ships in ${sp} try to intercept?`;
    case 'n_fog_i': return 'The interception succeeded. Does anyone play Sea Fog?';
    case 'n_avoid': return 'Fight at sea, or try to avoid the battle?';
    case 'n_fog_a': return 'They could not avoid the battle. Does anyone play Sea Fog?';
    case 'n_order': return 'There are several enemies. Which one is fought first?';
    case 'p_awards': case 'x_awards': return n === 1 ? 'The pirates scored a hit. What do they take?' : `The pirates scored ${n} hits. What do they take?`;
    case 'x_keep': return 'The Nao carries more than it can hold. What does it keep?';
    case 'x_home': return 'Does the Nao return home now?';
    default: return ESC(ENG_STEP[st.step] || st.step);
  }
}
// the title: who does what, where (the place is a button: it shows it on the map)
function fightTitle(st) {
  const who = ESC(PLAYER_LABEL[st.mover] || st.mover), at = (id) => `<button type="button" class="tmb-place" data-tmb-focus="${ESC(id)}" title="Show it on the map">${ESC(placeName(id))}</button>`;
  const M = st.maximilian;
  const [icon, kind, what] = st.kind === 'ocean_piracy' ? ['☠', 'Nao piracy', `<b>${who}</b> raids <b>${ESC(PLAYER_LABEL[st.target] || st.target)}</b> in`]
    : st.kind === 'piracy' ? ['☠', 'Piracy', `<b>${who}</b> raids <b>${ESC(st.target === 'spain' ? 'Spain' : powerName(st.target))}</b> in`]
    : st.kind === 'nao_cargo' ? ['⚓', 'Cargo of a Nao', `A damaged Nao of <b>${who}</b> in`]
    : st.kind === 'nao_voyage' ? ['⚓', 'Naval move', `<b>${who}</b> sails to`]
    : st.kind === 'ov_war' ? ['⚓', 'Naval combat', `<b>${who}</b> fights the`]
    : st.kind === 'naval' ? ['⚓', st.fight ? 'Naval combat' : 'Naval move', st.outbreak ? 'War has broken out (9.4): the fleets meet in' : `<b>${who}</b> sails to`]
    : st.kind === 'assault' ? ['🏰', 'Assault', `<b>${who}</b> assaults`]
    : st.kind === 'foreign_war' ? ['⚔', 'Foreign War', `<b>${who}</b> fights the`]
    : M ? ['⚔', 'Field battle', M.mode === 'reconquer' ? 'Maximilian attacks the French in' : 'Maximilian relieves from the French siege']
    : ['⚔', st.battle ? 'Field battle' : 'Move against the enemy', `<b>${who}</b> attacks`];
  const from = st.from && st.from !== st.to && !st.outbreak && !M && ![ 'piracy', 'ocean_piracy', 'nao_cargo', 'foreign_war'].includes(st.kind);
  // what kind of place it is, and who besieges it, for a fight on land
  const sp = spaceOf(st.to), tags = [];
  if (sp && st.kind !== 'foreign_war') {
    const t = { key: 'Key', fortified: 'Fortified space', strategic: 'Strategic space' }[typeNow(sp)]; if (t) tags.push(t);
    if (S.markers.some(m => m.kind === 'status' && m.type === 'fortress' && m.space === st.to)) tags.push('Fortress');
    const by = [...new Set(siegeList().filter(([s]) => s === st.to).map(([, x]) => PLAYER_LABEL[x.besieger] || x.besieger))]; if (by.length) tags.push(`Besieged by ${by.map(ESC).join(' + ')}`);
  }
  return `<div class="tmb-kind"><span aria-hidden="true">${icon}</span><div>${kind}</div>${RULE_OF[st.step] ? `<div class="tmb-rule" title="${ESC(ENG_STEP[st.step] || '')}">§ ${RULE_OF[st.step]}</div>` : ''}</div>
    <div class="tmb-title"><span>${what}</span> ${at(st.to)}</div>
    ${from || tags.length ? `<div class="tmb-route">${from ? `<div>coming from</div><div>${at(st.from)}</div>` : ''}${tags.map(t => `<div class="tmb-tag">${t}</div>`).join('')}</div>` : ''}`;
}
function stagesHtml(st) {
  const list = STAGES[st.kind === 'naval' ? 'naval' : st.kind === 'assault' ? 'assault' : st.kind && !['foreign_war', 'maximilian'].includes(st.kind) ? '' : 'land'], k = STAGE_OF[st.step];
  return !list || k == null || st.kind === 'foreign_war' || st.kind === 'maximilian' || st.outbreak ? '' : `<ol class="tmb-stages">${list.map((t, i) => `<li class="${i < k ? 'done' : i === k ? 'now' : ''}"${i === k ? ' aria-current="step"' : ''}>${t}</li>`).join('')}</ol>`;
}
// 13.2, 13.3, 16.1: two dice plus the best leader who goes, +1 or −1 on land for more or fewer cavalry than the enemy; 9 or more
function oddsHtml(st, ask, picks) {
  const naval = ask[0] === 'n', units = (picks || []).filter(p => p.cls), imp = (S.game.game_variables || {}).tm_impulse || {}, cav = (ps) => ps.filter(p => p.cls && clsParts(p.cls).unit === 'cav').reduce((t, p) => t + p.n, 0);
  let ids = (picks || []).filter(p => p.item?.kind === 'leader').map(p => p.item.id), avoiding = ask === 'avoid' || ask === 'n_avoid';
  if (ask === 'n_avoid') {                                         // all the ships there go, with their leaders
    const a = (st.avoiders || [])[st.ai], ps = st.pending?.powers || a?.powers || [...new Set(S.markers.filter(m => m.space === st.to && isShip(m) && commanderOf(unitPower(m)) === (a?.player || a)).map(unitPower))];
    ids = forceAt(st.to, ps, true).leaders;
  } else if (!units.length && !(ask === 'avoid' && ids.length)) return '<span class="tmb-note">Choose who goes to see the odds.</span>';
  if (ask === 'avoid' && imp.turn === st.turn) {                    // 13.3: those that all lost a battle earlier in this impulse
    const lost = (imp.lost || []).filter(x => x.n === imp.n && x.space === st.to && (x.powers || []).some(q => (st.pending?.powers || []).includes(q))).reduce((t, x) => t + (Number(x.units) || 0), 0);
    const k = units.reduce((t, p) => t + p.n, 0);
    if (k && k <= lost) return '<div class="tmb-pct">100%</div><div>No roll: these units lost a battle earlier in this impulse.</div>';
  }
  const L = bestLeader(ids), mine = cav(units), theirs = cav(st.picks || []), c = naval ? 0 : Math.sign(mine - theirs), need = 9 - L.br - c;
  let ways = 0; for (let a = 1; a <= 6; a++) for (let b = 1; b <= 6; b++) if (a + b >= need) ways++;
  return `<div class="tmb-pct">${Math.round(ways / 36 * 100)}%</div><div>${avoiding ? 'to avoid it' : 'to intercept'}</div>
    <div class="tmb-note">two dice, 9 or more</div>${L.br ? `<div class="tmb-note">+${L.br} ${ESC(leaderOf(L.id).name)}</div>` : ''}${c > 0 ? '<div class="tmb-note">+1 more cavalry</div>' : c < 0 ? '<div class="tmb-note">−1 less cavalry</div>' : ''}`;
}
// The units more that a choice of losses costs when the counters cannot show what is left (5.3; engagement.dear_losses)
function dearText(dear, picks) {
  const key = (l) => JSON.stringify(Object.entries(l).filter(([, n]) => n).sort());
  const x = (dear || []).find(d => key(d.lost) === key(Object.fromEntries(picks.map(p => [p.cls, p.n]))));
  return x ? `⚠ These losses cost more units: the counters cannot show what would be left, so you also lose ${x.extra.map(e => `${unitWords(e.cls, e.n)} (${powerName(clsParts(e.cls).power)})`).join(', ')} (5.3). Another choice may cost less.` : '';
}
// The same for a field of an event's form, whose options are "space|class|k", or "class|k"
function evDearText(f, values) {
  const per = {};
  values.forEach(v => { const p = v.split('|').slice(0, -1), sid = p.length > 3 ? p.shift() : '', c = p.join('|'); (per[sid] ||= {})[c] = (per[sid][c] || 0) + 1; });
  return Object.entries(per).map(([sid, cs]) => dearText((f.dear || []).filter(d => (d.space || '') === sid), Object.entries(cs).map(([cls, n]) => ({ cls, n }))))
    .filter(Boolean).join(' ');
}
let _tmbOpen = {};   // the folds of the battle panel the reader opened, kept while the page redraws itself
// The odds of the fight being resolved, until its dice are thrown: asked once for each state of it
// Where the formation may go on after a withdrawal with the CP its impulse has left (13.4); left null: not known
export function onwardWith(list, left) { return left == null ? list : list.filter(x => x.cost == null || x.cost <= left); }
const ODDS_STEPS = /^(avoid|organized|withdraw_ask|b_(relief_ask|resp|trade|charge_att|charge_def|catt|cdef|cancel|resp_done)|a_(rains|resp|trade|catt|cdef|cancel)|n_(gather|avoid|order|board|catt|cdef|cancel|adm_before|adm_before_open))$/;
let _oddsNow = null;
function fightOddsNow(st, slot) {
  if (!slot) return;
  if (!ODDS_STEPS.test(st.step) || st.battle?.roll || st.fight?.roll) return;
  const fight = `${S.game.id}:${st.id}:${st.to}`, key = `${fight}:${st.step}:${S.game.sync_token || ''}:${JSON.stringify([st.battle?.cards, st.battle?.charge, st.fight?.cards])}`;
  const put = () => { const el = document.querySelector('#tm-engage [data-fight-odds]'); if (!el) return;
    const html = fightOddsHtml(_oddsNow.odds, oddsLook, /^n_(gather|avoid)/.test(engState()?.step) ? 'move' : /^(avoid|organized|withdraw_ask)$/.test(engState()?.step) ? 'open' : 'now', shellNarrow());
    if (el._odds !== html) { el._odds = html; el.innerHTML = html; }      // a row left open stays so while nothing changes
  };
  if (_oddsNow?.fight === fight && _oddsNow.odds) put();      // while the new figures come, the last ones of this fight
  if (_oddsNow?.key === key) return;
  _oddsNow = { fight, key, odds: _oddsNow?.fight === fight ? _oddsNow.odds : null };
  S.ctx.api.tmOdds(S.game.id).then(r => { if (_oddsNow?.key === key) { _oddsNow.odds = r?.odds || []; put(); } }).catch(() => {});
}
function renderEngage() {
  const box = askPanel('tm-engage', 'tm-engage');
  if (!box) return;
  const gv = S.game.game_variables || {}, st = engState(), mod = S.ctx.canEnable(), ro = S.ctx.readOnly();
  const on = (gv.tm_rules || {}).engagement !== false;   // on unless the moderator switched it off
  const enf = (gv.tm_rules || {}).enforce !== false;     // the rules enforced for the players (G3 "exige")
  const meP = S.ctx.faction();
  const cfgBtn = !ro && PLAYERS.includes(meP) ? `<button class="btn-ghost btn-sm" id="tm-win-cfg" title="Response cards management: when the response card windows of a move into the enemy and of a battle stop for you (private)">Response cards management ⚙</button> <button class="btn-ghost btn-sm" id="tm-cc-cfg" title="Combat cards management: when the Combat card step of your battles stops for you (private)">Combat cards management ⚔</button> <button class="btn-ghost btn-sm" id="tm-orders" title="Battle orders: decisions you give ahead of time (no interception, charge or not, a Combat card for your next battle...); the server answers for you when the moment comes (private)">Battle orders ⚡</button>` : '';
  box.classList.toggle('is-idle', !st);          // no fight under way: it only lists the sieges and what they ask
  if (!st) {
    // piracy and assaults are played only from the action menu, with an impulse's CP (owner, 14 Dec)
    box.innerHTML = '';
    // what is not of every impulse goes to the tools (a button in the boards' row), out of the map's way
    const tools = toolsHost() || box;
    let tb = document.getElementById('tm-tools-orders');
    if (!tb || !tools.contains(tb)) { tb?.remove(); tb = document.createElement('div'); tb.id = 'tm-tools-orders'; tools.prepend(tb); }
    tb.innerHTML = (cfgBtn ? `<div class="tm-tools-sec"><div class="tm-tools-t">Your response and Combat cards, and your orders ahead</div>
        <div class="text-muted text-xs">When CASTLE stops to ask you, and what it answers for you. Private.</div><div class="tm-tools-btns">${cfgBtn}</div></div>` : '')
      + (mod && !ro ? `<div class="tm-tools-sec text-xs"><details class="tm-mod-sw"><summary class="text-muted">⚙ Moderator switches${on && enf ? '' : ' <strong>(something is off)</strong>'}</summary>
      <label><input type="checkbox" id="tm-eng-on" ${on ? 'checked' : ''}> The server resolves moves into the enemy (interception, avoid battle, field battle: 13.1-14)</label><br>
      <label title="Refused for the players, never for the moderator: a move against the map, the formation, the Plague or a siege; acting outside one's impulse (except with a response card); spending more CP than the impulse has."><input type="checkbox" id="tm-enf-on" ${enf ? 'checked' : ''}> The server refuses moves and CP against the rules</label></details></div>` : '');
    tb.querySelector('#tm-win-cfg')?.addEventListener('click', () => openWindowConfig());
    tb.querySelector('#tm-cc-cfg')?.addEventListener('click', () => openCombatConfig());
    tb.querySelector('#tm-orders')?.addEventListener('click', () => openBattleOrders());
    renderSieges(box);
    renderPassage(box, tools);
    renderHolyWar(box);
    const setRule = (key) => async (e) => {
      try {
        await S.ctx.api.updateVariables(S.game.id, { game_variables: { tm_rules: Object.assign({}, gv.tm_rules || {}, { [key]: e.target.checked }) },
          base: { tm_rules: gv.tm_rules || null } }, S.ctx.faction());
        S.ctx.reload();
      } catch (err) { alert('Not saved: ' + err.message); }
    };
    tb.querySelector('#tm-eng-on')?.addEventListener('change', setRule('engagement'));
    tb.querySelector('#tm-enf-on')?.addEventListener('change', setRule('enforce'));
    return;
  }
  const me = S.ctx.faction(), pend = st.pending || {};
  pickDraftScope(`eng:${st.id}:${st.step}:${pend.ask || ''}:${pend.space || pend.zone || pend.from || ''}:${st.ci || 0}:${(st.waiting || []).join(',')}`);
  // An open card window does not say who it waits for (backend games/tm/windows.py):
  // ask the server, in private, whether I am asked (the moderator learns who is).
  if (st.hidden_wait) {
    const key = `${st.id}:${st.step}:${JSON.stringify(pend)}`;
    if (!_engMine || _engMine.key !== key) {
      _engMine = { key, asked: false, waiting: [] };
      S.ctx.api.tmEngagementMine(S.game.id, mod && !PLAYERS.includes(me) ? null : me)
        .then(r => { if (_engMine && _engMine.key === key) { Object.assign(_engMine, r); renderEngage(); } }).catch(() => {});
    }
  }
  const waiting = st.hidden_wait ? (_engMine.asked ? [me] : (_engMine.waiting || [])) : (st.waiting || []);
  // not asked (set to never, say) but watching: he may still play his card into the open window
  const onlyCard = !waiting.includes(me) && !!(st.hidden_wait && _engMine && _engMine.may_play) && PLAYERS.includes(me);
  const answerFor = waiting.includes(me) || onlyCard ? me : (mod ? waiting[0] : null);
  const ask = pend.ask || st.step;
  const sides = fightSides(st), label = (p) => ESC(PLAYER_LABEL[p] || p);
  const mine = answerFor === me && !ro;
  const btns = (...xs) => `<div class="tmb-btns">${xs.filter(Boolean).join(' ')}</div>`;
  const act = (cls, a, text, extra = '') => `<button class="btn-${cls}" data-eng="${a}"${extra}>${text}</button>`;
  const destSel = (list, title, none = '') => `<label class="tmb-field"><span>${title}</span> <select id="tm-eng-dest">${(list || []).map(x => `<option value="${x}">${ESC(placeName(x))}</option>`).join('') + (none && !(list || []).length ? `<option value="">${none}</option>` : '')}</select></label>`;
  const counter = (n) => `<div class="tmb-tally" data-tally="${n}"></div>`;
  let ctl = '';
  if (answerFor && !ro) {
    // a player in a card window: only the cards of it he holds and that are in play this turn (the server
    // says which, privately); the moderator answering for someone sees them all
    const cards = st.hidden_wait && answerFor === me && Array.isArray(_engMine.cards) ? _engMine.cards : (pend.cards || ENG_WINDOW_CARD[st.step]);
    if (['rains', 'ambush', 'organized', 'pursuit', 'b_resp', 'b_after', 'b_pursuit', 'b_cancel', 'a_rains', 'a_resp', 'a_alhambra', 'a_after', 'a_cancel', 'a_sack',
         'n_rains', 'n_fog_i', 'n_fog_a', 'n_board', 'n_adm_before', 'n_after', 'n_cancel', 'p_rains', 'x_rains'].includes(st.step)) {
      const formed = st.step === 'b_resp' || st.step === 'a_resp' ? ['TM-053', 'TM-061'] : [];      // these two are played from their own form
      if (onlyCard) ctl += `<div class="tmb-note">You are not asked in this window (Response cards management), but you may still play your card while it is open.</div>`;
      if (st.step === 'n_after') ctl += `<div class="tmb-form"><strong>Admiralty: 5 more dice</strong> <label class="tmb-radio"><input type="radio" name="tm-adm" value="att" checked> <span>for the attacker</span></label> <label class="tmb-radio"><input type="radio" name="tm-adm" value="def"> <span>for the defender</span></label></div>`;
      if (st.step === 'n_adm_before' && pend.kemal && (cards || []).length) ctl += `<div class="tmb-form"><label class="tmb-radio"><input type="checkbox" id="tm-adm-kemal" checked> <span>Kemal Reis joins (lent to the Nasrid for the rest of the turn)</span></label></div>`;
      if (st.step === 'n_board' && (cards || []).length) ctl += `<label class="tmb-field"><span>Capture</span> <select id="tm-board-cls">${(_engMine?.board || []).map(x => `<option value="${ESC(x.cls)}">${ESC(x.label)}</option>`).join('')}</select></label>`;
      if ((st.step === 'b_after' || st.step === 'a_after') && (cards || []).includes('TM-051')) ctl += `<div class="tmb-form"><strong>Leadership</strong> <label class="tmb-radio"><input type="radio" name="tm-lead" value="reroll" checked> <span>Roll again the dice that missed (hit on 5-6)</span></label>
        <label class="tmb-radio"><input type="radio" name="tm-lead" value="leader"> <span>Add a leader's Battle Rating + 1 hits; the leader leaves the game</span></label>
        <select id="tm-lead-id" aria-label="Leader">${(st.battle?.att?.player === answerFor ? sides.att : sides.def).leaders.filter(id => ownLeader(id, answerFor)).map(id => `<option value="${id}">${ESC(leaderOf(id)?.name || id)}</option>`).join('')}</select></div>`;      // his own side's
      if (formed.length && (cards || []).length) ctl += respForm(st, cards, answerFor);
      const plays = (cards || []).filter(c => !formed.includes(c)).map(c => `<button class="btn-primary" data-eng="card" data-nid="${c}" data-tmcard="${c}">Play ${ESC(ENG_CARD[c] || c)}</button>`);
      if (mine && !onlyCard && !(cards || []).length) ctl += '<div class="tmb-note">You hold no card for this.</div>';
      ctl += btns(...plays, onlyCard ? '' : act((cards || []).length ? 'secondary' : 'primary', 'pass', 'Pass'));
    } else if (ask === 'trade') {      // the units to trade are chosen below (renderHolyWar)
      ctl = btns(act('secondary', 'pass', 'No trade'));
    } else if (ask === 'intercept') {
      // more than one formation there (5.1): nothing chosen beforehand, and why
      ctl = `<div class="tmb-lbl">Who goes from ${ESC(placeName(pend.space))}</div>${picksEditor(pend.avail, 'eng', !pend.too_many)}
        ${pend.too_many ? `<div class="tmb-note">All together they are not one formation: ${ESC(pend.too_many)}</div>` : ''}
        <div class="tmb-odds" data-odds></div>${btns(act('primary', 'intercept', 'Try to intercept'), act('secondary', 'decline', 'Do not intercept'))}
        ${(pend.others || []).length ? `<div class="tmb-note">You choose the order of your attempts (13.2).</div>${btns(...pend.others.map(x => act('ghost', 'first', `First the units in ${ESC(placeName(x))}`, ` data-space="${ESC(x)}"`)))}` : ''}`;
    } else if (ask === 'avoid') {
      const can = (pend.destinations || []).length, ref = st.refuge;      // ref: whether they may withdraw inside instead (13.4)
      ctl = can ? `<div class="tmb-lbl">Who leaves</div>${picksEditor(pend.avail, 'eng')}${destSel(pend.destinations, 'They go to')}${Object.entries(pend.shut || {}).map(([s, qs]) =>
          `<div class="tmb-note">${ESC(placeName(s))} is closed to the units of ${ESC(qs.map(powerName).join(', '))} (13.3)</div>`).join('')}<div class="tmb-odds" data-odds></div>`
        : '<div class="tmb-note">There is no legal space to go to.</div>';
      const inside = ref?.units === 1 ? 'Withdraw inside with the unit' : `Withdraw inside with all ${ref?.units} units`;
      if (ref?.now) ctl += `${can ? '<div class="tmb-note">If the attempt fails, or only some of them leave, those who are left may still withdraw inside.</div>' : ''}<div class="tmb-note">Inside nobody rolls dice now, but the enemy may lay siege.</div>`;
      else if (ref && ref.units > 4) ctl += '<div class="tmb-note">Only four units or fewer may withdraw inside (13.4): if some of them leave first, those who are left still may.</div>';
      ctl += btns(can ? act('primary', 'avoid', 'Try to avoid the battle') : '',
        ...(ref?.now ? [act(can ? 'secondary' : 'primary', 'withdraw', inside), act('ghost', 'stay', 'Stay outside and fight')]
          : [act(can ? 'secondary' : 'primary', 'decline', ref && ref.units <= 4 ? 'Do not avoid the battle' : 'Stay and fight')]));
    } else if (ask === 'withdraw') {
      ctl = `<div class="tmb-note">Inside nobody rolls dice now, but the enemy may lay siege.</div>${btns(act('primary', 'withdraw', pend.units === 1 ? 'Withdraw inside with the unit' : `Withdraw inside with all ${pend.units} units`), act('secondary', 'stay', 'Stay and fight'))}`;
    } else if (ask === 'after_withdraw') {
      // the server's list; a sequence opened before it was sent: every neighbour, and the server checks
      const near = pend.onward || S.def.edges.filter(e => e.a === st.to || e.b === st.to).map(e => ({ to: e.a === st.to ? e.b : e.a }));
      const onward = onwardWith(near, enforced() && !freeEdit() ? moveLeft() : null);
      ctl = `<div class="tmb-note">${pend.inside} inside, ${pend.outside} of yours outside: not enough for a siege.</div>
        ${pend.back === false ? '' : btns(act('primary', 'back', `Go back to ${ESC(placeName(st.from))}`))}
        ${onward.length ? `<label class="tmb-field"><span>Or move on to</span> <select id="tm-eng-dest">${onward.map(x => `<option value="${x.to}">${ESC(placeName(x.to))}${x.cost != null ? ` (${x.cost} CP)` : ''}</option>`).join('')}</select></label>
          ${btns(act('secondary', 'on', 'Move on there'))}` : `<div class="tmb-note">${near.length ? 'No CP left in this impulse to move on (13.4).' : 'There is no space to move on to.'}</div>`}
        ${pend.back === false ? btns(act('danger', 'back', 'No legal way back: lose the formation', ' title="14.1: a retreat only to a space you or an ally control, free of enemies, unrest and Plague, and never by sea"')) : ''}`;
    } else if (ask === 'control') {
      ctl = btns(...(pend.powers || []).map(x => act('primary', 'control', ESC(x.label), ` data-power="${ESC(x.value)}"`)));
    } else if (ask === 'charge') {
      const f = pend.side === 'def' ? sides.def : sides.att, k = chargeDice(tally(f, st.to).cav);
      ctl = `<div class="tmb-note">${k === 1 ? 'A charge rolls 1 more die, but the first unit lost must then be cavalry.' : `A charge rolls ${k} more dice, but the first unit lost must then be cavalry.`}</div>
        ${btns(act('primary', 'charge', 'Charge'), act('secondary', 'no_charge', 'No charge'))}`;
    } else if (ask === 'combat') {
      if (st.kind === 'assault' && pend.side === 'def') {
        const cav = {};
        S.markers.filter(m => m.kind === 'unit' && m.space === st.to && cat(m.ctype)?.unit === 'cav' && playerOf(cat(m.ctype)?.power) === me)
          .forEach(m => { const pw = cat(m.ctype).power; cav[pw] = (cav[pw] || 0) + (Number(m.v) || 0); });
        Object.entries(cav).forEach(([pw, n]) => { ctl += `<div class="tmb-note">🐎 Your ${n} ${ESC(powerName(pw))} cavalry inside roll no dice in the assault: <button class="btn-ghost btn-sm" data-dismount="${ESC(pw)}" data-n="${n}">Dismount them</button> (they become regulars, for good; 15.1 step 4)</div>`; });
      }
      // a player: only the cards he holds (the server says which, in private); the moderator: them all
      const ccs = st.hidden_wait && answerFor === me && Array.isArray(_engMine.cards) ? _engMine.cards : (pend.cards || []);
      ctl += `${ccs.length ? '' : '<div class="tmb-note">You hold no Combat card for this.</div>'}
        ${btns(...ccs.map(c => `<button class="btn-primary" data-eng="combat" data-nid="${c}" data-tmcard="${c}">Play ${ESC(ENG_CARD[c] || c)}</button>`), act(ccs.length ? 'secondary' : 'primary', 'done', 'No more Combat cards'))}`;
    } else if (ask === 'losses') {
      // 14 step 8 / 15.1 step 8, in words, from the server (which refuses any other choice)
      const avail = (pend.avail || []).filter(p => p.cls);
      ctl = `${(pend.rules || []).length ? `<ul class="tm-loss-rules">${pend.rules.map(r => `<li>${ESC(r)}</li>`).join('')}</ul>`
        : (pend.first_cav ? '<div class="tmb-note">The first loss is a cavalry unit: your side charged.</div>' : '')}
        ${picksEditor(avail, 'eng', false)}${counter(Math.min(pend.n, avail.reduce((t, p) => t + p.n, 0)))}<div class="tmb-note" data-dear role="status"></div>${btns(act('primary', 'losses', 'Take these losses'))}`;
    } else if (ask === 'retreat') {
      // 14.1: each space is closed to some of the powers here: with none for them all outside, those are lost
      const noneFits = (pend.destinations || []).length > 0 && pend.destinations.every(s => ((pend.shut || {})[s] || []).length);
      // closed to every unit here: those left outside are lost, so the leaders go inside unless unticked
      const own = [...new Set((pend.avail || []).filter(p => p.cls).map(p => p.cls.split('|')[0]))];
      const lostOut = !(pend.destinations || []).length || (own.length > 0 && pend.destinations.every(s => own.every(q => ((pend.shut || {})[s] || []).includes(q))));
      if (pend.split) {      // 15.2: a relief force beaten: how its player shares out the losses says who is left where
        const list = Object.entries(pend.split);
        ctl = `<div class="tmb-note">The relief force is beaten (15.2). You share out the losses as you see fit between the besieged and the relief force: say how many of the units left were inside and go back in. The others retreat; if none of the relief force is left, its leaders are captured.</div>
          <div class="tmb-lbl">Back into the fortification</div>${picksEditor(list.map(([cls, [lo, hi]]) => ({ cls, n: hi, least: lo })), 'engin', false)}
          ${list.map(([cls, [lo, hi]]) => lo ? `<div class="tmb-note">At least ${lo} of the ${ESC(unitWords(cls, hi))} (${ESC(powerName(clsParts(cls).power))}) go back in: the relief force had no more to lose.</div>` : '').join('')}
          ${destSel(pend.destinations, 'The rest retreat to')}${shutNotes(pend)}${btns(act('primary', 'retreat', 'Retreat'))}`;
      } else ctl = `${(pend.powers || []).length ? `<div class="tmb-note">Each owner decides for their own pieces, here: ${ESC(pend.powers.map(powerName).join(', '))}. The pieces left outside all go to one space.</div>` : ''}
        ${pend.relief ? '<div class="tmb-note">The relief force lost on equal hits (15.2): choose who goes inside.</div>' : ''}
        ${pend.inside_max ? `<div class="tmb-lbl">Into the fortification (up to ${pend.inside_max})</div>${picksEditor((pend.avail || []).filter(p => p.cls), 'engin', false)}` : ''}
        ${(pend.inside_max || pend.leaders_in) && (pend.avail || []).some(p => p.item) ? `<div class="tmb-lbl">Leaders who go inside (any number)</div>${picksEditor(pend.avail.filter(p => p.item), 'englead', lostOut)}` : ''}
        ${destSel(pend.destinations, pend.inside_max ? 'The rest retreat to' : 'Retreat to', '(no legal space: eliminated)')}
        ${shutNotes(pend)}
        ${noneFits ? NONE_FITS : ''}
        ${pend.again ? '<div class="tmb-note">The space chosen does not suit all the units left outside: choose one that does (14.1).</div>' : ''}
        ${btns(act('primary', 'retreat', 'Retreat'))}`;
    } else if (ask === 'x_keep') {
      ctl = `<div class="tmb-note">${pend.keep === 1 ? 'It holds 1 resource; the rest are discarded.' : `It holds ${pend.keep} resources; the rest are discarded.`}</div><div class="tmb-picks" id="tm-keep-list">…</div>
        ${btns(act('primary', 'keep', 'Keep these'))}`;
      S.ctx.api.getStoredLoot(S.game.id, answerFor).then(rows => {     // names: only the pirate sees them
        const el = document.getElementById('tm-keep-list'); if (!el) return;
        el.innerHTML = (pend.ids || []).map(id => { const r = (rows || []).find(x => x.id === id);
          return `<label class="tmb-pick"><input type="checkbox" data-keep="${id}"> <span class="tmb-un">${ESC(r?.card?.name || r?.card_name || ('resource #' + id))}</span></label>`; }).join('');
      }).catch(() => {});
    } else if (ask === 'x_home') {
      ctl = `<div class="tmb-note">${pend.gone ? `Its resources go to your Warehouse (revealed), but the Nao of ${ESC(pend.gone)} comes only with its explorer's event: once home, it leaves the game for good (16.7). Or it stays in the Ocean Zone.` : 'Its resources go to your Warehouse (revealed) and the Nao to the Turn Track, or it stays in the Ocean Zone.'}</div>
        ${btns(act('primary', 'home', 'Return home'), act('secondary', 'stay', 'Stay at sea'))}`;
    } else if (ask === 'p_awards' || ask === 'x_awards') {
      const caps = pend.caps || {}, NAME = { ship: 'Naval units of yours eliminated', card: 'Cards drawn at random from your hand', vp: 'VP for the pirate', order: 'Military Orders removed', resource: 'Resources from your settlements' };
      const total = Math.min(pend.n, ['ship', 'card', 'resource', 'vp', 'order'].reduce((t, a) => t + (caps[a] || 0), 0));
      ctl = `<div class="tmb-note">Share the hits as equally as possible among what the pirate can take: nothing a second time until each has been given once.</div>
        <div class="tmb-picks">${['ship', 'card', 'resource', 'vp', 'order'].filter(a => caps[a] > 0).map(a => `<div class="tmb-pick"><div><div class="tmb-un">${NAME[a]}</div><div class="tmb-pw">(max ${caps[a]})</div></div>${stepper(caps[a], PICK_DRAFT['aw|' + a] ?? 0, `data-aw="${a}" data-draft="aw|${a}"`)}</div>`).join('')}</div>
        ${counter(total)}
        ${(pend.colonies || []).length ? `<div class="tmb-lbl">Your fortress lets you choose the settlements that pay</div><div class="tmb-picks">${pend.colonies.map(c => `<label class="tmb-pick"><input type="checkbox" data-awc="${c}"> <span class="tmb-un">${ESC(placeName(c))}</span></label>`).join('')}</div>` : ''}
        ${caps.ship > 0 ? `<div class="tmb-lbl">Which naval units, if any</div><div class="tmb-picks">${(pend.ships || []).map((x, i) => `<div class="tmb-pick"><div>${unitName(x.cls, x.n)}<div class="tmb-pw">${ESC(placeName(x.space))}</div></div>${stepper(x.n, PICK_DRAFT['aws|' + i] ?? 0, `data-aws="${i}" data-draft="aws|${i}"`)}</div>`).join('')}</div>` : ''}
        ${btns(act('primary', 'awards', 'Give these'))}`;
    } else if (ask === 'n_intercept') {
      ctl = `<div class="tmb-lbl">Who goes from ${ESC(placeName(pend.space))}</div>${picksEditor(pend.avail, 'eng')}
        <div class="tmb-odds" data-odds></div>${btns(act('primary', 'intercept', 'Try to intercept'), act('secondary', 'decline', 'Do not intercept'))}
        ${(pend.others || []).length ? `<div class="tmb-note">You choose the order of your attempts (16.1 step 4).</div>${btns(...pend.others.map(x => act('ghost', 'first', `First the ships in ${ESC(placeName(x))}`, ` data-space="${ESC(x)}"`)))}` : ''}`;
    } else if (ask === 'n_avoid') {
      const can = (pend.destinations || []).length;
      ctl = can ? `<div class="tmb-note">All your ships there go, with their leaders.</div>${destSel(pend.destinations, 'They go to')}<div class="tmb-odds" data-odds></div>` : '<div class="tmb-note">There is no place to go to.</div>';
      ctl += btns(can ? act('primary', 'avoid', 'Try to avoid the battle') : '', act(can ? 'secondary' : 'primary', 'decline', 'Stay and fight'));
    } else if (ask === 'n_gather') {
      ctl = `<ul class="tmb-moves">${(st.stacks || []).map(x => `<li>${(x.picks || []).filter(p => p.cls).map(p => `<div>${unitName(p.cls, p.n)}</div>`).join('')}<div class="tmb-pw">${ESC(placeName(x.from))} → ${ESC(placeName(x.to))}</div></li>`).join('')}</ul>
        <div class="tmb-note">All the moves of one Naval Move are made together: move your other ships of the same navy on the map now, at no further CP, and then have it resolved.</div>
        ${btns(act('primary', 'resolve', 'Resolve the Naval Move'))}`;
    } else if (ask === 'n_place') {
      ctl = `<label class="tmb-field"><span>First combat</span> <select id="tm-eng-place">${(pend.options || []).map(x => `<option value="${x.to}">${ESC(placeName(x.to))} (${(x.against || []).map(q => ESC(powerName(q))).join(', ')})</option>`).join('')}</select></label>
        ${btns(act('primary', 'place', 'Fight here first'))}`;
    } else if (ask === 'n_order') {
      ctl = `<label class="tmb-field"><span>First enemy</span> <select id="tm-eng-pw">${(pend.options || []).map(x => `<option value="${x}">${ESC(powerName(x))}</option>`).join('')}</select></label>
        ${btns(act('primary', 'order', 'Fight this one first'))}`;
    } else if (ask === 'n_losses') {
      ctl = `${picksEditor(pend.avail, 'eng', false)}${counter(pend.n)}${btns(act('primary', 'losses', 'Take these losses'))}`;
    } else if (ask === 'n_retreat') {
      ctl = `${destSel(pend.destinations, 'Retreat to')}${btns(act('primary', 'retreat', 'Retreat'))}`;
    } else if (ask === 'relief') {
      ctl = `<div class="tmb-note">Those inside that join fight with the relief force and may be lost; those held back neither roll nor suffer, and stay inside.</div>${picksEditor(pend.avail, 'eng')}
        ${btns(act('primary', 'relief', 'Join the battle with these'))}`;
    } else if (ask === 'formation') {     // 15.1: another player's card, his own units
      ctl = `<div class="tmb-lbl">Which units assault</div>${picksEditor(pend.avail, 'eng', false)}
        <div class="tmb-note">The assault costs you nothing: another player's card starts it. All together the besieging units are not one formation: ${ESC(pend.too_many)}</div>
        <div data-assault-odds></div>${btns(act('primary', 'formation', 'Assault with these'))}`;
    } else if (ask === 'm_refuge') {
      ctl = `<div class="tmb-note">Maximilian attacks ${ESC(placeName(st.to))} with ${(st.picks || []).filter(p => p.cls).reduce((t, p) => t + p.n, 0)} independent units. With your ${pend.n} unit${pend.n === 1 ? '' : 's'} you may take refuge inside the fortifications (he assaults at once, and again each impulse of the event's player while he outnumbers you) or fight him in a field battle (20.7).</div>
        ${btns(act('primary', 'refuge', 'Take refuge inside'), act('secondary', 'field', 'Fight in the field'))}`;
    } else if (ask === 'break') {
      ctl = `${destSel(pend.destinations, 'Leave for', '(no legal space: eliminated)')}${shutNotes(pend)}${pend.shut ? NONE_FITS : ''}${btns(act('primary', 'break', 'Leave'))}`;
    }
  }
  // a question left to a garrison nobody plays (a game saved before the server answered it): anyone may set it going again
  const orphan = !ro && !st.hidden_wait && waiting.length && !waiting.some(p => PLAYERS.includes(p));
  if (orphan) ctl = `<div class="tmb-note">Nobody plays this garrison: the server answers for it.</div>${btns(act('primary', 'resume', 'Go on'))}`;
  // of whom it is asked; an open card window does not say it (only the moderator is told, below)
  const whose = orphan ? '' : mine ? (onlyCard ? 'You may play a card' : 'Your decision') : st.hidden_wait ? 'Waiting for a possible card (who is not shown)'
    : waiting.length ? `Waiting for ${waiting.map(label).join(', ')}` : '';
  // the moderator's own: who is asked, the answer in a player's place, closing the sequence. Folded, never among a player's answers
  const forOther = !!ctl && !orphan && answerFor !== me, opened = (k, def) => (k in _tmbOpen ? _tmbOpen[k] : def) ? ' open' : '';
  const modBox = mod && !ro ? `<details class="tmb-fold tmb-mod" data-fold="mod"${opened('mod', forOther && !PLAYERS.includes(me))}><summary>⚙ Moderator</summary>
      ${st.hidden_wait && waiting.length && !mine ? `<div class="tmb-note">Waiting for ${waiting.map(label).join(', ')} (only you see who)</div>` : ''}
      ${forOther ? `<div class="tmb-lbl">Answer for ${label(answerFor)}</div>${ctl}` : ''}
      <div class="tmb-btns tmb-btns-mod"><button class="btn-ghost btn-sm" data-eng="close" title="Close the sequence; the map stays as it is">Close the sequence by hand</button></div></details>` : '';
  const cfgBox = cfgBtn ? `<details class="tmb-fold" data-fold="cfg"${opened('cfg', false)}><summary>🃏 When CASTLE stops to ask you (private)</summary><div class="tmb-cfg">${cfgBtn}</div></details>` : '';
  box.innerHTML = `<div class="tmb${mine ? ' tmb-mine' : ''}" data-q="${ESC(st.q || '')}">
    <header class="tmb-head">${fightTitle(st)}${stagesHtml(st)}</header>
    <div class="tmb-ask">${whose ? `<div class="tmb-whose">${whose}</div>` : ''}<div class="tmb-q">${fightQuestion(st, pend)}</div></div>
    <div class="tmb-sides${sides.def ? '' : ' one'}">${sideHtml(sides.att, 'att')}${sides.def ? sideHtml(sides.def, 'def') : ''}</div>
    <div class="tmb-fight-odds" data-fight-odds></div>
    ${ctl && !forOther ? `<div class="tmb-answer">${ctl}</div>` : ''}
    <div id="tm-eng-msg" class="tm-msg" role="alert"></div>${modBox}${cfgBox}</div>`;
  box.querySelectorAll('details[data-fold]').forEach(d => d.addEventListener('toggle', () => { _tmbOpen[d.dataset.fold] = d.open; }));
  box.querySelectorAll('[data-tmb-focus]').forEach(b => b.addEventListener('click', () => {
    showTab('map'); tmScrollTo(document.getElementById('tm-board-canvas')); S.ctrl?.select(b.dataset.tmbFocus); S.ctrl?.focus(b.dataset.tmbFocus);      // marked, and in the middle when the map is zoomed in
  }));
  const live = () => {      // the odds and the count follow what is chosen
    const o = box.querySelector('[data-odds]'); if (o) o.innerHTML = oddsHtml(st, ask, ask === 'n_avoid' ? null : readPicks(box, pend.avail, 'eng'));
    const t = box.querySelector('[data-tally]');
    if (t) { const n = +t.dataset.tally, k = [...box.querySelectorAll('.tmb input[type="number"][data-eng], .tmb input[type="number"][data-aw]')].reduce((x, i) => x + (parseInt(i.value, 10) || 0), 0);
      t.textContent = `${k} of ${n} chosen`; t.classList.toggle('ok', k === n); }
    const more = box.querySelector('[data-dear]');      // 5.3: what this choice costs beyond the hits, known before it is made
    if (more) more.textContent = dearText(pend.dear, readPicks(box, (pend.avail || []).filter(p => p.cls), 'eng'));
    const mm = box.querySelector('[data-mmdear]');
    if (mm) mm.textContent = dearText(_engMine?.switch_dear, mmFoes(box));
  };
  live(); box.querySelector('.tmb').addEventListener('input', live);
  if (ask === 'formation' && answerFor && !ro) liveAssaultOdds(box.querySelector('.tmb'), () => ({ space: st.to, picks: readPicks(box, pend.avail, 'eng'), card: st.battle.immediate }), answerFor, fitPicks(box, pend.avail, 'eng'));
  fightOddsNow(st, box.querySelector('[data-fight-odds]'));
  box.querySelector('#tm-win-cfg')?.addEventListener('click', () => openWindowConfig());
  box.querySelector('#tm-cc-cfg')?.addEventListener('click', () => openCombatConfig());
  box.querySelector('#tm-orders')?.addEventListener('click', () => openBattleOrders());
  renderSieges(box);
  renderPassage(box);
  box.querySelectorAll('[data-dismount]').forEach(b => b.addEventListener('click', async () => {
    const pw = b.dataset.dismount, n = parseInt(b.dataset.n, 10) || 0;
    if (!n || !confirm(`Dismount your ${n} ${powerName(pw)} cavalry in ${placeName(st.to)}? They become regulars for good (15.1 step 4).`)) return;
    b.disabled = true;
    try { await S.ctx.api.tmDismount(S.game.id, { space: st.to, power: pw, n }, S.ctx.faction()); S.ctx.reload(); }
    catch (e) { alert('Not dismounted: ' + e.message); b.disabled = false; }
  }));
  box.querySelectorAll('button[data-eng]').forEach(b => b.addEventListener('click', async () => {      // the steppers of the units carry data-eng too
    const a = b.dataset.eng, dest = box.querySelector('#tm-eng-dest')?.value || null;
    let body = { action: a, data: {} };
    if (a === 'card') {
      body.data.nid = b.dataset.nid;
      if (st.step === 'n_adm_before' && pend.kemal) body.data.kemal = !!box.querySelector('#tm-adm-kemal')?.checked;
      if (st.step === 'n_board') body.data.cls = box.querySelector('#tm-board-cls')?.value;
      if (st.step === 'n_after') body.data.side = box.querySelector('input[name="tm-adm"]:checked')?.value;
      if (b.dataset.nid === 'TM-051') { body.data.option = box.querySelector('input[name="tm-lead"]:checked')?.value; body.data.leader = box.querySelector('#tm-lead-id')?.value; }
      if (st.step === 'b_resp' || st.step === 'a_resp') Object.assign(body.data, respData(box, st, b.dataset.nid));
    } else if (a === 'intercept') body.data.picks = readPicks(box, pend.avail, 'eng');
    else if (a === 'avoid') { body.data.picks = readPicks(box, pend.avail, 'eng'); body.data.to = dest; }
    else if (a === 'combat') { body = { action: 'card', data: { nid: b.dataset.nid } }; }
    else if (a === 'losses') body.data.picks = readPicks(box, (pend.avail || []).filter(p => p.cls), 'eng');
    else if (a === 'retreat') { body.data.to = dest; body.data.inside = readPicks(box, pend.split ? Object.entries(pend.split).map(([cls, [, hi]]) => ({ cls, n: hi })) : (pend.avail || []).filter(p => p.cls), 'engin');
      if (pend.inside_max || pend.leaders_in) body.data.leaders = readPicks(box, (pend.avail || []).filter(p => p.item), 'englead').map(p => p.item.id); }
    else if (a === 'break') body.data.to = dest;
    else if (a === 'relief' || a === 'formation') body.data.picks = readPicks(box, pend.avail, 'eng');
    else if (a === 'on') body.data.to = dest;
    else if (a === 'control') body.data.power = b.dataset.power;
    else if (a === 'first') body.data.space = b.dataset.space;
    else if (a === 'order') body.data.power = box.querySelector('#tm-eng-pw')?.value;
    else if (a === 'place') body.data.to = box.querySelector('#tm-eng-place')?.value;
    else if (a === 'awards') {
      body.data.choice = {}; box.querySelectorAll('[data-aw]').forEach(i => { body.data.choice[i.dataset.aw] = parseInt(i.value, 10) || 0; });
      body.data.ships = (pend.ships || []).map((x, i) => ({ space: x.space, cls: x.cls, n: parseInt(box.querySelector(`[data-aws="${i}"]`)?.value, 10) || 0 })).filter(x => x.n);
      body.data.colonies = [...box.querySelectorAll('[data-awc]:checked')].map(i => i.dataset.awc);
    }
    else if (a === 'keep') body.data.keep = [...box.querySelectorAll('[data-keep]:checked')].map(i => parseInt(i.dataset.keep, 10));
    if ((a === 'on' || (a === 'back' && pend.back === false)) && S.ctx.confirmIrreversible
        && !(await S.ctx.confirmIrreversible(a === 'on' ? `Move on from ${placeName(st.to)} to ${placeName(dest)}`
          : `No legal way back from ${placeName(st.to)}: the units are eliminated and the leaders captured (14.1)`))) return;
    if (a === 'close' && !confirm('Close this sequence? The map stays as it is now.')) return;
    b.disabled = true;
    if (st.q) body.q = st.q;      // the question it answers: a second click does not answer the next one
    try {
      await S.ctx.api.tmEngagement(S.game.id, body, a === 'close' || a === 'resume' ? null : answerFor);
      S.ctx.reload();
    } catch (e) {
      const m = document.getElementById('tm-eng-msg'); if (m) m.textContent = onlyLost('Not done: ' + e.message);
      b.disabled = false;
    }
  }));
  renderHolyWar(box);
}
// TM-079 Holy War (backend games/tm/holy_war.py): in the impulse of the card, one
// Muslim unit traded for an opposing one of the same type, before or after a combat.
function holyWarDue() {
  const gv = S.game.game_variables || {};
  const imp = gv.tm_impulse || {}, st = gv.tm_engagement || {};
  const last = [...(imp.log || [])].reverse().find(liveImpulse);
  return imp.turn === S.game.current_turn && last && last.player === 'muslim' && (last.grants || {}).holy_war
    && st.battle && st.turn === S.game.current_turn && !st.holy_war;
}
function renderHolyWar(box) {
  const me = S.ctx.faction(), mod = S.ctx.canEnable();
  if (!box || S.ctx.readOnly() || !(me === 'muslim' || mod) || !holyWarDue()) return;
  S.ctx.api.tmHolyWar(S.game.id).then(r => {
    const o = r && r.offer;
    if (!o || !document.body.contains(box) || box.querySelector('#tm-hw')) return;
    const row = document.createElement('div'); row.id = 'tm-hw'; row.className = 'tm-row text-xs';
    const opt = (u) => `<option value="${ESC(u.cls)}" data-cat="${u.cat}">${ESC(clsShort(u.cls, u.n))}</option>`;
    row.innerHTML = `<span>☪ <strong>Holy War</strong> in ${ESC(o.place)} (${o.when === 'after' ? 'after' : 'before'} the combat): eliminate your
      <select id="tm-hw-own">${o.mine.map(opt).join('')}</select> and their <select id="tm-hw-their">${o.theirs.map(opt).join('')}</select> (same type)</span>
      <span class="tm-acts"><button class="btn-primary btn-sm" id="tm-hw-go">Trade</button></span> <span class="text-xs" id="tm-hw-msg"></span>`;
    box.appendChild(row);
    row.querySelector('#tm-hw-go').addEventListener('click', async (e) => {
      e.target.disabled = true;
      try { await S.ctx.api.tmHolyWar(S.game.id, { own: row.querySelector('#tm-hw-own').value, theirs: row.querySelector('#tm-hw-their').value }); S.ctx.reload(); }
      catch (err) { row.querySelector('#tm-hw-msg').textContent = onlyLost('Not done: ' + err.message); e.target.disabled = false; }
    });
  }).catch(() => {});
}

function modal(html) {
  const ov = document.createElement('div'); ov.className = 'modal-overlay';
  ov.style.cssText = 'position:fixed;inset:0;background:rgba(0,0,0,.6);z-index:9999;display:flex;align-items:center;justify-content:center';
  const box = document.createElement('div'); box.className = 'card';
  box.style.cssText = 'min-width:300px;max-width:92vw;max-height:85vh;overflow:auto;padding:1rem';
  box.innerHTML = html; ov.appendChild(box); document.body.appendChild(ov);
  const close = () => ov.remove();
  ov.addEventListener('click', e => { if (e.target === ov) close(); });
  box.querySelectorAll('[data-cancel]').forEach(b => b.addEventListener('click', close));
  return [box, close];
}
async function serverRoll(sides, count, comment) {
  const r = await S.ctx.api.rollDice(S.game.id, sides, count, comment, S.ctx.faction());
  return r.results;
}

// ── tabs ──────────────────────────────────────────────────────────────────
const TABS = [
  { id: 'map', label: '🗺 Map', sections: ['tm-board-section'] },
  { id: 'vp', label: '👑 Power Boards & VP', sections: ['tm-vp-section'] },   // right after the map (the table, 14 Dec 2026)
  { id: 'minors', label: 'Minor Powers', sections: ['tm-minors-section'] },
  { id: 'diplo', label: 'Weddings · Diplomacy', sections: ['tm-diplo-section'] },
  { id: 'aids', label: 'Player Aids', sections: ['tm-aids-section'] },
];
let _tab = 'map';
function buildTabs() {
  const host = document.getElementById('tm-tabs');
  if (!host || host._built) return;
  host._built = true;
  const bar = document.createElement('div'); bar.className = 'pip-tabbar';
  const panels = document.createElement('div'); panels.className = 'pip-tabpanels';
  TABS.forEach(t => {
    const btn = document.createElement('button'); btn.className = 'pip-tab'; btn.dataset.tab = t.id; btn.textContent = t.label;
    btn.addEventListener('click', () => showTab(t.id));
    bar.appendChild(btn);
    const panel = document.createElement('div'); panel.className = 'pip-tabpanel'; panel.dataset.tab = t.id;
    t.sections.forEach(id => { const s = document.getElementById(id); if (s) { panel.appendChild(s); s.hidden = false; } });
    panels.appendChild(panel);
  });
  host.append(bar, panels);
}
function showTab(name) {
  const host = document.getElementById('tm-tabs'); if (!host) return;
  _tab = name;
  if (name !== 'map') dropMoveHint();
  S?.ctx?.onTab?.(name);
  host.querySelectorAll('.pip-tabpanel').forEach(p => { p.style.display = p.dataset.tab === name ? '' : 'none'; });
  host.querySelectorAll('.pip-tab').forEach(b => b.classList.toggle('active', b.dataset.tab === name));
  if (S) renderTab();
  // Images that failed to load (a dropped connection) get another go when their board is shown.
  host.querySelectorAll('.pip-tabpanel').forEach(p => { if (p.dataset.tab === name) window.TmBoard?.retryBroken?.(p); });
}
function renderTab() {
  if (_tab === 'minors') renderMinors();
  else if (_tab === 'diplo') renderDiplo();
  else if (_tab === 'vp') renderVp();
  else if (_tab === 'aids') renderAids();
}
// ── Player aids: the Tables sheets (Plunder on Sheet 2) and each player's aid ─
let _aid = null;
function renderAids() {
  const pick = document.getElementById('tm-aids-pick'), cv = document.getElementById('tm-aids-canvas');
  const aids = S.def.aids || [];
  if (!pick || !cv || !aids.length) return;
  if (!_aid) _aid = PLAYERS.includes(S.ctx.faction()) ? S.ctx.faction() : 'tables2';
  pick.innerHTML = aids.map(a => `<button class="tm-aid-btn ${a.id === _aid ? 'active' : ''}" data-aid="${a.id}">${ESC(a.name)}</button>`).join('');
  pick.querySelectorAll('[data-aid]').forEach(b => b.addEventListener('click', () => { _aid = b.dataset.aid; cv.innerHTML = ''; renderAids(); }));
  if (cv.dataset.aid !== _aid || !cv.firstChild) {
    cv.dataset.aid = _aid;
    window.TmBoard.renderPanel(cv, aids.find(a => a.id === _aid) || aids[0], S.def, { markers: [] });
  }
}

// ── game_variables beside tm_markers: same three-way-merge save ──────────
const VARS = { minors: 'tm_minors', vp: 'tm_vp', wed: 'tm_weddings' };
function syncVars() {
  const gv = S.game.game_variables || {};
  const from = { minors: minorsFrom, vp: vpFrom, wed: wedFrom };
  Object.entries(VARS).forEach(([k, key]) => {
    const st = S.vars[k];
    if (!st.dirty && !st.saving) { st.cur = from[k](gv[key]); st.base = J(gv[key] ?? null); }
  });
}
function persistVar(k, label) {
  if (!freeEdit()) return;
  const st = S.vars[k], key = VARS[k];
  st.dirty = true;
  if (label) S.ctx.log(label);
  S.queue = (S.queue || Promise.resolve()).then(async () => {
    const mine = J(st.cur), base = J(st.base);
    if (same(mine, base)) { st.dirty = false; return; }
    st.saving++;
    st.base = mine;
    try {
      await S.ctx.api.updateVariables(S.game.id, { game_variables: { [key]: mine }, base: { [key]: base } }, S.ctx.faction());
    } catch (e) {
      st.base = base;
      S.ctx.notify(`${key} not saved: ` + e.message);
    } finally {
      st.saving--;
      if (same(J(st.cur), st.base)) st.dirty = false;
    }
  });
}

// ── Minor Powers (PIP's panel; 21.5–21.7) ─────────────────────────────────
// Who has no marker on a minor for good, as the server reads it (minors.out_of_table): everybody on
// Naples once it is no longer a minor power (21.7), the Muslim on Genoa after the Nasrid surrender (22.1).
function outOfTable(m) {
  const gv = (S && S.game && S.game.game_variables) || {};
  if (m === 'naples' && gv.naples_dissolved) return PLAYERS.slice();
  return m === 'genoa' && gv.nasrids_surrender ? ['muslim'] : [];
}
function minorsFrom(raw) {
  const s = raw && typeof raw === 'object' ? raw : {};
  const out = {};
  MINORS.forEach(m => {
    const src = s[m] || {}, init = {}, infl = {};
    PLAYERS.forEach(p => {
      init[p] = INFL_START[m][p] || 0;
      const v = src.infl && src.infl[p];
      infl[p] = Number.isInteger(v) ? Math.max(0, Math.min(6, v)) : init[p];
    });
    // 9.4: a player who declared war on this minor has no marker on it for the rest of the game
    const banned = Array.isArray(src.banned) ? src.banned.filter(p => PLAYERS.includes(p)) : [];
    outOfTable(m).forEach(p => { init[p] = 0; if (!banned.includes(p)) banned.push(p); });
    banned.forEach(p => { infl[p] = 0; });
    out[m] = { infl, resolved: !!src.resolved, init };
    if (banned.length) out[m].banned = banned;
    if (m !== 'papacy') out[m].control = typeof src.control === 'string' && S.def.powers[src.control] ? src.control : null;
  });
  return out;
}
// The Papacy's ally is game_variables.papacy_ally (a player, or 'none').
function papacyAllyPlayer() { const a = (S.game.game_variables || {}).papacy_ally; return PLAYERS.includes(a) ? a : null; }
function papalAlly() { const p = papacyAllyPlayer(); return p ? MAIN_POWER[p] : null; }
function papalMarker() {
  const p = papalAlly();
  return (p ? [{ kind: 'control', space: 'pope', power: p, shape: 'hex', derived: true }] : []).concat(popeCard());
}
// The map prints Paul II. A later Pope is laid over him: his card (img/tm-cards),
// or one drawn from his data if the picture is missing (the table, 14 Dec 2026).
const POPE_CARD = { x: 5112, y: 488, w: 376, h: 532 };
function popeCard() {
  const pope = currentPope();
  if (pope.key === 'paul_ii') return [];
  const aff = (pope.affinities || []).map(a => ({ t: `${typeof a.value === 'number' ? a.value + ' ' : ''}${PLAYER_LABEL[a.faction] || a.faction}${a.neutral ? ' (neutral)' : ''}${typeof a.value === 'number' ? '' : ': ' + a.value}`, s: 0.06, gap: 0.15 }));
  return [{ kind: 'card', rect: POPE_CARD, derived: true, card: /^TM-\d{3}$/.test(pope.source || '') ? pope.source : null, glyph: '✠', title: `Pope ${pope.name}${pope.source ? ` (${pope.source})` : ''}`,
    lines: [{ t: `Pope ${pope.name}`, s: 0.085, b: true, gap: 0.9 }, { t: 'Affinity:', s: 0.06, b: true, gap: 0.15 }, ...aff,
      ...(pope.source && pope.source !== 'ORIGINAL' ? [{ t: `(came with ${pope.source})`, s: 0.045, i: true }] : [])] }];
}
function minorControl(m) { return m === 'papacy' ? papalAlly() : S.vars.minors.cur[m].control; }
function ctrlPowerOf(m, pl) { return pl === 'muslim' ? (MINOR_LINES[m].muslim || 'north_africa') : MAIN_POWER[pl]; }
function ctrlLabel(power) {
  if (!power) return 'NONE';
  const pl = playerOf(power);
  return pl === 'muslim' ? `Muslim (${powerName(power)})` : PLAYER_LABEL[pl] || powerName(power);
}
function popes() { return (S.ctx.popes && S.ctx.popes()) || {}; }
function currentPope() {
  const key = (S.game.game_variables || {}).current_pope || 'paul_ii';
  return Object.assign({ key, name: key, affinities: [] }, popes()[key] || {});
}
function popeAffinity(pope) {
  const aff = {};
  (pope.affinities || []).forEach(a => { if (typeof a.value === 'number') aff[a.faction] = (aff[a.faction] || 0) + a.value; });
  return aff;
}
function popeLine(pope) {
  const a = (pope.affinities || []).map(x => `${PLAYER_LABEL[x.faction] || x.faction} ${ESC(String(x.value))}${x.neutral ? ' (neutral)' : ''}`).join(', ');
  return `Pope: <strong>${ESC(pope.name)}</strong>${a ? ` · affinity ${a}` : ''}`;
}
function minorPieces() {
  const out = [], M = S.vars.minors.cur;
  MINORS.forEach(m => {
    const st = M[m];
    PLAYERS.filter(p => !(st.banned || []).includes(p)).forEach(p => out.push({ kind: 'piece', type: `infl_${m}_${p}`, space: st.resolved ? `mp.${m}.res` : `mp.${m}.${st.infl[p]}`,
      derived: true, solid: true, title: `${PLAYER_LABEL[p]}: ${st.resolved ? 'resolved this turn' : 'influence ' + st.infl[p]}` }));
    const c = minorControl(m);
    if (c && S.def.pieces['hex_' + c]) out.push({ kind: 'piece', type: 'hex_' + c, space: `mp.${m}.ctl`, derived: true, solid: true, title: `Allied to ${powerName(c)}` });
  });
  return out;
}
function minorTieNote() {
  const rows = MINORS.map(m => `<div><strong>${ESC(powerName(m))}</strong>: ${MINOR_LINES[m].act.map(p => PLAYER_LABEL[p]).join(', ')} → ${PLAYER_LABEL[MINOR_LINES[m].deact]}</div>`).join('');
  return `<div class="pip-minor-tienote text-xs text-muted" style="margin-top:.6rem;line-height:1.5">
    <div style="font-weight:700;margin-bottom:.15rem">Tie priority (highest first; the last one can only deactivate):</div>${rows}</div>`;
}
function renderMinors() {
  const wrap = document.getElementById('tm-minors-body');
  if (!wrap || !S) return;
  const M = S.vars.minors.cur, ro = S.ctx.readOnly(), pope = currentPope();
  // The printed board above shows influence, control, the resolved minors and
  // the activation lines. Only the markers removed by a declaration of war
  // (9.4) need words; the columns are the moderator's corrections.
  const lost = m => outOfTable(m), gone = m => lost(m).length === PLAYERS.length;
  const out = MINORS.flatMap(m => (M[m].banned || []).filter(p => !lost(m).includes(p)).map(p => `${PLAYER_LABEL[p]} on ${powerName(m)}`));
  const outNote = (out.length ? `<p class="text-xs text-muted" style="margin:.4rem 0 0">⚔ No influence marker for the rest of the game (declared war, 9.4): ${ESC(out.join(' · '))}.</p>` : '')
    + (gone('naples') ? '<p class="text-xs text-muted" style="margin:.4rem 0 0">Naples is no longer a minor power (Death of Ferrante of Naples, 21.7)</p>' : '')
    + (lost('genoa').length ? '<p class="text-xs text-muted" style="margin:.4rem 0 0">The Muslim has no influence marker on Genoa since the Nasrid surrender (22.1)</p>' : '');
  drawMinorsBoard();
  if (!freeEdit()) { wrap.innerHTML = outNote; return; }
  const open = wrap.querySelector('details')?.open ? ' open' : '';
  wrap.innerHTML = outNote + `<details class="tm-minors-mod"${open}><summary class="text-xs text-muted">Moderator corrections: influence, control, Resolve</summary><div class="pip-minors-grid">` + MINORS.filter(m => !gone(m)).map(m => {
    const st = M[m], L = MINOR_LINES[m], color = S.def.powers[m]?.color || '#888';
    const rows = PLAYERS.map(p => {
      const canAct = L.act.includes(p), inf = st.infl[p];
      const tag = `<span class="pip-minor-tag ${canAct ? 'act' : 'deact'}" title="${canAct ? 'Can activate' : 'Can only deactivate'}">${canAct ? 'ACT' : 'DE'}</span>`;
      const nm = `<span class="tm-minor-pl">${PLAYER_LABEL[p]}</span>`;
      if (st.resolved) return `<div class="pip-minor-maj resolved">${pswatch(p)}${tag}${nm}<span class="pip-minor-val cleared">—</span></div>`;
      if ((st.banned || []).includes(p)) return `<div class="pip-minor-maj resolved" title="${lost(m).includes(p) ? 'No influence marker since the Nasrid surrender (22.1)' : 'Declared war on it: no marker for the rest of the game (9.4)'}">${pswatch(p)}${tag}${nm}<span class="pip-minor-val cleared">⚔ out</span></div>`;
      return `<div class="pip-minor-maj">${pswatch(p)}${tag}${nm}
        <button class="pip-minor-inf" data-m="${m}" data-p="${p}" data-d="-1" ${inf <= 0 || !freeEdit() ? 'disabled' : ''}>−</button>
        <span class="pip-minor-val">${inf}</span>
        <button class="pip-minor-inf" data-m="${m}" data-p="${p}" data-d="1" ${inf >= 6 || !freeEdit() ? 'disabled' : ''}>＋</button></div>`;
    }).join('');
    const ctrl = minorControl(m), ctrlPl = playerOf(ctrl);
    const choices = m === 'papacy'
      ? L.act.concat(pope.key === 'alexander_vi' || ctrlPl === 'muslim' ? ['muslim'] : [])
      : L.act;
    const opts = '<option value="">NONE</option>' + choices.map(p => {
      const pw = m === 'papacy' ? MAIN_POWER[p] : ctrlPowerOf(m, p);
      return `<option value="${p}" ${ctrlPl === p ? 'selected' : ''}>${ESC(m === 'papacy' && p === 'muslim' ? 'Muslim (Alexander VI)' : ctrlLabel(pw))}</option>`;
    }).join('');
    const ctrlSw = ctrl ? `<span class="pip-swatch" style="background:${S.def.powers[ctrl]?.color || '#888'}"></span>` : '<span class="pip-swatch pip-swatch-none"></span>';
    return `<div class="pip-minor-col">
      <div class="pip-minor-head" style="background:${color};color:${inkOn(color)}"><strong>${ESC(powerName(m))}</strong></div>
      ${m === 'papacy' ? `<div class="pip-minor-note text-xs text-muted">Pope: <strong>${ESC(pope.name)}</strong>. A Pope's affinity counts only in the roll made when he arrives (Resolve → new Pope), not with the Roman Curia or any other Papal resolution (21.6, 21.7).</div>` : ''}
      ${st.resolved ? '<div class="pip-minor-resolved">Resolved this turn</div>' : ''}
      <div class="pip-minor-control">
        <span class="pip-minor-control-lbl">Control</span>${ctrlSw}
        <select class="pip-minor-control-sel" data-m="${m}" ${!freeEdit() ? 'disabled title="Set by the game\'s actions (alliances, activation, the Papal election); the moderator corrects it"' : ''}>${opts}</select>
      </div>
      <div class="pip-minor-majs">${rows}</div>
      ${freeEdit() ? `<button class="pip-minor-resolve" data-m="${m}" ${st.resolved || ro ? 'disabled' : ''} title="The server resolves a minor when a card, a new Pope or a declaration of war calls for it; this is the moderator's correction">Resolve</button>` : ''}
    </div>`;
  }).join('') + '</div>' + minorTieNote() + '</details>';
  wrap.querySelectorAll('.pip-minor-inf').forEach(b => b.addEventListener('click', () => { if (!b.disabled) minorInfl(b.dataset.m, b.dataset.p, +b.dataset.d); }));
  wrap.querySelectorAll('.pip-minor-resolve').forEach(b => b.addEventListener('click', () => { if (!b.disabled) openResolve(b.dataset.m); }));
  wrap.querySelectorAll('.pip-minor-control-sel').forEach(s => s.addEventListener('change', () => {
    const m = s.dataset.m;
    if (setMinorControl(m, s.value)) S.ctx.log(`🤝 ${powerName(m)} control set to ${ctrlLabel(minorControl(m))} (manual)`);
  }));
}
// The printed board, drawn from the same state (read only); the control hexes
// are fetched up front so a change of ally never waits on a download.
function drawMinorsBoard() {
  Object.keys(S.def.pieces).filter(t => t.startsWith('hex_')).forEach(t => { const a = S.ctrl.artOf({ kind: 'piece', type: t }); if (a && !S._pre?.[t]) { (S._pre = S._pre || {})[t] = new Image(); S._pre[t].src = a.src; } });
  const cv = document.getElementById('tm-minors-canvas');
  if (cv && (!S.mctrl || !cv.firstChild)) S.mctrl = window.TmBoard.renderPanel(cv, panelOf('minors'), S.def, { markers: [] });
  if (S.mctrl) S.mctrl.setMarkers(minorPieces());
}
function minorInfl(m, p, d) {
  const st = S.vars.minors.cur[m];
  if (st.resolved) return;
  if (outOfTable(m).includes(p)) return;
  if ((st.banned || []).includes(p)) { S.ctx.notify(`${PLAYER_LABEL[p]} declared war on ${powerName(m)}: no influence on it for the rest of the game (9.4).`); return; }
  const before = st.infl[p];
  st.infl[p] = Math.max(0, Math.min(6, before + d));
  if (st.infl[p] === before) return;
  persistVar('minors', `🤝 ${PLAYER_LABEL[p]} influence on ${powerName(m)} ${d > 0 ? 'rises' : 'falls'} ${before} → ${st.infl[p]}`);
  renderMinors(); draw();
}
// When a minor changes hands, the spaces its previous owner held (the minor
// itself while inactive, else its ally) pass to the new owner; a space someone
// else took stays as it is. The candidates are the minor's home spaces and any
// space under the minor's own marker (the Papacy's). Returns the spaces moved.
function transferMinorSpaces(m, fromPower, toPower) {
  const norm = p => (SPANISH.has(p) ? 'spain' : p);
  const from = norm(fromPower || m), to = toPower || m;
  if (from === norm(to)) return [];
  const moved = [];
  S.def.spaces.forEach(sp => {
    if (sp.home !== m && controlMarker(sp.id)?.power !== m) return;
    if (norm(controllerOf(sp.id)) !== from) return;
    setController(sp.id, to, true);
    moved.push(placeName(sp.id));
  });
  if (moved.length) S.ctx.log(`🏳 ${powerName(m)}: ${moved.join(', ')} pass from ${powerName(fromPower || m)} to ${powerName(to)} control`);
  return moved;
}
// Set who controls a minor: pl is a player or '' for none. Returns false when
// nothing changed, else the spaces whose control passed to the new owner.
function setMinorControl(m, pl) {
  const prevPower = minorControl(m);
  if (m === 'papacy') {
    const v = PLAYERS.includes(pl) ? pl : 'none';
    if ((papacyAllyPlayer() || 'none') === v) return false;
    const gv = S.game.game_variables = S.game.game_variables || {};
    const base = gv.papacy_ally ?? null;
    gv.papacy_ally = v;
    if (!S.ctx.readOnly()) {
      S.queue = (S.queue || Promise.resolve()).then(() =>
        S.ctx.api.updateVariables(S.game.id, { game_variables: { papacy_ally: v }, base: { papacy_ally: base } }, S.ctx.faction())
          .catch(e => S.ctx.notify('Papacy ally not saved: ' + e.message)));
    }
  } else {
    const st = S.vars.minors.cur[m], pw = PLAYERS.includes(pl) ? ctrlPowerOf(m, pl) : null;
    if (st.control === pw) return false;
    st.control = pw;
    persistVar('minors');
  }
  const moved = transferMinorSpaces(m, prevPower, minorControl(m));
  renderMinors(); draw();
  return moved;
}
function openResolve(m) {
  const st = S.vars.minors.cur[m], name = powerName(m), pope = currentPope();
  let h = `<div class="section-title" style="margin-bottom:.5rem">Resolve ${ESC(name)}: what calls for it?</div>`;
  if (m === 'papacy') {
    // Paul II is the 1470 Pope: a roll for the Papacy means a new one has come,
    // with his own affinity. The Pope in Rome now (from his card) comes first.
    const order = Object.keys(popes()).filter(k => k !== 'paul_ii');
    const newPopes = pope.key !== 'paul_ii' ? [pope.key, ...order.filter(k => k !== pope.key)] : order;
    h += `<div class="text-muted text-xs" style="margin:.1rem 0 .3rem">A new Pope arrives (his affinity is added):</div>
      ${newPopes.map((k, i) => `<button class="${i === 0 ? 'btn-primary' : 'btn-secondary'} tm-mr" data-mode="pope" data-pope="${k}" style="display:block;width:100%;text-align:left;margin:.2rem 0">${ESC(popes()[k].name)} <span class="text-xs" style="opacity:.8">(${popeLine(Object.assign({ key: k }, popes()[k])).replace(/^Pope: <strong>[^<]*<\/strong> · /, '')}${k === pope.key ? ' · in Rome now' : ''})</span></button>`).join('')}
      <div class="text-muted text-xs" style="margin:.5rem 0 .3rem">…or no new Pope:</div>
      <button class="btn-secondary tm-mr" data-mode="curia" style="display:block;width:100%;text-align:left;margin:.2rem 0">Roman Curia, option 1 <span class="text-muted text-xs">(no affinity; the markers go back to their starting boxes)</span></button>
      <button class="btn-secondary tm-mr" data-mode="all" style="display:block;width:100%;text-align:left;margin:.2rem 0">Another Papal resolution <span class="text-muted text-xs">(no affinity)</span></button>
      <div class="text-muted text-xs" style="margin-top:.3rem">Every player rolls for the Papacy, whatever their influence (21.6, 21.7).</div>`;
  } else {
    h += `<button class="btn-primary tm-mr" data-mode="all" style="display:block;width:100%;text-align:left;margin:.2rem 0 .5rem">Nobody: all compete <span style="opacity:.85">(war declared on it, Fez home card)</span> <span class="text-xs" style="opacity:.75">· default</span></button>
      <div class="text-muted text-xs" style="margin:.1rem 0 .3rem">…or an event played by one player (only those at its level of influence or higher roll; alone at the top, it wins outright):</div>
      ${PLAYERS.map(p => `<button class="btn-secondary tm-mr" data-mode="event" data-p="${p}" style="display:block;width:100%;text-align:left;margin:.2rem 0">${pswatch(p)} ${PLAYER_LABEL[p]} <span class="text-muted text-xs">(influence ${st.infl[p]})</span></button>`).join('')}`;
  }
  h += `<div style="margin-top:.5rem;text-align:right"><button class="btn-ghost btn-sm" data-cancel>Cancel</button></div>`;
  const [box, close] = modal(h);
  box.querySelectorAll('.tm-mr').forEach(b => b.addEventListener('click', () => { close(); openAdjust(m, b.dataset.mode, b.dataset.p || null, b.dataset.pope || null); }));
}
// Manual modifiers before the roll; a new Pope's affinity comes filled in.
function openAdjust(m, mode, resolver, popeKey) {
  const st = S.vars.minors.cur[m];
  const pope = popeKey ? Object.assign({ key: popeKey }, popes()[popeKey]) : currentPope();
  const pre = mode === 'pope' ? popeAffinity(pope) : {};
  const who = mode === 'event' ? `an event played by <strong>${PLAYER_LABEL[resolver]}</strong>` : mode === 'pope' ? `a new Pope, <strong>${ESC(pope.name)}</strong>`
    : mode === 'curia' ? '<strong>the Roman Curia</strong>' : '<strong>nobody</strong> (all compete)';
  const [box, close] = modal(`<div class="section-title" style="margin-bottom:.4rem">Adjust before rolling: ${ESC(powerName(m))}</div>
    <div class="text-muted text-xs" style="margin-bottom:.5rem">Called by ${who}. Each roll is d6 + influence + a <strong>modifier</strong>: type what to <strong>add</strong> (e.g. +2, −1), <strong>not</strong> the new value${mode === 'pope' ? ' (the Pope\'s affinity is filled in)' : ''}. Leave 0 for no change.</div>
    <div class="text-muted text-xs" style="display:flex;gap:.4rem;margin:.1rem 0"><span style="flex:1"></span><span style="width:4.2rem;text-align:center">modifier ±</span><span style="width:9.5rem">the roll</span></div>
    ${PLAYERS.map(p => `<div style="display:flex;align-items:center;gap:.4rem;margin:.25rem 0">${pswatch(p)}<span style="flex:1">${PLAYER_LABEL[p]} <span class="text-muted text-xs">(influence ${st.infl[p]})</span></span><input type="number" class="pip-madj" data-p="${p}" data-infl="${st.infl[p]}" value="${pre[p] || 0}" step="1" style="width:4.2rem" /><span class="text-xs pip-madj-sum" data-p="${p}" style="width:9.5rem"></span></div>`).join('')}
    <div style="margin-top:.6rem;text-align:right"><button class="btn-ghost btn-sm" data-cancel>Cancel</button> <button class="btn-primary btn-sm tm-roll">Roll →</button></div>`);
  box.querySelectorAll('.pip-madj').forEach(inp => {   // what each roll becomes, as the player types
    const upd = () => { const v = parseInt(inp.value, 10) || 0, infl = Number(inp.dataset.infl) || 0;
      box.querySelector(`.pip-madj-sum[data-p="${inp.dataset.p}"]`).textContent = `= d6 + ${infl}${v ? ` ${v > 0 ? '+' : '−'} ${Math.abs(v)} = d6 + ${infl + v}` : ''}`; };
    upd(); inp.addEventListener('input', upd);
  });
  box.querySelector('.tm-roll').addEventListener('click', () => {
    const adj = {}; box.querySelectorAll('.pip-madj').forEach(i => { const v = parseInt(i.value, 10) || 0; if (v) adj[i.dataset.p] = v; });
    close();
    resolveMinor(m, mode, resolver, adj, pope).catch(e => alert('Not resolved: ' + e.message));
  });
}
// The server resolves it (backend castle/games/tm/minors.py): the dice, the
// winner, the minor's ally or the Papacy's and a new Pope, and its spaces on
// the map; the page shows the result and reloads.
function minorDetail(r) {
  if (r.outright) return `${PLAYER_LABEL[r.resolver]} has the highest influence (${r.infl[r.resolver]}): wins outright`;
  const adj = r.adj || {};
  return r.comps.map((p, i) => `${PLAYER_LABEL[p]} ${r.dice[i]}+${r.infl[p]}${adj[p] ? (adj[p] > 0 ? '+' : '') + adj[p] : ''}=${r.totals[p]}`).join(' · ')
    + (r.tie ? ` (tie → ${PLAYER_LABEL[r.winner]})` : '');
}
async function resolveMinor(m, mode, resolver, adj, pope) {
  const st = S.vars.minors.cur[m], name = powerName(m);
  if (st.resolved) return;
  const r = await S.ctx.api.tmResolveMinor(S.game.id, { minor: m, mode, resolver, adj, pope: mode === 'pope' && pope ? pope.key : null }, S.ctx.faction());
  const ctrl = ctrlLabel(r.ally);
  S.ctx.reload();
  alert(`${name}: ${PLAYER_LABEL[r.winner]} ${r.activates ? 'ACTIVATES' : 'DEACTIVATES'}.\nControl → ${ctrl}.`
    + ((r.moved || []).length ? `\nControl markers changed in: ${r.moved.join(', ')}.` : '') + `\n\n${minorDetail(r)}`);
}

// ── Weddings · Diplomacy (the printed board) ─────────────────────────────
// Royal weddings (19) live in game_variables.tm_weddings: the dowry invested
// in each child, who married whom, who died, the turns France was isolated.
// The royals in their boxes, the couples in the dowry boxes and the Dynastic
// Alliance markers are all drawn from it. On the Diplomacy Chart a click on a
// box adds or takes away an Allied / At War marker; a minor's alliance comes
// from the Minor Powers tab.
const ROYAL_TURN = { isabella: 3, john: 4, joanna: 4, maria: 5, catherine: 5, afonso: 3, manuel: 4, margaret: 4, philip: 4, arthur: 5, henry: 5 };
const SUITOR_HOUSE = { afonso: 'portugal', manuel: 'portugal', margaret: 'hre', philip: 'hre', arthur: 'england', henry: 'england' };
const HOUSE_NAME = { portugal: 'Portugal', hre: 'the Holy Roman Empire', england: 'England' };
function wedFrom(raw) {
  const s = raw && typeof raw === 'object' ? raw : {};
  const ok = (k) => Object.prototype.hasOwnProperty.call(ROYAL_TURN, k);
  const dowry = {}, married = {};
  Object.entries(s.dowry || {}).forEach(([b, n]) => { if (BRIDES[b]) dowry[b] = Math.max(0, Math.min(5, Number(n) || 0)); });
  Object.entries(s.married || {}).forEach(([b, x]) => { if (BRIDES[b] && ok(x) && SUITOR_HOUSE[x]) married[b] = x; });   // only a suitor marries
  return { dowry, married, dead: (s.dead || []).filter(ok), deathTurns: (s.deathTurns || []).map(Number), isolated: (s.isolated || []).map(Number), rolled: { ...(s.rolled || {}) } };
}
function W() { return S.vars.wed.cur; }
const royalName = (k) => pieceDef('royal_' + k).name || k;
function royalAlive(k) {
  const t = turnNow();
  // married by the Peace of Alcaçovas on Turn 2, Isabella and Afonso are in play before their turn (weddings.alive)
  const early = ['isabella', 'afonso'].includes(k) && W().married.isabella === 'afonso';
  return (ROYAL_TURN[k] <= t || early) && !W().dead.includes(k);
}
function brideOf(suitor) { return Object.keys(W().married).find(b => W().married[b] === suitor && !W().dead.includes(b)) || null; }   // a widower may marry again (19.3)
// The suitor a child must marry now: the first of hers still alive (19);
// Manuel I waits under Isabella while she lives, under Maria once she is dead.
function suitorOf(bride) {
  const list = bride === 'maria' ? (royalAlive('isabella') || !ROYAL_TURN.isabella ? [] : ['manuel']) : BRIDES[bride];
  const first = list.find(x => royalAlive(x));
  if (!first) return null;
  const other = brideOf(first);
  return other && other !== bride ? null : first;
}
function marriageOn(bride) { const x = W().married[bride]; return x && royalAlive(bride) && royalAlive(x) ? x : null; }
function alliedHouses() {
  const out = new Set();
  Object.keys(BRIDES).forEach(b => { const x = marriageOn(b); if (x) out.add(SUITOR_HOUSE[x]); });
  return out;
}
function wedPieces() {
  const out = [], w = W(), placed = new Set();
  const put = (k, space, title) => { out.push({ kind: 'piece', type: 'royal_' + k, space, derived: true, solid: true, title }); placed.add(k); };
  Object.keys(BRIDES).forEach(b => {
    if (!royalAlive(b)) return;
    const x = marriageOn(b), sx = suitorOf(b), cp = w.dowry[b] || 0;
    if (x) { put(b, `wed.bride.${b}`, `${royalName(b)}, married`); put(x, `wed.married.${b}`, `Married to ${royalName(b)}`); }
    else if (cp > 0 && sx) { put(b, `wed.dowry.${cp}`, `Dowry ${cp} CP`); put(sx, `wed.dowry.${cp}`, `Dowry ${cp} CP`); }
    else put(b, `wed.bride.${b}`, royalName(b));
  });
  Object.keys(SUITOR_HOUSE).forEach(k => {
    if (placed.has(k) || !royalAlive(k) || brideOf(k)) return;
    put(k, k === 'manuel' && !royalAlive('isabella') ? 'wed.suitor.manuel_m' : `wed.suitor.${k}`, `Suitor: ${royalName(k)}`);
  });
  alliedHouses().forEach(h => out.push({ kind: 'control', power: 'spain', shape: 'square', space: `wed.ally.${h}`, derived: true, solid: true, title: `Dynastic alliance with ${HOUSE_NAME[h]}` }));
  return out;
}
function diploPieces() {
  const out = wedPieces();
  MINORS.forEach(m => {
    const c = minorControl(m);
    if (c && slotOf(`dip.${c}.${m}`)) out.push({ kind: 'piece', type: 'allied', space: `dip.${c}.${m}`, derived: true, solid: true, title: `${powerName(m)} allied to ${powerName(c)} (Minor Powers tab)` });
  });
  const gv = S.game.game_variables || {};
  // 20.1: since Muley Hacén Seizes Zahara the Nasrids and Spain are at war for good; the server reads
  // it from the event (diplomacy.zahara_war), also where nobody turned the counter to its war side
  if (gv.muley_hacen_zahara && !gv.nasrids_surrender && !S.markers.some(m => m.type === 'allied' && /^dip\.(nasrid\.spain|spain\.nasrid)$/.test(m.space || ''))) {
    out.push({ kind: 'piece', type: 'allied', face: 'back', space: 'dip.nasrid.spain', derived: true, solid: true, title: 'At war since Muley Hacén Seizes Zahara (20.1)' });
  }
  const alcT = gv.alcacovas_turn;
  if (gv.peace_alcacovas && (alcT == null || turnNow() <= alcT + 1)) {
    const free = [1, 2, 3, 4].map(i => 'treaty.' + i).find(id => !S.markers.some(m => m.space === id)) || 'treaty.1';
    const second = alcT != null && turnNow() > alcT;
    out.push({ kind: 'piece', type: 'alcacovas', space: free, derived: true, ...(second ? { face: 'back' } : {}),
               title: alcT == null ? 'Peace of Alcaçovas in force' : `Peace of Alcaçovas in force: Portugal and Spain may not go to war until the end of Turn ${alcT + 1}` });
  }
  return out;
}
function renderDiplo() {
  const cv = document.getElementById('tm-panel-canvas');
  if (!cv || !S) return;
  if (!S.pctrl || !cv.firstChild) S.pctrl = window.TmBoard.renderPanel(cv, panelOf('weddings'), S.def, { markers: [], onSlotClick, onPieceClick });
  S.pctrl.select(_sel);
  S.pctrl.setMarkers(S.markers.concat(diploPieces()));
  renderBoardSide();
}
function onPieceClick(m) {
  if (!S.markers.includes(m)) return;
  if (/^dip\./.test(m.space || '')) return onSlotClick(m.space);   // the Diplomacy Chart works box by box
  if (_sel && _sel !== m && _sel.space !== m.space) return onSlotClick(m.space);   // dropping onto a box that holds pieces
  _sel = _sel === m ? null : m;
  _slot = m.space;
  S.pctrl.select(_sel);
  renderBoardSide();
}
function onSlotClick(id) {
  if (_sel && S.markers.includes(_sel) && !/^dip\./.test(id)) {
    if (_sel.space !== id) movePiece(_sel, id);
    _sel = null; _slot = id;
  } else { _sel = null; _slot = id; }
  _bnote = '';
  renderDiplo();
  document.getElementById('tm-board-side')?.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
}
// A noble house's loyalty marker only moves along its own track.
const nobleHouse = (m) => (/^noble_(?!vp_)(\w+)$/.exec((m && m.type) || '') || [])[1] || null;
const trackBoxes = (house) => S.def.boxes.filter(b => b.id.startsWith(`noble.${house}.`));
function movePiece(m, to) {
  const house = nobleHouse(m);
  if (house && !trackBoxes(house).some(b => b.id === to)) { msg(`${pieceName(m)} moves only along its own track.`); return; }
  if (!house && /^noble\./.test(to)) { msg(`Only the house's loyalty marker goes on ${placeName(to)}.`); return; }
  const from = m.space; m.space = to;
  persist(`⤳ ${pieceName(m)}: ${where(from)} → ${where(to)}`);
  renderPanel(); renderBoxes();
}
const UNIQUE_GROUPS = new Set(['influence', 'noble', 'royal', 'track', 'control', 'treaty']);
function addablePieces(slot) {
  const used = new Set(S.markers.filter(m => m.kind === 'piece').map(m => m.type));
  return Object.entries(S.def.pieces).filter(([t, pc]) => {
    if (['track', 'influence', 'control', 'royal'].includes(pc.group)) return false;   // drawn from other state
    if (UNIQUE_GROUPS.has(pc.group) && used.has(t)) return false;
    if (slot?.accept) return pc.group === slot.accept;
    return true;
  }).sort((a, b) => a[1].name.localeCompare(b[1].name));
}
// The next box along a track (noble loyalty), offered first.
function nextOnTrack(space) {
  const k = /^(noble\.\w+\.)(start|\d+)$/.exec(space || '');
  if (!k) return null;
  const nx = k[1] + (k[2] === 'start' ? 0 : +k[2] + 1);
  return S.def.boxes.some(b => b.id === nx) ? nx : null;
}
function allDestinations(exclude, m) {
  const want = nextOnTrack(exclude);
  const house = nobleHouse(m);
  if (house) return `<optgroup label="${ESC(trackBoxes(house)[0]?.name.split(':')[0] || 'Loyalty track')}">${trackBoxes(house).filter(b => b.id !== exclude)
    .map(b => `<option value="${b.id}"${b.id === want ? ' selected' : ''}>${ESC(b.name.split(': ').slice(1).join(': ') || b.name)}</option>`).join('')}</optgroup>`;
  const groups = S.def.panels.filter(p => p.id !== 'minors').map(p => [p.name, p.slots.filter(b => b.id !== exclude && b.accept === 'treaty').map(b => [b.id, b.name])]);
  groups.push(['Main map: boxes', S.def.boxes.filter(b => b.id !== exclude && b.id !== 'pope' && b.kind !== 'cart' && b.kind !== 'noble' && b.kind !== 'turn').map(b => [b.id, b.name])]);   // the Pope's box follows the Papacy's ally
  groups.push(['Off-board boxes', S.def.virtualBoxes.filter(b => b.id !== exclude).map(b => [b.id, b.name])]);
  groups.push(['Main map: spaces', S.def.spaces.map(s => [s.id, s.name]).sort((a, b) => a[1].localeCompare(b[1]))]);
  return groups.map(([g, os]) => `<optgroup label="${ESC(g)}">${os.map(([v, n]) => `<option value="${v}"${v === want ? ' selected' : ''}>${ESC(n)}</option>`).join('')}</optgroup>`).join('');
}
function boardImg(m, h = 40) {
  const a = S.ctrl.artOf(m);
  return a ? `<img src="${a.src}" alt="" style="height:${h}px;width:auto;vertical-align:middle">` : '';
}
function dipCell(id) {
  const [, b] = slotOf(id), ro = S.ctx.readOnly();
  const derived = diploPieces().find(m => m.space === id && m.type === 'allied');
  const here = S.markers.find(m => m.space === id && m.kind === 'piece' && m.type === 'allied');
  let h = `<div class="tm-row"><span class="tm-lbl">${ESC(b.name)}</span>`;
  if (here) {
    const war = here.face === 'back';
    h += `${boardImg(here, 34)} <strong>${war ? 'At war' : 'Allied'}</strong>`;
    if (freeEdit()) h += `<span class="tm-acts"><button class="btn-secondary btn-sm" data-bact="dipflip">${war ? '🤝 Make it an alliance' : '⚔ Make it war'}</button>
      <button class="btn-ghost btn-sm" data-bact="dipdel">✕ Remove</button></span>`;
  } else if (derived && derived.face === 'back') {
    h += `${boardImg(derived, 34)} <strong>At war</strong> <span class="text-muted text-xs">since Muley Hacén Seizes Zahara, for the rest of the game (20.1)</span>`;
  } else if (derived) {
    h += `${boardImg(derived, 34)} <strong>Allied</strong> <span class="text-muted text-xs">set on the Minor Powers tab (its Control)</span>`;
    if (freeEdit()) h += `<span class="tm-acts"><button class="btn-secondary btn-sm" data-bact="dipadd" data-face="back">⚔ War instead</button></span>`;
  } else {
    h += `<span class="text-muted text-xs">nothing here</span>`;
    if (freeEdit()) h += `<span class="tm-acts"><button class="btn-secondary btn-sm" data-bact="dipadd" data-face="">🤝 Alliance</button>
      <button class="btn-secondary btn-sm" data-bact="dipadd" data-face="back">⚔ War</button></span>`;
  }
  return h + `</div>`;
}
function renderBoardSide() {
  const box = document.getElementById('tm-board-side');
  if (!box) return;
  const ro = S.ctx.readOnly();
  let h = '';
  if (_slot && /^dip\./.test(_slot) && slotOf(_slot)) h += dipCell(_slot);
  else if (_sel && S.markers.includes(_sel)) {
    h += `<div class="tm-row"><span class="tm-lbl">Selected</span>${boardImg(_sel)} <strong>${ESC(pieceName(_sel))}</strong>
      <span class="text-muted text-xs">in ${ESC(where(_sel.space))}</span></div>`;
    if (freeEdit()) h += `<div class="tm-row"><span class="tm-lbl">Move to</span><select id="tm-b-dest">${allDestinations(_sel.space, _sel)}</select>
        <button class="btn-primary btn-sm" data-bact="move">Move</button>
        ${pieceDef(_sel.type).back ? `<button class="btn-ghost btn-sm" data-bact="flip" title="Turn it over">⇄ Flip</button>` : ''}
        <button class="btn-ghost btn-sm" data-bact="remove" title="Off the boards (back to the box)">✕ Remove</button>
        <button class="btn-ghost btn-sm" data-bact="cancel">Cancel</button></div>`;
  } else if (_slot && slotOf(_slot) && slotOf(_slot)[1].accept === 'treaty') {
    const [, b] = slotOf(_slot);
    const here = S.markers.filter(m => m.space === _slot);
    h += `<div class="tm-row"><span class="tm-lbl">${ESC(b.name)}</span>${here.length ? here.map(m => `<button class="tm-piece-btn" data-pick="${S.markers.indexOf(m)}" title="Select ${ESC(pieceName(m))}">${boardImg(m, 34)}</button>`).join('') : '<span class="text-muted text-xs">empty</span>'}</div>`;
    const opts = addablePieces(b);
    if (freeEdit() && opts.length) h += `<div class="tm-row"><span class="tm-lbl">Add a treaty</span><select id="tm-b-add">${opts.map(([t, pc]) => `<option value="${t}">${ESC(pc.name)}</option>`).join('')}</select>
      <button class="btn-secondary btn-sm" data-bact="add">Add</button></div>`;
  } else h += `<div class="tm-row text-muted text-xs">Click a box of the Diplomacy Chart to add or take away an alliance or a war; click a Treaty box for its treaties. The royals move by themselves with the weddings below.</div>`;
  h += weddingTools(ro);
  h += `<div id="tm-b-msg" class="tm-msg">${_bnote}</div>`;
  box.innerHTML = h;
  wireBoardSide(box);
}
let _bnote = '';   // the last roll's result, kept across redraws of the side panel
function bmsg(t) { _bnote = t || ''; const e = document.getElementById('tm-b-msg'); if (e) e.innerHTML = _bnote; }
function dowryMod(bride, cp) { return cp <= 0 ? 0 : bride === 'john' ? 4 : cp - 1; }   // the heir takes the full +4 for a single CP
function weddingTools(ro) {
  const w = W(), t = turnNow(), gv = S.game.game_variables || {};
  const rows = Object.keys(BRIDES).map(b => {
    const nm = `<strong>${ESC(royalName(b))}</strong>`;
    if (ROYAL_TURN[b] > t && !marriageOn(b)) return `<div class="tm-row"><span class="tm-lbl">${nm}</span><span class="text-muted text-xs">arrives on Turn ${ROYAL_TURN[b]}</span></div>`;
    if (!royalAlive(b)) return `<div class="tm-row"><span class="tm-lbl">${nm}</span><span class="text-muted text-xs">✝ dead</span></div>`;
    const x = marriageOn(b);
    if (x) return `<div class="tm-row"><span class="tm-lbl">${nm}</span>💍 married to <strong>${ESC(royalName(x))}</strong> <span class="text-muted text-xs">(alliance with ${HOUSE_NAME[SUITOR_HOUSE[x]]})</span></div>`;
    const sx = suitorOf(b), cp = w.dowry[b] || 0;
    if (!sx) return `<div class="tm-row"><span class="tm-lbl">${nm}</span><span class="text-muted text-xs">no suitor available</span></div>`;
    const alc = b === 'isabella' && sx === 'afonso' && gv.peace_alcacovas;
    return `<div class="tm-row"><span class="tm-lbl">${nm}</span><span>and ${ESC(royalName(sx))}</span>
      <span class="tm-acts"><span class="text-xs">dowry</span>
        ${!freeEdit() ? '' : `<button class="pip-minor-inf" data-bact="dowry" data-b="${b}" data-d="-1" ${cp <= 0 ? 'disabled' : ''}>−</button>`}
        <strong>${cp} CP</strong>
        ${!freeEdit() ? '' : `<button class="pip-minor-inf" data-bact="dowry" data-b="${b}" data-d="1" ${cp >= 5 || (b === 'john' && cp >= 1) ? 'disabled' : ''}>＋</button>`}
        <span class="text-muted text-xs">(+${dowryMod(b, cp)})</span>
        ${ro ? '' : alc ? `<button class="btn-primary btn-sm" data-bact="alcacovas">Alcaçovas: married now (1 VP)</button>`
          : `<button class="btn-primary btn-sm" data-bact="wed" data-b="${b}" ${cp < 1 ? 'disabled title="Promote the marriage first (at least 1 CP of dowry)"' : +w.rolled[b] === t ? 'disabled title="This wedding was rolled this turn: postponed until the next (19.1)"' : ''}>${+w.rolled[b] === t ? 'rolled this turn' : '🎲 Resolve'}</button>`}</span></div>`;
  }).join('');
  const atRisk = Object.keys(DEATH).filter(k => royalAlive(k) && (DEATH[k][t] || t >= 7));
  const deathDone = w.deathTurns.includes(t);
  const houses = alliedHouses(), all3 = houses.size === 3;
  return `<div class="tm-tool"><div class="tm-tool-head">Royal weddings (19): 2D6 + dowry, 9 or more marries them (1 VP to Spain)</div>${rows}
    <div class="tm-row"><span class="tm-lbl">Death table, Turn ${t}</span>${atRisk.length
      ? `<span class="text-xs">${atRisk.map(k => `${ESC(royalName(k))} (${!DEATH[k][t] ? 'dies' : DEATH[k][t][0] === DEATH[k][t][1] ? DEATH[k][t][0] : DEATH[k][t].join('–')})`).join(', ')}</span>
         ${!freeEdit() ? `<span class="text-muted text-xs">${deathDone ? 'rolled this turn' : 'CASTLE rolls as the phase ends'}</span>` : `<button class="btn-secondary btn-sm" data-bact="death" ${deathDone ? 'disabled' : ''}>${deathDone ? 'rolled this turn' : t >= 7 ? '✝ They die' : '🎲 Roll for them'}</button>`}`
      : '<span class="text-muted text-xs">nobody at risk this turn</span>'}</div>
    ${royalAlive('john') && t <= 4 ? '<div class="tm-row text-xs text-muted">The table printed on the board says that John dies on 1–4 in Turn 4. CASTLE follows the rulebook (19.3): only on a 1.</div>' : ''}
    <div class="tm-row"><span class="tm-lbl">France isolated (19.2)</span><span class="text-xs">${houses.size} of 3 dynastic alliances${houses.size ? ` (${[...houses].map(h => HOUSE_NAME[h]).join(', ')})` : ''}</span>
      ${all3 && !ro ? `<button class="btn-secondary btn-sm" data-bact="isolated" ${w.isolated.includes(t) ? 'disabled' : ''}>${w.isolated.includes(t) ? 'awarded this turn' : '+1 VP to Spain'}</button>` : ''}</div></div>`;
}
// The server resolves them (backend castle/games/tm/weddings.py): the dice,
// the marriage and its VP, the deaths and the dowries lost, France isolated;
// the page shows the result and reloads.
async function weddingAction(action, bride) {
  const r = await S.ctx.api.tmWeddings(S.game.id, { action, bride: bride || null }, S.ctx.faction());
  S.ctx.reload();
  if (action === 'wedding') bmsg(`${r.dice[0]}+${r.dice[1]} +${r.mod} = <strong>${r.total}</strong>: ${r.married ? 'married, 1 VP to Spain.' : 'marriage postponed; the dowry stays.'}`);
  else if (action === 'death') bmsg(r.rolls.map(x => `${ESC(x.name)}: ${x.die == null ? '' : `${x.die}, `}<strong>${x.dies ? 'dies' : 'lives'}</strong>`).join(' · '));
}
function wireBoardSide(box) {
  box.querySelectorAll('[data-pick]').forEach(b => b.addEventListener('click', () => { _sel = S.markers[+b.dataset.pick]; S.pctrl.select(_sel); renderBoardSide(); }));
  box.querySelectorAll('[data-bact]').forEach(b => b.addEventListener('click', async () => {
    const act = b.dataset.bact;
    if (b.disabled) return;
    try {
      if (act === 'cancel') _sel = null;
      else if (act === 'move') { const to = document.getElementById('tm-b-dest').value; if (to) movePiece(_sel, to); _sel = null; }
      else if (act === 'flip') { if (_sel.face === 'back') delete _sel.face; else _sel.face = 'back'; persist(`⇄ ${pieceName(_sel)} (${where(_sel.space)})`); }
      else if (act === 'remove') { const m = _sel; S.markers = S.markers.filter(x => x !== m); _sel = null; persist(`✕ ${pieceName(m)} taken off (${where(m.space)})`); }
      else if (act === 'add') {
        const t = document.getElementById('tm-b-add').value;
        if (t) { const m = { kind: 'piece', type: t, space: _slot }; S.markers.push(m); persist(`＋ ${pieceName(m)} → ${where(_slot)}`); }
      }
      else if (act === 'dipadd') {
        const m = { kind: 'piece', type: 'allied', space: _slot }; if (b.dataset.face) m.face = 'back';
        S.markers.push(m); persist(`${m.face ? '⚔ War' : '🤝 Alliance'}: ${slotOf(_slot)[1].name}`);
      }
      else if (act === 'dipflip') {
        const m = S.markers.find(x => x.space === _slot && x.type === 'allied');
        if (m) { if (m.face === 'back') delete m.face; else m.face = 'back'; persist(`${m.face ? '⚔ War' : '🤝 Alliance'}: ${slotOf(_slot)[1].name}`); }
      }
      else if (act === 'dipdel') {
        const m = S.markers.find(x => x.space === _slot && x.type === 'allied');
        if (m) { S.markers = S.markers.filter(x => x !== m); persist(`✕ ${m.face === 'back' ? 'War' : 'Alliance'} ended: ${slotOf(_slot)[1].name}`); }
      }
      else if (act === 'dowry') {
        const w = W(), br = b.dataset.b, was = w.dowry[br] || 0;
        w.dowry[br] = Math.max(0, Math.min(br === 'john' ? 1 : 5, was + +b.dataset.d));
        if (!w.dowry[br]) delete w.dowry[br];
        persistVar('wed', `💍 Promote Marriage: ${royalName(br)} and ${royalName(suitorOf(br))}, dowry ${was} → ${w.dowry[br] || 0} CP`);
      }
      else if (act === 'wed') await weddingAction('wedding', b.dataset.b);
      else if (act === 'alcacovas') await weddingAction('alcacovas');
      else if (act === 'death') await weddingAction('death');
      else if (act === 'isolated') await weddingAction('isolated');
    } catch (e) { bmsg(ESC(onlyLost('Not done: ' + e.message))); return; }
    renderDiplo(); renderPanel(); renderBoxes(); draw();
  }));
}

// ── Victory Points (PIP's VP cards; 22.3) ─────────────────────────────────
// Base VP from the map; the VP markers each player holds, the corsair track
// for the Muslim player. Card markers, fortresses and the card boxes are kept
// here too: they are what the power cards held.
// France's North Sea Trade box: the trade improvement markers (0-4), +1 each on the Winter North Sea
// trade roll once the Treaty of Étaples is signed. France buys them with 2 CP in its impulse (the action
// menu); only the moderator corrects the count by hand (owner, 11 December 2026; backend /tm/ns-improvements).
function nsTradeRow(gv, ed) {
  const n = Math.max(0, Math.min(4, +(gv.tm_ns_improvements || 0)));
  const etaples = !!(((gv.tm_vp || {}).flags || {}).france || {}).etaples;
  const marks = n ? Array.from({ length: n }, () => boardImg({ kind: 'piece', type: 'north_sea' }, 22)).join('') : '<span class="text-muted text-xs">empty</span>';
  return `<div class="pip-vp-cardsrow tm-ns-row" title="Bought with 2 CP in France's impulse (action menu), four a game. Only the moderator corrects the count by hand.">
    <span>🚢 North Sea Trade box <span class="text-muted text-xs">(${etaples ? `+${n} on the Winter trade roll` : 'they count once the Treaty of Étaples is signed'})</span><br>${marks}</span>
    <span style="white-space:nowrap">${!ed ? '' : `<button class="pip-vp-ex" data-ns="-1" ${n <= 0 ? 'disabled' : ''} title="Moderator: remove a marker">−</button> `}<strong id="tm-ns-count">${n}</strong> / 4${!ed ? '' : ` <button class="pip-vp-ex" data-ns="1" ${n >= 4 ? 'disabled' : ''} title="Moderator: add a marker (France buys them with 2 CP in the action menu)">＋</button>`}</span></div>`;
}
const CARD_FLAGS = {
  muslim: [['university', 'University']],
  spain: [['university', 'University'], ['tech', 'Maritime technology']],
  france: [['university', 'University'], ['etaples', 'Treaty of Étaples'], ['senlis', 'Treaty of Senlis']],   // the North Sea Trade box has its own row (nsTradeRow)
  portugal: [['university', 'University'], ['tech', 'Maritime technology']],
};
const VP_START = {
  store: { muslim: [{ type: 'vp_granada', label: 'Granada', vp: 1 }, { type: 'vp_anfa_m', label: 'Anfa (Muslim)', vp: 1 }],
    portugal: [], spain: [], france: [] },   // Roussillon is a status VP, read from the map (computeVP)
  cards: { muslim: [], portugal: [], spain: [], france: [] },   // France's setup +1 is the Perpignan card, computed below
  forts: { muslim: 2, portugal: 2, spain: 2, france: 2 },
  corsairs: 0, flags: {},
};
function vpFrom(raw) {
  const s = raw && typeof raw === 'object' ? raw : J(VP_START);
  const out = { store: {}, cards: {}, forts: {}, corsairs: Math.max(0, Math.min(12, Number(s.corsairs) || 0)), flags: {} };
  PLAYERS.forEach(p => {
    out.store[p] = (s.store?.[p] || []).filter(x => !ROUSSILLON_VP.has(x.type)).map(x => ({ type: x.type || null, label: String(x.label || ''), vp: Number(x.vp) || 0 }));
    out.cards[p] = (s.cards?.[p] || []).filter(m => m.note !== '1470 setup')
      .map(m => ({ sign: Number(m.sign) < 0 ? -1 : 1, note: String(m.note || ''), perm: !!m.perm }));
    out.forts[p] = Number.isInteger(s.forts?.[p]) ? s.forts[p] : 2;
    out.flags[p] = Object.assign({}, s.flags?.[p] || {});
  });
  return out;
}
// 20.6 / 20.7: whoever controls both Perpignan and Ceret gains 1 VP, only while
// it holds them; computed from the map, so the old markers are left out.
const ROUSSILLON_VP = new Set(['vp_roussillon_f', 'vp_roussillon_s']);
// 22.3 VP the server works out from the map (castle/tm_vp.py conditional): left
// out of the card's own markers, shown from game_variables.tm_vp_cond.
const CONDITIONAL_VP = new Set(['vp_granada', 'vp_anfa_m', 'vp_anfa_p', 'vp_tunis', 'vp_oran_m', 'vp_oran_s', 'vp_bejaia_m',
  'vp_bejaia_s', 'vp_naples_s', 'vp_naples_f', 'vp_milan_f', 'vp_metz_f', 'vp_ragusa_s', 'vp_ragusa_f', 'vp_ragusa_p',
  'vp_ragusa_m', 'vp_canaries', 'vp_gran_canaria', 'vp_tenerife', 'vp_allah', 'vp_atlantic_3']);
// Worked out here from the map the page holds (as castle/tm_vp.py conditional), so
// a map change shows at once; the once-only facts (Allah is Great, Atlantic Coast
// Supremacy) come from the server's tm_vp_once.
const CANARY = { 'Gran Canaria': ['galdar', 'telde', 'real_de_las_palmas'], Tenerife: ['anaza', 'acentejo', 'la_laguna', 'taoro'],
  'El Hierro': ['el_hierro'], Fuerteventura: ['fuerteventura'], 'La Gomera': ['la_gomera'], Lanzarote: ['lanzarote'], 'La Palma': ['benahoare'] };
// 12.4: a space in unrest (for all but the Nasrid, a Morisco Uprising marker too, 20.1) counts for no
// objective that requires its control; one with Plague does (as castle/tm_vp.py _Map.holder)
function inUnrest(sid) {
  const c = controllerOf(sid);
  return S.markers.some(m => m.space === sid && ((m.kind === 'status' && m.type === 'unrest')
    || (m.kind === 'piece' && m.type === 'moriscos_up' && c !== 'nasrid' && c !== 'morisco')));
}
function objectiveHolder(sid) { return inUnrest(sid) ? null : playerOf(controllerOf(sid)); }
function condAll() {
  const gv = S.game.game_variables || {}, once = gv.tm_vp_once || {}, rulers = gv.rulers || {};
  const out = Object.fromEntries(PLAYERS.map(p => [p, []]));
  const held = objectiveHolder;
  const add = (p, type, label, vp) => out[p].push({ type, label, vp });
  if (held('granada') === 'muslim') add('muslim', 'vp_granada', 'Granada', 1);
  if (held('anfa') === 'muslim') add('muslim', 'vp_anfa_m', 'Anfa', 1);
  if (held('anfa') === 'portugal') add('portugal', 'vp_anfa_p', 'Anfa', 2);
  if (gv.algiers_regency && held('tunis') === 'muslim') add('muslim', 'vp_tunis', 'Tunis (after the Algiers Regency)', 1);
  if (gv.cisneros_regent) [['oran', 'Oran'], ['bejaia', 'Béjaïa']].forEach(([sid, nm]) => {
    if (held(sid) === 'muslim') add('muslim', `vp_${sid}_m`, `${nm} (after Cardinal Cisneros Regent)`, 1);
  });
  if (once.allah) add('muslim', 'vp_allah', `Allah is Great: Rome taken (Turn ${once.allah})`, 5);
  if (rulers.spain === 'cardinal_cisneros') {
    [['oran', 'Oran'], ['bejaia', 'Béjaïa']].forEach(([sid, nm]) => { if (held(sid) === 'spain') add('spain', `vp_${sid}_s`, `${nm} (Cisneros ruler)`, 1); });
    if (held('badis') === 'spain' && held('melilla') === 'spain') add('spain', 'vp_badis_melilla', 'Badis and Melilla (Cisneros ruler)', 1);
  }
  if (gv.naples_dissolved) {
    const strat = S.def.spaces.filter(sp => sp.home === 'naples' && sp.type === 'strategic').map(sp => sp.id);
    [['spain', 'vp_naples_s'], ['france', 'vp_naples_f']].forEach(([p, t]) => {
      if (held('naples') === p && strat.filter(x => held(x) === p).length >= 2) add(p, t, 'Dynastic rights over Naples', 1);
    });
  }
  if (held('metz') === 'france') add('france', 'vp_metz_f', 'Metz', 1);
  if (held('milan') === 'france') add('france', 'vp_milan_f', 'Milan', 1);
  const ff = ((S.vars.vp.cur.flags || {}).france) || {};
  if (ff.etaples && ff.senlis && gv.treaty_barcelona && held('milan') === 'france'
      && [held('nice'), held('modena')].includes('france') && [held('florence'), held('venice'), held('genoa')].includes('france')) {
    add('france', 'vp_treaties', 'Turning to Italy: the three treaties, Milan, Nice or Modena, Florence, Venice or Genoa', 2);
  }
  const r = held('ragusa');
  if (PLAYERS.includes(r)) add(r, 'vp_ragusa_' + { spain: 's', france: 'f', portugal: 'p', muslim: 'm' }[r], 'Ragusa', 1);
  const owners = {};
  Object.entries(CANARY).forEach(([isl, sps]) => { const ps = new Set(sps.map(held)); owners[isl] = ps.size === 1 ? [...ps][0] : null; });
  [['Gran Canaria', 'vp_gran_canaria'], ['Tenerife', 'vp_tenerife']].forEach(([isl, t]) => { if (PLAYERS.includes(owners[isl])) add(owners[isl], t, isl, 1); });
  const alls = new Set(Object.values(owners));
  if (alls.size === 1 && PLAYERS.includes([...alls][0])) add([...alls][0], 'vp_canaries', 'All seven Canary Islands', 1);
  const atl = once.atlantic && typeof once.atlantic === 'object' ? once.atlantic : null;
  if (atl && !atl.lost) add('portugal', 'vp_atlantic_3', `Atlantic Coast Supremacy (Turn ${atl.turn})`, 3);
  return out;
}
function condVP(p) { return condAll()[p] || []; }
function roussillonHolder() {
  const a = objectiveHolder('perpignan'), b = objectiveHolder('ceret');
  return a && a === b && (a === 'spain' || a === 'france') ? a : null;
}
function vpLabel(t) { return (pieceDef(t).name || t).replace(/\s*\(-?\d+ VP\)$/, ''); }
// Who may earn each VP marker that does not name its power, per 22.3 (Special
// VP by power, Bonus VP for anyone) and the cards that award them. A marker
// missing here is a Bonus VP open to every player (Headline Event, Canaries,
// Overseas voyages 1 VP...).
const VP_OWNERS = {
  vp_granada: ['muslim'], vp_gibraltar: ['muslim'], vp_otranto: ['muslim'], vp_zahara: ['muslim'], vp_tunis: ['muslim'],
  vp_allah: ['muslim'], vp_alhambra: ['muslim'], vp_wako: ['muslim'],
  vp_disaster_1: ['muslim', 'france'], vp_disaster_2: ['muslim', 'france'],
  vp_alcacovas_1: ['portugal', 'spain'], vp_alcacovas_3: ['portugal'], vp_atlantic_3: ['portugal'],
  vp_beltr_res: ['portugal'], vp_henry: ['portugal'], vp_joanna: ['portugal'], vp_settlements_p: ['portugal'],
  vp_tordesillas_vp: ['portugal'], vp_tribal: ['portugal'], vp_master_1: ['portugal'], vp_master_2: ['portugal'], vp_master_3: ['portugal'],
  vp_spice_1: ['muslim', 'spain', 'france'], vp_spice_2: ['portugal'],
  vp_boabdil: ['spain'], vp_isolated_france: ['spain'], vp_reconquista: ['spain'], vp_spanish_forts: ['spain'], vp_wedding: ['spain'],
  vp_barcelona_vp: ['spain', 'france'], vp_tv_c: ['spain', 'france', 'portugal'],
  vp_burgundy_war: ['france'], vp_brittany_war: ['france'], vp_consolidation: ['france'], vp_italy_master: ['france'],
  vp_jews: ['france'], vp_lorenzo: ['france'], vp_remences: ['france'], vp_renaissance: ['france'],
  // 21.7: a Christian power at war with the Papacy that gives back Rome or Ravenna; 22.3 lists it under the Muslim
  vp_borgia: ['spain', 'france', 'portugal', 'muslim'],
};
function vpTypesFor(pl) {
  const tag = { muslim: 'Muslim', spain: 'Spain', france: 'France', portugal: 'Portugal' }[pl];
  return Object.entries(S.def.pieces).filter(([t, pc]) => {
    if (pc.group !== 'vp') return false;
    if (t === 'vp_nasrid_res' || ROUSSILLON_VP.has(t) || CONDITIONAL_VP.has(t)) return false;   // the server adds these from the map
    if (t.startsWith('noble_vp_')) return pl === 'france';
    if (VP_OWNERS[t]) return VP_OWNERS[t].includes(pl);
    // a Leader Captive marker is the capturer's, and each player wins it once
    if (t.startsWith('vp_captive_') && (S.vars.vp.cur.store[pl] || []).some(x => x.type === t)) return false;
    const k = /\((Muslim|Spain|France|Portugal)\)/.exec(pc.name);
    return !k || k[1] === tag;
  }).map(([t, pc]) => ({ type: t, label: vpLabel(t), vp: pc.value })).sort((a, b) => a.label.localeCompare(b.label));
}
function computeVP() {
  const V = S.vars.vp.cur;
  const out = Object.fromEntries(PLAYERS.map(p => [p, { base: 0, spaces: [], items: 0, corsairs: 0, home: [], keys: [], strat: [] }]));
  const blocked = new Set(S.markers.filter(m => m.kind === 'status' && (m.type === 'unrest' || m.type === 'plague')).map(m => m.space));
  const uprising = new Set(S.markers.filter(m => m.kind === 'piece' && m.type === 'moriscos_up').map(m => m.space));
  const gv0 = S.game.game_variables || {};
  S.def.spaces.forEach(sp => {
    // as the server (tm_vp.py): Algiers nobody's until the Algiers Regency, a Berber home key afterwards (20.2)
    const typ = typeNow(sp);
    if ((typ !== 'key' && typ !== 'strategic') || !inPlay(sp) || blocked.has(sp.id)) return;
    if (sp.id === 'algiers' && !gv0.algiers_regency) return;
    const home = sp.id === 'algiers' ? 'north_africa' : sp.home;
    const who = controllerOf(sp.id), pl = playerOf(who);
    if (!pl || (uprising.has(sp.id) && who !== 'nasrid' && who !== 'morisco')) return;      // 20.1: Unrest for all but the Nasrids
    const two = typ === 'key' && ['france', 'north_africa', 'portugal'].includes(who) && (home === who || sp.home2 === who);
    out[pl].base += two ? 2 : 1;
    out[pl].spaces.push(sp.name + (two ? ' ×2' : ''));
    (two ? out[pl].home : typ === 'key' ? out[pl].keys : out[pl].strat).push(sp.name);
  });
  // Ottomans Seize Otranto: 2 VP to the Muslim while he holds Otranto (server: tm_vp.py)
  if ((S.game.game_variables || {}).otranto_seized && objectiveHolder('otranto') === 'muslim') {
    out.muslim.base += 2; out.muslim.spaces.push('Otranto ×2'); out.muslim.otranto = 2;
  }
  const nres = ((S.game.game_variables || {}).tm_nasrid_resistance || []).length;   // −1 per Victory Phase (server)
  const rous = roussillonHolder();
  PLAYERS.forEach(p => {
    out[p].roussillon = p === rous ? 1 : 0;
    out[p].items = (V.store[p] || []).filter(x => !CONDITIONAL_VP.has(x.type)).reduce((t, x) => t + (Number(x.vp) || 0), 0);
    out[p].cond = condVP(p).reduce((t, x) => t + (Number(x.vp) || 0), 0);
    out[p].corsairs = p === 'muslim' ? V.corsairs : 0;
    out[p].nasrid = p === 'spain' ? -nres : 0;
    out[p].total = out[p].base + out[p].items + out[p].corsairs + out[p].nasrid + out[p].roussillon + out[p].cond;
  });
  return out;
}
// The main power's home keys a player must hold for the automatic victory
// (22.2): Algiers counts once the Algiers Regency is played, whoever holds it (20.2).
function requiredHomeKeys(pl) {
  return MAIN_HOME_KEYS[pl].filter(k => inPlay(spaceOf(k)) && (k !== 'algiers' || !!(S.game.game_variables || {}).algiers_regency));
}
// Tui, a key with a square marker while the Beltranejos hold it (20.4, TM-107; the server's tm_autowin_players)
const tuiKey = (pl) => pl === 'portugal' && !!(S.game.game_variables || {}).tui_key && controllerOf('tui') === 'beltranejos';
// Keys held beyond a player's own home keys: one square leaves the card for
// each; the last box of the row is Autowin.
function keysBeyondHome(pl) {
  let n = 0;
  S.def.spaces.forEach(sp => {
    if (sp.type !== 'key' || !inPlay(sp)) return;
    if (playerOf(controllerOf(sp.id)) === pl && !MAIN_HOME_KEYS[pl].includes(sp.id)) n++;
  });
  return n + (tuiKey(pl) ? 1 : 0);
}
// The automatic victory (22.2) as the server checks it: every home key held
// (Spain has none to hold) and every square marker on the map, no key with
// Unrest or Plague counting. `missing` is how many keys stand between the
// player and it.
function autowinStatus(pl) {
  const blocked = new Set(S.markers.filter(m => m.kind === 'status' && (m.type === 'unrest' || m.type === 'plague')).map(m => m.space));
  const req = requiredHomeKeys(pl), main = MAIN_POWER[pl];
  const homeOut = req.filter(k => controllerOf(k) !== main || blocked.has(k));
  let beyond = 0;
  const stopped = [];
  S.def.spaces.forEach(sp => {
    if (sp.type !== 'key' || !inPlay(sp) || MAIN_HOME_KEYS[pl].includes(sp.id)) return;
    if (playerOf(controllerOf(sp.id)) !== pl) return;
    if (blocked.has(sp.id)) stopped.push(sp.name); else beyond++;
  });
  if (tuiKey(pl)) { if (blocked.has('tui')) stopped.push(spaceOf('tui').name); else beyond++; }
  const need = SQ_BOXES[pl];
  return { missing: homeOut.length + Math.max(0, need - beyond), homeOut: homeOut.map(k => spaceOf(k).name), beyond, need, stopped };
}
// Under the map: whoever is one or two keys from the automatic victory.
function renderAutowinAlert() {
  const el = document.getElementById('tm-autowin-alert');
  if (!el) return;
  const gv = S.game.game_variables || {};
  const close = gv.tm_victory ? [] : PLAYERS.map(p => [p, autowinStatus(p)]).filter(([, a]) => a.missing >= 1 && a.missing <= 2);
  el.hidden = !close.length;
  el.innerHTML = close.map(([p, a]) => {
    const why = [];
    if (a.need > a.beyond) why.push(`${a.beyond} of ${a.need} square markers on the map`);
    if (a.homeOut.length) why.push(`home key${a.homeOut.length > 1 ? 's' : ''} still to hold: ${a.homeOut.join(', ')}`);
    if (a.stopped.length) why.push(`not counting, Unrest or Plague: ${a.stopped.join(', ')}`);
    return `<div class="tm-autowin-row">⚠️ ${pswatch(p)} <strong>${PLAYER_LABEL[p]}</strong> is <strong>${a.missing} key${a.missing > 1 ? 's' : ''}</strong> from the automatic victory (22.2) <span class="text-muted text-xs">· ${ESC(why.join(' · '))}</span></div>`;
  }).join('');
}
// ── The printed Power Boards (the Player Cards), drawn from the game state,
// read only: everything they show is also in the tables below them.
const HC_WORD = { in_hand: ['In hand', 'tm-lbl-hand'], hc_discarded: ['Played', 'tm-lbl-played'], discarded: ['Played', 'tm-lbl-played'],
  in_play: ['On the table', 'tm-lbl-played'], headlines_committed: ['Headline', 'tm-lbl-played'], removed: ['Removed', 'tm-lbl-gone'] };
const RULER_START = { muslim: 'muley_hacen', portugal: 'afonso_v', spain: 'catholic_monarchs', france: 'louis_xi' };
// The card that makes each ruler (img/tm-cards): laid on the Power Board as printed (the table, 14 Dec 2026)
const RULER_CARD = { charles_viii: 'TM-018', joao_ii: 'TM-020', boabdil: 'TM-025', el_zagal: 'TM-026', manuel_i: 'TM-035',
  cardinal_cisneros: 'TM-037', ferdinand_ii: 'TM-038', louis_xii: 'TM-040', sultans_of_fez: 'TM-131' };
const RULER_PORTRAIT = { boabdil: 'boabdil', el_zagal: 'el_zagal', joao_ii: 'joao_ii', manuel_i: 'manuel_i',
  charles_viii: 'charles_viii', louis_xii: 'louis_xii', ferdinand_ii: 'ferdinand' };   // a counter of the same person
function rulerCard(p) {
  const eff = S.ctx.ruler ? S.ctx.ruler(p) : null;
  if (!eff || eff.key === RULER_START[p]) return null;
  const lid = RULER_PORTRAIT[eff.key], has = lid && (S.def.leaders || []).some(l => l.id === lid);
  return { kind: 'card', derived: true, card: RULER_CARD[eff.key] || null, portrait: has ? { kind: 'leader', id: lid } : null, glyph: has ? null : '♛',
    title: `${eff.name}: Charisma ${eff.bonus_cards} cards, Admin rating ${eff.admin ?? '–'}${eff.extra ? ' · ' + eff.extra : ''}${(eff.modifiers || []).length ? ' · ' + eff.modifiers.join('; ') : ''}`,
    lines: [{ t: eff.name, s: 0.085, b: true, gap: 0.6 }, { t: `Charisma: ${eff.bonus_cards} Cards`, s: 0.065 },
      { t: `Admin rating: ${eff.admin ?? '–'}`, s: 0.065 }, ...(eff.extra ? [{ t: eff.extra, s: 0.05, i: true }] : []),
      ...(eff.modifiers || []).map(t => ({ t, s: 0.045, i: true }))] };
}
function powerBoardPieces(p) {
  const out = [], V = S.vars.vp.cur, gv = S.game.game_variables || {}, sid = (s) => `pb.${p}.${s}`;
  const rc = rulerCard(p);
  if (rc) out.push(Object.assign(rc, { space: sid('ruler') }));
  const add = (m, s) => out.push(Object.assign({}, m, { derived: true, solid: true, space: sid(s) }));
  // square markers still on the card: one leaves for each key held beyond home
  const N = SQ_BOXES[p], kb = Math.min(N, keysBeyondHome(p));
  for (let k = kb + 1; k <= N; k++) add({ kind: 'control', power: MAIN_POWER[p], shape: 'square', title: `Square marker still on the card (${kb} on the map: ${kb} VP)` }, `sq.${k}`);
  // a home key held by another power
  MAIN_HOME_KEYS[p].forEach(k => {
    const c = controllerOf(k);
    if (c && c !== MAIN_POWER[p] && inPlay(spaceOf(k))) add({ kind: 'control', power: c, shape: 'square', title: `${spaceOf(k).name} is held by ${powerName(c)}: needed for the autowin` }, `home.${k}`);
  });
  if (p === 'muslim') add({ kind: 'piece', type: 'corsairs', title: `Corsairs: ${V.corsairs} VP` }, `cors.${V.corsairs || 0}`);
  if (p === 'spain') (gv.tm_nasrid_resistance || []).forEach(t => add({ kind: 'piece', type: 'vp_nasrid_res', title: `Nasrid Resistance, Turn ${t}: −1 VP` }, `nasrid.${t}`));
  for (let i = 1; i <= Math.min(2, V.forts[p] || 0); i++) add({ kind: 'status', type: 'fortress', title: 'Fortress still to place' }, `fort.${i}`);
  const fl = V.flags[p] || {}, ch = { muslim: 'm', spain: 's', france: 'f', portugal: 'p' }[p];
  if (fl.university) add({ kind: 'piece', type: 'univ_rise_' + ch, title: 'University' }, 'univ');
  if (fl.tech && S.def.pieces['mtech_' + ch]) add({ kind: 'piece', type: 'mtech_' + ch, title: 'Maritime technology' }, 'tech');
  if (p === 'france') {
    if (fl.etaples) add({ kind: 'piece', type: 'etaples', title: 'Treaty of Étaples' }, 'treaty.etaples');
    if (gv.treaty_barcelona) add({ kind: 'piece', type: 'barcelona', title: 'Treaty of Barcelona' }, 'treaty.barcelona');
    if (fl.senlis) add({ kind: 'piece', type: 'senlis', title: 'Treaty of Senlis' }, 'treaty.senlis');
    const ns = +gv.tm_ns_improvements || 0;
    for (let i = 0; i < ns; i++) add({ kind: 'piece', type: 'north_sea', title: `North Sea Commerce: ${ns} improvement${ns > 1 ? 's' : ''}` }, 'northsea');
    S.markers.filter(m => m.space === 'england_garrison').forEach(m => add(Object.assign({}, m, { title: 'Garrison against England' }), 'garrison'));
  }
  S.markers.filter(m => m.space === 'dungeon.' + p && m.kind === 'leader').forEach(m => add({ kind: 'leader', id: m.id, title: `In the dungeon: ${leaderOf(m.id)?.name || m.id}` }, 'dungeon'));
  // the card markers sit on the ruler's card; the VP markers in their box
  (V.cards[p] || []).concat(derivedCardMarkers(p)).forEach(m => add({ kind: 'piece', type: m.sign < 0 ? 'card_minus' : 'card_plus', title: `${m.sign < 0 ? '−1' : '+1'} Card${m.note ? ': ' + m.note : ''}` }, 'ruler'));
  condVP(p).concat((V.store[p] || []).filter(it => !CONDITIONAL_VP.has(it.type)))
    .forEach(it => { if (it.type && S.def.pieces[it.type]) add({ kind: 'piece', type: it.type, title: `${it.label}: ${it.vp > 0 ? '+' : ''}${it.vp} VP` }, 'vp'); });
  // the resources in its Warehouse: face up to their owner only (see resFace)
  (((S.faces || {}).warehouses || {})[p] || []).forEach(r => add(resourcePiece(r.deck_type, r.hidden ? null : r, null, 'Warehouse: '), 'warehouse'));
  // School of Sagres played as an event: the card is laid on its printed box,
  // as at the table (the moderator, 15 Dec 2026); its Naos rule lasts Turns 1 and 2 (20.3)
  if (p === 'portugal' && gv.tm_sagres_played) {
    const on = (+S.game.current_turn || 1) <= 2;
    out.push({ kind: 'card', space: sid('sagres'), card: 'TM-091', derived: true,
      title: `School of Sagres, Henry the Navigator (TM-091): played as an event${on ? ', in force this turn' : '; its Naos rule ended with Turn 2'}` });
    out.push({ kind: 'label', space: sid('sagres'), text: on ? 'Played · in force' : 'Played', cls: on ? 'tm-lbl-hand' : 'tm-lbl-played', size: 26, dy: -40,
      title: on ? 'Played as an event: in force during Turns 1 and 2' : 'Played as an event: its Naos rule ended with Turn 2' });
  }
  // its Home Cards, in the order printed (by number)
  (S.homeCards || []).filter(c => c.home_card_faction === p).sort((a, b) => String(a.card_natural_id).localeCompare(String(b.card_natural_id)))
    .forEach((c, i) => {
      const [w, cls] = HC_WORD[c.state] || [c.state, ''];
      const away = c.state === 'in_hand' && c.holder && c.holder !== p ? ` (${PLAYER_LABEL[c.holder] || c.holder})` : '';
      out.push({ kind: 'label', space: sid(`hc.${i}`), text: w + away, cls, size: 26, dy: -40, title: `${c.name}: ${w}${away}` });
    });
  return out;
}
function renderPowerBoards() {
  const host = document.getElementById('tm-pb-host');
  // in impulse order, as everywhere else
  const boards = [...(S.def.powerBoards || [])].sort((a, b) => PLAYERS.indexOf(a.id) - PLAYERS.indexOf(b.id));
  if (!host || !boards.length) return;
  if (!S.pbctrl || !host.querySelector('.tm-pb-canvas')?.firstChild) {
    S.pbctrl = {};
    host.innerHTML = `<details class="tm-pb" open><summary>The printed Power Boards <span class="text-muted text-xs">· drawn from the game · a Dungeon or the Garrison against England opens its box · the VP are counted one by one below</span></summary>
      <div class="tm-pb-grid">${boards.map(b => `<div class="tm-pb-one"><div class="tm-pb-name">${pswatch(b.id)} ${ESC(b.name)}</div><div class="tm-pb-canvas tm-panel-canvas" data-pb="${b.id}"></div></div>`).join('')}</div></details>`;
    const onSlotClick = (id) => {
      const k = /^pb\.(\w+)\.(dungeon|garrison)$/.exec(id); if (!k) return;
      showTab('map'); onPlaceClick(k[2] === 'dungeon' ? 'dungeon.' + k[1] : 'england_garrison');
      tmScrollTo(document.getElementById('tm-place-panel'));
    };
    boards.forEach(b => { S.pbctrl[b.id] = window.TmBoard.renderPanel(host.querySelector(`[data-pb="${b.id}"]`), b, S.def, { markers: [], onSlotClick }); });
  }
  boards.forEach(b => S.pbctrl[b.id]?.setMarkers(powerBoardPieces(b.id)));
}
// ── Cards next turn (8.3): the ruler's Charisma, Aragon's kingdoms (20.6),
// France's noble houses and Perpignan (20.7), then the +1/−1 Card markers.
// Markers drawn from the game state are listed with the ones on the card.
const naKeys = () => ['marrakech', 'fez', 'tangier', 'tlemcen', ...((S.game.game_variables || {}).algiers_regency ? ['algiers'] : [])];   // Algiers stays independent until the Algiers Regency
const PT_KEYS = ['ceuta', 'coimbra', 'oporto', 'lisbon'];
const ARAGON_KINGDOMS = [
  { k: 'valencia', name: 'Valencia', turns: 'all', space: 'valencia', min: 4 },
  { k: 'catalonia', name: 'Catalonia', turns: 'all', space: 'barcelona', min: 3 },
  { k: 'mallorca', name: 'Mallorca', turns: 'odd', space: 'mallorca', min: 6 },
  { k: 'sardinia', name: 'Sardinia', turns: 'odd', space: 'cagliari', min: 5 },
  { k: 'sicily', name: 'Sicily', turns: 'even', space: 'palermo', min: 4 },
  { k: 'roussillon', name: 'Roussillon', turns: 'even', space: 'perpignan', min: 6 },
];
const NOBLE_HOUSES = [
  { k: 'armagnac', name: 'Armagnac', space: 'auch' }, { k: 'orleans', name: 'Orléans', space: 'orleans' },
  { k: 'anjou', name: 'Anjou', space: 'poitiers' }, { k: 'bourbon', name: 'Bourbon', space: 'lyon' },
  { k: 'navarre', name: 'Foix-Navarre', space: 'pamplona' }, { k: 'alencon', name: 'Alençon', space: null },
];
function heldBy(pl, id) { return playerOf(controllerOf(id)) === pl; }
function spanishHolds(id) { return SPANISH.has(controllerOf(id)); }
function frenchHolds(id) {
  const c = controllerOf(id);
  return c === 'france' || (id === 'pamplona' && c === 'navarre' && S.vars.minors.cur.navarre.control === 'france');
}
// Foix-Navarre: 3 after taking Pamplona by assault, 5 when allied with Navarre (20.7)
function nobleLevel(h) {
  if (h === 'navarre' && S.vars.minors.cur.navarre.control === 'france') return 5;
  if (h === 'navarre' && controllerOf('pamplona') === 'france') return 3;
  const m = S.markers.find(x => x.kind === 'piece' && x.type === 'noble_' + h);
  const k = /^noble\.\w+\.(\d)$/.exec(m?.space || '');
  return k ? +k[1] : 0;
}
// The map's pieces as they are drawn: Foix-Navarre's marker is where Navarre puts it (20.7), whatever
// box it was left on; nobody moves it (a table, 29 Dec 2026: allied with France, and still on its first box).
function shownMarkers() {
  const at = S.vars?.minors?.cur?.navarre.control === 'france' ? '5' : controllerOf('pamplona') === 'france' ? '3' : 'start';
  return S.markers.map(m => (m.kind === 'piece' && m.type === 'noble_navarre' ? { ...m, space: `noble.navarre.${at}`, derived: true } : m));
}
// The checks a power makes in the Card Draw Phase of turn t.
function drawChecks(pl, t) {
  if (pl === 'spain') return ARAGON_KINGDOMS.filter(x => x.turns === 'all' || (x.turns === 'odd') === (t % 2 === 1)).map(x => ({
    k: x.k, name: x.name, why: spaceOf(x.space).name, eligible: spanishHolds(x.space) && !inUnrest(x.space), off: spanishHolds(x.space) ? 'in unrest' : 'not held', hit: d => d >= x.min, need: x.min === 6 ? '6' : `${x.min}–6` }));
  if (pl !== 'france') return [];
  const out = NOBLE_HOUSES.map(h => {
    const lv = nobleLevel(h.k);
    return { k: h.k, name: 'House of ' + h.name, why: h.space ? spaceOf(h.space).name : 'no space needed', eligible: lv > 0 && (!h.space || (frenchHolds(h.space) && !inUnrest(h.space))), off: !lv ? 'no roll' : frenchHolds(h.space) ? 'in unrest' : 'not held',
      hit: d => d <= lv, need: lv ? (lv === 1 ? '1' : `1–${lv}`) : 'loyalty 0' };
  });
  const loyal = NOBLE_HOUSES.filter(h => h.k !== 'navarre' && nobleLevel(h.k) >= 5).length;
  const roussillon = frenchHolds('perpignan') && !inUnrest('perpignan');
  out.push(loyal < 3
    ? { k: 'perpignan', name: 'Perpignan', why: 'Roussillon', eligible: roussillon, auto: true, need: 'automatic' }
    : { k: 'perpignan', name: 'Perpignan', why: `Roussillon; ${loyal} houses loyal`, eligible: roussillon, off: frenchHolds('perpignan') ? 'in unrest' : 'not held', hit: d => d <= 2, need: '1–2' });
  return out;
}
function derivedCardMarkers(pl) {
  const gv = S.game.game_variables || {}, busy = warOn, out = [];
  const lost = (keys, who) => keys.filter(k => inPlay(spaceOf(k)) && (!heldBy(who, k) || inUnrest(k))).map(k => spaceOf(k).name);
  if (pl === 'muslim') {
    if (gv.gibraltar_before_zahara || gv.gibraltar_controlled_by_nasrids) out.push({ sign: 1, note: 'Gibraltar taken before Zahara (permanent)' });
    else if (heldBy('muslim', 'ceuta')) out.push({ sign: 1, note: 'Ceuta held by a Muslim power' });
    const l = lost(naKeys(), 'muslim');
    if (l.length >= 2) out.push({ sign: -1, note: `North African home keys lost or in unrest: ${l.join(', ')}` });
    const christian = ['spain', 'france', 'portugal'].includes(papacyAllyPlayer());
    if (heldBy('muslim', 'rome')) out.push({ sign: 1, note: 'Rome held by the Muslim player' });
    if (!christian) out.push({ sign: 1, note: 'The Papacy has no Christian ally' });
  }
  if (pl === 'portugal') {
    const l = lost(PT_KEYS, 'portugal');
    if (l.length >= 2) out.push({ sign: -1, note: `Portuguese home keys lost or in unrest: ${l.join(', ')}` });
    if (busy('tribal_insurrection')) out.push({ sign: -1, note: 'Foreign war: Tribal Insurrection' });
  }
  if (pl === 'france' && busy('war_burgundy')) out.push({ sign: -1, note: 'Foreign war: Burgundy' });      // 20.9: a card for each
  if (pl === 'france' && busy('war_brittany')) out.push({ sign: -1, note: 'Foreign war: Brittany' });
  return out;
}
// Cards dealt from the deck to pl in the Card Draw Phase of turn t.
function handFor(pl, t) {
  const lines = [], eff = S.ctx.ruler ? S.ctx.ruler(pl) : null;
  lines.push(["Ruler's Charisma (Power Board)", eff?.bonus_cards ?? 0]);
  let pending = false;
  if (pl === 'spain') lines.push(['Kingdom of Aragon', t === 1 ? 2 : 1]);
  const checks = drawChecks(pl, t);
  checks.filter(c => c.auto && c.eligible).forEach(c => lines.push([`${c.name} (${c.why})`, 1]));
  pending = checks.some(c => c.eligible && !c.auto);   // rolled by the server just before the deal
  (S.vars.vp.cur.cards[pl] || []).concat(derivedCardMarkers(pl)).forEach(m => lines.push([(m.sign < 0 ? '−1 card: ' : '+1 card: ') + (m.note || 'marker'), m.sign]));
  return { lines, pending, total: Math.max(0, lines.reduce((n, l) => n + l[1], 0)) };
}
// The cards each player draws next turn are the server's now (backend
// castle/hand_sizes.py works them out after every change, as handFor does).
function pushHand() { /* nothing to send */ }
function handBlock(p) {
  const t = turnNow() + 1, h = handFor(p, t);
  const checks = drawChecks(p, t).filter(c => !c.auto);
  const rows = checks.map(c => `<div class="pip-vp-line item"><span>${ESC(c.name)} <span class="text-muted text-xs">(${ESC(c.why)})</span></span><span>${c.eligible ? ESC(c.need) : `<span class="text-muted">${c.off}</span>`}</span></div>`).join('');
  return `<div class="tm-hand"><div class="pip-vp-cardsrow"><span>Cards next turn <span class="text-muted text-xs">(Turn ${t}, from the deck)</span></span><strong>${h.total}${h.pending ? ' + rolls' : ''}</strong></div>
    <div class="pip-vp-lines">${h.lines.map(([l, n]) => `<div class="pip-vp-line item"><span>${ESC(l)}</span><span>${n >= 0 ? '+' : '−'}${Math.abs(n)}</span></div>`).join('')}</div>
    ${checks.length ? `<div class="tm-draw-head text-xs">Rolled by the server just before the deal (one card each)</div><div class="pip-vp-lines">${rows}</div>` : ''}</div>`;
}
// The VP are the server's now (backend castle/tm_vp.py works them out after
// every change, the same way computeVP does): the browser only shows them.
// Kept so the callers stay as they are.
function pushVP() { /* the server works the VP out; nothing to send */ }
function vpLog(t) { return `⭐ ${t}`; }
// ── Surrenders (22.1) ────────────────────────────────────────────────────
// The server checks and applies them in the Victory Determination Phase (and
// the Beltranejos' at the Treaty of Tordesillas too); each power card says
// whether its limited power has surrendered. Two steps are the players': Spain
// may declare the Nasrid surrender with Granada and one other Nasrid key, and
// after it the Muslim player moves up to four Nasrid land units to a North
// African home key, then confirms.
const SURRENDERS = { france: ['catalans_surrender', 'The Principality of Catalonia', 'when another major power holds Barcelona'],
  portugal: ['beltranejos_surrender', 'The Beltranejos', 'when they hold no home key or strategic home space, or with the Treaty of Tordesillas'],
  muslim: ['nasrids_surrender', 'The Nasrid Kingdom', 'when it holds none of Granada, Almería and Málaga, or when Spain declares it'] };
const NASRID_KEYS = ['granada', 'almeria', 'malaga'];
function nasridDeclarable() {
  const sp = (k) => SPANISH.has(controllerOf(k));
  return sp('granada') && (sp('almeria') || sp('malaga')) && NASRID_KEYS.some(k => controllerOf(k) === 'nasrid');
}
// Who stands surrendered right now (the server keeps the same reading in
// tm_power_status and journals every change): a major power with none of its
// home keys may not build; the Beltranejos' temporary surrender; the surrenders
// the coming Victory Phase will apply.
function homeKeysOf(pw) { return S.def.spaces.filter(sp => (typeNow(sp) === 'key' || sp.id === 'paris') && homesNow(sp).includes(pw) && inPlay(sp)).map(sp => sp.id); }
// 20.4: signed, in force or broken since (diplomacy.alcacovas_signed on the server)
const alcacovasSigned = (gv) => !!(gv.peace_alcacovas || gv.alcacovas_turn != null || gv.peace_alcacovas_locked);
function powerStatus() {
  const gv = S.game.game_variables || {}, out = {};
  ['castile', 'aragon', 'portugal', 'north_africa'].forEach(pw => {
    const k = homeKeysOf(pw);
    if (k.length && !k.some(x => controllerOf(x) === pw)) out[pw] = ['no_home_keys'];
  });
  if (!gv.beltranejos_surrender) {
    const ok = new Set(['beltranejos', ...(alcacovasSigned(gv) ? [] : ['portugal'])]), k = homeKeysOf('beltranejos'), codes = [];
    if (k.length && !k.some(x => ok.has(controllerOf(x)))) codes.push('temporary');
    const ks = S.def.spaces.filter(sp => sp.home === 'beltranejos' && (sp.type === 'key' || sp.type === 'strategic'));
    if (ks.length && !ks.some(sp => controllerOf(sp.id) === 'beltranejos')) codes.push('pending');
    if (codes.length) out.beltranejos = codes;
  }
  if (!gv.catalans_surrender) { const h = controllerOf('barcelona'); if (h !== 'catalonia' && playerOf(h)) out.catalonia = ['pending']; }
  if (!gv.nasrids_surrender && !NASRID_KEYS.some(k => controllerOf(k) === 'nasrid')) out.nasrid = ['pending'];
  return out;
}
const STATUS_ON_CARD = { spain: ['castile', 'aragon'], portugal: ['portugal', 'beltranejos'], muslim: ['north_africa', 'nasrid'], france: ['catalonia'] };
function statusText(pw, code, gv) {
  if (code === 'no_home_keys') return `${powerName(pw)} holds none of its home keys: it counts as surrendered (22.1) and may build no units, land or naval, until it regains one (winter militia still come).`;
  if (code === 'temporary') return `The Beltranejos hold none of their home keys: temporary surrender (22.1). Portugal may not play cards as CP for Beltranejo units (Joanna la Beltraneja as an event excepted) until Beltranejo${alcacovasSigned(gv) ? '' : ' or Portuguese'} units retake a Beltranejo home key.`;
  if (pw === 'beltranejos') return 'The Beltranejos hold no key or strategic home space: they surrender for good in this turn\'s Victory Phase unless they retake one.';
  if (pw === 'catalonia') return `${powerName(controllerOf('barcelona'))} holds Barcelona: the Principality of Catalonia surrenders in this turn's Victory Phase unless it retakes it.`;
  if (pw === 'nasrid') return 'The Nasrids hold none of Granada, Almería and Málaga: the Nasrid Kingdom surrenders in this turn\'s Victory Phase.';
  return '';
}
// VP a surrender gave, from the markers it put on the power cards
function surrenderVp(p, type) {
  return (S.vars.vp.cur.store[p] || []).filter(x => x.type === type && /surrender/i.test(x.label)).reduce((t, x) => t + (Number(x.vp) || 0), 0);
}
const SURRENDER_VP = { france: ['vp_barcelona_vp', 'Barcelona markers'], muslim: ['vp_alhambra', 'Alhambra'] };
function surrenderStrip(gv) {
  const item = (key, name, extra) => gv[key]
    ? `<span class="tm-surr-chip done">🏳 ${name}: surrendered, Turn ${gv[key + '_turn'] || '?'}${extra}</span>`
    : `<span class="tm-surr-chip">${name}: holding out</span>`;
  const fr = surrenderVp('france', 'vp_barcelona_vp'), al = surrenderVp('muslim', 'vp_alhambra'), rq = surrenderVp('spain', 'vp_reconquista');
  return `<div class="tm-surr-strip"><span class="tm-lbl">Surrenders (22.1)</span>
    ${item('catalans_surrender', 'Catalonia', gv.catalans_surrender ? ` · France +${fr} VP` : '')}
    ${item('beltranejos_surrender', 'Beltranejos', '')}
    ${item('nasrids_surrender', 'Nasrid Kingdom', gv.nasrids_surrender ? ` · Spain +${rq} VP, Muslim +${al} VP` : '')}</div>`;
}
// ── Victory (22.2, 22.4) ─────────────────────────────────────────────────
// The server records each player's VP when a turn closes (tm_vp_record),
// checks the Standard, Domination and Time Limit victories then, and the
// automatic military victory on every map save (tm_victory). A moderator can
// revert a victory that came from a mistake, until the end is confirmed.
const VICTORY_LABEL = { standard: 'Standard Victory (48 VP from Turn 4)', domination: 'Domination Victory (7 VP ahead of every other player)',
  time_limit: 'Time Limit Victory (most VP after Turn 7)', automatic: 'Automatic Military Victory (22.2)' };
function victoryBlock(gv) {
  const v = gv.tm_victory, rec = gv.tm_vp_record || {};
  let h = '';
  if (v) {
    const w = (v.winners || []).map(x => PLAYER_LABEL[x] || x);
    h += `<div class="tm-victory"><span>🏆 <strong>${ESC(VICTORY_LABEL[v.type] || v.type)}</strong>, Turn ${v.turn}: ${w.length > 1
      ? `${ESC(w.join(' and '))} tie, and no earlier turn breaks it (22.4): the moderator decides.`
      : `<strong>${ESC(w[0] || '?')}</strong> wins.`}</span>
      ${S.ctx.canEnable() && S.game.status === 'active' ? `<button class="btn-ghost btn-sm tm-vic-revert" title="The victory came from a mistake on the map or in the VP: the game goes on">Revert (moderator)</button>` : ''}</div>`;
  }
  const turns = Object.keys(rec).map(Number).filter(n => n > 0).sort((a, b) => a - b);
  if (turns.length) {
    h += `<div class="tm-vp-record"><table><thead><tr><th>VP when the turn closed</th>${turns.map(t => `<th>T${t}</th>`).join('')}</tr></thead><tbody>
      ${PLAYERS.map(p => `<tr><td>${pswatch(p)} ${PLAYER_LABEL[p]}</td>${turns.map(t => `<td>${rec[t]?.[p] ?? '—'}</td>`).join('')}</tr>`).join('')}
      </tbody></table><div class="text-muted text-xs">Victory (22.4), checked by CASTLE when each turn closes: from Turn 4, 48 VP (Standard) or 7 VP ahead of every other player (Domination); after Turn 7, the most VP. Ties go to whoever led on the previous turn.</div></div>`;
  }
  return h;
}
function surrenderBlock(p, gv, ro) {
  let h = '';
  const s = SURRENDERS[p];
  if (s) {
    const t = gv[`${s[0]}_turn`], sv = SURRENDER_VP[p], n = sv ? surrenderVp(p, sv[0]) : 0;
    h += gv[s[0]]
      ? `<div class="tm-surrender done">🏳 <strong>${s[1]} has surrendered</strong> (22.1)${t ? `, Turn ${t}` : ''}: out of the game.${sv ? ` ${PLAYER_LABEL[p]} scored <strong>${n} VP</strong> (${sv[1]}).` : ''}</div>`
      : `<div class="tm-surrender">${s[1]}: not surrendered. CASTLE checks it in each Victory Phase (${s[2]}).</div>`;
  }
  if (p === 'spain' && gv.nasrids_surrender) {
    h += `<div class="tm-surrender done">🏳 <strong>The Nasrid Kingdom surrendered</strong> (22.1)${gv.nasrids_surrender_turn ? `, Turn ${gv.nasrids_surrender_turn}` : ''}: Spain scored <strong>${surrenderVp('spain', 'vp_reconquista')} VP</strong> (Reconquest); no more Nasrid Resistance.</div>`;
  }
  const st = powerStatus();
  (STATUS_ON_CARD[p] || []).forEach(pw => (st[pw] || []).forEach(code => {
    h += `<div class="tm-surrender warn">⚠ ${statusText(pw, code, gv)}</div>`;
  }));
  // the server asks it with the event's form (22.1); this notice is for a game already in it, or done by hand
  if (p === 'muslim' && gv.tm_nasrid_evacuation && gv.tm_event?.nid !== 'TM-001/surrender') {
    const ev = gv.tm_nasrid_evacuation, mk = (ev.morisco_keys || []).map(k => spaceOf(k)?.name || k);
    const naKeys = ['fez', 'marrakech', 'tangier', 'tlemcen', ...(gv.algiers_regency ? ['algiers'] : [])];   // Algiers: 20.2
    const keys = naKeys.filter(k => playerOf(controllerOf(k)) === 'muslim');
    h += `<div class="tm-surrender todo"><strong>Nasrid surrender, your step:</strong> on the map, move up to four Nasrid land units (regulars or cavalry) to one friendly North African home key, then confirm. Boabdil goes to that key (unless he is a captive); every other Nasrid unit leaves the game.
      ${mk.length ? `<div style="margin-top:.25rem">${ESC(mk.join(' and '))} ${mk.length > 1 ? 'were' : 'was'} still Nasrid: place up to two Morisco regulars there and apply steps a, b and c of the Morisco Uprising (20.1).</div>` : ''}
      ${ro ? '' : `<div style="margin-top:.35rem;display:flex;gap:.4rem;align-items:center"><select class="tm-evac-key">${(keys.length ? keys : naKeys.slice(0, 4)).map(k => `<option value="${k}">${ESC(spaceOf(k)?.name || k)}</option>`).join('')}</select><button class="btn-primary btn-sm tm-evac-go">Confirm the evacuation</button></div>`}</div>`;
  }
  if (p === 'spain' && !gv.nasrids_surrender && nasridDeclarable()) {
    const ch = gv.tm_nasrid_choice, now = ch && ch.turn === turnNow();
    h += now
      ? `<div class="tm-surrender todo">🏳 Spain has decided ${ch.compel ? '<strong>to compel</strong>' : '<strong>not to compel</strong>'} the Nasrid surrender in this turn's Victory Phase (22.1). It can change its mind until the turn advances (end-of-turn panel).</div>`
      : `<div class="tm-surrender">Spain holds Granada and one other Nasrid key: at the end of this turn Spain decides whether the Nasrid Kingdom surrenders (22.1, with a Morisco Uprising at once). The turn cannot advance until it does.</div>`;
  }
  return h;
}
function wireSurrenders(wrap) {
  wrap.querySelectorAll('.tm-vic-revert').forEach(b => b.addEventListener('click', async () => {
    if (!confirm(turnNow() >= (S.game.max_turns || 7)
      ? 'Revert this victory? This is the last turn: fix the mistake on the map or in the VP, then advance the turn, and the winner is worked out again.'
      : 'Revert this victory? The game goes on, and this victory is not declared again for this turn. Fix the mistake on the map or in the VP first.')) return;
    b.disabled = true;
    try { await S.ctx.api.tmVictoryRevert(S.game.id); S.ctx.reload(); }
    catch (e) { alert(e.message); b.disabled = false; }
  }));
  wrap.querySelectorAll('.tm-evac-go').forEach(b => b.addEventListener('click', async () => {
    const key = wrap.querySelector('.tm-evac-key')?.value;
    if (!key || !confirm(`Every Nasrid unit but the regulars and cavalry in that key leaves the game, and Boabdil goes to ${spaceOf(key)?.name || key}. Confirm?`)) return;
    if (S.dirty) { alert('Your last moves on the map are still being saved: try again in a moment.'); return; }
    b.disabled = true;
    try { await S.ctx.api.tmNasridEvacuation(S.game.id, key); S.ctx.reload(); }
    catch (e) { alert(e.message); b.disabled = false; }
  }));
}
function renderVp() {
  const wrap = document.getElementById('tm-vp-body');
  if (!wrap || !S) return;
  loadHomeCards();
  const V = S.vars.vp.cur, vp = computeVP(), ro = S.ctx.readOnly(), ed = freeEdit(), gv = S.game.game_variables || {};
  const fmt = (n) => `${n >= 0 ? '+' : ''}${n}`;
  wrap.innerHTML = victoryBlock(gv) + surrenderStrip(gv) + '<div class="pip-vp-grid">' + PLAYERS.map(p => {
    const v = vp[p];
    const req = requiredHomeKeys(p), heldHome = req.filter(k => controllerOf(k) === MAIN_POWER[p]);
    const line = (label, list, each, extra = '') => `<div class="pip-vp-line" title="${ESC(list.join(', ') || 'none')}"><span>${label}${extra}</span><span>${list.length * each}</span></div>`;
    let lines = p === 'spain' ? '' : line(`Home keys <span class="text-muted text-xs">(2 VP each)</span>`, v.home, 2, ` <span class="text-muted text-xs">${heldHome.length}/${req.length}, all needed for the autowin</span>`);
    lines += line(`${p === 'spain' ? 'Keys' : 'Other keys'} <span class="text-muted text-xs">(1 VP each)</span>`, v.keys, 1, ` <span class="text-muted text-xs">${v.keys.length}</span>`);
    lines += line(`Strategic spaces <span class="text-muted text-xs">(1 VP each)</span>`, v.strat, 1, ` <span class="text-muted text-xs">${v.strat.length}</span>`);
    if (v.otranto) lines += `<div class="pip-vp-line"><span>Otranto <span class="text-muted text-xs">(Ottomans Seize Otranto, while the Muslim player controls it)</span></span><span>${v.otranto}</span></div>`;
    if (p === 'spain') {
      const t5 = ((S.game.game_variables || {}).tm_nasrid_resistance || []);
      lines += `<div class="pip-vp-line"><span>Nasrid Resistance <span class="text-muted text-xs">${t5.length ? `(Turn ${t5.join(', ')})` : '(from Turn 5, while the Nasrids hold out)'}${gv.nasrids_surrender ? `, ended: the Nasrids surrendered in Turn ${gv.nasrids_surrender_turn || '?'}` : ''}</span></span><span>${v.nasrid}</span></div>`;
    }
    if (p === 'spain' || p === 'france') lines += `<div class="pip-vp-line" title="Both Perpignan and Ceret (20.6, 20.7): 1 VP while held"><span>Roussillon <span class="text-muted text-xs">${v.roussillon ? '(Perpignan and Ceret held)' : '(1 VP while holding Perpignan and Ceret)'}</span></span><span>${v.roussillon}</span></div>`;
    condVP(p).forEach(x => {
      const img = x.type && S.def.pieces[x.type] ? boardImg({ kind: 'piece', type: x.type }, 22) + ' ' : '';
      lines += `<div class="pip-vp-line" title="Worked out by CASTLE from the map (22.3): it comes and goes with its condition"><span>${img}${ESC(x.label)} <span class="auto-badge auto-full">⚙</span></span><span>${x.vp}</span></div>`;
    });
    if (p === 'muslim') lines += `<div class="pip-vp-line"><span>Corsairs <button class="pip-vp-ex" data-cors="-1" ${!ed || !V.corsairs ? 'disabled' : ''}>−</button> <button class="pip-vp-ex" data-cors="1" ${!ed || V.corsairs >= 12 ? 'disabled' : ''}>＋</button></span><span>${V.corsairs} / 12</span></div>`;
    (V.store[p] || []).forEach((it, i) => {
      if (CONDITIONAL_VP.has(it.type)) return;          // worked out by the server (above)
      const img = it.type && S.def.pieces[it.type] ? boardImg({ kind: 'piece', type: it.type }, 22) + ' ' : '';
      lines += `<div class="pip-vp-line item"><span>${img}${ESC(it.label)} <button class="pip-vp-del" data-p="${p}" data-i="${i}" title="Remove" ${!ed ? 'disabled' : ''}>✕</button></span><span><input class="pip-vp-amt" data-p="${p}" data-i="${i}" type="number" value="${it.vp}" ${!ed ? 'disabled' : ''} /></span></div>`;
    });
    const cm = V.cards[p] || [], dm = derivedCardMarkers(p), all = cm.concat(dm);
    const net = all.reduce((t, m) => t + m.sign, 0);
    const cmRows = cm.map((m, i) => `<div class="pip-cm-row ${m.sign < 0 ? 'minus' : 'plus'}"><span class="pip-cm-sign">${m.sign < 0 ? '−1' : '+1'}</span><input class="pip-cm-note" data-p="${p}" data-i="${i}" type="text" placeholder="reason (optional)…" value="${ESC(m.note)}" ${!ed ? 'disabled' : ''} /><label class="tm-cm-perm" title="Permanent: stays on the card after the deal (the others go when the cards are dealt)"><input type="checkbox" class="tm-perm" data-p="${p}" data-i="${i}" ${m.perm ? 'checked' : ''} ${!ed ? 'disabled' : ''}> perm.</label><button class="pip-cm-del" data-p="${p}" data-i="${i}" title="Remove this marker" ${!ed ? 'disabled' : ''}>✕</button></div>`).join('')
      + dm.map(m => `<div class="pip-cm-row ${m.sign < 0 ? 'minus' : 'plus'}"><span class="pip-cm-sign">${m.sign < 0 ? '−1' : '+1'}</span><span class="text-xs text-muted" style="font-style:italic">${ESC(m.note)}</span></div>`).join('');
    const kb = keysBeyondHome(p), N = SQ_BOXES[p];
    const notHeld = req.filter(k => controllerOf(k) !== MAIN_POWER[p]).map(k => spaceOf(k).name);
    const flags = (CARD_FLAGS[p] || []).map(([k, nm]) => `<label class="tm-vp-flag"><input type="checkbox" data-flag="${k}" data-p="${p}" ${V.flags[p]?.[k] ? 'checked' : ''} ${!ed ? 'disabled' : ''}> ${ESC(nm)}</label>`).join('')
      + (p === 'france' ? `<label class="tm-vp-flag" title="The Treaty of Barcelona toggle (TM Variables)"><input type="checkbox" disabled ${gv.treaty_barcelona ? 'checked' : ''}> Treaty of Barcelona</label>` : '');
    return `<div class="pip-vp-card">
      <div class="pip-vp-head">${pswatch(p)}<strong>${PLAYER_LABEL[p]}</strong><span class="pip-vp-total">${v.total} VP</span></div>
      <div class="pip-vp-lines">${lines}</div>
      ${!ed ? '' : `<button class="pip-vp-add" data-p="${p}">＋ Add VP</button>`}
      ${!ed ? '' : `<details class="tm-vp-mod" data-mod="${p}" ${S._vpModOpen?.has(p) ? 'open' : ''}><summary class="text-xs">✎ Moderator: correct what the Power Board shows</summary>
      <div class="pip-vp-cardsrow">
        <span>Card markers <span class="text-muted text-xs">(net ${fmt(net)})</span></span>
        <span><button class="pip-vp-cm" data-p="${p}" data-d="1">＋1</button> <button class="pip-vp-cm" data-p="${p}" data-d="-1">−1</button></span>
      </div>
      <div class="pip-cm-list">${cmRows || '<span class="text-muted text-xs">no card markers</span>'}</div>
      <div class="pip-vp-cardsrow"><span>Fortresses still to place</span>
        <span><button class="pip-vp-ex" data-fort="-1" data-p="${p}" ${V.forts[p] <= 0 ? 'disabled' : ''}>−</button> <strong>${V.forts[p]}</strong> <button class="pip-vp-ex" data-fort="1" data-p="${p}">＋</button></span></div>
      <div class="tm-vp-flags">${flags}</div>
      ${p === 'france' ? nsTradeRow(gv, ed) : ''}</details>`}
      ${surrenderBlock(p, gv, ro)}
      ${handBlock(p)}
      <div class="tm-hc" data-hc="${p}">${hcBlock(p)}</div>
      <div class="pip-vp-hand text-xs text-muted"><strong>Automatic victory (22.2):</strong> ${kb + (p === 'spain' ? 0 : heldHome.length)} of ${N + (p === 'spain' ? 0 : req.length)} keys${p === 'spain' ? '' : `, every home key among them`}.${notHeld.length ? ` Home keys not held: ${ESC(notHeld.join(', '))}.` : ''}</div>
    </div>`;
  }).join('') + '</div>';
  const sum = document.getElementById('tm-vp-sum');
  if (sum) sum.innerHTML = PLAYERS.map(p => `<span class="tm-vp-chip">${swatch(MAIN_POWER[p])} ${PLAYER_LABEL[p]} <strong>${vp[p].total}</strong></span>`).join('');
  S.ctx.onVp?.(Object.fromEntries(PLAYERS.map(p => [p, vp[p].total])));
  wireSurrenders(wrap);
  renderPowerBoards();
  if (!ed) return;
  wrap.querySelectorAll('details.tm-vp-mod').forEach(d => d.addEventListener('toggle', () => {
    S._vpModOpen = S._vpModOpen || new Set();
    if (d.open) S._vpModOpen.add(d.dataset.mod); else S._vpModOpen.delete(d.dataset.mod);
  }));
  wrap.querySelectorAll('[data-ns]').forEach(b => b.addEventListener('click', async () => {
    const n = Math.max(0, Math.min(4, +((S.game.game_variables || {}).tm_ns_improvements || 0) + +b.dataset.ns));
    wrap.querySelectorAll('[data-ns]').forEach(x => { x.disabled = true; });
    try { await S.ctx.api.tmNsImprovements(S.game.id, n); S.ctx.reload(); }
    catch (e) { alert('Not saved: ' + e.message); renderVp(); }
  }));
  const redo = (label) => { persistVar('vp', label ? vpLog(label) : null); renderVp(); draw(); };
  wrap.querySelectorAll('[data-cors]').forEach(b => b.addEventListener('click', () => {
    const was = V.corsairs; V.corsairs = Math.max(0, Math.min(12, was + +b.dataset.cors));
    if (V.corsairs !== was) redo(`Muslim corsairs ${was} → ${V.corsairs} VP`);
  }));
  wrap.querySelectorAll('.pip-vp-del').forEach(b => b.addEventListener('click', () => {
    const p = b.dataset.p, it = V.store[p][+b.dataset.i]; if (!it) return;
    V.store[p].splice(+b.dataset.i, 1); redo(`${PLAYER_LABEL[p]} −(${it.vp}) VP removed: ${it.label}`);
  }));
  wrap.querySelectorAll('.pip-vp-amt').forEach(inp => inp.addEventListener('change', () => {
    const p = inp.dataset.p, it = V.store[p][+inp.dataset.i]; if (!it) return;
    const was = it.vp; it.vp = parseInt(inp.value, 10) || 0;
    if (it.vp !== was) redo(`${PLAYER_LABEL[p]}: ${it.label} ${was} → ${it.vp} VP`);
  }));
  wrap.querySelectorAll('.pip-vp-add').forEach(b => b.addEventListener('click', () => openVpPicker(b.dataset.p)));
  wrap.querySelectorAll('.pip-vp-cm').forEach(b => b.addEventListener('click', () => {
    const p = b.dataset.p, d = +b.dataset.d;
    V.cards[p].push({ sign: d, note: '', perm: false }); redo(`${PLAYER_LABEL[p]} added a ${d < 0 ? '−1' : '+1'} card marker`);
  }));
  wrap.querySelectorAll('.pip-cm-del').forEach(b => b.addEventListener('click', () => {
    const p = b.dataset.p, m = V.cards[p][+b.dataset.i]; if (!m) return;
    V.cards[p].splice(+b.dataset.i, 1); redo(`${PLAYER_LABEL[p]} removed a ${m.sign < 0 ? '−1' : '+1'} card marker${m.note ? ` (${m.note})` : ''}`);
  }));
  wrap.querySelectorAll('.pip-cm-note').forEach(inp => inp.addEventListener('change', () => {
    const m = V.cards[inp.dataset.p][+inp.dataset.i]; if (!m) return;
    m.note = inp.value; persistVar('vp');   // no re-render: keep the focus
  }));
  wrap.querySelectorAll('.tm-perm').forEach(c => c.addEventListener('change', () => {
    const m = V.cards[c.dataset.p][+c.dataset.i]; if (!m) return;
    m.perm = c.checked; redo(null);
  }));
  wrap.querySelectorAll('[data-fort]').forEach(b => b.addEventListener('click', () => {
    const p = b.dataset.p, was = V.forts[p]; V.forts[p] = Math.max(0, was + +b.dataset.fort);
    if (V.forts[p] !== was) redo(`${PLAYER_LABEL[p]}: fortresses still to place ${was} → ${V.forts[p]}`);
  }));
  wrap.querySelectorAll('[data-flag]').forEach(c => c.addEventListener('change', () => {
    const p = c.dataset.p, k = c.dataset.flag, nm = (CARD_FLAGS[p].find(f => f[0] === k) || [k, k])[1];
    V.flags[p] = Object.assign({}, V.flags[p], { [k]: c.checked });
    if (!c.checked) delete V.flags[p][k];
    redo(`${PLAYER_LABEL[p]} card: ${nm} ${c.checked ? 'marked' : 'cleared'}`);
  }));
}
// Home cards: in hand, or already played this turn (they come back with the
// deal). Public at the table, since every card played is revealed; the server
// lists them for all (/home-cards), fetched once per refresh of the game.
const HC_STATE = { in_hand: ['In hand', 'tm-hc-hand'], hc_discarded: ['Played this turn', 'tm-hc-played'],
  in_play: ['On the table', 'tm-hc-played'], removed: ['Removed from the game', 'tm-hc-gone'], discarded: ['Played this turn', 'tm-hc-played'] };   // TM: played HCs sit in the discard pile until the deal
function hcBlock(p) {
  const all = S.homeCards;
  if (!all) return '';
  // its own cards, plus another's it holds (the Papal Bull goes to the Papacy's ally)
  // its own are on its Power Board; here only another's it holds (the Papal Bull goes to the Papacy's ally)
  const mine = all.filter(c => c.home_card_faction !== p && c.holder === p && !PLAYERS.includes(c.home_card_faction));
  if (!mine.length) return '';
  const rows = mine.map(c => {
    const [lbl, cls] = HC_STATE[c.state] || [c.state, ''];
    const away = c.state === 'in_hand' && c.holder && c.holder !== p ? ` (held by ${PLAYER_LABEL[c.holder] || c.holder})` : '';
    const whose = c.home_card_faction !== p ? ` · ${c.home_card_faction === 'papacy' ? "the Papacy's, to its ally" : c.home_card_faction}` : '';
    return `<div class="pip-vp-line item"><span>${ESC(c.name)} <span class="text-muted text-xs">${ESC(c.card_natural_id + whose)}</span></span><span class="tm-hc-st ${cls}">${ESC(lbl + away)}</span></div>`;
  }).join('');
  const inHand = mine.filter(c => c.state === 'in_hand').length;
  return `<div class="tm-draw-head text-xs">Another's Home Card held: ${inHand} in hand</div><div class="pip-vp-lines">${rows}</div>`;
}
function loadHomeCards() {
  if (!S || S._hcFor === S.game) return;
  const g = S._hcFor = S.game;
  S.ctx.api.getHomeCards(g.id).then(list => {
    if (!S || S._hcFor !== g) return;
    S.homeCards = Array.isArray(list) ? list : [];
    document.querySelectorAll('#tm-vp-body .tm-hc').forEach(el => { el.innerHTML = hcBlock(el.dataset.hc); });
    if (S.pbctrl) renderPowerBoards();
  }).catch(() => {});
}
function openVpPicker(p) {
  const types = vpTypesFor(p);
  const [box, close] = modal(`<div class="section-title" style="margin-bottom:.5rem">Add VP → ${PLAYER_LABEL[p]}</div>
    <div>${types.map((t, i) => `<button class="btn-primary tm-vpp" data-i="${i}" style="display:flex;align-items:center;gap:.45rem;width:100%;text-align:left;margin:.2rem 0">${boardImg({ kind: 'piece', type: t.type }, 26)}<span>${ESC(t.label)}</span> <span class="text-xs" style="opacity:.8;margin-left:auto">(${t.vp > 0 ? '+' : ''}${t.vp} VP)</span></button>`).join('')}</div>
    <div class="tm-row" style="margin-top:.4rem"><span class="tm-lbl">Other</span><input id="tm-vpp-lbl" type="text" placeholder="what for…" style="flex:1;min-width:8rem"><input id="tm-vpp-n" type="number" value="1" style="width:4rem"><button class="btn-secondary btn-sm tm-vpp-own">Add</button></div>
    <div style="margin-top:.5rem;text-align:right"><button class="btn-ghost btn-sm" data-cancel>Cancel</button></div>`);
  const add = (it) => {
    close();
    S.vars.vp.cur.store[p].push(it);
    persistVar('vp', vpLog(`${PLAYER_LABEL[p]} ${it.vp >= 0 ? '+' : ''}${it.vp} VP: ${it.label}`));
    renderVp(); draw();
  };
  box.querySelectorAll('.tm-vpp').forEach(b => b.addEventListener('click', () => { const t = types[+b.dataset.i]; add({ type: t.type, label: t.label, vp: t.vp }); }));
  box.querySelector('.tm-vpp-own').addEventListener('click', () => {
    const label = box.querySelector('#tm-vpp-lbl').value.trim(), n = parseInt(box.querySelector('#tm-vpp-n').value, 10) || 0;
    if (label && n) add({ type: null, label, vp: n });
  });
}

// What the boards draw from the map state, and what the map draws from them.
function drawBoards() {
  if (!S || !S.vars) return;
  const vp = computeVP();
  pushVP(vp);
  pushHand();
  if (S.pctrl && _tab === 'diplo') S.pctrl.setMarkers(S.markers.concat(diploPieces(vp)));
  if (S.mctrl && _tab === 'minors') S.mctrl.setMarkers(minorPieces());
  if (S.pbctrl && _tab === 'vp') renderPowerBoards();
  renderAutowinAlert();
  const sum = document.getElementById('tm-vp-sum');
  if (sum) sum.innerHTML = PLAYERS.map(p => `<span class="tm-vp-chip">${swatch(MAIN_POWER[p])} ${PLAYER_LABEL[p]} <strong>${vp[p].total}</strong></span>`).join('');
  S.ctx.onVp?.(Object.fromEntries(PLAYERS.map(p => [p, vp[p].total])));
}

// Boards start with the 1470 pieces. A table that switched the map on before
// the boards existed gets them once, placed by its moderator (one writer, so
// two browsers never add them twice). Pieces now drawn from tm_minors / tm_vp
// (influence, minors' control and Allied pieces, whatever sat on a power
// card) are taken off; a leader in a card's dungeon moves to that dungeon box.
function legacyPiece(m) {
  const sp = m.space || '';
  if (m.kind === 'piece' && (/^infl_/.test(m.type) || /^mp\./.test(sp))) return true;
  if (m.kind === 'piece' && (/^(royal|vpm)_/.test(m.type) || /^(vp|wed)\./.test(sp))) return true;   // royals and the Victory Track: drawn now
  if (m.kind === 'piece' && m.type === 'allied' && m.face !== 'back' && new RegExp(`^dip\\.\\w+\\.(${MINORS.join('|')})$`).test(sp)) return true;
  return /^card\./.test(sp) && !/^card\.\w+\.dungeon$/.test(sp);
}
// The square or triangle every key and strategic space held by a major power
// carries (home spaces included), for boards set up before that was the rule.
function missingControlMarkers() {
  const have = new Set(S.markers.filter(m => m.kind === 'control').map(m => m.space));
  const out = [];
  S.def.spaces.forEach(sp => {
    if (!SHAPE_OF[sp.type] || have.has(sp.id) || !inPlay(sp) || nasridHomeSpace(sp)) return;
    const who = controllerOf(sp.id), marker = SPANISH.has(who) ? 'spain' : who;
    if (who && S.def.powers[who]?.player && S.def.control[marker]?.[SHAPE_OF[sp.type]])
      out.push({ kind: 'control', space: sp.id, power: marker, shape: SHAPE_OF[sp.type] });
  });
  return out;
}
function ensureBoardPieces() {
  if (S.ctx.readOnly()) return;
  let changed = null;
  const missing = missingControlMarkers();
  if (missing.length && S.ctx.canEnable()) {
    S.markers.push(...missing);
    changed = `🗺 ${missing.length} square / triangle control marker${missing.length === 1 ? '' : 's'} placed on spaces their power holds`;
  }
  if (!S.markers.some(m => m.kind === 'piece') && S.ctx.canEnable()) {
    const add = S.def.initialMarkers.filter(m => m.kind === 'piece');
    S.markers.push(...J(add));
    changed = `🗺 Boards set up with the 1470 pieces (${add.length})`;
  }
  // Nasrid triangles placed on their own home strategic spaces before the
  // Reconquista markers: no marker there means a Nasrid home space.
  const stray = S.markers.filter(m => m.kind === 'control' && m.power === 'nasrid' && !m.lost && nasridHomeSpace(spaceOf(m.space)));
  if (stray.length && S.ctx.canEnable()) {
    S.markers = S.markers.filter(m => !stray.includes(m));
    changed = changed || `🗺 ${stray.map(m => placeName(m.space)).join(', ')}: Nasrid home space, no control marker`;
  }
  const before = S.markers.length;
  S.markers.forEach(m => { const d = /^card\.(\w+)\.dungeon$/.exec(m.space || ''); if (d) m.space = 'dungeon.' + d[1]; });
  S.markers = S.markers.filter(m => !legacyPiece(m));
  const seen = new Set();
  S.markers = S.markers.filter(m => {
    if (m.kind !== 'piece' || !UNIQUE_GROUPS.has(pieceDef(m.type).group)) return true;
    if (seen.has(m.type)) return false;
    seen.add(m.type); return true;
  });
  if (S.markers.length < before) changed = changed || `🧹 Boards tidied: ${before - S.markers.length} piece${before - S.markers.length === 1 ? '' : 's'} now drawn from the Minor Powers and Victory Points tabs`;
  if (changed) persist(changed);
}

// ── entry point ───────────────────────────────────────────────────────────
// ctx: { api, faction(), readOnly(), canEnable(), log(text), notify(text) }
export async function renderTmMap(game, ctx) {
  const section = document.getElementById('tm-board-section');
  const host = document.getElementById('tm-tabs');
  if (!section || !host) return;
  if (!game || game.game_type_code !== 'tm' || typeof window.TmBoard === 'undefined') {
    host.hidden = true; S = null; return;
  }
  buildTabs();
  const bar = host.querySelector('.pip-tabbar');
  const gv = game.game_variables || {};
  if (!gv.tm_board) {
    // The map is always on: every game starts with it (deck_engine, 1470
    // deployment). A game that somehow lacks it gets it here, once.
    host.hidden = true; S = null;
    if (!ctx.readOnly()) {
      const def = await loadDef();
      await ctx.api.updateVariables(game.id, { game_variables: { tm_board: true, tm_markers: def.initialMarkers },
        base: { tm_board: null, tm_markers: null } }, ctx.faction()).catch(() => {});
      ctx.reload();
    }
    return;
  }
  host.hidden = false; bar.hidden = false;
  document.getElementById('tm-board-body').hidden = false;
  const def = await loadDef();
  const server = gv.tm_markers || def.initialMarkers;
  if (!S || S.game.id !== game.id) {
    S = { def, game, ctx, markers: J(server), base: J(gv.tm_markers || null), dirty: false, saving: 0, place: null };
    S.vars = Object.fromEntries(Object.keys(VARS).map(k => [k, { cur: null, base: null, dirty: false, saving: 0 }]));
    _moving = null; _sel = null; _slot = null; S.pctrl = null; S.mctrl = null;
    document.getElementById('tm-board-canvas').dataset.full = 'table';        // ⤢: the whole table, not the map alone
    S.ctrl = window.TmBoard.render(document.getElementById('tm-board-canvas'), def, { markers: [], onPlaceClick, onHover: placeCard });
  } else {
    S.game = game; S.ctx = ctx;
    if (!S.dirty && !S.saving && !same(server, S.markers)) {
      S.markers = J(server); S.base = J(gv.tm_markers || null);
    }
    // what was ticked to move and is no longer there (the page may be drawn with a stack in hand: audit 3, PAGEA-1)
    if (_moving) {
      const { from } = _moving;
      const picks = _moving.picks.map(p => p.cls ? { ...p, n: Math.min(p.n || 1, sum(stackAt(from, p.cls))) } : p)
        .filter(p => p.cls ? p.n > 0 : S.markers.some(m => m.kind === p.item.kind && m.id === p.item.id && m.space === from));
      _moving = picks.length ? { ..._moving, picks } : null;
    }
  }
  syncVars();
  ensureBoardPieces();
  showTab(_tab);
  unitsToggle();
  draw();
  renderPanel(); renderBoxes(); renderEngage(); renderImpulse(); renderPool(); renderPlague(); renderEvent();
  refreshWinAlert();
  loadFaces();
  loadOnTable();
  if (S.vars.vp.cur) pushVP(computeVP());
}
let _def = null;
async function loadDef() {
  if (!_def) {
    const r = await fetch('/castle/static/data/tm-board.json?v=33');   // versioned: the browser may keep it
    if (!r.ok) throw new Error('TM board ' + r.status);
    _def = await r.json();
  }
  return _def;
}
// The auto-refresh waits while a move is half-made or a save is out.
// For the end-of-turn panel: does Spain have the Nasrid surrender to decide
// (Granada and one other Nasrid key)? null when this game's map is not loaded.
// The top bar's "Show me" (castle-app.js): the Map tab and the panel that asks (14 Dec 2026:
// on a phone the event's form sat far below the banner that said "Your move").
// The masthead's VP (tm-shell.js): that power's Power Board and VP.
export function tmShowBoard(tab, power) {
  showTab(tab);
  if (tab !== 'vp' || !power) return;
  requestAnimationFrame(() => {
    const el = document.querySelector(`#tm-vp-body [data-hc="${power}"]`)?.parentElement;
    if (el) { tmScrollTo(el); el.classList.add('tm-flash'); setTimeout(() => el.classList.remove('tm-flash'), 2200); }
  });
}
// to the top of the window, but under the bars that stay there (the masthead, the waiting bar, the tabs)
export function tmScrollTo(el) {
  if (!el || shellShow(el)) return;
  let top = 0;
  document.querySelectorAll('.castle-header, #tm-waiting-bar, #tm-tabs .pip-tabbar').forEach(b => {
    const c = getComputedStyle(b);
    if (!b.hidden && c.position === 'sticky' && !b.contains(el)) top = Math.max(top, (parseFloat(c.top) || 0) + b.getBoundingClientRect().height);
  });
  el.style.scrollMarginTop = `${Math.ceil(top) + 8}px`;
  el.scrollIntoView({ behavior: 'smooth', block: 'start' });
}
export function tmGoTo(panelId) {
  const el = document.getElementById(panelId);
  if (el && !el.hidden && shellShow(el)) return;        // beside the map (or its sheet, on a phone): any board may stay
  showTab('map');
  if (el && !el.hidden) {
    tmScrollTo(el);
    el.classList.add('tm-flash'); setTimeout(() => el.classList.remove('tm-flash'), 2200);
  }
}
export function tmNasridOptional(gameId) {
  if (!S || S.game.id !== gameId) return null;
  return !(S.game.game_variables || {}).nasrids_surrender && nasridDeclarable();
}

export function tmBusy() {
  return !!(S && (_moving || S.saving || S.dirty || (S.vars && Object.values(S.vars).some(v => v.dirty || v.saving))));
}
// exposed for tests
export const _tm = { wed: { from: (raw) => wedFrom(raw), suitorOf: (b) => suitorOf(b), royalAlive: (k) => royalAlive(k), marriageOn: (b) => marriageOn(b), alliedHouses: () => [...alliedHouses()], dowryMod }, solve, click: (id) => onPlaceClick(id), setMinorControl: (m, pl) => setMinorControl(m, pl), controllerOf: (id) => controllerOf(id), get state() { return S; }, get minors() { return S.vars.minors.cur; }, get vp() { return S.vars.vp.cur; },
  vpFor(markers) { const keep = S.markers; S.markers = markers; try { return computeVP(); } finally { S.markers = keep; } } };

// Whose impulse it is (11.0; backend castle/games/tm/impulses.py, PR 9a and 9b; a player out of turn or beyond the CP is refused, the moderator only warned):
// the server notes every card played and every pass of the Action Phase, and the CP
// each impulse spends (its own actions by itself; the others as the player notes them).
const TM_ACTIONS = [['move_clear', 'Move formation in clear', 1], ['move_pass', 'Move formation over pass', 2],
  ['naval_transport', 'Naval transport (1 CP per Sea Zone or port entered)', null], ['naval_move', 'Naval move', 1], ['assault', 'Assault fortified space', 1],
  ['control', 'Control unfortified space', 1], ['unrest', 'Remove unrest', 1], ['regular', 'Recruit regular infantry', 2],
  ['militia', 'Recruit militia infantry', 1], ['cavalry', 'Recruit cavalry', 3], ['artillery', 'Recruit siege artillery (Aragon, France)', 3],
  ['squadron', 'Build naval squadron', 2], ['corsair', 'Build corsair (Muslim)', 1], ['escort', 'Build naval escort', 1],
  ['send_escort', 'Send naval escort', 1],
  ['nao', 'Build Nao (from Turn 3)', 2], ['fortress_settlement', 'Build fortress (settlement)', 2], ['fortress_main', 'Build fortress (main map)', 3],
  ['piracy', 'Initiate piracy', 2], ['influence', 'Buy diplomatic influence', null], ['foreign_war', 'Fight foreign war', 1],
  ['consolidate', 'Consolidate power (France)', 1], ['north_sea', 'Improve North Sea Trade (France)', 2], ['marriage', 'Promote marriage (the dowry)', null],
  ['other', 'Other (say which)', null]];
// The action menu (backend castle/games/tm/actions.py): every action of the Player
// Card with its cost now; those CASTLE carries out have their legal places and a
// Do button, refused past the CP left; the others say where they are done.
// The actions done through a dialog (backend actions.DIALOG): their choices, worked out here
// from the map, and what "Do…" opens. The server checks every requirement and rolls.
function myWars() {
  const me = S.ctx.faction(), out = [];
  // 20.9: a war is fought once an impulse ("in a future impulse" again)
  const gvw = S.game.game_variables || {}, stw = gvw.tm_impulse, lastw = ((stw && stw.log) || []).filter(liveImpulse).slice(-1)[0];
  const fought = (box) => enforced() && ((lastw && lastw.player === me && (lastw.spent || []).some(x => x.action === 'foreign_war' && x.note === box))
    || (box === 'ottoman_venetian_war' && lastw && String((gvw.tm_ov_war || {}).fought) === String([S.game.current_turn || 1, lastw.n || 0])));
  const WARS = { war_burgundy: 'france', war_brittany: 'france', tribal_insurrection: 'portugal' };
  Object.entries(WARS).forEach(([box, pw]) => {
    if (pw !== me || fought(box)) return;
    const here = S.markers.filter(m => m.kind === 'unit' && m.space === box);
    const ind = here.filter(m => ['independent', 'tribal', 'guanche'].includes(cat(m.ctype)?.power)).reduce((a, m) => a + (m.v || 1), 0);
    const own = here.filter(m => playerOf(cat(m.ctype)?.power) === pw).reduce((a, m) => a + (m.v || 1), 0);
    if (!ind || !own) return;
    const homes = pw === 'portugal' ? ['lisbon', 'oporto', 'coimbra', 'ceuta'].filter(k => controllerOf(k) === 'portugal') : [];
    if (homes.length > 1) homes.forEach(h => out.push({ value: `${box}|${h}`, label: `${placeName(box)}: ${own} against ${ind}, home to ${placeName(h)} if won` }));
    else out.push({ value: box, label: `${placeName(box)}: ${own} against ${ind}` });
  });
  const ov = (S.game.game_variables || {}).tm_ov_war;
  if (ov && ov.active) {
    const on = S.markers.filter(m => m.space === 'ottoman_venetian_war');
    const n = (ct) => on.filter(m => m.kind === 'unit' && m.ctype === ct).length;
    const vctl = playerOf(((S.game.game_variables || {}).tm_minors || {}).venice?.control);
    const vby = ['spain', 'france', 'portugal'].includes(vctl) ? vctl : 'portugal';
    const fighters = [n('spain.nsw') ? 'spain' : null, n('venice.nsw') ? vby : null, n('ottoman.ns') ? 'muslim' : null];
    if (fighters.includes(me) && !fought('ottoman_venetian_war')) {
      out.push({ value: 'ottoman_venetian_war', label: 'Ottoman-Venetian War (1 CP)' });
      if (me !== 'muslim' && on.some(m => m.kind === 'leader' && m.id === 'gran_capitan')) out.push({ value: 'ottoman_venetian_war|gc2', label: 'Ottoman-Venetian War, Great Captain 2 dice (2 CP)' });
    }
  }
  return out;
}
// is this siege of mine ripe for the 1 CP assault (15.1)? The impulses counted as impulses.count_for does
function assaultReady(x) {
  const turn = S.game.current_turn || 1, imp = (S.game.game_variables || {}).tm_impulse;
  if (!imp || imp.turn !== turn) return true;
  const n = (imp.log || []).filter(e => e.player === x.besieger && ['ops', 'event', 'pass'].includes(e.kind)).length;
  const gv = S.game.game_variables || {};
  if ((alcacovasSigned(gv) || (gv.beltranejos_surrender && 'tui_key' in gv)) && (x.powers || []).length && x.powers.every(p => p === 'beltranejos')) return true;   // 20.4 (after TM-107 too): the server judges
  return !(x.turn === turn && n <= (x.since_impulse || 0)) && !(x.assault_turn === turn && (x.assaults || []).includes(n));
}
const DIALOG_ACTIONS = {
  piracy: { none: 'no ships of yours in a Sea Zone, nor a Nao where another player has a settlement (16.4, 16.5)',
    choices: () => (!PLAYERS.includes(S.ctx.faction()) || canPirate(S.ctx.faction()) ? [{ value: '-', label: '' }] : []), open: () => openPiracy() },
  // an assault from the menu: for 1 CP; with a response card held (Master of Siege Artillery, Sabotaged
  // Port Entrance: no CP); or, when Treachery! is the event just played, the card's own assault
  assault: {
    none: () => siegeList().some(([, x]) => x.besieger === S.ctx.faction())
      ? 'not in the impulse the siege began, and once an impulse (15.1)' : 'no siege of yours',
    choices: () => {
      const gv = S.game.game_variables || {}, me = S.ctx.faction(), held = _winAlert.assault_cards || [];
      const ev = gv.tm_event;
      if (ev && ev.nid === 'TM-095' && (ev.asks || ev.player) === me && ev.form) {
        const f = (ev.form.fields || []).find(x => x.key === 'space');
        return (f ? f.options : []).map(o => ({ value: `${o.value}|TM-095`, label: `${o.label} · Treachery! (every requirement waived)`, cp: 0 }));
      }
      const out = [];
      siegeList().filter(([, x]) => x.besieger === me).forEach(([sid, x]) => {
        // 15.1: not in the impulse the siege began, once an impulse (assault.requirements); a response card may
        if (!enforced() || S.ctx.canEnable() || assaultReady(x)) out.push({ value: sid, label: `${placeName(sid)} (1 CP)`, cp: 1 });
        if (held.includes('TM-052')) out.push({ value: `${sid}|TM-052`, label: `${placeName(sid)} · Master of Siege Artillery, no CP`, cp: 0 });
        if (held.includes('TM-055') && (spaceOf(sid)?.ports || []).length) out.push({ value: `${sid}|TM-055`, label: `${placeName(sid)} · Sabotaged Port Entrance, no CP`, cp: 0 });
      });
      // your units already in an enemy fortification with no siege recorded: begin it, then assault
      unrecordedSieges(me).forEach(sid => out.push({ value: `${sid}|begin`, label: `${placeName(sid)} (begins the siege, 1 CP)`, cp: 1 }));
      return out;
    },
    open: async (v) => {
      const [sid, card] = String(v).split('|'), gv = S.game.game_variables || {}, sg = siegeBy(sid, S.ctx.faction()) || (gv.tm_sieges || {})[sid];
      if (card === 'TM-095') {
        if (!confirm(`Treachery! on ${placeName(sid)}: the server rolls the assault now.`)) return;
        try { await S.ctx.api.tmEvent(S.game.id, { action: 'answer', answers: { space: [sid] } }); S.ctx.reload(); }
        catch (e) { alert('No assault: ' + e.message); }
        return;
      }
      if (card === 'begin') {
        try {
          await S.ctx.api.tmSiegeBegin(S.game.id, { space: sid }, S.ctx.faction());
          const g = await S.ctx.api.getGame(S.game.id);
          const now = ((g && g.game_variables) || {}).tm_sieges || {};
          if (now[sid]) { S.game.game_variables = g.game_variables; openAssault(sid, siegeBy(sid, S.ctx.faction()) || now[sid]); } else S.ctx.reload();
        } catch (e) { alert('No siege: ' + e.message); }
        return;
      }
      if (!sg) return;
      if (card) openImmediateAssault(sid, sg, card); else openAssault(sid, sg);
    },
  },
  foreign_war: {
    none: 'no war card with your units and independents on it, or already fought in this impulse (20.9)',
    choices: () => myWars(),
    open: async (v) => {
      const [box, x] = String(v).split('|');
      const counted = box !== 'ottoman_venetian_war';                 // that one is not a field battle on the card
      const asked = S.ctx.confirmIrreversible(`Fight: ${placeName(box)}? The server rolls the battle now.`, counted ? oddsSlot : '');
      if (counted) fillOddsAhead(() => S.ctx.api.tmOdds(S.game.id, { space: box }, S.ctx.faction()), 'assault');
      if (!(await asked)) return;
      const body = box === 'ottoman_venetian_war' ? { box, two_cp: x === 'gc2' } : { box, home: x || null };
      try { await S.ctx.api.tmForeignWar(S.game.id, body, S.ctx.faction()); S.ctx.reload(); }
      catch (e) { alert('No battle: ' + e.message); }
    },
  },
};
// ── The radial menu (the moderator, 18 Dec 2026): in your impulse, a click on a space,
// sea or box opens a ring of what you may spend CP on right there: move the troops or
// the ships, recruit, build, control, remove unrest, assault, piracy, fight a foreign
// war. Each one goes through the same server action as the action menu (which checks
// every rule and counts the CP); "Details" opens the space's usual panel. With nothing
// to do there, the click opens the panel as before.
let _radial = null;
function closeRadial() {
  if (!_radial) return;
  _radial.el.remove(); document.removeEventListener('keydown', _radial.key, true);
  document.removeEventListener('pointerdown', _radial.away, true); _radial = null;
}
// What has to be answered before anything else is done ({key, who, text}; the server's list, games/tm/open_questions.py), or null
// ("gate": the moment for the others' response cards: only the player in turn waits for it; audit 4, CORG-6)
const openQuestion = () => { const q = S.game.tm_question; return q && (q.key !== 'gate' || q.next === S.ctx.faction()) ? q : null; };
function myImpulseOpen() {
  const gv = S.game.game_variables || {}, st = gv.tm_impulse, me = S.ctx.faction();
  if (S.ctx.readOnly() || S.game.status !== 'active' || !PLAYERS.includes(me) || !st
      || st.turn !== (S.game.current_turn || 1)) return false;
  const last = (st.log || []).filter(liveImpulse).slice(-1)[0];
  if (gv.tm_winter_started_turn === st.turn && last?.kind !== 'winter') return false;       // but the Algiers Regency's 6 CP (18.1)
  return !!(last && last.player === me && !last.done && !['pass', 'headline_end', 'skipped'].includes(last.kind));
}
// The picture of an action: the game's own counter (the owner, 25 Dec 2026: no invented icon where the
// game has its marker); a sign only for what has none (an assault, a marriage…). null: none.
function counterSrc(key, fac = S.ctx.faction()) {
  const p = MAIN_POWER[fac]; if (!p) return null;
  const own = Object.keys(S.def.powers).filter(x => S.def.powers[x].player === S.def.powers[p]?.player);
  const unit = (u, face) => {
    for (const x of [p === 'spain' ? 'castile' : p, p, ...own]) {
      const c = Object.entries(S.def.catalog).find(([, v]) => v.power === x && v.unit === u && v.faces.some(f => f.v === 1 && (!face || f.face === face)));
      if (c) return S.ctrl.artOf({ kind: 'unit', ctype: c[0], v: 1, face })?.src;
    }
    return null;
  };
  switch (key) {
    case 'move': case 'regular': return unit('inf', 'R');
    case 'militia': return unit('inf', 'M');
    case 'cavalry': return unit('cav');
    case 'artillery': return unit('art');
    case 'guanche': return S.ctrl.artOf({ kind: 'unit', ctype: 'guanche.reg.1', v: 1 })?.src || null;
    case 'naval_move': case 'squadron': case 'escort': case 'send_escort': return unit('ns', 'S');
    case 'corsair': return unit('ns', 'C');
    case 'nao': { const n = S.def.naos.find(x => own.includes(x.power) && !NAMED_NAOS[x.id]); return n ? S.ctrl.artOf({ kind: 'nao', id: n.id })?.src : null; }
    case 'fortress_main': case 'fortress_settlement': return S.ctrl.artOf({ kind: 'status', type: 'fortress' })?.src;
    case 'unrest': return S.ctrl.artOf({ kind: 'status', type: 'unrest' })?.src;
    case 'control': return S.ctrl.artOf({ kind: 'control', power: p, shape: 'hex' })?.src;
    case 'influence': return S.ctrl.artOf({ kind: 'piece', type: `infl_papacy_${fac}` })?.src;
    default: return null;
  }
}
const RADIAL_SHORT = { regular: ['⚔', 'Regular'], militia: ['🛡', 'Militia'], cavalry: ['🐎', 'Cavalry'], artillery: ['💥', 'Artillery'],
  squadron: ['⚓', 'Squadron'], corsair: ['🏴', 'Corsair'], escort: ['⚓', 'Escort'], nao: ['⚓', 'Nao'], guanche: ['⚔', 'Guanche'],
  fortress_main: ['🏰', 'Fortress'], fortress_settlement: ['🏰', 'Fortress'], control: ['⚑', 'Control'], unrest: ['✋', 'Unrest'] };
// the segments for one place: [{icon, label, sub, off (why not), go()}]
function radialItems(id, m) {
  const me = S.ctx.faction(), left = m.budget.left, out = [];
  const row = (k) => m.actions.find(a => a.key === k);
  const over = (cp) => cp != null && cp > left ? `needs ${cp} CP, ${left} left` : null;
  const land = movablePicks(id, 'land'), naval = movablePicks(id, 'naval');
  if (land.length) out.push({ icon: '➜', img: counterSrc('move'), label: 'Move', sub: 'troops', go: () => startMove(id, land, 'land') });
  if (naval.length) out.push({ icon: '⚓', img: counterSrc('naval_move'), label: 'Move', sub: 'ships', go: () => startMove(id, naval, 'naval') });
  m.actions.filter(a => a.server && RADIAL_SHORT[a.key]).forEach(a => (a.choices || []).filter(o => o.value === id).forEach(o => {
    const [icon, label] = RADIAL_SHORT[a.key];
    const cp = o.cp ?? a.cost, tag = (/\(([^)]*)\)\s*$/.exec(o.label || '') || [])[1];
    out.push({ icon, img: counterSrc(a.key), label, sub: `${cp ?? '?'} CP${tag && !/CP|strategic|settlement/.test(tag) ? ` · ${tag}` : ''}`, title: `${a.label}: ${o.label}`,
      off: a.why_not || o.full || over(cp), go: () => radialAction(a.key, o.value, `${a.label}: ${o.label}`) });
  }));
  const asl = row('assault');
  if (asl) DIALOG_ACTIONS.assault.choices().filter(o => String(o.value).split('|')[0] === id).forEach(o => {
    const card = String(o.value).split('|')[1];
    out.push({ key: 'assault', icon: '🪜', label: card === 'begin' ? 'Siege' : 'Assault', sub: o.cp ? `${o.cp} CP` : 'no CP', title: o.label,
      off: (o.cp ? asl.server_why ?? asl.why_not : null) || over(o.cp), go: () => DIALOG_ACTIONS.assault.open(o.value) });
  });
  const fw = row('foreign_war');
  if (fw) myWars().filter(o => String(o.value).split('|')[0] === id).forEach(o => out.push({ key: 'foreign_war', icon: '⚔', label: 'Fight', sub: o.label.includes('2 CP') ? '2 CP' : `${fw.cost ?? 1} CP`,
    title: o.label, off: fw.why_not || over(o.label.includes('2 CP') ? 2 : fw.cost), go: () => DIALOG_ACTIONS.foreign_war.open(o.value) }));
  const pir = row('piracy');
  if (pir) {
    const sea = (S.def.seas || []).find(z => z.id === id);
    const ships = sea && !id.startsWith('ocean_') && S.markers.some(x => x.kind === 'unit' && x.space === id && cat(x.ctype)?.unit === 'ns' && commanderOf(unitPower(x)) === me);
    const nao = id.startsWith('ocean_') && S.markers.find(x => x.kind === 'nao' && x.space === id && playerOf(S.def.naos.find(n => n.id === x.id)?.power) === me);
    if (ships || nao) out.push({ key: 'piracy', icon: '☠', label: 'Piracy', sub: `${pir.cost ?? '?'} CP`, title: 'Initiate piracy (16.4, 16.5)',
      off: (nao && !ships && !oceanSettlers(id, me).length ? 'no settlement of another player there' : null) || pir.server_why || (canPirate(me) ? pir.why_not : null) || over(pir.cost), go: () => openPiracy(nao ? { nao: nao.id } : { zone: id }) });
  }
  return out;
}
// ── Spring deployment from the map (10; the moderator, 18 Dec 2026): when it is your turn
// to deploy, a click on one of your home keys offers its deployment ("Deploy · Castile");
// the places it may reach light up, and a click on one of them fills the form of the
// Spring panel above, which stays the other way to do it. Naval Escort: a click on a
// home port with a squadron, or on an Ocean Zone with one, offers where it may go.
// a line saying what the next click on the map does (the panel's message may be closed): in the boards' row,
// not over the places it asks for (audit 4, CORG-2 and PAGEC-4)
function dropMoveHint() { if (document.getElementById('tm-map-hint')?.dataset.kind === 'move') mapHint(''); }
function mapHint(t, kind) {
  let h = document.getElementById('tm-map-hint');
  const size = () => document.getElementById('tm-tabs')?.style.setProperty('--hint-h', `${document.getElementById('tm-map-hint') ? Math.ceil(h.parentElement.offsetHeight) : 0}px`);
  if (!t) { h?.remove(); size(); return; }
  if (!h) { h = document.createElement('div'); h.id = 'tm-map-hint'; h.className = 'tm-map-hint'; (document.querySelector('#tm-tabs > .pip-tabbar') || document.body).prepend(h); }
  h.dataset.kind = kind || '';
  h.innerHTML = `${ESC(t)} <button class="btn-ghost btn-sm" type="button">✕</button>`;
  h.querySelector('button').addEventListener('click', () => { if (_actPick) return stopActPick(); if (_moving) { _moving = null; mapHint(''); renderPanel(); return; } if (_springPick) { _springPick = null; S.ctrl?.targets([]); } mapHint(''); });
  size();
}
// The places just lit up are in sight (audit 4, PAGEC-4): a map drawn near shows them all on a phone, and at
// least some on a wide screen; on a phone the page then scrolls to them, between the boards' row and the bar at the foot.
function showLit(ids) {
  const canvas = document.getElementById('tm-board-canvas'), els = [...document.querySelectorAll('#tm-board-canvas .tm-target')];
  if (!canvas || !els.length || !S.ctrl) return;
  const at = () => els.map(e => { const r = e.getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; });
  const m = S.ctrl.root.getBoundingClientRect(), seen = at().filter(([x, y]) => x > m.left && x < m.right && y > m.top && y < m.bottom).length;
  if (shellNarrow() ? seen < els.length : !seen) S.ctrl.fit(ids);
  if (!shellNarrow() || document.body.classList.contains('tm-table-mode')) { canvas.scrollIntoView({ block: 'nearest', behavior: 'smooth' }); return; }
  const top = document.querySelector('#tm-tabs > .pip-tabbar')?.offsetHeight || 0, foot = innerHeight - (document.getElementById('tm-phone-nav')?.offsetHeight || 0);
  const c = canvas.getBoundingClientRect(), ys = at().map(p => p[1]);
  const by = c.height <= foot - top ? (c.top < top ? c.top - top : Math.max(0, c.bottom - foot))
    : Math.min(c.bottom - foot, Math.max(c.top - top, (Math.min(...ys) + Math.max(...ys) - top - foot) / 2));
  if (Math.abs(by) > 1) window.scrollBy({ top: by, behavior: 'smooth' });
}
let _springPick = null;    // {power, name, key, dests}: waiting for the place to deploy to
function springRadial(id, ev) {
  const sp = S.ctx.spring && S.ctx.spring();
  if (!sp || S.ctx.readOnly()) return false;
  const v = sp.v, items = [];
  if (v.naval) {
    const o = v.naval;
    // a place with a squadron of his own and one on loan comes twice, "place|which", with its name
    const here = (l) => l.filter(x => x.id.split('|')[0] === id);
    here(o.out).forEach(x => o.oceans.forEach(z => items.push({ icon: '⚓', label: 'Escort', sub: `to ${z.name}`, title: `Naval Escort: a squadron from ${x.name} to ${z.name}`, go: () => sp.naval(x.id, z.id) })));
    here(o.back).forEach(x => o.ports.forEach(pt => items.push({ icon: '⚓', label: 'Back', sub: `to ${pt.name}`, title: `Naval Escort: a squadron back from ${x.name} to ${pt.name}`, go: () => sp.naval(x.id, pt.id) })));
    if (items.length) items.push({ icon: '✕', label: 'No escort', title: 'Naval Escort: none this turn', go: () => { if (confirm('No Naval Escort this turn?')) sp.naval(null, null); } });
  } else if (v.troops) {
    v.troops.forEach(row => {
      const k = (row.keys || []).find(x => x.id === id);
      if (!k) return;
      const units = (k.classes || []).reduce((a, c) => a + (c.unit === 'art' ? 0 : c.avail || 0), 0), lds = (k.leaders || []).length;
      const own = (k.dests_of || {})[row.power];       // 9.4, 20.1: where its own units may enter
      const dests = (k.dests || []).map(d => d.id).filter(d => !own || own.includes(d));
      items.push({ icon: '➜', label: 'Deploy', sub: row.name, title: `Spring deployment of ${row.name} from ${placeName(id)}: ${units} unit${units === 1 ? '' : 's'}${lds ? ` and ${lds} leader${lds === 1 ? '' : 's'}` : ''}`,
        off: dests.length ? null : 'nowhere it may go', go: () => {
          _springPick = { power: row.power, name: row.name, key: id, dests };
          S.ctrl?.targets(dests); mapHint(`Click where ${row.name} deploys from ${placeName(id)}: the places lit up (or choose it in the Spring panel).`);
        } });
    });
    if (items.length) v.troops.filter(row => (row.keys || []).some(x => x.id === id)).forEach(row => items.push({ icon: '✕', label: 'No deploy', sub: row.name,
      title: `No Spring deployment for ${row.name} (ticked in the Spring panel; confirm there)`, go: () => { sp.skip(row.power); sp.show(); } }));
  }
  if (!items.length) return false;
  return showRing(id, ev, items, v.naval ? 'Naval Escort' : 'Spring deployment');
}
function springDest(id, ev) {
  const pk = _springPick; _springPick = null; S.ctrl?.targets([]); mapHint('');
  const sp = S.ctx.spring && S.ctx.spring();
  if (!sp || !pk.dests.includes(id)) return false;
  const err = sp.setTroop(pk.power, pk.key, id);
  if (err) { alert(err); sp.show(); return true; }
  const rows = sp.v.troops || [], others = rows.filter(r => r.power !== pk.power && (r.keys || []).length);
  showRing(id, ev, [
    { icon: '✔', label: others.length ? 'Confirm all' : 'Deploy', sub: others.length ? `${rows.length} powers` : pk.name,
      title: others.length ? `Confirms every deployment as the Spring panel shows it now: ${others.map(r => r.name).join(', ')} too` : `${pk.name} deploys to ${placeName(id)}`,
      go: () => { if (!others.length || confirm(`Confirm all your deployments?\n\n${rows.map(r => sp.plan(r.power)).join('\n')}\n\n(Cancel to set the others on the map or in the Spring panel first.)`)) sp.confirm(); } },
    { icon: '☰', label: 'Adjust', sub: 'units', title: 'Choose fewer units or leaders in the Spring panel', go: () => sp.show() },
  ], `${pk.name} here`);
  return true;
}
function startMove(id, picks, what) {
  picking();
  _moving = { from: id, picks };
  S.place = id; renderPanel();
  const t = `Now click where the ${what === 'naval' ? 'ships go' : 'troops go'} on the map (or untick what stays in the panel). CASTLE counts the CP when they move.`;
  msg(t); mapHint(t, 'move');
}
// ── Map-first actions (the owner, 21 Dec 2026; the mock-up's action chips): choose an
// action of the menu, then the map. Its legal places light up (the server's own list,
// the menu's select) and a click on one does it, through the same server action, which
// checks every rule and counts the CP. Recruiting first; the select and Do stay.
const MAP_FIRST = new Set(['move', 'naval_move', 'regular', 'militia', 'cavalry', 'artillery', 'guanche',          // recruit
  'squadron', 'corsair', 'escort', 'nao', 'fortress_main', 'fortress_settlement',             // build
  'control', 'unrest',                                                                          // control, remove unrest
  'assault', 'piracy', 'foreign_war']);                                                         // the fights, through their dialogs
let _actPick = null;          // {key, label, cost, places: {id: option}}: waiting for the place
function actPickEsc(e) { if (e.key === 'Escape') { e.stopPropagation(); stopActPick(); } }
function stopActPick(quiet) {
  if (!_actPick) return;
  _actPick = null; S.ctrl?.targets([]); mapHint('');
  document.removeEventListener('keydown', actPickEsc, true);
  if (!quiet) { _menuSel._open = null; renderImpulse(); }
}
function actPickPlaces(key) {
  if (key === 'move' || key === 'naval_move') {       // your stacks; the place chosen, startMove lights where it may go
    const what = key === 'move' ? 'land' : 'naval', places = {};
    [...new Set(S.markers.map(x => x.space).filter(Boolean))].forEach(id => {
      const picks = P_OK(id) ? movablePicks(id, what) : [];
      if (picks.length) places[id] = { move: () => startMove(id, picks, what) };
    });
    return { a: { label: key === 'move' ? 'Move a formation' : 'Move ships' }, places };
  }
  const m = _menu.data, a = m && m.budget && m.actions.find(x => x.key === key);
  if (!a || (a.why_not && !DIALOG_ACTIONS[key])) return null;
  const places = {};
  if (DIALOG_ACTIONS[key] && !a.server) {        // assault, piracy, foreign war: the radial's own segments
    dialogPlaceIds(key).forEach(id => {
      const items = radialItems(id, m).filter(x => x.key === key && !x.off);
      if (items.length) places[id] = { label: items.map(x => x.title || x.label).join(' · '), items };
    });
    return { a, places };
  }
  (a.choices || []).forEach(o => { if (o.value && !o.full && !((o.cp ?? a.cost) > m.budget.left)) places[o.value] = o; });
  return { a, places };
}
// a place the map draws (a counter may be in a box off the map)
const P_OK = (id) => !!S.ctrl?.place(id);
function startActPick(key) {
  picking();
  const got = actPickPlaces(key);
  if (!got) return;
  const ids = Object.keys(got.places);
  if (!ids.length) { toast(`${got.a.label}: there is no place for it now`, 'notice'); renderImpulse(); return; }
  closeRadial(); _springPick = null;
  if (_moving) { _moving = null; renderPanel(); }
  _actPick = { key, label: got.a.label, cost: got.a.cost, places: got.places };
  S.ctrl?.targets(ids);
  // a place the map does not draw (a settlement shown elsewhere) cannot light up: then the select
  if (!document.querySelector('.tm-target')) {
    _actPick = null; S.ctrl?.targets([]);          // the list, already open in the panel
    renderImpulse();
    return;
  }
  mapHint(`${got.a.label}${got.a.cost != null ? ` (${got.a.cost} CP)` : ''}: click ${ids.length === 1 ? 'the place' : `one of the ${ids.length} places`} lit up on the map. Esc or ✕ to stop.`);
  document.addEventListener('keydown', actPickEsc, true);
  showTab('map');
  if (shellNarrow()) shellSheet(null);
  showLit(ids);
  renderImpulse();
}
// where a fight of the menu may be done (its dialog decides the rest)
function dialogPlaceIds(key) {
  const me = S.ctx.faction();
  if (key === 'assault') return [...new Set(DIALOG_ACTIONS.assault.choices().map(o => String(o.value).split('|')[0]))];
  if (key === 'foreign_war') return [...new Set(myWars().map(o => String(o.value).split('|')[0]))];
  if (key === 'piracy') return [...new Set(S.markers.filter(x => x.space && (
    (x.kind === 'unit' && !x.space.startsWith('ocean_') && cat(x.ctype)?.unit === 'ns' && commanderOf(unitPower(x)) === me)
    || (x.kind === 'nao' && x.space.startsWith('ocean_') && playerOf(S.def.naos.find(n => n.id === x.id)?.power) === me))).map(x => x.space))];
  return [];
}
async function actPickPlace(id, ev) {
  const pk = _actPick, o = pk.places[id];
  if (!o) { toast(`${placeName(id)}: not a place for “${pk.label}”. Click one lit up, or ✕ to stop.`); return; }
  if (o.choose) { o.choose(ev || { clientX: innerWidth / 2, clientY: innerHeight / 2 }); return; }
  if (o.move) { stopActPick(true); _menuSel._open = null; renderImpulse(); o.move(); return; }
  if (o.items) {                                   // a fight: its dialog; with several ways (a card, no CP), the ring
    stopActPick(true);
    if (o.items.length === 1 || !ev) { o.items[0].go(); return; }
    showRing(id, ev, o.items, pk.label);
    return;
  }
  stopActPick(true);
  await radialAction(pk.key, id, `${pk.label}: ${o.label}`);
}
// A Nao is drawn at random from the force pool: never undone (games/tm/undo.py)
const IRREVERSIBLE_ACTIONS = new Set(['nao']);
// 12.2: with units of more than one of his powers there, the player chooses which gains control. The
// extra of the action's body: {} (nothing to choose), {power}, or null (he closed the question)
function askControlPower(key, choice) {
  const o = ((_menu.data?.actions || []).find(x => x.key === key)?.choices || []).find(x => x.value === choice);
  if (!o || !(o.powers || []).length) return Promise.resolve({});
  return new Promise(done => {
    const [box, close] = modal(`<div class="section-title" style="margin-bottom:.4rem">Control ${ESC(placeName(choice))} (12.2)</div>
      <div class="text-sm">You have units of more than one of your powers: choose which gains control.</div>
      <div class="tm-acts" style="margin-top:.6rem">${o.powers.map(p => `<button class="btn-primary btn-sm" data-cpw="${ESC(p.value)}">${ESC(p.label)}</button>`).join(' ')}
        <button class="btn-secondary btn-sm" data-cancel>Cancel</button></div>`);
    box.querySelectorAll('[data-cpw]').forEach(b => b.addEventListener('click', () => { done({ power: b.dataset.cpw }); close(); }));
    box.querySelector('[data-cancel]').addEventListener('click', () => done(null));
    box.parentElement.addEventListener('click', e => { if (e.target === box.parentElement) done(null); });
  });
}
async function radialAction(key, choice, label) {
  if (IRREVERSIBLE_ACTIONS.has(key) && S.ctx.confirmIrreversible
      && !(await S.ctx.confirmIrreversible(`${label || key}${choice ? ` · ${placeName(choice)}` : ''}`))) return;
  const extra = await askControlPower(key, choice);
  if (!extra) return;
  try {
    _menu.err = ''; _menu.data = await S.ctx.api.tmAction(S.game.id, { action: key, choice, ...extra }, S.ctx.faction()); S.ctx.reload();
    toast(`Done: ${label}.${IRREVERSIBLE_ACTIONS.has(key) ? '' : ' “↶ Undo” in the Actions panel takes it back while nothing else has happened.'}`);
  }
  catch (e) { _menu.err = e.message; renderImpulse(); alert(`Not done (${label}): ${e.message}`); }
}
function openRadial(id, ev) {
  if (!myImpulseOpen() || !_menu.data || !_menu.data.budget) return false;
  const m = _menu.data;
  if (m.budget.left <= 0) return false;
  const items = radialItems(id, m);
  if (!items.some(x => !x.off)) return false;       // nothing to spend CP on here: the usual panel
  return showRing(id, ev, items, `${m.budget.left} CP left`);
}
// the ring itself: items [{icon, label, sub, title, off, go}] around the place, a note under its name
function showRing(id, ev, items, note) {
  // compact, and smaller still with few choices (the moderator, 18 Dec 2026)
  const n = items.length, R = n <= 2 ? 66 : n <= 4 ? 76 : n <= 8 ? 86 : 98, r = 31, W = 2 * R + 12;
  const cx = Math.min(Math.max(ev.clientX, W / 2 + 6), window.innerWidth - W / 2 - 6);
  const cy = Math.min(Math.max(ev.clientY, W / 2 + 6), window.innerHeight - W / 2 - 50);
  const pt = (a, rad) => [W / 2 + rad * Math.cos(a), W / 2 + rad * Math.sin(a)];
  const seg = (i) => {
    const a0 = -Math.PI / 2 + (i - 0.5) * 2 * Math.PI / n + 0.012, a1 = -Math.PI / 2 + (i + 0.5) * 2 * Math.PI / n - 0.012;
    const big = a1 - a0 > Math.PI ? 1 : 0, [x0, y0] = pt(a0, R), [x1, y1] = pt(a1, R), [x2, y2] = pt(a1, r), [x3, y3] = pt(a0, r);
    return n === 1 ? `M${W / 2 - R},${W / 2}a${R},${R} 0 1,0 ${2 * R},0a${R},${R} 0 1,0 ${-2 * R},0ZM${W / 2 - r},${W / 2}a${r},${r} 0 1,1 ${2 * r},0a${r},${r} 0 1,1 ${-2 * r},0Z`
      : `M${x0},${y0}A${R},${R} 0 ${big},1 ${x1},${y1}L${x2},${y2}A${r},${r} 0 ${big},0 ${x3},${y3}Z`;
  };
  const top = S.markers.find(x => x.space === id && x.kind === 'unit' && playerOf(unitPower(x)) === S.ctx.faction())
    || S.markers.find(x => x.space === id && (x.kind === 'unit' || x.kind === 'control'));
  const el = document.createElement('div');
  el.className = 'tm-radial'; el.style.left = `${cx - W / 2}px`; el.style.top = `${cy - W / 2}px`; el.style.width = `${W}px`;
  el.innerHTML = `<svg width="${W}" height="${W}" viewBox="0 0 ${W} ${W}" role="menu" aria-label="Actions in ${ESC(placeName(id))}">
      <circle cx="${W / 2}" cy="${W / 2}" r="${R + 3}" class="tm-radial-rim"/>
      ${items.map((x, i) => {
        const a = -Math.PI / 2 + i * 2 * Math.PI / n, [lx, ly] = pt(a, (R + r) / 2);
        return `<g class="tm-radial-seg${x.off ? ' off' : ''}${i % 2 ? ' alt' : ''}" data-i="${i}" role="menuitem" tabindex="${x.off ? -1 : 0}" aria-disabled="${!!x.off}">
          <title>${ESC((x.title || `${x.label} ${x.sub || ''}`) + (x.off ? ` (${x.off})` : ''))}</title>
          <path d="${seg(i)}"/>
          ${x.img ? `<image href="${x.img}" x="${lx - 15}" y="${ly - 25}" width="30" height="20" preserveAspectRatio="xMidYMid meet"/>` : `<text x="${lx}" y="${ly - 8}" class="tm-radial-ic">${x.icon}</text>`}
          <text x="${lx}" y="${ly + 3}" class="tm-radial-lb">${ESC(x.label)}</text>
          ${x.sub ? `<text x="${lx}" y="${ly + 12}" class="tm-radial-sb">${ESC(x.sub.length > 14 ? x.sub.slice(0, 13) + '…' : x.sub)}</text>` : ''}</g>`;
      }).join('')}
      <circle cx="${W / 2}" cy="${W / 2}" r="${r - 4}" class="tm-radial-hub"/>
    </svg>
    <div class="tm-radial-center" style="width:${2 * r - 6}px;top:${W / 2}px">${top ? ctrImg(top, 18) : ''}<div>${ESC(placeName(id))}</div><div class="tm-radial-cp">${ESC(note || '')}</div></div>
    <div class="tm-radial-btns"><button class="btn-secondary btn-sm" data-r="details">Details</button> <button class="btn-secondary btn-sm" data-r="close">Close</button></div>`;
  document.body.appendChild(el);
  requestAnimationFrame(() => el.classList.add('on'));
  const pick = (i) => { const x = items[i]; if (!x || x.off) return; closeRadial(); x.go(); };
  el.querySelectorAll('.tm-radial-seg').forEach(g => {
    g.addEventListener('click', (e) => { e.stopPropagation(); pick(+g.dataset.i); });
    g.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); pick(+g.dataset.i); } });
  });
  el.querySelector('[data-r="details"]').addEventListener('click', () => { closeRadial(); _springPick = null; S.place = id; renderPanel(); });
  el.querySelector('[data-r="close"]').addEventListener('click', () => closeRadial());
  const key = (e) => { if (e.key === 'Escape') closeRadial(); };
  const away = (e) => { if (!el.contains(e.target)) closeRadial(); };
  document.addEventListener('keydown', key, true);
  setTimeout(() => { if (_radial && _radial.el === el) document.addEventListener('pointerdown', away, true); }, 0);
  _radial = { el, key, away };
  el.querySelector('.tm-radial-seg:not(.off)')?.focus({ preventScroll: true });
  return true;
}
// the moderator may undo, for its player, the last action of the impulse menu (games/tm/undo.py)
let _modUndo = { key: null, undo: null, loading: false };
function modUndoHtml(last, used, total) {
  const gv = S.game.game_variables || {};
  const key = `${S.game.id}:${last.player}:${gv.tm_impulse.turn}:${gv.tm_impulse.n}:${used}:${total}:${S.game.sync_token || ''}`;   // any change refetches it
  if (_modUndo.key !== key && !_modUndo.loading) {
    _modUndo.loading = true;
    S.ctx.api.tmActions(S.game.id, last.player).then(d => { _modUndo = { key, undo: d.undo || null, loading: false, player: last.player }; renderImpulse(); })
      .catch(() => { _modUndo = { key, undo: null, loading: false }; });
  }
  const u = _modUndo.key === key ? _modUndo.undo : null;
  if (!u) return '';
  return `<div class="tm-row text-xs" style="margin:.2rem 0"><button class="btn-ghost btn-sm" data-modundo="${ESC(last.player)}"
      title="Moderator: undo the last action ${ESC(PLAYER_LABEL[last.player] || last.player)} took from the menu, while nothing has happened since">↶ Undo for ${ESC(PLAYER_LABEL[last.player] || last.player)}: ${ESC(u.label)}${u.where ? `, ${ESC(u.where)}` : ''} (${u.cp ? `${u.cp} CP back` : 'free'})</button></div>`;
}
let _menu = { key: null, data: null, loading: false };
const _menuSel = {};   // what is chosen in each select, kept across redraws
function menuHtml(last, used, total) {
  const gv = S.game.game_variables || {};
  const key = `${S.game.id}:${gv.tm_impulse.turn}:${gv.tm_impulse.n}:${used}:${total}:${JSON.stringify(gv.tm_markers || []).length}:${S.game.sync_token || ''}`;   // a free move changes nothing else
  if (_menu.key !== key && !_menu.loading) {
    _menu.loading = true;
    S.ctx.api.tmActions(S.game.id, S.ctx.faction()).then(d => { _menu = { key, data: d, loading: false, err: _menu.err }; renderImpulse(); })
      .catch(() => { _menu = { key, data: null, loading: false }; });
  }
  const m = _menu.data;
  if (!m || !m.budget) return `<div class="tm-row text-xs text-muted">Loading the actions…</div>`;
  const left = m.budget.left;
  // piracy, assault and foreign war: done from here too, through their dialogs (the server checks and rolls)
  m.actions.forEach(a => {
    if (!DIALOG_ACTIONS[a.key] || a.server) return;
    a.dialog = true;
    a.choices = DIALOG_ACTIONS[a.key].choices();
    if (a.server_why === undefined) a.server_why = a.why_not || null;                  // these rows are kept between two drawings
    if (a.server_why) a.choices = a.choices.filter(o => o.cp === 0);                   // for its CP it is refused: only a card's own (PAGEB-10)
    if (a.choices.some(o => o.cp === 0) && !openQuestion()) { a.cost_min = 0; a.why_not = null; }
    if (!a.why_not && !a.choices.length) { const w = DIALOG_ACTIONS[a.key].none; a.why_not = typeof w === 'function' ? w() : w; }
  });
  const can = (a) => a.free || a.cost == null || (a.cost_min ?? a.cost) <= left;
  const byKey = Object.fromEntries(m.actions.map(a => [a.key, a]));
  const cp = (a) => a.free ? `free ×${a.free}` : a.server_why && a.cost_min === 0 ? '0 CP' : a.cost == null ? '? CP' : `${a.cost_min === 0 && a.cost ? '0-' : ''}${a.cost}${a.at_least ? '+' : ''} CP`;
  // moving land troops is one button: over a clear or a pass, or by sea, the place clicked says which
  const mv = ['move_clear', 'move_pass', 'naval_transport'].map(k => byKey[k]).filter(Boolean), mvOk = mv.filter(a => !a.why_not && can(a));
  const rows = [];
  if (mv.length) rows.push({ key: 'move', short: ['➜', 'Troops'], label: 'Move a formation', cost: '1+ CP', ok: mvOk.length > 0,
    why: mv.map(a => a.why_not).find(Boolean) || 'Not enough CP left', hint: '1 CP to an adjacent space, 2 over a pass; by sea 1 CP for each Sea Zone or port, 2 at least' });
  m.actions.filter(a => !mv.includes(a)).forEach(a => rows.push({ key: a.key, a, short: ACT_SHORT[a.key] || ['•', a.label], label: a.label, cost: cp(a),
    ok: !a.why_not && can(a) && (a.server || a.dialog), why: a.why_not || (can(a) ? a.how : 'Not enough CP left') || '' }));
  if (_menuSel._open && !rows.some(r => r.key === _menuSel._open && r.ok)) _menuSel._open = null;
  const btn = (r) => `<button type="button" class="tm-ab${_menuSel._open === r.key ? ' is-on' : ''}" data-ab="${r.key}" aria-pressed="${_menuSel._open === r.key}" title="${ESC(r.label)}${r.hint ? `: ${ESC(r.hint)}` : ''}">
      <span class="tm-ab-i" aria-hidden="true">${counterSrc(r.key) ? `<img src="${counterSrc(r.key)}" alt="">` : r.short[0]}</span><span class="tm-ab-l">${ESC(r.short[1])}</span><span class="tm-ab-c">${ESC(r.cost)}</span></button>`;
  // the action chosen: click a place lit up on the map, or take it from the list
  const open = (r) => {
    const a = r.a, picking = _actPick && _actPick.key === r.key;
    const list = !a ? '' : a.server
      ? `<select data-actc="${a.key}" aria-label="Where">${(a.choices || []).length > 1 ? '<option value="">where…</option>' : ''}${(a.choices || []).map(o => `<option value="${ESC(o.value)}"${o.full ? ` disabled title="${ESC(o.full)}"` : o.cp != null && o.cp > left ? ' disabled' : _menuSel[a.key] === o.value ? ' selected' : ''}>${ESC(o.label)}${o.full ? ' (no counter left, 17.1)' : ''}</option>`).join('')}</select>
         <button class="btn-primary btn-sm" data-act="${a.key}">Do</button>`
      : `${a.choices.length > 1 || a.choices[0]?.value !== '-' ? `<select data-dlgc="${a.key}" aria-label="Where">${a.choices.map(o => `<option value="${ESC(o.value)}"${o.cp != null && o.cp > left ? ' disabled' : ''}>${ESC(o.label)}</option>`).join('')}</select>` : ''}
         <button class="btn-primary btn-sm" data-dlg="${a.key}">Do…</button>`;
    return `<div class="tm-ab-open"><div class="tm-ab-t"><strong>${ESC(r.label)}</strong> <span class="text-muted">${ESC(r.cost)}</span><button type="button" class="btn-ghost btn-sm" data-abx title="Close (Esc)">✕</button></div>
      ${picking ? `<div class="tm-ab-how">👆 ${r.key === 'move' || r.key === 'naval_move' ? 'Click one of your stacks lit up on the map, then where it goes.' : 'Click a place lit up on the map.'}</div>` : r.hint ? `<div class="text-muted text-xs">${ESC(r.hint)}</div>` : ''}
      ${list ? `<div class="tm-ab-pick">${picking ? '<span class="text-muted text-xs">or here:</span> ' : ''}${list}</div>` : ''}</div>`;
  };
  const off = rows.filter(r => !r.ok);
  const groups = ACT_GROUPS.map(([name, keys]) => [name, rows.filter(r => r.ok && keys.includes(r.key)).sort((x, y) => keys.indexOf(x.key) - keys.indexOf(y.key))])
    .concat([['Other', rows.filter(r => r.ok && !ACT_GROUPS.some(([, k]) => k.includes(r.key)))]]).filter(([, r]) => r.length);
  return `${(m.grants || []).length ? `<div class="tm-imp-note">🃏 ${(m.from || []).length ? `${ESC(m.from.join(', '))}: ` : ''}${(m.grants || []).map(ESC).join(' · ')}</div>` : ''}
    ${navalUnderWay()}
    ${left <= 0 && total ? '<div class="tm-imp-note">No CP left in this impulse: end it when you are done.</div>' : ''}
    <div class="tm-abs">${groups.map(([name, rs]) => `<div class="tm-ab-g"><div class="tm-ab-gl">${name}</div><div class="tm-ab-row">${rs.map(btn).join('')}</div>
      ${rs.filter(r => r.key === _menuSel._open).map(open).join('')}</div>`).join('')}</div>
    ${off.length ? `<details class="tm-ab-off text-xs" data-fold="off" ${_menuSel._offOpen ? 'open' : ''}><summary class="text-muted">Not possible now (${off.length})</summary>
      <ul>${off.map(r => `<li><strong>${ESC(r.label)}</strong>: ${ESC(r.why)}</li>`).join('')}</ul></details>` : ''}
    <span class="error-msg" id="tm-act-err">${ESC(_menu.err || '')}</span>`;
}
// the short names and icons of the actions, and how they are grouped
const ACT_SHORT = { naval_move: ['⚓', 'Ships'], send_escort: ['⚓', 'Send escort'], regular: ['⚔', 'Regular'], militia: ['🛡', 'Militia'], cavalry: ['🐎', 'Cavalry'],
  artillery: ['💥', 'Artillery'], guanche: ['⚔', 'Guanche'], squadron: ['⚓', 'Squadron'], corsair: ['🏴', 'Corsair'], escort: ['⚓', 'Escort'], nao: ['⚓', 'Nao'],
  fortress_main: ['🏰', 'Fortress'], fortress_settlement: ['🏰', 'Fortress (settlement)'], assault: ['🪜', 'Assault'], foreign_war: ['⚔', 'Foreign war'], piracy: ['☠', 'Piracy'],
  control: ['⚑', 'Control'], unrest: ['✋', 'Remove unrest'], influence: ['🤝', 'Influence'], marriage: ['💍', 'Marriage'], consolidate: ['👑', 'Consolidate power'], north_sea: ['🌊', 'North Sea Trade'] };
const ACT_GROUPS = [['Move', ['move', 'naval_move', 'send_escort']], ['Recruit', ['militia', 'regular', 'cavalry', 'artillery', 'guanche']],
  ['Build', ['squadron', 'corsair', 'escort', 'nao', 'fortress_main', 'fortress_settlement']], ['Fight', ['assault', 'foreign_war', 'piracy']],
  ['Rule', ['control', 'unrest', 'influence', 'marriage', 'consolidate', 'north_sea']]];
// a click on an action: chosen, with its places lit up; again, or ✕, or Esc: not chosen
function toggleAction(key) {
  const was = _menuSel._open;
  stopActPick(true);
  _menuSel._open = was === key ? null : key; _menu.err = '';
  if (_menuSel._open && MAP_FIRST.has(key)) startActPick(key);
  else { if (_moving) { _moving = null; renderPanel(); } renderImpulse(); }
}
// The force pool (17.1), for everyone to read: each power's counters, how many
// are in use (on the map, on cards and boxes, waiting on the Turn Track) and how
// many are left to build. Builds are made from the action menu (or by the moderator).
let _poolPower = null, _poolOpen = false;
function renderPool() {
  const sec = document.getElementById('tm-board-section'); if (!sec || !S || !S.def) return;
  const tools = toolsHost();
  let box = document.getElementById('tm-pool');
  if (!box) {
    box = document.createElement('details'); box.id = 'tm-pool'; box.className = 'tm-tool text-sm'; box.style.margin = '.3rem 0';
    box.addEventListener('toggle', () => { if (_poolOpen !== box.open) { _poolOpen = box.open; renderPool(); } });
    if (tools) tools.appendChild(box); else sec.insertBefore(box, document.getElementById('tm-board-body'));
  }
  if (tools && !tools.contains(box)) tools.appendChild(box);
  const all = [...new Set(Object.values(S.def.catalog).map(c => c.power))];
  const me = S.ctx.faction();
  const mine = all.filter(p => S.def.powers[p]?.player === me);
  const rest = all.filter(p => !mine.includes(p)).sort((a, b) => powerName(a).localeCompare(powerName(b)));
  if (!_poolPower || !all.includes(_poolPower)) _poolPower = mine[0] || 'castile';
  let h = `<summary><strong>📦 Force pool</strong> <span class="text-muted text-xs">the counters each power has left to build (17.1)</span></summary>`;
  if (_poolOpen) {
    const opt = (p) => `<option value="${p}"${p === _poolPower ? ' selected' : ''}>${ESC(powerName(p))}</option>`;
    h += `<div class="tm-row"><span class="tm-lbl">Power</span><select id="tm-pool-power">${mine.map(opt).join('')}${mine.length ? '<option disabled>──────</option>' : ''}${rest.map(opt).join('')}</select></div>`;
    const ORDER = ['inf', 'reg', 'cav', 'art', 'order', 'ns'];
    const cts = Object.entries(S.def.catalog).filter(([, c]) => c.power === _poolPower)
      .sort(([a, x], [b, y]) => ORDER.indexOf(x.unit) - ORDER.indexOf(y.unit) || Math.max(...x.faces.map(f => f.v)) - Math.max(...y.faces.map(f => f.v)) || a.localeCompare(b));
    const rows = cts.map(([ct, c]) => {
      const used = S.markers.filter(m => m.kind === 'unit' && m.ctype === ct);
      const aside = used.filter(m => m.space === SET_ASIDE);
      const byWhen = {};
      aside.forEach(m => { const w = SET_ASIDE_WHEN[m.until] || 'when the moderator releases them'; byWhen[w] = (byWhen[w] || 0) + 1; });
      const later = Object.entries(byWhen).map(([w, n]) => `+${n} ${w}`).join(', ');
      const places = {};
      used.filter(m => m.space !== SET_ASIDE).forEach(m => { const n = placeName(m.space) + (m.lent_to ? ` (lent to ${powerName(m.lent_to)})` : ''); places[n] = (places[n] || 0) + 1; });
      const list = Object.entries(places).sort().map(([k, n]) => n > 1 ? `${ESC(k)} ×${n}` : ESC(k)).join(', ');
      const faces = [...new Set(c.faces.map(f => f.face ? `${f.v}${FACE_SHORT[f.face] || f.face}` : `${f.v}`))].join(' / ');
      const pics = c.faces.map(f => ctrImg({ kind: 'unit', ctype: ct, v: f.v, face: f.face }, 30)).join(' ');
      const left = (c.count || 0) - used.length;
      return `<tr><td>${ESC(UNIT_LABEL[c.unit] || c.unit)}${c.special ? ' <span class="text-muted">(special)</span>' : ''}</td><td style="white-space:nowrap">${pics} <span class="text-muted">${ESC(faces)}</span></td>
        <td style="text-align:center">${EVENT_ONLY[ct] ? `<span class="text-muted" title="No power builds these: the event places them">${left} of ${c.count || 0} not in play<div>only with ${ESC(EVENT_ONLY[ct])}</div></span>` : `<strong${left <= 0 ? ' class="tm-warn"' : ''}>${left}</strong> of ${c.count || 0}`}${aside.length ? `<div class="text-muted" title="The Scenario Book keeps these out of the force pool until then">${ESC(later)}</div>` : ''}${left < 0 ? `<div class="tm-warn" title="A loss was made with counters the pool lacks (5.3): re-make the stacks of this unit with fewer counters">${-left} too many: tidy the stacks</div>` : ''}</td>
        <td class="text-muted text-xs">${list || '—'}</td></tr>`;
    }).join('');
    const naos = S.def.naos.filter(n => n.power === _poolPower);
    h += rows ? `<table class="text-xs" style="border-collapse:collapse;width:100%"><thead><tr class="text-muted"><th style="text-align:left">Unit</th><th style="text-align:left">Counter</th><th>Left to build</th><th style="text-align:left">In use</th></tr></thead><tbody>${rows}</tbody></table>`
      : '<div class="text-muted text-xs">No counters of its own.</div>';
    if (naos.length) h += `<div class="text-xs" style="margin-top:.2rem">⚓ Naos: <strong>${naosOffMap(_poolPower).filter(n => !((S.game.game_variables || {}).tm_naos_lost || []).includes(n.id)).length}</strong> of ${naos.length} off the map</div>`;
    h += `<div class="text-muted text-xs" style="margin-top:.2rem">A counter on the Turn Track is still in use until it comes back at the start of the next turn. An infantry counter is a regular (R) on one face and militia (M) on the other; NS is a naval squadron. The counters the Scenario Book sets aside wait in the box "Not yet available" and come back to the pool when their event happens.</div>`;
  }
  box.open = _poolOpen;
  box.innerHTML = h;
  box.querySelector('#tm-pool-power')?.addEventListener('change', (e) => { _poolPower = e.target.value; renderPool(); });
}

// Not my impulse: who comes before me, and what I can leave decided meanwhile (the player's journey, 26 Dec 2026)
function idleHtml(acting, me) {
  const out = new Set((S.game.players || []).filter(p => p.passed_current_turn).map(p => p.faction));
  const k = PLAYERS.indexOf(acting), line = [0, 1, 2, 3].map(i => PLAYERS[(k + i) % 4]).filter((p, i) => !i || !out.has(p));
  const n = line.indexOf(me);
  return `<div class="tm-idle"><div class="tm-idle-order" aria-label="Impulse order">${line.map((p, i) =>
      `<span class="tm-idle-p${p === me ? ' is-me' : ''}${i ? '' : ' is-now'}"><i data-pw="${p}"></i>${ESC(PLAYER_LABEL[p] || p)}</span>`).join('<b aria-hidden="true">›</b>')}</div>
    <div class="text-xs"><strong>${out.has(me) ? 'You have passed: the others play on.' : n === 1 ? 'You are next.' : `${n} impulses before yours.`}</strong> <span class="text-muted">You may leave decided:</span></div>
    <div class="tm-idle-btns"><button class="btn-ghost btn-sm" data-idle="win">Response cards</button><button class="btn-ghost btn-sm" data-idle="cc">Combat cards</button><button
      class="btn-ghost btn-sm" data-idle="ord">Battle orders</button>${out.has(me) ? '' : `<button class="btn-ghost btn-sm" data-idle="pass">Pass ahead of time</button>`}</div><div class="text-xs text-muted" data-nopass></div></div>`;
}
function renderImpulse() {
  if (!S) return;
  const bar = askPanel('tm-impulse', 'tm-tool text-sm'); if (!bar) return;
  const gv = S.game.game_variables || {}, st = gv.tm_impulse;
  const inWinter = (st?.log || []).filter(e => e.kind !== 'response').slice(-1)[0]?.kind === 'winter';      // the Algiers Regency's 6 CP (18.1)
  if (!st || st.turn !== (S.game.current_turn || 1) || (gv.tm_winter_started_turn === st.turn && !inWinter)) { bar.hidden = true; return; }
  const me = S.ctx.faction(), ro = S.ctx.readOnly() || (!!gv.castle_end_pending && !S.ctx.canEnable());   // ended: nothing left to do
  const imps = (st.log || []).filter(liveImpulse);
  const last = imps.slice(-1)[0];
  const what = (e) => e.kind === 'winter' ? 'has 6 CP for naval moves and piracy in the Winter (Algiers Regency, 18.1)' : e.kind === 'headline' ? `executes the headline ${e.card ? `“${ESC(e.card)}”` : ''} as an impulse (10)` : e.kind === 'granted' ? `spends the CP that “${ESC(e.card)}” gives` : e.kind === 'skipped' ? 'lost the impulse (Holy Inquisition)' : e.kind === 'anticipation' ? 'took 3 CP ahead of turn (Strategic Anticipation)' : e.kind === 'pass' ? 'passed' : `played ${e.card ? `“${ESC(e.card)}”` : 'a card'}${e.kind === 'ops' ? ` for ${e.cp} CP` : ' as an event'}${e.kind === 'event' && e.cp ? ` (+${e.cp} CP)` : ''}`;
  const under = last && last.kind === 'granted' ? imps.filter(e => e.kind !== 'granted').slice(-1)[0] : null;    // whose event it was
  const inHeadline = !!last && (under || last).kind === 'headline';
  // 20.7: a treaty is France's one extension of the impulse (both go in the same one), or a resource is
  const mayTreaty = !(last && last.player === me && !last.done && ((last.extensions || []).length || last.special_ext || last.kind === 'anticipation'));      // one extension an impulse; Strategic Foresight's CP: a resource only
  const extendable = !!last && !['pass', 'headline', 'granted', 'winter'].includes(last.kind) && !last.done && last.player === me && !last.no_extend;
  const sp = gv.tm_spring;
  if (last && last.kind === 'headline_end' && !st.n && !(sp && sp.turn === st.turn && sp.stage === 'done')) { bar.hidden = true; return; }
  const mine = !!(last && last.player === me && !last.done && !['pass', 'headline_end', 'skipped'].includes(last.kind));
  const asked = openQuestion();                    // an answer comes first: its panel is above, and nothing else is offered
  const held = asked && !S.ctx.canEnable();        // (the moderator may go on)
  // 11.0: an impulse is extended after the CP of its card, spent or given up (the server's impulses.unspent_problem)
  const cardLeft = !last || (last.extensions || []).length ? 0 : Math.max(0, (last.cp || 0) - (last.spent || []).reduce((t, x) => t + (x.cp || 0), 0));
  const treaty = (key, label, title) => `<button class="btn-secondary btn-sm" data-${key}="1" ${cardLeft ? 'disabled' : ''} title="${title}">${label}</button>`;
  let h = '';
  if (last && last.kind !== 'pass' && last.kind !== 'headline_end') {
    const ext = (last.extensions || []).reduce((t, x) => t + (x.cp || 0), 0);
    const total = (last.cp || 0) + ext;
    const spent = (last.spent || []);
    const used = spent.reduce((t, x) => t + (x.cp || 0), 0), left = Math.max(0, total - used);
    const lab = (a) => (TM_ACTIONS.find(x => x[0] === a) || [a, a])[1];
    const undo = mine && _menu.data && _menu.data.undo;
    const endable = !asked && !ro && S.game.status === 'active' && last.player === me && !last.done && ['ops', 'event', 'anticipation', 'granted'].includes(last.kind);
    // the head: what is left, and the two things always at hand (undo, end), in sight while the panel scrolls
    h += mine ? `<div class="tm-imp-head"><div class="tm-imp-left">${total ? `<strong>${left}</strong><span>of ${total} CP left</span>` : '<span>An event, with no CP to spend</span>'}
        ${total && total <= 12 ? `<span class="tm-pips" aria-hidden="true">${Array.from({ length: total }, (_, k) => `<i class="${k < used ? 'is-used' : ''}"></i>`).join('')}</span>` : ''}</div>
      <div class="tm-imp-btns">${undo ? `<button class="btn-ghost btn-sm" data-undo="1" title="${undo.card ? 'You have done nothing with it yet: it goes back to your hand, and you may play another. The others have seen it in the journal.' : 'Undo your last action: allowed only while nothing has happened since, and never for a move or anything rolled or drawn at random'}">${undo.card ? `↩ Take back ${ESC(undo.card.name || 'the card')}` : `↶ Undo: ${ESC(undo.label)}${undo.where ? `, ${ESC(undo.where)}` : ''} (${undo.cp ? `${undo.cp} CP back` : 'free'})`}</button>` : ''}
        ${endable ? `<button class="${left ? 'btn-secondary' : 'btn-primary'} btn-sm" data-endimp="1" title="11.0: the journal tells everybody who is up next. With a resource in hand you are asked first whether to extend the impulse with it.">End impulse</button>` : ''}</div></div>` : '';
    h += `<div class="tm-imp-line text-xs">${inHeadline ? '📰 ' : ''}<strong>${ESC(PLAYER_LABEL[last.player] || last.player)}</strong>
      ${what(last)}${last.out_of_order ? ' ⚠ out of order' : ''}${ext ? ` · extended with ${(last.extensions || []).map(x => `“${ESC(x.card)}” (${x.cp} CP)`).join(', ')}` : ''}
      ${mine ? '' : `· CP ${used} of ${total} spent`}${used > total ? ' ⚠' : ''}${spent.length ? ` · ${spent.map(x => `${x.given_up ? `given up ${x.cp}` : `${ESC(lab(x.action))} ${x.free ? 'free' : x.cp}${x.auto ? '' : ' (noted)'}`}`).join(', ')}` : ''}${
      endable && (under || st.current) ? ` · <span class="text-muted">then ${ESC(PLAYER_LABEL[under ? under.player : st.current] || st.current)}</span>` : ''}</div>`;
    if (asked && mine && !ro) h += `<div class="tm-row text-xs">⏳ ${ESC(asked.text)}</div>`;
    if (!ro && last.player === me && !last.done) h += menuHtml(last, used, total);
    else if (!ro && S.ctx.canEnable() && PLAYERS.includes(last.player)) h += modUndoHtml(last, used, total);
    // "Or note by hand" is gone (the moderator, 17 Dec 2026): the action menu and the server count the CP
  }
  if (!mine) {
    const ready = !last || last.done || ['pass', 'headline_end', 'skipped'].includes(last.kind);
    h = inWinter ? h : `<div class="tm-imp-who">${inHeadline ? '📰 <strong>Headline Event</strong>' : st.current === me && ready && !ro
      ? asked ? `<strong>Your impulse</strong>: ⏳ <span>${ESC(asked.text)}</span>` : `<strong>Your impulse</strong>: play a card from your hand, or pass. <button class="btn-primary btn-sm" data-tohand>My hand</button>`
      : st.current ? `<strong>${ESC(PLAYER_LABEL[ready ? st.current : last.player] || st.current)}</strong>'s impulse${!ready && st.current ? ` · next: ${ESC(PLAYER_LABEL[st.current] || st.current)}` : ''}` : 'Everybody has passed'}
      <span class="text-muted text-xs">${inHeadline ? 'treated as an impulse (10), never extended' : `impulse ${st.n}`}</span></div>` + h;
    if (!ro && !inHeadline && !inWinter && PLAYERS.includes(me) && st.current && !(st.current === me && ready)) h += idleHtml(ready ? st.current : last.player, me);
  }
  // 11.0, 16.3, 20.9: Spain may extend its impulse without a resource (a leader to the Canaries, the extra Mesta roll)
  if (!ro && !asked && me === 'spain' && S.ctx.spainExtend && last && last.player === me && !last.done && ['ops', 'event'].includes(last.kind)
      && !(last.extensions || []).length && !last.no_extend && !last.special_ext) {      // (its dialog says why not while the card has CP left)
    h += `<div class="tm-row text-xs"><button class="btn-secondary btn-sm" data-spext="1" title="11.0: instead of a resource, Spain may extend its impulse by moving a Castilian leader to a Canary port at no cost (16.3), or by the extra Mesta roll while two Castilian militias support the War in Brittany (20.9). Either ends the impulse.">🏝 Extend without a resource…</button></div>`;
  }
  // 21.7: a Christian power not allied with the Papacy may declare war on it, on its impulse, for one random card
  const mainOf = { spain: 'spain', france: 'france', portugal: 'portugal' };
  const over = !last || last.done || ['pass', 'headline_end', 'skipped'].includes(last.kind);      // in his own impulse, before or during it
  const myOwn = over ? st.current === me : last.player === me && (under || last).player === me && last.kind !== 'anticipation';
  if (!ro && !held && mainOf[me] && !inHeadline && !inWinter && (S.ctx.payable ? S.ctx.payable() > 0 : true)
      && (myOwn || (S.ctx.canEnable() && (st.current === me || (last && last.kind !== 'pass' && last.player === me)))) && gv.papacy_ally !== me
      && !(gv.tm_markers || []).some(m => m.kind === 'piece' && m.type === 'allied' && m.space === `dip.${mainOf[me]}.papacy`)) {
    h += `<div class="tm-row text-xs"><button class="btn-secondary btn-sm" data-papwar="1" title="21.7: costs one random card from your hand (discarded). No Diplomatic Status check for the Papacy follows. You stay at war until a new Pope.">⚔ Declare war on the Papacy (1 random card)</button>
      <span class="error-msg" id="tm-papwar-err"></span></div>`;
  }
  // 20.7 Treaty of Senlis: France may sign it by extending its impulse
  const ffl = (((gv.tm_vp || {}).flags || {}).france) || {};
  const treaties = [];
  if (!ro && !held && me === 'france' && S.ctx.senlis && !inHeadline && mayTreaty && extendable
      && !ffl.senlis && (S.game.current_turn || 1) >= 3
      && !warOn('war_burgundy') && !warOn('war_brittany')) {
    treaties.push(treaty('senlis', '✒ Sign the Treaty of Senlis…', '20.7: France extends its impulse to sign it'));
  }
  if (!ro && !held && me === 'france' && S.ctx.barcelonaOpen && S.ctx.barcelonaOpen() && !inHeadline && mayTreaty && extendable) {
    treaties.push(treaty('barcelona', '✒ Sign the Treaty of Barcelona…', '20.7 (a): France extends its impulse to sign it'));
  }
  if (treaties.length) h += `<div class="tm-row text-xs" style="flex-wrap:wrap">${treaties.join(' ')}${cardLeft ? `<span class="text-muted">A treaty extends the impulse: it is signed after the CP of your card (${cardLeft} left).</span>
    <button class="btn-ghost btn-sm" data-giveup="${cardLeft}" title="11.0: they are lost, and then you may extend the impulse">Give up the ${cardLeft} CP left</button>` : ''}</div>`;
  bar.hidden = false;
  bar.classList.toggle('is-mine', mine || (st.current === me && !ro));
  bar.innerHTML = h;
  // a place being chosen on the map: still the same choice after a redraw (a live update
  // may redraw the map); gone with the impulse, the CP or the place
  if (_actPick && !_actPick.ev) {
    const got = myImpulseOpen() && actPickPlaces(_actPick.key), ids = got ? Object.keys(got.places) : [];
    if (!ids.length) { stopActPick(true); _menuSel._open = null; } else { _actPick.places = got.places; S.ctrl?.targets(ids); }
  }
  S.ctx.noPass?.();
  bar.querySelectorAll('[data-idle]').forEach(b => b.addEventListener('click', () => ({ win: openWindowConfig, cc: openCombatConfig, ord: openBattleOrders,
    pass: () => document.getElementById('pass-btn')?.click() })[b.dataset.idle]()));
  bar.querySelector('[data-tohand]')?.addEventListener('click', () => S.ctx.toHand && S.ctx.toHand());
  bar.querySelectorAll('[data-ab]').forEach(b => {
    b.addEventListener('click', () => toggleAction(b.dataset.ab));
    // the pointer over an action: its places, before choosing it
    const peek = (on) => { if (_actPick || _moving || _springPick || !MAP_FIRST.has(b.dataset.ab)) return;
      S.ctrl?.targets(on ? Object.keys((actPickPlaces(b.dataset.ab) || {}).places || {}) : [], null, { peek: true }); };
    b.addEventListener('mouseenter', () => peek(true)); b.addEventListener('mouseleave', () => peek(false));
  });
  bar.querySelector('[data-abx]')?.addEventListener('click', () => toggleAction(_menuSel._open));
  bar.querySelector('[data-senlis]')?.addEventListener('click', () => S.ctx.senlis());
  bar.querySelector('[data-giveup]')?.addEventListener('click', (e) => S.ctx.giveUp(+e.currentTarget.dataset.giveup));
  bar.querySelector('[data-spext]')?.addEventListener('click', () => S.ctx.spainExtend());
  bar.querySelector('[data-endimp]')?.addEventListener('click', () => S.ctx.endImpulse && S.ctx.endImpulse());
  bar.querySelector('[data-barcelona]')?.addEventListener('click', () => S.ctx.barcelona());
  bar.querySelector('[data-papwar]')?.addEventListener('click', async (ev) => {
    if (!confirm('Declare war on the Papacy? One random card from your hand is discarded (21.7).')) return;
    const btn = ev.currentTarget;      // null after an await
    btn.disabled = true;
    try { await S.ctx.api.tmPapacyWar(S.game.id, S.ctx.faction()); S.ctx.reload(); }
    catch (e) { btn.disabled = false; const x = bar.querySelector('#tm-papwar-err'); if (x) x.textContent = e.message; }
  });
  bar.querySelector('[data-fold="off"]')?.addEventListener('toggle', (e) => { _menuSel._offOpen = e.currentTarget.open; });
  bar.querySelectorAll('[data-actc]').forEach(x => x.addEventListener('change', () => { _menuSel[x.dataset.actc] = x.value; }));
  bar.querySelectorAll('[data-act]').forEach(b => b.addEventListener('click', async () => {
    const key = b.dataset.act, sel = bar.querySelector(`[data-actc="${key}"]`);
    const e2 = bar.querySelector('#tm-act-err');
    if (!sel || !sel.value) { e2.textContent = 'Choose where first'; return; }
    if (IRREVERSIBLE_ACTIONS.has(key) && S.ctx.confirmIrreversible
        && !(await S.ctx.confirmIrreversible(`${(ACT_SHORT[key] || [])[1] || key} · ${sel.selectedOptions[0]?.textContent || sel.value}`))) return;
    const choice = sel.value, extra = await askControlPower(key, choice);
    if (!extra) return;
    _menu.err = '';
    bar.querySelectorAll('[data-act]').forEach(x => { x.disabled = true; });
    _menu.err = '';
    try { delete _menuSel[key]; _menuSel._open = null; stopActPick(true); _menu.data = await S.ctx.api.tmAction(S.game.id, { action: key, choice, ...extra }, S.ctx.faction()); S.ctx.reload(); }
    catch (e) { _menu.err = e.message; renderImpulse(); }
  }));
  bar.querySelectorAll('[data-dlg]').forEach(b => b.addEventListener('click', () => {
    const key = b.dataset.dlg, sel = bar.querySelector(`[data-dlgc="${key}"]`);
    DIALOG_ACTIONS[key].open(sel ? sel.value : '-');
  }));
  bar.querySelector('[data-modundo]')?.addEventListener('click', async (ev) => {
    const who = ev.currentTarget.dataset.modundo;
    if (!confirm(`${ev.currentTarget.textContent.trim()}?\n\nThe journal keeps both the action and its undoing.`)) return;
    ev.currentTarget.disabled = true;
    try { await S.ctx.api.tmActionUndo(S.game.id, who); _modUndo.key = null; S.ctx.reload(); }
    catch (e) { _modUndo.key = null; alert('No undo: ' + e.message); renderImpulse(); }
  });
  bar.querySelector('[data-undo]')?.addEventListener('click', async (ev) => {
    if (!confirm(`${ev.currentTarget.textContent.trim()}?\n\nThe journal keeps both the action and its undoing.`)) return;
    ev.currentTarget.disabled = true;
    try { _menu.err = ''; _menu.data = await S.ctx.api.tmActionUndo(S.game.id, S.ctx.faction()); S.ctx.reload(); }
    catch (e) { _menu.err = e.message; _menu.key = null; renderImpulse(); }
  });
}

// A move out of a Plague space waiting for its losses (13.1; backend castle/games/tm/plague.py).
// A card event waiting for its player's choices (games/tm/events.py): the form the
// server sent (one select per single choice, a checkbox list per multiple), or
// "do it by hand", which clears it.
// ── The answers of an event, on the map (25 Dec 2026): a field whose options are places
// ("reg|avila", "cadiz") may be answered there. Its places light up; a place with several
// options asks which in the ring; answered, the next empty field of the form follows.
const optPlace = (v) => String(v).split(/[|:,]/).find(t => P_OK(t));
function evPlaces(f) {
  const by = {};
  (f.options || []).forEach(o => { const id = optPlace(o.value); if (id) (by[id] = by[id] || []).push(o); });
  return by;
}
function evClasses(f) {      // the options "class|1", "class|2"… of a count, by class
  const by = new Map();
  (f.options || []).forEach(o => { const c = o.value.slice(0, o.value.lastIndexOf('|')); by.set(c, [...(by.get(c) || []), o]); });
  return [...by];
}
function evOnMap(f) { const n = (f.options || []).length; return n > 1 && Object.values(evPlaces(f)).flat().length >= n * 0.6; }
// A click on a place that my event asks for, with nothing chosen before: the ring offers it (a table, 29 Dec 2026:
// the move of The Crown of Aragon was sought on the map). "Details" there opens the place as always.
function eventRadial(id, ev) {
  const p = (S.game.game_variables || {}).tm_event;
  if (!p?.form || S.ctx.readOnly() || (p.asks || p.player) !== S.ctx.faction()) return false;
  const box = document.getElementById('tm-event');
  const f = p.form.fields.find(x => evOnMap(x) && evPlaces(x)[id]);
  if (!box || !f) return false;
  return showRing(id, ev, evPlaces(f)[id].map(o => ({ icon: '•', label: evShort(o), title: o.label, go: () => evSet(p, f, o) })), f.label);
}
const evShort = (o) => String(o.label).split(/ in | at | from |:|\(/)[0].trim() || o.label;
const evSig = (p) => `${S.game.id}|${p.nid}|${p.turn}|${p.form.fields.map(f => f.key + (f.options || []).length)}`;
let _evFlow = null;        // the form last answered on the map: the next one of the same event goes on there
function evFlowOn(p) {
  if (!_evFlow || _actPick || _evFlow.sig === evSig(p) || _evFlow.ev !== `${S.game.id}|${p.nid}|${p.turn}`) return;
  _evFlow.sig = evSig(p);
  const f = p.form.fields.length === 1 && p.form.fields[0];
  if (f && evOnMap(f)) queueMicrotask(() => startEvPick(p.form, f.key));
}
// One answer given on the map goes into the form; then the next place it asks for, or its Apply
function evSet(p, f, o) {
  const box = document.getElementById('tm-event'), form = p.form;
  _evFlow = { ev: `${S.game.id}|${p.nid}|${p.turn}`, sig: evSig(p) };
  if (f.max === 1) { const sel = box.querySelector(`[data-evf="${f.key}"]`); if (sel) { sel.value = o.value; sel.dispatchEvent(new Event('change')); } }
  else { const c = [...box.querySelectorAll(`[data-evm="${f.key}"]`)].find(x => x.value === o.value); if (c) { c.checked = !c.checked; c.dispatchEvent(new Event('change', { bubbles: true })); } }
  if (f.max !== 1 && box.querySelectorAll(`[data-evm="${f.key}"]:checked`).length < f.max) { startEvPick(form, f.key); return; }
  const next = f.max === 1 && form.fields.find(x => x.max === 1 && x.key !== f.key && evOnMap(x) && !box.querySelector(`[data-evf="${x.key}"]`)?.value);
  if (next) { startEvPick(form, next.key); return; }
  stopActPick(true);
  if (shellNarrow()) shellSheet('now'); else shellPart('now');
  box.querySelector('[data-ev="go"]')?.focus();
}
function startEvPick(form, key) {
  picking();
  const box = document.getElementById('tm-event'), f = form.fields.find(x => x.key === key);
  if (!box || !f) return;
  closeRadial();
  if (_moving || (S.place && shellNarrow())) { _moving = null; if (shellNarrow()) S.place = null; renderPanel(); }      // on a phone the place's panel covers the map
  const by = evPlaces(f), single = f.max === 1;
  const set = (o) => { const p = (S.game.game_variables || {}).tm_event; if (p?.form) evSet(p, f, o); };
  const places = {};
  Object.entries(by).forEach(([id, os]) => { places[id] = { choose: (ev) => os.length === 1 ? set(os[0])
    : showRing(id, ev, os.map(o => ({ icon: '•', label: evShort(o), title: o.label, go: () => set(o) })), f.label) }; });
  const done = single ? '' : ` (${box.querySelectorAll(`[data-evm="${f.key}"]:checked`).length} of ${f.max})`;
  _actPick = { key: `ev:${key}`, ev: true, label: f.label, places };
  S.ctrl?.targets(Object.keys(places));
  mapHint(`${f.label}${done}: click ${Object.keys(places).length === 1 ? 'the place' : `one of the ${Object.keys(places).length} places`} lit up on the map. Esc or ✕ to stop.`);
  document.addEventListener('keydown', actPickEsc, true);
  showTab('map');
  if (shellNarrow()) shellSheet(null);
}
const EV_DRAFT = {};       // what is chosen in an event's form, kept across redraws (another player's action redraws it)
const HAND_DRAFT = {};     // the card chosen in a hand field, kept across redraws
function renderEvent() {
  if (!S) return;
  const box = askPanel('tm-event', 'tm-tool text-sm'); if (!box) return;
  const p = (S.game.game_variables || {}).tm_event;
  if (!p || !p.form) { if (_actPick?.ev) stopActPick(true); box.hidden = true; box.innerHTML = ''; return; }      // its choice on the map with it (audit 4, CORG-5)
  const me = S.ctx.faction(), ro = S.ctx.readOnly(), mine = !ro && ((p.asks || p.player) === me || S.ctx.canEnable());
  const queued = ((S.game.game_variables || {}).tm_event_queue || []).length;
  const backOf = (f) => (p.form.back || {})[f.key] || [];      // the way back has its own button
  const field = (f) => {
    // a card of a hand: the form names none (the game's variables are the table's); filled below from the asker's own hand
    if (f.hand && f.max > 1) return `<div class="tm-evf"><span class="tm-evf-l">${ESC(f.label)} <span class="text-muted">(choose ${f.min === f.max ? f.min : `${f.min} to ${f.max}`})</span></span>
      <div class="tm-evf-list" data-evhand="${ESC(f.key)}">loading your hand…</div></div>`;
    if (f.hand) return `<label class="text-xs" style="display:block;margin:.2rem 0">${ESC(f.label)}:
      <select data-evf="${ESC(f.key)}" data-evhand="${ESC(f.key)}"><option value="">${f.min === 0 ? '(none)' : 'loading your hand…'}</option></select></label>`;
    const dear = f.dear ? `<div class="text-xs" data-evdear="${ESC(f.key)}"></div>` : '';      // 5.3: what the choice costs beyond the units it names
    const opts = f.options || [], onMap = mine && evOnMap(f) ? `<button type="button" class="btn-secondary btn-sm" data-evmap="${ESC(f.key)}" title="Choose it on the map">🗺 Map</button>` : '';
    if (f.max === 1) return `<div class="tm-evf"><label for="tm-evf-${ESC(f.key)}">${ESC(f.label)}</label><div class="tm-evf-row">
      <select id="tm-evf-${ESC(f.key)}" data-evf="${ESC(f.key)}">${f.min === 0 ? '<option value="">(none)</option>' : opts.length > 1 ? '<option value="">choose…</option>' : ''}${opts.filter(o => !backOf(f).includes(o.value)).map(o => `<option value="${ESC(o.value)}">${ESC(o.label)}</option>`).join('')}</select>${onMap}</div>${dear}</div>`;
    // units of a few classes: how many of each, with the boxes of the form hidden behind (what is sent, kept and counted)
    if (f.count) return `<div class="tm-evf"><span class="tm-evf-l">${ESC(f.label)}</span><div class="tmb-picks">${evClasses(f).map(([cls, os]) =>
      `<div class="tmb-pick"><div>${unitName(cls, os.length)}</div>${stepper(os.length, 0, `data-evc="${ESC(f.key)}" data-cls="${ESC(cls)}"`)}</div>`).join('')}</div>
      <div hidden>${opts.map(o => `<input type="checkbox" data-evm="${ESC(f.key)}" value="${ESC(o.value)}">`).join('')}</div>${dear}</div>`;
    return `<div class="tm-evf"><div class="tm-evf-row"><span class="tm-evf-l">${ESC(f.label)} <span class="text-muted">(choose ${f.min === f.max ? f.min : `${f.min} to ${f.max}`})</span></span>${onMap}</div>
      ${opts.length > 12 ? `<input type="search" data-evq="${ESC(f.key)}" placeholder="Filter…">` : ''}
      <div class="tm-evf-list">${opts.map(o =>
        `<label data-evl="${ESC(f.key)}"><input type="checkbox" data-evm="${ESC(f.key)}" value="${ESC(o.value)}"> ${ESC(o.label)}</label>`).join('')}</div>${dear}</div>`;
  };
  box.hidden = false;
  const evName = p.name || p.nid;
  box.innerHTML = `<div class="tm-ev-h">🃏 <strong>${ESC(evName)}</strong>${p.level === 'auto' ? '' : ' <span class="auto-badge auto-partial">⚙ partial</span>'}
      <span class="text-muted text-xs">for ${ESC(PLAYER_LABEL[p.asks || p.player] || p.asks || p.player)}</span></div>
    ${p.form.title && p.form.title !== evName ? `<div>${ESC(p.form.title)}</div>` : ''}${p.form.text ? `<div class="text-muted text-xs">${ESC(p.form.text)}</div>` : ''}${mine && p.form.private ? `<div class="${p.form.back ? 'tm-evwho' : 'text-muted text-xs'}${p.form.back && p.form.private.startsWith('⚠') ? ' tm-evsum-warn' : ''}">${ESC(p.form.private)}</div>` : ''}${queued ? `<div class="text-muted text-xs">(${queued} more event${queued === 1 ? '' : 's'} waiting)</div>` : ''}
    ${mine ? `<div>${p.form.fields.map(field).join('')}
      ${p.form.mover ? '<div class="text-sm" data-evsum role="status"></div>' : ''}
      <button class="btn-primary btn-sm" data-ev="go"${p.form.open ? ' data-open="1"' : ''}>${ESC(p.form.go || 'Apply')}</button>
      ${p.form.back ? '<button class="btn-secondary btn-sm" data-ev="back" data-open="1">← Back</button>' : ''}
      ${S.ctx.faction() === 'moderator' ? '<button class="btn-ghost btn-sm" data-ev="skip" title="Moderator: CASTLE does nothing more with this event, you apply it by hand on the map">Do it by hand</button>' : ''}
      <span class="error-msg" id="tm-ev-err"></span></div>`
      : '<div class="text-muted text-xs">Waiting for its player to choose.</div>'}`;
  if (_actPick && _actPick.ev && !(mine && p.form.fields.some(f => `ev:${f.key}` === _actPick.key))) stopActPick(true);
  // what was already chosen in this form
  const dk = (k) => `${S.game.id}|${p.nid}|${p.turn}|${p.form.title}|${p.form.mover || ''}|${k}`;
  if (mine) {
    box.querySelectorAll('[data-evf]:not([data-evhand])').forEach(x => {
      const v = EV_DRAFT[dk(x.dataset.evf)] ?? p.form.fields.find(f => f.key === x.dataset.evf)?.preset?.[0];
      if (v && [...x.options].some(o => o.value === v)) x.value = v;
      x.addEventListener('change', () => { EV_DRAFT[dk(x.dataset.evf)] = x.value; });
    });
    box.querySelectorAll('[data-evm]').forEach(x => {
      x.checked = (EV_DRAFT[dk(x.dataset.evm)] || p.form.fields.find(f => f.key === x.dataset.evm)?.preset || []).includes(x.value);
      x.addEventListener('change', () => { EV_DRAFT[dk(x.dataset.evm)] = [...box.querySelectorAll(`[data-evm="${x.dataset.evm}"]:checked`)].map(y => y.value); });
    });
    p.form.fields.filter(f => f.dear).forEach(f => {
      const inputs = [...box.querySelectorAll(`[data-evm="${f.key}"],[data-evf="${f.key}"]`)];
      const tell = () => { box.querySelector(`[data-evdear="${f.key}"]`).textContent = evDearText(f, inputs.filter(x => x.type === 'checkbox' ? x.checked : x.value).map(x => x.value)); };
      inputs.forEach(x => x.addEventListener('change', tell)); tell();
    });
    box.querySelectorAll('[data-evc]').forEach(x => {
      const mineOf = [...box.querySelectorAll(`[data-evm="${x.dataset.evc}"]`)].filter(c => c.value.startsWith(`${x.dataset.cls}|`));
      x.value = mineOf.filter(c => c.checked).length;
      x.addEventListener('input', () => {
        const n = Math.max(0, Math.min(mineOf.length, parseInt(x.value, 10) || 0));
        mineOf.forEach((c, i) => { c.checked = i < n; });
        mineOf[0]?.dispatchEvent(new Event('change'));
      });
    });
    if (p.form.mover) { const say = () => evWho(box, p.form); box.querySelectorAll('[data-evm],[data-evc],[data-evf]').forEach(x => { x.addEventListener('input', say); x.addEventListener('change', say); }); say(); }
    // the last step says all of it in the question that confirms it: who goes, from where and to where
    const to = p.form.back?.dest && box.querySelector('[data-evf="dest"]');
    if (to) { const say = () => { const go = box.querySelector('[data-ev="go"]'), t = to.selectedOptions[0];
      if (to.value) go.setAttribute('data-confirm', `${p.form.private || ''} To: ${t.textContent}`); else go.removeAttribute('data-confirm'); }; to.addEventListener('change', say); say(); }
    box.querySelectorAll('[data-evmap]').forEach(b => b.addEventListener('click', () => startEvPick(p.form, b.dataset.evmap)));
    evFlowOn(p);
  }
  const handFields = mine ? p.form.fields.filter(f => f.hand) : [];
  if (handFields.length) {
    const draftKey = (f) => `${p.nid}|${p.turn}|${f.key}`;
    S.ctx.api.getHand(S.game.id, p.asks || p.player).then(cards => {
      handFields.forEach(f => {
        const sel = box.querySelector(`[data-evhand="${f.key}"]`);
        if (!sel) return;
        const ok = (c) => c.state === 'in_hand' && (f.hand.resources || !['naval', 'caravan'].includes(c.deck_type))
          && !(f.hand.exclude.includes('home') && c.card?.is_home_card) && !(f.hand.exclude.includes('bull') && c.card?.card_natural_id === 'TM-130')
          && !(f.hand.exclude.includes('mandatory') && (c.card?.card_type === 'mandatory' || c.card?.mandatory_event))
          && (!f.hand.only || f.hand.only.includes(c.id));
        const list = (cards || []).filter(ok);
        const name = (c) => `${['naval', 'caravan'].includes(c.deck_type) ? 'Resource: ' : ''}${ESC(c.card?.name || '?')}${c.card?.ops_value != null ? ` (${c.card.ops_value} CP)` : ''}`;
        if (f.max > 1) {
          const had = String(HAND_DRAFT[draftKey(f)] || '').split(',');
          sel.innerHTML = list.length ? list.map(c => `<label><input type="checkbox" data-evm="${ESC(f.key)}" value="${c.id}"${had.includes(String(c.id)) ? ' checked' : ''}> ${name(c)}</label>`).join('') : 'no card you may choose';
          sel.addEventListener('change', () => { HAND_DRAFT[draftKey(f)] = [...sel.querySelectorAll(':checked')].map(x => x.value).join(','); });
          return;
        }
        sel.innerHTML = `<option value="">${f.min === 0 ? '(none)' : list.length ? 'choose…' : 'no card you may choose'}</option>`
          + list.map(c => `<option value="${c.id}"${HAND_DRAFT[draftKey(f)] === String(c.id) ? ' selected' : ''}>${name(c)}</option>`).join('');
        sel.addEventListener('change', () => { HAND_DRAFT[draftKey(f)] = sel.value; });
      });
    }).catch(e => { const x = box.querySelector('#tm-ev-err'); if (x) x.textContent = 'Your hand could not be read: ' + e.message; });
  }
  const send = async (btn, body) => {
    btn.disabled = true;
    try { await S.ctx.api.tmEvent(S.game.id, body); S.ctx.reload(); }
    catch (e) { btn.disabled = false; const x = box.querySelector('#tm-ev-err'); if (x) x.textContent = e.message; }      // no form left: a second press, the event was over
  };
  box.querySelector('[data-ev="go"]')?.addEventListener('click', (ev) => {
    const answers = {};
    p.form.fields.forEach(f => {
      if (f.max === 1) { const v = box.querySelector(`[data-evf="${f.key}"]`)?.value; answers[f.key] = v ? [v] : []; }
      else answers[f.key] = [...box.querySelectorAll(`[data-evm="${f.key}"]:checked`)].map(x => x.value);
    });
    // a compulsory choice left open: said here, nothing sent (it used to go with the first of the list)
    const open = p.form.fields.find(f => f.max === 1 && f.min > 0 && !answers[f.key].length && (f.options || []).length > 1);
    if (open) { box.querySelector('#tm-ev-err').textContent = `Choose first: ${open.label}`; box.querySelector(`[data-evf="${open.key}"]`)?.focus(); return; }
    if (p.form.mover && !Object.values(answers).some(v => v.length)) { box.querySelector('#tm-ev-err').textContent = 'Choose who goes first, or press Back'; return; }
    send(ev.currentTarget, { action: 'answer', answers });
  });
  box.querySelector('[data-ev="back"]')?.addEventListener('click', (ev) => {
    Object.keys(EV_DRAFT).filter(k => k.startsWith(`${S.game.id}|${p.nid}|${p.turn}|`)).forEach(k => delete EV_DRAFT[k]);      // the server proposes again what was chosen
    if (_evFlow) _evFlow.sig = evSig(p);
    send(ev.currentTarget, { action: 'answer', answers: p.form.back });
  });
  box.querySelector('[data-ev="skip"]')?.addEventListener('click', (ev) => send(ev.currentTarget, { action: 'skip' }));
  box.querySelectorAll('[data-evq]').forEach(q => q.addEventListener('input', () => {
    const t = q.value.trim().toLowerCase();
    box.querySelectorAll(`[data-evl="${q.dataset.evq}"]`).forEach(l => {
      l.style.display = !t || l.textContent.toLowerCase().includes(t) || l.querySelector('input').checked ? '' : 'none';
    });
  }));
}
// Who goes, as it is being chosen (a table, 1 Jan 2027: a leader left alone, his units at 0, and nothing said so)
function evWho(box, form) {
  const slot = box.querySelector('[data-evsum]'); if (!slot) return;
  const n = box.querySelectorAll('[data-evm="units"]:checked').length, all = box.querySelectorAll('[data-evm="units"]').length, from = placeName(form.mover);
  const one = box.querySelector('[data-evf="leader"]');      // a single leader there: a list to choose from, not a box to tick
  const lead = one ? (one.value && one.selectedOptions[0].textContent.trim()) || '' : [...box.querySelectorAll('[data-evm="leader"]:checked')].map(x => x.closest('label').textContent.trim()).join(', ');
  slot.classList.toggle('tm-evsum-warn', !n && all > 0);
  slot.textContent = n ? (lead ? `${n} of the ${all} units of ${from} go, with ${lead}` : `${n} of the ${all} units of ${from} go, with no leader`)
    : lead ? (all ? `⚠ ${lead} would go alone: the ${all} units stay in ${from}` : `${lead} would go alone`) : 'Nobody is chosen yet';
}
function renderPlague() {
  if (!S) return;
  const box = askPanel('tm-plague', 'tm-tool text-sm'); if (!box) return;
  const p = (S.game.game_variables || {}).tm_plague;
  if (!p) { box.hidden = true; box.innerHTML = ''; return; }
  if (!engState()) pickDraftScope(`plague:${p.from}:${p.hits}`);
  const me = S.ctx.faction(), ro = S.ctx.readOnly(), mine = !ro && (p.player === me || S.ctx.canEnable());
  const avail = (p.picks || []).filter(x => x.cls);
  box.hidden = false;
  box.innerHTML = `⚕ <strong>Plague</strong> (13.1): ${ESC(PLAYER_LABEL[p.player] || p.player)}'s move out of ${ESC(placeName(p.from))} lost <strong>${p.hits}</strong> unit${p.hits === 1 ? '' : 's'}${(p.leaders_out || []).length ? ` and ${p.leaders_out.length} leader${p.leaders_out.length === 1 ? '' : 's'} to the Turn Track` : ''}.
    ${mine ? `<div class="text-xs">Choose which units die: ${picksEditor(avail, 'pl', false)}<div data-dear></div> <button class="btn-primary btn-sm" data-pl="go">Lose these and move on</button> <span class="error-msg" id="tm-pl-err"></span></div>`
      : '<span class="text-muted text-xs">Waiting for its player to choose the losses.</span>'}`;
  const tell = () => { const x = box.querySelector('[data-dear]'); if (x) x.textContent = dearText(p.dear, readPicks(box, avail, 'pl')); };
  tell(); box.oninput = tell;
  box.querySelector('[data-pl="go"]')?.addEventListener('click', async (ev) => {
    const btn = ev.currentTarget;      // null after an await
    btn.disabled = true;
    try { await S.ctx.api.tmPlague(S.game.id, { losses: readPicks(box, avail, 'pl') }, S.ctx.faction()); S.ctx.reload(); }
    catch (e) { btn.disabled = false; box.querySelector('#tm-pl-err').textContent = e.message; }
  });
}
