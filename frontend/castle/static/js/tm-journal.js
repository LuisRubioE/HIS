// The Tanto Monta journal, by detail level and by impulse (docs/CASTLE_FASE2_DISENO.md
// section 52, 21 Dec 2026). Presentation only: the lines are the server's journal as it
// is; this file decides which of them to show at each level and how to group them.
//
//   Summary   (KEY) the card plays, without the notes typed with them, and what was really
//             done with the CP, one line per action (recruit, build, move with its CP, assault,
//             naval move...); the impulses (start, end, pass), the results of battles and
//             assaults, VP, wars and peace, the phases and the turns; the players' messages.
//   Detailed  (NORMAL) the summary + dice, control changes, deployments, response windows,
//             events, cards, and the notes typed with the cards.
//   Everything (ALL) every line: the system lines, the timers, the readiness, the technical ones.
//
// The groups: in the Action Phase one per impulse (it starts with the card played, or the
// pass, of the player whose impulse it is); outside it, one per phase. The newest group
// is open; the others are folded, and each remembers being opened or folded by hand.

// (22 Dec 2026, the owner: "Key, Normal, All" said little) Summary is what each player
// played and what they really did with it, one line per action; Detailed adds how it went
// (dice, response windows, deployments, control, events); Everything adds the technical lines.
export const LEVELS = [
  { id: 1, key: 'key', label: 'Summary', title: 'The card each player played and what they really did with it (one line per action: recruit, build, move, assault...), battle results, VP, wars and peace, phases and messages. The notes typed with a card are left out here' },
  { id: 2, key: 'normal', label: 'Detailed', title: 'The summary, plus how it went: dice, response windows, deployments, control changes, events, cards dealt and discarded, and the notes typed with the cards' },
  { id: 3, key: 'all', label: 'Everything', title: 'Every line, the technical ones too (timers, readiness, system)' },
];
const KEY = 1, NORMAL = 2, ALL = 3;

// ── The table: action_type → level. A type not listed is Normal. ────────────────────────
const BY_LEVEL = {
  [KEY]: [
    // the cards played and the impulses
    'play_ops', 'play_event', 'forced_card_played', 'player_passed', 'player_unpass',
    // what was done with the CP, one line per action (the CP line folded into it: foldCpLines)
    'tm_action', 'tm_move', 'tm_cp_spent', 'tm_engage_start', 'tm_naval_start', 'tm_assault_start', 'tm_piracy_start',
    'tm_ocean_piracy_start', 'tm_foreign_war_start', 'tm_nao_voyage', 'tm_cartography_roll', 'tm_siege_start',
    'tm_impulse_done', 'tm_impulse_extended', 'tm_action_phase_over', 'tm_card_taken_back',
    // the results of battles, assaults, sieges, naval combats, piracy and wars
    'tm_battle_result', 'tm_assault_result', 'tm_assault_sack', 'tm_naval_result', 'tm_siege_end',
    'tm_piracy_awards', 'tm_ocean_piracy_awards', 'tm_ov_war_end', 'tm_foreign_war_end',
    'tm_rome_conquered', 'tm_rome_retaken', 'tm_rome_muslim',
    'tm_nasrid_surrender', 'tm_catalan_surrender', 'tm_beltranejos_surrender', 'tm_settlement_founded',
    // VP and the end of the game
    'tm_vp_from_map', 'turn_vp_recap', 'tm_vp_allah', 'tm_vp_atlantic', 'tm_vp_atlantic_lost',
    'tm_barcelona_vp', 'tm_lord_of_italy', 'tm_beltranejos_support', 'tm_gibraltar_before_zahara', 'headlines_rank1_bonus',
    'tm_victory', 'tm_victory_reverted', 'game_completed', 'game_end_pending', 'game_end_confirmed',
    // wars and peace
    'tm_dow', 'tm_naval_outbreak', 'tm_dow_muslim_join', 'tm_minor_dow_resolved', 'tm_deal_carried_out', 'diplomacy_proposal_accepted',
    'tm_alcacovas_signed', 'tm_alcacovas_broken', 'tm_papacy_war', 'tm_war_before_zahara', 'tm_war_at_sea_over',
    'tm_foreign_war_start', 'tm_ov_war_start', 'tm_maximilian_to_war', 'tm_major_alliances_ended', 'tm_wedding',
    // the phases and the turns
    'game_started', 'turn_started', 'diplomacy_phase_started', 'diplomacy_phase_completed', 'tm_negotiation_over',
    'tm_dipl_started', 'tm_dipl_war_started', 'tm_dipl_done', 'headlines_phase_started', 'headlines_revealed',
    'headlines_phase_completed', 'headlines_phase_skipped', 'tm_spring_started', 'tm_spring_done', 'tm_winter_started',
    // what the players write, and the moderator's undo
    'message', 'moderator_undo',
  ],
  [ALL]: [
    // system and technical lines
    'system', 'rng_committed', 'rng_revealed', 'variables_updated', 'hand_sizes_from_map', 'setup_repaired',
    'tm_set_aside_repaired', 'auto_heal_orphan_card', 'mod_cleared_pending', 'moderator_added', 'player_replaced',
    'game_renamed', 'game_restored', 'game_created', 'deck_reshuffled', 'turn_track_cleared', 'tm_card_markers_cleared',
    'initial_resource_unavailable', 'initial_naval_unavailable', 'tm_starts_active_missing', 'draw_cp_resource_skip',
    'draw_cp_resource_failed', 'headlines_advance_stale', 'tm_resource_by_hand', 'tm_resources_auto',
    // timers, moments and readiness
    'tm_impulse_gate', 'tm_pass_plan_failed', 'tm_negotiation_ready', 'tm_t1_ready', 'headlines_submission',
    'diplomacy_round_ended', 'tm_winter_step_done', 'tm_replacement_chosen', 'tm_response_none', 'tm_response_pause',
  ],
  [NORMAL]: [
    // listed for reading; any type not in Key or All is Normal anyway
    'tm_event', 'tm_event_cp', 'tm_event_ask', 'tm_res_move',
    'tm_spring_deploy', 'tm_spring_troops', 'tm_naval_escort', 'tm_war_preparations', 'tm_replacements_placed',
    'tm_winter_home', 'tm_winter_fleet', 'tm_response_played', 'tm_passage_asked', 'tm_passage_answered',
    'tm_battle_start', 'tm_combat', 'tm_power_status',
    'discard_from_hand', 'cards_dealt', 'home_card_dealt', 'tm_card_draw_rolls', 'dice_roll', 'tm_impulse_warning',
  ],
};
export const TM_LOG_LEVEL = {};
for (const [lvl, types] of Object.entries(BY_LEVEL)) for (const t of types) TM_LOG_LEVEL[t] = +lvl;
export function levelOf(type) { return TM_LOG_LEVEL[type] || NORMAL; }

// ── One line per action (the owner, 22 Dec 2026): the server writes the CP an action spends
// (tm_cp_spent, auto) next to the action's own line (the move, the assault...): two lines for
// one thing. The CP line is folded into its action's line, the one right before or after it;
// the action line carries it as e._cp and the page says it first ("1 CP · ..."). Old
// journals too: it is only how they are shown.
const ABSORB = new Set(['tm_move', 'tm_engage_start', 'tm_naval_start', 'tm_assault_start', 'tm_piracy_start',
  'tm_ocean_piracy_start', 'tm_foreign_war_start', 'tm_nao_voyage', 'tm_cartography_roll']);
// The CP line belongs to this action line? A Nao's voyage writes "Nao: A → B" (gameplay._tm_nao_voyage);
// a ship's naval move "A → B". The owner, 22 Dec 2026: a ship's CP line folded into the Nao voyage
// written right after it, and the voyage's own CP line was left alone.
function cpFits(cp, x) {
  const nao = String(cp.note || '').startsWith('Nao:');
  if (x.action_type === 'tm_nao_voyage') return nao;
  return !nao;
}
export function foldCpLines(entries) {
  const out = entries.map(e => e);
  const gone = new Set();
  for (let i = 0; i < out.length; i++) {
    const e = out[i];
    if (e.action_type !== 'tm_cp_spent' || !(e.action_data || {}).auto) continue;
    for (const j of [i + 1, i - 1, i + 2, i - 2]) {
      const x = out[j];
      if (!x || gone.has(j) || x._cp || !ABSORB.has(x.action_type) || x.turn_number !== e.turn_number) continue;
      if (!cpFits(e.action_data || {}, x)) continue;
      if (Math.abs((x.sequence_number || 0) - (e.sequence_number || 0)) > 3) continue;
      out[j] = Object.assign({}, x, { _cp: e.action_data });
      gone.add(i);
      break;
    }
  }
  const kept = out.filter((_, i) => !gone.has(i));
  // "The ships enter X" right after "moves ... at sea: Y → X" of the same naval move says it twice
  // (the owner, 22 Dec 2026); it stays when something came between (Torrential Rains)
  const same = (a, b) => (a.action_data || {}).id === (b.action_data || {}).id;
  return kept.filter((e, i) => !(e.action_type === 'tm_naval_enter' && i > 0
    && kept[i - 1].action_type === 'tm_naval_start' && same(kept[i - 1], e)));
}

// ── The phases of a turn, in order (a line never takes the group back to an earlier one) ──
const PHASES = {
  draw: { rank: 0, label: 'Card Draw Phase' },
  diplomacy: { rank: 1, label: 'Diplomacy Phase' },
  headlines: { rank: 2, label: 'Headline Phase' },
  spring: { rank: 3, label: 'Spring Deployment' },
  action: { rank: 4, label: 'Action Phase' },
  winter: { rank: 5, label: 'Winter and Victory' },
};
const PHASE_OF = {};
const _ph = (p, types) => types.forEach(t => { PHASE_OF[t] = p; });
_ph('diplomacy', ['diplomacy_phase_started', 'tm_negotiation_ready', 'tm_negotiation_over', 'diplomacy_round_ended', 'diplomacy_proposal_sent',
  'diplomacy_proposal_accepted', 'diplomacy_proposal_declined', 'diplomacy_proposal_added_by_mod',
  'diplomacy_proposal_edited_by_mod', 'diplomacy_self_announce', 'diplomacy_phase_completed', 'tm_dipl_started',
  'tm_ransom_paid', 'tm_ransom_declined', 'tm_dipl_war_started', 'tm_dow', 'tm_dow_none', 'tm_dow_muslim_join']);
_ph('headlines', ['tm_t1_ready', 'headlines_phase_started', 'headlines_submission', 'headlines_revealed',
  'tm_espionage_played', 'tm_espionage_taken', 'headlines_phase_skipped']);
_ph('spring', ['tm_spring_started', 'tm_spring_troops', 'tm_spring_deploy', 'tm_naval_escort']);
_ph('action', ['tm_impulse_done', 'tm_impulse_extended']);
_ph('winter', ['tm_action_phase_over', 'tm_winter_started', 'tm_winter_step_done', 'tm_winter_upkeep', 'tm_winter_home',
  'tm_winter_fleet', 'tm_replacement_chosen', 'tm_replacements_placed', 'turn_vp_recap', 'tm_militia_disband',
  'tm_resources_auto', 'tm_loans_ended', 'tm_sieges_winter']);
// diplomacy_phase_started is written before the cards are dealt: the Card Draw lines that
// follow it right away still go to the Card Draw
const DRAW_TYPES = new Set(['home_card_dealt', 'tm_card_draw_rolls', 'cards_dealt', 'turn_cards_recap', 'draw_cp_resource',
  'draw_cp_resource_failed', 'draw_cp_resource_skip', 'deck_reshuffled', 'tm_personages', 'tm_mesta_placed',
  'tm_forts_topped', 'tm_card_markers_cleared', 'initial_resource_dealt', 'initial_naval_dealt']);
// The lines that close a phase: they stay in it, and the next phase begins after them
const ENDS = { tm_dipl_done: 'headlines', headlines_phase_completed: 'spring', tm_spring_done: 'action' };

const PLAY = new Set(['play_ops', 'play_event']);
const ORDER = ['muslim', 'portugal', 'spain', 'france'];   // the order of the impulses (11.0)
const RESOURCE_TYPES = new Set(['naval', 'caravan', 'treasure']);
// Response and Combat cards (TM-042 to TM-062) are played out of turn (games/tm/impulses.py)
function outOfTurn(d) {
  const ct = String(d.card_type || '').toLowerCase();
  if (ct === 'response' || ct === 'combat') return true;
  const m = /^TM-(\d{3})$/.exec(d.card_natural_id || '');
  return !!m && +m[1] >= 42 && +m[1] <= 62;
}

// The journal (oldest first) as groups, oldest first:
// { id, turn, phase, kind: 'phase' | 'impulse', n, faction, start, extra: [], done, autoPass, cpLeft, lines: [] }
export function groupTmJournal(entries, { isStruck = () => false } = {}) {
  const groups = [];
  let turn = null, phase = null, cur = null, imp = null, impN = 0, next = null;
  // the impulse's number as the table counts it (the owner, 21 Dec 2026): the Muslim's 1,
  // Portugal's 1, Spain's 1, France's 1, then the Muslim's 2... A player who passed and
  // plays again takes the number of the round under way, not his own count.
  let round = 0, prevIdx = null;
  const open = (g) => { groups.push(g); cur = g; return g; };
  const phaseGroup = (p) => open({ id: `t${turn}-${p}`, turn, phase: p, kind: 'phase', lines: [] });
  let waiting = false;                      // a phase begun by the line before, its group not opened yet
  let draw = null, drawTail = false;        // the turn's Card Draw group; its lines may still come
  for (const e of entries) {
    const d = e.action_data || {};
    const t = e.turn_number || turn || 1;
    if (t !== turn) {                       // a new turn starts with its Card Draw
      turn = t; phase = 'draw'; imp = null; impN = 0; next = null; waiting = false; round = 0; prevIdx = null;
      draw = phaseGroup('draw'); drawTail = false;
    }
    if (drawTail && DRAW_TYPES.has(e.action_type)) { draw.lines.push(e); continue; }
    const struck = isStruck(e.sequence_number);
    let p = struck ? null : PHASE_OF[e.action_type];
    // a card played or a pass outside the Headlines: the Action Phase (no card is played as
    // ops or event in the Card Draw or the Diplomacy; a game set up by hand may skip their lines)
    if (!p && !struck && (PLAY.has(e.action_type) || e.action_type === 'player_passed') && phase !== 'headlines') p = 'action';
    if (p && PHASES[p].rank > PHASES[phase].rank) {
      phase = p; imp = null; next = null; waiting = true;
      drawTail = e.action_type === 'diplomacy_phase_started';
    } else if (drawTail && e.action_type !== 'diplomacy_phase_started') drawTail = false;
    let start = false;
    if (phase === 'action' && !struck) {
      if (PLAY.has(e.action_type)) {
        const resource = RESOURCE_TYPES.has(String(d.card_type || '').toLowerCase());
        const oot = outOfTurn(d);
        if (resource) start = !imp;
        else if (imp && imp.takenBack && imp.faction === d.faction) { imp.takenBack = false; imp.start = e; }
        else if (!imp) start = true;
        else if (imp.closed) start = !oot || !next || d.faction === next;
        else start = !oot;                  // a second card of the same player: a new impulse (Italian Renaissance)
        if (!start && imp && resource && imp.faction === d.faction) imp.extra.push(e);
        else if (!start && imp && imp.start !== e) imp.others.push(e);   // a response, a second card
      } else if (e.action_type === 'player_passed') {
        if (imp && !imp.closed && imp.faction === d.faction && d.auto) imp.autoPass = true;   // played the last card
        else start = true;
      } else if (imp && e.action_type === 'tm_card_taken_back' && imp.faction === d.faction) {
        imp.takenBack = true;
      } else if (imp && e.action_type === 'tm_impulse_done') {
        imp.closed = imp.done = true; imp.cpLeft = d.cp_left; next = d.next || null;
      }
    }
    if (start) {
      impN += 1; waiting = false;
      const idx = ORDER.indexOf(d.faction);
      const bonus = imp && !imp.closed && imp.faction === d.faction;     // Italian Renaissance: the same round
      if (prevIdx === null) round = 1;
      else if (!bonus && idx <= prevIdx) round += 1;
      prevIdx = idx;
      imp = open({ id: `t${turn}-i${impN}`, turn, phase, kind: 'impulse', n: round, seq: impN, faction: d.faction, start: e,
        extra: [], others: [], lines: [], closed: e.action_type === 'player_passed' });
      if (imp.closed) next = null;
    } else if (waiting && !(ENDS[e.action_type] && PHASES[ENDS[e.action_type]].rank <= PHASES[phase].rank)) {
      // (a phase closed again, by hand, stays with the phase it closes)
      waiting = false;
      phaseGroup(phase);
    }
    cur.lines.push(e);
    const end = !struck && ENDS[e.action_type];
    if (end && PHASES[end].rank > PHASES[phase].rank) { phase = end; imp = null; next = null; waiting = true; }
  }
  return groups.filter(g => g.lines.length);
}

// ── Drawing ─────────────────────────────────────────────────────────────────────────────
const TM_LABEL = { muslim: 'Muslim', portugal: 'Portugal', spain: 'Spain', france: 'France', moderator: 'Moderator' };
const TM_COLOR = { muslim: '#2e7d32', portugal: '#8e1f4f', spain: '#c9a227', france: '#1565c0' };
// What a game's journal is made of. TM's is the default; IE gives its own (ie-journal.js,
// 22 Dec 2026): its levels, its grouping by phase and impulse, its powers and their colours.
const TM_SCHEME = {
  levels: LEVELS, levelOf, group: groupTmJournal, label: TM_LABEL, color: TM_COLOR,
  phaseLabel: (p) => PHASES[p].label,
  phaseNote: (g) => (g.turn === 1 && g.phase === 'draw' ? 'and the setup' : ''),
  impulseSummary: (g, tagCard) => impulseSummary(g, tagCard, TM_LABEL),
  isPlay: (t) => PLAY.has(t),
};
const _open = new Map();      // `${gameId}:${groupId}` → true/false, chosen by hand (this visit)
const _older = new Set();     // games whose earlier turns are shown
const SHOWN_TURNS = 2;        // the current turn and the one before; the rest behind a button

function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
}
function power(f, sc = TM_SCHEME) {
  if (!f) return '';
  return `<span class="tmj-power" style="--pc:${sc.color[f] || '#888'}"><span class="tmj-dot"></span>${esc(sc.label[f] || f)}</span>`;
}

export function readLevel(gameId) {
  try { const v = +localStorage.getItem(`castle-journal-level-${gameId}`); if (v >= KEY && v <= ALL) return v; } catch (_) { /* private mode */ }
  return NORMAL;
}
function saveLevel(gameId, v) {
  try { localStorage.setItem(`castle-journal-level-${gameId}`, String(v)); } catch (_) { /* private mode */ }
}

// The summary of an impulse for its header (HTML): who, the card, the CP.
export function impulseSummary(g, tagCard, LABEL = TM_LABEL) {
  const d = g.start.action_data || {};
  const card = (x) => tagCard(x, `<strong>${esc(x.action_data?.card_name || 'a card')}</strong>`);
  let s;
  if (g.start.action_type === 'player_passed') s = d.once ? 'passes this impulse' : 'passes';
  else if (g.start.action_type === 'play_ops') s = `played ${card(g.start)} for ${d.ops_used ?? '?'} CP`;
  else s = `played ${card(g.start)} as an event${d.ops_used ? ` (+${d.ops_used} CP)` : ''}`;
  if (g.extra.length) s += ` + ${g.extra.map(card).join(' + ')}`;
  if (g.autoPass) s += ', then passes (empty hand)';
  // an impulse may hold many things: the other cards played in it, by him or by others
  const others = g.others || [];
  if (others.length) {
    const who = (x) => x.action_data?.faction && x.action_data.faction !== g.faction ? ` (${esc(LABEL[x.action_data.faction] || x.action_data.faction)})` : '';
    s += ` · also ${others.slice(0, 3).map(x => card(x) + who(x)).join(', ')}${others.length > 3 ? ` and ${others.length - 3} more` : ''}`;
  }
  return s;
}

/**
 * Draws the journal of a TM game into `box` (it empties it).
 *   entries    the journal, oldest first (already without the lines left out)
 *   opts       { gameId, buildLine(e) → element, isNew(e) → bool, isStruck(seq) → bool,
 *                tagCard(e, html) → html, onLevel(level), scheme (another game's: ie-journal.js) }
 */
export function renderTmJournal(box, entries, opts) {
  const { gameId, buildLine, isNew = () => false, isStruck = () => false, tagCard = (e, h) => h, onLevel,
    scheme: sc = TM_SCHEME } = opts;
  const lvlOf = sc.levelOf;
  const level = readLevel(gameId);
  box.innerHTML = '';
  const bar = document.createElement('div');
  bar.className = 'tmj-levels';
  bar.setAttribute('role', 'group');
  bar.setAttribute('aria-label', 'Detail of the journal');
  bar.innerHTML = `<span class="tmj-levels-label">Detail</span>` + sc.levels.map(l =>
    `<button type="button" class="tmj-level${l.id === level ? ' is-on' : ''}" data-level="${l.id}" aria-pressed="${l.id === level}" title="${esc(l.title)}">${l.label}</button>`).join('');
  box.appendChild(bar);
  bar.querySelectorAll('[data-level]').forEach(b => b.addEventListener('click', () => {
    const v = +b.dataset.level;
    if (v === readLevel(gameId)) return;
    saveLevel(gameId, v);
    if (onLevel) onLevel(v); else renderTmJournal(box, entries, opts);
  }));

  const groups = sc.group(entries, { isStruck });
  const list = document.createElement('div');
  list.className = 'tmj-list';
  box.appendChild(list);
  if (!groups.length) { list.innerHTML = '<p class="text-muted text-sm">No actions yet.</p>'; return; }

  const lastTurn = groups[groups.length - 1].turn;
  const showAll = _older.has(gameId);
  const shown = showAll ? groups : groups.filter(g => g.turn > lastTurn - SHOWN_TURNS);
  let turnShown = null;
  for (let i = shown.length - 1; i >= 0; i--) {         // newest first
    const g = shown[i];
    if (g.turn !== turnShown) {
      turnShown = g.turn;
      const t = document.createElement('div');
      t.className = 'tmj-turn';
      t.textContent = `Turn ${g.turn}`;
      list.appendChild(t);
    }
    list.appendChild(groupEl(g, i === shown.length - 1 && g === groups[groups.length - 1]));
  }
  const cut = lastTurn - SHOWN_TURNS;                  // the last turn behind the button
  if (groups[0].turn <= cut) {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'btn-ghost btn-sm tmj-older';
    const span = groups[0].turn === cut ? `Turn ${cut}` : `Turns ${groups[0].turn}–${cut}`;
    b.textContent = showAll ? `Hide ${span}` : `Show earlier: ${span}`;
    b.addEventListener('click', () => {
      if (showAll) _older.delete(gameId); else _older.add(gameId);
      renderTmJournal(box, entries, opts);
    });
    list.appendChild(b);
  }

  function groupEl(g, newest) {
    const vis = g.lines.filter(e => lvlOf(e.action_type) <= level);
    const fresh = vis.filter(isNew).length;
    const k = `${gameId}:${g.id}`;
    const isOpen = _open.has(k) ? _open.get(k) : newest;
    const det = document.createElement('details');
    det.className = `tmj-group tmj-${g.kind}${newest ? ' is-current' : ''}`;
    det.dataset.group = g.id;
    if (g.faction) det.style.setProperty('--pc', sc.color[g.faction] || '#888');
    let head;
    if (g.kind === 'impulse') {
      const over = g.done || (!newest && g.start.action_type !== 'player_passed');
      const state = over ? `<span class="tmj-state" title="Impulse over${g.cpLeft ? `: ${g.cpLeft} CP unspent` : ''}">✔</span>`
        : (newest && !g.closed ? '<span class="tmj-state is-live" title="The impulse is still going">now</span>' : '');
      head = `<span class="tmj-n">Impulse ${g.n}</span> ${power(g.faction, sc)} <span class="tmj-sum">${sc.impulseSummary(g, tagCard)}</span>${state}`;
    } else {
      const note = sc.phaseNote(g);
      head = `<span class="tmj-n">${esc(sc.phaseLabel(g.phase))}</span>` + (note ? ` <span class="tmj-sum">${esc(note)}</span>` : '');
    }
    const count = vis.length === g.lines.length ? `${vis.length}` : `${vis.length}/${g.lines.length}`;
    det.innerHTML = `<summary class="tmj-head"><span class="tmj-title">${head}</span>`
      + `${fresh ? `<span class="tmj-fresh" title="New since your last visit">${fresh} new</span>` : ''}`
      + `<span class="tmj-count" title="${vis.length} of ${g.lines.length} lines shown at this level">${count}</span></summary>`
      + `<div class="tmj-lines"></div>`;
    const lines = det.querySelector('.tmj-lines');
    let built = false;
    const build = () => {
      if (built) return;
      built = true;
      if (!vis.length) {
        lines.innerHTML = `<p class="tmj-empty">Nothing at this level (${g.lines.length} line${g.lines.length === 1 ? '' : 's'} in All).</p>`;
        return;
      }
      for (const e of vis) {                                   // in the order they happened
        // the Summary leaves out the notes typed with a card: they may not match what was done
        const x = level === KEY && sc.isPlay(e.action_type) && (e.action_data || {}).notes
          ? Object.assign({}, e, { action_data: Object.assign({}, e.action_data, { notes: '' }) }) : e;
        lines.appendChild(buildLine(x));
      }
    };
    // opening it here fires a toggle too: only a toggle by hand is remembered
    let mine = isOpen;
    if (isOpen) { det.open = true; build(); }
    det.addEventListener('toggle', () => {
      if (mine && det.open) { mine = false; return; }
      mine = false;
      _open.set(k, det.open);
      if (det.open) build();
    });
    return det;
  }
}
