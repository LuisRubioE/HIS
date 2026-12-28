// TM: the odds of a fight, drawn (the owner, 26 and 27 Dec 2026): not only who wins the dice, but every
// way the place can end up, as a realignment is previewed. The figures are the server's (backend
// castle/games/tm/odds.py and outcomes.py), exact and from what is on the map only.
// o: { name(power or player), me() (the player looking), counters(picks) (the game's own counters) }.
const ESC = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

const TITLE = { battle: 'Odds of the battle', assault: 'Odds of the assault', naval: 'Odds of the naval combat' };

function names(x, o) {
  const ps = x.player ? [x.player] : (x.players || []).length ? x.players : x.powers || [];
  return ESC([...new Set(ps)].map(o.name).filter(Boolean).join(' + '));
}

// How the place ends up, in one line. p: the place; a: the attacker's name, or null when it is the one looking;
// n: the defenders left, when the row has only one figure
const END = {
  taken: (p, a) => a ? `${p} falls to ${a}` : `You take ${p}`,
  taken_not: (p, a) => a ? `${a} wins the assault, but ${p} does not change hands` : `You win the assault, but ${p} does not change hands`,
  hold: (p, a) => a ? `${a} holds ${p}; the defender is eliminated` : `You hold ${p}; the defender is eliminated`,
  hold_left: (p, a) => a ? `${a} holds ${p}; the defender retreats` : `You hold ${p}; the defender retreats`,
  siege_empty: (p) => `${p} under siege, with nobody left inside`,
  siege_left: (p) => `${p} under siege; the defender retreats`,
  siege: (p, _a, n) => n === 1 ? `${p} under siege; 1 defender inside` : n ? `${p} under siege; ${n} defenders inside` : `${p} under siege; the defender goes inside`,
  siege_choice: (p) => `${p} under siege; the defender may go inside or retreat`,
  war_won: () => 'The war is won',
  war_on: () => 'The war goes on',
  war_wiped: (_p, a) => a ? `The war goes on; the units of ${a} there are eliminated` : 'The war goes on; your units there are eliminated',
  relieved: (p) => `The siege of ${p} is broken`,
  relieved_lost: (p, a) => a ? `${a} loses the dice, but the siege of ${p} is broken` : `You lose the dice, but the siege of ${p} is broken`,
  relieved_dead: (p) => `The relief force is eliminated, but the siege of ${p} is broken`,
  relief_on: (p, a) => a ? `${a} wins the dice, but the siege of ${p} goes on` : `You win the dice, but the siege of ${p} goes on`,
  relief_choice: (p) => `The relief force does not win: the siege of ${p} is broken if the units left go inside, and goes on if they retreat`,
  relief_tie: (p) => `Equal hits: the siege of ${p} goes on, and up to 4 units may go inside`,
  relief_back: (p) => `The relief force is beaten back; the siege of ${p} goes on`,
  relief_wiped: (p) => `The relief force is eliminated; the siege of ${p} goes on`,
  sea_sunk: () => 'The enemy fleet is eliminated',
  sea_left: () => 'The enemy fleet retreats',
  sea_back: (_p, a) => a ? `The fleet of ${a} retreats` : 'Your fleet retreats',
  sea_back_sunk: (_p, a) => a ? `The enemy fleet is eliminated, but the fleet of ${a} retreats` : 'The enemy fleet is eliminated, but yours retreats',
  sea_wiped: (_p, a) => a ? `The fleet of ${a} is eliminated` : 'Your fleet is eliminated',
  port_sunk: (p, a) => a ? `The fleet in ${p} is eliminated; that of ${a} leaves the port` : `The fleet in ${p} is eliminated; yours leaves the port`,
  port_on: (p, a) => a ? `The fleet in ${p} stays; that of ${a} leaves the port` : `The fleet in ${p} stays; yours leaves the port`,
  denied: (_p, a) => a ? `${a} wins the dice but must retreat: too few for a siege` : 'You win the dice but must retreat: too few for a siege',
  denied_choice: (_p, a) => a ? `Siege if the defender retreats; if it goes inside, ${a} must retreat` : 'Siege if the defender retreats; if it goes inside, you must retreat',
  beside: (p) => `Both sides stay in ${p}`,
  back_empty: (_p, a) => a ? `The defender is eliminated, but ${a} must retreat` : 'The defender is eliminated, but you must retreat',
  wiped_left: (_p, a) => a ? `The units of ${a} are eliminated; the defender retreats` : 'Your units are eliminated; the defender retreats',
  nobody: (p) => `Nobody is left in ${p}`,
  holds_out: (p) => `${p} holds out; the siege goes on`,
  won_back: (_p, a) => a ? `${a} wins the dice but must retreat: some defenders are left (21.8)` : 'You win the dice but must retreat: some defenders are left (21.8)',
  back: (p, a) => a ? `${a} retreats; the defender holds ${p}` : `You retreat; the defender holds ${p}`,
  wiped: (_p, a) => a ? `The units of ${a} are eliminated` : 'Your units are eliminated',
  wiped_choice: (_p, a) => a ? `Siege if the defender retreats; if it goes inside, the units of ${a} are eliminated` : 'Siege if the defender retreats; if it goes inside, your units are eliminated',
  broken_ally: (p, a) => a ? `The siege by ${a} of ${p} is broken and ${a} must leave; the ally's goes on` : `Your siege of ${p} is broken and you must leave; your ally's goes on`,
  broken: (p, a) => a ? `The siege of ${p} is broken: ${a} must leave` : `The siege of ${p} is broken: you must leave`,
  assault_wiped: (p, a) => a ? `The units of ${a} are eliminated and the siege of ${p} ends` : `Your units are eliminated and the siege of ${p} ends`,
  plague: (p) => `The Plague leaves nobody to reach ${p}`,
  rare: () => 'Anything else',
};
const NOTE = {
  no_way: (all) => all ? 'No legal retreat: whoever is left is eliminated' : 'With no legal retreat, whoever is left is eliminated',
  unfit: () => 'Whoever does not fit inside is eliminated',
};
const TONE = { att: 'up', def: 'down' };
const pctOf = (r, n) => r.pct === 0 ? '&lt;1%' : r.pct === 100 && n > 1 ? '&gt;99%' : `${r.pct}%`;

function outcome(r, x, o, a, n) {
  const p = ESC(o.place(x.space)), left = r.lines || [], one = left.length && !r.less && left.every(l => l.def === left[0].def) ? left[0].def : 0;
  const say = [];
  if ((r.to || []).length === 1) say.push(`Retreat to ${ESC(r.to[0])}`);
  ['att', 'def'].forEach(s => (r.caught?.[s] || []).forEach(l => say.push(l.always ? `${ESC(l.name)} is captured` : `${ESC(l.name)} may be captured`)));
  (r.notes || []).forEach(t => NOTE[t.code] && say.push(NOTE[t.code](t.always)));
  const head = `<div class="tmo-end"><div class="tmo-say">${END[r.code](p, a, one)}</div><div class="tmo-pct">${pctOf(r, n)}</div>${say.map(t => `<div class="tmo-note">${t}</div>`).join('')}
    <div class="tmo-bar" aria-hidden="true"><i style="width:${r.pct}%"></i></div></div>`;
  const u = x.units, line = (l) => `<tr><td>${u.att} → ${l.att}</td><td>${u.def} → ${l.def}</td><td>${l.pct || '&lt;1'}%</td></tr>`;
  const body = r.code === 'rare' ? `<ul class="tmo-rare">${r.parts.map(q => `<li>${END[q.code](p, a, 0)}</li>`).join('')}</ul>`
    : `<table class="tmo-t"><thead><tr><th scope="col">Attacker</th><th scope="col">Defender</th><th scope="col">Chance</th></tr></thead><tbody>${left.map(line).join('')}${
      r.few ? `<tr class="tmo-less"><td colspan="2">Others, each under 1%</td><td>${r.less || '&lt;1'}%</td></tr>` : ''}</tbody></table>`;
  return `<details class="tmo-out ${TONE[r.favours] || 'even'}"><summary>${head}</summary>${body}</details>`;
}

function oneFight(x, o, several, fold, when) {
  const an = names(x.att, o), d = names(x.def, o), mine = x.att.player && x.att.player === o.me(), rows = x.outcomes || [];
  const side = (s, who) => `<tr><th scope="row">${who}</th><td>${s.dice}</td><td>${s.hits}</td><td>${s.loses} <span class="tmo-of">/ ${s.units}</span></td></tr>`;
  const force = (s, who) => `<div class="tmo-force"><div class="tmo-fw">${who}</div><div class="tmo-fc">${o.counters(x.force[s])}</div></div>`;
  const more = [];
  (x.charge || []).filter(v => v.better != null).forEach(v => {
    const dice = `${v.dice.att}\u2060–\u2060${v.dice.def}`;      // word joiners: "5–2" is not broken in two lines
    more.push(v.who.length > 1 ? `<li>If both cavalries charge: better ${v.better}%, worse ${v.worse}% (dice ${dice})</li>`
      : v.who[0] === 'att' ? `<li>If the attacker's cavalry charges: better ${v.better}%, worse ${v.worse}% (dice ${dice})</li>`
      : `<li>If the defender's cavalry charges: better ${v.better}%, worse ${v.worse}% (dice ${dice})</li>`);
  });
  if (x.inside?.better != null) more.push(`<li>If the besieged stay inside: better ${x.inside.better}%, worse ${x.inside.worse}% (${x.inside.dice} dice)</li>`);
  if (x.first) more.push(x.first === 'att' ? '<li>Surprise Attack: the attacker rolls first. The defender is counted as losing the units that cost it least</li>'
    : '<li>Surprise Attack: the defender rolls first. The attacker is counted as losing the units that cost it least</li>');
  if (x.plague) more.push('<li>Plague: the units and leaders lost on leaving are counted, so the dice are an average; the units lost are taken to be those that cost you least (13.1)</li>');
  if (x.joined) more.push('<li>Counted with the other ships of this Naval Move (16.1)</li>');
  // what is possible is never told as 0%, nor what is not certain as 100%
  const has = (t) => rows.some(r => (r.parts || [r]).some(q => (q.favours || '') === t)), sure = (v, t) => v === 0 && has(t) ? '&lt;1' : v === 100 && rows.length > 1 ? '&gt;99' : v;
  const even = Math.max(0, 100 - x.better - x.worse);
  const sum = `<div class="tmo-sum"><div class="tmo-for">${mine ? 'For you' : `For ${an}`}</div><div class="tmo-s up">better ${sure(x.better, 'att')}%</div>${
    even || has('') ? `<div class="tmo-s even">neither ${sure(even, '')}%</div>` : ''}<div class="tmo-s down">worse ${sure(x.worse, 'def')}%</div></div>`;
  const list = `<div class="tmo-outs">${rows.map(r => outcome(r, x, o, mine ? null : an, rows.length)).join('')}</div>`;
  return `<div class="tmo-fight">
    ${several ? `<div class="tmo-vs">${x.place ? `Against ${d} in ${ESC(x.place)}` : `Against ${d}`}</div>` : ''}
    ${sum}${fold ? `<details class="tmo-fold"><summary>Every outcome</summary>${list}</details>` : list}
    ${x.force && when !== 'now' && when !== 'open' ? `<div class="tmo-now"><div class="tmo-nw">Now</div>${force('att', an)}${force('def', d || 'Defender')}</div>` : ''}
    ${more.length ? `<ul class="tmo-more">${more.join('')}</ul>` : ''}
    <details class="tmo-fold"><summary>Dice, hits and losses expected</summary><table class="tmo-t"><thead><tr><td></td><th scope="col">Dice</th><th scope="col">Hits expected</th><th scope="col">Losses expected</th></tr></thead>
      <tbody>${side(x.att, 'Attacker')}${side(x.def, 'Defender')}</tbody></table>
      <div class="tmo-not">${x.kind === 'assault' ? `The assault itself succeeds ${x.win}% of the time.` : x.tie ? `The attacker has more hits ${x.win}% of the time. Equal hits (${x.tie}%) count for the defender.` : `The attacker has more hits ${x.win}% of the time.`}</div></details></div>`;
}

// odds: the server's list (a naval move may meet several fleets); when: 'move' (not made yet),
// 'assault' (not begun yet), 'open' (the attacker is there, the defender may still leave) or 'now' (being resolved);
// fold: the rows folded away under their sum (the battle panel on a phone, where the dice are already above and the answer below; the panel draws both forces itself)
export function fightOddsHtml(odds, o, when, fold = false) {
  const list = (odds || []).filter(x => x.outcomes);
  if (!list.length) return '';
  const not = when === 'move' || when === 'open' ? (list[0].kind === 'naval' ? 'Not counted: interception, avoiding the battle and cards.'
      : 'Not counted: interception, avoiding the battle or withdrawing inside, and cards.')
    : when === 'assault' ? 'Not counted: Response and Combat cards.'
    : 'Not counted: cards still to come. Combat cards already declared are counted.';
  return `<section class="tmo" aria-label="${TITLE[list[0].kind]}"><div class="tmo-h">${TITLE[list[0].kind]}</div>
    ${list.map(x => oneFight(x, o, list.length > 1, fold, when)).join('')}
    ${list.length > 1 ? '<div class="tmo-not">One combat after another: each is counted with the ships there now.</div>' : ''}
    <div class="tmo-not">${not}</div><div class="tmo-not">Open a row to see the units left after the dice; who chooses its losses decides which.</div></section>`;
}
