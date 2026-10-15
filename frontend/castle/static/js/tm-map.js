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
  const face = (c.unit === 'inf' || c.unit === 'ns') ? (m.face || (c.unit === 'ns' ? 'S' : 'R')) : '';
  return `${c.power}|${c.unit}|${face}`;
}
function clsParts(cls) { const [power, unit, face] = cls.split('|'); return { power, unit, face }; }
function clsLabel(cls) {
  const { power, unit, face } = clsParts(cls);
  return `${S.def.powers[power]?.name || power} ${face ? FACE_LABEL[face] : UNIT_LABEL[unit]}`;
}
function clsShort(cls, n) {
  const { power, unit, face } = clsParts(cls);
  return `${n}${face ? FACE_SHORT[face] : (UNIT_SHORT[unit] || unit)} ${S.def.powers[power]?.name || power}`;
}
function kindsFor(cls) {   // counter kinds a class can be made of
  const { power, unit, face } = clsParts(cls);
  let ks = Object.entries(S.def.catalog).filter(([, c]) => c.power === power && c.unit === unit
    && (unit !== 'ns' || c.faces.some(f => f.face === face)));
  const plain = ks.filter(([, c]) => !c.special);
  if (plain.length) ks = plain;
  return ks.map(([ct, c]) => ({ ct, values: [...new Set(c.faces.filter(f => !face || !f.face || f.face === face).map(f => f.v))] }));
}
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
// `plan` = [{place, total}]; counters come from those stacks plus the pool.
function remake(cls, plan) {
  const kinds = kindsFor(cls);
  const current = S.markers.filter(m => m.kind === 'unit' && clsOf(m) === cls && plan.some(p => p.place === m.space));
  const avail = kinds.map(k => poolLeft(k.ct) + current.filter(m => m.ctype === k.ct).length);
  const sets = solve(kinds, avail, plan.map(p => p.total));
  if (!sets) return null;
  const { face } = clsParts(cls);
  const next = S.markers.filter(m => !current.includes(m));
  plan.forEach((p, i) => sets[i].forEach(({ ct, v }) => {
    const m = { kind: 'unit', space: p.place, ctype: ct, v };
    if (face) m.face = face;
    next.push(m);
  }));
  return next;
}
// ── places, adjacency ─────────────────────────────────────────────────────
function placeName(id) {
  const p = S.ctrl?.place(id);
  if (p) return p.name;
  const vb = S.def.virtualBoxes.find(b => b.id === id);
  return vb ? vb.name : id;
}
function isSea(id) { return S.def.seas.some(z => z.id === id); }
function neighbours(id, naval) {
  const out = [];
  const add = (to, how) => { if (to !== id && !out.some(o => o.id === to)) out.push({ id: to, how }); };
  S.def.edges.forEach(e => {
    if (naval) return;
    if (e.a === id) add(e.b, e.kind); else if (e.b === id) add(e.a, e.kind);
  });
  const sp = S.def.spaces.find(s => s.id === id);
  if (sp && naval) (sp.ports || []).forEach(z => add(z, 'port'));
  if (isSea(id)) {
    S.def.spaces.forEach(s => { if ((s.ports || []).includes(id)) add(s.id, 'port'); });
    S.def.seaAdjacency.forEach(a => {
      const tag = a.border === 'conditional' ? 'strait (conditional)' : 'sea';
      if (a.a === id) add(a.b, tag); else if (a.b === id) add(a.a, tag);
    });
  }
  return out;
}

// ── saving: three-way merge against the server, one request at a time ────
function persist(label) {
  if (!S || S.ctx.readOnly()) return;
  S.dirty = true;
  draw();
  if (label) S.ctx.log(label);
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
function shiftUnits(from, cls, n, to) {
  const T = sum(stackAt(from, cls));
  if (n < 1 || n > T) return 'Nothing to move.';
  const D = sum(stackAt(to, cls));
  const next = remake(cls, [{ place: from, total: T - n }, { place: to, total: D + n }]);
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
  const next = remake(cls, [{ place: from, total: T - n }, { place: '__away__', total: n }]);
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
  Object.entries(colonies()).forEach(([name, c]) => {
    const where = c.type === 'caravan' ? CARAVAN_BOX[name] : name;
    if (!where) return;
    if (c.type !== 'caravan' && FACTIONS.includes(c.owner)) out.push({ kind: 'status', space: where, type: 'settlement_' + c.owner });
    if (c.resource_id != null) out.push({ kind: 'status', space: where, type: c.type === 'caravan' ? 'resource_caravan' : 'resource_naval' });
  });
  return out;
}
function colonyAtId(place) { return S.def.settlements.some(t => t.id === place) || Object.values(CARAVAN_BOX).includes(place); }
function draw() { S.ctrl && S.ctrl.setMarkers(S.markers.concat(derivedMarkers())); }

// ── political control ─────────────────────────────────────────────────────
// With no marker a space is held by its home power (the bottom colour of a
// split space, 2.4). A marker takes the shape of its space: square on a key,
// triangle on a strategic space, hex anywhere else.
const SHAPE_OF = { key: 'square', strategic: 'triangle' };
const TYPE_LABEL = { key: 'key', strategic: 'strategic space', fortified: 'fortified space', simple: 'simple space' };
function spaceOf(id) { return S.def.spaces.find(s => s.id === id); }
function powerName(p) { return S.def.powers[p]?.name || p; }
function controlMarker(place) { return S.markers.find(m => m.kind === 'control' && m.space === place); }
// Castile and Aragon have no control markers of their own, only Spain's. A
// Spanish-held space reads as Castile on a Castilian home space, Aragon on an
// Aragonese one, and Spain anywhere else.
const SPANISH = new Set(['castile', 'aragon', 'spain']);
function spanishSide(sp) {
  const hs = [sp.home, sp.home2];
  return hs.includes('castile') ? 'castile' : hs.includes('aragon') ? 'aragon' : 'spain';
}
function controllerOf(place) {
  const sp = spaceOf(place);
  const p = controlMarker(place)?.power || sp?.home || null;
  return p && sp && SPANISH.has(p) ? spanishSide(sp) : p;
}
function controlChoices(sp) {
  const ps = [sp.home, sp.home2, ...Object.keys(S.def.control)].filter(Boolean)
    .map(p => SPANISH.has(p) ? spanishSide(sp) : p);
  return [...new Set(ps)];
}
function isHomeOf(sp, power) { return power === sp.home || (SPANISH.has(power) && SPANISH.has(sp.home)); }
function setController(place, power) {
  const sp = spaceOf(place); if (!sp || !power) return;
  const before = controllerOf(place);
  const marker = SPANISH.has(power) ? 'spain' : power;
  S.markers = S.markers.filter(m => !(m.kind === 'control' && m.space === place));
  // Every key held by a major power carries that power's square (2.2), its
  // home keys included; elsewhere the home power needs no marker.
  const major = !!S.def.powers[power]?.player;
  const home = isHomeOf(sp, power);
  const needs = !!S.def.control[marker] && (!home || (sp.type === 'key' && major));
  if (needs) S.markers.push({ kind: 'control', space: place, power: marker, shape: SHAPE_OF[sp.type] || 'hex' });
  persist(`🏳 ${placeName(place)}: ${powerName(power)} control${home ? ' (home)' : ''}${before && before !== power ? ` (was ${powerName(before)})` : ''}`);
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
function swatch(p) { return `<span class="tm-swatch" style="background:${S.def.powers[p]?.color || '#888'}"></span>`; }
function pickCat(p) {
  if (p.cls) return clsParts(p.cls).unit === 'ns' ? 'naval' : 'land';
  if (p.item.kind === 'nao') return 'naval';
  return leaderOf(p.item.id)?.naval ? 'naval' : 'land';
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
function findPick(key) { return picksHere().find(p => (p.cls ? 'u:' + p.cls : 'i:' + p.item.kind + ':' + p.item.id) === key); }
function pickKey(p) { return p.cls ? 'u:' + p.cls : 'i:' + p.item.kind + ':' + p.item.id; }

function renderPanel() {
  const box = document.getElementById('tm-place-panel');
  if (!box) return;
  const place = S.place;
  if (!place) { box.classList.add('hidden'); box.innerHTML = ''; S.ctrl?.select(null); return; }
  S.ctrl?.select(place);
  if (colonyAtId(place)) { S.ctrl?.targets([]); return renderColonyPanel(box, place); }
  const ro = S.ctx.readOnly();
  const here = S.markers.filter(m => m.space === place);
  const classes = [...new Set(here.filter(m => m.kind === 'unit').map(clsOf))].sort();
  const sp = spaceOf(place);
  const picks = picksHere();
  const cat = picks.length ? pickCat(picks[0]) : null;
  let h = `<div class="tm-panel-head"><strong>${ESC(placeName(place))}</strong>`;
  if (sp) h += ` <span class="text-muted text-xs">${TYPE_LABEL[sp.type] || ''} · ${ESC(powerName(sp.home))}${sp.home2 ? ' / ' + ESC(powerName(sp.home2)) : ''} home</span>`;
  if (sp?.ports?.length) h += ` <span class="text-muted text-xs">⚓ ${sp.ports.map(z => ESC(placeName(z))).join(' · ')}${sp.riverPort ? ' (while you hold Jerez)' : ''}</span>`;
  h += `<button class="btn-ghost btn-sm" data-act="close" style="margin-left:auto">✕</button></div>`;

  // control: who holds it, and a picker that sets the right marker
  if (sp) {
    const ctl = controlMarker(place), who = controllerOf(place);
    h += `<div class="tm-row"><span class="tm-lbl">Controlled by</span>${ctl ? ctrImg(ctl, 30) : swatch(who)} <strong>${ESC(powerName(who))}</strong>
      <span class="text-muted text-xs">${ctl ? `${ctl.shape} marker` : 'home space, no marker'}</span>`;
    if (!ro) h += `<select id="tm-ctl-power" title="Change who controls ${ESC(sp.name)}" style="margin-left:auto">${controlChoices(sp).map(p =>
      `<option value="${p}" ${who === p ? 'selected' : ''}>${ESC(powerName(p))}${isHomeOf(sp, p) ? ' (home)' : ''}</option>`).join('')}</select>`;
    h += `</div>`;
  }

  // unit stacks
  classes.forEach(cls => {
    const ms = stackAt(place, cls).sort((a, b) => b.v - a.v), T = sum(ms);
    const naval = clsParts(cls).unit === 'ns';
    const pk = findPick('u:' + cls);
    const off = cat && cat !== (naval ? 'naval' : 'land');
    h += `<div class="tm-row tm-stack-row ${pk ? 'picked' : ''}" data-cls="${cls}">`;
    if (!ro) h += `<input type="checkbox" class="tm-pick" data-key="u:${cls}" ${pk ? 'checked' : ''} ${off ? 'disabled' : ''} title="Add to the move">`;
    h += `<span class="tm-lbl">${ESC(clsLabel(cls))}</span><span class="tm-ctrs">${ms.map(m => ctrImg(m)).join('')}</span>
      <strong>${T}</strong> <span class="text-muted text-xs">(${ms.map(m => m.v).join('+')})</span>`;
    if (!ro && pk) {
      const pv = splitPreview(place, cls, pk.n);
      h += `<span class="tm-acts tm-qty"><span class="text-muted text-xs">move</span>
        <button class="btn-ghost btn-sm" data-act="qdec" aria-label="Move fewer">−</button>
        <input type="number" class="tm-qn" min="1" max="${T}" value="${pk.n}">
        <button class="btn-ghost btn-sm" data-act="qinc" aria-label="Move more">＋</button>
        <span class="text-muted text-xs">of ${T}</span></span>
        <span class="tm-split text-xs ${pv ? 'text-muted' : 'tm-warn'}">${pv
          ? (pv[0].length ? `${pv[0].join('+')} stay · ` : '') + `${pv[1].join('+')} go`
          : `no counters for that split; can move ${splitOptions(place, cls).join(', ') || 'none'}`}</span>`;
    } else if (!ro) {
      h += `<span class="tm-acts"><button class="btn-secondary btn-sm" data-act="move" title="Move some or all of this stack">⤳ Move</button>
        <button class="btn-ghost btn-sm" data-act="minus" title="${naval && place !== 'turn_track' ? 'One squadron eliminated: to the Turn Track' : 'Remove one (back to the pool)'}">−1</button>
        <button class="btn-ghost btn-sm" data-act="plus" title="Add one from the pool">＋1</button>
        ${naval && (S.def.catalog[ms[0].ctype]?.faces || []).length > 1 ? `<button class="btn-ghost btn-sm" data-act="flipns" title="Flip one counter: squadron ⇄ corsair">⇄</button>` : ''}</span>`;
    }
    h += `</div>`;
  });

  // leaders and naos
  here.filter(m => m.kind === 'leader' || m.kind === 'nao').forEach(m => {
    const it = { kind: m.kind, id: m.id }, key = 'i:' + m.kind + ':' + m.id;
    const pk = findPick(key);
    const off = cat && cat !== pickCat({ item: it });
    const name = m.kind === 'leader' ? leaderOf(m.id)?.name : itemName(it) + (m.damaged ? ' (damaged)' : '');
    h += `<div class="tm-row ${pk ? 'picked' : ''}" data-item="${m.kind}:${m.id}">`;
    if (!ro) h += `<input type="checkbox" class="tm-pick" data-key="${key}" ${pk ? 'checked' : ''} ${off ? 'disabled' : ''} title="Add to the move">`;
    h += `${ctrImg(m, 38)} <span>${ESC(name)}</span>`;
    if (!ro && !pk) h += `<span class="tm-acts"><button class="btn-secondary btn-sm" data-act="moveitem">⤳ Move</button>
      ${m.kind === 'nao' ? `<button class="btn-ghost btn-sm" data-act="damage">${m.damaged ? 'Repair' : 'Damage'}</button>` : ''}
      <button class="btn-ghost btn-sm" data-act="delitem" title="${toTurnTrack(it, place) ? 'Eliminated: to the Turn Track' : place === 'turn_track' ? 'Back to the pool' : 'Off the map'}">✕</button></span>`;
    h += `</div>`;
  });
  // status markers
  here.filter(m => m.kind === 'status' || m.kind === 'mesta').forEach(m => {
    const type = m.type || 'mesta';
    h += `<div class="tm-row" data-status="${type}">${ctrImg(m, 30)} <span>${ESC(STATUS_LABEL[type] || type)}</span>`;
    if (!ro) h += `<button class="btn-ghost btn-sm" data-act="delstatus" style="margin-left:auto">✕</button>`;
    h += `</div>`;
  });

  // the move bar: what goes, and where
  if (picks.length) {
    const naval = cat === 'naval';
    const opts = neighbours(place, naval);
    const groups = {};
    opts.forEach(o => { (groups[o.how] = groups[o.how] || []).push(o); });
    const all = [...S.def.spaces.map(s => ({ id: s.id, name: s.name })), ...S.def.seas.map(z => ({ id: z.id, name: z.name })),
      ...S.def.boxes, ...S.def.virtualBoxes].filter(p => p.id !== place && !opts.some(o => o.id === p.id)).sort((a, b) => a.name.localeCompare(b.name));
    const what = picks.map(p => {
      if (!p.cls) return ESC(itemName(p.item));
      const rest = sum(stackAt(place, p.cls)) - p.n;
      return `<strong>${ESC(clsShort(p.cls, p.n))}</strong>${rest > 0 ? ` <span class="text-muted">(${rest} stay)</span>` : ''}`;
    }).join(' + ');
    h += `<div class="tm-move-bar"><div class="tm-move-what">⤳ Moving ${what}</div>
      <div class="tm-move-to"><label for="tm-move-dest">to</label>
      <select id="tm-move-dest"><option value="">choose a destination…</option>${Object.entries(groups).map(([how, os]) => `<optgroup label="${ESC(how)}">${os.map(o =>
        `<option value="${o.id}">${ESC(placeName(o.id))}</option>`).join('')}</optgroup>`).join('')}
      <optgroup label="anywhere else">${all.map(p => `<option value="${p.id}">${ESC(p.name)}</option>`).join('')}</optgroup></select>
      <button class="btn-primary btn-sm" data-act="go" disabled>Move</button>
      <span class="text-muted text-xs">or click it on the map</span>
      <a href="#" data-act="cancel" class="text-xs">cancel</a></div></div>`;
    S.ctrl?.targets(opts.map(o => o.id));
  } else S.ctrl?.targets([]);

  // add: naos only in the Built Naos box, and nothing else there
  if (!ro && !picks.length) {
    const opt = (k, n, sel) => `<option value="${k}" ${sel ? 'selected' : ''}>${ESC(n)}</option>`;
    const def0 = buildPower(place);
    if (place === 'built_naos') {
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
        <div class="tm-row"><span class="tm-lbl">Marker</span><select id="tm-add-status">${STATUS.map(([k, n]) => opt(k, n)).join('')}</select>
          <button class="btn-secondary btn-sm" data-act="addstatus">Add</button></div>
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
    if (!ro && !caravan) h += `<select id="tm-col-owner" style="margin-left:auto">${['none', ...FACTIONS].map(f =>
      `<option value="${f}" ${f === own ? 'selected' : ''}>${f === 'none' ? '— nobody —' : FACTION_NAME[f]}</option>`).join('')}</select>`;
    h += `</div><div class="tm-row"><span class="tm-lbl">${caravan ? 'Caravan resource' : 'Naval resource'}</span>${c.resource_id != null
      ? ctrImg({ kind: 'status', type: caravan ? 'resource_caravan' : 'resource_naval' }, 30) + ' waiting to be collected'
      : '<span class="text-muted">none</span>'}<span class="text-muted text-xs" style="margin-left:auto">collected from Settlements &amp; Caravans</span></div>`;
  }
  h += `<div id="tm-msg" class="tm-msg"></div>`;
  box.innerHTML = h;
  box.classList.remove('hidden');
  box.querySelector('[data-act="close"]').addEventListener('click', () => { S.place = null; renderPanel(); });
  box.querySelector('#tm-col-owner')?.addEventListener('change', async (e) => {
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

function msg(t) { const e = document.getElementById('tm-msg'); if (e) e.textContent = t || ''; }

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
    const row = b.closest('.tm-stack-row'), cls = row?.dataset.cls;
    const item = b.closest('[data-item]')?.dataset.item;
    let err = null;
    if (act === 'close') { S.place = null; _moving = null; }
    else if (act === 'cancel') { _moving = null; }
    else if (act === 'go') { err = finishMove(dest.value); if (!err) S.place = dest.value; }
    else if (act === 'move') { _moving = { from: place, picks: [{ cls, n: sum(stackAt(place, cls)) }] }; }
    else if (act === 'qdec' || act === 'qinc') { const pk = findPick('u:' + cls); if (pk) return setQty(cls, pk.n + (act === 'qinc' ? 1 : -1)); }
    else if (act === 'minus') {
      // a naval squadron lost goes to the Turn Track, back to the pool next turn
      if (clsParts(cls).unit === 'ns' && place !== 'turn_track') {
        err = shiftUnits(place, cls, 1, 'turn_track');
        if (!err) persist(`⚓ ${placeName(place)}: 1 ${powerName(clsParts(cls).power)} squadron eliminated → Turn Track`);
      } else err = setStrength(place, cls, sum(stackAt(place, cls)) - 1);
    }
    else if (act === 'plus') err = setStrength(place, cls, sum(stackAt(place, cls)) + 1);
    else if (act === 'flipns') {
      const { power, face } = clsParts(cls);
      const to = face === 'C' ? 'S' : 'C';
      const m = stackAt(place, cls)[0];
      if (m) { m.face = to; persist(`⇄ ${placeName(place)}: 1 ${powerName(power)} ${FACE_LABEL[face].replace(/s$/, '')} → ${FACE_LABEL[to].replace(/s$/, '')}`); }
    }
    else if (act === 'moveitem') { const [kind, id] = item.split(':'); _moving = { from: place, picks: [{ item: { kind, id } }] }; }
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
      if (id === 'random') {
        const free = naosOffMap(power).filter(n => !NAMED_NAOS[n.id]);
        if (!free.length) err = `${powerName(power)} has no naos left to build.`;
        else id = free[Math.floor(Math.random() * free.length)].id;
      }
      if (!err && id) {
        S.markers.push({ kind: 'nao', space: place, id });
        persist(`⚓ ${placeName(place)}: ${powerName(power)} builds ${NAMED_NAOS[id] ? NAMED_NAOS[id] + "'s nao" : 'a nao'} (${itemName({ kind: 'nao', id })})`);
      }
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
      const free = S.def.leaders.filter(l => l.power === lp.value && !S.markers.some(m => m.kind === 'leader' && m.id === l.id));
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
function finishMove(to) {
  const mv = _moving;
  if (!mv || !to || to === mv.from) return null;
  const naval = pickCat(mv.picks[0]) === 'naval';
  if (!naval && isSea(to)) return 'Land units cannot end in a sea zone.';
  if (to === 'built_naos' && mv.picks.some(p => p.item?.kind !== 'nao')) return 'Only naos go in the Built Naos box.';
  if (colonyAtId(to)) return 'Settlements hold markers only; set their owner in the settlement panel.';
  const saved = S.markers, parts = [];
  for (const p of mv.picks.filter(p => p.cls)) {
    const rest = sum(stackAt(mv.from, p.cls)) - p.n;
    const err = shiftUnits(mv.from, p.cls, p.n, to);
    if (err) { S.markers = saved; return err; }
    parts.push(clsShort(p.cls, p.n) + (rest > 0 ? ` (${rest} stay)` : ''));
  }
  mv.picks.filter(p => p.item).forEach(p => {
    const m = S.markers.find(x => x.kind === p.item.kind && x.id === p.item.id && x.space === mv.from);
    if (m) { m.space = to; parts.push(itemName(p.item)); }
  });
  _moving = null;
  if (parts.length) persist(`⤳ ${placeName(mv.from)} → ${placeName(to)}: ${parts.join(' + ')}`);
  return null;
}

function onPlaceClick(id) {
  if (_moving && id !== _moving.from) {
    const err = finishMove(id);
    if (!err) S.place = id;
    renderPanel(); renderBoxes();
    if (err) msg(err);
    return;
  }
  S.place = id;
  renderPanel();
}

// ── off-board boxes (foreign wars, the English garrison…) ─────────────────
function renderBoxes() {
  const host = document.getElementById('tm-boxes');
  if (!host) return;
  host.innerHTML = S.def.virtualBoxes.map(b => {
    const ms = S.markers.filter(m => m.space === b.id);
    return `<button class="tm-vbox ${S.place === b.id ? 'active' : ''}" data-box="${b.id}">
      <span class="tm-vbox-name">${ESC(b.name)}</span>
      <span class="tm-vbox-ctrs">${ms.length ? ms.map(m => ctrImg(m, 30)).join('') : '<span class="text-muted text-xs">empty</span>'}</span></button>`;
  }).join('');
  host.querySelectorAll('[data-box]').forEach(b => b.addEventListener('click', () => onPlaceClick(b.dataset.box)));
}

// ── entry point ───────────────────────────────────────────────────────────
// ctx: { api, faction(), readOnly(), canEnable(), log(text), notify(text) }
export async function renderTmMap(game, ctx) {
  const section = document.getElementById('tm-board-section');
  if (!section) return;
  if (!game || game.game_type_code !== 'tm' || typeof window.TmBoard === 'undefined') {
    section.hidden = true; S = null; return;
  }
  const gv = game.game_variables || {};
  if (!gv.tm_board) {
    // beta: off until the table switches it on
    section.hidden = !ctx.canEnable();
    if (!section.hidden) {
      document.getElementById('tm-board-body').hidden = true;
      const off = document.getElementById('tm-board-off');
      off.hidden = false;
      off.querySelector('button').onclick = async () => {
        const def = await loadDef();
        await ctx.api.updateVariables(game.id, { game_variables: { tm_board: true, tm_markers: def.initialMarkers },
          base: { tm_board: null, tm_markers: null } }, ctx.faction());
        ctx.log('🗺 Map switched on, with the 1470 deployment');
        ctx.reload();
      };
    }
    S = null;
    return;
  }
  section.hidden = false;
  document.getElementById('tm-board-off').hidden = true;
  document.getElementById('tm-board-body').hidden = false;
  const def = await loadDef();
  const server = gv.tm_markers || def.initialMarkers;
  if (!S || S.game.id !== game.id) {
    S = { def, game, ctx, markers: J(server), base: J(gv.tm_markers || null), dirty: false, saving: 0, place: null };
    _moving = null;
    S.ctrl = window.TmBoard.render(document.getElementById('tm-board-canvas'), def, { markers: [], onPlaceClick });
  } else {
    S.game = game; S.ctx = ctx;
    if (!S.dirty && !S.saving && !same(server, S.markers)) {
      S.markers = J(server); S.base = J(gv.tm_markers || null);
    }
  }
  draw();
  renderPanel(); renderBoxes();
}
let _def = null;
async function loadDef() {
  if (!_def) {
    const r = await fetch('/castle/static/data/tm-board.json?v=4', { cache: 'no-cache' });
    if (!r.ok) throw new Error('TM board ' + r.status);
    _def = await r.json();
  }
  return _def;
}
// The auto-refresh waits while a move is half-made or a save is out.
export function tmBusy() { return !!(S && (_moving || S.saving || S.dirty)); }
// exposed for tests
export const _tm = { solve, get state() { return S; } };
