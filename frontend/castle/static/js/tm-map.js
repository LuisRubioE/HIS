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
const STATUS = [['fortress', 'Fortress'], ['unrest', 'Unrest'], ['plague', 'Plague'], ['mesta', 'Mesta'],
  ['settlement_portugal', 'Settlement (Portugal)'], ['settlement_spain', 'Settlement (Spain)'],
  ['settlement_france', 'Settlement (France)'], ['settlement_muslim', 'Settlement (Muslim)'],
  ['resource_caravan', 'Caravan resource'], ['resource_naval', 'Naval resource']];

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
// The strengths a class could reach at a place given the pool (for hints).
function reachable(cls, place, max = 20) {
  const out = [];
  for (let n = 1; n <= max; n++) {
    const saved = S.markers;
    const next = remake(cls, [{ place, total: n }]);
    if (next) out.push(n);
    S.markers = saved;
  }
  return out;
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
  S.ctrl && S.ctrl.setMarkers(S.markers);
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
function moveUnits(from, cls, n, to) {
  const src = stackAt(from, cls), T = sum(src);
  if (n < 1 || n > T) return 'Nothing to move.';
  const dest = stackAt(to, cls), D = sum(dest);
  const plan = [{ place: from, total: T - n }, { place: to, total: D + n }];
  const next = remake(cls, plan);
  if (!next) {
    return `There are no counters to make that split (${n} out of ${T}): the pool has run out of the small denominations. `
      + `Possible amounts: ${[...Array(T).keys()].map(i => i + 1).filter(k => remake(cls, [{ place: from, total: T - k }, { place: to, total: D + k }])).join(', ') || 'none'}.`;
  }
  S.markers = next;
  const stays = T - n ? ` (${clsShort(cls, T - n)} stay)` : '';
  persist(`⤳ ${placeName(from)} → ${placeName(to)}: ${clsShort(cls, n)}${stays}`);
  return null;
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
function moveItem(pred, to, text) {
  const m = S.markers.find(pred); if (!m) return;
  const from = m.space; m.space = to;
  persist(`⤳ ${placeName(from)} → ${placeName(to)}: ${text}`);
}
function setControl(place, power, shape) {
  S.markers = S.markers.filter(m => !(m.kind === 'control' && m.space === place));
  if (power) S.markers.push({ kind: 'control', space: place, power, shape });
  persist(power ? `🏳 ${placeName(place)}: ${S.def.powers[power].name} control (${shape})` : `🏳 ${placeName(place)}: control marker removed`);
}

// ── the place panel ───────────────────────────────────────────────────────
let _moving = null;   // { from, cls?, n?, item? } while choosing a destination
function leaderOf(id) { return S.def.leaders.find(l => l.id === id); }
function naoOf(id) { return S.def.naos.find(n => n.id === id); }
function ctrImg(m, h = 34) { const a = S.ctrl.artOf(m); return a ? `<img src="${a.src}" alt="" style="height:${h}px;width:auto;vertical-align:middle">` : ''; }

function renderPanel() {
  const box = document.getElementById('tm-place-panel');
  if (!box) return;
  const place = S.place;
  if (!place) { box.classList.add('hidden'); box.innerHTML = ''; S.ctrl?.select(null); return; }
  S.ctrl?.select(place);
  const ro = S.ctx.readOnly();
  const here = S.markers.filter(m => m.space === place);
  const classes = [...new Set(here.filter(m => m.kind === 'unit').map(clsOf))];
  const sp = S.def.spaces.find(s => s.id === place);
  const ctl = here.find(m => m.kind === 'control');
  let h = `<div class="tm-panel-head"><strong>${ESC(placeName(place))}</strong>`;
  if (sp?.ports?.length) h += ` <span class="text-muted text-xs">⚓ ${sp.ports.map(z => ESC(placeName(z))).join(' · ')}${sp.riverPort ? ' (while you hold Jerez)' : ''}</span>`;
  h += `<button class="btn-ghost btn-sm" data-act="close" style="margin-left:auto">✕</button></div>`;

  if (_moving) {
    const naval = _moving.naval;
    const opts = neighbours(_moving.from, naval);
    const groups = {};
    opts.forEach(o => { (groups[o.how] = groups[o.how] || []).push(o); });
    const all = [...S.def.spaces.map(s => ({ id: s.id, name: s.name })), ...S.def.seas.map(z => ({ id: z.id, name: z.name })),
      ...S.def.boxes, ...S.def.virtualBoxes].filter(p => p.id !== _moving.from).sort((a, b) => a.name.localeCompare(b.name));
    h += `<div class="tm-move-bar"><span>Move <strong>${ESC(_moving.text)}</strong> to</span>
      <select id="tm-move-dest">${Object.entries(groups).map(([how, os]) => `<optgroup label="${ESC(how)}">${os.map(o =>
        `<option value="${o.id}">${ESC(placeName(o.id))}</option>`).join('')}</optgroup>`).join('')}
      <optgroup label="anywhere else">${all.map(p => `<option value="${p.id}">${ESC(p.name)}</option>`).join('')}</optgroup></select>
      <button class="btn-primary btn-sm" data-act="go">Move</button><button class="btn-ghost btn-sm" data-act="cancel">Cancel</button>
      <span class="text-muted text-xs">…or click the destination on the map</span></div>`;
    S.ctrl?.targets(opts.map(o => o.id));
  } else S.ctrl?.targets([]);

  // control
  if (sp) {
    h += `<div class="tm-row"><span class="tm-lbl">Control</span>${ctl ? ctrImg(ctl, 30) + ' ' + ESC(S.def.powers[ctl.power]?.name) + ` <span class="text-muted text-xs">${ctl.shape}</span>` : '<span class="text-muted">printed (no marker)</span>'}`;
    if (!ro) h += ` <select id="tm-ctl-power"><option value="">— none —</option>${Object.keys(S.def.control).map(p =>
      `<option value="${p}" ${ctl?.power === p ? 'selected' : ''}>${ESC(S.def.powers[p].name)}</option>`).join('')}</select>
      <select id="tm-ctl-shape">${['square', 'triangle', 'hex'].map(s => `<option ${ctl?.shape === s ? 'selected' : ''}>${s}</option>`).join('')}</select>
      <button class="btn-secondary btn-sm" data-act="ctl">Set</button>`;
    h += `</div>`;
  }

  // unit stacks
  classes.sort().forEach(cls => {
    const ms = stackAt(place, cls).sort((a, b) => b.v - a.v), T = sum(ms);
    const naval = clsParts(cls).unit === 'ns';
    h += `<div class="tm-row tm-stack-row" data-cls="${cls}"><span class="tm-lbl">${ESC(clsLabel(cls))}</span>
      <span class="tm-ctrs">${ms.map(m => ctrImg(m)).join('')}</span>
      <strong>${T}</strong> <span class="text-muted text-xs">(${ms.map(m => m.v).join('+')})</span>`;
    if (!ro) h += `<span class="tm-acts"><input type="number" class="tm-n" min="1" max="${T}" value="${T}">
      <button class="btn-secondary btn-sm" data-act="move" ${naval ? 'data-naval="1"' : ''}>Move</button>
      <button class="btn-ghost btn-sm" data-act="minus" title="Remove one (back to the pool)">−1</button>
      <button class="btn-ghost btn-sm" data-act="plus" title="Add one from the pool">＋1</button>
      ${naval && cat(ms[0].ctype).faces.length > 1 ? `<button class="btn-ghost btn-sm" data-act="flipns" title="Squadron ⇄ corsair">⇄</button>` : ''}</span>`;
    h += `</div>`;
  });

  // leaders and naos
  here.filter(m => m.kind === 'leader' || m.kind === 'nao').forEach(m => {
    const L = m.kind === 'leader' ? leaderOf(m.id) : naoOf(m.id);
    const name = m.kind === 'leader' ? L?.name : `Nao C${L?.crew}·P${L?.piracy}${m.damaged ? ' (damaged)' : ''}`;
    h += `<div class="tm-row" data-item="${m.kind}:${m.id}">${ctrImg(m, 38)} <span>${ESC(name)}</span>`;
    if (!ro) h += `<span class="tm-acts"><button class="btn-secondary btn-sm" data-act="moveitem">Move</button>
      ${m.kind === 'nao' ? `<button class="btn-ghost btn-sm" data-act="damage">${m.damaged ? 'Repair' : 'Damage'}</button>` : ''}
      <button class="btn-ghost btn-sm" data-act="delitem" title="Off the map">✕</button></span>`;
    h += `</div>`;
  });
  // status markers
  here.filter(m => m.kind === 'status' || m.kind === 'mesta').forEach(m => {
    const type = m.type || 'mesta';
    h += `<div class="tm-row" data-status="${type}">${ctrImg(m, 30)} <span>${ESC((STATUS.find(s => s[0] === type) || [, type])[1])}</span>`;
    if (!ro) h += `<button class="btn-ghost btn-sm" data-act="delstatus" style="margin-left:auto">✕</button>`;
    h += `</div>`;
  });

  // add
  if (!ro) {
    const pw = Object.entries(S.def.powers);
    const offMap = (list, kind) => list.filter(x => !S.markers.some(m => m.kind === kind && m.id === x.id));
    h += `<details class="tm-add"><summary>Add…</summary>
      <div class="tm-row"><span class="tm-lbl">Units</span>
        <select id="tm-add-power">${pw.map(([k, p]) => `<option value="${k}">${ESC(p.name)}</option>`).join('')}</select>
        <select id="tm-add-unit"></select>
        <input type="number" id="tm-add-n" min="1" value="1" style="width:4.2rem">
        <button class="btn-secondary btn-sm" data-act="add">Add</button></div>
      <div class="tm-row"><span class="tm-lbl">Leader</span><select id="tm-add-leader">${offMap(S.def.leaders, 'leader').map(l =>
        `<option value="${l.id}">${ESC(l.name)} · ${ESC(S.def.powers[l.power]?.name)}</option>`).join('')}</select>
        <button class="btn-secondary btn-sm" data-act="addleader">Add</button></div>
      <div class="tm-row"><span class="tm-lbl">Nao</span><select id="tm-add-nao">${offMap(S.def.naos, 'nao').map(n =>
        `<option value="${n.id}">${ESC(S.def.powers[n.power]?.name)} C${n.crew}·P${n.piracy}${n.id.match(/columbus|vasco/) ? ' (' + n.id.replace(/_/g, ' ') + ')' : ''}</option>`).join('')}</select>
        <button class="btn-secondary btn-sm" data-act="addnao">Add</button></div>
      <div class="tm-row"><span class="tm-lbl">Marker</span><select id="tm-add-status">${STATUS.map(([k, n]) => `<option value="${k}">${ESC(n)}</option>`).join('')}</select>
        <button class="btn-secondary btn-sm" data-act="addstatus">Add</button></div>
      <div id="tm-add-hint" class="text-muted text-xs"></div></details>`;
  }
  h += `<div id="tm-msg" class="tm-msg"></div>`;
  box.innerHTML = h;
  box.classList.remove('hidden');
  wirePanel(box);
}

function unitOptions(power) {
  const opts = [];
  const seen = new Set();
  Object.entries(S.def.catalog).forEach(([, c]) => {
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
  box.querySelectorAll('[data-act]').forEach(b => b.addEventListener('click', (ev) => {
    const act = b.dataset.act;
    const row = b.closest('.tm-stack-row'), cls = row?.dataset.cls;
    const item = b.closest('[data-item]')?.dataset.item;
    let err = null;
    if (act === 'close') { S.place = null; _moving = null; }
    else if (act === 'cancel') { _moving = null; }
    else if (act === 'go') { err = finishMove(document.getElementById('tm-move-dest').value); }
    else if (act === 'ctl') { setControl(place, document.getElementById('tm-ctl-power').value, document.getElementById('tm-ctl-shape').value); }
    else if (act === 'move') {
      const n = +row.querySelector('.tm-n').value || 0;
      _moving = { from: place, cls, n, naval: !!b.dataset.naval, text: clsShort(cls, n) };
    }
    else if (act === 'minus') err = setStrength(place, cls, sum(stackAt(place, cls)) - 1);
    else if (act === 'plus') err = setStrength(place, cls, sum(stackAt(place, cls)) + 1);
    else if (act === 'flipns') {
      const { power, face } = clsParts(cls);
      const to = face === 'C' ? 'S' : 'C';
      const ms = stackAt(place, cls);
      const n = Math.min(ms.length, +row.querySelector('.tm-n').value || ms.length);
      ms.slice(0, n).forEach(m => { m.face = to; });
      persist(`⇄ ${placeName(place)}: ${n} ${S.def.powers[power].name} ${FACE_LABEL[face]} → ${FACE_LABEL[to]}`);
    }
    else if (act === 'moveitem') {
      const [kind, id] = item.split(':');
      const L = kind === 'leader' ? leaderOf(id) : naoOf(id);
      _moving = { from: place, item: { kind, id }, naval: kind === 'nao' || (kind === 'leader' && L?.naval), text: kind === 'leader' ? L.name : 'nao' };
    }
    else if (act === 'damage') {
      const [, id] = item.split(':'); const m = S.markers.find(x => x.kind === 'nao' && x.id === id);
      m.damaged = !m.damaged; persist(`⚓ ${placeName(place)}: nao ${m.damaged ? 'damaged' : 'repaired'}`);
    }
    else if (act === 'delitem') {
      const [kind, id] = item.split(':');
      S.markers = S.markers.filter(x => !(x.kind === kind && x.id === id));
      persist(`✕ ${placeName(place)}: ${kind === 'leader' ? leaderOf(id).name : 'nao'} taken off the map`);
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
      const id = document.getElementById('tm-add-nao').value;
      if (id) { S.markers.push({ kind: 'nao', space: place, id }); persist(`＋ ${placeName(place)}: nao C${naoOf(id).crew}·P${naoOf(id).piracy}`); }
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

function finishMove(to) {
  const mv = _moving; _moving = null;
  if (!mv || !to || to === mv.from) return null;
  if (mv.item) {
    const { kind, id } = mv.item;
    moveItem(m => m.kind === kind && m.id === id, to, mv.text);
    return null;
  }
  const naval = clsParts(mv.cls).unit === 'ns';
  if (!naval && isSea(to)) return 'Land units cannot end in a sea zone.';
  return moveUnits(mv.from, mv.cls, mv.n, to);
}

function onPlaceClick(id) {
  if (_moving && id !== _moving.from) {
    const err = finishMove(id);
    S.place = err ? S.place : id;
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
    S.ctrl = window.TmBoard.render(document.getElementById('tm-board-canvas'), def, { markers: S.markers, onPlaceClick });
  } else {
    S.game = game; S.ctx = ctx;
    if (!S.dirty && !S.saving && !same(server, S.markers)) {
      S.markers = J(server); S.base = J(gv.tm_markers || null);
      S.ctrl.setMarkers(S.markers);
    }
  }
  renderPanel(); renderBoxes();
}
let _def = null;
async function loadDef() {
  if (!_def) {
    const r = await fetch('/castle/static/data/tm-board.json?v=1', { cache: 'no-cache' });
    if (!r.ok) throw new Error('TM board ' + r.status);
    _def = await r.json();
  }
  return _def;
}
// The auto-refresh waits while a move is half-made or a save is out.
export function tmBusy() { return !!(S && (_moving || S.saving || S.dirty)); }
// exposed for tests
export const _tm = { solve, get state() { return S; } };
