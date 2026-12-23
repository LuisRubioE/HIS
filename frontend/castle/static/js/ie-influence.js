// Imperial Elegy, phase IE-2b: the influence actions of an impulse (backend
// castle/games/ie/influence.py; docs/CASTLE_IE_REGLAS_DISENO.md, IE-2): place and
// remove influence and diplomacy markers, the MPIT, alliances with minor powers and
// Austria's special actions. Map first, as in TM: a click on a space, a cell of the
// Influence Track or a nationality box of Austria's display lists in its panel the
// actions of that place, each with its cost and, when it cannot be taken, why not.
// The server judges every option with the same validator the action uses (P1), so
// this page decides nothing: it shows the verdict and sends the choice.
//
// Two entry points: renderInfluence (the map's place panel, ie-map.js) and
// influenceRows (the impulse menu, ie-impulse.js).

import { toast } from './toast.js?v=1';

const ESC = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
export const INFLUENCE_KINDS = new Set(['influence_place', 'diplomacy_place', 'influence_remove', 'diplomacy_remove', 'mpit',
  'minor_alliance', 'minor_alliance_remove', 'au_grant_rights', 'au_citizenship', 'au_incorporate']);
const TRACK = { ta: 'Triple Alliance', te: 'Triple Entente', neutral: 'Neutral' };
const ROW_LABEL = {
  influence_place: 'Place influence', diplomacy_place: 'Place diplomacy', influence_remove: 'Remove influence',
  diplomacy_remove: 'Remove diplomacy', mpit: 'MPIT', minor_alliance: 'Minor alliance',
  minor_alliance_remove: 'Remove an alliance', au_grant_rights: 'Grant Rights', au_citizenship: 'Expand Citizenship',
  au_incorporate: 'Incorporate',
};
const cap = (s) => (s === 'uk' ? 'UK' : String(s || '').charAt(0).toUpperCase() + String(s || '').slice(1));
const warnText = (o) => (o.warn || []).map(w => w.msg || w).join('\n');

let _busy = false;
const _cache = new Map();          // key -> place menu (a re-render of the panel does not ask again)

async function send(api, gameId, faction, o, reload) {
  if (_busy) return;
  _busy = true;
  try {
    const out = await api.ieAction(gameId, o.kind, o.args, faction);
    const w = (out && out.warnings) || [];
    toast(w.length ? '⚠ ' + w.join(' · ') : (out && out.text ? cap(out.text) : o.label), w.length ? 'notice' : 'info');
    _cache.clear();
    await reload();
  } catch (e) {
    toast('Not done: ' + e.message, 'error');
  } finally { _busy = false; }
}

// One option as a button: its cost, ⚠ with its warnings, disabled with its reason.
function button(o, text) {
  const t = text || o.label;
  const warn = warnText(o);
  return `<button class="${o.ok ? 'btn-secondary' : 'btn-ghost'} btn-sm${o.ok && warn ? ' is-warn' : ''}" data-inf="${ESC(JSON.stringify([o.kind, o.args]))}"
    ${o.ok ? '' : 'disabled'} title="${ESC(o.ok ? (warn || `${o.cp} CP`) : o.why)}">${o.ok && warn ? '⚠ ' : ''}${ESC(t)} · ${ESC(o.cp)} CP</button>`;
}

function placeHtml(menu) {
  const opts = menu.options || [];
  if (!opts.length) return '';
  const head = `<span class="tm-lbl">🕊 Influence</span><span class="text-muted text-xs">${menu.left != null ? `${ESC(menu.left)} CP left in your impulse` : 'not your impulse'}</span>`;
  let h = '';
  const mpit = opts.filter(o => o.kind === 'mpit');
  if (mpit.length) {
    const tracks = [...new Set(mpit.map(o => o.args.track))];
    tracks.forEach(k => {
      const row = mpit.filter(o => o.args.track === k).sort((a, b) => a.args.cp - b.args.cp);
      const who = row[0].args.target === menu.power ? 'your' : `${cap(row[0].args.target)}'s`;
      h += `<div class="tm-row text-xs"><span>+ ${ESC(who)} ${ESC(TRACK[k] || k)} influence</span><span class="tm-acts">${row.map(o => button(o, `+${o.args.cp}`)).join('')}</span></div>`;
    });
  }
  opts.filter(o => o.kind !== 'mpit').forEach(o => {
    h += `<div class="tm-row text-xs"><span>${ESC(o.label)}</span><span class="tm-acts">${button(o, ROW_LABEL[o.kind] || o.kind)}</span>
      ${o.ok ? ((o.warn || []).length ? `<span class="text-muted" style="flex-basis:100%">⚠ ${ESC(warnText(o))}</span>` : '')
    : `<span class="text-muted" style="flex-basis:100%">${ESC(o.why)}</span>`}</div>`;
  });
  const any = opts.some(o => o.ok);
  // nothing possible now: folded, with the first reason
  return any ? `<div class="ie-inf"><div class="tm-row">${head}</div>${h}</div>`
    : `<details class="ie-inf"><summary class="text-xs text-muted">🕊 Influence actions here: not now (${ESC(opts[0].why)})</summary>${h}</details>`;
}

function wire(host, api, gameId, faction, opts, reload) {
  host.querySelectorAll('[data-inf]').forEach(b => b.addEventListener('click', (ev) => {
    ev.preventDefault();
    const [kind, args] = JSON.parse(b.dataset.inf);
    const o = opts.find(x => x.kind === kind && JSON.stringify(x.args) === JSON.stringify(args));
    if (o) send(api, gameId, faction, o, reload);
  }));
}

// The influence part of the one place panel (ie-place.js): what may be done now, as buttons
// (the MPIT as one row per track, +1 to +4), and what may not, with why.
// menu: the answer of GET /ie/place/menu (or the "influence" part of /ie/place/actions).
export function influencePart(menu, env) {
  const opts = (menu && menu.on && menu.options) || [];
  const ok = opts.filter(o => o.ok);
  let h = '';
  const mpit = ok.filter(o => o.kind === 'mpit');
  [...new Set(mpit.map(o => o.args.track))].forEach(k => {
    const row = mpit.filter(o => o.args.track === k).sort((a, b) => a.args.cp - b.args.cp);
    const who = row[0].args.target === menu.power ? 'your' : `${cap(row[0].args.target)}'s`;
    h += `<span class="ie-inf-mpit"><span class="text-xs">+ ${ESC(who)} ${ESC(TRACK[k] || k)} influence</span>${row.map(o => button(o, `+${o.args.cp}`)).join('')}</span>`;
  });
  ok.filter(o => o.kind !== 'mpit').forEach(o => { h += button(o); });
  // the MPIT refused: one line per track, not four
  const seen = new Set();
  const no = opts.filter(o => !o.ok).filter(o => {
    if (o.kind !== 'mpit') return true;
    const k = `${o.args.target}|${o.args.track}`;
    if (seen.has(k)) return false;
    seen.add(k); return true;
  }).map(o => ({ label: o.kind === 'mpit' ? `${ROW_LABEL.mpit}: ${cap(o.args.target)}, ${TRACK[o.args.track] || o.args.track}` : o.label,
    cp: o.kind === 'mpit' ? '1–4' : o.cp, why: o.why }));
  return {
    ok: ok.length,
    html: h ? `<div class="ie-inf-slot">${h}</div>` : '',
    warn: [...new Set(ok.flatMap(o => (o.warn || []).map(w => w.msg || w)))],
    no,
    wire(el) {
      const host = el.querySelector('.ie-inf-slot');
      if (host) wire(host, env.api, env.game.id, env.faction, opts, env.reload);
    },
  };
}

// The map's place panel: the influence actions of that place (fetched once per state).
export async function renderInfluence(host, { place, game, ctx }) {
  if (!host || !place || !game || ctx.readOnly()) return;
  const faction = ctx.faction();
  const gv = game.game_variables || {};
  if (!gv.ie_seq || !faction || faction === 'moderator') return;
  const key = JSON.stringify([game.id, faction, place, gv.ie_seq, gv.ie_rules || null, gv.ie_effects || null, gv.ie_markers || null]);
  host.dataset.place = place;
  let menu = _cache.get(key);
  if (!menu) {
    try { menu = await ctx.api.iePlaceMenu(game.id, place, faction); } catch (e) { return; }
    if (_cache.size > 40) _cache.clear();
    _cache.set(key, menu);
  }
  if (!host.isConnected || host.dataset.place !== place || !menu || !menu.on) return;
  host.innerHTML = placeHtml(menu);
  wire(host, ctx.api, game.id, faction, menu.options || [], () => ctx.reload());
}

// The impulse menu: one row per kind, its targets in a select (only those the server
// accepts now); the MPIT with a power, a marker and 1 to 4 CP. Returns the row elements
// and the options it took out of the button list.
export function influenceRows(options, act) {
  const mine = options.filter(o => INFLUENCE_KINDS.has(o.kind));
  const rows = [];
  const kinds = [...new Set(mine.map(o => o.kind))];
  for (const kind of kinds) {
    const ok = mine.filter(o => o.kind === kind && o.ok);
    if (!ok.length) continue;
    const row = document.createElement('span');
    row.className = 'ie-inf-row';
    row.style.cssText = 'display:inline-flex;align-items:center;gap:.25rem;border:1px solid var(--border, #ccc);border-radius:4px;padding:0 .25rem';
    const sel = document.createElement('select');
    sel.setAttribute('aria-label', ROW_LABEL[kind]);
    sel.style.maxWidth = '16rem';
    let cpIn = null;
    if (kind === 'mpit') {
      const pairs = [...new Map(ok.map(o => [`${o.args.target}|${o.args.track}`, o])).values()];
      pairs.forEach(o => { const op = document.createElement('option'); op.value = `${o.args.target}|${o.args.track}`; op.textContent = `${cap(o.args.target)}: ${TRACK[o.args.track] || o.args.track}`; sel.appendChild(op); });
      cpIn = document.createElement('select');
      cpIn.setAttribute('aria-label', 'MPIT: CP');
      [1, 2, 3, 4].forEach(n => { const op = document.createElement('option'); op.value = String(n); op.textContent = `+${n}`; cpIn.appendChild(op); });
    } else {
      ok.forEach((o, i) => { const op = document.createElement('option'); op.value = String(i); op.textContent = `${o.label} · ${o.cp} CP${(o.warn || []).length ? ' ⚠' : ''}`; sel.appendChild(op); });
    }
    const pick = () => {
      if (kind !== 'mpit') return ok[+sel.value];
      const [t, k] = sel.value.split('|');
      return mine.find(o => o.kind === 'mpit' && o.args.target === t && o.args.track === k && String(o.args.cp) === cpIn.value);
    };
    const b = document.createElement('button');
    b.className = 'btn-ghost btn-sm';
    b.textContent = ROW_LABEL[kind];
    const sync = () => {
      const o = pick();
      b.disabled = !o || !o.ok;
      b.title = !o ? '' : (o.ok ? (warnText(o) || `${o.cp} CP`) : o.why);
      b.textContent = (o && o.ok && (o.warn || []).length ? '⚠ ' : '') + ROW_LABEL[kind];
    };
    sel.addEventListener('change', sync);
    cpIn?.addEventListener('change', sync);
    b.addEventListener('click', () => { const o = pick(); if (o && o.ok) act(o, o.args); });
    row.append(b, sel);
    if (cpIn) row.append(cpIn);
    sync();
    rows.push(row);
  }
  // what is refused, one line per kind (the map's panel says why for each place)
  const refused = kinds.filter(k => !mine.some(o => o.kind === k && o.ok))
    .map(k => ({ kind: k, label: ROW_LABEL[k], why: mine.find(o => o.kind === k).why }));
  return { rows, taken: new Set(mine), refused };
}
