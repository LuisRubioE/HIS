// The cards' names and texts (the catalogues in the code), a line at a time; the powers; the names of a
// board's tracks, panels and aids. The names of places are not here (they stay as printed on the map), but IE's:
// in Chinese the printed name follows the Chinese one, and "New {0}" or "West {0}" must not take them apart.
'use strict';
const fs = require('fs'), path = require('path');
const line = s => s.replace(/[\s\u00a0]+/g, ' ').trim();
function csv(t) {
  const rows = [[]]; let q = false, c = '';
  for (let i = 0; i < t.length; i++) {
    const x = t[i];
    if (q) { if (x === '"') { if (t[i + 1] === '"') { c += x; i++; } else q = false; } else c += x; }
    else if (x === '"') q = true; else if (x === ',') { rows.at(-1).push(c); c = ''; }
    else if (x === '\n') { rows.at(-1).push(c.replace(/\r$/, '')); c = ''; rows.push([]); } else c += x;
  }
  if (c || rows.at(-1).length) rows.at(-1).push(c); else rows.pop();
  const h = rows.shift(); return rows.map(r => Object.fromEntries(h.map((k, i) => [k, r[i] || ''])));
}
module.exports = (ROOT, add) => {
  const dir = path.join(ROOT, 'backend/app/castle/games');
  const cards = { 'cards-tm': JSON.parse(fs.readFileSync(dir + '/tm/catalog.json')), 'cards-ie': JSON.parse(fs.readFileSync(dir + '/ie/catalog.json')),
    'cards-cos': csv(fs.readFileSync(dir + '/cos/cards.csv', 'utf8').replace(/^\uFEFF/, '')) };
  for (const [sc, list] of Object.entries(cards)) for (const c of list)
    for (const s of [c.name, ...(c.description || '').split('\n'), c.home_card_condition || '', c.available_condition || ''].map(line)) if (/[A-Za-z]{2}/.test(s)) add(sc, s, sc);
  // (the pages also write a power in capitals: i18n.js finds those from these)
  for (const p of 'Ottoman,Hapsburg,Spain,England,France,HRE,Papacy,Protestant,Muslim,Portugal,Germany,UK,Austria,Russia,Byzantium,Seljuk,Normandy,Jerusalem,Antioch,Artoquids,Fatimids,Moderator,Observer,Nobody,the UK,the Ottomans,Latin,Sunni,Shia,Orthodox,(you),clear,difficult,severe,surrenders,liberate,chosen,{0} and {1},{0} or {1},{0}\'s,{0} ENVIRONMENT · not the live site'.split(',')) add('castle', p, 'powers');
  for (const p of ['{0} player', '{0} players', '{0} game', '{0} games']) add('site', p, 'counts');
  // the server joins these two halves (games/ie/build.py: verb + text)
  for (const v of 'Recruit,recruited,Rebuild,rebuilt,Raise,raised,Build,built,Refit,refitted,Upgrade,upgraded,Move,moved'.split(',')) add('ie', v + ' {0}', 'verbs');
  for (const p of ['Card draw', 'naval units of yours eliminated', 'cards drawn at random from your hand', 'VP for the pirate', 'Military Orders removed', 'resources from your settlements', 'Leaders who go inside (any number, with units or alone):', 'the Muslim player', '{0} by sea', 'Málaga or Almería', '{0}: {1} cavalry {2}', '{0}: {1} regulars {2}']) add('tm', p, 'tm');
  // a removed or placed counter: "2 Castile regulars"
  for (const u of ['regulars', 'militia', 'cavalry', 'artillery']) add('tm', `{0} {1} ${u}`, 'tm');
  // the leaders, whose names stand in the holes of "{0} to {1}"; an influence line's minor powers
  const tm = JSON.parse(fs.readFileSync(path.join(ROOT, 'frontend/castle/static/data/tm-board.json')));
  for (const l of tm.leaders) add('tm', line(l.name), 'tm');
  for (const p of ['strategic', 'End of the move', 'regular in {0}', 'cavalry in {0}', 'militia in {0}', '{0} Nasrids infantry ({1})', 'zone {0}', 'eliminated: <1>{0}</1>', 'captured: {0}', 'removed: {0}', 'Ocean Zone {0} explored ({1} → {2})', 'A. Carrillo leaves', 'A. Abdallah leaves',
    ...['regular', 'militias', 'militia', 'cavalry'].flatMap(u => [`{0} ${u} placed`, `{0} ${u} placed ({1} lost: none left in the pool)`]), ...['Muslim', 'Spain', 'Portugal', 'France'].map(x => `${x} {0}+{1}={2}`)]) add('tm', p, 'tm');
  for (const p of ['{0} of {1} ready', 'the rest of the game', 'rest of the game', 'the next', 'played', 'for {0} CP', 'this turn', 'turn {0} and the next', 'this turn and the next', 'new = {0}']) add('ie', p, 'ie');
  add('castle', 'discarded', 'castle');
  // the decks' own names, as the card lists show them
  for (const p of ['ottoman', 'hapsburg', 'england', 'france', 'papacy', 'protestant', 'hre', 'spain', 'portugal', 'muslim', 'germany', 'uk', 'austria', 'russia']) add('castle', p + ' home', 'castle');
  for (const p of ['levant', 'eastern', 'southern', 'western']) add('cos', p, 'cos');
  add('castle', 'Year {0}', 'castle');
  for (const p of ['choose {0}', 'Offer a white peace', 'pacified: {0}', 'its ally marker placed in {0}', '{0} influence in {1}', 'redeployed {0} from {1} to {2}', 'moved by sea {0} from {1} to {2}',
    'added {0} to its own {1} influence on the MPIT ({2} → {3})', '{0}; World Tension {1} → {2} (13.3)', 'order', 'influence', 'build', 'move', 'war', 'enforce', 'off']) add('ie', p, 'ie');
  for (const p of ['{0}-sided', 'Detail', 'warn', 'owner', 'culture', 'Industrialization CP this turn', 'TEST ENVIRONMENT']) add('castle', p, 'castle');
  for (const p of ['half Main Event CP', 'double Main Event CP']) add('cos', p, 'cos');
  // what the page and the server put together a piece at a time: the journal's headers (tm-journal.js impulseSummary), the lines
  // a power's name is cut from, the dice tray's labels (tm-dice.js rollLabel), the words of a space's card (ie-map.js)
  for (const p of [
    "activated automatically — {0}", "spends {0} CP", "ends its impulse", "declares war", "deploys {0}", "passes", "passes this impulse", "also", "also {0}", "passes · also {0}", "for {0} CP, then passes (empty hand)", "as an event", "as an event (+{0} CP)",
    "as an event (+{0} CP), then passes (empty hand)", ", then passes (empty hand)", "Impulse over", "Impulse over: {0} CP unspent", "The impulse is still going",
    "{0} of {1} lines shown at this level", "Show earlier: Turns {0}–{1}", "Show earlier: Turn {0}", "Hide Turns {0}–{1}", "Hide Turn {0}", "Detail of the journal",
    "Zoom in", "Zoom out", "Reset view", "Full screen", "face-down", "was played as event", "{0} received HC:", "{0} played event:", "{0} played as ops:",
    "{0} played MANDATORY event & ops:", "This game's dice are sealed (seal", "The game was reopened: its new dice are sealed (seal",
    "). The seed will be revealed when the game ends, so anyone can check every roll.", "took {0} ({1}).", "Turn {0}'s negotiation (until the players are Ready):",
    "Your impulse: {0} ({1})", "{0} (full strength)", "full strength", "key", "capital", "subcapital", "territory", "territorial key", "naval base", "special space",
    "the End Phase (20.9)", "[at the turn advance: ties by a die]", "Alliance Resolution (8.6) for {0} [at the turn advance: ties by a die]: in this order, {1}",
    "[run at the turn advance]", "[by default at the turn advance]", ", 10 or more ahead: two shifts", "{0} more than its units could take", "with them {0}",
    "with them {0} (18.6.2, 18.6.3)",
  ]) add('castle', p, 'castle');
  for (const p of [
    "ended the impulse", "ended the impulse ({0} CP unspent, lost)", "ended the Naval move (15.2.1)", "fights with {0} ({1} CP) (13.7)",
    "{0} fights with {1} ({2} CP) (13.7)", "offered a white peace (15.5)", "let the decisive victory's extra go (18.8)",
    "tries to avoid battle to {0} (19.2): die {1}: {2}", "placed a joint naval operations marker (15.2.2; the joint operation is the table's)",
    "the consequences (minors, markers, bonus impulses) are the table's", "{0} for {1}'s side", "a major victory for {0}'s side", "a normal victory for {0}'s side",
    "a defensive victory for {0}'s side", "a negotiated peace for {0}'s side", "an ally knocked out for {0}'s side",
    "The alliances join (25.2): The Triple Alliance {0}; the Triple Entente {1}; neutral {2}", "holding one, no draw: {0}", "industry {0}", "at least {0}",
    "The VP track differs: the moderator applies the computed VP from the VP tab", "{0} (track {1})", "If the Triple Entente wins now (2.2.2, +1 VP): {0}",
    "{0}: event then its CP (mandatory)", "event then its CP (mandatory)", "{0} (a second International Conference is rolled again)",
    "(a second International Conference is rolled again)", "Balkan States table", "Balkan States table: the threatened state", "Who chooses first: {0}",
    "Land battle {0} → {1}: attacker", "Land battle {0} → {1}: defender", "Naval battle in {0}: attacker", "Naval battle in {0}: defender", "{0} (1 step) in {1}",
    "{0} (2 steps) in {1}", "{0} (1 step)", "Australia and New Zealand", "{0} [HC]", "{0} · {1} war CP", "{0} · {1} war CP · war budget {2}", "{0} occupied by {1} (15.3) · {2} war CP · war budget {3}", "Dreadnought", "10 or more ahead: two shifts", "Industrialization: {0}", "declaration", "losses", "retreat", "advance", "interception", "Power projection", "capped at 2 × {0} naval units", "Alliance Resolution: {0} Triple Entente",
    "Alliance Resolution: {0} Triple Alliance", "Alliance Resolution: {0} Neutrality",
  ]) add('ie', p, 'ie');
  const POWERS = ['Germany', 'the UK', 'France', 'Austria-Hungary', 'Russia', 'the Ottoman Empire', 'Italy'];
  for (const a of POWERS) for (const b of POWERS) if (a !== b) add('ie', `${a}-${b}`, 'ie');        // Truces (16.3)
  add('site', 'God akhbar', 'site');            // the name of an achievement
  // CoS: the mercenaries of 1110 are one long line on the page, put together from this table
  const board = fs.readFileSync(path.join(ROOT, 'backend/app/castle/games/cos/board.py'), 'utf8'), table = /MERCENARIES_1110 = \{([\s\S]*?)\n\}/.exec(board)[1];
  const merc = [...table.matchAll(/"(\w+)": ((?:\s*"[^"]*")+)/g)].map(m => `${m[1]}: ${[...m[2].matchAll(/"([^"]*)"/g)].map(x => x[1]).join('')}`);
  add('cos', `Available mercenaries by theater (the TTS pools are placed on the map; check them against the guide): ${merc.join('; ')}.`, 'cos');
  const web = path.join(ROOT, 'frontend/castle/static/data');
  for (const sc of ['tm', 'ie', 'cos', 'pip']) {
    const b = JSON.parse(fs.readFileSync(`${web}/${sc}-board.json`)), each = x => Array.isArray(x) ? x : Object.values(x || {});
    // the counters, each by its name (CoS: not the codes of its sheets)
    if (sc === 'cos') for (const n of [...each(b.pieces), ...b.groups].map(p => p.n)) { if (!/^[ABC]\d-|^slice/.test(n)) add(sc, n.replace(/\d+/, '{0}'), sc); }
    else for (const p of each(b.pieces)) add(sc, line(p.name), sc);
    if (sc === 'ie') for (const p of [...each(b.spaces), ...each(b.seas)]) add(sc, line(p.name), sc);
    const lists = ['powers', 'aids', 'panels', 'boxes', 'virtualBoxes', 'powerBoards', 'slots'].map(k => each(b[k]));
    for (const it of [...lists.flat(), ...each(b.panels).flatMap(p => each(p && p.slots)), ...each(b.powerBoards).flatMap(p => each(p && p.slots))]) {
      for (const part of it && typeof it.name === 'string' ? line(it.name).split(/: | – /) : []) {      // as i18n.js cuts them
        let n = 0; const s = part.replace(/\d+/g, () => `{${n++}}`); if (/[A-Za-z]{2}/.test(s)) add(sc, s, sc);
      }
    }
  }
};
// Before the files: of two sentences with the same words i18n.js takes the first, and "2 Castile militia" must
// not be read as "{0} militia". One unit and several; and the powers whose name changes beside a noun (nazarí, del Papado)
module.exports.first = add => {
  for (const u of ['regulars', 'militia', 'cavalry', 'siege artillery', 'artillery']) {
    for (const p of ['Nasrids', 'Ottomans', 'North Africa', 'Papacy', 'Moriscos', 'Guanches', 'Beltranejos', '{}'])
      for (const n of ['1', '{0}']) add('tm', `${n} ${p === '{}' ? (n === '1' ? '{0}' : '{1}') : p} ${u}`, 'tm');
  }
  for (const s of ['1 {0} reg', '1 Ottomans reg', ...['regulars', 'militia', 'cavalry', 'siege artillery'].flatMap(u => [`1 {0} ${u} in {1}`, `{0} {1} ${u} in {2}`, `{0} more Nasrids ${u}`, `{0} more North Africa ${u}`, `{0} more {1} ${u}`])]) add('tm', s, 'tm');
};
