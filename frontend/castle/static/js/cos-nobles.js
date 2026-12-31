import { toast } from './toast.js?v=3';
// alert() no longer stops the page: a toast says the same (toast.js)
const alert = (m) => toast(m, 'notice');
// Castles of Sand: the Noble boards' panel (Daniel Hartsig, 30 Dec 2026). Everyone sees
// every power's nobles, the minors' too, with the real cards on them (the noble, its
// Royal or Office, its titles, the events), its entourage and its baggage train; the
// powers without a player have an open hand of faction and title cards.
// The server keeps the cards (castle/games/cos/noble_cards.py); this draws the state and
// sends the operations. cos-map.js draws the slots and the pieces in them.

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
export const MAJORS = ['jerusalem', 'antioch', 'artoquids', 'fatimids', 'byzantium', 'seljuk'];
export const MINOR_LABEL = { aleppo: 'Aleppo', damascus: 'Damascus', danishmends: 'Danishmends', edessa: 'Edessa', hethumids: "Het'umids",
  mosul: 'Mosul', rubenids: 'Rubenids', tripoli: 'Tripoli', vasilids: 'Vasilids' };
export const MINOR_IDS = Object.keys(MINOR_LABEL);
const LABEL = { jerusalem: 'Jerusalem', antioch: 'Antioch', artoquids: 'Artoquids', fatimids: 'Fatimids', byzantium: 'Byzantium',
  seljuk: 'Seljuks', ...MINOR_LABEL, holy: 'Holy Warriors', minors: 'Minor powers' };
const NOBLE_DECKS = { levant: 'Levant', eastern: 'Eastern', southern: 'Southern', western: 'Western' };
const powerOf = (board) => board.slice(7);
export const powerLabel = (p) => LABEL[p] || p;

const isNoble = (deck, name) => deck in NOBLE_DECKS || /^Tony of Falworth/.test(name || '');
/** What a card of the hand is for a noble: noble, faction, title, event (one its text assigns to a noble), or null. */
export function cosCardKind(inst) {
  const c = inst.card || {};
  if (isNoble(inst.deck_type, c.name)) return 'noble';
  if (inst.deck_type === 'faction' || inst.deck_type === 'title') return inst.deck_type;
  return ['main', 'response'].includes(inst.deck_type) && /assign this card|while assigned|Assistance Available/i.test(`${c.name} ${c.description || ''}`) ? 'event' : null;
}
/** A card's short name for a chip: "Faction Head (P+3 S+2 T+1)" → "Head". */
const ROLES = { 'Faction Head': 'Head', 'Faction Heir': 'Heir', 'Faction Regent': 'Regent' };
export const shortCard = (n) => {
  const t = String(n || '').replace(/\s*\([^)]*\)\s*$/, '').replace(/^Holy Title: /, '');
  return ROLES[t] || t;
};
export function totalsOf(nb) {
  if (!nb.base) return null;
  const t = { ...nb.base };
  (nb.mods || []).forEach(m => ['P', 'S', 'T'].forEach(k => { t[k] = (t[k] || 0) + ((m.d || {})[k] || 0); }));
  return t;
}
/** The pieces of a slot, told apart: the units and personalities, the econ, the title's stack marker. */
export function stackOf(pieces, group) {
  const out = { units: 0, econ: 0, };
  pieces.forEach(m => {
    const e = /^econ-(\d+)$/.exec(m.p);
    if (e) out.econ += Number(e[1]);
    else if (group(m.p) !== 'stacks') out.units += 1;
  });
  return out;
}

/** Every noble in play, for a list: [{board, slot, nb}] (the caller's power first). */
export function allNobles(gv, first) {
  const st = gv.cos_nobles || {};
  const boards = Object.keys(st).sort((a, b) => (powerOf(b) === first) - (powerOf(a) === first)
    || MAJORS.includes(powerOf(b)) - MAJORS.includes(powerOf(a)) || a.localeCompare(b));
  return boards.flatMap(board => Object.keys(st[board]).map(Number).sort((a, b) => a - b).map(slot => ({ board, slot, nb: st[board][slot] })));
}
/** "P5  S4  T2": each letter with its number, a wide gap between them (Daniel Hartsig, 30 Dec 2026). */
export const statsText = (t) => (t ? ['P', 'S', 'T'].map(k => k + t[k]).join('\u2003') : '');
const nobleLine = (x) => `${x.slot}. ${shortCard(x.nb.name)} ${statsText(totalsOf(x.nb))}${(x.nb.mods || []).length ? ` · ${x.nb.mods.map(m => shortCard(m.name)).join(', ')}` : ''}`;
export function nobleOptions(gv, first) {
  const by = {};
  allNobles(gv, first).forEach(x => { (by[x.board] ||= []).push(x); });
  return Object.entries(by).map(([b, xs]) => `<optgroup label="${esc(powerLabel(powerOf(b)))}">${xs
    .map(x => `<option value="${b}|${x.slot}">${esc(nobleLine(x))}</option>`).join('')}</optgroup>`).join('');
}
export const boardOptions = (first) => {
  const o = (p) => `<option value="nobles-${p}"${p === first ? ' selected' : ''}>${esc(LABEL[p])}</option>`;
  return `<optgroup label="Major powers">${MAJORS.map(o).join('')}</optgroup><optgroup label="Minor powers">${MINOR_IDS.map(o).join('')}</optgroup>
    <optgroup label="Others">${o('holy')}</optgroup>`;
};

/** The row of boards: every power's, with how many nobles it has in play. */
export function boardChips(gv, tab, shown) {
  const st = gv.cos_nobles || {};
  const chip = (b) => {
    const n = Object.keys(st[b] || {}).length, p = powerOf(b);
    return `<button type="button" class="cos-nob-chip${b === tab ? ' active' : ''}${n ? '' : ' none'}" data-nob-tab="${b}" aria-pressed="${b === tab}">${esc(LABEL[p] || p)}${n ? ` <b>${n}</b>` : ''}</button>`;
  };
  const row = (title, ids) => `<div class="cos-nob-chips"><span class="text-muted text-xs">${title}</span>${ids.map(p => chip(`nobles-${p}`)).join('')}</div>`;
  return row('Major powers', MAJORS) + row('Minor powers', [...MINOR_IDS, ...(shown.includes('nobles-minors') ? ['minors'] : []), 'holy']);
}

/** The panel under a Noble board.
 *  t: { box, tab, gv, ro, hand, me, seated, open:Set, stackAt(slot), free:[slots], go(ops, btn), onOpen(slot, open), ask(title, html, options) } */
export function renderNoblePanel(t) {
  const { box, tab, gv, ro } = t;
  const power = powerOf(tab), st = (gv.cos_nobles || {})[tab] || {};
  const npp = ((gv.cos || {}).npp_hands || {})[power];
  const full = Object.keys(st).map(Number).sort((a, c) => a - c);
  const sign = (n) => (n > 0 ? `+${n}` : `${n}`);
  const gives = (d) => ['P', 'S', 'T'].filter(k => (d || {})[k]).map(k => `${k}${sign(d[k])}`).join(' ');
  const statIn = (pfx, d = {}) => ['P', 'S', 'T'].map(k => `<label class="cos-nob-stat">${k}<input type="number" min="-20" max="20" step="1" data-${pfx}="${k}"${d[k] != null ? ` value="${d[k]}"` : ''}></label>`).join('');
  const hand = (t.hand || []).filter(i => i.state === 'in_hand');
  const mine = [...hand.filter(i => cosCardKind(i) === 'noble'),
    ...(npp || []).filter(c => isNoble(c.deck, c.name)).map(c => ({ id: c.id, card: { name: c.name } }))];
  // what can go onto a noble here: this power's open hand, then the caller's own cards
  const forNoble = [...(npp || []).filter(c => !isNoble(c.deck, c.name)).map(c => ({ id: c.id, name: c.name, from: powerLabel(power) })),
    ...hand.filter(i => ['faction', 'title', 'event'].includes(cosCardKind(i))).map(i => ({ id: i.id, name: i.card.name, from: 'your hand' }))];
  const cardPick = forNoble.length ? `<select data-card><option value="">Put a card on this noble…</option>${forNoble
    .map(c => `<option value="${c.id}">${esc(c.name)} (${esc(c.from)})</option>`).join('')}</select>` : '';
  const noble = (k) => {
    const nb = st[k], tot = totalsOf(nb), s = t.stackAt(k), whose = nb.owner && nb.owner !== power ? powerLabel(nb.owner) : '';
    const cards = (nb.mods || []).map((m, i) => `<li class="cos-nob-card k-${esc(m.kind || 'hand')}">
        <span title="${esc(m.inst ? m.text || m.name : 'Written by hand')}"><strong>${esc(shortCard(m.name))}</strong> <span class="text-muted">${esc(gives(m.d))}</span></span>
        ${ro ? '' : m.inst ? `<select data-off="${i}" aria-label="Take ${esc(shortCard(m.name))} off"><option value="">Take off…</option>${
          m.kind === 'event' ? '<option value="discard">to the discard pile</option>' : `<option value="hand">back to the hand</option>${m.kind === 'title' ? '<option value="deck">back into its deck</option>' : ''}`}</select>`
          : `<button class="btn-ghost btn-xs" data-unmod="${i}" title="Take this off the noble">✕</button>`}</li>`).join('');
    return `<details class="cos-nob" data-slot="${k}"${t.open.has(k) ? ' open' : ''}><summary><strong>${k}. ${esc(shortCard(nb.name))}</strong>
        ${tot ? `<span class="cos-nob-tot" title="${esc(`On the card: ${statsText(nb.base)}`)}">${statsText(tot)}</span>` : '<span class="text-muted">no stats</span>'}
        ${(nb.mods || []).map(m => `<span class="cos-nob-chipcard k-${esc(m.kind || 'hand')}">${esc(shortCard(m.name))}</span>`).join('')}
        ${whose ? `<span class="cos-nob-of">of ${esc(whose)}</span>` : ''}
        <span class="text-muted text-xs cos-nob-stack">Entourage ${s.units} · Baggage train ${s.econ} econ</span></summary>
      <ul class="cos-nob-mods"><li class="cos-nob-card k-noble"><span title="${esc(nb.inst ? nb.name : 'Written by hand')}"><strong>${esc(nb.name)}</strong></span></li>${cards}</ul>
      ${ro ? (nb.note ? `<p class="text-xs">${esc(nb.note)}</p>` : '') : `
      <div class="cos-nob-row">${cardPick}
        <select data-move><option value="">Move this noble, with its cards and stack…</option>${boardOptions('')}</select>
        <button class="btn-ghost btn-sm" data-act="disband" title="The noble's card is shuffled into its deck; its faction and title cards go back to the hand, the others are discarded">Disband</button></div>
      <details class="cos-nob-byhand"><summary class="text-xs">By hand: an injury, a trait, a note</summary>
        <div class="cos-nob-row"><input type="text" maxlength="80" placeholder="Injury" data-mod-name aria-label="What changes this noble">
          ${statIn('mod')}<button class="btn-ghost btn-sm" data-act="mod">Add</button></div>
        ${(nb.mods || []).map((m, i) => (m.kind === 'event' ? `<div class="cos-nob-row" data-adj-row="${i}"><span class="text-xs">What ${esc(shortCard(m.name))} gives this noble</span>${statIn('adj', m.d)}<button class="btn-ghost btn-sm" data-act="adjust">Save</button></div>` : '')).join('')}
        <div class="cos-nob-row"><input type="text" maxlength="160" placeholder="Note" value="${esc(nb.note || '')}" data-note aria-label="Note">
          <button class="btn-ghost btn-sm" data-act="note">Save note</button></div></details>`}
    </details>`;
  };
  const openHand = npp ? `<div class="cos-nob-hand"><strong>${esc(powerLabel(power))}'s hand</strong> <span class="text-muted text-xs">open: no player holds this power, and anyone may play for it</span>
      <div class="cos-nob-handcards">${npp.map(c => `<span class="cos-nob-chipcard k-${c.deck === 'title' ? 'title' : /^Faction/.test(c.name) ? 'royal' : 'office'}" title="${esc(c.text || c.name)}">${esc(c.name)}${
        !ro && c.deck === 'title' ? ` <button class="btn-ghost btn-xs" data-return="${c.id}" title="Back into the Titles deck">✕</button>` : ''}</span>`).join('') || '<span class="text-muted text-xs">No card.</span>'}</div>
      ${ro ? '' : `<div class="cos-nob-row"><button class="btn-ghost btn-sm" data-draw="title">Draw a title for ${esc(powerLabel(power))}</button>
        ${hand.some(i => i.deck_type === 'title') ? `<select data-give><option value="">Give it a title of yours…</option>${hand.filter(i => i.deck_type === 'title').map(i => `<option value="${i.id}">${esc(i.card.name)}</option>`).join('')}</select>` : ''}</div>`}</div>` : '';
  const bring = ro || !t.free.length ? '' : `<div class="cos-nob-row cos-nob-new"><strong>A noble for ${esc(powerLabel(power))}</strong>
      ${mine.map(i => `<button class="btn-primary btn-sm" data-play="${i.id}">Play ${esc(i.card.name)}</button>`).join('')}
      <span class="cos-nob-draw"><select data-draw-deck aria-label="Which deck">${Object.entries(NOBLE_DECKS).map(([k, l]) => `<option value="${k}">${l}</option>`).join('')}</select>
      <button class="btn-ghost btn-sm" data-draw="noble">Draw one straight into a slot</button></span></div>`;
  const none = !Object.values(gv.cos_nobles || {}).some(b => Object.keys(b).length);
  box.innerHTML = `<div class="cos-nobles">
    ${none && !ro ? '<div class="cos-nob-row"><button class="btn-primary btn-sm" data-act="setup">Set up the nobles of 1110</button><span class="text-muted text-xs">Each noble with its cards, units and econ, as in the Tabletop Simulator module.</span></div>' : ''}
    ${openHand}${bring}
    ${full.map(noble).join('') || '<p class="text-muted text-xs">No noble on this board yet.</p>'}
    ${ro ? '' : `<p class="text-muted text-xs">Drag units and personalities into a noble's slot for the entourage, and econ for the baggage train; from the map, choose the piece and send it here.
      The 9th copy of a stack marker marks the noble that holds that title.</p>
      ${t.free.length ? `<details class="cos-nob-byhand"><summary class="text-xs">Write a noble by hand, without its card</summary><div class="cos-nob-row">
        <select data-new-slot aria-label="Slot">${t.free.map(k => `<option value="${k}">slot ${k}</option>`).join('')}</select>
        <input type="text" maxlength="80" placeholder="Eastern Noble (P7 S5 T2)" data-new-name aria-label="The noble's name and stats">
        ${statIn('new')}<button class="btn-ghost btn-sm" data-act="seat">Seat</button></div></details>` : ''}`}
  </div>`;
  box.querySelectorAll('details.cos-nob').forEach(d => d.addEventListener('toggle', () => t.onOpen(Number(d.dataset.slot), d.open)));
  if (ro) return;
  const stats = (root, pfx) => {
    const v = {}; let any = false;
    root.querySelectorAll(`[data-${pfx}]`).forEach(i => { if (i.value !== '') { v[i.dataset[pfx]] = Math.trunc(Number(i.value)); any = true; } });
    return any ? v : null;
  };
  const one = (sel, fn) => { const e = box.querySelector(sel); if (e) fn(e); };
  one('[data-act=setup]', b => { b.onclick = () => t.go([{ op: 'setup' }], b); });
  one('[data-act=seat]', b => { b.onclick = () => {
    const row = b.closest('.cos-nob-row'), name = row.querySelector('[data-new-name]').value.trim();
    if (!name) { alert('Name the noble.'); return; }
    t.go([{ op: 'seat', board: tab, slot: Number(row.querySelector('[data-new-slot]').value), name, stats: stats(row, 'new') }], b);
  }; });
  box.querySelectorAll('[data-play]').forEach(b => { b.onclick = async () => {
    const i = mine.find(x => x.id === Number(b.dataset.play)), pay = await payAsk(t, i, `${powerLabel(power)}: ${i.card.name}`);
    if (pay != null) t.go([{ op: 'play', card: i.id, board: tab, pay }], b);
  }; });
  one('[data-draw=noble]', b => { b.onclick = () => t.go([{ op: 'draw', deck: box.querySelector('[data-draw-deck]').value, board: tab }], b); });
  one('[data-draw=title]', b => { b.onclick = () => t.go([{ op: 'draw', deck: 'title', board: tab }], b); });
  one('[data-give]', s => { s.onchange = () => { if (s.value) t.go([{ op: 'give', card: Number(s.value), power }], s); }; });
  box.querySelectorAll('[data-return]').forEach(b => { b.onclick = () => t.go([{ op: 'return', card: Number(b.dataset.return) }], b); });
  box.querySelectorAll('details.cos-nob').forEach(d => {
    const slot = Number(d.dataset.slot), base = { board: tab, slot }, nb = st[slot];
    const a = (n) => d.querySelector(`[data-act=${n}]`);
    d.querySelectorAll('[data-off]').forEach(s => { s.onchange = () => {
      if (s.value) t.go([{ op: 'take', ...base, k: Number(s.dataset.off), to: s.value === 'hand' ? null : s.value }], s);
    }; });
    d.querySelectorAll('[data-unmod]').forEach(x => { x.onclick = () => t.go([{ op: 'unmod', ...base, k: Number(x.dataset.unmod) }], x); });
    const card = d.querySelector('[data-card]');
    if (card) card.onchange = async () => {
      if (!card.value) return;
      const i = hand.find(x => x.id === Number(card.value));
      const pay = i ? await payAsk(t, i, `${i.card.name} on ${shortCard(nb.name)}`) : false;
      if (pay == null) { card.value = ''; return; }
      t.go([{ op: 'play', card: Number(card.value), ...base, pay }], card);
    };
    const mv = d.querySelector('[data-move]');
    mv.onchange = () => { if (mv.value) t.go([{ op: 'move', ...base, to_board: mv.value }], mv); };
    a('mod').onclick = () => {
      const name = d.querySelector('[data-mod-name]').value.trim();
      if (!name) { alert('Say what changes the noble.'); return; }
      t.go([{ op: 'mod', ...base, name, d: stats(d, 'mod') }], a('mod'));
    };
    d.querySelectorAll('[data-adj-row]').forEach(r => { r.querySelector('button').onclick = () => {
      const v = { P: 0, S: 0, T: 0 };
      r.querySelectorAll('input').forEach(i => { v[i.dataset.adj] = Math.trunc(Number(i.value) || 0); });
      t.go([{ op: 'adjust', ...base, k: Number(r.dataset.adjRow), d: v }], r.querySelector('button'));
    }; });
    a('note').onclick = () => t.go([{ op: 'note', ...base, note: d.querySelector('[data-note]').value }], a('note'));
    a('disband').onclick = async () => {
      const ok = await t.ask(`Disband ${shortCard(nb.name)}?`, nb.inst
        ? '<p>The noble\'s card is shuffled into its deck. Its faction and title cards go back to their owner\'s hand; its other cards are discarded. Its units and econ stay in the slot, to place by hand.</p>'
        : '<p>The noble leaves the slot, and any card on it goes back. Its pieces stay there, to place by hand.</p>', [{ label: 'Disband', value: 'yes', primary: true }]);
      if (ok === 'yes') t.go([{ op: 'disband', ...base }], a('disband'));
    };
  });
}

/** Playing a card of the hand that costs CP: pay them now? true, false, or null (cancelled). */
async function payAsk(t, inst, title) {
  const cost = -Math.min(0, inst.card.ops_value || 0);
  if (!cost) return false;
  const cp = ((t.gv.cos || {}).cp || {})[t.me] ?? 0;
  const v = await t.ask(title, `<p>This card costs ${cost} CP. You have ${cp}.</p>`, [
    ...(cp >= cost ? [{ label: `Play and pay ${cost} CP`, value: 'pay', primary: true }] : []),
    { label: 'Play without paying', value: 'free', primary: cp < cost }]);
  return v == null ? null : v === 'pay';
}

/** From the hand: which noble (or which power's board) the card goes to. */
export async function cosPlayFromHand(inst, game, ctx) {
  const gv = game.game_variables || {}, me = ctx.faction(), kind = cosCardKind(inst);
  const opts = kind === 'noble' ? boardOptions(me) : nobleOptions(gv, me);
  if (!opts) { alert('No noble is in play yet.'); return false; }
  const cost = inst.state === 'in_play' ? 0 : -Math.min(0, inst.card.ops_value || 0), cp = ((gv.cos || {}).cp || {})[me] ?? 0;
  const asked = ctx.ask(kind === 'noble' ? 'Which Noble board?' : `${inst.card.name}: on which noble?`,
    `<select id="cos-nob-to" style="max-width:100%">${opts}</select>${cost ? `<p style="margin-top:.5rem"><label><input type="checkbox" id="cos-nob-pay"${cp >= cost ? ' checked' : ' disabled'}> Pay its ${cost} CP now (you have ${cp})</label></p>` : ''}`,
    [{ label: 'Play it', value: 'yes', primary: true }]);
  const to = document.getElementById('cos-nob-to'), pay = document.getElementById('cos-nob-pay');
  if (await asked !== 'yes') return false;
  const [board, slot] = to.value.split('|');
  try {
    const r = await ctx.api.cosNobles(game.id, [{ op: 'play', card: inst.id, board, ...(slot ? { slot: Number(slot) } : {}), pay: !!(pay && pay.checked) }], me);
    if (r.refused && r.refused.length) { alert(r.refused.join('\n')); return false; }
  } catch (e) { alert(e.message || e); return false; }
  ctx.reload();
  return true;
}
