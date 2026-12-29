// CASTLE's sound without a browser: the player (sound.js) on a fake audio context with its own
// clock, and what sounds when (sound-cues.js). The files themselves: backend/tests/test_castle_sound.py.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const js = (f) => import(pathToFileURL(path.join(__dirname, '../../frontend/castle/static/js', f)));

const LEN = { 'music/': 60, 'sfx/': 2 };        // seconds of every fake file
function world({ music = [], broken = [] } = {}) {
  let now = 0, timers = [], id = 0;
  const asked = [], sources = [], contexts = [];
  const param = (v = 1) => {
    const ev = [];
    return { get value() { return v; }, set value(x) { v = x; }, ev,
      setValueAtTime(x, t) { ev.push([t, x]); }, linearRampToValueAtTime(x, t) { ev.push([t, x]); }, setTargetAtTime(x, t) { v = x; ev.push([t, x]); },
      cancelScheduledValues(t) { for (let i = ev.length; i--;) if (ev[i][0] >= t) ev.splice(i, 1); },
      at(t) { let a = [0, v]; for (const e of ev) { if (e[0] > t) return a === e || e[0] === a[0] ? e[1] : a[1] + (e[1] - a[1]) * (t - a[0]) / (e[0] - a[0]); a = e; } return a[1]; } };
  };
  class Ctx {
    constructor() { this.state = 'suspended'; this.destination = {}; contexts.push(this); }
    get currentTime() { return now; }
    createGain() { return { gain: param(), connect() {}, disconnect() {} }; }
    createBufferSource() {
      const s = { buffer: null, onended: null, connect(g) { this.out = g; }, start(t, o = 0) { this.t0 = t; this.o = o; this.end = t + this.buffer.duration - o; sources.push(this); }, stop(t) { this.end = Math.min(this.end, t); } };
      return s;
    }
    async decodeAudioData(b) { return b; }
    async resume() { this.state = 'running'; }
    async suspend() { this.state = 'suspended'; }
  }
  const env = { base: '/audio/', createContext: () => new Ctx(),
    fetchBytes: async (u) => { asked.push(u); if (broken.some(b => u.includes(b))) throw new Error('404'); return { duration: LEN[u.match(/music\/|sfx\//)[0]], u }; },
    setTimeout: (f, ms) => { timers.push({ id: ++id, f, t: now + ms / 1000 }); return id; }, clearTimeout: (i) => { timers = timers.filter(x => x.id !== i); } };
  const file = (d) => (k) => [k, { file: `${d}${k}.mp3?v=1` }];
  const manifest = { music: Object.fromEntries(music.map(file('music/'))), effects: Object.fromEntries(['card', 'dice', 'turn', 'war', 'battle'].map(file('sfx/'))) };
  const flush = async () => { for (let i = 0; i < 12; i++) await null; };
  const most = { music: 0, fx: 0 };
  // time goes by in steps of 50 ms: timers, ends of the sources, and how many of each sound at once
  async function run(s) {
    for (const end = now + s; now < end - 1e-9;) {
      await flush();
      now = Math.round((now + .05) * 100) / 100;
      for (const x of timers.filter(x => x.t <= now + 1e-9)) { timers = timers.filter(y => y !== x); x.f(); await flush(); }
      for (const x of sources) if (!x.over && x.end <= now) { x.over = true; x.onended?.(); await flush(); }
      const live = sources.filter(x => !x.over && x.end > now);
      most.music = Math.max(most.music, live.filter(x => x.buffer.u.includes('music/')).length);
      most.fx = Math.max(most.fx, live.filter(x => x.buffer.u.includes('sfx/')).length);
    }
    await flush();
  }
  const heard = () => sources.map(x => x.buffer.u.match(/([^/]+)\.mp3/)[1]);
  return { env, manifest, asked, sources, contexts, run, flush, heard, most, now: () => now };
}
const ON = { on: true, music: { on: true, volume: .5 }, effects: { on: true, volume: .7 } };
async function playing(opt) {
  const { SoundManager } = await js('sound.js');
  const w = world(opt), m = new SoundManager(w.env, w.manifest);
  m.setPrefs(ON); m.gesture(); await w.flush();
  return { w, m };
}

test('on until it is turned off, and no audio context nor request before a gesture', async () => {
  const { SoundManager, cleanPrefs, DEFAULTS } = await js('sound.js');
  assert.equal(cleanPrefs(null).on, true);                   // the owner, 29 Dec 2026
  assert.equal(cleanPrefs({ on: false }).on, false);         // whoever turned it off keeps it off
  assert.deepEqual(cleanPrefs({ on: 'yes', music: { volume: 7 }, effects: 3 }), { ...DEFAULTS, music: { on: true, volume: 1 } });
  const w = world({ music: ['lobby-1'] }), m = new SoundManager(w.env, w.manifest);
  m.setPrefs({ on: false }); m.setScene({ key: 'lobby', list: ['lobby-1'] });
  m.gesture(); await m.play('card'); await w.run(2);
  assert.equal(w.contexts.length, 0);                 // a click with the sound off makes nothing
  m.setPrefs(ON); await m.play('card'); await w.run(2);
  assert.equal(w.contexts.length + w.asked.length, 0);         // on, but nobody has touched the page yet
  m.gesture(); await w.run(1);
  assert.deepEqual([w.contexts.length, w.heard()], [1, ['lobby-1']]);
});

test('a piece still to come is never asked for, and one that fails is asked for once', async () => {
  const { w, m } = await playing({ music: ['lobby-2', 'lobby-3'], broken: ['lobby-2'] });
  m.setScene({ key: 'lobby', list: ['lobby-1', 'lobby-2', 'lobby-3', 'lobby-4'] });
  await w.run(200);
  assert.deepEqual([...new Set(w.asked)], ['/audio/music/lobby-2.mp3?v=1', '/audio/music/lobby-3.mp3?v=1']);
  assert.equal(w.asked.filter(u => u.includes('lobby-2')).length, 1);
  assert.ok(w.heard().length >= 3 && w.heard().every(x => x === 'lobby-3'));
  const none = await playing({});
  none.m.setScene({ key: 'lobby', list: ['lobby-1'] }); await none.w.run(5);
  assert.deepEqual([none.m.hasMusic, none.w.asked], [false, []]);
});

test('the list goes round, never more than two pieces together and those crossing at equal power', async () => {
  const { w, m } = await playing({ music: ['tm-1', 'lobby-1', 'lobby-2'] });
  m.setScene({ key: 'tm-1', list: ['tm-1', 'lobby-1', 'tm-1', 'lobby-2'] });
  await w.run(54);
  assert.deepEqual(w.heard(), ['tm-1']);
  await w.run(3.5);                                     // 56 to 60 s: the crossfade
  const [a, b] = w.sources.map(s => s.out.gain.at(w.now()));
  assert.equal(w.sources.length, 2);
  assert.ok(Math.abs(a * a + b * b - 1) < .12, `${a} ${b}`);
  await w.run(230);
  assert.deepEqual(w.heard().slice(0, 5), ['tm-1', 'lobby-1', 'tm-1', 'lobby-2', 'tm-1']);
  assert.equal(w.most.music, 2);
});

test('another scene crosses over; coming back goes on from where it was left', async () => {
  const { w, m } = await playing({ music: ['tm-1', 'tm-battle', 'lobby-1'] });
  m.setScene({ key: 'tm-1', list: ['tm-1', 'lobby-1'] }); await w.run(20);
  m.setScene({ key: 'tm-battle', list: ['tm-battle'] }); await w.run(1);
  assert.equal(m.state().music, 'tm-battle');
  assert.deepEqual(m.state().leaving, ['tm-1']);
  m.setScene({ key: 'winter', list: ['winter'] }); await w.run(.1);               // no such piece: silence, no error
  m.setScene({ key: 'tm-1', list: ['tm-1', 'lobby-1'] }); await w.run(6);
  assert.equal(m.state().music, 'tm-1');
  assert.ok(Math.abs(w.sources.at(-1).o - 20) < .2, String(w.sources.at(-1).o));
  assert.ok(w.most.music <= 3);          // only here, on three changes in a second, and the first cut short
  assert.deepEqual(m.state().leaving, []);
});

test('a hidden tab, another tab, the switch: the music fades out, and comes back', async () => {
  const { w, m } = await playing({ music: ['lobby-1'] });
  m.setScene({ key: 'lobby', list: ['lobby-1'] }); await w.run(5);
  for (const [off, on] of [[() => m.setHidden(true), () => m.setHidden(false)], [() => m.setHolder(false), () => m.setHolder(true)],
    [() => m.setPrefs({ ...ON, music: { on: false } }), () => m.setPrefs(ON)], [() => m.setPrefs({ ...ON, on: false }), () => m.setPrefs(ON)]]) {
    off(); await w.run(.5);
    assert.equal(m.state().leaving.length, 1);          // it goes down, it is not cut
    await w.run(2);
    assert.deepEqual([m.state().music, m.state().leaving], [null, []]);
    on(); await w.run(1);
    assert.equal(m.state().music, 'lobby-1');
  }
  m.setPrefs({ ...ON, on: false }); await w.run(3);
  assert.equal(m.state().context, 'suspended');
});

test('one effect at a time: the weightier waits, one that waits too long is dropped, the music goes down', async () => {
  const { w, m } = await playing({ music: ['lobby-1'] });
  m.setScene({ key: 'lobby', list: ['lobby-1'] }); await w.run(1);
  await Promise.all([m.play('card', 20), m.play('dice', 40), m.play('war', 95), m.play('turn', 30)]);
  assert.ok(m.duck.gain.value < 1);
  await w.run(6);
  assert.deepEqual(w.heard().filter(x => x !== 'lobby-1'), ['card', 'war']);
  assert.equal(w.most.fx, 1);
  assert.equal(m.duck.gain.value, 1);
  m.setHidden(true); assert.equal(await m.play('turn', 30), true);          // "your turn" is for whoever looks away
  await w.run(3); m.setHolder(false);
  assert.equal(await m.play('turn', 30), false);                            // but in one tab only
  m.setHolder(true); m.setPrefs({ ...ON, effects: { on: false } });
  assert.equal(await m.play('turn', 30), false);
});

test("the winner's piece: the music out first, no effect over it, then the music again", async () => {
  const { w, m } = await playing({ music: ['lobby-1', 'win-tm-spain'] });
  m.setScene({ key: 'lobby', list: ['lobby-1'] }); await w.run(10);
  assert.equal(await m.playFanfare(() => ['win-tm-france']), false);                 // still to come
  await m.playFanfare(() => ['win-tm-spain']); await w.run(3);
  assert.deepEqual([m.state().fanfare, m.state().music, m.state().leaving], ['win-tm-spain', null, []]);
  assert.equal(await m.play('dice', 40), false);
  await w.run(62);
  assert.deepEqual([m.state().fanfare, m.state().music], [null, 'lobby-1']);
  assert.equal(w.most.music, 1);
});

test("a finished game opened: its winner's pieces wait for a gesture and the list, play one after the other, and go with the game", async () => {
  const { SoundManager } = await js('sound.js');
  const w = world({ music: ['lobby-1', 'win-tm-spain', 'win-tm-spainb'] }), m = new SoundManager(w.env);
  m.setPrefs(ON); m.setScene({ key: 'lobby', list: ['lobby-1'] });
  const names = () => ['win-tm-spainb', 'win-tm-spain'];
  assert.equal(await m.playFanfare(names), false);
  m.setManifest(w.manifest); await w.run(2);
  assert.deepEqual(w.asked, []);
  m.gesture(); await w.run(5);
  assert.deepEqual(w.heard(), ['win-tm-spainb']);
  await w.run(130);
  assert.deepEqual(w.heard(), ['win-tm-spainb', 'win-tm-spain', 'lobby-1']);
  assert.equal(w.most.music, 1);
  await m.playFanfare(names); await w.run(4);
  assert.equal(m.state().fanfare, 'win-tm-spainb');
  m.dropFanfare(); await w.run(3);
  assert.deepEqual([m.state().fanfare, m.state().music], [null, 'lobby-1']);
  // turned off while they were due: nothing sounds until it is on again
  m.setPrefs({ ...ON, on: false }); await w.run(3); await m.playFanfare(names); await w.run(3);
  assert.equal(m.state().fanfare, null);
  m.dropFanfare(); m.setPrefs(ON); await w.run(3);
  assert.deepEqual([m.state().fanfare, m.state().music], [null, 'lobby-1']);
});

// ── what sounds, and when ──
const tm = (gv = {}, more = {}) => ({ id: 1, game_type_code: 'tm', status: 'active', current_turn: 3, game_variables: gv, ...more });
const ie = (gv = {}, more = {}) => ({ id: 2, game_type_code: 'ie', status: 'active', current_turn: 2, game_variables: gv, ...more });

test('the scene: lists, turn, the Great War; battles, wars and phases keep the turn; a missing piece falls back', async () => {
  const { sceneOf } = await js('sound-cues.js');
  const all = (id) => !/\d[bcd]$|[a-z]{3}[bcd]$/.test(id), key = (g, has = all) => sceneOf(g, has).key;
  assert.equal(key(null), 'lobby');
  assert.equal(key({ ...tm(), game_type_code: 'vq' }), 'lobby');
  assert.equal(key(tm()), 'tm-3');
  assert.deepEqual(sceneOf(tm(), all).list.slice(0, 4), ['tm-3', 'lobby-1', 'tm-3', 'lobby-2']);
  assert.equal(key(tm({ tm_engagement: { step: 'losses' } })), 'tm-3');           // no piece of its own: the owner, 28 Dec 2026
  assert.equal(key(ie({ ie_seq: { phase: 'diplomacy' } })), 'ie-2');
  assert.equal(key(ie({ ie_seq: { phase: 'action', war: {} } })), 'ie-2');
  assert.equal(key(ie({ great_war: true, war_turn: 2 })), 'ie-war');
  assert.equal(key(ie({ great_war: true, war_turn: 2 }), id => id !== 'ie-war'), 'ie-2');
  const gw = (has) => sceneOf(ie({ great_war: true }), has).list;
  assert.deepEqual(gw(all), ['ie-war', 'ie-7', 'ie-war', 'ie-6']);                 // never the lobby's light pieces
  assert.deepEqual(gw(id => ['ie-war', 'ie-warb', 'ie-7', 'ie-7b', 'ie-6'].includes(id)), ['ie-war', 'ie-7', 'ie-warb', 'ie-6', 'ie-war', 'ie-7b']);
  assert.deepEqual(gw(id => id === 'ie-war'), ['ie-war']);
  assert.equal(key(tm({ castle_end_pending: { why: 'x' } })), 'lobby');
  assert.equal(key(tm({}, { status: 'completed' })), 'lobby');
  assert.equal(key(tm(), id => id.startsWith('lobby')), 'lobby');
  // the takes of a piece are played in turn, and all of them
  const two = (id) => all(id) || ['tm-3b', 'lobby-1b', 'lobby-3b'].includes(id);
  assert.deepEqual(sceneOf(null, two).list, ['lobby-1', 'lobby-2', 'lobby-3', 'lobby-4', 'lobby-1b', 'lobby-3b']);
  assert.deepEqual(sceneOf(tm(), two).list.slice(0, 5), ['tm-3', 'lobby-1', 'tm-3b', 'lobby-2', 'tm-3']);
});

const NOW = Date.parse('2026-12-26T12:00:00Z');
let seq = 0;
const line = (action_type, action_data = {}, ago = 0) => ({ sequence_number: ++seq, action_type, action_data, created_at: new Date(NOW - ago * 1000).toISOString() });

test('old news makes no sound: on opening, on reload, after a long sleep', async () => {
  const { freshLines } = await js('sound-cues.js');
  const a = line('tm_dow', {}, 3000), b = line('play_ops', {}, 700), c = line('dice_roll', {}, 5), d = line('message');
  assert.deepEqual(freshLines([a, b, c, d], null, NOW), []);
  assert.deepEqual(freshLines([a, b, c, d], b.sequence_number, NOW), [c, d]);
  assert.deepEqual(freshLines([a, b, c, d], 0, NOW), [c, d]);                  // the tab slept: only the end of it
  assert.deepEqual(freshLines([a, b], 0, NOW), []);
  assert.deepEqual(freshLines([a, b, c, d], d.sequence_number, NOW), []);
  assert.deepEqual(freshLines([{ ...c, created_at: '2026-12-26T11:59:55' }], 0, NOW).length, 1);     // the server's time without its Z
});

test('the effect of the lines that came together: the weightiest; routine makes none', async () => {
  const { cueOfLines, cueOf, WEIGHT, EFFECTS_OF } = await js('sound-cues.js');
  const is = (...l) => cueOfLines(l)?.[0] ?? null;
  assert.equal(is(line('play_ops'), line('tm_battle_start'), line('tm_battle_roll')), 'battle');
  assert.equal(is(line('tm_battle_roll'), line('tm_battle_capture')), 'captive');
  assert.equal(is(line('tm_dow', { wars: [] }), line('tm_dow_none')), null);
  assert.equal(is(line('tm_dow', { wars: [{}] })), 'war');
  assert.equal(is(line('tm_dow_muslim_join', { join: false })), null);
  assert.equal(is(line('ie_industrialization_roll', { industry: { from: 1, to: 2 } })), 'railway');
  assert.equal(is(line('ie_industrialization_roll', { industry: null })), 'dice');
  assert.equal(is(line('tm_resource_roll', { applied: { a: 'arrives' } })), 'resource');
  assert.equal(is(line('tm_resource_roll', { applied: { a: 'eliminated' } })), 'dice');
  for (const t of ['draw_card', 'cards_dealt', 'message', 'variables_updated', 'tm_cp_spent', 'tm_vp_from_map', 'diplomacy_proposal_sent', 'diplomacy_proposal_declined', 'show_cards', 'give_card', 'tm_pass_planned', 'turn_started']) assert.equal(cueOf(line(t)), null, t);
  const man = JSON.parse(fs.readFileSync(path.join(__dirname, '../../frontend/castle/static/audio/manifest.json')));
  const used = [...new Set([...EFFECTS_OF.tm, ...EFFECTS_OF.ie])].sort();
  assert.deepEqual(used, Object.keys(man.effects).sort());
  assert.deepEqual([...Object.keys(WEIGHT), 'railway'].sort(), used);
});

test("one step from victory, and the winner's piece", async () => {
  const { nearVictory, fanfareOf } = await js('sound-cues.js');
  const at4 = tm({}, { current_turn: 4 });
  assert.deepEqual(nearVictory(tm(), { spain: 50, france: 10 }), []);                  // before Turn 4 nobody wins on VP
  assert.deepEqual(nearVictory(at4, { spain: 48, france: 46 }), ['spain']);
  assert.deepEqual(nearVictory(at4, { spain: 30, france: 23, muslim: 20 }), ['spain']);
  assert.deepEqual(nearVictory(at4, { spain: 30, france: 24 }), []);
  assert.deepEqual(nearVictory(ie({}, { current_turn: 6 }), { uk: 90, france: 1 }), []);
  const end = line('game_completed', { reason: 'tm_victory', victory: { winners: ['spain', 'france'] } });
  assert.equal(fanfareOf(tm(), [end], [end], [])[0], 'win-tm-spain');
  assert.equal(fanfareOf(tm(), [end], [end], ['france'])[0], 'win-tm-france');
  const two = (id) => id === 'win-tm-spainb';                                           // two takes: both, and which is first goes by the game
  assert.deepEqual([1, 2, 3].map(id => fanfareOf(tm({}, { id }), [end], [end], [], two).join()), ['win-tm-spainb,win-tm-spain', 'win-tm-spain,win-tm-spainb', 'win-tm-spainb,win-tm-spain']);
  const last = line('game_completed', { reason: 'max_turns_reached' }), count = line('ie_vp_scored', { moment: 'end', totals: { uk: 20, france: 12 } });
  assert.equal(fanfareOf(ie(), [count, last], [last], ['france'])[0], 'win-ie-britain');
  const gw = line('game_completed', { reason: 'great_war_ended' });
  assert.equal(fanfareOf(ie({ ie_seq: { gw: { result: { winners: ['ottoman'] } } } }), [gw], [gw])[0], 'win-ie-ottoman');
  assert.equal(fanfareOf(ie(), [gw], [gw]), null);
  assert.equal(fanfareOf(tm(), [count], [count]), null);
});
