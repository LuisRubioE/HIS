// The Imperial Elegy journal, as TM's (tm-journal.js, 22 Dec 2026, the owner: "following all the
// premises of what we have now in TM"): three levels of detail, the lines grouped by turn, by
// phase and, in the Action Phase, by impulse; the CP line of an action folded into the action's
// own line. Presentation only: the lines are the server's journal as it is. tm-journal.js draws
// it; this file says what IE's journal is made of (its scheme).
//
//   Summary   (KEY) the cards played, the passes, what was done with the CP: one line per
//             action, as the server writes it (the builds, influence and diplomacy, the moves,
//             pacifications and passages, a CP declared by hand: "ie_seq_cp_spent"), the ends of
//             the impulses and the phases, the End Phase's steps and the choices answered, the
//             results of battles, VP scored and the National Goals revealed, the wars, the turns,
//             and the players' messages (the map's free moves are messages too).
//   Detailed  (NORMAL) the summary + the warnings of the rules in "warn", dice, the CP Chain,
//             Industrialization, the battles step by step, Alliance Resolution, the card draws.
//   Everything (ALL) every line: the system lines, the tracks worked out from the map, the
//             timers and the readiness of each power, the duplicate "impulse n" line.

import { impulseSummary } from './tm-journal.js?v=13';

// The same three levels as TM (the same ids: the level chosen is kept per game), said for IE
const LEVELS = [
  { id: 1, key: 'key', label: 'Summary', title: 'The card each player played and what they did with its CP (one line per action: builds, influence, moves, pacifications, passages), the ends of the impulses, the End Phase\'s steps and choices, battle results, VP and National Goals revealed, wars, phases and messages. The notes typed with a card are left out here' },
  { id: 2, key: 'normal', label: 'Detailed', title: 'The summary, plus how it went: the rules\' warnings, dice, the CP Chain, Industrialization, the battles step by step, Alliance Resolution, the card draws and the notes typed with the cards' },
  { id: 3, key: 'all', label: 'Everything', title: 'Every line, the technical ones too (tracks worked out from the map, readiness, system)' },
];

const KEY = 1, NORMAL = 2, ALL = 3;
const BY_LEVEL = {
  [KEY]: [
    // the cards played and the impulses
    'play_ops', 'play_event', 'forced_card_played', 'player_passed', 'player_unpass',
    'ie_seq_cp_spent', 'ie_seq_impulse_end', 'ie_seq_action_over', 'ie_seq_mandatory_discarded',
    'ie_seq_event_resolved', 'ie_seq_war_over',
    // what was done with the CP, one line per action (the server's own actions, IE-2a to IE-4)
    'ie_recruit', 'ie_fleet', 'ie_fort', 'ie_ef',                // IE-2a, the builds (build.py: "ie_<kind>")
    'ie_influence',                                              // IE-2b, influence, diplomacy, MPIT, alliances, Austria
    'ie_move', 'ie_pacify', 'ie_passage',                        // IE-4, moves, pacifications, the straits' asks and answers
    // the war's maneuver and its end (IE-5b)
    'ie_war_move', 'ie_war_battle', 'ie_war_pass', 'ie_war_impulse', 'ie_war_jno', 'ie_war_end',
    'ie_war_loc',                                                // K-3: a broken LoC's step loss (war_loose.py)
    // IE-5a/5c: a war declared, its choices, its steps and its peace (games/ie/war.py)
    'ie_war_declare', 'ie_war_choice', 'ie_war_step', 'ie_war_over',
    // IE-7: the crisis roll, the Great War's steps, its choices and actions, the trenches, surrenders, its end (gw_db.py)
    'ie_gw_crisis', 'ie_gw_step', 'ie_gw_choice', 'ie_gw_action', 'ie_gw_trench', 'ie_gw_surrender', 'ie_gw_over',
    // the results of battles and of Alliance Resolution, Industrialization
    'ie_land_battle', 'ie_land_battle_done', 'ie_naval_battle', 'ie_naval_done', 'ie_alliance_resolved',
    'ie_industrialization_roll',
    // IE-6: the End Phase with the sequence on (games/ie/end_steps.py), the choices answered
    'ie_end_build', 'ie_end_port', 'ie_end_excess', 'ie_end_independence', 'ie_end_india', 'ie_end_stability',
    'ie_end_choice', 'ie_end_militarism', 'ie_end_metternich', 'ie_prep_zouaves',
    'ie_event',                                                  // what a card's event does, line by line (events.py, responses.py)
    // the national characteristics and NG abilities the server applies (games/ie/national.py)
    'ie_nat_city_of_light', 'ie_nat_tr_cp', 'ie_nat_eastern', 'ie_nat_india',
    // the End Phase without the sequence (its summary line), a player's Militarism choice, the Prep Phase's discard
    'ie_end_phase_steps', 'ie_militarism', 'ie_prep_discard',
    // the moderator turns the sequence of play on or off; the Diplomacy's negotiation ends (Ready gate)
    'ie_seq_switch', 'ie_negotiation_over', 'ie_negotiation_gate',
    // VP, the National Goals shown, the end of the game
    'turn_vp_recap', 'ie_vp_scored', 'ie_vp_applied', 'ng_revealed', 'ng_unification_taken', 'game_completed', 'game_end_pending', 'game_end_confirmed',
    // wars and the Great War
    'great_war_detonated', 'war_turn_started', 'great_war_ended', 'diplomacy_proposal_accepted',
    // the phases and the turns
    'game_started', 'turn_started', 'ie_seq_phase', 'diplomacy_phase_started', 'diplomacy_phase_completed',
    // what the players write (the map's moves too), and the moderator's undo
    'message', 'moderator_undo',
  ],
  [NORMAL]: [
    // listed for reading (and for tests/test_ie_journal_levels.py: every IE line has its level); any
    // type not in Summary or Everything is Detailed anyway
    'ie_seq_warning', 'ie_seq_home_card', 'ie_seq_impulsive_ruler', 'ie_card_removed', 'ie_chain_added', 'ie_chain_cleared',
    'ie_industrialization', 'ie_industrialization_step', 'ie_industrialization_reset', 'ie_auto_industrialization',
    'ie_new_admin_unlocked', 'ie_combat_tech', 'ie_effect',
    'ie_land_battle_start', 'ie_land_battle_declared', 'ie_land_battle_cancelled', 'ie_battle_losses', 'ie_battle_retreat',
    'ie_battle_advance', 'ie_battle_recoil',
    'ie_naval_start', 'ie_naval_declared', 'ie_naval_cancelled', 'ie_naval_intercept', 'ie_naval_avoid', 'ie_naval_mines',
    'ie_naval_losses', 'ie_naval_retreat',
    'ie_alliance_resolution_start', 'ie_alliance_resolution_done', 'ie_alliance_tie',
    'ie_card_deals', 'ie_cards_drawn', 'ie_prep_stability',
    'ie_gw_warning',
  ],
  [ALL]: [
    'system', 'rng_committed', 'rng_revealed', 'variables_updated', 'hand_sizes_from_map', 'setup_repaired',
    'auto_heal_orphan_card', 'mod_cleared_pending', 'moderator_added', 'player_replaced', 'game_renamed',
    'game_restored', 'game_created', 'deck_reshuffled', 'ie_tracks_from_map', 'ie_turn_marker', 'ng_decks_seeded',
    // the readiness of each power, and the "impulse n" line that says again the card just played
    'diplomacy_round_ended', 'ie_seq_impulse', 'ie_negotiation_ready',
  ],
};
const LOG_LEVEL = {};
for (const [lvl, types] of Object.entries(BY_LEVEL)) for (const t of types) LOG_LEVEL[t] = +lvl;
export function ieLevelOf(type) { return LOG_LEVEL[type] || NORMAL; }

// ── One line per action: the CP line folded into its action's own line ───────────────────
// In IE-1 the CP line IS the action (the player notes what he spent it on). An action of the
// map (IE-2 on) that writes its own line beside the CP line takes it: the line right before or
// after it, of the same power and turn, whose type names the CP line's kind ("recruit" →
// "ie_recruit..."), or one listed here. The action line carries it as e._cp, as in TM.
const ABSORB = {          // action_type → the CP kinds it takes; filled as the actions arrive
  ie_war_declare: ['declare_war'],
};
function fits(cp, x) {
  const kind = String(cp.kind || '');
  if (!kind || !String(x.action_type || '').startsWith('ie_') || String(x.action_type).startsWith('ie_seq_')) return false;
  if ((ABSORB[x.action_type] || []).includes(kind)) return true;
  return x.action_type === `ie_${kind}` || x.action_type.startsWith(`ie_${kind}_`);
}
export function foldIeCpLines(entries) {
  const out = entries.map(e => e);
  const gone = new Set();
  for (let i = 0; i < out.length; i++) {
    const e = out[i];
    if (e.action_type !== 'ie_seq_cp_spent') continue;
    const cp = e.action_data || {};
    for (const j of [i + 1, i - 1, i + 2, i - 2]) {
      const x = out[j];
      if (!x || gone.has(j) || x._cp || x.turn_number !== e.turn_number) continue;
      if ((x.action_data || {}).faction && (x.action_data || {}).faction !== cp.faction) continue;
      if (Math.abs((x.sequence_number || 0) - (e.sequence_number || 0)) > 3 || !fits(cp, x)) continue;
      out[j] = Object.assign({}, x, { _cp: cp });
      gone.add(i);
      break;
    }
  }
  return out.filter((_, i) => !gone.has(i));
}

// ── The phases of a turn (4.0): Prep, Diplomacy, Action, End ─────────────────────────────
const PHASES = {
  prep: { rank: 0, label: 'Prep Phase' },
  diplomacy: { rank: 1, label: 'Diplomacy Phase' },
  action: { rank: 2, label: 'Action Phase' },
  end: { rank: 3, label: 'End Phase' },
};
const PHASE_OF = {};
const _ph = (p, types) => types.forEach(t => { PHASE_OF[t] = p; });
_ph('prep', ['ie_prep_discard', 'ie_prep_stability', 'ie_prep_zouaves']);
_ph('diplomacy', ['diplomacy_phase_started', 'ie_negotiation_ready', 'ie_negotiation_over', 'ie_negotiation_gate', 'diplomacy_round_ended', 'diplomacy_proposal_sent', 'diplomacy_proposal_accepted',
  'diplomacy_proposal_declined', 'diplomacy_proposal_added_by_mod', 'diplomacy_proposal_edited_by_mod',
  'diplomacy_self_announce', 'diplomacy_phase_completed', 'ie_card_deals', 'ie_cards_drawn']);
_ph('action', ['ie_seq_impulse', 'ie_seq_impulse_end', 'ie_seq_cp_spent', 'ie_seq_home_card', 'ie_seq_war_over',
  'ie_land_battle_start', 'ie_naval_start', 'ie_move', 'ie_pacify', 'ie_passage',
  'ie_recruit', 'ie_fleet', 'ie_fort', 'ie_ef', 'ie_influence',
  'ie_war_move', 'ie_war_battle', 'ie_war_pass', 'ie_war_impulse', 'ie_war_jno', 'ie_war_end',
  'ie_war_declare', 'ie_war_choice', 'ie_war_step', 'ie_war_over', 'ie_war_warning', 'ie_war_loc']);
_ph('end', ['ie_militarism', 'ie_end_militarism', 'ie_end_phase_steps', 'ie_end_build', 'ie_end_port', 'ie_end_excess',
  'ie_end_independence', 'ie_end_india', 'ie_industrialization_roll', 'ie_industrialization_step',
  'ie_industrialization_reset', 'ng_drawn', 'ng_selected', 'ie_alliance_resolution_start', 'turn_vp_recap']);
// The lines that close a phase: they stay in it, and the next phase begins after them
const ENDS = { diplomacy_phase_completed: 'action', ie_seq_action_over: 'end' };
const phaseOf = (e) => {
  if (e.action_type === 'ie_seq_phase') {
    const d = e.action_data || {};
    return !d.note && PHASES[d.phase] ? d.phase : null;
  }
  return PHASE_OF[e.action_type] || null;
};

const WAR_LINE = /^ie_(war_|land_|naval_|battle_|seq_war_)/;
const PLAY = new Set(['play_ops', 'play_event']);
const ORDER = ['germany', 'uk', 'france', 'austria', 'russia', 'ottoman'];   // 4.3
// Response and Combat cards are played out of turn: never an impulse (IE-1's reading)
const outOfTurn = (d) => ['response', 'combat'].includes(String(d.card_type || '').toLowerCase());

// The journal (oldest first) as groups, oldest first, as tm-journal.js groupTmJournal:
// { id, turn, phase, kind: 'phase' | 'impulse', n, faction, start, extra, others, done, closed, autoPass, cpLeft, lines }
export function groupIeJournal(entries, { isStruck = () => false } = {}) {
  const groups = [];
  let turn = null, phase = null, cur = null, imp = null, impN = 0, waiting = false, round = 0, prevIdx = null;
  let seqOn = false;                        // the game plays with the sequence: its phase lines say it
  const open = (g) => { groups.push(g); cur = g; return g; };
  const phaseGroup = (p) => open({ id: `t${turn}-${p}`, turn, phase: p, kind: 'phase', lines: [] });
  // with the sequence on, the server writes "impulse n" after the card that takes one: a card
  // without it is a response (the UK's Balance of Power is a home card, and one)
  const counted = (i, f) => entries.slice(i + 1, i + 6).some(x => x.action_type === 'ie_seq_impulse' && (x.action_data || {}).faction === f);
  let war = null;                           // the impulse a war under way belongs to: its lines stay there
  for (let i = 0; i < entries.length; i++) {
    const e = entries[i];
    const d = e.action_data || {};
    const t = e.turn_number || turn || 1;
    if (t !== turn) {                       // a new turn starts with its Prep Phase
      turn = t; phase = 'prep'; imp = null; impN = 0; waiting = false; round = 0; prevIdx = null; war = null;
      phaseGroup('prep');
    }
    const struck = isStruck(e.sequence_number);
    if (e.action_type === 'ie_seq_phase' || e.action_type === 'ie_seq_impulse') seqOn = true;
    let p = struck ? null : phaseOf(e);
    // a card played or a pass: the Action Phase, in a game without the sequence of play (it has
    // no phase lines; with it, a card may be played in the Diplomacy too)
    if (!p && !struck && !seqOn && (PLAY.has(e.action_type) || e.action_type === 'player_passed') && phase !== 'end'
        && !outOfTurn(d)) p = 'action';
    if (p && PHASES[p].rank > PHASES[phase].rank) { phase = p; imp = null; waiting = true; }
    let start = false;
    if (phase === 'action' && !struck) {
      if (PLAY.has(e.action_type)) {
        const oot = seqOn ? !counted(i, d.faction) : outOfTurn(d);
        if (oot) start = false;
        else if (!imp || imp.closed || imp.faction !== d.faction) start = true;
        // the same power's second card in an open impulse: a new impulse without the sequence
        // (no impulse ends written); with it, a card of the same impulse (the CP Chain)
        else start = !imp.cp;
        if (!start && imp && imp.start !== e) imp.others.push(e);    // a response, a card chained
      } else if (e.action_type === 'player_passed') {
        if (imp && !imp.closed && imp.faction === d.faction && d.auto) imp.autoPass = true;
        else start = true;
      } else if (imp && e.action_type === 'ie_seq_impulse' && imp.faction === d.faction) {
        imp.cp = true;                      // the sequence counted the card as this impulse's
      } else if (imp && e.action_type === 'ie_seq_impulse_end') {
        imp.closed = imp.done = true; imp.cpLeft = d.lost;
      }
    }
    if (start) {
      impN += 1; waiting = false;
      const idx = ORDER.indexOf(d.faction);
      if (prevIdx === null) round = 1;
      else if (idx <= prevIdx) round += 1;
      prevIdx = idx;
      imp = open({ id: `t${turn}-i${impN}`, turn, phase, kind: 'impulse', n: round, seq: impN, faction: d.faction, start: e,
        extra: [], others: [], lines: [], closed: e.action_type === 'player_passed' });
    } else if (waiting && !(ENDS[e.action_type] && PHASES[ENDS[e.action_type]].rank <= PHASES[phase].rank)) {
      waiting = false;
      phaseGroup(phase);
    }
    if (e.action_type === 'ie_war_declare' && imp) war = imp;
    (war && WAR_LINE.test(e.action_type) ? war : cur).lines.push(e);
    if (e.action_type === 'ie_war_over' || e.action_type === 'ie_seq_war_over') war = null;
    const end = !struck && ENDS[e.action_type];
    if (end && PHASES[end].rank > PHASES[phase].rank) { phase = end; imp = null; waiting = true; }
  }
  return groups.filter(g => g.lines.length);
}

const LABEL = { germany: 'Germany', uk: 'UK', france: 'France', austria: 'Austria-Hungary', russia: 'Russia',
  ottoman: 'Ottoman Empire', moderator: 'Moderator' };
// the counters' colours (ie-board.json); Russia's white darkened to be seen on the page
const COLOR = { germany: '#4a4a4a', uk: '#b3262b', france: '#1f6fb0', austria: '#d9a514', russia: '#9b9480', ottoman: '#1d7a3a' };

// A counter's name from its type, as ie-board.json has it (the journal is drawn before the map's
// data is read, and "uk army 1" is no name). backend/tests/test_ie_page_findings.py compares the two.
// One word a piece, "_" for a space: the whole names are already in the dictionaries (scripts/i18n).
const table = (t) => Object.fromEntries(t.split(',').map(x => x.split(':')).map(([k, v]) => [k, v.replace(/_/g, ' ')]));
const RESERVE = { germany: 6, uk: 99, france: 6, austria: 6, russia: 7, ottoman: 5, italy: 4, poland: 4 };
const MINOR = table('belgium:Belgian,netherlands:Dutch,denmark:Danish,hanover:Hanoverian,saxony:Saxon,bavaria:Bavarian,piedmont:Piedmontese,'
  + 'tuscany:Tuscan,papal:Papal,naples:Neapolitan,romania:Romanian,greece:Greek,serbia:Serbian,bosnia:Bosnian,bulgaria:Bulgarian,egypt:Egyptian,'
  + 'persia:Persian,china:Chinese,japan:Japanese,poland:Polish,italy:Italian,usa:US,generic:Minor_power,ethiopia:Ethiopian,zulu:Zulu,mahdi:Mahdist,boxer:Boxer');
const KIND = table('army:Army,sq:squadron,dn:dreadnought,ec:Elite_Corps,ef:Expeditionary_Force,colef:elite_colonial_EF,nar:(Naval_Arms_Race)');
const SPECIAL = table('uk_army_1:United_Kingdom_1st_Army_(British),uk_cw:UK_Commonwealth_Army,france_zouave:Zouaves,'
  + 'ottoman_ec_yt:Ottoman_Elite_Corps_(Young_Turks),m_irish_army:Irish_rebels,m_sepoy_army:Sepoy_rebels');
const REBEL = ['ethiopia', 'zulu', 'mahdi', 'boxer'];
const nth = (n) => n + (n % 100 > 10 && n % 100 < 14 ? 'th' : ['th', 'st', 'nd', 'rd'][n % 10] || 'th');
const words = (...w) => w.filter(Boolean).join(' ');
export function ieUnitName(type) {
  const t = String(type || '');
  if (SPECIAL[t]) return SPECIAL[t];
  const power = (p) => p === 'uk' ? table('uk:United_Kingdom').uk : LABEL[p];
  let m = /^uk_indian_(\d)$/.exec(t);
  if (m) return words('UK', nth(+m[1]), 'Indian', KIND.army);
  m = /^ottoman_army_(7|8|9|10)$/.exec(t);
  if (m) return words('Ottoman', nth(+m[1]), KIND.army, +m[1] > 8 ? '(Arab' : '(Arab)', +m[1] > 8 && 'reserve)');
  m = /^([a-z]+)_army_(\d+)$/.exec(t);
  if (m && power(m[1])) return words(power(m[1]), nth(+m[2]), KIND.army, +m[2] >= RESERVE[m[1]] && '(reserve)');
  m = /^m_([a-z]+)_army(?:_(\d))?$/.exec(t);
  if (m && MINOR[m[1]]) return m[1] === 'generic' ? words(MINOR.generic, 'army')
    : words(MINOR[m[1]], KIND.army, REBEL.includes(m[1]) && '(rebels)', m[2] && nth(+m[2]), +m[2] >= (RESERVE[m[1]] || 99) && '(reserve)');
  m = /^(m_)?([a-z]+)_(sq|dn|ec|ef|colef)(_nar)?$/.exec(t);
  const who = m && (m[1] || m[2] === 'italy' ? MINOR[m[2]] : m[4] && m[2] === 'ottoman' ? 'Ottoman' : power(m[2]));
  if (who) return words(who, KIND[m[3]], m[4] && KIND.nar);
  return t.replace(/^m_/, '').replace(/_/g, ' ');
}
// a place's name from its id, the few that are not the id in capitals
const PLACE = table('australia:Australia_and_New_Zealand,alsace_lorraine:Alsace-Lorraine,st_petersburg:St._Petersburg,bosnia:Bosnia-Herzegovina,'
  + 'schleswig:Schleswig-Holstein,shandong:Shandong_Peninsula,baltic:Baltic_Sea,west_med:Western_Mediterranean,east_med:Eastern_Mediterranean,'
  + 'indian:Indian_Ocean,pacific:Pacific_Ocean,sc_pacific:South_&_Central_Pacific,build_box:End_Phase_Build_Box');
export const iePlaceName = (id) => PLACE[id] || String(id || '?').replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase());

export const IE_JOURNAL = {
  levels: LEVELS, levelOf: ieLevelOf, group: groupIeJournal, label: LABEL, color: COLOR,
  phaseLabel: (p) => (PHASES[p] || { label: p }).label,
  phaseNote: (g) => (g.turn === 1 && g.phase === 'prep' ? 'and the setup' : ''),
  impulseSummary: (g, tagCard) => impulseSummary(g, tagCard, LABEL),
  isPlay: (t) => PLAY.has(t),
};
