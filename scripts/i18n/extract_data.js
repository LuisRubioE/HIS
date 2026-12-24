// The cards' names and texts (the catalogues in the code), a line at a time; the powers; the names of a
// board's tracks, panels and aids. The names of places are not here: they stay as printed on the map.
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
  for (const p of ['Card draw', 'the Muslim player', '{0} by sea']) add('tm', p, 'tm');
  // a removed or placed counter: "2 Castile regulars"
  for (const u of ['regulars', 'militia', 'cavalry', 'artillery']) add('tm', `{0} {1} ${u}`, 'tm');
  for (const p of ['{0} of {1} ready', 'the rest of the game', 'rest of the game', 'the next', 'played', 'for {0} CP', 'this turn', 'turn {0} and the next', 'this turn and the next', 'new = {0}']) add('ie', p, 'ie');
  // the decks' own names, as the card lists show them
  for (const p of ['ottoman', 'hapsburg', 'england', 'france', 'papacy', 'protestant', 'hre', 'spain', 'portugal', 'muslim', 'germany', 'uk', 'austria', 'russia']) add('castle', p + ' home', 'castle');
  for (const p of ['levant', 'eastern', 'southern', 'western']) add('cos', p, 'cos');
  add('castle', 'Year {0}', 'castle');
  for (const p of ['choose {0}', 'Offer a white peace', 'pacified: {0}', 'its ally marker placed in {0}', '{0} influence in {1}', 'redeployed {0} from {1} to {2}', 'moved by sea {0} from {1} to {2}',
    'added {0} to its own {1} influence on the MPIT ({2} → {3})', '{0}; World Tension {1} → {2} (13.3)', 'order', 'influence', 'build', 'move', 'war', 'enforce', 'off']) add('ie', p, 'ie');
  for (const p of ['{0}-sided', 'Detail', 'warn', 'owner', 'culture', 'Industrialization CP this turn', 'TEST ENVIRONMENT']) add('castle', p, 'castle');
  for (const p of ['half Main Event CP', 'double Main Event CP']) add('cos', p, 'cos');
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
    const lists = ['powers', 'aids', 'panels', 'boxes', 'virtualBoxes', 'powerBoards', 'slots'].map(k => each(b[k]));
    for (const it of [...lists.flat(), ...each(b.panels).flatMap(p => each(p && p.slots)), ...each(b.powerBoards).flatMap(p => each(p && p.slots))]) {
      for (const part of it && typeof it.name === 'string' ? line(it.name).split(/: | – /) : []) {      // as i18n.js cuts them
        let n = 0; const s = part.replace(/\d+/g, () => `{${n++}}`); if (/[A-Za-z]{2}/.test(s)) add(sc, s, sc);
      }
    }
  }
};
