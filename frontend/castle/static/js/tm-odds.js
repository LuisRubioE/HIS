// TM: the odds of a fight, drawn (the owner, 26 Dec 2026). The figures are the server's
// (backend castle/games/tm/odds.py), exact and from what is on the map only; here they become
// bars and a small table. o: { name(power or player), color(power) }.
const ESC = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

const TITLE = { battle: 'Odds of the battle', assault: 'Odds of the assault', naval: 'Odds of the naval combat' };

function names(x, o) {
  const ps = x.player ? [x.player] : (x.players || []).length ? x.players : x.powers || [];
  return ESC([...new Set(ps)].map(o.name).filter(Boolean).join(' + '));
}
const row = (label, pct, color, cls) => `<div class="tmo-row ${cls}"><div class="tmo-who">${label}</div>
  <div class="tmo-bar" aria-hidden="true"><i style="width:${pct}%;background:${color}"></i></div><div class="tmo-pct">${pct}%</div></div>`;

function oneFight(x, o, several, fold) {
  const a = names(x.att, o), d = names(x.def, o), col = (s) => ESC(o.color((s.powers || [])[0]) || 'var(--steel)');
  const side = (s, who) => `<tr><th scope="row">${who}</th><td>${s.dice}</td><td>${s.hits}</td><td>${s.loses} <span class="tmo-of">/ ${s.units}</span></td></tr>`;
  const more = [];
  const wins = (v) => `<b>${v.win}%</b>`;
  (x.charge || []).forEach(v => {
    const dice = `${v.dice.att}\u2060–\u2060${v.dice.def}`;      // word joiners: "5–2" is not broken in two lines
    more.push(v.who.length > 1 ? `<li>If both cavalries charge, the attacker wins ${wins(v)} of the time (dice ${dice})</li>`
      : v.who[0] === 'att' ? `<li>If the attacker's cavalry charges, the attacker wins ${wins(v)} of the time (dice ${dice})</li>`
      : `<li>If the defender's cavalry charges, the attacker wins ${wins(v)} of the time (dice ${dice})</li>`);
  });
  if (x.inside) more.push(`<li>If the besieged stay inside, the attacker wins ${wins(x.inside)} of the time (${x.inside.dice} dice)</li>`);
  if (x.tie) more.push(`<li>Equal hits (${x.tie}%) are a win for the defender</li>`);
  if (x.first) more.push(x.first === 'att' ? '<li>Surprise Attack: the attacker rolls first. The defender is counted as losing the units that cost it least</li>'
    : '<li>Surprise Attack: the defender rolls first. The attacker is counted as losing the units that cost it least</li>');
  if (x.holds) more.push('<li>These units never retreat: if any of them is left, the attacker must retreat even after winning (21.8)</li>');
  if (x.plague) more.push('<li>Plague: the units and leaders lost on leaving are counted, so the dice are an average; the units lost are taken to be those that cost you least (13.1)</li>');
  if (x.joined) more.push('<li>Counted with the other ships of this Naval Move (16.1)</li>');
  return `<div class="tmo-fight">
    ${several ? `<div class="tmo-vs">${x.place ? `Against ${d} in ${ESC(x.place)}` : `Against ${d}`}</div>` : ''}
    ${x.kind === 'assault' ? row('The assault takes the space', x.win, col(x.att), 'att') + row('The assault fails', 100 - x.win, col(x.def), 'def')
    : row(`${a} wins`, x.win, col(x.att), 'att') + row(`${d || 'The defender'} wins`, 100 - x.win, col(x.def), 'def')}
    ${fold ? '<details class="tmo-fold"><summary>Hits and losses expected</summary>' : ''}<table class="tmo-t"><thead><tr><td></td><th scope="col">Dice</th><th scope="col">Hits expected</th><th scope="col">Losses expected</th></tr></thead>
      <tbody>${side(x.att, 'Attacker')}${side(x.def, 'Defender')}</tbody></table>${fold ? '</details>' : ''}
    ${more.length ? `<ul class="tmo-more">${more.join('')}</ul>` : ''}</div>`;
}

// odds: the server's list (a naval move may meet several fleets); when: 'move' (not made yet),
// 'assault' (not begun yet) or 'now' (being resolved); fold: the table folded away (the battle panel on a
// phone, where the dice are already above and the answer below)
export function fightOddsHtml(odds, o, when, fold = false) {
  const list = odds || [];
  if (!list.length) return '';
  const not = when === 'move' ? (list[0].kind === 'naval' ? 'Not counted: interception, avoiding the battle and cards.'
      : 'Not counted: interception, avoiding the battle or withdrawing inside, and cards.')
    : when === 'assault' ? 'Not counted: Response and Combat cards.'
    : 'Not counted: cards still to come. Combat cards already declared are counted.';
  return `<section class="tmo" aria-label="${TITLE[list[0].kind]}"><div class="tmo-h">${TITLE[list[0].kind]}</div>
    ${list.map(x => oneFight(x, o, list.length > 1, fold)).join('')}
    ${list.length > 1 ? '<div class="tmo-not">One combat after another: each is counted with the ships there now.</div>' : ''}
    <div class="tmo-not">${not}</div></section>`;
}
