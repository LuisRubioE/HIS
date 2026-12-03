// Castles of Sand: the year (beta) — the secret initiative bids, the order
// picks, the face-down Main Events, then six turns of player phase and interim.
// The server runs it (POST /cos/year, castle/games/cos/year.py); the bids and
// the face-down cards are never in the game's variables: each power reads its
// own at /cos/year/mine.

let S = null;   // { gid, saving, mine, mineKey }

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const LABEL = { jerusalem: 'Jerusalem', antioch: 'Antioch', artoquids: 'Artoquids', fatimids: 'Fatimids', byzantium: 'Byzantium', seljuk: 'Seljuks' };
const SEASONS = ['Recruit', 'Popularity and Strife', 'Trade', 'Administration', 'Harvest', 'Year End'];
const COUNCIL = ['campaign', 'civic', 'political', 'religious'];
const STAGE = {
  bid: 'New Year: secret bids for the turn order',
  order: 'New Year: the turn order picks',
  main: 'New Year: a Main Event face down',
  player: 'Player phase',
  interim: 'Interim',
  year_end: 'The year is over',
  pass_time: 'Pass Time: a period of peace',
};
const INITIATIVE = {
  standard: 'Standard: highest bidder first; stay, or swap with a player who has not chosen',
  option1: 'Option 1: lowest bidder first; stay, or take any position (the others shift)',
  option2: 'Option 2: lowest bidder first; stay, or swap with any other power',
};
const L = (f) => LABEL[f] || f;

export function cosYearBusy() {
  return !!(S && S.saving > 0);
}

export async function renderCosYear(game, ctx, hand = []) {
  const host = document.getElementById('cos-year-section');
  if (!host) return;
  const cos = game && game.game_type_code === 'cos' ? (game.game_variables || {}).cos : null;
  if (!cos || !cos.stage || !STAGE[cos.stage]) { host.hidden = true; host.innerHTML = ''; S = null; return; }
  if (!S || S.gid !== game.id) S = { gid: game.id, saving: 0, mine: null, mineKey: null };
  host.hidden = false;
  const me = ctx.faction();
  const seated = new Set((game.players || []).filter(p => p.status === 'confirmed').map(p => p.faction));
  const mineOk = me && LABEL[me] && !ctx.readOnly();
  const key = JSON.stringify([me, cos.stage, cos.turn_in_year, cos.bids_in, cos.main_set, cos.revealed, game.current_turn]);
  if (mineOk && S.mineKey !== key) {
    try { S.mine = await ctx.api.cosYearMine(game.id, me); S.mineKey = key; } catch (e) { S.mine = null; }
  } else if (!mineOk) S.mine = null;
  host.innerHTML = panel(game, cos, me, seated, mineOk, hand, ctx.readOnly());
  wire(host, game, ctx, cos, me);
}

function opts(cos) {
  return { initiative: 'standard', ruling_bid: false, pass_time: false, ...(cos.options || {}) };
}

function panel(game, cos, me, seated, mineOk, hand, ro) {
  const order = cos.order || [];
  const t = cos.turn_in_year || 1;
  const picksDone = new Set(((cos.picks || {}).done) || []);
  const picker = cos.stage === 'order' ? ((cos.picks || {}).queue || []).find(f => !picksDone.has(f)) : null;
  const rows = order.map((f, i) => {
    const tok = ((cos.council || {})[f]) || {};
    const state = cos.stage === 'bid' ? ((cos.bids_in || []).includes(f) ? '✓ bid in' : seated.has(f) ? '… bidding' : 'no player: 0')
      : cos.stage === 'order' ? `bid ${(cos.bids || {})[f] ?? 0}${picksDone.has(f) ? ' · chosen' : f === picker ? ' · choosing' : ''}`
      : cos.stage === 'main' ? ((cos.main_set || []).includes(f) ? '✓ face down' : seated.has(f) ? '… choosing' : 'no player')
      : (cos.passed || []).includes(f) ? 'passed' : !seated.has(f) ? 'proxy' : '';
    return `<tr class="${f === me ? 'me' : ''}">
      <td>${i + 1}</td>
      <td><span class="faction-${esc(f)}">${esc(L(f))}</span>${f === cos.dominant && ['player', 'interim'].includes(cos.stage) ? ' <span title="Dominant player">♛</span>' : ''}${f === cos.active ? ' <span title="Active player">▶</span>' : ''}${f === cos.ruling && !['bid', 'order'].includes(cos.stage) ? ' <span title="Ruling Player: makes a single choice for the game, then passes the token">⚖</span>' : ''}</td>
      <td class="num">${(cos.cp || {})[f] ?? 0}</td>
      <td>${COUNCIL.map(c => `<span class="cos-tok ${tok[c] && tok[c] !== 'ready' ? 'spent' : ''}" title="${esc(c)}: ${esc(tok[c] || 'ready')}">${esc(c[0].toUpperCase())}</span>`).join('')}</td>
      <td class="text-muted">${esc(state)}</td></tr>`;
  }).join('');
  const head = `<div class="pip-board-head"><strong>The year: ${esc(STAGE[cos.stage])}${['player', 'interim'].includes(cos.stage) ? ` · turn ${t} of 6${cos.stage === 'interim' ? ` (${esc(SEASONS[t - 1])})` : ''}` : ''}</strong></div>`;
  const table = `<table class="cos-year-table"><thead><tr><th>#</th><th>Power</th><th title="Command Points">CP</th><th title="Council tokens: Campaign, Civic, Political, Religious (dim: spent)">Council</th><th></th></tr></thead><tbody>${rows}</tbody></table>`;
  const o = opts(cos);
  const optLine = o.initiative !== 'standard' || o.ruling_bid || o.pass_time
    ? `<p class="text-muted text-xs">Optional rules: ${[o.initiative !== 'standard' ? `Initiative ${esc(o.initiative.replace('option', 'option '))}` : '', o.ruling_bid ? 'Bidding for Ruling Player' : '', o.pass_time ? 'Pass Time' : ''].filter(Boolean).join(', ')}.</p>` : '';
  // A victory is announced to all; the game goes on until the players close it.
  const w = cos.winner;
  const win = w ? `<div class="cos-year-win">🏆 <strong>${w.power ? `${esc(L(w.power))} wins` : 'Victory to settle'}</strong>: ${esc(w.how || '')}${w.year ? ` (${1109 + Number(w.year)}, turn ${esc(w.turn ?? '?')})` : ''}.
    <span class="text-xs">The Guidebook ends the game here; CASTLE leaves it open for the players to confirm.</span></div>` : '';
  return `${win}${head}${optLine}<div class="cos-year">${table}<div class="cos-year-act">${mineOk ? controls(game, cos, me, picker, picksDone, hand, seated) : others(cos)}${ro ? '' : shared(cos)}${interimList(cos, ro)}</div></div>`;
}

// What any player (or the moderator) can do: the optional rules before the
// first bid, and closing a period of peace.
function shared(cos) {
  const o = opts(cos);
  const parts = [];
  if (cos.stage === 'pass_time' && cos.pass_time) {
    const pt = cos.pass_time;
    parts.push(`<div class="cos-year-peace"><strong>${pt.kind === 'short' ? 'A short pass: 1 year' : 'A long pass: 5 years'} of inward focus</strong>
      <div class="text-xs">Pip dice ${esc((pt.faces || []).join(', '))} = ${pt.total} against ${pt.players} players. Do by hand:</div>
      <ol class="text-xs">${(pt.steps || []).map(x => `<li>${esc(x)}</li>`).join('')}</ol>
      <button class="btn-primary btn-sm" data-y="end_pass_time">The period of peace is done</button></div>`);
  }
  if (cos.stage === 'bid' && !(cos.bids_in || []).length) {
    parts.push(`<details class="cos-year-opts"><summary>Optional rules for this New Year</summary>
      <label>Initiative <select data-opt="initiative">${Object.entries(INITIATIVE).map(([k, t]) => `<option value="${k}"${o.initiative === k ? ' selected' : ''}>${esc(t)}</option>`).join('')}</select></label>
      <label><input type="checkbox" data-opt="ruling_bid"${o.ruling_bid ? ' checked' : ''}> Bidding for Ruling Player (a second secret bid; the highest wins the token)</label>
      <label><input type="checkbox" data-opt="pass_time"${o.pass_time ? ' checked' : ''}> Pass Time / Period of Peace (if every player bids 0, time passes)</label>
      <div class="text-muted text-xs">They can be changed until the first bid of the year is in.</div></details>`);
  }
  return parts.join('');
}

function others(cos) {
  return '';
}

// The interim, step by step: anyone in the game ticks a step off for all to see.
function interimList(cos, ro) {
  if (cos.stage !== 'interim' || !(cos.interim_steps || []).length) return '';
  const done = new Set(cos.interim_done || []);
  const t = cos.turn_in_year || 1;
  return `<details class="cos-year-steps" open><summary>The interim of turn ${t}: ${esc(SEASONS[t - 1])} (${done.size} of ${cos.interim_steps.length} done)</summary>
    <ol>${cos.interim_steps.map((x, i) => `<li class="${done.has(i) ? 'done' : ''}"><label>${ro ? (done.has(i) ? '✓ ' : '') : `<input type="checkbox" data-step="${i}"${done.has(i) ? ' checked' : ''}>`} ${esc(x)}</label></li>`).join('')}</ol>
    ${t === 6 && !ro ? (cos.offboard_done ? '<p class="text-muted text-xs">Off-board Support has been rolled this year.</p>'
      : '<button class="btn-ghost btn-sm" data-y="offboard">Roll the Off-board Support (all six treasuries)</button>') : ''}</details>`;
}

function controls(game, cos, me, picker, picksDone, hand, seated) {
  const m = S.mine || {};
  const cp = (cos.cp || {})[me] ?? 0;
  const parts = [];
  if (cos.stage === 'bid') {
    const rb = opts(cos).ruling_bid;
    if (((cos.offers || {})[me] || []).length) parts.push(`<p class="cos-year-warn">First make your opening choice (Your opening choice, in the Turn order panel): keep one of your set's two cards. Then bid.</p>`);
    parts.push(`<div><label>Your bid (CP, secret until all are in)
        <input type="number" id="cos-bid-n" min="0" max="${cp}" value="${m.bid ?? 0}"></label>
      ${rb ? `<label>For the Ruling Player <input type="number" id="cos-bid-r" min="0" max="${cp}" value="${m.ruling_bid ?? 0}"></label>` : ''}
      <button class="btn-primary btn-sm" data-y="bid">${m.bid != null ? 'Change the bid' : 'Bid'}</button>
      ${m.bid != null ? `<span class="text-muted text-xs">Your bid: ${m.bid}${rb ? `, ${m.ruling_bid ?? 0} for the Ruling Player` : ''}</span>` : ''}</div>`);
  } else if (cos.stage === 'order') {
    if (picker === me) {
      const rule = opts(cos).initiative;
      const order = cos.order || [];
      const others = order.filter(f => f !== me && (rule === 'option2' || !picksDone.has(f)));
      const moves = rule === 'option1'
        ? order.map((f, i) => f === me ? '' : `<button class="btn-ghost btn-sm" data-to="${i + 1}">Take #${i + 1}</button>`).join('')
        : others.map(f => `<button class="btn-ghost btn-sm" data-swap="${f}">Swap with ${esc(L(f))} (#${order.indexOf(f) + 1})</button>`).join('');
      parts.push(`<div>Your choice: <button class="btn-primary btn-sm" data-y="stay">Stay #${order.indexOf(me) + 1}</button> ${moves}</div>`);
    } else parts.push(`<p class="text-muted text-xs">${picker ? `${esc(L(picker))} chooses now.` : ''}</p>`);
  } else if (cos.stage === 'main') {
    const mains = (hand || []).filter(i => i.deck_type === 'main');
    parts.push(`<div>${m.main ? `Face down: <strong>${esc(m.main.name)}</strong> (${m.main.cp} CP). You can change it until all have chosen.` : 'Put one of your Main Events face down; its CP go to your pool.'}
      <div class="cos-year-cards">${mains.map(i => `<button class="btn-ghost btn-sm" data-main="${i.id}" ${m.main && m.main.id === i.id ? 'disabled' : ''}>${esc(i.card.name)} · ${i.card.ops_value} CP</button>`).join('') || '<span class="text-muted">No Main Event in your hand.</span>'}</div></div>`);
  } else if (cos.stage === 'player') {
    if (me === cos.dominant && m.main) parts.push(`<div>Your face-down Main Event: <strong>${esc(m.main.name)}</strong></div>`);
    if (me === cos.dominant && !cos.revealed)
      parts.push(`<div><button class="btn-primary btn-sm" data-y="reveal">Reveal ${m.main ? esc(m.main.name) : 'the Main Event'}</button></div>`);
    else if (!cos.revealed && !seated.has(cos.dominant))
      parts.push(`<div>${esc(L(cos.dominant))} is a proxy: the ruling player${cos.ruling ? ` (${esc(L(cos.ruling))})` : ''} resolves the top card of the Main Event deck.
        <button class="btn-primary btn-sm" data-y="reveal_proxy">Flip the top Main Event card</button></div>`);
    else if (!cos.revealed)
      parts.push(`<p class="text-muted text-xs">${esc(L(cos.dominant))} reveals the Main Event of the turn first.</p>`);
    if (cos.revealed && me === cos.dominant && !cos.neutralized) {
      const tk = (cos.council || {})[me] || {};
      const ready = COUNCIL.filter(c => !tk[c] || tk[c] === 'ready');
      parts.push(`<details class="cos-year-neut"><summary>The event cannot be resolved? Neutralize it</summary>
        <div><input type="number" id="cos-neut-n" min="1" max="${cp}" value="${cos.revealed_cp || 1}"> <button class="btn-ghost btn-sm" data-neut="cp">Expend these CP</button>
          ${cos.revealed_cp ? `<span class="text-muted text-xs">the event's value, ${cos.revealed_cp} CP (provisional: the rule names no amount)</span>` : ''}</div>
        <div>${ready.map(c => `<label><input type="checkbox" data-neut-tok="${c}"> ${esc(c)}</label>`).join(' ')}
          <button class="btn-ghost btn-sm" data-neut="council" ${ready.length < 2 ? 'disabled' : ''}>Expend two council tokens</button></div>
        <div><button class="btn-ghost btn-sm" data-neut="gift">Every other player gains 5 CP</button></div></details>`);
    } else if (cos.neutralized && cos.revealed)
      parts.push(`<p class="text-muted text-xs">This turn's event was neutralized.</p>`);
    if (cos.revealed && me === cos.active) {
      const tok = (cos.council || {})[me] || {};
      const cost = 2 * COUNCIL.filter(c => tok[c] && tok[c] !== 'ready').length;
      parts.push(`<div>You are the active player. Call a council (${cost} CP):
        ${COUNCIL.map(c => `<button class="btn-ghost btn-sm" data-act="${c}" ${tok[c] && tok[c] !== 'ready' || cost > cp ? 'disabled' : ''}>${esc(c)}</button>`).join('')}
        <button class="btn-primary btn-sm" data-y="pass">${me === cos.dominant ? 'Pass (+5 CP, ends the phase)' : 'Pass'}</button></div>`);
    } else if (cos.revealed) parts.push(`<p class="text-muted text-xs">${esc(L(cos.active))} is the active player.</p>`);
  } else if (cos.stage === 'interim') {
    parts.push(`<div><span class="text-muted text-xs">Each player has gained 5 CP (Bureaucratic Upkeep). Work through the steps below, then</span>
      <button class="btn-primary btn-sm" data-y="end_interim">End the interim</button></div>`);
  } else if (cos.stage === 'year_end') {
    parts.push('<p class="text-xs">The year is over. Each player presses <b>End the year</b> (above the hand); then anyone presses <b>End Turn →</b> and the New Year begins: hands are drawn up to 3 + 3 and the bidding opens.</p>');
  }
  if (cos.ruling === me && !['bid', 'order'].includes(cos.stage))
    parts.push(`<div class="text-xs">⚖ You hold the Ruling Player token: make a single choice for the game, then
      <button class="btn-ghost btn-sm" data-y="ruling">pass it on</button></div>`);
  const tok = (cos.council || {})[me] || {};
  const spent = COUNCIL.filter(c => tok[c] && tok[c] !== 'ready');
  const refresh = cos.stage === 'interim' ? 5 : 15;
  parts.push(`<details class="cos-year-cp"><summary>Your CP: ${cp}</summary>
    <label>Change by <input type="number" id="cos-cp-d" value="0" step="1"></label>
    <input type="text" id="cos-cp-why" placeholder="Why (a card, a draw…)" maxlength="200">
    <button class="btn-ghost btn-sm" data-y="cp">Change</button>
    ${spent.length ? `<div>Refresh a council token (${refresh} CP${cos.stage === 'interim' ? ', Bureaucratic Upkeep' : ''}): ${spent.map(c => `<button class="btn-ghost btn-sm" data-refresh="${c}" ${cp < refresh ? 'disabled' : ''}>${esc(c)}</button>`).join('')}</div>` : ''}
  </details>`);
  return parts.join('');
}

function wire(host, game, ctx, cos, me) {
  const go = async (body, btn) => {
    if (btn) btn.disabled = true;
    S.saving++;
    try {
      const r = await ctx.api.cosYear(game.id, body, me);
      S.mineKey = null;
      if (r.card) alert(`${r.card.name}\n\n${r.card.description || ''}`);
    } catch (e) { alert(e.message || e); if (btn) btn.disabled = false; }
    finally { S.saving--; }
    ctx.reload();
  };
  const q = (sel) => host.querySelector(sel);
  host.querySelectorAll('[data-y]').forEach(b => b.addEventListener('click', () => {
    const a = b.dataset.y;
    if (a === 'bid') {
      const n = Number(q('#cos-bid-n').value);
      if (!Number.isInteger(n) || n < 0) { alert('A bid is a whole number of CP, 0 or more.'); return; }
      const rEl = q('#cos-bid-r');
      const r = rEl ? Number(rEl.value) : 0;
      if (!Number.isInteger(r) || r < 0) { alert('A bid is a whole number of CP, 0 or more.'); return; }
      go({ action: 'bid', n, ...(rEl ? { ruling: r } : {}) }, b);
    } else if (a === 'stay') go({ action: 'pick' }, b);
    else if (a === 'reveal_proxy') { if (confirm(`Flip the top card of the Main Event deck for ${L(cos.dominant)}?`)) go({ action: 'reveal' }, b); }
    else if (a === 'ruling') go({ action: 'ruling' }, b);
    else if (a === 'offboard') { if (confirm('Roll the Off-board Support for all six powers? Their treasuries change.')) go({ action: 'offboard' }, b); }
    else if (a === 'end_pass_time') { if (confirm('Is everything on the list done? The year ends.')) go({ action: 'end_pass_time' }, b); }
    else if (a === 'reveal') { if (confirm('Reveal your Main Event to everyone?')) go({ action: 'reveal' }, b); }
    else if (a === 'pass') go({ action: 'pass' }, b);
    else if (a === 'end_interim') { if (confirm('End the interim? The next player turn begins.')) go({ action: 'end_interim' }, b); }
    else if (a === 'cp') {
      const n = Number(q('#cos-cp-d').value);
      if (!Number.isInteger(n) || n === 0) { alert('Change the CP by a whole number, + or −.'); return; }
      go({ action: 'cp', n, why: q('#cos-cp-why').value.trim() || null }, b);
    }
  }));
  host.querySelectorAll('[data-neut]').forEach(b => b.addEventListener('click', () => {
    const how = b.dataset.neut;
    if (how === 'cp') {
      const n = Number(q('#cos-neut-n').value);
      if (!Number.isInteger(n) || n < 1) { alert('Say how many CP.'); return; }
      go({ action: 'neutralize', key: 'cp', n }, b);
    } else if (how === 'council') {
      const toks = [...host.querySelectorAll('[data-neut-tok]:checked')].map(i => i.dataset.neutTok);
      if (toks.length !== 2) { alert('Tick two council tokens.'); return; }
      go({ action: 'neutralize', key: 'council', councils: toks }, b);
    } else if (confirm('Every other player gains 5 CP?')) go({ action: 'neutralize', key: 'gift' }, b);
  }));
  host.querySelectorAll('[data-step]').forEach(el => el.addEventListener('change', () => go({ action: 'step', n: Number(el.dataset.step) }, el)));
  host.querySelectorAll('[data-to]').forEach(b => b.addEventListener('click', () => go({ action: 'pick', to: Number(b.dataset.to) }, b)));
  host.querySelectorAll('[data-opt]').forEach(el => el.addEventListener('change', () => {
    const value = el.type === 'checkbox' ? el.checked : el.value;
    go({ action: 'option', key: el.dataset.opt, value }, el);
  }));
  host.querySelectorAll('[data-swap]').forEach(b => b.addEventListener('click', () => go({ action: 'pick', swap_with: b.dataset.swap }, b)));
  host.querySelectorAll('[data-main]').forEach(b => b.addEventListener('click', () => go({ action: 'main', card: Number(b.dataset.main) }, b)));
  host.querySelectorAll('[data-act]').forEach(b => b.addEventListener('click', () => go({ action: 'act', council: b.dataset.act }, b)));
  host.querySelectorAll('[data-refresh]').forEach(b => b.addEventListener('click', () => go({ action: 'refresh', council: b.dataset.refresh }, b)));
}
