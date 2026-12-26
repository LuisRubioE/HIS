// The journal of TM and IE (frontend/castle/static/js/tm-journal.js), without a browser: the runs
// of housekeeping lines and "Since your last visit".
const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const load = () => import(pathToFileURL(path.join(__dirname, '../../frontend/castle/static/js/tm-journal.js')));

let seq = 0;
const line = (action_type, action_data = {}, turn_number = 2) => ({ sequence_number: ++seq, action_type, action_data, turn_number });
const times = (n, f) => Array.from({ length: n }, (_, i) => f(i));

test('a run of housekeeping lines is one line; two of them, or an undone one, are not', async () => {
  const { foldRuns } = await load();
  const deck = times(4, i => line('card_entered_deck', { card_name: `C${i}` }));
  const out = foldRuns([...deck, line('deck_reshuffled'), line('message', { text: 'hi' }), ...times(2, () => line('home_card_dealt'))]);
  assert.deepEqual(out.map(x => x.label || x.action_type), ['4 cards entered the deck, reshuffled', 'message', 'home_card_dealt', 'home_card_dealt']);
  assert.equal(out[0].lines.length, 5);
  const undone = foldRuns(deck, { isStruck: s => s === deck[1].sequence_number });
  assert.deepEqual(undone.map(x => x.action_type), times(4, () => 'card_entered_deck'));
});

test('interceptions tried are never folded away', async () => {
  const { foldRuns } = await load();
  const no = () => line('tm_engage_intercept', { tried: false }), yes = line('tm_engage_intercept', { tried: true });
  assert.deepEqual(foldRuns([no(), no(), no(), yes, no()]).map(x => x.label || x.action_data.tried), ['3 chances to intercept not taken', true, false]);
});

test('since your last visit: my losses first, each power, the VP; nothing when nothing is new', async () => {
  const { tmDigest, groupTmJournal } = await load();
  const old = [line('turn_started'), line('play_ops', { faction: 'portugal', card_name: 'Old', card_type: 'main' })];
  const from = seq;
  const news = [
    line('tm_impulse_done', { faction: 'portugal', next: 'spain' }),
    line('play_ops', { faction: 'spain', card_name: 'Crown of Aragon', card_type: 'main', ops_used: 5 }),
    line('tm_assault_start', { id: 14, player: 'spain', place: 'Toro' }),
    line('tm_engage_losses', { id: 14, player: 'portugal', place: 'Toro', lost: '1R Beltranejos' }),
    line('tm_assault_result', { id: 14, place: 'Toro', success: true, control: 'Castile', captured: ['Pacheco'] }),
    line('tm_vp_from_map', { vp: { spain: 16, portugal: 14 }, old_vp: { spain: 15, portugal: 15 } }),
    line('tm_vp_from_map', { vp: { spain: 17 }, old_vp: { spain: 16 } }),
  ];
  const all = [...old, ...news], groups = groupTmJournal(all), isNew = e => e.sequence_number > from;
  const mine = tmDigest(all, groups, { isNew, me: 'portugal' });
  assert.deepEqual(mine.mine, ['You lost 1R Beltranejos in Toro', 'You lost Toro to Spain, and Pacheco with it', 'You lost 1 VP']);
  assert.deepEqual([mine.impulses, mine.battles, mine.taken], [1, 1, 1]);
  assert.deepEqual(mine.vp, [{ faction: 'spain', from: 15, to: 17 }, { faction: 'portugal', from: 15, to: 14 }]);
  const other = tmDigest(all, groups, { isNew, me: 'france' });
  assert.deepEqual(other.mine, []);
  assert.deepEqual(other.powers.map(p => [p.faction, p.cards.map(c => c.action_data.card_name), p.items]), [['spain', ['Crown of Aragon'], ['takes Toro from Portugal']]]);
  assert.equal(tmDigest(all, groups, { isNew: () => false, me: 'portugal' }), null);
  // what the moderator undid is not news
  assert.equal(tmDigest(all, groups, { isNew, me: 'portugal', isStruck: s => s > from }), null);
});
