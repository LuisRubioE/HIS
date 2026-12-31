// Imperial Elegy, phase IE-1: the sequence of play and the impulse menu
// (docs/CASTLE_IE_REGLAS_DISENO.md, sections 5 and 7). A minimal panel for the
// hand tab: the phase, whose impulse it is, the CP left, and the acting power's
// menu as buttons. Every option comes from the server with whether it is allowed
// now and why not (P1: one validator for the menu and the action), so this page
// decides nothing itself. A game that plays without the sequence shows nothing
// to its players; its moderator sees the switch.
//
// The page passes in its own API object and toast (one module instance each).

import { influenceRows } from './ie-influence.js?v=4';
import { BUILD_KINDS, buildMenuBlock } from './ie-build.js?v=4';
import { endChoicesBlock } from './ie-endphase.js?v=3';
import { warBlock } from './ie-war.js?v=6';
import { gwBlock } from './ie-gw.js?v=5';
import { eventLine, tieBlock, responseBlock, responseMode, windowForModerator } from './ie-events.js?v=2';

const ESC = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const CAP = (s) => (s === 'uk' ? 'UK' : String(s || '').charAt(0).toUpperCase() + String(s || '').slice(1));
const NAMES = { uk: 'the UK', austria: 'Austria-Hungary', ottoman: 'the Ottoman Empire' };
const MODES = ['off', 'warn', 'enforce'];
const GROUPS = { order: 'Order of play', cp: 'CP spending', influence: 'Influence and alliances', build: 'Building (recruit, fleets, forts, EFs)',
  move: 'Movement and pacification',
  war: 'War: the declaration, the maneuver, the peace',
  vp: 'VP when the rules score (warn: journal; enforce: the VP track)',
  gw: 'The Crisis and the Great War (trenches, GW actions, surrenders)' };

let _busy = false;
export const ieImpulseBusy = () => _busy;

export async function renderIeImpulse(box, { api, toast, gameId, faction, isModerator, isObserver, reload, chooseGoal, seats = [], table = null }) {
  let seq;
  try { seq = await api.ieSeq(gameId); }
  catch (e) { box.remove(); return; }
  if (!seq.on && !isModerator && !table) { box.remove(); return; }
  box.innerHTML = '';
  box.classList.add('panel', 'mb', 'ie-impulse');
  box.style.marginTop = '1rem';

  const title = document.createElement('div');
  title.className = 'section-title';
  title.textContent = 'Sequence of play';
  box.appendChild(title);
  const err = document.createElement('p');      // right under the title: a refusal is seen, whatever the panel's length
  err.className = 'error-msg';
  box.appendChild(err);

  const run = async (fn, okMsg) => {
    if (_busy) return;
    _busy = true; err.textContent = '';
    box.querySelectorAll('button, select, input').forEach(b => { b.disabled = true; });
    try {
      const out = await fn();
      const warns = (out && out.warnings) || [];
      // a roll (12.11): the toast says how it came out, not only what was ordered
      if (out && typeof out.success === 'boolean' && okMsg) okMsg = `${okMsg}: ${out.success ? 'success' : 'failed'} (${out.total}, needs ${out.target})`;
      if (warns.length) toast(warns.map(w => w.msg || w).join(' · '), 'notice');
      else if (okMsg) toast(okMsg, 'info');
      _busy = false;
      await reload();
      _keepInView();
    } catch (e) {
      _busy = false;
      box.querySelectorAll('button, select, input').forEach(b => { b.disabled = false; });
      err.textContent = e.message;
      err.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }
  };

  if (!seq.on && !isModerator) {               // nobody is asked anything here: what the table knows, and where things are
    title.textContent = 'The table now';
    box.appendChild(_freeTable(table, faction));
    return;
  }
  if (!seq.on) {
    const p = document.createElement('p');
    p.className = 'text-sm text-muted';
    p.textContent = 'This game plays without the sequence of play: impulses are not checked. Switch it on at the start of an Action Phase, before anyone has passed.';
    const b = document.createElement('button');
    b.className = 'btn-secondary btn-sm';
    b.textContent = 'Switch the sequence on';
    b.addEventListener('click', () => run(() => api.ieSeqSwitch(gameId, true, null), 'Sequence of play on'));
    box.append(p, b);
    return;
  }

  const st = seq.seq || {};
  const head = document.createElement('div');
  head.className = 'text-sm';
  const lines = [];
  if (seq.great_war) {
    lines.push('<span class="text-muted">The Great War: the sequence of play stands still; the Great War panel below runs its own (IE-7).</span>');
  } else {
    const w0 = seq.waiting || {};
    lines.push(`<strong>Turn ${ESC(st.turn)} · ${ESC(w0.phase || CAP(st.phase))}</strong>`);
    const imp = st.impulse || null;
    if (st.phase === 'action' && imp) {
      lines.push(`Impulse: <strong class="faction-${ESC(imp.active)}">${ESC(CAP(imp.active))}</strong>`
        + (imp.open && imp.card ? ` · ${ESC(imp.card.nid || imp.card.name || '')} · ${ESC(seq.cp_left ?? 0)} CP left` : ''));
      const passed = (imp.passed_in_row || []).length;
      if (passed) lines.push(`<span class="text-muted">Passed in a row: ${imp.passed_in_row.map(CAP).map(ESC).join(', ')}</span>`);
      if (st.war && !st.war.stage) lines.push(`<span style="color:#b00020">War declared by ${ESC(CAP(st.war.attacker))}: played by hand, then marked over.</span>`);
    }
    const w = seq.waiting || {};
    if ((w.who || []).length) lines.push(`<span class="text-muted">Waiting for: ${w.who.map(CAP).map(ESC).join(', ')}${w.what ? ` — ${ESC(w.what)}` : ''}</span>`);
  }
  head.innerHTML = lines.map(l => `<div>${l}</div>`).join('');
  box.appendChild(head);
  // the viewer's menu: its actions, the cards an event asks for, the response cards (none for an observer)
  // the moderator acts through a power somebody plays: the one of the impulse, or any
  const active = (st.impulse || {}).active;
  const seat = isObserver ? null : (faction !== 'moderator' && faction) || (isModerator ? (seats.includes(active) ? active : seats[0]) || null : null);
  let menu = null, menuErr = null;
  if (seat) { try { menu = await api.ieImpulseMenu(gameId, seat); } catch (e) { menuErr = e; } }
  const resp = (menu || {}).responses || {};
  const mod = isModerator && !isObserver;
  // a card's event under way, and the response cards asked for (ie-events.js)
  const now = eventLine(seq.event, { isModerator: mod, skip: () => run(() => api.ieAction(gameId, 'event_skip', {}, seat), 'Event ended') });
  if (now) box.appendChild(now);
  const tie = tieBlock(seq.tie, { mine: mod || (!!faction && (seq.tie || {}).power === faction),
    choose: (kind) => run(() => api.ieAllianceChoice(gameId, kind, mod ? null : faction), 'Choice made') });
  if (tie) box.appendChild(tie);
  if (mod) {
    const w = windowForModerator(resp, { close: () => run(() => api.ieAction(gameId, 'resp_close', {}, seat), 'The game goes on') });
    if (w) box.appendChild(w);
  } else {
    const q = responseBlock(resp, { respond: (args) => run(() => api.ieAction(gameId, 'respond', args, faction), args.card ? 'Card played' : 'Answered') });
    if (q) box.appendChild(q);
  }
  // IE-6: what the End Phase (or a stability loss, or an event) leaves to choose (ie-endphase.js)
  const choices = endChoicesBlock(seq, { faction, isModerator: mod, cards: (menu || {}).event_cards,
    answer: (as, args) => run(() => api.ieAction(gameId, 'end_choice', args, as), 'Choice made') });
  if (choices) box.appendChild(choices);
  // IE-5a/5c: the war under way, its choices, and the declaration in an impulse (ie-war.js)
  if (isObserver && st.war && st.war.stage) {          // the panel of the war is its players' (403)
    const p = document.createElement('div');
    p.className = 'text-sm';
    p.classList.add('ie-war-seen');
    p.innerHTML = `⚔️ <strong>War</strong>: ${ESC(NAMES[st.war.attacker] || CAP(st.war.attacker))} against ${ESC(NAMES[st.war.defender] || CAP(st.war.defender))}`;
    box.appendChild(p);
  }
  const held = !!seq.event || !!resp.awaited;          // an event or a response card first: no declaration of war meanwhile
  if (!seq.great_war && !isObserver && !(held && !st.war)) {
    const act = (st.impulse || {}).active;
    const war = await warBlock({ api, gameId, faction: isModerator && !isObserver ? (act || faction) : faction,
      isModerator, isObserver, run });
    if (war) box.appendChild(war);
  }
  // IE-7: the crisis roll (World Tension at 5) and the Great War's own sequence (ie-gw.js)
  const gwb = isObserver ? null : await gwBlock({ api, gameId, faction, isModerator, isObserver, run });
  if (gwb) box.appendChild(gwb);

  if (isModerator) {
    box.appendChild(_moderatorControls(seq, (rules, on) => run(() => api.ieSeqSwitch(gameId, on, rules), 'Sequence updated')));
    return;
  }
  if (isObserver || !faction) return;
  const when = responseMode(resp, { setMode: (mode) => run(() => api.ieAction(gameId, 'resp_mode', { mode }, faction), 'Saved') });
  if (seq.great_war) { if (when) box.appendChild(when); return; }
  if (menuErr) { err.textContent = menuErr.message; return; }
  if (!menu || !menu.on) return;
  const asks = _endPhaseAsks(menu, { choose: (kind, space) => run(() => api.ieMilitarism(gameId, kind, space, faction), 'Militarism chosen'), chooseGoal });
  if (asks) box.appendChild(asks);

  const act = (o, args) => run(() => api.ieAction(gameId, o.kind, args || o.args, faction), o.label);
  // IE-2b: the influence actions, one row per kind (ie-influence.js); the rest as buttons
  const inf = influenceRows(menu.options || [], act);
  // (a negotiated peace has its form, with the terms, in the war's box above)
  const deal = !!box.querySelector('.ie-war-negotiate');
  const rest = (menu.options || []).filter(o => !inf.taken.has(o) && o.kind !== 'end_choice'
    && !(deal && o.kind === 'war_end' && (o.args || {}).how === 'negotiated'));
  const ok = rest.filter(o => o.ok);
  const no = rest.filter(o => !o.ok).concat(inf.refused);

  if (menu.impulse) {
    const p = document.createElement('div');
    p.className = 'text-sm';
    p.style.margin = '.4rem 0';
    p.innerHTML = `Your impulse: ${ESC(menu.impulse.name || '')} (${ESC(menu.impulse.card || '')}) · <strong>${ESC(menu.impulse.left)}</strong> of ${ESC(menu.impulse.cp)} CP left`
      + ((menu.chain || []).length ? ` · CP Chain: ${menu.chain.map(c => `${ESC(c.name || c.nid)} (${ESC(c.cp)} CP)`).join(', ')}` : '');
    box.appendChild(p);
  }

  const list = document.createElement('div');
  list.style.cssText = 'display:flex;flex-wrap:wrap;gap:.35rem;margin:.4rem 0';
  for (const o of ok) {
    if (BUILD_KINDS.has(o.kind)) continue;          // below, with a choice of what and where
    if (o.kind === 'spend') { list.appendChild(_spendRow(o, act)); continue; }
    const b = document.createElement('button');
    // a response or combat event is always offered (its moment is on the card), never the button to press now
    const idle = o.kind === 'end_impulse' && menu.impulse && !(+menu.impulse.left > 0);
    b.className = o.moment ? 'btn-ghost btn-sm' : (o.kind === 'play' || o.kind === 'home_card' || idle) ? 'btn-primary btn-sm' : 'btn-secondary btn-sm';
    b.textContent = o.label + (o.kind === 'play' && o.cp != null && o.args.use === 'cp' ? ` · ${o.cp} CP` : '');
    if ((o.warn || []).length) {
      b.textContent = '⚠ ' + b.textContent;
      b.title = o.warn.map(w => w.msg || w).join('\n');
    } else if (o.moment) b.title = 'A response or combat card: its event is played at the moment its text names';
    b.addEventListener('click', () => act(o));
    list.appendChild(b);
  }
  inf.rows.forEach(r => list.appendChild(r));
  if (!ok.length && !inf.rows.length && !choices && !asks && !box.querySelector('.ie-war form, .ie-war button')) {
    const p = document.createElement('p');
    p.className = 'text-sm text-muted';
    p.textContent = 'Nothing to do now.';
    list.appendChild(p);
  }
  box.appendChild(list);
  const builds = ok.filter(o => BUILD_KINDS.has(o.kind));
  if (builds.length) box.appendChild(buildMenuBlock(builds, act));

  if (no.length) {
    const d = document.createElement('details');
    d.className = 'text-xs text-muted';
    const s = document.createElement('summary');
    s.textContent = `Not now (${no.length})`;
    d.appendChild(s);
    const ul = document.createElement('ul');
    ul.style.margin = '.2rem 0 0 1rem';
    for (const o of no) {
      const li = document.createElement('li');
      li.textContent = `${o.label}: ${o.why}`;
      ul.appendChild(li);
    }
    d.appendChild(ul);
    box.appendChild(d);
  }
  if (when) box.appendChild(when);
}

// The "Now" of a game without the sequence of play (a player, 29 Dec 2026: the tab was empty): the
// turn, who has passed, and the ways to what a player looks for.
//   table: { turn, war, over, players: [{ faction, passed }], go: { hand, journal, discard } }
const _POWER = { germany: 'Germany', uk: 'UK', france: 'France', austria: 'Austria-Hungary', russia: 'Russia', ottoman: 'Ottoman Empire' };
function _freeTable(t, faction) {
  const out = document.createElement('div');
  out.className = 'ie-free-now text-sm';
  const who = (on) => t.players.filter(p => !!p.passed === on).map(p => `<strong>${_POWER[p.faction] || p.faction}</strong>`).join(', ');
  const head = document.createElement('p');
  head.innerHTML = t.over ? '<strong>Game over</strong>' : `<strong>Turn ${+t.turn}</strong>${t.war ? ' · <span>The Great War</span>' : ''}`;
  out.appendChild(head);
  if (!t.over) {
    const p = document.createElement('p');
    const passed = who(true), still = who(false);
    p.innerHTML = (still ? `<span>Still in the turn:</span> <span>${still}</span>` : '<span>Everybody has passed.</span>')
      + (still && passed ? `<br><span>Passed:</span> <span>${passed}</span>` : '');
    out.appendChild(p);
  }
  if (!t.over) {
    const n = document.createElement('p');
    n.className = 'text-muted';
    n.textContent = 'This game plays without the sequence of play: CASTLE does not say whose impulse it is nor what you may do in it. The table keeps the order, as on a real board.';
    out.appendChild(n);
    if (!t.war) {
      const m = document.createElement('p');
      m.className = 'text-muted';
      m.textContent = 'The moderator may switch it on in this same tab, at the start of an Action Phase, before anyone has passed. From then on what you are asked appears here.';
      out.appendChild(m);
    }
  }
  const row = document.createElement('div');
  row.className = 'flex gap-sm flex-wrap mt-sm';
  for (const [k, label] of [['hand', 'My hand'], ['journal', 'Messages and dice'], ['discard', 'Discard pile']]) {
    if (!t.go[k] || (k === 'hand' && !faction)) continue;
    const b = document.createElement('button');
    b.type = 'button'; b.className = 'btn-ghost btn-sm'; b.dataset.go = k; b.textContent = label;
    b.addEventListener('click', t.go[k]);
    row.appendChild(b);
  }
  out.appendChild(row);
  return out;
}

// After an action the panel is drawn again, shorter (the last CP spent): on a phone the reader was
// left further down, at the journal. Back to it only when it is off the screen.
function _keepInView() {
  const el = document.getElementById('ie-impulse');
  if (!el || window.innerWidth > 1100) return;
  const r = el.getBoundingClientRect();
  if (r.height && (r.bottom < 120 || r.top > window.innerHeight)) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
}

// What the End Phase asks of this power (actions.py end_phase_asks): its Militarism (20.1) and
// its National Goal (2.4.1; the page's own dialog chooses it, chooseGoal). The bar's "Show me"
// brings the player here.
function _endPhaseAsks(menu, { choose, chooseGoal }) {
  const m = menu.militarism, goal = menu.national_goal && chooseGoal;
  if (!m && !goal) return null;
  const box = document.createElement('div');
  box.classList.add('ie-end-choices', 'ie-end-asks', 'text-sm');
  if (m) {
    const c = m.chosen;
    const head = document.createElement('div');
    head.innerHTML = c ? '<strong>Your Militarism (20.1) is chosen.</strong> You may change it until every power has chosen.'
      : '<strong>Choose your Militarism (20.1)</strong>: an army step, or one of your forts kept from degrading.';
    box.appendChild(head);
    const row = document.createElement('div');
    row.className = 'ie-end-asks-row';
    for (const o of m.options || []) {
      const on = !!c && c.kind === o.kind && (c.space || null) === (o.space || null);
      const b = document.createElement('button');
      b.type = 'button';
      b.className = on || c ? 'btn-ghost btn-sm' : 'btn-secondary btn-sm';
      b.dataset.mil = o.space ? `${o.kind}:${o.space}` : o.kind;
      b.textContent = (on ? '✓ ' : '') + o.label;
      if (on) b.setAttribute('aria-pressed', 'true');
      if (o.kind === 'army') b.title = 'A reserve or standing army, like a recruitment of 1 CP: you are asked which when the End Phase runs (20.1)';
      b.addEventListener('click', () => choose(o.kind, o.space || null));
      row.appendChild(b);
    }
    box.appendChild(row);
  }
  if (goal) {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'btn-primary btn-sm';
    b.dataset.ieGoal = '';
    b.textContent = '🎯 Choose your National Goal';
    b.addEventListener('click', () => chooseGoal());
    box.appendChild(b);
  }
  return box;
}

// A CP action of 12.1: its name, how many CP (within its range) and the button.
function _spendRow(o, act) {
  const row = document.createElement('span');
  row.style.cssText = 'display:inline-flex;align-items:center;gap:.2rem;border:1px solid var(--border, #ccc);border-radius:4px;padding:0 .25rem';
  const lo = Math.max(1, o.low || 1), hi = Math.max(lo, o.high || lo);
  const b = document.createElement('button');
  b.className = 'btn-ghost btn-sm';
  b.textContent = (o.warn || []).length ? '⚠ ' + o.label : o.label;
  if ((o.warn || []).length) b.title = o.warn.map(w => w.msg || w).join('\n');
  let input = null;
  if (hi > lo) {
    input = document.createElement('input');
    input.type = 'number'; input.min = String(lo); input.max = String(hi); input.value = String(lo);
    input.style.cssText = 'width:4.2rem;padding:.15rem .3rem;text-align:center';   // the number readable beside its arrows
    input.setAttribute('aria-label', `${o.label}: CP`);
  }
  const cpLabel = document.createElement('span');
  cpLabel.className = 'text-xs text-muted';
  cpLabel.textContent = hi > lo ? 'CP' : `${lo} CP`;
  b.addEventListener('click', () => {
    const cp = input ? Math.min(hi, Math.max(lo, parseInt(input.value, 10) || lo)) : lo;
    act(o, Object.assign({}, o.args, { cp }));
  });
  row.append(b);
  if (input) row.append(input);
  row.append(cpLabel);
  return row;
}

// The moderator: the sequence off, and each rule group's mode (off, warn, enforce).
function _moderatorControls(seq, apply) {
  const wrap = document.createElement('div');
  wrap.style.cssText = 'display:flex;flex-wrap:wrap;gap:.6rem;align-items:center;margin:.5rem 0';
  const rules = seq.rules || {};
  const sel = {};
  for (const [g, label] of Object.entries(GROUPS)) {
    const l = document.createElement('label');
    l.className = 'text-sm';
    l.textContent = label + ' ';
    const s = document.createElement('select');
    for (const m of MODES) {
      const op = document.createElement('option');
      op.value = m; op.textContent = m; if ((rules[g] || 'warn') === m) op.selected = true;
      s.appendChild(op);
    }
    sel[g] = s;
    l.appendChild(s);
    wrap.appendChild(l);
  }
  const l = document.createElement('label');
  l.className = 'text-sm';
  l.textContent = 'Held card ';
  const s = document.createElement('select');
  for (const [v, t] of [['extra', 'extra (on top of the deal)'], ['counts', 'counts in the deal']]) {
    const op = document.createElement('option');
    op.value = v; op.textContent = t; if ((rules.saved_card || 'extra') === v) op.selected = true;
    s.appendChild(op);
  }
  sel.saved_card = s;
  l.appendChild(s);
  wrap.appendChild(l);
  // what the server does by itself (sequence.py AUTO): a game that had the sequence before
  // 22 Dec 2026 has none until its moderator ticks them
  const auto = {};
  for (const [k, t] of [['end', 'The End Phase by itself (ports, excess armies, independence...)'],
    ['move', 'Moves from the map only (no declared moves); builds place pacification markers'],
    ['war', 'Wars by themselves (naval battles on entering a box, the end of the maneuver, the peace)'],
    ['gw', 'The Great War by itself (a crisis detonates it; the Outbreak, budgets, order, steps and GW turns)'],
    ['map', 'Players place influence, diplomacy, ally, control and MPIT markers by the actions (hand edits judged)'],
    ['nat', 'National characteristics (2-CP pacification, India, City of Light, Third Republic CP, Napoleon\'s Legacy)'],
    ['events', 'The cards\' events resolve themselves (rolls, choices, markers)'],
    ['responses', 'Response and combat cards are asked for at their moment, in private'],
    ['hand', 'What the wars and the End Phase still left by hand (free moves after a war, joint naval operations, army steps...)'],
    ['board', 'Nothing by hand for the players: the board, the CP counts and the cards change only by the actions (with all the rest on, and the order of play in enforce)']]) {
    const a = document.createElement('label');
    a.className = 'text-sm';
    const c = document.createElement('input');
    c.type = 'checkbox'; c.checked = (seq.auto || []).includes(k); c.dataset.auto = k;
    auto[k] = c;
    a.append(c, ' ' + t);
    wrap.appendChild(a);
  }
  // 23 Dec 2026: in "enforce" only the unequivocal rules are refused; a reading only warns
  const note = document.createElement('div');
  note.className = 'text-sm text-muted ie-readings-note';
  note.style.cssText = 'flex-basis:100%';
  const counts = Object.entries(seq.readings || {}).filter(([, v]) => v && v[0])
    .map(([g, v]) => `${g} ${v[0]}/${v[1]}`).join(', ');
  note.textContent = 'Readings (rules that rest on our interpretation or an open table question) only warn, even in enforce'
    + (counts ? ` (${counts}).` : '.');
  wrap.appendChild(note);
  const save = document.createElement('button');
  save.className = 'btn-secondary btn-sm';
  save.textContent = 'Apply';
  save.addEventListener('click', () => apply({ ...Object.fromEntries(Object.entries(sel).map(([k, v]) => [k, v.value])),
    auto: Object.keys(auto).filter(k => auto[k].checked) }, null));
  const off = document.createElement('button');
  off.className = 'btn-ghost btn-sm';
  off.textContent = 'Switch the sequence off';
  off.addEventListener('click', () => apply(null, false));
  wrap.append(save, off);
  return wrap;
}
