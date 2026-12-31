// Imperial Elegy: the actions of a place, in one panel, the TM way (tm-map.js: what can be
// done now first, each with its cost; what cannot, folded, each with why). A click on a space,
// a naval box or a box of the boards asks the server once (GET /ie/place/actions) and the
// place panel of ie-map.js shows, under one head with the CP left in the impulse:
//
//   🚶 Move       the units to tick, Redeploy / Naval move, a pacification (ie-move.js)
//   🏗 Build      recruit, fleets, forts, EFs (ie-build.js)
//   🕊 Influence  influence, diplomacy, the MPIT, minor alliances, Austria's (ie-influence.js)
//   Not possible here (n): every option refused, grouped, each with its cost and why
//
// Each part's logic stays in its own module (what it shows, what a click sends); this file
// only lays them out. The server judges every option (P1); the page decides nothing.
// A game without the sequence, the moderator and an observer get nothing here.

import { buildPart } from './ie-build.js?v=4';
import { influencePart } from './ie-influence.js?v=4';
import { movePart } from './ie-move.js?v=11';

const ESC = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const POWERS = ['germany', 'uk', 'france', 'austria', 'russia', 'ottoman'];
const GROUPS = [
  { key: 'move', icon: '🚶', label: 'Move', part: movePart },
  { key: 'build', icon: '🏗', label: 'Build', part: buildPart },
  { key: 'influence', icon: '🕊', label: 'Influence', part: influencePart },
];

function hash(s) {
  let h = 2166136261 >>> 0;
  for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619) >>> 0; }
  return h.toString(36) + ':' + s.length;
}
const _cache = new Map();          // state key → the answer (a redraw of the panel does not ask again)

// the reason most of a group's refusals give (the first one on a tie)
function mainWhy(no) {
  const n = new Map();
  no.forEach(x => n.set(x.why, (n.get(x.why) || 0) + 1));
  let best = null;
  n.forEach((c, w) => { if (!best || c > n.get(best)) best = w; });
  return best;
}

// The place panel's slot (ie-map.js renderPanel), filled by fillPlaceActions.
export function placeActionsSlot(place) {
  return `<div class="ie-acts" data-place="${ESC(place)}"></div>`;
}

// env: { api, game, faction, readOnly, reload, targets(ids), confirm(text) }
export async function fillPlaceActions(host, place, env) {
  if (!host) return;
  const g = env.game || {}, gv = g.game_variables || {};
  if (!gv.ie_seq || env.readOnly || !POWERS.includes(env.faction)) { host.remove(); return; }
  const key = hash(JSON.stringify([g.id, env.faction, place, g.current_turn, gv.ie_seq, gv.ie_rules || null, gv.ie_markers || null,
    gv.ie_effects || null, gv.ie_passage || null]));
  let data = _cache.get(key);
  if (!data) {
    try { data = await env.api.iePlaceActions(g.id, place, env.faction); } catch (e) { host.innerHTML = ''; return; }
    if (_cache.size > 40) _cache.clear();
    _cache.set(key, data);
  }
  if (!host.isConnected || host.dataset.place !== place) return;
  if (env.freeBattle) env.freeBattle((data && data.free_battle) || {});
  render(host, data, env);
}

function render(host, data, env) {
  if (!data || !data.on) { host.innerHTML = ''; return; }
  const parts = GROUPS.map(G => ({ ...G, p: G.part(data[G.key], env) }));
  const shown = parts.filter(x => x.p.html || x.p.no.length);
  if (!shown.length) { host.innerHTML = ''; return; }
  const refused = parts.filter(x => x.p.no.length);
  const nNo = refused.reduce((t, x) => t + x.p.no.length, 0);
  let h = `<div class="tm-row ie-acts-head"><span class="tm-lbl">📋 Actions here</span><span class="text-xs ${data.left != null ? '' : 'text-muted'}">${data.left != null
    ? `<strong>${ESC(data.left)} CP</strong> left in your impulse` : 'Not your impulse: what you could do here, and why not now'}</span></div>`;
  shown.forEach(x => {
    h += `<div class="tm-row ie-acts-grp" data-grp="${x.key}"><span class="tm-lbl">${x.icon} ${x.label}</span><div class="ie-acts-body">`;
    // nothing of this kind now: the main reason, in a word; each option is in the fold below
    h += x.p.html || `<span class="text-xs text-muted ie-acts-why">Not now${x.p.no.length > 1 ? ` (${x.p.no.length})` : ''}: ${ESC(mainWhy(x.p.no))}</span>`;
    // ⚠: allowed while the rules only warn ("warn" mode), each warning said once
    const w = x.p.warn || [];
    if (x.p.html && w.length) h += `<ul class="ie-acts-warn" title="The rules only warn here: the action is allowed and the warning goes to the journal">${w.slice(0, 3).map(m =>
      `<li>⚠ ${ESC(m)}</li>`).join('')}${w.length > 3 ? `<li class="text-muted">and ${w.length - 3} more: hover a ⚠ button</li>` : ''}</ul>`;
    h += '</div></div>';
  });
  if (nNo) {
    h += `<details class="ie-acts-no"><summary class="text-xs text-muted">Not possible here (${nNo})</summary>${refused.map(x =>
      `<div class="ie-acts-nogrp"><span class="ie-acts-nolbl">${x.icon} ${x.label}</span><ul>${x.p.no.map(o =>
        // the reason the group's line already gives is not said again on each
        `<li><span>${ESC(o.label)}</span> <span class="ie-acts-cp">${ESC(o.cp)} CP</span>${!x.p.html && o.why === mainWhy(x.p.no) ? ''
          : ` — <span class="ie-acts-whyno">${ESC(o.why)}</span>`}</li>`).join('')}</ul></div>`).join('')}</details>`;
  }
  host.innerHTML = h;
  parts.forEach(x => { if (x.p.html) x.p.wire(host.querySelector(`.ie-acts-grp[data-grp="${x.key}"]`)); });
}
