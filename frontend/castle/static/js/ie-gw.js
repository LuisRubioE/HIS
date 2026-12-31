// Imperial Elegy, phase IE-7: the Crisis and the Great War panel (backend games/ie/gw.py,
// gw_db.py, routers/ie_gw.py). Before the Great War, when World Tension stands at 5, the
// Crisis roll (23.0): the row of the event that took it there, the server rolls. During it,
// the Great War's own sequence: the GW turn and its step, the alliances, the turn order, the
// budgets, the trench battle markers, what to remember in this step (without the server's
// automatic Great War, what the table does by hand), and this viewer's options (the GW actions
// of 27.5, the declarations of 32.4, the moderator's controls). What an action needs (which
// unit, which space) is asked by the server.
//
// Everything it offers comes from the server with the POST's own verdict (P1); the panel
// decides nothing. Its choices (the National Will, the order of an alliance, the budget given
// to an ally, a neutral's choice) are the sequence's choices, in the impulse panel's form
// (ie-endphase.js); the Maneuver Step's moves are the map's (ie-war-moves.js). The viewer's
// GW cards are its own only (P13).

const ESC = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const POWERS = ['germany', 'uk', 'france', 'austria', 'russia', 'ottoman'];
const TRENCH = [['deadlock', 'Deadlock'], ['defender', 'Defender advantage'], ['attacker', 'Attacker advantage'], ['remove', 'Remove']];

const warnTitle = (o) => (o.warn || []).map(w => w.msg || w).join('\n');
const mark = (o, text) => ((o.warn || []).length ? '⚠ ' : '') + text;

// The panel for this viewer, or null when there is nothing to show. run(fn, okMsg) is the
// impulse panel's: one request at a time.
export async function gwBlock({ api, gameId, faction, isModerator, isObserver, run }) {
  const as = POWERS.includes(faction) ? faction : POWERS[0];
  let v;
  try { v = await api.ieGwPanel(gameId, as); }
  catch (e) { return null; }
  if (!v || !v.on) return null;
  if (!v.great_war && !v.crisis) return null;
  const mod = isModerator && !isObserver;
  const pn = (p) => (v.names || {})[p] || p;
  const post = (kind, args, who, msg) => run(() => api.ieAction(gameId, kind, args || {}, who || as), msg);

  const box = document.createElement('div');
  box.className = 'ie-gw';
  box.dataset.stage = v.great_war ? (v.stage || 'unstarted') : 'crisis';
  box.style.cssText = 'margin:.5rem 0;padding:.5rem;border:1px solid #5b3a8c;border-radius:6px;background:rgba(91,58,140,.06)';
  const title = document.createElement('div');
  title.className = 'text-sm';
  title.innerHTML = `<strong>${v.great_war ? 'The Great War' : 'The Crisis (23.0)'}</strong>`
    + (v.auto ? '' : ' <span class="text-muted">(the moderator carries each step on)</span>')
    + (v.mode && v.mode !== 'warn' ? ` <span class="text-muted">· rules: ${ESC(v.mode)}</span>` : '');
  box.appendChild(title);

  if (!v.great_war) {
    if (!isObserver) box.appendChild(_crisis(v.crisis, post));
    return box;
  }
  if (!v.started) {
    const p = document.createElement('div');
    p.className = 'text-sm text-muted';
    p.textContent = "The Great War has begun; its own sequence (the Outbreak, the GW turns) has not started.";
    box.appendChild(p);
    if (mod) box.appendChild(_buttons(v.options || [], post));
    return box;
  }
  box.appendChild(_summary(v, pn));
  if (v.mine && (v.mine.gw_cards || []).length) {
    const m = document.createElement('div');
    m.className = 'text-xs text-muted ie-gw-mine';
    m.textContent = `Your GW card${v.mine.gw_cards.length > 1 ? 's' : ''}: ${v.mine.gw_cards.map(c => `${c.name} (${c.nid})`).join(', ')}`;
    box.appendChild(m);
  }
  box.appendChild(_notes(v.notes || [], v.auto));
  if (!isObserver) {
    const opts = (v.options || []).filter(o => mod || !['gw_step', 'gw_surrender', 'gw_bonus', 'gw_impulse', 'gw_start'].includes(o.kind));
    if (opts.length) box.appendChild(_buttons(opts, post));
    if (mod || (v.stage === 'maneuver' && !v.auto)) box.appendChild(_trench(v, post));
  }
  return box;
}

function _summary(v, pn) {
  const d = document.createElement('div');
  d.className = 'text-sm ie-gw-summary';
  const lines = [];
  lines.push(`<span class="ie-gw-stage" data-stage="${ESC(v.stage)}">GW turn ${ESC(v.war_turn)} · ${ESC(v.stage_label || v.stage)}</span>`);
  const sd = v.sides || {};
  const out = new Set(v.surrendered || []);
  const list = (ps) => (ps || []).map(p => `<span class="faction-${ESC(p)}">${ESC(pn(p))}${out.has(p) ? ' (surrendered)' : ''}</span>`).join(', ') || '—';
  lines.push(`${ESC((v.alliances || {}).ta || 'Triple Alliance')}: ${list(sd.ta)}`);
  lines.push(`${ESC((v.alliances || {}).te || 'Triple Entente')}: ${list(sd.te)}`);
  if ((v.neutral || []).length) lines.push(`<span class="text-muted">Neutral: ${list(v.neutral)}</span>`);
  const w = v.war;
  const budget = (w && w.budget) || v.budget || {};
  const order = v.slots ? v.slots.map(s => s.id) : (v.order || []);      // 25.7.1: with the bonus impulses in their places
  if (order.length) {
    lines.push(`Order: ${order.map(p => {
      const b = budget[p];
      const t = w && w.turn_of === p;
      return `${t ? '<strong>' : ''}${ESC(pn(p))}${b != null ? ` (${ESC(b)})` : ''}${t ? '</strong>' : ''}`;
    }).join(' → ')}`);
  }
  if (w && w.turn_of) lines.push(`<strong class="ie-gw-turn">To act: ${ESC(pn(w.turn_of))}</strong> <span class="text-muted">(the moves from the map; the GW actions below)</span>`);
  for (const x of v.later || []) lines.push(`<span class="ie-gw-second">🃏 ${ESC(pn(x.who))}: the event of ${ESC(x.name)} takes place after the action of this impulse (27.2)</span>`);
  if (v.second) lines.push(`<span class="ie-gw-second">🃏 ${ESC(pn(v.second))}: the Great War card gives two actions in this impulse (27.1)</span>`);
  const ind = Object.entries(v.ind_max || {});
  if (ind.length) lines.push(`<span class="text-muted ie-gw-blockade">Blockade (29.1), maximum industry: ${ind.map(([p, n]) => `${ESC(pn(p))} ${ESC(n)}`).join(', ')}</span>`);
  const bonus = Object.entries(v.bonus_cp || {}).filter(([, n]) => n);
  if (bonus.length) lines.push(`<span class="text-muted">Next Planning Step: ${bonus.map(([p, n]) => `${ESC(pn(p))} ${n > 0 ? '+' : ''}${ESC(n)}`).join(', ')}</span>`);
  const tr = v.trenches || {};
  lines.push(`<span class="text-muted">Trenches: ${tr.spaces ? `${ESC(tr.spaces)} spaces (every key)` : `none until GW turn ${ESC(tr.from)}`}`
    + `${(tr.battles || []).length ? ` · battle markers: ${tr.battles.map(b => `${ESC(b.name)} (${ESC(b.state)})`).join(', ')}` : ''}</span>`);
  // 26.1: the combat cards in front of a power (public: who holds which, face down or up)
  if ((v.combat || []).length) lines.push(`<span class="text-muted">Combat cards: ${v.combat.map(c => `${ESC(c.name || c.nid)} in front of ${ESC(pn(c.holder))} (${c.face_up ? 'face up' : 'face down'})`).join(', ')}</span>`);
  if ((v.suggested || []).length) lines.push(`<span style="color:#b00020">Should surrender (30.1): ${v.suggested.map(pn).map(ESC).join(', ')}</span>`);
  const wt = v.waiting || {};
  if ((wt.who || []).length) lines.push(`<span class="text-muted">Waiting for: ${wt.who.map(pn).map(ESC).join(', ')}${wt.what ? ` — ${ESC(wt.what)}` : ''}</span>`);
  if (v.result) lines.push(`<strong>Result: ${(v.result.winners || []).map(pn).map(ESC).join(', ')}</strong>`);
  d.innerHTML = lines.map(l => `<div>${l}</div>`).join('');
  return d;
}

// What to remember in this step; without the automatic Great War, what the table does by hand.
function _notes(notes, auto) {
  const d = document.createElement('div');
  d.className = 'text-xs ie-gw-notes';
  if (!notes.length) return d;
  d.style.cssText = 'margin:.3rem 0;padding-top:.3rem;border-top:1px dashed rgba(0,0,0,.15)';
  d.innerHTML = `<div class="text-muted">${auto ? 'Remember in this step:' : 'By hand in this step:'}</div>`
    + notes.map(n => `<div data-note="${ESC(n.id)}">${auto ? '·' : '☐'} ${ESC(n.text)} <span class="text-muted">(${ESC(n.rule)})</span></div>`).join('');
  return d;
}

function _buttons(opts, post) {
  const row = document.createElement('div');
  row.className = 'ie-gw-options';
  row.style.cssText = 'display:flex;flex-wrap:wrap;gap:.3rem;margin-top:.4rem';
  for (const o of opts) {
    const b = document.createElement('button');
    b.className = o.ok ? 'btn-secondary btn-sm' : 'btn-ghost btn-sm';
    b.textContent = mark(o, o.label);
    b.dataset.kind = o.kind;
    if (!o.ok) { b.disabled = true; b.title = o.why || ''; }
    else if ((o.warn || []).length) b.title = warnTitle(o);
    b.addEventListener('click', () => post(o.kind, o.args, null, o.label));
    row.appendChild(b);
  }
  return row;
}

// The Crisis roll: the row (the event that raised World Tension to 5, the server's guess
// first), International Conference's +2 if played with it, then the server rolls.
function _crisis(c, post) {
  const f = document.createElement('div');
  f.className = 'ie-gw-crisis text-sm';
  const head = document.createElement('div');
  head.innerHTML = `World Tension: <strong>${ESC(c.wtt)}</strong>`
    + (c.last ? ` · last roll: ${ESC(c.last.text || '')}` : '')
    + (c.ic_used ? ' <span class="text-muted">(the International Conference has happened)</span>' : '');
  f.appendChild(head);
  const l = document.createElement('label');
  l.textContent = 'Row ';
  const s = document.createElement('select');
  s.className = 'ie-gw-row';
  for (const r of c.rows || []) {
    const op = document.createElement('option');
    op.value = r.row;
    op.textContent = mark(r, `${r.label} (${(r.cards || []).join(', ')})`);
    op.disabled = !r.ok;
    op.title = r.ok ? warnTitle(r) : r.why || '';
    if (r.default) op.selected = true;
    s.appendChild(op);
  }
  l.appendChild(s);
  const k = document.createElement('label');
  k.style.marginLeft = '.6rem';
  const cb = document.createElement('input');
  cb.type = 'checkbox';
  cb.className = 'ie-gw-conference';
  k.append(cb, ` International Conference played (+${c.conference_drm})`);
  const b = document.createElement('button');
  b.className = 'btn-primary btn-sm ie-gw-roll';
  b.style.marginLeft = '.6rem';
  b.textContent = 'Roll the crisis';
  b.addEventListener('click', () => post('gw_crisis', { row: s.value, conference: cb.checked }, null, 'Crisis rolled'));
  f.append(l, ...(c.asked ? [] : [k]), b);          // asked: International Conference has its own private question
  return f;
}

// A trench battle marker set by hand (28.1.1; IE-R40: the states' rules are the table's).
function _trench(v, post) {
  const f = document.createElement('div');
  f.className = 'ie-gw-trench text-xs';
  f.style.cssText = 'margin-top:.4rem';
  const i = document.createElement('input');
  i.type = 'text';
  i.placeholder = 'space id (e.g. paris)';
  i.className = 'ie-gw-trench-space';
  i.style.width = '10rem';
  const s = document.createElement('select');
  for (const [k, t] of TRENCH) {
    const op = document.createElement('option');
    op.value = k; op.textContent = t;
    s.appendChild(op);
  }
  const b = document.createElement('button');
  b.className = 'btn-ghost btn-sm';
  b.textContent = 'Set the trench battle marker';
  b.addEventListener('click', () => post('gw_trench', { space: i.value.trim(), state: s.value }, null, 'Trench battle marker set'));
  f.append('Trench battle marker: ', i, ' ', s, ' ', b);
  return f;
}
