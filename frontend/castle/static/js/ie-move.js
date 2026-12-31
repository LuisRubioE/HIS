// Imperial Elegy, phase IE-4: peacetime movement and pacification from the map
// (backend castle/games/ie/move.py and passage.py; docs/CASTLE_IE_REGLAS_DISENO.md, IE-4).
// In a game with the sequence of play, a click on a space or a naval box shows in its
// panel the acting power's units there: tick the ones that go, press Redeploy (12.15) or
// Naval move (12.3), and the places they may reach light up on the map, each with its
// cost, from the server (GET /ie/move/targets: the POST's own verdict, P1). A click on a
// lit place moves them (one confirm in one's own impulse: it spends CP and is not undone);
// a place that is not lit is refused before anything is sent, with the reason. The same
// panel offers the pacification of the space (12.11, a verifiable roll). The passage
// requests (the Dardanelles, 3.4.1) and denials (Suez 3.4.3, the Danish straits 3.4.2)
// have their own small box above the map. The page decides nothing itself; the
// moderator keeps the free drag of every counter. A game without the sequence shows nothing.

import { toast } from './toast.js?v=3';

const ESC = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const POWERS = ['germany', 'uk', 'france', 'austria', 'russia', 'ottoman'];
const POWER_NAME = { germany: 'Germany', uk: 'the UK', france: 'France', austria: 'Austria-Hungary', russia: 'Russia', ottoman: 'the Ottoman Empire' };
const MODE = { redeploy: { label: 'Redeploy', rule: '12.15', icon: '🚶' }, naval_move: { label: 'Naval move', rule: '12.3', icon: '⚓' } };
const LAND = new Set(['army', 'ec', 'ef']);

function hash(s) {
  let h = 2166136261 >>> 0;
  for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619) >>> 0; }
  return h.toString(36) + ':' + s.length;
}
const stateKey = (env, extra) => {
  const g = env.game || {}, gv = g.game_variables || {};
  return hash(JSON.stringify([g.id, env.faction, g.current_turn, gv.ie_seq || null, gv.ie_rules || null, gv.ie_markers || null,
    gv.ie_passage || null, extra]));
};

let _cache = { key: null, data: null };
let _pending = null;          // { kind, from, picks, list, left, key }
let _env = null;
let _busy = false;

// The place panel's slot (ie-map.js renderPanel), filled by fillMove.
export function moveSlot(place) {
  return `<div class="ie-move-here" data-place="${ESC(place)}"></div>`;
}

const cpText = (c) => (c == null ? '' : c ? `${c} CP` : 'no more CP: the same action');

function hint(host) {
  const el = host && host.querySelector('.ie-move-hint');
  if (!el || !_pending) return;
  const list = _pending.list || [], ok = list.filter(t => t.ok);
  const costs = {};
  ok.forEach(t => { const k = cpText(t.cost); costs[k] = (costs[k] || 0) + 1; });
  el.textContent = ok.length
    ? `Click where they go: ${ok.length} place${ok.length === 1 ? '' : 's'} lit up (${Object.entries(costs).map(([c, n]) => `${n} for ${c}`).join(', ')}). ✕ to stop.`
    : 'No place these units may reach now: the list says why.';
}

function renderPending(host, env) {
  if (!_pending) return '';
  const list = _pending.list || [];
  const m = MODE[_pending.kind];
  return `<div class="tm-row ie-move-pending" style="flex-wrap:wrap;gap:.3rem">
      <span class="text-xs"><strong>${ESC(m.label)}</strong> (${ESC(m.rule)}): ${ESC(_pending.picks.length)} unit${_pending.picks.length === 1 ? '' : 's'}</span>
      <select class="text-xs ie-move-dest" style="max-width:22rem"><option value="">Where to…</option>
      ${list.map(t => `<option value="${ESC(t.to)}" ${t.ok ? '' : 'disabled'} title="${ESC(t.ok ? (t.warn || []).join('\n') : t.why)}">${ESC(t.name)}${t.ok
        ? ` · ${ESC(cpText(t.cost))}${(t.warn || []).length ? ' ⚠' : ''}` : ` ✕ ${ESC(String(t.why || '').slice(0, 70))}`}</option>`).join('')}</select>
      <button class="btn-secondary btn-sm ie-move-go">Move</button>
      <button class="btn-ghost btn-sm ie-move-stop" title="Stop moving">✕</button></div>
    <div class="text-xs text-muted ie-move-hint"></div>`;
}

function light(env) {
  if (!env || !env.targets) return;
  env.targets(_pending ? (_pending.list || []).filter(t => t.ok).map(t => t.to) : []);
}

function stop(host, env) {
  _pending = null;
  light(env);
  if (host && host.isConnected) render(host, _cache.data, env);
}

async function pick(host, env, kind) {
  const info = _cache.data;
  if (!info || _busy) return;
  const boxes = [...host.querySelectorAll('.ie-move-unit:checked')];
  let picks = boxes.map(b => b.dataset.type);
  if (!picks.length) {          // nothing ticked: the whole stack of that kind
    picks = (info.units || []).filter(u => (kind === 'naval_move' ? u.group === 'naval' : LAND.has(u.group)))
      .flatMap(u => Array(u.n).fill(u.type));
  }
  const err = host.querySelector('.error-msg');
  if (!picks.length) { if (err) err.textContent = 'Tick the units that move.'; return; }
  try {
    const res = await env.api.ieMoveTargets(env.game.id, { kind, from: info.place, picks }, env.faction);
    _pending = { kind, from: info.place, picks, list: res.targets || [], left: info.left };
  } catch (e) {
    if (err) err.textContent = e.message;
    return;
  }
  render(host, info, env);
  light(env);
}

// A click on the map while units are picked (ie-map.js onPlaceClick): true when handled.
export function moveClick(id) {
  if (!_pending || !_env) return false;
  if (id === _pending.from) { stop(document.querySelector('.ie-move-here'), _env); return false; }
  go(id);
  return true;
}

async function go(to) {
  const env = _env, mv = _pending;
  if (!mv || !env || _busy || !to) return;
  let t = (mv.list || []).find(x => x.to === to);
  if (!t) {                      // not in the list: the server says why, the same as the POST
    try {
      const res = await env.api.ieMoveTargets(env.game.id, { kind: mv.kind, from: mv.from, picks: mv.picks, to }, env.faction);
      t = (res.targets || [])[0];
    } catch (e) { toast(e.message, 'notice'); return; }
  }
  if (!t) return;
  if (!t.ok) { toast(`${t.name || to}: ${t.why}`, 'notice'); return; }
  const what = `${MODE[mv.kind].label}: ${mv.picks.length} unit${mv.picks.length === 1 ? '' : 's'} from ${(_cache.data && _cache.data.name) || mv.from} to ${t.name || to} · ${cpText(t.cost)}`;
  if (mv.left != null && env.confirm && !(await env.confirm(what))) return;
  _busy = true;
  try {
    const out = await env.api.ieAction(env.game.id, mv.kind, { from: mv.from, to, picks: mv.picks }, env.faction);
    const w = (out && out.warnings) || [];
    toast(w.length ? `${out.text || what} · ${w.join(' · ')}` : (out.text || what), w.length ? 'notice' : 'info');
    _pending = null; _cache = { key: null, data: null };
    light(env);
    _busy = false;
    await env.reload();
  } catch (e) {
    _busy = false;
    toast(e.message, 'notice');
  }
}

async function pacify(host, env, o) {
  if (_busy) return;
  if (!o.ok) { toast(o.why, 'notice'); return; }
  if (_cache.data && _cache.data.left != null && env.confirm && !(await env.confirm(`${o.label}: 2d6 + ${o.value} (marker)${o.drm ? ` + ${o.drm}` : ''} ≥ ${o.target} · ${o.cp} CP`))) return;
  _busy = true;
  try {
    const out = await env.api.ieAction(env.game.id, 'pacify', o.args, env.faction);
    const w = (out && out.warnings) || [];
    toast(`${out.text}${w.length ? ' · ' + w.join(' · ') : ''}`, out.success ? 'info' : 'notice');
    _cache = { key: null, data: null };
    _busy = false;
    await env.reload();
  } catch (e) {
    _busy = false;
    toast(e.message, 'notice');
  }
}

function render(host, info, env) {
  if (!info || !info.on || (!(info.units || []).length && !info.pacify)) { host.innerHTML = ''; return; }
  // in the one place panel (ie-place.js) its group says "Move" and the CP; a pacification
  // that cannot be done now goes to the panel's "Not possible here", with why
  const inPanel = !!host.closest('.ie-acts');
  let h = inPanel ? (info.under_way ? `<div class="text-xs text-muted ie-move-under">${ESC(info.under_way.label)} under way: another stack goes in it at no cost</div>` : '')
    : `<div class="tm-row"><span class="tm-lbl">🚶 Move</span><span class="text-muted text-xs">${info.left != null
    ? `${ESC(info.left)} CP left in your impulse` : 'in your impulse, with its CP (12.3, 12.15)'}${info.under_way
    ? ` · ${ESC(info.under_way.label)} under way: another stack goes in it at no cost` : ''}</span></div>`;
  if (info.free) h += '<div class="text-xs text-muted ie-move-free">Your free moves after the war (17.0): redeploy first, then the naval move, at no CP</div>';
  if ((info.units || []).length) {
    h += '<div class="tm-row ie-move-units" style="flex-wrap:wrap;gap:.2rem .6rem">' + info.units.flatMap(u => Array.from({ length: u.n }, (_, k) =>
      `<label class="text-xs" style="display:inline-flex;gap:.2rem;align-items:center"><input type="checkbox" class="ie-move-unit" data-type="${ESC(u.type)}"
        ${_pending && _pending.from === info.place && _pending.picks.filter(x => x === u.type).length > k ? 'checked' : ''}>${ESC(u.name)}</label>`)).join('') + '</div>';
    h += '<div class="tm-row" style="gap:.3rem;flex-wrap:wrap">' + (info.modes || []).map(k =>
      `<button class="btn-secondary btn-sm ie-move-mode" data-mode="${k}" title="${k === 'redeploy'
        ? 'Land units, by land through your spaces (12.15). Nothing ticked: all of them.'
        : 'Naval units and one land unit, escorted or not, 1 NMP (12.3). Nothing ticked: all the naval units.'}">${MODE[k].icon} ${MODE[k].label}</button>`).join('') + '</div>';
  }
  if (_pending && _pending.from === info.place) h += renderPending(host, env);
  const pac = info.pacify && (!inPanel || info.pacify.ok) ? info.pacify : null;
  if (pac) {
    h += `<div class="tm-row"><button class="btn-secondary btn-sm ie-move-pacify" ${pac.ok ? '' : 'disabled'}
      title="${ESC(pac.ok ? (pac.warn || []).join('\n') : pac.why)}">${(pac.warn || []).length ? '⚠ ' : ''}🎲 ${ESC(pac.label)} · ${ESC(pac.cp)} CP
      (2d6 + ${ESC(pac.value)}${pac.drm ? ` + ${ESC(pac.drm)}` : ''} ≥ ${ESC(pac.target)})</button></div>`;
    if (!pac.ok) h += `<div class="tm-row text-xs text-muted ie-move-why">Not now: ${ESC(pac.why)}</div>`;
  }
  h += '<span class="error-msg"></span>';
  host.innerHTML = h;
  host.querySelectorAll('.ie-move-mode').forEach(b => b.addEventListener('click', () => pick(host, env, b.dataset.mode)));
  host.querySelector('.ie-move-stop')?.addEventListener('click', () => stop(host, env));
  host.querySelector('.ie-move-go')?.addEventListener('click', () => {
    const v = host.querySelector('.ie-move-dest')?.value;
    if (v) go(v); else toast('Choose where they go, or click a lit place on the map.', 'notice');
  });
  host.querySelector('.ie-move-pacify')?.addEventListener('click', () => pacify(host, env, pac));
  hint(host);
}

// The moves' part of the one place panel (ie-place.js): the units to tick, the modes, a
// pacification that may be done now; a pacification refused goes to "Not possible here".
// info: the answer of GET /ie/move/place (or the "move" part of /ie/place/actions).
export function movePart(info, env) {
  // IE-5 (15.2, H-19): a belligerent in its war's maneuver moves by the war's actions (the War slot)
  if (info && info.on && info.war_only) return { ok: 0, html: '', no: [info.war_only], wire() {} };
  const on = !!(info && info.on && ((info.units || []).length || (info.pacify && info.pacify.ok)));
  const pac = info && info.on && info.pacify;
  return {
    ok: (info && info.on ? (info.modes || []).length : 0) + (pac && pac.ok ? 1 : 0),
    html: on ? `<div class="ie-move-here" data-place="${ESC(info.place)}"></div>` : '',
    no: pac && !pac.ok ? [{ label: pac.label, cp: pac.cp, why: pac.why }] : [],
    wire(el) { const host = el.querySelector('.ie-move-here'); if (host) fillMove(host, info.place, env, info); },
  };
}

// env: { api, game, faction, readOnly, reload, targets(ids), confirm(text) }
// info: the place's answer when the caller has it already (ie-place.js); else it is asked for.
export async function fillMove(host, place, env, info) {
  if (!host) return;
  const g = env.game || {}, gv = g.game_variables || {};
  if (!gv.ie_seq || env.readOnly || !POWERS.includes(env.faction)) { host.remove(); _pending = null; return; }
  _env = env;
  if (_pending && _pending.from !== place) _pending = null;
  const key = stateKey(env, place);
  if (_cache.key !== key) {
    let data = info;
    if (!data) {
      try { data = await env.api.ieMovePlace(g.id, place, env.faction); } catch (e) { host.innerHTML = ''; return; }
    }
    _cache = { key, data };
    if (_pending) {              // the board changed under a pending move: ask again
      try {
        const res = await env.api.ieMoveTargets(g.id, { kind: _pending.kind, from: _pending.from, picks: _pending.picks }, env.faction);
        _pending.list = res.targets || []; _pending.left = data.left;
      } catch (e) { _pending = null; }
    }
  }
  if (!host.isConnected || host.dataset.place !== place) return;
  render(host, _cache.data, env);
  light(env);
}

// ── the passages (3.4.1 to 3.4.3): requests, answers, denials ─────────────
let _pcache = { key: null, data: null };
let _pfold = null;           // the straits box folded (null: the default, folded only on a full-screen map)
let _penv = null, _pwatched = null;
// entering or leaving the full screen (the Fullscreen API, or the .map-max fallback) draws the box again
function _pwatch(sect, env) {
  _penv = env;
  if (!sect || _pwatched === sect) return;
  _pwatched = sect;
  const again = () => { if (_pfold === null && _penv) renderPassage(_penv); };
  document.addEventListener('fullscreenchange', again);
  new MutationObserver(again).observe(sect, { attributes: true, attributeFilter: ['class'] });
}
export async function renderPassage(env) {
  const body = document.getElementById('ie-board-body');
  if (!body) return;
  let box = document.getElementById('ie-passage');
  const g = env.game || {}, gv = g.game_variables || {};
  if (!gv.ie_seq || !gv.ie_board) { if (box) box.remove(); return; }
  const key = stateKey(env, 'passage');
  if (_pcache.key !== key) {
    try { _pcache = { key, data: await env.api.iePassage(g.id) }; } catch (e) { return; }
  }
  const v = _pcache.data || {}, me = env.faction, ro = env.readOnly || !POWERS.includes(me);
  if (!v.on) { if (box) box.remove(); return; }
  const reqs = v.requests || [], dens = v.denials || [], hold = v.holders || {};
  const mineToAnswer = reqs.filter(r => r.holder === me && r.status === 'open');
  const mine = reqs.filter(r => r.asker === me);
  const holdsDeny = ['suez', 'denmark'].filter(p => hold[p] === me);
  const lines = [];
  reqs.forEach(r => {
    const st = r.status === 'open' ? 'waiting' : r.status;
    let act = '';
    if (!ro && r.holder === me && r.status === 'open') {
      act = ` <button class="btn-primary btn-sm" data-pa="answer" data-id="${r.id}" data-yes="1">Grant</button>
        <button class="btn-ghost btn-sm" data-pa="answer" data-id="${r.id}" data-yes="">Refuse</button>`;
    } else if (!ro && r.asker === me && r.status === 'open') {
      act = ` <button class="btn-ghost btn-sm" data-pa="withdraw" data-id="${r.id}">Withdraw</button>`;
    }
    lines.push(`<div class="tm-row text-xs">⚓ ${ESC(POWER_NAME[r.asker] || r.asker)} asks ${ESC(POWER_NAME[r.holder] || r.holder)} for passage through the Dardanelles (3.4.1): <strong>${ESC(st)}</strong>${act}</div>`);
  });
  dens.filter(d => d.by === hold[d.passage]).forEach(d => {
    const act = !ro && d.by === me ? ` <button class="btn-ghost btn-sm" data-pa="lift" data-p="${ESC(d.passage)}" data-to="${ESC(d.to)}">Lift</button>` : '';
    lines.push(`<div class="tm-row text-xs">⛔ ${ESC(POWER_NAME[d.by] || d.by)} denies ${ESC(POWER_NAME[d.to] || d.to)} passage through ${ESC((v.names || {})[d.passage] || d.passage)}${act}</div>`);
  });
  if (!ro && hold.dardanelles && hold.dardanelles !== me && !mine.some(r => r.status !== 'refused')) {
    lines.push(`<div class="tm-row text-xs">Your fleets pass the Dardanelles with ${ESC(POWER_NAME[hold.dardanelles])}'s permission (3.4.1)
      <button class="btn-secondary btn-sm" data-pa="ask" data-p="dardanelles">Ask for passage</button></div>`);
  }
  if (!ro && holdsDeny.length) {
    holdsDeny.forEach(p => {
      const others = POWERS.filter(x => x !== me && !dens.some(d => d.passage === p && d.by === me && d.to === x));
      if (!others.length) return;
      lines.push(`<div class="tm-row text-xs">You hold ${ESC((v.names || {})[p] || p)}${p === 'denmark' && !v.denmark_at_war ? ' (a denial bites while Denmark is at war, 3.4.2)' : ''}:
        <select class="text-xs" data-deny-to="${p}">${others.map(x => `<option value="${x}">${ESC(POWER_NAME[x])}</option>`).join('')}</select>
        <button class="btn-ghost btn-sm" data-pa="deny" data-p="${p}">Deny passage</button></div>`);
    });
  }
  box = document.getElementById('ie-passage');       // two renders at once: the other made it during the wait
  if (!lines.length) { if (box) box.remove(); return; }
  if (!box) { box = document.createElement('div'); box.id = 'ie-passage'; box.className = 'pip-city-panel tm-place-panel'; }
  // above the map only while it asks me something; below it the rest of the time (26 Dec 2026: the map first)
  if (mineToAnswer.length ? body.firstElementChild !== box : body.lastElementChild !== box) body[mineToAnswer.length ? 'prepend' : 'append'](box);
  // folds to its head (a click on it), and floats at the map's corner on a full-screen map (castle.css)
  const sect = document.getElementById('ie-board-section');
  _pwatch(sect, env);
  const full = !!(sect && (sect.classList.contains('map-max') || document.fullscreenElement === sect || document.body.classList.contains('tm-table-mode')));
  const folded = _pfold === null ? (full && !mineToAnswer.length) : _pfold;
  box.classList.toggle('is-folded', folded);
  box.innerHTML = `<div class="tm-panel-head ie-passage-head" role="button" tabindex="0" aria-expanded="${!folded}" title="${folded ? 'Show' : 'Fold'} the straits and canals">`
    + `<span class="ie-passage-fold" aria-hidden="true">${folded ? '▸' : '▾'}</span> <strong>Straits and canals</strong>`
    + `${mineToAnswer.length ? ' <span class="text-xs">· your answer is awaited</span>' : ''}`
    + `${folded ? ` <span class="text-xs text-muted">· ${lines.length}</span>` : ''}</div>`
    + `<div class="ie-passage-body">${lines.join('')}</div>`;
  const head = box.querySelector('.ie-passage-head');
  const fold = () => { _pfold = !box.classList.contains('is-folded'); renderPassage(env); };
  head.addEventListener('click', fold);
  head.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); fold(); } });
  box.querySelectorAll('[data-pa]').forEach(b => b.addEventListener('click', async () => {
    const a = b.dataset.pa;
    const body = { action: a, passage: b.dataset.p || null, id: b.dataset.id ? +b.dataset.id : null, yes: !!b.dataset.yes,
      to: b.dataset.to || box.querySelector(`[data-deny-to="${b.dataset.p}"]`)?.value || null };
    b.disabled = true;
    try {
      await env.api.iePassageAct(g.id, body, me);
      _pcache = { key: null, data: null };
      await env.reload();
    } catch (e) { b.disabled = false; toast(e.message, 'notice'); }
  }));
}
