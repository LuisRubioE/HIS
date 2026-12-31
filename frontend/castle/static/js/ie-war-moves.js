// Imperial Elegy, phase IE-5b: the war's maneuver from the map (backend
// castle/games/ie/war_moves.py; docs/CASTLE_IE_REGLAS_DISENO.md, IE-5). While a war is in its
// maneuver, a click on a space or a naval box shows in its panel the acting power's units
// there, its war turn and its war budget (15.0): tick the units that go, press March
// (15.2.4), Rail (15.2.5) or Naval move (15.2.1), and the places they may reach light up on
// the map, each with its cost, from the server (GET /ie/war/targets: the POST's own verdict,
// P1). A click on a lit place moves them; a place that is not lit is refused before anything
// is sent, with the reason. The same panel lists the land battles from here (15.2.6, the
// amphibious assault from a naval box, 19.10) and the reserves that may deploy here
// (15.2.3), each judged by the server. The battle itself is IE's land battle (its own panel).
// Pass, the end of a war action and the end of the war are in the impulse menu. The page
// decides nothing itself. A game without the sequence, or with no war in its maneuver,
// shows nothing.

import { toast } from './toast.js?v=3';

const ESC = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const POWERS = ['germany', 'uk', 'france', 'austria', 'russia', 'ottoman'];
const POWER_NAME = { germany: 'Germany', uk: 'the UK', france: 'France', austria: 'Austria-Hungary', russia: 'Russia', ottoman: 'the Ottoman Empire', italy: 'Italy', usa: 'the US' };
const MODE = {
  war_march: { label: 'March', rule: '15.2.4', icon: '🚶', tip: 'Land units: 2 spaces along clear connections, 1 along difficult or severe ones (15.2.4). Nothing ticked: all of them.' },
  war_rail: { label: 'Rail', rule: '15.2.5', icon: '🚂', tip: 'Half the industry in armies, through friendly spaces (15.2.5). Nothing ticked: all the land units.' },
  war_naval: { label: 'Naval move', rule: '15.2.1', icon: '⚓', tip: 'Naval units and one land unit, escorted or not; the move stops in a box with enemy units (15.2.1). Nothing ticked: all the naval units.' },
};
const LAND = new Set(['army', 'ec', 'ef']);

function hash(s) {
  let h = 2166136261 >>> 0;
  for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619) >>> 0; }
  return h.toString(36) + ':' + s.length;
}
const stateKey = (env, extra) => {
  const g = env.game || {}, gv = g.game_variables || {};
  return hash(JSON.stringify([g.id, env.faction, g.current_turn, gv.ie_seq || null, gv.ie_rules || null, gv.ie_markers || null,
    gv.ie_battle || null, gv.ie_naval || null, extra]));
};

let _cache = { key: null, data: null };
let _pending = null;          // { kind, from, picks, list }
let _env = null;
let _busy = false;

// The place panel's slot (ie-map.js renderPanel), filled by fillWar.
export function warSlot(place) {
  return `<div class="ie-war-here" data-place="${ESC(place)}"></div>`;
}

const cpText = (c) => (c == null ? '' : c ? `${c} war CP` : 'no war CP: the same action');
const who = (p) => POWER_NAME[p] || p || 'nobody';
// 25.7.1: the turn may be an alliance's bonus impulse, any of its players' (gw_order.py)
const BONUS = { bonus_ta: "The Triple Alliance's bonus impulse", bonus_te: "The Triple Entente's bonus impulse" };
const turnOf = (t) => BONUS[String(t).slice(0, 8)] || `${who(t)}'s war impulse`;
// The non-player whose impulse this power takes (Italy, the US: 15.4.1, 26.3), as the server says.
const by = (info) => (info && info.for) || null;
const acting = (info) => (by(info) ? { for: by(info) } : {});

function light(env) {
  if (!env || !env.targets) return;
  env.targets(_pending ? (_pending.list || []).filter(t => t.ok).map(t => t.to) : []);
}

function stop(host, env) {
  _pending = null;
  light(env);
  if (host && host.isConnected) render(host, _cache.data, env);
}

async function send(env, kind, args, what, mine) {
  if (_busy) return;
  if (mine && env.confirm && !(await env.confirm(what))) return;
  _busy = true;
  try {
    const out = await env.api.ieAction(env.game.id, kind, args, env.faction);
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

async function pick(host, env, kind) {
  const info = _cache.data;
  if (!info || _busy) return;
  let picks = [...host.querySelectorAll('.ie-war-unit:checked')].map(b => b.dataset.type);
  if (!picks.length) {          // nothing ticked: the whole stack of that kind
    picks = (info.units || []).filter(u => (kind === 'war_naval' ? u.group === 'naval' : LAND.has(u.group)))
      .flatMap(u => Array(u.n).fill(u.type));
  }
  const err = host.querySelector('.error-msg');
  if (!picks.length) { if (err) err.textContent = 'Tick the units that move.'; return; }
  try {
    const res = await env.api.ieWarTargets(env.game.id, { kind, from: info.place, picks, by: by(info) }, env.faction);
    _pending = { kind, from: info.place, picks, by: by(info), list: res.targets || [] };
  } catch (e) {
    if (err) err.textContent = e.message;
    return;
  }
  render(host, info, env);
  light(env);
}

// A click on the map while units are picked (ie-map.js onPlaceClick): true when handled.
export function warClick(id) {
  if (!_pending || !_env) return false;
  if (id === _pending.from) { stop(document.querySelector('.ie-war-here'), _env); return false; }
  go(id);
  return true;
}

async function go(to) {
  const env = _env, mv = _pending;
  if (!mv || !env || _busy || !to) return;
  let t = (mv.list || []).find(x => x.to === to);
  if (!t) {                      // not in the list: the server says why, the same as the POST
    try {
      const res = await env.api.ieWarTargets(env.game.id, { kind: mv.kind, from: mv.from, picks: mv.picks, to, by: mv.by }, env.faction);
      t = (res.targets || [])[0];
    } catch (e) { toast(e.message, 'notice'); return; }
  }
  if (!t) return;
  if (!t.ok) { toast(`${t.name || to}: ${t.why}`, 'notice'); return; }
  const what = `${MODE[mv.kind].label}: ${mv.picks.length} unit${mv.picks.length === 1 ? '' : 's'} from ${(_cache.data && _cache.data.name) || mv.from} to ${t.name || to} · ${cpText(t.cost)}`;
  await send(env, mv.kind, { from: mv.from, to, picks: mv.picks, ...(mv.by ? { for: mv.by } : {}) }, what, true);
}

function render(host, info, env) {
  if (!info || !info.on) { host.innerHTML = ''; return; }
  const turn = info.turn_of ? turnOf(info.turn_of) : 'every power has passed';
  let h = `<div class="tm-row"><span class="tm-lbl">⚔ War</span><span class="text-muted text-xs ie-war-status">${ESC(turn)}
    · ${ESC(who(info.power))}: war budget ${ESC(info.budget)}${info.under_way ? ` · ${ESC(info.under_way.label)} under way: another stack goes in it at no cost` : ''}${info.extra
    ? ` · a decisive victory: the units in ${ESC(info.extra.space)} may march one more space or fight a free battle (18.8)` : ''}</span></div>`;
  if ((info.units || []).length) {
    h += '<div class="tm-row ie-war-units" style="flex-wrap:wrap;gap:.2rem .6rem">' + info.units.flatMap(u => Array.from({ length: u.n }, (_, k) =>
      `<label class="text-xs" style="display:inline-flex;gap:.2rem;align-items:center"><input type="checkbox" class="ie-war-unit" data-type="${ESC(u.type)}"
        ${_pending && _pending.from === info.place && _pending.picks.filter(x => x === u.type).length > k ? 'checked' : ''}>${ESC(u.name)}</label>`)).join('') + '</div>';
    h += '<div class="tm-row" style="gap:.3rem;flex-wrap:wrap">' + (info.modes || []).map(k =>
      `<button class="btn-secondary btn-sm ie-war-mode" data-mode="${k}" title="${ESC(MODE[k].tip)}">${MODE[k].icon} ${MODE[k].label}</button>`).join('') + '</div>';
  }
  if (_pending && _pending.from === info.place) {
    const list = _pending.list || [], ok = list.filter(t => t.ok), m = MODE[_pending.kind];
    h += `<div class="tm-row ie-war-pending" style="flex-wrap:wrap;gap:.3rem">
      <span class="text-xs"><strong>${ESC(m.label)}</strong> (${ESC(m.rule)}): ${ESC(_pending.picks.length)} unit${_pending.picks.length === 1 ? '' : 's'}</span>
      <select class="text-xs ie-war-dest" style="max-width:22rem"><option value="">Where to…</option>
      ${list.map(t => `<option value="${ESC(t.to)}" ${t.ok ? '' : 'disabled'} title="${ESC(t.ok ? (t.warn || []).join('\n') : t.why)}">${ESC(t.name)}${t.ok
        ? ` · ${ESC(cpText(t.cost))}${(t.warn || []).length ? ' ⚠' : ''}` : ` ✕ ${ESC(String(t.why || '').slice(0, 70))}`}</option>`).join('')}</select>
      <button class="btn-secondary btn-sm ie-war-go">Move</button>
      <button class="btn-ghost btn-sm ie-war-stop" title="Stop moving">✕</button></div>
      <div class="text-xs text-muted ie-war-hint">${ok.length ? `Click where they go: ${ok.length} place${ok.length === 1 ? '' : 's'} lit up. ✕ to stop.`
        : 'No place these units may reach now: the list says why.'}</div>`;
  }
  (info.battles || []).forEach((b, i) => {
    const lbl = b.land_only ? `🛶 Land in ${b.name} (19.10)` : `${b.amphibious ? '🛶 Amphibious assault' : '⚔ Attack'} ${b.name}`;
    h += `<div class="tm-row"><button class="btn-secondary btn-sm ie-war-battle" data-i="${i}" ${b.ok ? '' : 'disabled'}
      title="${ESC(b.ok ? (b.warn || []).join('\n') : b.why)}">${(b.warn || []).length ? '⚠ ' : ''}${ESC(lbl)} · ${ESC(cpText(b.cost))}</button>
      ${b.ok ? '' : `<span class="text-xs text-muted">${ESC(b.why)}</span>`}</div>`;
  });
  (info.reserves || []).forEach((r, i) => {
    h += `<div class="tm-row"><button class="btn-secondary btn-sm ie-war-deploy" data-i="${i}" ${r.ok ? '' : 'disabled'}
      title="${ESC(r.ok ? (r.warn || []).join('\n') : r.why)}">${(r.warn || []).length ? '⚠ ' : ''}⬇ Deploy ${ESC(r.names.join(', '))} here (15.2.3) · ${ESC(cpText(r.cost))}</button>
      ${r.ok ? '' : `<span class="text-xs text-muted">${ESC(r.why)}</span>`}</div>`;
  });
  h += '<span class="error-msg"></span>';
  host.innerHTML = h;
  host.querySelectorAll('.ie-war-mode').forEach(b => b.addEventListener('click', () => pick(host, env, b.dataset.mode)));
  host.querySelector('.ie-war-stop')?.addEventListener('click', () => stop(host, env));
  host.querySelector('.ie-war-go')?.addEventListener('click', () => {
    const v = host.querySelector('.ie-war-dest')?.value;
    if (v) go(v); else toast('Choose where they go, or click a lit place on the map.', 'notice');
  });
  host.querySelectorAll('.ie-war-battle').forEach(btn => btn.addEventListener('click', () => {
    const b = info.battles[+btn.dataset.i];
    if (!b.ok) { toast(b.why, 'notice'); return; }
    send(env, 'war_battle', { from: info.place, to: b.to, ...acting(info) }, `${b.land_only ? 'Land' : 'A battle'} from ${info.name} on ${b.name} · ${cpText(b.cost)}`, true);
  }));
  host.querySelectorAll('.ie-war-deploy').forEach(btn => btn.addEventListener('click', () => {
    const r = info.reserves[+btn.dataset.i];
    if (!r.ok) { toast(r.why, 'notice'); return; }
    send(env, 'war_deploy', { to: info.place, picks: r.picks, ...acting(info) }, `Deploy ${r.names.join(', ')} to ${info.name} · ${cpText(r.cost)}`, true);
  }));
}

// env: { api, game, faction, readOnly, reload, targets(ids), confirm(text) }
export async function fillWar(host, place, env) {
  if (!host) return;
  const g = env.game || {}, gv = g.game_variables || {}, war = (gv.ie_seq || {}).war;
  if (!war || war.stage !== 'maneuver' || env.readOnly || !POWERS.includes(env.faction)) { host.remove(); _pending = null; return; }
  _env = env;
  if (_pending && _pending.from !== place) _pending = null;
  const key = stateKey(env, place);
  if (_cache.key !== key) {
    let data;
    try { data = await env.api.ieWarPlace(g.id, place, env.faction); } catch (e) { host.innerHTML = ''; return; }
    _cache = { key, data };
    if (_pending) {              // the board changed under a pending move: ask again
      try {
        const res = await env.api.ieWarTargets(g.id, { kind: _pending.kind, from: _pending.from, picks: _pending.picks, by: _pending.by }, env.faction);
        _pending.list = res.targets || [];
      } catch (e) { _pending = null; }
    }
  }
  if (!host.isConnected || host.dataset.place !== place) return;
  render(host, _cache.data, env);
  light(env);
}
