// What is shown on the map of the others' plays (play-anim.js, beatsOf): from the journal's lines alone.
const { test } = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const load = () => import(path.join(__dirname, '../../frontend/castle/static/js/play-anim.js'));
let n = 0;
const line = (action_type, action_data) => ({ sequence_number: ++n, action_type, action_data });

test('the counters a line names', async () => {
  const { unitsOf } = await load();
  assert.deepEqual(unitsOf('4R Castile + 1NS Portugal (1 stay) + 3corsair North Africa + Gran Capitán'),
    [{ n: 4, unit: 'R', power: 'Castile' }, { n: 1, unit: 'NS', power: 'Portugal' }, { n: 3, unit: 'corsair', power: 'North Africa' }, { name: 'Gran Capitán' }]);
  assert.deepEqual(unitsOf(['2R Nasrids', '2C Nasrids']).map(u => u.unit), ['R', 'C']);
  assert.deepEqual(unitsOf(null), []);
});

test('TM: a card, a march, a battle: in order, each with its place', async () => {
  const { beatsOf } = await load();
  const b = beatsOf('tm', [
    line('play_ops', { card_natural_id: 'TM-030', faction: 'spain' }),
    line('tm_move', { from: 'toledo', to: 'segovia', parts: ['2R Castile'] }),
    line('tm_engage_start', { id: 7, mover: 'spain', from: 'Segovia', to: 'Toro', what: '4R Castile + Isabella' }),
    line('tm_engage_intercept', { id: 7, space: 'Zamora', tried: false }),
    line('tm_engage_avoid', { id: 7, player: 'portugal', tried: true, dice: [3, 6], total: 9, success: true, what: '2R Portugal', to: 'Zamora' }),
    line('tm_battle_roll', { id: 7, place: 'Toro', attacker: { dice: [6, 5, 1], hits: 2 }, defender: { dice: [], hits: 0 } }),
    line('tm_battle_result', { id: 7, winner: 'att' }),
    line('tm_engage_losses', { id: 7, place: 'Toro', lost: '1R Portugal' }),
    line('tm_engage_end', { id: 7, result: 'battle' }),
  ]);
  assert.deepEqual(b.map(x => x.t), ['card', 'move', 'move', 'dice', 'move', 'dice', 'mark', 'mark']);
  assert.deepEqual([b[2].from, b[2].to, b[2].units.length], ['Segovia', 'Toro', 2]);
  assert.deepEqual([b[4].from, b[4].to], ['Toro', 'Zamora'], 'who avoids leaves the place of the fight');
  assert.deepEqual([b[5].rows.length, b[5].rows[0].hits], [1, 2], 'no dice, no row');
  assert.deepEqual([b[6].at, b[6].tone], [['Toro'], 'att'], 'the place of a result comes from its fight');
  assert.equal(b[7].tone, 'lost');
});

test('several builds are one look; a long play keeps its card and its end', async () => {
  const { beatsOf } = await load();
  const build = (w) => line('tm_action', { action: 'regular', where: w, faction: 'spain' });
  const b = beatsOf('tm', [build('Toledo'), build('Segovia'), build('Toro')]);
  assert.deepEqual([b.length, b[0].more.length], [1, 2]);
  const long = beatsOf('tm', [line('play_ops', {}), ...Array.from({ length: 30 }, (_, i) => line('tm_move', { from: 'a', to: `p${i}`, parts: [] }))], { max: 6 });
  assert.deepEqual([long.length, long[0].t, long[5].to], [6, 'card', 'p29']);
});

test('IE: moves by their counters, both dice, and nothing for a line of no interest', async () => {
  const { beatsOf } = await load();
  const b = beatsOf('ie', [
    line('ie_move', { from: 'prussia', to: 'poland', units: ['germany_army_1'], cp: 1 }),
    line('ie_land_battle', { att: 'prussia', dfn: 'poland', att_die: 5, def_die: 2 }),
    line('ie_land_battle_done', { att: 'prussia', dfn: 'poland', victor: 'def' }),
    line('ie_seq_cp_spent', { cp: 1 }), line('message', { text: 'hi' }), line('ie_move', {}),
  ]);
  assert.deepEqual(b.map(x => x.t), ['move', 'dice', 'mark']);
  assert.deepEqual(b[1].rows.map(r => r.dice[0]), [5, 2]);
  assert.equal(b[2].tone, 'def');
});
