// Imperial Elegy, phase IE-5a and IE-5c: the war panel (backend games/ie/war.py, war_db.py,
// routers/ie_war.py; the maneuver is ie-war-moves.js). It shows the war under way (its sides, its stage, the cards played
// for it, the initiative and the budgets of the maneuver, the victory), what this power
// must decide for it, and, in an impulse with no war, the form that declares one.
//
// Everything it offers comes from the server with the POST's own verdict (P1): the powers
// a war may be declared on, the aims, the targets (GET /ie/war/declare-targets), each answer to a
// war's choice (the cards a player may play come from its own hand, and only the player
// and the moderator see them, P13). The panel decides nothing; it posts what the server
// listed (POST /ie/action: war_declare, end_choice, war_step, war_over).

const ESC = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const POWERS = ['germany', 'uk', 'france', 'austria', 'russia', 'ottoman'];
const STEP = { aim: 'the War Aim Step', aid: 'seeking aid', calls_att: "the attacker's calls", calls_def: "the defender's calls",
  shift: 'the alliance shift', budget: 'the budgets', victory: 'the Victory Step', treaty: 'the treaty',
  national: 'national characteristics', award: 'what the treaty gives an ally', demob: 'the Demobilization Step',
  free: 'the free moves', india: 'the Indian armies', truce: 'the truces' };

let _n = 0;
// The declaration being filled in, per game: the impulse panel redraws on every write (the
// live channel), and the form must survive it.
const _draft = {};

const warnTitle = (o) => (o.warn || []).map(w => w.msg || w).join('\n');
const mark = (o, text) => ((o.warn || []).length ? '⚠ ' : '') + text;
const noUpto = (args) => Object.fromEntries(Object.entries(args || {}).filter(([k]) => k !== '_upto'));

// The war panel for this viewer, or null when there is nothing to show (no war, no
// declaration to make). run(fn, okMsg) is the impulse panel's: one request at a time.
export async function warBlock({ api, gameId, faction, isModerator, isObserver, run }) {
  let v;
  // the moderator, with no impulse under way, reads it through any seat: it judges everything (P9)
  if (isModerator && !POWERS.includes(faction)) faction = POWERS[0];
  try { v = await api.ieWarPanel(gameId, faction); }
  catch (e) { return null; }
  if (!v || !v.on) return null;
  const w = v.war;
  const staged = !!v.staged;
  const mod = isModerator && !isObserver;
  if (!w && !v.declare) return null;
  const box = document.createElement('div');
  box.className = 'ie-war';
  box.dataset.stage = staged ? w.stage : (w ? 'by-hand' : 'none');
  box.style.cssText = 'margin:.5rem 0;padding:.5rem;border:1px solid #b00020;border-radius:6px;background:rgba(176,0,32,.05)';
  const title = document.createElement('div');
  title.className = 'text-sm';
  title.innerHTML = '<strong>War</strong>'
    + (v.auto ? '' : ' <span class="text-muted">(the moderator carries each step on)</span>')
    + (v.mode && v.mode !== 'warn' ? ` <span class="text-muted">· rules: ${ESC(v.mode)}</span>` : '');
  box.appendChild(title);
  const as = POWERS.includes(faction) ? faction : POWERS[0];
  const post = (kind, args, who, msg) => run(() => api.ieAction(gameId, kind, noUpto(args), who || as), msg);
  const pn = (p) => (v.names?.powers || {})[p] || { bonus_ta: "the Triple Alliance's bonus impulse", bonus_te: "the Triple Entente's bonus impulse" }[String(p).slice(0, 8)] || p;

  if (w) box.appendChild(_summary(v, w, staged, pn));
  if (v.negotiate) box.appendChild(_negotiate(v.negotiate, { gameId, post, pn }));
  for (const c of v.choices || []) box.appendChild(_choice(c, { faction, mod, post, pn }));
  if (mod && w) box.appendChild(_moderator(v, w, staged, post));
  if (v.declare && !isObserver && (faction || mod)) box.appendChild(_declare(v, { api, gameId, faction: as, post }));
  return box;
}

function _summary(v, w, staged, pn) {
  const d = document.createElement('div');
  d.className = 'text-sm ie-war-summary';
  const lines = [];
  if (!staged) {
    // declared in the ledger alone (IE-1): the sequence's own line says it is played by hand
    if (v.declare && v.declare.completing) lines.push('<span class="text-muted">Name its defender, aim and targets below and the server runs it.</span>');
  } else {
    const aim = (v.labels?.aims || {})[w.aim] || w.aim;
    const tg = (w.targets || []).map(t => (v.names?.spaces || {})[t] || t).join(', ');
    lines.push(`<strong class="faction-${ESC(w.attacker)}">${ESC(pn(w.attacker))}</strong> against `
      + `<strong class="faction-${ESC(w.defender)}">${ESC(pn(w.defender))}</strong>: ${ESC(aim)}${tg ? `, ${ESC(tg)}` : ''}`);
    const stage = (v.labels?.stages || {})[w.stage] || w.stage;
    lines.push(`<span class="ie-war-stage" data-stage="${ESC(w.stage)}">Stage: ${ESC(stage)}${w.step && STEP[w.step] ? ` · ${ESC(STEP[w.step])}` : ''}</span>`);
    const sides = w.sides || {};
    lines.push(`Attacker: ${(sides.attacker || []).map(pn).map(ESC).join(', ') || '—'} · Defender: ${(sides.defender || []).map(pn).map(ESC).join(', ') || '—'}`);
    const cards = Object.entries(w.cards || {});
    if (cards.length) lines.push(`<span class="text-muted">Cards for the war: ${cards.map(([p, c]) => `${ESC(pn(p))} ${ESC(c.nid || '?')} (${ESC(c.cp)} CP)`).join(', ')}</span>`);
    if ((w.initiative || []).length) {
      lines.push(`Initiative: ${w.initiative.map(p => `${ESC(pn(p))} (budget ${ESC((w.budget || {})[p] ?? 0)})`).join(', ')}`
        + (w.turn_of ? ` · <strong>to act: ${ESC(pn(w.turn_of))}</strong>` : ''));
    }
    const vic = (w.peace || {}).victory;
    if (vic) lines.push(`Victory: ${ESC((v.labels?.victory || {})[vic.type] || vic.type)}${vic.winner ? ` for the ${ESC(vic.winner)}` : ''}${vic.options ? `, ${ESC(vic.options)} treaty option${vic.options > 1 ? 's' : ''}` : ''}`);
  }
  d.innerHTML = lines.map(l => `<div>${l}</div>`).join('');
  return d;
}

// One of the war's choices: its whole answers as buttons (a card's included), or, for a
// treaty of several options, the options to tick and the server's check on submit.
function _choice(c, { faction, mod, post, pn }) {
  const f = document.createElement('div');
  f.className = 'ie-war-choice text-sm';
  f.dataset.choice = c.id;
  f.dataset.kind = c.kind;
  f.style.cssText = 'margin:.4rem 0;padding-top:.3rem;border-top:1px dashed rgba(0,0,0,.15)';
  const who = c.who === 'moderator' ? 'Moderator' : pn(c.who);
  const head = document.createElement('div');
  head.innerHTML = (mod && c.who !== faction ? `<span class="faction-${ESC(c.who)}">${ESC(who)}</span>: ` : '')
    + `${ESC(c.msg)} <span class="text-muted">(${ESC(c.rule)})</span>`;
  f.appendChild(head);
  const seatOf = POWERS.includes(c.who) ? c.who : null;
  const pick = Number(c.pick || 1);
  if (pick > 1) {
    const name = `ie-war-${++_n}`;
    const def = new Set(c.default || []);
    for (const o of c.options || []) {
      const l = document.createElement('label');
      l.style.cssText = 'display:inline-flex;align-items:center;gap:.25rem;margin:.15rem .6rem .15rem 0';
      const i = document.createElement('input');
      i.type = 'checkbox'; i.name = name; i.value = o.id; i.checked = def.has(o.id);
      l.append(i, document.createTextNode(o.label));
      f.appendChild(l);
    }
    const b = document.createElement('button');
    b.className = 'btn-primary btn-sm';
    b.textContent = `Confirm (${pick})`;
    b.addEventListener('click', () => post('end_choice', { id: c.id, picks: [...f.querySelectorAll('input:checked')].map(i => i.value) },
      seatOf, 'Treaty signed'));
    f.appendChild(b);
    return f;
  }
  const row = document.createElement('div');
  row.style.cssText = 'display:flex;flex-wrap:wrap;gap:.3rem;margin-top:.25rem';
  for (const a of c.answers || []) {
    const b = document.createElement('button');
    b.className = a.args.card != null ? 'btn-primary btn-sm' : 'btn-secondary btn-sm';
    b.textContent = mark(a, a.label);
    b.dataset.answer = (a.args.picks || []).join(',');
    if (!a.ok) { b.disabled = true; b.title = a.why || ''; }
    else if ((a.warn || []).length) b.title = warnTitle(a);
    b.addEventListener('click', () => post(a.kind, a.args, seatOf, 'Answered'));
    row.appendChild(b);
  }
  f.appendChild(row);
  return f;
}

// IE-5 (15.5, H-32): a negotiated peace and its terms, binding: the side that takes treaty
// options, how many (0 to 2), the rest in words. The other side's offer is accepted as made;
// different terms are a counter-offer. The server judges both (P1).
const _peace = {};
function _negotiate(n, { gameId, post, pn }) {
  const f = document.createElement('div');
  f.className = 'ie-war-negotiate text-sm';
  f.style.cssText = 'margin:.4rem 0;padding-top:.3rem;border-top:1px dashed rgba(0,0,0,.15)';
  const d = _peace[gameId] || (_peace[gameId] = { winner: '', options: '0', terms: '', picks: ['', ''] });
  let h = '<div><strong>Negotiated peace</strong> <span class="text-muted">(15.5; its terms are binding, H-32)</span></div>';
  if (n.theirs) h += `<div class="ie-war-offer">${ESC(pn(n.theirs.by))} offers a negotiated peace${ESC(n.text || '')}</div>`;
  else if (n.mine) h += `<div class="ie-war-offer text-muted">Your offer${ESC(n.text || '')}: waiting for the other side</div>`;
  const side = (s) => `the ${s}'s side (${ESC(pn(n.sides[s]))})`;
  h += `<div style="display:flex;flex-wrap:wrap;gap:.3rem;align-items:center;margin-top:.25rem">
    <select class="ie-war-deal-winner" title="The side that takes treaty options (16.2)"><option value="">No treaty options</option>
      <option value="attacker">Options for ${side('attacker')}</option><option value="defender">Options for ${side('defender')}</option></select>
    <select class="ie-war-deal-options" title="How many treaty options (16.1)">${[0, 1, 2].map(k => `<option value="${k}">${k} option${k === 1 ? '' : 's'}</option>`).join('')}</select>
    <span class="ie-war-deal-picks" style="display:inline-flex;flex-wrap:wrap;gap:.3rem"></span>
    <input class="ie-war-deal-terms" maxlength="300" placeholder="The rest of the terms, in words" style="flex:1;min-width:12rem"></div>
    <div style="display:flex;flex-wrap:wrap;gap:.3rem;margin-top:.25rem"></div>`;
  f.innerHTML = h;
  const win = f.querySelector('.ie-war-deal-winner'), opt = f.querySelector('.ie-war-deal-options'), terms = f.querySelector('.ie-war-deal-terms');
  win.value = d.winner; opt.value = d.options; terms.value = d.terms;
  // 16.1.4: each option may be named now (binding), or left for its side to choose at the peace
  const named = () => {
    const box = f.querySelector('.ie-war-deal-picks');
    const list = ((n.treaty || {})[win.value]) || [];
    box.replaceChildren();
    for (let k = 0; list.length && k < Number(opt.value || 0); k++) {
      const s = document.createElement('select');
      s.className = 'ie-war-deal-pick';
      s.title = 'A treaty option named here is binding (16.1.4)';
      s.append(new Option('Its side chooses at the peace', ''), ...list.map(o => new Option(o.label, o.id)));
      s.value = list.some(o => o.id === d.picks[k]) ? d.picks[k] : '';
      s.addEventListener('change', () => { d.picks[k] = s.value; });
      box.appendChild(s);
    }
  };
  win.addEventListener('change', () => { d.winner = win.value; d.picks = ['', '']; named(); });
  opt.addEventListener('change', () => { d.options = opt.value; named(); });
  named();
  terms.addEventListener('input', () => { d.terms = terms.value; });
  const picked = () => [...f.querySelectorAll('.ie-war-deal-pick')].map(s => s.value).filter(Boolean);
  const row = f.lastElementChild;
  const btn = (o, cls, args) => {
    const b = document.createElement('button');
    b.className = cls;
    b.textContent = mark(o, o.label);
    if (!o.ok) { b.disabled = true; b.title = o.why || ''; } else if ((o.warn || []).length) b.title = warnTitle(o);
    b.addEventListener('click', () => post(o.kind, args(), null, o.label));
    return b;
  };
  if (n.accept) row.appendChild(btn(n.accept, 'btn-primary btn-sm ie-war-deal-accept', () => n.accept.args));
  row.appendChild(btn(n.offer, 'btn-secondary btn-sm ie-war-deal-offer',
    () => ({ how: 'negotiated', winner: win.value || null, options: Number(opt.value || 0), terms: terms.value,
      ...(picked().length ? { picks: picked() } : {}) })));
  return f;
}

// The moderator: carry the war on (5a, 5c; the maneuver's own buttons are ie-war-moves.js), or end it by hand.
function _moderator(v, w, staged, post) {
  const row = document.createElement('div');
  row.className = 'ie-war-mod';
  row.style.cssText = 'display:flex;flex-wrap:wrap;gap:.3rem;margin-top:.4rem';
  const btn = (o, cls) => {
    const b = document.createElement('button');
    b.className = cls;
    b.textContent = mark(o, o.label);
    if (!o.ok) { b.disabled = true; b.title = o.why || ''; }
    b.addEventListener('click', () => post(o.kind, o.args, null, o.label));
    return b;
  };
  if (staged && v.step && v.step.ok) row.appendChild(btn(v.step, 'btn-primary btn-sm'));
  if (v.over) row.appendChild(btn(v.over, 'btn-ghost btn-sm'));
  return row;
}

// The declaration: the defender, the aim, then the targets the server judges one by one.
function _declare(v, { api, gameId, faction, post }) {
  const d = v.declare;
  const f = document.createElement('div');
  f.className = 'ie-war-declare text-sm';
  f.style.cssText = 'margin-top:.4rem;padding-top:.3rem;border-top:1px dashed rgba(0,0,0,.15)';
  const head = document.createElement('div');
  head.innerHTML = d.completing
    ? '<strong>Your war, declared with CP: name the defender, the aim and the targets</strong>'
    : `<strong>Declare war</strong> <span class="text-muted">${+d.cp > 0 ? `(12.17; all ${ESC(d.cp)} CP left in this impulse)`
      : d.by_event ? '(an event\'s war: no CP needed)' : '(12.17; at least 1 CP, and none is left)'}</span>`;
  f.appendChild(head);
  const whys = new Set(d.defenders.map(o => o.ok ? '' : o.why || ''));
  if (whys.size === 1 && !whys.has('')) {           // nobody to attack, for one same reason (12.17: CP already spent): say it, no empty form
    const w = document.createElement('div');
    w.className = 'text-xs text-muted';
    w.classList.add('ie-war-declare-no');
    w.textContent = [...whys][0];
    f.appendChild(w);
    return f;
  }
  const sel = (label, opts, cls) => {
    const l = document.createElement('label');
    l.style.marginRight = '.6rem';
    l.textContent = label + ' ';
    const s = document.createElement('select');
    s.className = cls;
    const none = document.createElement('option');
    none.value = ''; none.textContent = '—';
    s.appendChild(none);
    for (const o of opts) {
      const op = document.createElement('option');
      op.value = o.value; op.textContent = o.text; op.disabled = !!o.disabled; op.title = o.title || '';
      s.appendChild(op);
    }
    l.appendChild(s);
    f.appendChild(l);
    return s;
  };
  const dfn = sel('On', d.defenders.map(o => ({ value: o.args.defender, text: mark(o, o.label), disabled: !o.ok,
    title: o.ok ? warnTitle(o) : o.why })), 'ie-war-defender');
  const aim = sel('Aim', d.aims.map(a => ({ value: a.id, text: a.label })), 'ie-war-aim');
  const ben = sel('For', [{ value: 'sardinia', text: 'Sardinia-Piedmont' }, { value: 'two_sicilies', text: 'the Two Sicilies' }], 'ie-war-beneficiary');
  ben.parentElement.style.display = 'none';
  const list = document.createElement('div');
  list.className = 'ie-war-targets';
  list.style.cssText = 'display:flex;flex-wrap:wrap;gap:.2rem .6rem;margin:.3rem 0';
  f.appendChild(list);
  const note = document.createElement('div');
  note.className = 'text-xs text-muted';
  f.appendChild(note);
  let forbid = null;
  if (d.forbid) {                                   // Otto von Bismarck: the other players kept out
    const l = document.createElement('label');
    l.style.cssText = 'display:flex;align-items:center;gap:.3rem;margin:.2rem 0';
    forbid = document.createElement('input');
    forbid.type = 'checkbox'; forbid.className = 'ie-war-forbid';
    l.append(forbid, document.createTextNode('No other player may join this war (Otto von Bismarck)'));
    f.appendChild(l);
  }
  let legacy = null;
  if (d.reveal_ng) {                                // Napoleon's Legacy, face down in France's hand (IE-224)
    const l = document.createElement('label');
    l.style.cssText = 'display:none;align-items:center;gap:.3rem;margin:.2rem 0';
    legacy = document.createElement('input');
    legacy.type = 'checkbox'; legacy.className = 'ie-war-legacy';
    l.append(legacy, document.createTextNode("Reveal Napoleon's Legacy: 2 less stability lost for this declaration"));
    f.appendChild(l);
  }
  const go = document.createElement('button');
  go.className = 'btn-primary btn-sm ie-war-go';
  go.textContent = 'Declare war';
  go.disabled = true;
  f.appendChild(go);
  let aimOk = null;
  const picked = () => [...list.querySelectorAll('input:checked')].map(i => i.value);
  const refresh = async () => {
    list.innerHTML = ''; note.textContent = ''; go.disabled = true;
    ben.parentElement.style.display = aim.value === 'italian_unification' ? '' : 'none';
    if (legacy) legacy.parentElement.style.display = aim.value === 'conquest' ? 'flex' : 'none';
    if (!dfn.value || !aim.value) return;
    let t;
    try { t = await api.ieWarDeclareTargets(gameId, dfn.value, aim.value, aim.value === 'italian_unification' ? ben.value || null : null, faction); }
    catch (e) { note.textContent = e.message; return; }
    aimOk = t.aim;
    if (!t.aim.ok) { note.textContent = t.aim.why || ''; return; }
    if ((t.aim.warn || []).length) note.textContent = '⚠ ' + warnTitle(t.aim);
    for (const o of t.targets || []) {
      const l = document.createElement('label');
      l.style.cssText = 'display:inline-flex;align-items:center;gap:.2rem';
      const i = document.createElement('input');
      i.type = 'checkbox'; i.value = o.args.targets[0]; i.disabled = !o.ok;
      l.title = o.ok ? warnTitle(o) : (o.why || '');
      l.append(i, document.createTextNode(mark(o, o.label)));
      i.addEventListener('change', () => { go.disabled = !picked().length; });
      list.appendChild(l);
    }
    if (!(t.targets || []).length) note.textContent = 'No space of the defender to name as a target.';
  };
  const keep = () => {
    _draft[gameId] = { faction, defender: dfn.value, aim: aim.value, beneficiary: ben.value, targets: picked() };
  };
  const changed = async () => { keep(); await refresh(); };
  dfn.addEventListener('change', changed);
  aim.addEventListener('change', changed);
  ben.addEventListener('change', changed);
  list.addEventListener('change', keep);
  const d0 = _draft[gameId];
  if (d0 && d0.faction === faction) {
    dfn.value = d0.defender || ''; aim.value = d0.aim || ''; ben.value = d0.beneficiary || '';
    refresh().then(() => {
      for (const i of list.querySelectorAll('input')) if (!i.disabled && (d0.targets || []).includes(i.value)) i.checked = true;
      go.disabled = !picked().length;
    });
  }
  go.addEventListener('click', () => {
    const args = { defender: dfn.value, aim: aim.value, targets: picked() };
    if (aim.value === 'italian_unification' && ben.value) args.beneficiary = ben.value;
    if (forbid && forbid.checked) args.forbid = true;
    if (legacy && legacy.checked && aim.value === 'conquest') args.reveal_ng = true;
    if (aimOk && !aimOk.ok) return;
    delete _draft[gameId];
    post('war_declare', args, faction, 'War declared');
  });
  return f;
}
