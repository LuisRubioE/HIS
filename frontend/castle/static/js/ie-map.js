import { toast } from './toast.js?v=3';
import { placeActionsSlot, fillPlaceActions } from './ie-place.js?v=10';
import { renderIeVp, ieVpOn } from './ie-vp.js?v=5';
import { moveClick, renderPassage } from './ie-move.js?v=11';
import { warSlot, fillWar, warClick } from './ie-war-moves.js?v=6';
// alert() no longer stops the page: a toast says the same (toast.js)
const alert = (m) => toast(m, 'notice');
// Imperial Elegy map and boards for CASTLE: state, moves and the place panel.
//
// The board state is game_variables.ie_markers, one entry per physical counter:
//   { kind:'piece', type, space, face? }
// `type` names a counter kind in ie-board.json (pieces), `face` its side
// (0 = front: full strength, influence, diplomacy…). `space` is a map space, a
// naval box, a box or track cell on the map, or a cell of one of the other
// boards (pd.<power>.… player displays, mpit.…, gw.…). One entry per counter
// means the server's three-way merge composes moves by different players.
// How many counters of a kind exist is `count` (1 if absent); the rest are in
// the pool, as at the table.

const ESC = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const J = (x) => JSON.parse(JSON.stringify(x === undefined ? null : x));
const canon = (x) => Array.isArray(x) ? '[' + x.map(canon).join(',') + ']'
  : (x && typeof x === 'object') ? '{' + Object.keys(x).sort().map(k => JSON.stringify(k) + ':' + canon(x[k])).join(',') + '}'
  : JSON.stringify(x === undefined ? null : x);
const same = (a, b) => canon(a) === canon(b);
const PLAYERS = ['germany', 'uk', 'france', 'austria', 'russia', 'ottoman'];
const TYPE_LABEL = { key: 'key', capital: 'capital', subcapital: 'subcapital', territory: 'territory', navalbase: 'naval base', special: 'special space' };
const EDGE_LABEL = { clear: 'clear', difficult: 'difficult', severe: 'severe', xmap: 'severe, to another map', tsrr: 'Trans-Siberian Railroad' };
const MAP_LABEL = { main: 'main map', na: 'North America', africa: 'Africa map', asia: 'Asia map', pacific: 'South & Central Pacific' };
const FP_LABEL = { italy: 'Italy', china_japan: 'Qing China and Japan', germany: 'Germany', africa: 'Africa', balkans: 'Balkans',
  central_europe: 'Central Europe', low_countries: 'Low Countries', great_game: 'Great Game', caucasus: 'Caucasus' };
const TABS = [
  { id: 'map', label: 'Map', sections: ['ie-board-section'] },
  { id: 'displays', label: 'Player Displays', sections: ['ie-displays-section'] },
  { id: 'mpit', label: 'Influence Track', sections: ['ie-mpit-section'] },
  { id: 'gw', label: 'Great War', sections: ['ie-gw-section'] },
  { id: 'vp', label: '👑 VP', sections: ['ie-vp-section'] },          // IE-8, with the sequence only (ie-vp.js)
  { id: 'aids', label: 'Player Aids', sections: ['ie-aids-section'] },
];

let S = null;   // { def, game, ctx, markers, base, dirty, saving, queue, ctrl, place, moving }
let _tab = 'map', _display = null, _aid = null;

// ── lookups ───────────────────────────────────────────────────────────────
const pieceDef = (t) => S.def.pieces[t] || { name: t, faces: [], group: 'marker' };
const powerName = (p) => S.def.powers[p]?.name || (p ? p[0].toUpperCase() + p.slice(1) : '—');
const spaceOf = (id) => S.def.spaces.find(s => s.id === id);
let _slotIndex = null;
function slotIndex() {
  if (!_slotIndex) {
    _slotIndex = {};
    S.def.panels.forEach(pn => pn.slots.forEach(s => { _slotIndex[s.id] = { slot: s, panel: pn }; }));
  }
  return _slotIndex;
}
function placeName(id) {
  if (!id) return '—';
  const sp = spaceOf(id); if (sp) return sp.name;
  const z = S.def.seas.find(s => s.id === id); if (z) return z.name + ' Box';
  const b = S.def.boxes.find(x => x.id === id); if (b) return b.name;
  const s = slotIndex()[id];
  if (s) return (s.panel.power ? s.panel.name + ' display: ' : s.panel.id === 'mpit' ? '' : s.panel.name + ': ') + s.slot.name;
  return id;
}
// Where a place is drawn: the map or one of the boards.
function boardOf(id) {
  if (spaceOf(id) || S.def.seas.some(s => s.id === id) || S.def.boxes.some(b => b.id === id)) return 'map';
  const s = slotIndex()[id];
  if (!s) return null;
  return s.panel.power ? 'displays' : s.panel.id === 'mpit' ? 'mpit' : 'gw';
}
const onBoard = (t) => S.markers.filter(m => m.type === t).length;
const poolLeft = (t) => (pieceDef(t).count || 1) - onBoard(t);
function pieceName(m) {
  const pc = pieceDef(m.type);
  const fn = pc.faceNames && pc.faceNames[m.face || 0];
  const of = m.type === 'm_generic_sq' && fleetPower(m) ? ` of ${powerName(fleetPower(m))}` : '';
  return pc.name + of + (fn ? ` (${fn})` : '');
}
function ctrImg(m, h = 34) {
  const a = S.ctrl?.artOf(m) || window.IeBoard.artOf(S.def, m);
  return a ? `<img src="${a.src}" alt="" style="height:${h}px;width:auto;vertical-align:middle">` : '';
}

// ── control (4.7) ─────────────────────────────────────────────────────────
// With no marker a space is held by its colour: a player's home space, or the
// minor power whose flag fills a purple space; a purple space with no flag is
// uncontrolled. A control marker (an influence marker on its control side),
// a minor's control marker or an independent minor power marker says otherwise.
function controlInfo(id) {
  const sp = spaceOf(id); if (!sp) return null;
  const here = S.markers.filter(m => m.space === id);
  const occ = here.find(m => pieceDef(m.type).group === 'occupied');
  const ctl = here.find(m => pieceDef(m.type).group === 'influence' && (m.face || 0) === 1)
    || here.find(m => pieceDef(m.type).group === 'minor_control');
  const infl = here.find(m => pieceDef(m.type).group === 'influence' && !(m.face || 0));
  const imp = here.find(m => pieceDef(m.type).group === 'imp');
  let who, how;
  if (ctl) { who = pieceDef(ctl.type).power; how = 'control marker'; }
  else if (imp) { who = sp.egyptian ? 'egypt' : (sp.owner || sp.nat?.[0] || null); how = 'independent minor power'; }
  else if (sp.home !== 'minor') { who = sp.home; how = 'home space'; }
  else { who = sp.owner || null; how = sp.owner ? 'its own colours' : 'uncontrolled'; }
  return { who, how, marker: ctl || imp || null, influence: infl ? pieceDef(infl.type).power : null, occupied: occ ? pieceDef(occ.type).power : null };
}
// The control choice "independent minor power" (4.7.1): an IMP marker in a player's space
// (its people's own minor; in the Egyptian spaces, Egypt). Asked for by the players, 18 Dec 2026.
const IMP = '__imp';
function setControl(id, power) {
  const sp = spaceOf(id); if (!sp) return;
  const before = controlInfo(id);
  S.markers = S.markers.filter(m => !(m.space === id && ['minor_control', 'imp'].includes(pieceDef(m.type).group))
    && !(m.space === id && pieceDef(m.type).group === 'influence' && (m.face || 0) === 1));
  const natural = sp.home !== 'minor' ? sp.home : (sp.owner || null);
  if (power === IMP) {                            // 4.7.1: a player's space gone independent
    S.markers.push({ kind: 'piece', type: 'imp', space: id });
    persist(`🏳 ${sp.name}: independent minor power (was ${before.who ? powerName(before.who) : 'uncontrolled'})`);
    return;
  }
  if (power && power !== natural) {
    const t = PLAYERS.includes(power) ? `${power}_infl` : S.def.pieces[`m_${power}_control`] ? `m_${power}_control` : null;
    if (t) S.markers.push({ kind: 'piece', type: t, space: id, face: S.def.pieces[t].faces.length > 1 ? 1 : 0 });
    else S.markers.push({ kind: 'piece', type: 'imp', space: id });
    // a player's influence there gives way to the control marker (12.11)
    S.markers = S.markers.filter(m => !(m.space === id && pieceDef(m.type).group === 'influence' && !(m.face || 0) && pieceDef(m.type).power === power));
  }
  persist(`🏳 ${sp.name}: ${power ? powerName(power) : 'uncontrolled'} control (was ${before.who ? powerName(before.who) : 'uncontrolled'})`);
}

// ── keys on the player displays (3.2.1) ──────────────────────────────────
// Territorial keys: controlled keys (squares and stars) with a land connection
// back to the capital through the player's own spaces (never neutral or
// allied ones); colonial keys: the others. RU and AU count all as territorial;
// OT counts its Arab and Egyptian keys apart (33.6), and Tunisia and Tripoli
// only if it reaches them by land. German unification spaces are always
// territorial for GE (33.1); India is two colonial keys for the UK (33.2). A
// key under a pacification marker does not count until pacified (12.x).
// Checked against the 1850s setup: every printed track position comes out.
const IE_CAPITAL = { germany: 'berlin', uk: 'london', france: 'paris', austria: 'vienna', russia: 'st_petersburg', ottoman: 'istanbul' };
let _landAdj = null;
function landAdj() {
  if (_landAdj) return _landAdj;
  _landAdj = {};
  (S.def.edges || []).forEach(e => { (_landAdj[e.a] = _landAdj[e.a] || new Set()).add(e.b); (_landAdj[e.b] = _landAdj[e.b] || new Set()).add(e.a); });
  return _landAdj;
}
// the spaces a player reaches by land from the capital through their own spaces
// 4.7, 21.1: a space with rebels in it (a WoI marker, or an always-rebel army) cannot be
// controlled: no key, no power projection, no land connection through it (ie_tracks.py)
function inRebellion() {
  return new Set(S.markers.filter(m => m.type === 'woi' || pieceDef(m.type).power === 'rebels' || pieceDef(m.type).alwaysRebel).map(m => m.space));
}
function ownerOf(p) { const reb = inRebellion(); return (id) => !reb.has(id) && controlInfo(id)?.who === p; }
function landReach(p) {
  const own = ownerOf(p);
  const reach = new Set(), cap = IE_CAPITAL[p], adj = landAdj();
  if (cap && own(cap)) {
    const q = [cap]; reach.add(cap);
    while (q.length) { const x = q.shift(); (adj[x] || []).forEach(y => { if (!reach.has(y) && spaceOf(y) && own(y)) { reach.add(y); q.push(y); } }); }
  }
  return reach;
}
const OT_LAND_LOC = ['tunisia', 'tripoli'];   // 33.6: count (as keys and for power projection) only with a LoC by land
function keyCounts(p) {
  const own = ownerOf(p);
  const reach = landReach(p);
  const pac = new Set(S.markers.filter(m => m.type === 'pacification').map(m => m.space));
  let t = 0, c = 0;
  S.def.spaces.forEach(sp => {
    if (!['key', 'capital', 'subcapital'].includes(sp.type) || sp.outOfPlay || !own(sp.id) || pac.has(sp.id)) return;
    if (p === 'ottoman') {
      if (OT_LAND_LOC.includes(sp.id) && !reach.has(sp.id)) return;
      if ((sp.nat || []).includes('arab') || sp.egyptian) c++; else t++;
    } else if (p === 'austria' || p === 'russia') t++;
    else if (p === 'germany' && sp.unif === 'germany') t++;
    else if (reach.has(sp.id)) t++;
    else c += (p === 'uk' && sp.id === 'india') ? 2 : 1;
  });
  // the permanent ally of the independent Confederate States (IE-032): card_rules.csa_ally
  if (S.markers.some(m => m.type === `${p}_dipl` && m.space === 'the_south' && +(m.face || 0) === 1)
    && S.markers.some(m => m.type === 'm_csa_control')) c++;
  return { t, c };
}
// Move the key markers on the player displays to what the map says. Returns
// the changes, for the journal.
function syncKeyTracks() {
  const out = [];
  PLAYERS.forEach(p => {
    const k = keyCounts(p);
    [['tkeys', k.t, 'territorial'], ['ckeys', k.c, 'colonial']].forEach(([kind, n, label]) => {
      const t = `${p}_${kind}`, m = S.markers.find(x => x.type === t);
      const cells = trackCells(t);
      if (!m || !cells || !cells.length) return;
      const top = +cells[cells.length - 1].split('.').pop();
      const want = `pd.${p}.${kind}.${Math.max(0, Math.min(top, n))}`;
      if (m.space !== want && cells.includes(want)) {
        const was = trackAt(t);
        m.space = want;
        out.push(`${powerName(p)} ${label} keys ${was ?? '?'} → ${Math.min(top, n)}`);
      }
    });
  });
  return out;
}

// ── saving ────────────────────────────────────────────────────────────────
// Everything automatic and the order in "enforce" (backend games/ie/sequence.py closed): only the moderator
// changes the board, the dice modifiers and the corrections by hand; a player acts through the actions
export const IE_AUTO = ['end', 'move', 'war', 'gw', 'map', 'nat', 'events', 'responses', 'hand', 'board'];
export function ieClosed(game) {
  const gv = (game || {}).game_variables || {};
  return !!(gv.ie_seq && gv.ie_board && Array.isArray(gv.ie_markers) && (gv.ie_rules || {}).order === 'enforce'
    && IE_AUTO.every(k => (gv.ie_auto || []).includes(k)));
}
const handsOff = () => S.ctx.readOnly() || (ieClosed(S.game) && S.ctx.faction() !== 'moderator');

function persist(label) {
  if (!S || handsOff()) return;
  const keys = syncKeyTracks();
  if (keys.length) label = (label ? label + ' · ' : '') + '🔑 ' + keys.join(', ');
  S.dirty = true;
  draw();
  if (label) S.ctx.log(label);
  S.queue = (S.queue || Promise.resolve()).then(async () => {
    const gid = S.game.id, mine = J(S.markers), base = J(S.base);
    if (same(mine, base)) { S.dirty = false; return; }
    S.saving++;
    S.base = mine;
    try {
      await S.ctx.api.updateVariables(gid, { game_variables: { ie_markers: mine }, base: { ie_markers: base } }, S.ctx.faction());
    } catch (e) {
      S.base = base;
      S.ctx.notify('Map not saved: ' + e.message);
      // refused by the rules (5.7: a marker the influence actions place): the board goes back
      // to the server's, so the next save does not carry the refused change again
      if (e.status === 403 && base) { S.markers = J(base); S.dirty = false; S.moving = null; draw(); renderPanel(); S.ctx.reload(); }
    } finally {
      S.saving--;
      if (same(J(S.markers), S.base)) S.dirty = false;
    }
  });
}

// ── drawing ───────────────────────────────────────────────────────────────
// ── power projection (3.3.1) and cards for next turn (10.2) ──────────────
// Power projection: per naval box, 1 for controlling a port on it, 2 for a
// port and a naval base; at most three European boxes count; never more than
// twice the naval units the player controls, their allied minors' included
// (3.3.1); for OT, Tunisia and Tripoli only with a LoC by land (33.6). The
// server counts the same way (backend castle/ie_tracks.py) and moves the marker.
function alliedMinors(p) {   // 12.8: an ally marker stands in a space of its minor power
  const out = new Set();
  S.markers.forEach(m => {
    if (m.type === `${p}_dipl` && (m.face || 0) === 1) {
      const who = controlInfo(m.space)?.who;
      if (who && !IE_CAPITAL[who]) out.add(who);
    }
  });
  return out;
}
// Whose naval unit (ie_tracks.fleet_power): the generic Minor power squadron belongs to
// the minor it was placed for, or else to the minor that controls its space.
function fleetPower(m) {
  const pw = pieceDef(m.type).power;
  if (pw || m.type !== 'm_generic_sq') return pw;
  if (m.minor) return m.minor;
  const who = controlInfo(m.space)?.who;
  return who && !IE_CAPITAL[who] ? who : null;
}
function powerProjection(p) {
  const per = [], reach = p === 'ottoman' ? landReach(p) : new Set(), own = ownerOf(p);
  S.def.seas.forEach(z => {
    const ports = S.def.spaces.filter(sp => (sp.ports || []).includes(z.id) && own(sp.id)
      && !(p === 'ottoman' && OT_LAND_LOC.includes(sp.id) && !reach.has(sp.id)));
    if (!ports.length) return;
    const v = ports.some(sp => sp.type === 'navalbase') && ports.some(sp => sp.type !== 'navalbase') ? 2 : 1;
    per.push({ sea: z, v });
  });
  const eu = per.filter(x => x.sea.european).sort((a, b) => b.v - a.v);
  const counted = [...eu.slice(0, 3), ...per.filter(x => !x.sea.european)];
  const fleets = new Set([p, ...alliedMinors(p)]);
  const naval = S.markers.filter(m => pieceDef(m.type).group === 'naval' && fleets.has(fleetPower(m)) && !/^pd\./.test(m.space)).length;
  const raw = counted.reduce((t, x) => t + x.v, 0);
  return { value: Math.min(raw, naval * 2), raw, naval, boxes: counted, dropped: eu.slice(3) };
}
// where a track marker stands: its cell's number (null when off the track)
function trackAt(type) {
  const m = S.markers.find(x => x.type === type);
  const k = /\.(\d+)$/.exec(m?.space || '');
  return k ? +k[1] : null;
}
const FP_CARDS = { fp_germany: 1, fp_italy: 1, fp_china_japan: 1, fp_africa: 1, fp_low_countries: 0.5, fp_great_game: 0.5,
  fp_balkans: 0.5, fp_central_europe: 0.5, fp_caucasus: 0.5, fp_suez: 0.5 };
const COLONIAL_CARD = { germany: 4, france: 4, uk: 14 };   // colonial keys for +1 card (player displays)
function cardsNextTurn(p) {
  const lines = [], add = (label, n) => { if (n) lines.push([label, n]); };
  const ind = trackAt(`${p}_industry`) ?? 0;
  add(`Industry ${ind}`, ind >= 6 ? 5 : ind >= 3 ? 4 : 3);
  const stab = trackAt(`${p}_stability`);
  if (stab != null) add(`Stability ${stab}`, stab <= 1 ? -1 : (stab === 6 || (p === 'russia' && stab === 5)) ? 1 : 0);
  if (COLONIAL_CARD[p] && (trackAt(`${p}_ckeys`) ?? 0) >= COLONIAL_CARD[p]) add(`${COLONIAL_CARD[p]}+ colonial keys`, 1);
  const mine = S.markers.filter(m => (m.space || '').startsWith(`pd.${p}.`));
  mine.filter(m => FP_CARDS[m.type]).forEach(m => add(pieceDef(m.type).name, FP_CARDS[m.type]));
  if (p === 'uk' && mine.some(m => (m.type === 'uk_india' || m.type === 'india_card') && !(m.face || 0)) && controlInfo('india')?.who === 'uk') add('India stable', 1);
  if (p === 'russia' && mine.some(m => m.type === 'russia_tsrr' && m.face === 1)) add('Trans-Siberian Railroad', 1);
  if (p === 'france' && mine.some(m => m.type === 'france_city_of_light' && (m.face || 0) >= 4)) add('City of Light (4+)', 1);
  if (mine.some(m => m.type === 'master_caucasus')) add('Master of the Caucasus', 0.5);
  mine.forEach(m => add(pieceDef(m.type).name + ' marker', { card_plus1: 1, card_minus1: -1, card_plus_half: 0.5 }[m.type] || 0));
  const sum = lines.reduce((t, [, n]) => t + n, 0);
  return { total: Math.max(3, Math.ceil(sum)), sum, lines };   // halves round up (4.1.1); never fewer than 3
}
// Keep each player's own Power Projection marker where the map puts it, and
// tell the server how many cards each player draws next turn.
function syncDerived() {
  if (!S || handsOff() || S.dirty || S.saving || S.moving) return;
  const me = S.ctx.faction();
  if (PLAYERS.includes(me)) {
    const m = S.markers.find(x => x.type === `${me}_pp`), pp = Math.min(15, powerProjection(me).value);
    if (m && /^vp\.\d+$/.test(m.space) && m.space !== `vp.${pp}`) {
      const was = m.space.slice(3); m.space = `vp.${pp}`;
      persist(`⚓ ${powerName(me)} power projection ${was} → ${pp} (automatic, 3.3.1)`);
    }
  }
  // The cards each player draws next turn are the server's now (backend
  // castle/hand_sizes.py works them out after every change, as cardsNextTurn
  // does): nothing to send.
}
// The summary above the player displays, and the Prep Phase discard (10.4).
function renderSummary() {
  const host = document.getElementById('ie-summary');
  if (!host || !S) return;
  const ro = S.ctx.readOnly(), me = S.ctx.faction(), gv = S.game.game_variables || {};
  const turn = S.game.current_turn || 1, done = ((gv.ie_prep_stability || {})[turn] || []);
  const fmt = (n) => (n > 0 ? '+' : n < 0 ? '−' : '') + (Math.abs(n) === 0.5 ? '½' : String(Math.abs(n) % 1 ? Math.abs(n).toFixed(1) : Math.abs(n)));
  let h = '<div class="pip-vp-grid">';
  PLAYERS.forEach(p => {
    const c = cardsNextTurn(p), pp = powerProjection(p);
    h += `<div class="pip-vp-card"><div class="pip-vp-head"><strong>${ESC(powerName(p))}</strong><span class="pip-vp-total">${c.total} cards</span></div>
      <div class="pip-vp-lines">${c.lines.map(([l, n]) => `<div class="pip-vp-line item"><span>${ESC(l)}</span><span>${fmt(n)}</span></div>`).join('')}
      ${c.sum !== c.total ? `<div class="pip-vp-line item text-muted text-xs"><span>${c.sum < 3 ? 'minimum 3 (10.2)' : 'halves round up (4.1.1)'}</span><span>${c.total}</span></div>` : ''}</div>
      <div class="pip-vp-cardsrow"><span>Power projection <span class="text-muted text-xs">(${pp.boxes.map(b => `${b.sea.name} ${b.v}`).join(', ') || 'no ports'}${pp.raw > pp.value ? `; capped at 2 × ${pp.naval} naval units` : ''}${pp.dropped.length ? `; only 3 European boxes count` : ''})</span></span><strong>${pp.value}</strong></div>`;
    // 10.4: the discard is the Prep Phase's; once the Diplomacy is over a game that refuses it shows no button
    const seqNow = gv.ie_seq || null;
    const late = !!seqNow && !['prep', 'diplomacy'].includes(seqNow.phase) && (gv.ie_rules || {}).order === 'enforce';
    if (p === me && !ro && S.game.status === 'active' && (!late || done.includes(p))) {
      h += done.includes(p) ? `<div class="text-muted text-xs">Prep Phase discard done this turn.</div>`
        : `<div class="tm-row">${(trackAt(`${p}_stability`) ?? 6) < 6 ? `<button class="btn-secondary btn-sm" data-prep="stab">Prep: discard a random card → +1 stability</button>`
            : '<span class="text-muted text-xs">Stability at 6: nothing to gain from the Prep Phase discard.</span>'}
          ${p === 'uk' && S.markers.some(m => m.type === 'uk_india' && m.face) ? `<button class="btn-ghost btn-sm" data-prep="india">… or flip India to stable</button>` : ''}</div>`;
    }
    h += '</div>';
  });
  host.innerHTML = h + '</div>';
  host.querySelectorAll('[data-prep]').forEach(b => b.addEventListener('click', () => prepDiscard(b.dataset.prep)));
}
// The server does it in one go (backend castle/games/ie/prep.py): the random
// discard, the stability marker (or India) and the once-a-turn note.
async function prepDiscard(kind) {
  const p = S.ctx.faction();
  if (!confirm(kind === 'india' ? 'Discard a random card (not a home card or a mandatory event) to flip India to its stable side?'
    : 'Discard a random card (not a home card or a mandatory event) to gain 1 stability? Once per Prep Phase (10.4).')) return;
  try {
    await S.ctx.api.iePrepDiscard(S.game.id, kind, p);
    S.ctx.reload();
  } catch (e) { alert('Not done: ' + e.message); }
}

// The map without its units (Georgios, 14 Dec): armies, fleets and expeditionary forces
// hidden from the map only, a choice of this browser's; the displays keep them.
const HIDE_KEY = 'castle.ie.hideUnits';
const UNIT_GROUPS = new Set(['army', 'naval', 'ec', 'ef']);
function unitsHidden() { try { return localStorage.getItem(HIDE_KEY) === '1'; } catch (_) { return false; } }
function unitsToggle() {
  const head = document.querySelector('#ie-board-section .pip-board-head');
  if (!head || head.querySelector('#ie-units-toggle')) return;
  const lab = document.createElement('label');
  lab.className = 'text-xs'; lab.style.marginLeft = 'auto'; lab.style.cursor = 'pointer';
  lab.title = 'Hide the armies, fleets and expeditionary forces to see the map beneath (only on this screen; nothing changes in the game)';
  lab.innerHTML = '<input type="checkbox" id="ie-units-toggle"> Show units';
  head.style.display = 'flex'; head.style.alignItems = 'baseline'; head.style.gap = '.4rem';
  head.appendChild(lab);
  const box = lab.querySelector('input');
  box.checked = !unitsHidden();
  box.addEventListener('change', () => {
    try { localStorage.setItem(HIDE_KEY, box.checked ? '0' : '1'); } catch (_) { /* private mode */ }
    draw();
  });
}
function draw() {
  if (!S) return;
  unitsToggle();
  const hide = unitsHidden();
  S.ctrl?.setMarkers(hide ? S.markers.filter(m => !UNIT_GROUPS.has((S.def.pieces[m.type] || {}).group)) : S.markers);
  if (S.pctrl) S.pctrl.setMarkers(S.markers);
  renderPanel();
  renderSummary();
}

// Where a counter can go next, nearest first.
function destinations(m) {
  const from = m.space, pc = pieceDef(m.type), out = [];
  const add = (group, list) => { const l = list.filter(([id]) => id !== from && allowedAt(m.type, id)); if (l.length) out.push([group, l]); };
  const cells = trackCells(m.type);
  if (cells) { add('Its track', cells.map(id => [id, placeName(id)])); return out; }
  const fp = flashPlaces(m.type);
  if (fp && UK_ONLY.has(m.type)) { add('Its place', fp.map(id => [id, placeName(id)])); return out; }
  if (fp) {
    add('Back to the Flashpoint Track', [[fp[0], placeName(fp[0])]]);
    add('Dominated: to the Events box of', fp.slice(1).map(id => [id, slotIndex()[id]?.panel.name || placeName(id)]));
    return out;
  }
  const sp = spaceOf(from), sea = S.def.seas.find(z => z.id === from);
  if (sp) {
    add('Connected by land', S.def.edges.filter(e => e.a === from || e.b === from).map(e => {
      const o = e.a === from ? e.b : e.a; return [o, `${placeName(o)} (${EDGE_LABEL[e.kind] || e.kind})`];
    }).sort((a, b) => a[1].localeCompare(b[1])));
    if (sp.ports) add('Its naval boxes', sp.ports.map(z => [z, placeName(z)]));
  }
  if (sea) {
    add('Ports on this box', S.def.spaces.filter(s => (s.ports || []).includes(from)).map(s => [s.id, s.name]).sort((a, b) => a[1].localeCompare(b[1])));
    add('Connected naval boxes', S.def.seaEdges.filter(e => e.a === from || e.b === from).map(e => {
      const o = e.a === from ? e.b : e.a; return [o, placeName(o) + (e.note ? ` (${e.note})` : '')];
    }));
  }
  if (pc.power && S.def.panels.some(p => p.power === pc.power)) {
    const pd = S.def.panels.find(p => p.power === pc.power);
    add(`${pd.name} display`, pd.slots.filter(s => !/\.\d+$/.test(s.id) || pc.group === 'track').map(s => [s.id, s.name]));
  }
  if (pc.group === 'mpit') add('Influence Track', S.def.panels.find(p => p.id === 'mpit').slots.filter(s => s.id.startsWith(`mpit.${pc.power}.`)).map(s => [s.id, s.name]));
  add('Naval boxes', S.def.seas.map(z => [z.id, z.name + ' Box']));
  add('Map boxes and tracks', S.def.boxes.map(b => [b.id, b.name]));
  add('Spaces', S.def.spaces.map(s => [s.id, s.name]).sort((a, b) => a[1].localeCompare(b[1])));
  add('Other displays', S.def.panels.filter(p => p.power && p.power !== pc.power).flatMap(p => p.slots.filter(s => !/\.\d+$/.test(s.id)).map(s => [s.id, `${p.name}: ${s.name}`])));
  add('Great War board', S.def.panels.find(p => p.id === 'great_war').slots.map(s => [s.id, s.name]));
  return out;
}
// The neighbouring cell of the marker's track (stability.3 → stability.4).
function trackStep(m, d) {
  const cells = trackCells(m.type); if (!cells) return null;
  if (cells === ALLIANCE_ORDER) return cells[cells.indexOf(m.space) + d] || null;
  const k = /^(.*\.)(\d+)$/.exec(m.space || ''); if (!k) return null;
  const nx = k[1] + (+k[2] + d);
  return cells.includes(nx) ? nx : null;
}

// ── tracks ────────────────────────────────────────────────────────────────
// A track marker lives on its own track and nowhere else: it steps up and down
// it, like the TM house loyalty markers. The ones always in play (stability,
// manpower, industry, keys, VP, power projection, alliance, influence, turn,
// world tension) are never taken off; the ones that come and go (war budget,
// wartime initiative, Italy's and the USA's) go back to the pool and come out
// of it only onto their own track.
const ALLIANCE_ORDER = ['alliance.ta_committed', 'alliance.ta_aligned', 'alliance.neutral', 'alliance.te_aligned', 'alliance.te_committed'];
const TRANSIENT = /_(wb|initiative)$|^(italy|usa)_/;
let _cells = null, _trackCellSet = null;
function numbered(prefix) {
  const ids = [...Object.keys(slotIndex()), ...S.def.boxes.map(b => b.id)]
    .filter(id => id.startsWith(prefix) && /^\d+$/.test(id.slice(prefix.length)));
  return ids.sort((a, b) => +a.slice(prefix.length) - +b.slice(prefix.length));
}
function trackCells(t) {
  const pc = S.def.pieces[t];
  if (!pc || (pc.group !== 'track' && pc.group !== 'mpit')) return null;
  _cells = _cells || {};
  if (_cells[t]) return _cells[t];
  const p = pc.power, k = p ? t.slice(p.length + 1) : t, gw = p === 'italy' || p === 'usa';
  let c;
  if (pc.group === 'mpit') c = numbered(`mpit.${p}.`);
  else if (t === 'turn') c = numbered('turn.');
  else if (t === 'gw_turn') c = numbered('gwturn.');
  else if (t === 'wtt') c = numbered('wtt.');
  else if (k === 'vp' || k === 'pp') c = numbered('vp.');
  else if (k === 'alliance') c = ALLIANCE_ORDER;
  else if (k === 'initiative') c = numbered('initiative.');
  else if (k === 'wb') {   // 14.3: on any track of its player display, or the Great War board's
    const pd = S.def.panels.find(x => x.power === p);
    c = [...(pd ? pd.slots.map(s => s.id).filter(id => /\.\d+$/.test(id)) : []), ...numbered('gw.war_budget.')];
  }
  else if (k === 'cp') c = numbered('gw.war_budget.');
  else if (/manpower$/.test(k)) c = gw ? numbered('gw.manpower.') : numbered(`pd.${p}.manpower.`);
  else if (k === 'stability') c = gw ? numbered('gw.stability.') : numbered(`pd.${p}.stability.`);
  else c = numbered(`pd.${p}.${k}.`);
  return (_cells[t] = c);
}
// 3.3: a flashpoint marker sits in its box of the Flashpoint Track or, once a
// player dominates the flashpoint, in the Events Holding Box of that player's
// display. Only Italy's leaves the game (3.3.3, Italian unification).
// The Indian Stability marker (33.2.2) lives only in the UK's Event Holding
// Box; it leaves the game if India gains independence (✕).
const UK_ONLY = new Set(['uk_india', 'india_card']);
function flashPlaces(t) {
  if (UK_ONLY.has(t)) return slotIndex()['pd.uk.events'] ? ['pd.uk.events'] : null;
  const pc = S.def.pieces[t];
  if (!pc || pc.group !== 'flashpoint') return null;
  return ['fp.' + t.slice(3), ...PLAYERS.map(p => `pd.${p}.events`).filter(id => slotIndex()[id])];
}
const permanent = (t) => (!!trackCells(t) && !TRANSIENT.test(t)) || (!!flashPlaces(t) && t !== 'fp_italy' && !UK_ONLY.has(t));
function isTrackCell(id) {
  if (!_trackCellSet) {
    _trackCellSet = new Set();
    Object.keys(S.def.pieces).forEach(t => (trackCells(t) || []).forEach(c => _trackCellSet.add(c)));
  }
  return _trackCellSet.has(id);
}
// May this counter be put on that place?
// A flashpoint box also takes a power's influence / control marker: the table
// puts the controlling power's Control marker there as a reminder. Nothing
// else goes in a track or flashpoint box (and nothing counts what sits there:
// control, keys and VP are read from the map's spaces only).
const FP_REMINDER_GROUPS = new Set(['influence', 'minor_control']);
const isFpBox = (id) => /^fp\./.test(id);
function allowedAt(t, id) {
  const cells = trackCells(t) || flashPlaces(t);
  if (cells) return cells.includes(id);
  if (isFpBox(id)) return FP_REMINDER_GROUPS.has(pieceDef(t)?.group);
  return !isTrackCell(id);
}

function panelBox() {
  return document.querySelector(`#ie-tabs .pip-tabpanel[data-tab="${_tab}"] .ie-place-panel`);
}
function renderPanel() {
  document.querySelectorAll('#ie-tabs .ie-place-panel').forEach(b => { if (b !== panelBox()) { b.classList.add('hidden'); b.innerHTML = ''; } });
  const box = panelBox();
  if (!box) return;
  const place = S.place;
  if (!place || boardOf(place) !== (_tab === 'aids' ? null : _tab)) {
    box.classList.add('hidden'); box.innerHTML = ''; S.ctrl?.select(null); S.ctrl?.targets([]); S.pctrl?.highlight([]); return;
  }
  if (_tab === 'map') S.ctrl?.select(place);
  const ro = S.ctx.readOnly(), off = handsOff();       // off: no change by hand; the server's actions stay
  const sp = spaceOf(place), sea = S.def.seas.find(z => z.id === place);
  const here = S.markers.filter(m => m.space === place);
  let h = `<div class="tm-panel-head"><strong>${ESC(placeName(place))}</strong>`;
  if (sp) {
    const bits = [TYPE_LABEL[sp.type], sp.home === 'minor' ? (sp.owner ? powerName(sp.owner) : 'non-player, no flag') : powerName(sp.home) + ' home space', MAP_LABEL[sp.map]];
    h += ` <span class="text-muted text-xs">${bits.filter(Boolean).map(ESC).join(' · ')}</span>`;
  } else if (sea) h += ` <span class="text-muted text-xs">${sea.european ? 'European waters: 1 NMP for any distance' : 'non-European waters: 1 NMP to enter'}</span>`;
  h += `<button class="btn-ghost btn-sm" data-act="close" style="margin-left:auto">✕</button></div>`;
  if (sp) {
    const info = [];
    if (sp.nat?.length) info.push(`flags: ${sp.nat.join(', ')}`);
    if (sp.unif) info.push(`${sp.unif === 'germany' ? 'German' : 'Italian'} unification space`);
    if (sp.fp?.length) info.push(`flashpoint: ${sp.fp.map(f => FP_LABEL[f] || f).join(', ')}`);
    if (sp.ports?.length) info.push(`⚓ ${sp.ports.map(z => placeName(z).replace(/ Box$/, '')).join(', ')}${sp.suezPort ? ' (Indian Ocean once the Suez Canal is built)' : ''}`);
    const stack = sp.map === 'main' ? (sp.home === 'ottoman' ? 2 : 3) : 2;
    info.push(sp.type === 'navalbase' ? 'naval units and EFs only' : `stacking ${stack} armies`);
    if (sp.egyptian) info.push('Egypt, Sinai and the Great Sand Sea are held together (3.4.4)');
    if (sp.tripolitania) info.push('Tripoli and Benghazi are held together (3.4.4)');
    if (sp.outOfPlay) info.push('out of play except in the American Civil War and the US in the Great War (3.4.5)');
    h += `<div class="tm-row text-xs text-muted">${info.map(ESC).join(' · ')}</div>`;
    const c = controlInfo(place);
    h += `<div class="tm-row"><span class="tm-lbl">Controlled by</span>${c.marker ? ctrImg(c.marker, 28) : ''} <strong>${ESC(c.who ? powerName(c.who) : 'nobody')}</strong>
      <span class="text-muted text-xs">${ESC(c.how)}${c.influence ? ` · ${powerName(c.influence)} influence` : ''}${c.occupied ? ` · occupied by ${powerName(c.occupied)}` : ''}</span>`;
    if (!off) {
      const natural = sp.home !== 'minor' ? sp.home : (sp.owner || '');
      const choices = [...new Set([natural, ...PLAYERS, 'italy', 'japan', 'usa', ...S.def.pieces ? Object.keys(S.def.pieces).filter(t => /^m_.*_control$/.test(t)).map(t => S.def.pieces[t].power) : []])];
      const isImp = !!(c.marker && pieceDef(c.marker.type).group === 'imp');
      // 4.7.1: only where one people can rise (one flag; the Egyptian spaces); a space with
      // several flags takes the new minor's control marker, above
      const impOpt = sp.home !== 'minor' && (sp.egyptian || sp.nat?.length === 1)
        ? `<option value="${IMP}" ${isImp ? 'selected' : ''} title="4.7.1: an independent minor power marker">Independent minor power (${ESC(sp.egyptian ? 'Egypt' : powerName(sp.nat[0]))})</option>` : '';
      h += `<select id="ie-ctl" title="Change who controls ${ESC(sp.name)}" style="margin-left:auto">
        ${choices.map(p => `<option value="${p}" ${!isImp && c.who === (p || null) ? 'selected' : ''}>${ESC(p ? powerName(p) : 'uncontrolled')}${p === natural ? ' (as printed)' : ''}</option>`).join('')}${impOpt}</select>`;
    }
    h += `</div>`;
  }
  // the acting power's actions here (moves, builds, influence) in one group, from the server (ie-place.js)
  if (!ro && !S.moving && (S.game.game_variables || {}).ie_seq) h += warSlot(place) + placeActionsSlot(place);
  // a land battle action from here (15.2.6, 18.0)
  // (in a war's maneuver the war's own actions attack, above: a second "Attack" here was refused)
  const atWar = !!(((S.game.game_variables || {}).ie_seq || {}).war || {}).stage;
  if (sp && !ro && !atWar && !(S.game.game_variables || {}).ie_battle) {
    const me = S.ctx.faction();
    const mine = here.some(m => ['army', 'ec', 'ef'].includes(pieceDef(m.type).group) && pieceDef(m.type).power === me);
    if (mine) {
      const land = (id) => S.markers.some(x => x.space === id && ['army', 'ec', 'ef'].includes(pieceDef(x.type).group)
        && pieceDef(x.type).power !== me) || S.markers.some(x => x.space === id && x.type === 'fort');
      const targets = S.def.edges.filter(e => e.a === place || e.b === place).map(e => [e.a === place ? e.b : e.a, e.kind])
        .filter(([o]) => land(o)).sort((x, y) => placeName(x[0]).localeCompare(placeName(y[0])));
      if (here.some(m => pieceDef(m.type).power === 'rebels' || pieceDef(m.type).alwaysRebel)) targets.unshift([place, 'rebels here']);
      if (targets.length) h += `<div class="tm-row"><span class="tm-lbl">⚔ Land battle</span>
        <select id="ie-battle-dfn">${targets.map(([o, k]) => `<option value="${ESC(o)}">${ESC(o === place ? 'the rebels here' : placeName(o))} (${ESC(EDGE_LABEL[k] || k)})</option>`).join('')}</select>
        <button class="btn-secondary btn-sm" data-act="battle" title="Land battle action (15.2.6): CASTLE works out both sides' strength from the map, the defender and you declare support, elite and other modifiers, and CASTLE rolls the dice (18.0)">Attack</button></div>`;
    }
  }
  // a naval battle where my ships are (19.0): in a naval box or a port
  const gvb = S.game.game_variables || {};
  if (!ro && !atWar && !ieClosed(S.game) && !gvb.ie_battle && !gvb.ie_naval && (sea || sp?.ports?.length)) {
    const me = S.ctx.faction();
    if (here.some(m => pieceDef(m.type).group === 'naval' && pieceDef(m.type).power === me)) {
      const from = sea ? [...S.def.seaEdges.filter(e => e.a === place || e.b === place).map(e => e.a === place ? e.b : e.a),
        ...S.def.spaces.filter(x => (x.ports || []).includes(place)).map(x => x.id)] : (sp.ports || []);
      h += `<div class="tm-row"><span class="tm-lbl">⚓ Naval battle</span>
        <select id="ie-nb-vs" title="Against whom (the enemy players)"><option value="">against whoever has ships here</option>${PLAYERS.filter(p => p !== me).map(p => `<option value="${p}">against ${ESC(powerName(p))}</option>`).join('')}</select>
        <select id="ie-nb-from" title="Where your ships came from (19.7: they retreat there; 19.2: the enemy cannot avoid there)">${from.map(z => `<option value="${ESC(z)}">from ${ESC(placeName(z))}</option>`).join('')}</select>
        <button class="btn-secondary btn-sm" data-act="naval" title="A naval battle (19.0): the enemy may intercept from its ports and try to avoid battle; mines in a key port; CASTLE works out both sides and rolls">Fight</button></div>`;
    }
  }
  // the counters here
  if (here.length) {
    h += '<div class="ie-pieces">';
    here.forEach((m, i) => {
      const pc = pieceDef(m.type);
      const moving = S.moving === m;
      h += `<div class="tm-row ${moving ? 'picked' : ''}">${ctrImg(m)} <span>${ESC(pieceName(m))}</span>`;
      if (!off) {
        h += '<span class="tm-acts" style="margin-left:auto">';
        const cells = trackCells(m.type);
        if (trackStep(m, -1)) h += `<button class="btn-ghost btn-sm" data-act="step" data-i="${i}" data-d="-1" title="One box down">◀</button>`;
        if (trackStep(m, 1)) h += `<button class="btn-ghost btn-sm" data-act="step" data-i="${i}" data-d="1" title="One box up">▶</button>`;
        if (pc.faces.length > 1) h += `<button class="btn-ghost btn-sm" data-act="flip" data-i="${i}" title="Turn it over">${pc.faces.length > 2 ? 'Next side' : 'Flip'}</button>`;
        // a track marker only steps, unless it may sit on several tracks (war budget)
        if ((!cells && !UK_ONLY.has(m.type)) || /_wb$/.test(m.type))
          h += `<button class="btn-secondary btn-sm" data-act="move" data-i="${i}">${moving ? 'Moving…' : 'Move'}</button>`;
        if (!permanent(m.type)) h += `<button class="btn-ghost btn-sm" data-act="remove" data-i="${i}" title="Back to the counter pool">✕</button>`;
        h += '</span>';
      }
      h += '</div>';
    });
    h += '</div>';
  } else h += '<div class="tm-row text-muted text-xs">No counters here.</div>';
  if (!off && S.moving) {
    h += `<div class="tm-move-bar"><div class="tm-move-what">⤳ Moving ${ESC(pieceName(S.moving))}</div>
      <div class="tm-move-to"><label for="ie-dest">to</label><select id="ie-dest"><option value="">choose a destination…</option>
      ${destinations(S.moving).map(([g, l]) => `<optgroup label="${ESC(g)}">${l.map(([v, n]) => `<option value="${ESC(v)}">${ESC(n)}</option>`).join('')}</optgroup>`).join('')}
      </select> <button class="btn-primary btn-sm" data-act="go">Move</button>
      <span class="text-muted text-xs">or click it on a board</span> <a href="#" data-act="cancel" class="text-xs">cancel</a></div></div>`;
  }
  if (!off && !S.moving) {
    const owners = [...new Set(Object.values(S.def.pieces).map(p => p.power || ''))];
    const pw = S._addPower ?? (sp ? (controlInfo(place).who || '') : (slotIndex()[place]?.panel.power || ''));
    const opts = Object.entries(S.def.pieces).filter(([t, p]) => (p.power || '') === pw && poolLeft(t) > 0 && allowedAt(t, place))
      .sort((a, b) => a[1].name.localeCompare(b[1].name));
    h += `<details class="tm-add" ${S._addOpen ? 'open' : ''}><summary>Add a counter from the pool…</summary><div class="tm-row">
      <select id="ie-add-power">${owners.sort((a, b) => powerName(a).localeCompare(powerName(b))).map(p => `<option value="${p}" ${p === pw ? 'selected' : ''}>${ESC(p ? powerName(p) : 'markers (anyone)')}</option>`).join('')}</select>
      <select id="ie-add-piece">${opts.map(([t, p]) => `<option value="${t}">${ESC(p.name)}${(p.count || 1) > 1 ? ` (${poolLeft(t)} left)` : ''}</option>`).join('')}</select>
      <button class="btn-secondary btn-sm" data-act="add" ${opts.length ? '' : 'disabled'}>Add</button></div></details>`;
  }
  box.innerHTML = h;
  box.classList.remove('hidden');
  wirePanel(box, place, here);
  // destinations on the board in view
  if (S.moving) {
    const ids = destinations(S.moving).slice(0, 2).flatMap(([, l]) => l.map(([v]) => v));
    if (_tab === 'map') S.ctrl?.targets(ids); else S.pctrl?.highlight(ids);
  } else { S.ctrl?.targets([]); S.pctrl?.highlight([]); }
  // IE-2a, IE-2b, IE-4: what the acting power may do here, one request (ie-place.js)
  fillPlaceActions(box.querySelector('.ie-acts'), place, { api: S.ctx.api, game: S.game, faction: S.ctx.faction(), readOnly: ro,
    reload: () => S.ctx.reload(), targets: (ids) => { if (_tab === 'map') S.ctrl?.targets(ids); }, confirm: S.ctx.confirmIrreversible,
    // the free battle buttons, disabled with the server's reason (12.16, 15.2.6)
    freeBattle: (why) => [['battle', why.land], ['naval', why.naval]].forEach(([act, w]) => {
      const b = box.querySelector(`[data-act="${act}"]`);
      if (!b || !w) return;
      b.disabled = true;
      b.title = w;
      b.closest('.tm-row').insertAdjacentHTML('beforeend', `<span class="text-xs text-muted" style="flex-basis:100%">${ESC(w)}</span>`);
    }) });
  // IE-5b: the war's maneuver from here, from the server (ie-war-moves.js)
  fillWar(box.querySelector('.ie-war-here'), place, { api: S.ctx.api, game: S.game, faction: S.ctx.faction(), readOnly: ro,
    reload: () => S.ctx.reload(), targets: (ids) => { if (_tab === 'map') S.ctrl?.targets(ids); }, confirm: S.ctx.confirmIrreversible });
}
function wirePanel(box, place, here) {
  box.querySelectorAll('[data-act]').forEach(b => b.addEventListener('click', (ev) => {
    ev.preventDefault();
    const act = b.dataset.act, m = here[+b.dataset.i];
    if (act === 'close') { S.place = null; S.moving = null; renderPanel(); return; }
    if (act === 'cancel') { S.moving = null; renderPanel(); return; }
    if (act === 'move') { S.moving = S.moving === m ? null : m; renderPanel(); return; }
    if (act === 'go') { const to = box.querySelector('#ie-dest')?.value; if (to) moveTo(to); return; }
    if (act === 'naval') {
      const vs = box.querySelector('#ie-nb-vs')?.value;
      S.ctx.api.ieNavalBattle(S.game.id, { space: place, against: vs ? [vs] : [], came_from: box.querySelector('#ie-nb-from')?.value || null },
        S.ctx.faction()).then(() => S.ctx.reload()).catch(e => alert(e.message));
      return;
    }
    if (act === 'battle') {
      const dfn = box.querySelector('#ie-battle-dfn')?.value; if (!dfn) return;
      S.ctx.api.ieLandBattle(S.game.id, place, dfn, S.ctx.faction()).then(() => S.ctx.reload())
        .catch(e => alert(e.message));
      return;
    }
    if (act === 'flip') {
      const n = pieceDef(m.type).faces.length, f = ((m.face || 0) + 1) % n;
      if (f) m.face = f; else delete m.face;
      persist(`🔄 ${placeName(place)}: ${pieceName(m)}`);
      return;
    }
    if (act === 'step') {
      const to = trackStep(m, +b.dataset.d); if (!to) return;
      m.space = to; S.place = to;
      persist(`⤳ ${pieceDef(m.type).name}: ${placeName(place)} → ${placeName(to).replace(/^.*: /, '')}`);
      return;
    }
    if (act === 'remove') {
      if (permanent(m.type)) return;
      S.markers = S.markers.filter(x => x !== m); S.moving = null;
      persist(`✕ ${placeName(place)}: ${pieceName(m)} back to the pool`);
      return;
    }
    if (act === 'add') {
      const t = box.querySelector('#ie-add-piece')?.value; if (!t || !allowedAt(t, place)) return;
      const nm = { kind: 'piece', type: t, space: place };
      // in a flashpoint box it is there to show control: put it control side up
      if (isFpBox(place) && pieceDef(t).group === 'influence' && pieceDef(t).faces.length > 1) nm.face = 1;
      // a generic minor squadron belongs to the minor whose port it is built in (3.3.1 counts it for its ally)
      if (t === 'm_generic_sq') { const who = controlInfo(place)?.who; if (who && !IE_CAPITAL[who]) nm.minor = who; }
      S.markers.push(nm); S._addOpen = true;
      persist(`＋ ${pieceName(nm)} → ${placeName(place)}`);
    }
  }));
  box.querySelector('#ie-ctl')?.addEventListener('change', (e) => setControl(place, e.target.value || null));
  box.querySelector('#ie-add-power')?.addEventListener('change', (e) => { S._addPower = e.target.value; S._addOpen = true; renderPanel(); });
  box.querySelector('details.tm-add')?.addEventListener('toggle', (e) => { S._addOpen = e.target.open; });
}
function moveTo(to) {
  const m = S.moving; if (!m) return;
  const from = m.space;
  if (to === from) return;
  const sp = spaceOf(to), pc = pieceDef(m.type);
  if (sp?.type === 'navalbase' && pc.group === 'army') { S.ctx.notify('Armies can never enter naval bases (3.2.8).'); return; }
  if (S.def.seas.some(z => z.id === to) && FLATS.has(pc.group)) { S.ctx.notify('That marker stays on land.'); return; }
  if (!allowedAt(m.type, to)) {
    S.ctx.notify(trackCells(m.type) ? `The ${pc.name} marker stays on its own track.`
      : UK_ONLY.has(m.type) ? 'The Indian Stability marker stays in the UK\'s Event Holding Box (33.2.2).'
      : flashPlaces(m.type) ? 'A flashpoint marker goes only to its box on the Flashpoint Track or to a player\'s Events box (3.3).'
      : 'Only that box\'s own marker goes there.'); return;
  }
  m.space = to; S.moving = null; S.place = to;
  persist(`⤳ ${pieceName(m)}: ${placeName(from)} → ${placeName(to)}`);
}
const FLATS = new Set(['influence', 'minor_control', 'imp', 'pacification', 'woi', 'fort', 'occupied']);

function onPlaceClick(id) {
  if (S.moving && !handsOff()) { moveTo(id); return; }
  if (warClick(id)) return;                     // IE-5b: a destination of the war's move (ie-war-moves.js)
  if (moveClick(id)) return;                    // IE-4: a destination of the units picked (ie-move.js)
  S.place = S.place === id ? null : id;
  S._addPower = undefined;
  renderPanel();
}

// ── tabs ──────────────────────────────────────────────────────────────────
function buildTabs() {
  const host = document.getElementById('ie-tabs');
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
  const host = document.getElementById('ie-tabs'); if (!host) return;
  _tab = name;
  host.querySelectorAll('.pip-tabpanel').forEach(p => { p.style.display = p.dataset.tab === name ? '' : 'none'; });
  host.querySelectorAll('.pip-tab').forEach(b => b.classList.toggle('active', b.dataset.tab === name));
  if (S) renderTab();
  host.querySelectorAll('.pip-tabpanel').forEach(p => { if (p.dataset.tab === name) window.IeBoard?.retryBroken?.(p); });
}
function renderTab() {
  S.pctrl = null;
  if (_tab === 'displays') {
    const pick = document.getElementById('ie-displays-pick');
    if (!_display) _display = PLAYERS.includes(S.ctx.faction()) ? S.ctx.faction() : 'germany';
    pick.innerHTML = PLAYERS.map(p => `<button class="tm-aid-btn ${p === _display ? 'active' : ''}" data-p="${p}">${ESC(powerName(p))}</button>`).join('');
    pick.querySelectorAll('[data-p]').forEach(b => b.addEventListener('click', () => { _display = b.dataset.p; renderTab(); }));
    boardPanel('ie-displays-canvas', S.def.panels.find(p => p.id === `display.${_display}`));
  } else if (_tab === 'mpit') boardPanel('ie-mpit-canvas', S.def.panels.find(p => p.id === 'mpit'));
  else if (_tab === 'gw') boardPanel('ie-gw-canvas', S.def.panels.find(p => p.id === 'great_war'));
  else if (_tab === 'vp') renderIeVp(document.getElementById('ie-vp-body'), S.game, S.ctx);
  else if (_tab === 'aids') {
    const pick = document.getElementById('ie-aids-pick'), cv = document.getElementById('ie-aids-canvas');
    const aids = S.def.aids || [];
    if (!_aid) _aid = aids[0]?.id;
    pick.innerHTML = aids.map(a => `<button class="tm-aid-btn ${a.id === _aid ? 'active' : ''}" data-aid="${a.id}">${ESC(a.name)}</button>`).join('');
    pick.querySelectorAll('[data-aid]').forEach(b => b.addEventListener('click', () => { _aid = b.dataset.aid; cv.dataset.aid = ''; renderTab(); }));
    if (cv.dataset.aid !== _aid) {
      cv.dataset.aid = _aid;
      const a = aids.find(x => x.id === _aid) || aids[0];
      window.IeBoard.renderPanel(cv, { image: a.image, viewBox: `0 0 ${a.image.w} ${a.image.h}`, slots: [] }, S.def, {});
    }
  }
  renderPanel();
}
function boardPanel(canvasId, panel) {
  const cv = document.getElementById(canvasId);
  if (!cv || !panel) return;
  if (cv.dataset.panel !== panel.id || !cv._ie) {
    cv.dataset.panel = panel.id;
    cv._ie = window.IeBoard.renderPanel(cv, panel, S.def, { markers: S.markers, onSlotClick: onPlaceClick,
      onPieceClick: (m) => { if (S.moving && !handsOff()) moveTo(m.space); else { S.place = m.space; S.moving = handsOff() ? null : m; renderPanel(); } } });
  }
  S.pctrl = cv._ie;
  S.pctrl.setMarkers(S.markers);
}

// ── entry point ───────────────────────────────────────────────────────────
// ctx: { api, faction(), readOnly(), canEnable(), log(text), notify(text), reload() }
// the places a play of the replay changed, lit on the map (game-film.js)
export const ieSpot = (ids) => { if (S && S.ctrl) S.ctrl.targets(ids || []); };
// What the plays of the others need to be drawn on the map (play-anim.js)
export function ieAnimKit() {
  const host = S && S.ctrl && document.getElementById('ie-board-canvas');
  return host && host.offsetParent ? { host, root: () => S && S.ctrl.root, place: (id) => S.ctrl.place(id), idOf: (x) => (S && S.ctrl.place(x) ? x : null), center: (x, y) => S.ctrl.centerOn(x, y),
    art: (u) => (u.type ? [S.ctrl.artOf({ type: u.type, face: 0 })] : []), action: () => null } : null;
}
export const iePlaceNames = () => (S ? [...S.def.boxes, ...S.def.seas, ...S.def.spaces].map(p => ({ id: p.id, name: p.name })) : []);
export function ieSpotLow(ids) {      // most of them in the lower half of what is in sight
  const [, y, , h] = (S?.ctrl?.root.getAttribute('viewBox') || '0 0 1 1').split(/\s+/).map(Number), ps = ids.map(i => S?.ctrl?.place(i)).filter(Boolean);
  return ps.length > 0 && ps.filter(p => p.y > y + h / 2).length > ps.length / 2;
}
export const iePlaces = () => (S ? [...S.def.spaces, ...S.def.seas, ...S.def.boxes].map(p => p.id) : []);
export async function renderIeMap(game, ctx) {
  const host = document.getElementById('ie-tabs');
  if (!host) return;
  if (!game || game.game_type_code !== 'ie' || typeof window.IeBoard === 'undefined') {
    host.hidden = true; S = null; return;
  }
  buildTabs();
  const bar = host.querySelector('.pip-tabbar');
  const gv = game.game_variables || {};
  if (!gv.ie_board) {
    // off until the table switches it on; only the Map tab, with the switch
    host.hidden = !ctx.canEnable();
    bar.hidden = true;
    showTab('map');
    if (!host.hidden) {
      document.getElementById('ie-board-body').hidden = true;
      const off = document.getElementById('ie-board-off');
      off.hidden = false;
      off.querySelector('button').onclick = async () => {
        // A table that has been playing without the map would get the 1850
        // starting positions, not its own: make that a deliberate choice.
        if (!window.confirm('Switching the map on places every counter at its 1850 Campaign starting position. '
            + 'If this game is already under way, the map will NOT match your table and you will have to move the '
            + 'counters by hand.\n\nSwitch the map on?')) return;
        const def = await loadDef();
        await ctx.api.updateVariables(game.id, { game_variables: { ie_board: true, ie_markers: def.initialMarkers },
          base: { ie_board: null, ie_markers: null } }, ctx.faction());
        ctx.log('🗺 Map switched on, with the 1850 Campaign set-up');
        ctx.reload();
      };
    }
    S = null;
    return;
  }
  host.hidden = false; bar.hidden = false;
  const vpTab = bar.querySelector('.pip-tab[data-tab="vp"]');
  if (vpTab) vpTab.hidden = !ieVpOn(game);
  if (_tab === 'vp' && !ieVpOn(game)) _tab = 'map';
  document.getElementById('ie-board-off').hidden = true;
  document.getElementById('ie-board-body').hidden = false;
  const def = await loadDef();
  const server = gv.ie_markers || def.initialMarkers;
  if (!S || S.game.id !== game.id) {
    S = { def, game, ctx, markers: J(server), base: J(gv.ie_markers || null), dirty: false, saving: 0, place: null, moving: null };
    _slotIndex = null; _cells = null; _trackCellSet = null;
    document.getElementById('ie-board-canvas').dataset.full = 'table';        // ⤢: the whole table (table-full.js)
    S.ctrl = window.IeBoard.render(document.getElementById('ie-board-canvas'), def, { markers: [], onPlaceClick });
    document.querySelectorAll('#ie-displays-canvas, #ie-mpit-canvas, #ie-gw-canvas').forEach(c => { c._ie = null; c.dataset.panel = ''; });
  } else {
    S.game = game; S.ctx = ctx;
    if (!S.dirty && !S.saving && !same(server, S.markers)) {
      S.markers = J(server); S.base = J(gv.ie_markers || null); S.moving = null;
    }
  }
  showTab(_tab);
  draw();
  syncDerived();
  renderBattle();
  renderNaval();
  renderPassage({ api: S.ctx.api, game: S.game, faction: S.ctx.faction(), readOnly: S.ctx.readOnly(), reload: () => S.ctx.reload() });
}

// ── the land battle being resolved (18.0; backend castle/games/ie/battle.py) ──
let _battleKey = null, _battleView = null;
async function renderBattle() {
  const body = document.getElementById('ie-board-body'); if (!body || !S) return;
  let box = document.getElementById('ie-battle');
  if (!box) { box = document.createElement('div'); box.id = 'ie-battle'; box.className = 'pip-city-panel tm-place-panel'; body.prepend(box); }
  const gv = S.game.game_variables || {};
  const st = gv.ie_battle;
  if (!st) { box.hidden = true; box.innerHTML = ''; _battleKey = null; return; }
  const key = canon(st) + canon(gv.ie_markers || []);
  if (key !== _battleKey) {
    _battleKey = key;
    try { _battleView = (await S.ctx.api.ieLandBattleView(S.game.id)).battle; } catch (e) { _battleView = null; }
  }
  const v = _battleView; if (!v) { box.hidden = true; return; }
  box.hidden = false;
  const me = S.ctx.faction(), ro = S.ctx.readOnly();
  const side = v.step;
  const answering = side === 'att' ? v.attacker : v.def_player;
  const mineToAnswer = !ro && (me === answering || (side === 'def' && (v.def_choices || []).includes(me)));
  // after the dice the map has changed (losses): show the modifiers the dice were rolled with
  const M = (!['att', 'def', 'cards'].includes(side) && (gv.ie_last_battle || {}).modifiers) || v.modifiers;
  const mods = (sd) => (M[sd] || []).map(([l, n]) => `${ESC(l)} ${n > 0 ? '+' : ''}${n}`).join(' · ') || '—';
  const units = (l) => l.map(u => ESC(pieceDef(u.type).name) + (u.face ? ' (reduced)' : '')).join(', ') || '—';
  let h = `<div class="tm-panel-head"><strong>⚔ Land battle: ${ESC(placeName(v.att))} → ${ESC(placeName(v.dfn))}</strong>
    <span class="text-muted text-xs">attacker ${ESC(powerName(v.attacker))} · defender ${ESC(powerName(v.main_defender))}${v.def_player && v.def_player !== v.main_defender ? ` (for it: ${ESC(powerName(v.def_player))})` : ''}</span></div>
    <div class="tm-row text-xs"><span class="tm-lbl">Attack</span>${units(v.att_force)}<span class="text-muted" style="margin-left:auto">${mods('att')}</span></div>
    <div class="tm-row text-xs"><span class="tm-lbl">Defence</span>${units(v.def_force)}${v.fort ? ` + fort ${v.fort}` : ''}<span class="text-muted" style="margin-left:auto">${mods('def')}</span></div>`;
  const da = (v.decl || {}).att;
  if (da) h += `<div class="tm-row text-xs"><span class="tm-lbl">Attacker</span>support ${da.support_fp}${da.elite ? ', elite +1' : ''}${da.extra ? `, other ${da.extra > 0 ? '+' : ''}${da.extra}` : ''}${da.notes ? ` (${ESC(da.notes)})` : ''}</div>`;
  h += `<div class="tm-row text-xs"><label><input type="checkbox" id="ie-mg" ${gv.ie_machine_guns ? 'checked' : ''} ${handsOff() ? 'disabled' : ''}> Machine Guns in effect</label>
    <label style="margin-left:1rem"><input type="checkbox" id="ie-hr" ${gv.ie_hydraulic_recoil ? 'checked' : ''} ${handsOff() ? 'disabled' : ''}> Hydraulic Recoil in effect</label></div>`;
  if (side === 'cards') { box.innerHTML = h + CARDS_ASKED; return; }
  if (!['att', 'def'].includes(side)) { renderBattleAfter(box, v, gv, h, ro, me); return; }
  if (mineToAnswer) {
    const opts = v.support[side] || [];
    h += `<div class="text-sm" style="margin-top:.3rem"><strong>${side === 'att' ? 'Your attack' : 'Your defence'}</strong>: support from at most two spaces (18.3)</div>`;
    if (side === 'def' && (v.def_choices || []).length > 1)
      h += `<div class="tm-row text-xs"><span class="tm-lbl">Main defender</span><select id="ie-b-main">${v.def_choices.map(p => `<option value="${p}" ${p === v.main_defender ? 'selected' : ''}>${ESC(powerName(p))}</option>`).join('')}</select></div>`;
    if (side === 'att') {
      const armies = v.att_force.filter(u => pieceDef(u.type).group === 'army');
      if (armies.length > 1) h += `<div class="tm-row text-xs"><span class="tm-lbl">Not attacking</span>${armies.map(u => `<label><input type="checkbox" data-hold="${ESC(u.type)}"> ${ESC(pieceDef(u.type).name)}</label>`).join(' ')}<span class="text-muted">(deployed from reserve this impulse, 15.2.3)</span></div>`;
    }
    h += opts.map(o => `<div class="tm-row text-xs"><span class="tm-lbl">${ESC(placeName(o.space))}</span>
      ${o.armies.map(a => `<label title="${a.fp} FP${(o.not_friendly || []).includes(a.type) ? ' · not a friendly army in this war: only friendly armies support (18.3)' : ''}"><input type="checkbox" data-sup="${ESC(o.space)}" value="${ESC(a.type)}"> ${ESC(pieceDef(a.type).name)}${a.fp === 1 ? ' (reduced)' : ''}${(o.not_friendly || []).includes(a.type) ? ' <span class="text-xs" style="color:#b00020">⚠ not friendly</span>' : ''}${a.power !== (side === 'att' ? v.attacker : v.main_defender) ? ` <span class="text-muted">(half: not ${ESC(powerName(side === 'att' ? v.attacker : v.main_defender))})</span>` : ''}</label>`).join(' ')}
      <span class="text-muted">${o.both ? 'all may support' : 'one army at most'}${o.why_half.length ? ' · half: ' + ESC(o.why_half.join(', ')) : ''}</span></div>`).join('')
      || '<div class="tm-row text-xs text-muted">No army can support this side.</div>';
    const el = v.elites[side] || [];
    h += `<div class="tm-row text-xs"><span class="tm-lbl">Elite (+1)</span><select id="ie-b-elite"><option value="">none</option>${[...new Set(el.map(e => e.type))].map(t => `<option value="${ESC(t)}">${ESC(pieceDef(t).name)}</option>`).join('')}</select>
      ${handsOff() ? '' : `<span class="tm-lbl" style="margin-left:1rem">Other modifiers</span><input id="ie-b-extra" type="number" value="0" min="-6" max="6" style="width:3.2rem" title="Combat cards, Jihad, broken LoC, amphibious landing, exhausted manpower: what the map cannot know">
      <input id="ie-b-notes" placeholder="which (e.g. New Rifles)" style="width:12rem">`}</div>
      <div class="tm-row"><button class="btn-primary btn-sm" data-b="declare">${side === 'att' ? 'Declare' : 'Declare and roll'}</button>
      ${side === 'att' ? '<button class="btn-ghost btn-sm" data-b="cancel">Call it off</button>' : ''}<span class="error-msg" id="ie-b-err"></span></div>`;
  } else {
    h += `<div class="tm-row text-xs text-muted">Waiting for ${ESC(powerName(answering) || 'the defender')} to declare ${side === 'att' ? 'the attack' : 'the defence'}.</div>`;
  }
  box.innerHTML = h;
  const err = (e) => { const x = box.querySelector('#ie-b-err'); if (x) x.textContent = e.message; else alert(e.message); };
  const tech = () => S.ctx.api.ieCombatTech(S.game.id, { machine_guns: box.querySelector('#ie-mg').checked,
    hydraulic_recoil: box.querySelector('#ie-hr').checked }).then(() => S.ctx.reload()).catch(err);
  box.querySelector('#ie-mg')?.addEventListener('change', tech);
  box.querySelector('#ie-hr')?.addEventListener('change', tech);
  box.querySelector('[data-b="cancel"]')?.addEventListener('click', () =>
    S.ctx.api.ieLandBattleCancel(S.game.id, S.ctx.faction()).then(() => S.ctx.reload()).catch(err));
  box.querySelector('[data-b="declare"]')?.addEventListener('click', (ev) => {
    const support = {};
    box.querySelectorAll('[data-sup]:checked').forEach(c => { (support[c.dataset.sup] = support[c.dataset.sup] || []).push(c.value); });
    const decl = { support, elite: box.querySelector('#ie-b-elite')?.value || null,
      extra: parseInt(box.querySelector('#ie-b-extra')?.value || '0', 10) || 0, notes: box.querySelector('#ie-b-notes')?.value || '',
      hold: [...box.querySelectorAll('[data-hold]:checked')].map(c => c.dataset.hold), main: box.querySelector('#ie-b-main')?.value || null };
    const btn = ev.currentTarget;      // null after an await
    btn.disabled = true;
    S.ctx.api.ieLandBattleDeclare(S.game.id, decl, S.ctx.faction()).then(() => S.ctx.reload())
      .catch(e => { btn.disabled = false; err(e); });
  });
}
let _def = null;
async function loadDef() {
  if (!_def) {
    const r = await fetch('/castle/static/data/ie-board.json?v=6');   // versioned: the browser may keep it
    if (!r.ok) throw new Error('IE board ' + r.status);
    _def = await r.json();
  }
  return _def;
}
// The auto-refresh waits while a move is half-made or a save is out.
export function ieBusy() {
  return !!(S && (S.moving || S.saving || S.dirty));
}
export const _ie = { click: (id) => onPlaceClick(id), get state() { return S; }, controlInfo: (id) => controlInfo(id), showTab,
  keyCounts: (p) => keyCounts(p), powerProjection: (p) => powerProjection(p) };   // compared with the server's (castle/ie_tracks.py)

// After the dice (18.4 to 18.7; backend deck_engine.ie_land_battle_answer): the
// victor's extra loss with Hydraulic Recoil, each side's losses, the defender's
// retreat, the attacker's advance.
function renderBattleAfter(box, v, gv, h, ro, me) {
  const r = (gv.ie_last_battle || {}).result || v.result || {};
  const lb = gv.ie_last_battle || {};
  h += `<div class="tm-row text-xs"><span class="tm-lbl">Result</span>${ESC(powerName(v.attacker))} ${lb.att_roll ?? '?'} + ${Math.max(0, lb.bdrm || 0)} against ${lb.def_roll ?? '?'} + ${Math.max(0, -(lb.bdrm || 0))}: differential ${lb.diff > 0 ? '+' : ''}${lb.diff ?? '?'}, <strong>${r.victor === 'att' ? 'the attacker' : 'the defender'} wins${r.decisive ? ' decisively' : ''}</strong> · losses ${v.losses?.att ?? r.att} / ${v.losses?.def ?? r.def}</div>`;
  const name = (t) => ESC(pieceDef(t).name);
  const step = v.step, mine = !ro && me === v.answering, c = v.choices || {};
  const wait = (what) => `<div class="tm-row text-xs text-muted">Waiting for ${ESC(powerName(v.answering))} to ${what}.</div>`;
  if (step === 'recoil') {
    h += mine ? `<div class="tm-row text-xs">Hydraulic Recoil (18.4): inflict +1 loss on both sides?
        <button class="btn-secondary btn-sm" data-b="recoil" data-add="1">Yes, +1 each</button> <button class="btn-ghost btn-sm" data-b="recoil" data-add="0">No</button></div>`
      : wait('decide on the extra loss (Hydraulic Recoil)');
  } else if (step === 'loss_att' || step === 'loss_def') {
    if (mine) {
      const steps = (u) => u.group === 'army' ? (u.face ? 1 : 2) : u.group === 'ef' ? 1 : 0;
      h += `<div class="text-sm" style="margin-top:.3rem"><strong>Your losses: ${c.n} step${c.n === 1 ? '' : 's'}</strong> <span class="text-muted text-xs">(18.6: the first on the main force; a full army has 2 steps, a reduced one 1, an EF 1; an eliminated army takes an EC with it; with armies, EFs take no losses but one goes with each army step; non-player armies are eliminated last)</span></div>`;
      h += (c.units || []).filter(u => steps(u) > 0).map(u => `<div class="tm-row text-xs"><span class="tm-lbl">${u.main ? 'Main force' : 'Support'}</span>
        ${name(u.type)}${u.face ? ' (reduced)' : ''} <span class="text-muted">${ESC(placeName(u.space))}</span>
        <span style="margin-left:auto">steps <input type="number" data-loss="${ESC(u.key)}" min="0" max="${steps(u)}" value="${(c.suggest || {})[u.key] || 0}" style="width:3rem">
        ${u.main ? `<label title="Takes the first loss"><input type="radio" name="ie-first" value="${ESC(u.key)}" ${c.first === u.key ? 'checked' : ''}> first</label>` : ''}</span></div>`).join('');
      h += `<div class="tm-row"><button class="btn-primary btn-sm" data-b="losses">Take these losses</button><span class="error-msg" id="ie-b-err"></span></div>`;
    } else h += wait('take the losses');
  } else if (step === 'retreat') {
    if (mine) {
      h += `<div class="text-sm" style="margin-top:.3rem"><strong>Retreat</strong> <span class="text-muted text-xs">(18.7: one space, friendly controlled or occupied; units may go to different spaces; the fort here is lost)</span></div>`;
      h += (c.units || []).map(u => `<div class="tm-row text-xs"><span class="tm-lbl">${name(u.type)}</span>${u.rebel ? '<span class="text-muted">rebels never retreat: eliminated</span>'
        : `<select data-ret="${ESC(u.key)}">${(c.options || []).map(o => `<option value="${ESC(o)}">${ESC(placeName(o))}</option>`).join('')}</select>`}</div>`).join('');
      if (!(c.options || []).length) h += '<div class="tm-row text-xs text-muted">No friendly space to retreat to: the units are eliminated (18.7)</div>';
      h += `<div class="tm-row"><button class="btn-primary btn-sm" data-b="retreat">Retreat</button>${c.fort
        ? ' <button class="btn-secondary btn-sm" data-b="keep-fort" title="28.2: before GW turn 1, a friendly fort may be removed to cancel the retreat">Remove the fort and stay (28.2)</button>'
        : ''}<span class="error-msg" id="ie-b-err"></span></div>`;
    } else h += wait('retreat');
  } else if (step === 'advance') {
    if (mine) {
      h += `<div class="text-sm" style="margin-top:.3rem"><strong>Advance into ${ESC(placeName(v.dfn))}</strong> <span class="text-muted text-xs">(18.7.1: at least one unit of the main attack force; an EC must stay with an army${r.decisive ? '; decisive: the units that advanced may take another land battle action or move one more space, once this impulse (18.8)' : ''})</span></div>`;
      h += (c.units || []).map(u => `<div class="tm-row text-xs"><label><input type="checkbox" data-adv="${ESC(u.key)}" ${u.group === 'army' ? 'checked' : ''}> ${name(u.type)}${u.face ? ' (reduced)' : ''}</label></div>`).join('');
      h += `<div class="tm-row"><button class="btn-primary btn-sm" data-b="advance">Advance</button><span class="error-msg" id="ie-b-err"></span></div>`;
    } else h += wait('advance');
  }
  box.innerHTML = h;
  const err = (e) => { const x = box.querySelector('#ie-b-err'); if (x) x.textContent = e.message; else alert(e.message); };
  const send = (body, b) => { if (b) b.disabled = true; S.ctx.api.ieLandBattleAnswer(S.game.id, body, S.ctx.faction()).then(() => S.ctx.reload())
    .catch(e => { if (b) b.disabled = false; err(e); }); };
  box.querySelectorAll('[data-b="recoil"]').forEach(b => b.addEventListener('click', () => send({ add: b.dataset.add === '1' }, b)));
  box.querySelector('[data-b="losses"]')?.addEventListener('click', (ev) => {
    const plan = {};
    box.querySelectorAll('[data-loss]').forEach(i => { const n = parseInt(i.value, 10) || 0; if (n > 0) plan[i.dataset.loss] = n; });
    send({ plan, first: box.querySelector('input[name="ie-first"]:checked')?.value || null }, ev.currentTarget);
  });
  box.querySelector('[data-b="retreat"]')?.addEventListener('click', (ev) => {
    const dest = {}; box.querySelectorAll('[data-ret]').forEach(sel => { dest[sel.dataset.ret] = sel.value; });
    send({ dest }, ev.currentTarget);
  });
  box.querySelector('[data-b="keep-fort"]')?.addEventListener('click', (ev) => send({ fort: true }, ev.currentTarget));
  box.querySelector('[data-b="advance"]')?.addEventListener('click', (ev) =>
    send({ keys: [...box.querySelectorAll('[data-adv]:checked')].map(i => i.dataset.adv) }, ev.currentTarget));
}

// ── the naval battle being resolved (19.0; backend castle/games/ie/naval_db.py) ──
let _navalKey = null, _navalView = null;
const CARDS_ASKED = '<div class="tm-row text-xs text-muted">Combat cards may be played now (18.1): the battle goes on once they are answered. If you are asked, the question is in the Sequence of play.</div>';
async function renderNaval() {
  const body = document.getElementById('ie-board-body'); if (!body || !S) return;
  let box = document.getElementById('ie-naval');
  if (!box) { box = document.createElement('div'); box.id = 'ie-naval'; box.className = 'pip-city-panel tm-place-panel'; body.prepend(box); }
  const gv = S.game.game_variables || {};
  const st = gv.ie_naval;
  if (!st) { box.hidden = true; box.innerHTML = ''; _navalKey = null; return; }
  const key = canon(st) + canon(gv.ie_markers || []);
  if (key !== _navalKey) {
    _navalKey = key;
    try { _navalView = (await S.ctx.api.ieNavalView(S.game.id)).naval; } catch (e) { _navalView = null; }
  }
  const v = _navalView; if (!v) { box.hidden = true; return; }
  box.hidden = false;
  const me = S.ctx.faction(), ro = S.ctx.readOnly();
  const step = v.step, c = v.choices || {};
  const who = v.waiting;
  const mine = !ro && who && me === who;
  const name = (t) => ESC(pieceDef(t).name);
  const list = (us) => us.map(u => name(u.type) + (u.face ? ' (reduced)' : '')).join(', ') || '—';
  const mods = (sd) => (((gv.ie_last_naval && !['intercept', 'avoid', 'cards', 'mines_choice', 'mine_losses', 'decl_att', 'decl_def'].includes(step)) ? gv.ie_last_naval.modifiers : v.modifiers)[sd] || [])
    .map(([l, n]) => `${ESC(l)} ${n > 0 ? '+' : ''}${n}`).join(' · ');
  const drm = (d) => (d || []).map(([l, n]) => `${ESC(l)} ${n > 0 ? '+' : ''}${n}`).join(', ') || 'no modifier';
  let h = `<div class="tm-panel-head"><strong>⚓ Naval battle in ${ESC(placeName(v.space))}</strong>
    <span class="text-muted text-xs">attacker ${ESC(powerName(v.attacker))} (from ${ESC(placeName(v.came_from))}) · against ${v.against.map(p => ESC(powerName(p))).join(', ')}</span></div>
    <div class="tm-row text-xs"><span class="tm-lbl">Attack</span>${list(v.att_units)}<span class="text-muted" style="margin-left:auto">${mods('att')}</span></div>
    <div class="tm-row text-xs"><span class="tm-lbl">Defence</span>${list(v.def_units)}<span class="text-muted" style="margin-left:auto">${mods('def')}</span></div>`;
  const wait = (what) => `<div class="tm-row text-xs text-muted">Waiting for ${ESC(powerName(who))} to ${what}.</div>`;
  if (step === 'cards') h += CARDS_ASKED;
  if (step === 'intercept') {
    h += mine ? `<div class="tm-row text-xs"><span class="tm-lbl">Intercept</span>(19.1: one die per port, 5 or more)
        ${(c.ports || []).map(p => `<label><input type="checkbox" data-nb-port="${ESC(p)}"> from ${ESC(placeName(p))}</label>`).join(' ')}
        <button class="btn-primary btn-sm" data-nb="intercept">Intercept</button> <button class="btn-ghost btn-sm" data-nb="nointercept">Don't</button></div>`
      : wait('decide on intercepting');
  } else if (step === 'avoid') {
    h += mine ? `<div class="tm-row text-xs"><span class="tm-lbl">Avoid battle</span>(19.2: 5 or more; ${drm(c.drm)}; failing gives −1 in the battle)
        <select id="ie-nb-to">${(c.destinations || []).map(z => `<option value="${ESC(z)}">to ${ESC(placeName(z))}</option>`).join('')}</select>
        <button class="btn-primary btn-sm" data-nb="avoid">Try to avoid</button> <button class="btn-ghost btn-sm" data-nb="stay">Stay and fight</button></div>`
      : wait('decide on avoiding battle');
  } else if (step === 'mines_choice') {
    h += mine ? `<div class="tm-row text-xs">Mines (19.4): ${v.mine_hits} hits. <button class="btn-secondary btn-sm" data-nb="mines_all">Take all ${v.mine_hits} and fight</button> <button class="btn-ghost btn-sm" data-nb="mines_retreat">Take 2 and retreat</button></div>`
      : wait('decide on the mines');
  } else if (['mine_losses', 'loss_att', 'loss_def'].includes(step)) {
    if (mine) {
      h += `<div class="text-sm" style="margin-top:.3rem"><strong>Your losses${step === 'mine_losses' ? ' to the mines' : ''}: ${c.n}</strong> <span class="text-muted text-xs">(19.6: the majority on dreadnoughts while any can take them; non-player ships last; land units at sea are lost with their ships)</span></div>`;
      h += (c.units || []).map(u => `<div class="tm-row text-xs">${name(u.type)}${u.face ? ' (reduced)' : ''}<span style="margin-left:auto">steps <input type="number" data-nb-loss="${ESC(u.key)}" min="0" max="${u.face ? 1 : 2}" value="${(c.suggest || {})[u.key] || 0}" style="width:3rem"></span></div>`).join('');
      h += `<div class="tm-row"><button class="btn-primary btn-sm" data-nb="losses">Take these losses</button></div>`;
    } else h += wait('take the losses');
  } else if (step === 'decl_att' || step === 'decl_def') {
    h += mine ? `<div class="tm-row text-xs">${handsOff() ? '' : `<span class="tm-lbl">Other modifiers</span><input id="ie-nb-extra" type="number" value="0" min="-6" max="6" style="width:3.2rem" title="Cards, exhausted manpower: what the map cannot know">
        <input id="ie-nb-notes" placeholder="which" style="width:12rem"> `}<button class="btn-primary btn-sm" data-nb="decl">${step === 'decl_att' ? 'Declare' : 'Declare and roll'}</button>
        ${step === 'decl_att' ? '<button class="btn-ghost btn-sm" data-nb="cancel">Call it off</button>' : ''}</div>`
      : wait('declare');
  } else if (step === 'recoil') {
    h += mine ? `<div class="tm-row text-xs">Hydraulic Recoil: +1 loss on both sides? <button class="btn-secondary btn-sm" data-nb="recoil1">Yes</button> <button class="btn-ghost btn-sm" data-nb="recoil0">No</button></div>` : wait('decide on the extra loss');
  } else if (step === 'retreat') {
    h += mine ? `<div class="tm-row text-xs"><span class="tm-lbl">Retreat</span>(19.7) <select id="ie-nb-to">${(c.destinations || []).map(z => `<option value="${ESC(z)}">to ${ESC(placeName(z))}</option>`).join('')}</select>
        <button class="btn-primary btn-sm" data-nb="retreat">Retreat</button></div>` : wait('retreat');
  }
  h += '<span class="error-msg" id="ie-nb-err"></span>';
  box.innerHTML = h;
  const err = (e) => { const x = box.querySelector('#ie-nb-err'); if (x) x.textContent = e.message; };
  const send = (body, b) => { if (b) b.disabled = true; S.ctx.api.ieNavalAnswer(S.game.id, body, S.ctx.faction()).then(() => S.ctx.reload())
    .catch(e => { if (b) b.disabled = false; err(e); }); };
  box.querySelectorAll('[data-nb]').forEach(b => b.addEventListener('click', () => {
    const a = b.dataset.nb;
    if (a === 'intercept') return send({ ports: [...box.querySelectorAll('[data-nb-port]:checked')].map(i => i.dataset.nbPort) }, b);
    if (a === 'nointercept') return send({ ports: [] }, b);
    if (a === 'avoid' || a === 'retreat') return send({ to: box.querySelector('#ie-nb-to')?.value }, b);
    if (a === 'stay') return send({}, b);
    if (a === 'mines_all') return send({ retreat: false }, b);
    if (a === 'mines_retreat') return send({ retreat: true }, b);
    if (a === 'losses') { const plan = {}; box.querySelectorAll('[data-nb-loss]').forEach(i => { const n = parseInt(i.value, 10) || 0; if (n) plan[i.dataset.nbLoss] = n; }); return send({ plan }, b); }
    if (a === 'decl') return send({ extra: parseInt(box.querySelector('#ie-nb-extra')?.value || '0', 10) || 0, notes: box.querySelector('#ie-nb-notes')?.value || '' }, b);
    if (a === 'recoil1' || a === 'recoil0') return send({ add: a === 'recoil1' }, b);
    if (a === 'cancel') S.ctx.api.ieNavalCancel(S.game.id, S.ctx.faction()).then(() => S.ctx.reload()).catch(err);
  }));
}
