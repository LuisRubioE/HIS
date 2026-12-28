// What CASTLE sounds like, and when (sound.js plays it; docs of the design: the owner, 26 Dec 2026).
// Pure functions: the game as the viewer's page has it goes in, names of the manifest come out.
//
// The effects are for moments with weight, never for routine. They come from the journal lines the
// viewer's own page shows, so they tell nothing the journal does not; of the lines that arrive
// together only the weightiest sounds. Old news makes no sound (freshLines).

const SHARED = ['lobby-1', 'lobby-2', 'lobby-3', 'lobby-4'];
const TURNS = 7;
// A piece may have several takes (lobby-1, lobby-1b...; scripts/audio/prep.py): all are played, in turn
const TAKES = ['', 'b', 'c', 'd'];
const takes = (id, has) => TAKES.map(t => id + t).filter((x, i) => !i || has(x));
const shared = (has) => { const all = SHARED.map(s => takes(s, has)); return TAKES.flatMap((_, i) => all.flatMap(t => t[i] || [])); };
// A theme that comes back between the shared pieces, not the same one over and over for a whole evening
const withShared = (theme, has) => { const mine = takes(theme, has); return shared(has).flatMap((s, i) => [mine[i % mine.length], s]); };

/**
 * The music for what is on screen: { key, list }, the first kind of scene that has a piece of its own.
 * game: null in the lists of games. phase: TM's, from its top bar (IE's is in the game). has(id): is it in the manifest?
 */
export function sceneOf(game, phase, has) {
  const LOBBY = { key: 'lobby', list: shared(has) };
  const code = game && game.game_type_code;
  if (!['tm', 'ie'].includes(code) || game.status !== 'active') return LOBBY;
  const gv = game.game_variables || {}, turn = Math.min(TURNS, Math.max(1, +game.current_turn || 1));
  if (gv.castle_end_pending) return LOBBY;
  const open = (st) => !!st && st.step !== 'done';
  const seq = gv.ie_seq || {}, ph = String(code === 'ie' ? seq.phase || '' : phase || '').toLowerCase();
  const own = code === 'tm' ? [
    [open(gv.tm_engagement), 'tm-battle', 1],
    [ph.startsWith('winter'), 'winter'],
    [ph.startsWith('diplomacy'), 'tm-diplomacy'],
  ] : [
    [open(gv.ie_battle) || open(gv.ie_naval) || !!seq.war || !!gv.great_war, 'ie-war', 1],
    [ph.startsWith('diplomacy'), 'ie-diplomacy'],
  ];
  const hit = own.find(([on, id]) => on && has(id));
  if (hit) return { key: hit[1], list: hit[2] && !gv.great_war ? takes(hit[1], has) : withShared(hit[1], has) };      // a battle is short; the Great War is not
  const theme = `${code}-${turn}`;
  return has(theme) ? { key: theme, list: withShared(theme, has) } : LOBBY;
}

// ── The effects ──
// name -> [weight, the journal lines it sounds for]
const FILED = {
  war: [95, ['tm_foreign_war_start', 'tm_ov_war_start']],
  telegraph: [95, ['ie_war_declare', 'great_war_detonated']],
  captive: [85, ['tm_battle_capture']],
  assault: [80, ['tm_assault_start']],
  battle: [75, ['tm_battle_start']],
  'ie-battle': [75, ['ie_land_battle_start']],
  naval: [70, ['tm_naval_combat', 'tm_naval_outbreak']],
  'ie-naval': [70, ['ie_naval_start']],
  winter: [65, ['tm_winter_started']],
  deal: [55, ['diplomacy_proposal_accepted', 'tm_deal_carried_out', 'tm_alcacovas_signed', 'tm_wedding', 'ie_war_over']],
  resource: [45, ['tm_settlement_founded']],
  dice: [40, ['dice_roll']],
  card: [20, ['play_event', 'play_ops']],
};
const OF = {};
for (const [id, [w, types]] of Object.entries(FILED)) types.forEach(t => { OF[t] = [id, w]; });
export const WEIGHT = { near: 90, turn: 30, ...Object.fromEntries(Object.entries(FILED).map(([k, v]) => [k, v[0]])) };
export const EFFECTS_OF = { tm: ['card', 'dice', 'turn', 'battle', 'assault', 'naval', 'resource', 'deal', 'war', 'captive', 'winter', 'near'],
  ie: ['card', 'dice', 'turn', 'telegraph', 'railway', 'ie-battle', 'ie-naval', 'deal'] };

/** The effect of one journal line: [name, weight], or null for all the rest. */
export function cueOf(line) {
  const t = line.action_type, d = line.action_data || {};
  if (t === 'tm_dow') return (d.wars || []).length ? ['war', 95] : null;             // "declares no war" is a line too
  if (t === 'tm_dow_muslim_join') return d.join ? ['war', 95] : null;
  if (t === 'ie_industrialization_roll') return (d.industry && d.industry.to > (d.industry.from || 0)) || d.auto_industrialization ? ['railway', 50] : ['dice', 40];
  if ((t === 'tm_resource_roll' || t === 'tm_resource_assigned') && !d.choose) {
    return Object.values(d.applied || {}).includes('arrives') || (d.arrived || []).length ? ['resource', 45] : t === 'tm_resource_roll' ? ['dice', 40] : null;
  }
  return OF[t] || (/_roll$/.test(t) ? ['dice', 40] : null);
}
/** Of the lines that came together, the one effect: the weightiest, and of two alike the first. */
export function cueOfLines(lines) {
  let best = null;
  for (const l of lines) { const c = cueOf(l); if (c && (!best || c[1] > best[1])) best = c; }
  return best;
}

const CATCH_UP_MS = 10 * 60e3, TOGETHER_MS = 2 * 60e3;
const when = (l) => Date.parse(/Z|[+-]\d\d:?\d\d$/.test(l.created_at || '') ? l.created_at : `${l.created_at}Z`);
/**
 * The lines of a journal that are news: after `seen`, the last line this page had. Without `seen` (the
 * game has just been opened, or reloaded) nothing is. A page that slept and catches up hears only the
 * last of it, and nothing if that is old too.
 */
export function freshLines(entries, seen, now) {
  if (seen == null) return [];
  const news = entries.filter(e => (e.sequence_number || 0) > seen);
  if (!news.length) return news;
  const last = news.reduce((m, e) => Math.max(m, when(e) || 0), 0);
  if (last && now - last > CATCH_UP_MS) return [];
  return last ? news.filter(e => !(last - when(e) > TOGETHER_MS)) : news;
}

/**
 * Who would win a TM game if the turn ended now (22.4: from Turn 4, 48 VP, or 7 more than every other):
 * one step from victory. From the VP of the masthead, which everyone sees.
 */
export function nearVictory(game, vp) {
  if (!game || game.game_type_code !== 'tm' || game.status !== 'active' || (+game.current_turn || 1) < 4 || !vp) return [];
  const all = Object.entries(vp).map(([f, v]) => [f, Number(v)]).filter(([, v]) => Number.isFinite(v));
  return all.filter(([f, v]) => v >= 48 || (all.length > 1 && all.every(([g, x]) => g === f || v >= x + 7))).map(([f]) => f).sort();
}

const FILE_OF = { uk: 'britain' };
/**
 * The winner's piece of a game that has just ended, or null. `mine`: the powers the reader played (a
 * shared victory plays the reader's own, if it is among them). TM names its winners; IE's Great War keeps them in
 * its result, and at the end of the last turn they are the powers with the most VP in the final count (2.2.1).
 * Any other end: null. Of a piece with several takes, one for each game, the same for all its readers.
 */
export function fanfareOf(game, entries, lines, mine = [], has = () => false) {
  const end = [...lines].reverse().find(l => l.action_type === 'game_completed');
  const code = game && game.game_type_code;
  if (!end || !['tm', 'ie'].includes(code)) return null;
  const d = end.action_data || {}, gv = game.game_variables || {};
  let won = d.winners || (d.victory || {}).winners || (code === 'tm' ? gv.tm_victory || {} : ((gv.ie_seq || {}).gw || {}).result || {}).winners || [];
  if (code === 'ie' && !won.length && d.reason === 'max_turns_reached') {
    const totals = [...entries].reverse().find(l => l.action_type === 'ie_vp_scored' && (l.action_data || {}).moment === 'end')?.action_data.totals || {};
    const top = Math.max(...Object.values(totals));
    won = Object.keys(totals).filter(p => totals[p] === top);
  }
  const f = won.find(x => mine.includes(x)) || won[0];
  if (!f) return null;
  const all = takes(`win-${code}-${FILE_OF[f] || f}`, has);
  return all[(+game.id || 0) % all.length];
}
