// Imperial Elegy, phase IE-2a: the builds of the peacetime CP actions from the map
// (backend castle/games/ie/build.py; docs/CASTLE_IE_REGLAS_DISENO.md, IE-2).
// In a game with the sequence of play, a click on a space (or a naval box, or the
// reserve box of the player display) shows in its panel what the acting power may
// build there: recruit, a step back, an Elite Corps, a fleet or a refit, a fort or
// its upgrade, an Expeditionary Force built, moved or rebuilt. Each with its cost
// and, when it cannot be done, why: the server's own verdict (P1: one validator for
// the panel, the impulse menu and the action). A click does it: the server puts the
// counter on the map, spends the CP of the impulse and writes the journal line.
// The page decides nothing itself. A game without the sequence shows nothing here.

import { toast } from './toast.js?v=1';

const ESC = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const POWERS = ['germany', 'uk', 'france', 'austria', 'russia', 'ottoman'];
export const BUILD_KINDS = new Set(['recruit', 'fleet', 'fort', 'ef']);
const KIND_LABEL = { recruit: 'Recruit', fleet: 'Fleets', fort: 'Forts', ef: 'Expeditionary forces' };

// a short fingerprint of what the answer depends on (the board, the sequence, the rules)
function hash(s) {
  let h = 2166136261 >>> 0;
  for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619) >>> 0; }
  return h.toString(36) + ':' + s.length;
}
let _cache = { key: null, data: null };
let _busy = false;

// The place panel's slot for the builds (ie-map.js renderPanel), filled by fillBuild.
export function buildSlot(place) {
  return `<div class="ie-build-here" data-place="${ESC(place)}"></div>`;
}

const warnTitle = (o) => (o.warn || []).map(w => w.msg || w).join('\n');
const optLabel = (o) => `${(o.warn || []).length ? '⚠ ' : ''}${o.label} · ${o.cp} CP`;

async function run(env, host, o) {
  if (_busy) return;
  _busy = true;
  host.querySelectorAll('button, select').forEach(b => { b.disabled = true; });
  try {
    const out = await env.api.ieAction(env.game.id, o.kind, o.args, env.faction);
    const w = (out && out.warnings) || [];
    toast(w.length ? `${o.label} · ${w.join(' · ')}` : `${o.label} · ${o.cp} CP`, w.length ? 'notice' : 'info');
    _cache = { key: null, data: null };
    _busy = false;
    await env.reload();
  } catch (e) {
    _busy = false;
    host.querySelectorAll('button, select').forEach(b => { b.disabled = false; });
    const err = host.querySelector('.error-msg');
    if (err) err.textContent = e.message;
  }
}

function render(host, data, env) {
  const opts = (data && data.on && data.options) || [];
  if (!opts.length) { host.innerHTML = ''; return; }
  const ok = opts.filter(o => o.ok), no = opts.filter(o => !o.ok);
  let h = `<div class="tm-row"><span class="tm-lbl">🏗 Build</span><span class="text-muted text-xs">${data.left != null
    ? `${ESC(data.left)} CP left in your impulse` : 'in your impulse, with its CP (12.1)'}</span></div>`;
  if (ok.length) {
    h += '<div class="tm-row" style="flex-wrap:wrap;gap:.3rem">' + ok.map(o => `<button class="btn-secondary btn-sm ie-build-do" data-bi="${opts.indexOf(o)}"
      title="${ESC(warnTitle(o))}">${ESC(optLabel(o))}</button>`).join('') + '</div>';
  }
  if (no.length) {
    const whys = [...new Set(no.map(o => o.why))];
    if (whys.length === 1 && !ok.length) {
      h += `<div class="tm-row text-xs text-muted ie-build-why">Not now: ${ESC(whys[0])}</div>
        <details class="text-xs text-muted"><summary>What could be built here (${no.length})</summary><ul style="margin:.2rem 0 0 1rem">
        ${no.map(o => `<li>${ESC(o.label)} · ${ESC(o.cp)} CP</li>`).join('')}</ul></details>`;
    } else {
      h += `<details class="text-xs text-muted ie-build-no"><summary>Not possible here (${no.length})</summary><ul style="margin:.2rem 0 0 1rem">
        ${no.map(o => `<li>${ESC(o.label)} · ${ESC(o.cp)} CP — <span class="ie-build-why">${ESC(o.why)}</span></li>`).join('')}</ul></details>`;
    }
  }
  h += '<span class="error-msg"></span>';
  host.innerHTML = h;
  host.querySelectorAll('[data-bi]').forEach(b => b.addEventListener('click', () => run(env, host, opts[+b.dataset.bi])));
}

// The builds' part of the one place panel (ie-place.js): what may be built now, as
// buttons (each with its cost, ⚠ with the rules' warnings), and what may not, with why.
// data: the answer of GET /ie/place-options (or the "build" part of /ie/place/actions).
export function buildPart(data, env) {
  const opts = (data && data.on && data.options) || [];
  const ok = opts.filter(o => o.ok);
  return {
    ok: ok.length,
    html: ok.length ? `<div class="ie-build-here" data-place="${ESC((data || {}).place || '')}">${ok.map(o => `<button class="btn-secondary btn-sm ie-build-do${(o.warn || []).length ? ' is-warn' : ''}"
      data-bi="${opts.indexOf(o)}" title="${ESC(warnTitle(o))}">${ESC(optLabel(o))}</button>`).join('')}<span class="error-msg"></span></div>` : '',
    warn: [...new Set(ok.flatMap(o => (o.warn || []).map(w => w.msg || w)))],
    no: opts.filter(o => !o.ok).map(o => ({ label: o.label, cp: o.cp, why: o.why })),
    wire(el) {
      const host = el.querySelector('.ie-build-here');
      if (!host) return;
      host.querySelectorAll('[data-bi]').forEach(b => b.addEventListener('click', () => run(env, host, opts[+b.dataset.bi])));
    },
  };
}

// env: { api, game, faction, readOnly, reload }
export async function fillBuild(host, place, env) {
  if (!host) return;
  const g = env.game || {}, gv = g.game_variables || {};
  if (!gv.ie_seq || env.readOnly || !POWERS.includes(env.faction)) { host.remove(); return; }
  const key = hash(JSON.stringify([g.id, place, env.faction, gv.ie_seq, gv.ie_rules || null, gv.ie_markers || null, gv.ie_effects || null]));
  if (_cache.key === key) { render(host, _cache.data, env); return; }
  let data;
  try { data = await env.api.iePlaceOptions(g.id, place, env.faction); }
  catch (e) { host.innerHTML = ''; return; }
  _cache = { key, data };
  if (host.isConnected && host.dataset.place === place) render(host, data, env);
}

// The impulse menu's builds (ie-impulse.js): one row per kind, a choice of what and
// where, and the button. A click on the map does the same from the place's panel.
export function buildMenuBlock(options, act) {
  const wrap = document.createElement('div');
  wrap.className = 'ie-build-menu';
  wrap.style.cssText = 'display:flex;flex-direction:column;gap:.25rem;margin:.3rem 0';
  const by = {};
  options.forEach(o => { (by[o.kind] = by[o.kind] || []).push(o); });
  for (const kind of BUILD_KINDS) {
    const list = by[kind];
    if (!list || !list.length) continue;
    const row = document.createElement('div');
    row.style.cssText = 'display:flex;align-items:center;gap:.3rem;flex-wrap:wrap';
    const lab = document.createElement('span');
    lab.className = 'text-sm';
    lab.textContent = KIND_LABEL[kind];
    const sel = document.createElement('select');
    sel.className = 'text-xs';
    sel.style.maxWidth = '26rem';
    list.forEach((o, i) => {
      const op = document.createElement('option');
      op.value = String(i); op.textContent = optLabel(o); op.title = warnTitle(o);
      sel.appendChild(op);
    });
    const b = document.createElement('button');
    b.className = 'btn-secondary btn-sm';
    b.textContent = 'Do';
    b.addEventListener('click', () => act(list[+sel.value]));
    row.append(lab, sel, b);
    wrap.appendChild(row);
  }
  const hint = document.createElement('div');
  hint.className = 'text-xs text-muted';
  hint.textContent = 'Or click a space on the map: its panel shows what you may build there.';
  wrap.appendChild(hint);
  return wrap;
}
