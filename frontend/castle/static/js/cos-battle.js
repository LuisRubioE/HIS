import { toast } from './toast.js?v=3';
// alert() no longer stops the page: a toast says the same (toast.js)
const alert = (m) => toast(m, 'notice');
// Castles of Sand: the game's own dice and battles with secret tactics (beta).
// The server rolls (POST /cos/dice) and keeps each side's tactic secret until
// all are in (POST /cos/battle, castle/games/cos/battle.py); each power reads
// its own pick at /cos/battle/mine.

let S = null;   // { gid, saving, mine, mineKey, last, locs, rows, rowsKey }

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const POWERS = ['jerusalem', 'antioch', 'artoquids', 'fatimids', 'byzantium', 'seljuk'];
const LABEL = { jerusalem: 'Jerusalem', antioch: 'Antioch', artoquids: 'Artoquids', fatimids: 'Fatimids', byzantium: 'Byzantium', seljuk: 'Seljuks' };
// the powers with no board that may have a stack in a battle (Daniel Hartsig, 18 Dec 2026),
// each managed by a player's power (cos_battle.managers)
const OTHERS = { aleppo: 'Aleppo', damascus: 'Damascus', danishmends: 'Danishmends', edessa: 'Edessa', hethumids: "Het'umids",
  mosul: 'Mosul', rubenids: 'Rubenids', tripoli: 'Tripoli', vasilids: 'Vasilids', nizari: 'Nizari', hospitaliers: 'Hospitaliers',
  templars: 'Templars', genoa: 'Genoa', pisa: 'Pisa', venice: 'Venice', abbasid: 'Abbasid Caliph', fatimid_caliph: 'Fatimid Caliph',
  pontiff: 'Pontiff' };
const L = (f) => LABEL[f] || OTHERS[f] || f;
const BOXES = [['reserve', 'Reserve'], ['routed', 'Routed'], ['pursuing', 'Pursuing']];
// the stacks this player picks for: its own power's, and those it manages
const stacksOf = (b, me) => (b ? [...b.attackers, ...b.defenders].filter(f => f === me || (b.managers || {})[f] === me) : []);
const DICE = [['combat', 'Combat (d10)'], ['advantage', 'Advantage'], ['move-plains', 'Move event: plains'],
  ['move-desert', 'Move event: desert'], ['move-mountains', 'Move event: mountains'], ['move-water', 'Move event: water'],
  ['pip', 'Pip (explodes on 2)'], ['d10', 'd10 (0-9)'], ['2d6', '2d6']];
const TACTICS = { F: 'Feint', S: 'Skirmish', VS: 'Vanguard Strike', FD: 'Full Deployment', FR: 'Fighting Retreat' };
const STR = { G: 'Garrison', M: 'Militia', P: 'Professional', H: 'Heavy' };
const SIDE = { attackers: 'Attackers', defenders: 'Defenders' };
// Advantage dice from fortifications and ports (Guidebook v20261101, Prepare
// Engagement, as Daniel Hartsig revised it on 4 Dec 2026): per COMMITTED
// friendly unit; breaches take 1 each off the fortification's dice; never more
// than the location's DV. Not for a stack that Vanguard Strikes from inside.
const FORTS = [['', 'None'], ['port1', 'Circled port: 1 per committed unit'], ['port2', 'Triangle port: 2 per committed unit'],
  ['town', 'Town or city: 1 per 2 committed units'],
  ['castle', 'Castle, strong walled city, metropolis: 1 per committed unit'], ['fortress', 'Fortress: 2 per committed unit']];

export function advantageDice(kind, units, breaches, dv) {
  let n = 0;
  if (kind === 'port1') n = units;
  else if (kind === 'port2') n = 2 * units;
  else if (kind === 'town') n = Math.ceil(units / 2);         // half rounds up (Rounding, page 1)
  else if (kind === 'castle') n = units;
  else if (kind === 'fortress') n = 2 * units;
  if (kind && !kind.startsWith('port')) n -= breaches;
  n = Math.max(0, n);
  return dv > 0 ? Math.min(n, dv) : n;
}
const committed = () => (S && S.rows ? S.rows.reduce((a, r) => a + (Number(r.n) || 0), 0) : 0);

export function cosBattleBusy() {
  return !!(S && S.saving > 0);
}

async function locations() {
  if (S.locs) return S.locs;
  try {
    const r = await fetch('/castle/static/data/cos-board.json?v=10');
    S.locs = r.ok ? (await r.json()).locations.map(l => l.name).sort() : [];
  } catch (e) { S.locs = []; }
  return S.locs;
}

export async function renderCosBattle(game, ctx) {
  const host = document.getElementById('cos-battle-section');
  if (!host) return;
  if (!game || game.game_type_code !== 'cos') { host.hidden = true; host.innerHTML = ''; S = null; return; }
  if (!S || S.gid !== game.id) S = { gid: game.id, saving: 0, mine: null, mineKey: null, last: null, locs: null, open: false, rows: null, rowsKey: null };
  host.hidden = false;
  const b = (game.game_variables || {}).cos_battle || null;
  const me = ctx.faction();
  const ro = ctx.readOnly();
  const mineStacks = b && b.open && me && !ro ? stacksOf(b, me) : [];
  const inIt = mineStacks.length > 0;
  if (!mineStacks.includes(S.forPower)) S.forPower = mineStacks[0] || null;
  const key = JSON.stringify([me, S.forPower, b && b.seq, b && b.engagement, b && b.picks_in]);
  if (inIt && S.mineKey !== key) {
    try { S.mine = await ctx.api.cosBattleMine(game.id, me, S.forPower); S.mineKey = key; } catch (e) { S.mine = null; }
  } else if (!inIt) S.mine = null;
  // the units typed are the power's own: a player of two powers (or the moderator acting
  // for them) never finds one power's units in the other's form (Daniel Hartsig, 18 Dec 2026)
  const rk = JSON.stringify([me, S.forPower, b && b.seq, b && b.engagement]);
  if (S.rowsKey !== rk) {
    const d = S.mine && S.mine.pick && S.mine.pick.detail;
    S.rows = d ? d.map(r => ({ ...r })) : [{ n: 1, s: 'P', vet: false, cav: '', buff: 0 }];
    S.rowsKey = rk;
  }
  const locs = ro ? [] : await locations();
  const was = host.querySelector(':scope > details'); if (was && S.drawn) S.open = was.open; S.drawn = true;      // opened a moment ago, its toggle event still to come
  host.innerHTML = `<details class="cos-battle" ${S.open || (b && b.open) ? 'open' : ''}><summary>Dice and battles</summary>
    <div class="cos-battle-body">
      ${ro ? '' : diceHtml()}
      ${battleHtml(b, me, ro, inIt, locs)}
    </div></details>`;
  host.querySelector('details').addEventListener('toggle', (e) => { S.open = e.target.open; });
  if (!ro) wire(host, game, ctx, b, me);
}

function diceHtml() {
  return `<div class="cos-dice">
    <select id="cos-dice-kind">${DICE.map(([k, t]) => `<option value="${k}">${esc(t)}</option>`).join('')}</select>
    <input type="number" id="cos-dice-n" min="1" max="40" value="1" title="How many dice">
    <input type="text" id="cos-dice-why" placeholder="What for (shown in the journal)" maxlength="200">
    <button class="btn-primary btn-sm" id="cos-dice-roll">Roll</button>
    <span id="cos-dice-out" class="cos-dice-out">${S.last ? esc(S.last) : ''}</span>
  </div>`;
}

// Pair Off (Guidebook 11.2): the battle's pairs, or the default for a battle opened before it
function autoPairs(att, dfn) {
  const aMore = att.length >= dfn.length;
  const few = aMore ? dfn : att, many = aMore ? att : dfn;
  const groups = few.map(f => [f]);
  many.forEach((f, i) => groups[i % few.length].push(f));
  return groups.map(g => aMore ? { attackers: g.slice(1), defenders: g.slice(0, 1) } : { attackers: g.slice(0, 1), defenders: g.slice(1) });
}
const pairsOf = (b) => (b.pairs && b.pairs.length ? b.pairs : autoPairs(b.attackers, b.defenders));
const pairText = (p) => `${p.attackers.map(L).map(esc).join(' + ')} against ${p.defenders.map(L).map(esc).join(' + ')}`;

// The attacker's ranking Noble pairs off before the tactics are picked; only worth asking
// when each side has two stacks or more (otherwise there is one way to pair them).
function pairEditor(b) {
  const aMore = b.attackers.length >= b.defenders.length;
  const few = aMore ? b.defenders : b.attackers, many = aMore ? b.attackers : b.defenders;
  const cur = {};
  pairsOf(b).forEach(p => { const one = aMore ? p.defenders[0] : p.attackers[0]; (aMore ? p.attackers : p.defenders).forEach(f => { cur[f] = one; }); });
  return `<details class="cos-bt-pairs"><summary>Pair off the stacks</summary>
    ${many.map(f => `<label><span class="faction-${esc(f)}">${esc(L(f))}</span> against
      <select data-pairof="${esc(f)}">${few.map(o => `<option value="${esc(o)}"${cur[f] === o ? ' selected' : ''}>${esc(L(o))}</option>`).join('')}</select></label>`).join(' ')}
    <button class="btn-ghost btn-sm" id="cos-bt-pair">Pair off</button>
    <span class="text-muted text-xs">1:1 before 2:1, and all at 2:1 before 3:1. Before any tactic is picked.</span></details>`;
}

function rowText(r) {
  return `${r.n} ${r.s}${r.vet ? ' veteran' : ''}${r.cav ? ` ${r.cav} cav.` : ''}${r.buff ? ` (${r.buff > 0 ? '+' : ''}${r.buff})` : ''}`;
}

function picksTable(rec) {
  return `<table class="cos-battle-picks"><thead><tr><th>Power</th><th>Tactic</th><th>Units</th><th>Advantage dice</th><th>Noble</th><th>Note</th></tr></thead><tbody>
    ${Object.entries(rec.picks).map(([f, p]) => `<tr><td><span class="faction-${esc(f)}">${esc(L(f))}</span></td><td>${esc(TACTICS[p.tactic] || p.tactic)}</td>
      <td>${p.units}${p.detail ? `<div class="text-muted text-xs">${p.detail.map(rowText).map(esc).join(', ')}</div>` : ''}</td>
      <td>${p.detail ? `${p.adv || 0}${p.gift ? `, gives ${p.gift}` : ''}${p.foraging ? ' · foraging' : ''}` : ''}</td>
      <td>${esc(p.noble || '')}</td><td>${esc(p.note || '')}</td></tr>`).join('')}</tbody></table>
    ${(rec.warnings || []).length ? `<ul class="cos-battle-warn">${rec.warnings.map(w => `<li>⚠ ${esc(w)}</li>`).join('')}</ul>` : ''}
    ${rec.rolled ? rolledHtml(rec.rolled) : ''}`;
}

function sidesHtml(sides) {
  return Object.entries(sides || {}).map(([k, s]) => `<li><strong>${esc(SIDE[k])}</strong>: advantage ${s.adv_faces.length ? s.adv_faces.map(esc).join(', ') : 'none'}
      (${s.swords} sword, ${s.shields} shield${s.engineer ? `, ${s.engineer} E` : ''}). <strong>Suffer ${s.suffered.routs} rout(s) and ${s.suffered.shatters} shatter(s)</strong>
      <span class="text-muted text-xs">(shields cancelled ${s.suffered.cancelled}, turned ${s.suffered.downgraded} shatter(s) into routs${s.suffered.excess ? `; ${s.suffered.excess} rout(s) over the committed units became shatters` : ''}; damage inflicted ${s.inflicted})</span></li>`).join('');
}

function rolledHtml(r) {
  if (r.stopped) return `<p class="cos-bt-result">Fighting Retreat: ${esc(L(r.stopped))} stops the engagement and wins it. No dice.</p>`;
  const groups = r.groups && r.groups.length > 1 ? r.groups : null;
  const powers = Object.entries(r.powers || {}).map(([f, p]) => `<li><span class="faction-${esc(f)}">${esc(L(f))}</span>
      ${(p.notes || []).map(n => `<em>${esc(n)}</em>. `).join('')}${p.rolls.map(x => `${x.n} as ${esc(x.as)}${x.vet ? ' (vet.)' : ''}: ${x.faces.map(esc).join(', ')}`).join('; ')}
      → ${p.routs} rout(s), ${p.shatters} shatter(s) inflicted${p.self_routs ? `, ${p.self_routs} skull(s) on itself` : ''}</li>`).join('');
  const sides = groups
    ? groups.map(g => `<li class="cos-bt-pair"><strong>${pairText(g)}</strong>${g.stopped ? `: Fighting Retreat, ${esc(L(g.stopped))} stops the engagement and wins it. No dice.`
      : g.empty ? ': no tactic on one side, no dice.' : `<ul>${sidesHtml(g.sides)}</ul>`}</li>`).join('')
    : sidesHtml(r.sides);
  return `<div class="cos-bt-result"><strong>The dice</strong><ul>${powers}</ul><ul>${sides}</ul>
    ${groups ? '<p class="text-muted text-xs">Each pair fights on its own. Where one stack faces two or three, it divides its results among them as it likes (Split Damage).</p>' : ''}
    <p class="text-muted text-xs">Receivers assign the routs (max 1 per committed unit); inflicters choose each shatter: rout a committed unit, shatter a routed one, steal 1/4 of the baggage econ, rout one in reserve, or try to capture a personality (advantage dice: E disbands, sword injures, all shields escape).</p></div>`;
}

function rowsHtml() {
  return `<table class="cos-bt-rows"><thead><tr><th>Units</th><th>Strength</th><th>Veteran</th><th>Mounted cavalry</th><th>Buff</th><th></th></tr></thead><tbody>
    ${S.rows.map((r, i) => `<tr data-row="${i}"><td><input type="number" min="1" max="99" data-k="n" value="${r.n}"></td>
      <td><select data-k="s">${Object.entries(STR).map(([k, t]) => `<option value="${k}"${r.s === k ? ' selected' : ''}>${k}: ${t}</option>`).join('')}</select></td>
      <td><input type="checkbox" data-k="vet"${r.vet ? ' checked' : ''}></td>
      <td><select data-k="cav"><option value="">no</option><option value="missile"${r.cav === 'missile' ? ' selected' : ''}>missile</option><option value="heavy"${r.cav === 'heavy' ? ' selected' : ''}>heavy</option></select></td>
      <td><select data-k="buff">${[-2, -1, 0, 1, 2].map(n => `<option value="${n}"${(r.buff || 0) === n ? ' selected' : ''}>${n > 0 ? '+' : ''}${n}</option>`).join('')}</select></td>
      <td>${S.rows.length > 1 ? `<button class="btn-ghost btn-sm" data-delrow="${i}" title="Remove">✕</button>` : ''}</td></tr>`).join('')}</tbody></table>
    <button class="btn-ghost btn-sm" id="cos-bt-addrow">Add a row</button>
    <span class="text-muted text-xs">Strength before the tactic: the server buffs or debuffs by the Battle Board. Buff: response cards. Dismounted cavalry fights as G.</span>`;
}

// The Battle Board's other boxes: units in reserve, routed and pursuing, per stack (public).
function boxesHtml(b, editable) {
  const sides = [...b.attackers, ...b.defenders];
  const bx = b.boxes || {};
  return `<details class="cos-bt-boxes"${Object.keys(bx).length ? ' open' : ''}><summary>Reserve, routed and pursuing units</summary>
    <table class="cos-battle-picks"><thead><tr><th>Stack</th>${BOXES.map(([, t]) => `<th>${t}</th>`).join('')}<th>Note</th><th></th></tr></thead><tbody>
    ${sides.map(f => {
      const r = bx[f] || {};
      const ed = editable.includes(f);
      return `<tr data-boxes="${esc(f)}"><td><span class="faction-${esc(f)}">${esc(L(f))}</span>${b.attackers.includes(f) ? ' <span class="text-muted text-xs">att.</span>' : ' <span class="text-muted text-xs">def.</span>'}</td>
        ${BOXES.map(([k]) => `<td>${ed ? `<input type="number" min="0" max="99" data-box="${k}" value="${r[k] || 0}" style="width:3.5rem">` : (r[k] || 0)}</td>`).join('')}
        <td>${ed ? `<input type="text" maxlength="120" data-box="note" value="${esc(r.note || '')}">` : esc(r.note || '')}</td>
        <td>${ed ? '<button class="btn-ghost btn-sm" data-boxsave>Save</button>' : ''}</td></tr>`;
    }).join('')}</tbody></table></details>`;
}

function battleHtml(b, me, ro, inIt, locs) {
  S.me = me;
  if (!b || !b.open) {
    const last = b && b.history && b.history.length ? `<p class="text-muted text-xs">Last battle: ${esc(b.where)}${b.result ? `, ${esc(b.result)}` : ''}.</p>` : '';
    if (ro) return last;
    return `${last}<div class="cos-battle-new"><strong>A new battle</strong>
      <label>Where <input type="text" id="cos-bt-where" list="cos-bt-locs" maxlength="80" placeholder="A location"></label>
      <datalist id="cos-bt-locs">${locs.map(n => `<option value="${esc(n)}">`).join('')}</datalist>
      <div class="cos-bt-sides"><span>Attackers:</span>${POWERS.map(f => `<label><input type="checkbox" data-side="a" value="${f}"${f === me ? ' checked' : ''}> ${esc(L(f))}</label>`).join('')}</div>
      <div class="cos-bt-sides"><span>Defenders:</span>${POWERS.map(f => `<label><input type="checkbox" data-side="d" value="${f}"> ${esc(L(f))}</label>`).join('')}</div>
      <details class="cos-bt-others"><summary>Minor powers, military orders, Italian cities, caliphs</summary>
        <div class="cos-bt-sides"><span>Attackers:</span>${Object.keys(OTHERS).map(f => `<label><input type="checkbox" data-side="a" value="${f}"> ${esc(L(f))}</label>`).join('')}</div>
        <div class="cos-bt-sides"><span>Defenders:</span>${Object.keys(OTHERS).map(f => `<label><input type="checkbox" data-side="d" value="${f}"> ${esc(L(f))}</label>`).join('')}</div>
        <span class="text-muted text-xs">A power with no player is managed by the first major of its side that has one (else by you): that player picks its tactic.</span></details>
      <label><input type="checkbox" id="cos-bt-fort"> The defenders are inside fortifications</label>
      <button class="btn-primary btn-sm" id="cos-bt-open">Open the battle</button></div>`;
  }
  const sides = [...b.attackers, ...b.defenders];
  const mg = b.managers || {};
  const status = sides.map(f => `${esc(L(f))}${mg[f] ? ` <span class="text-muted">(${esc(L(mg[f]))})</span>` : ''} ${(b.picks_in || []).includes(f) ? '✓' : '…'}`).join(' · ');
  const stacks = stacksOf(b, me);
  const revealedNow = b.revealed && b.revealed.engagement === b.engagement;
  const m = S.mine || {};
  const pick = m.pick || null;
  const text = m.text || {};
  let mine = '';
  if (inIt && !revealedNow) {
    const forSel = stacks.length > 1 ? `<label>Tactic for <select id="cos-bt-for">${stacks.map(f => `<option value="${esc(f)}"${f === S.forPower ? ' selected' : ''}>${esc(L(f))}</option>`).join('')}</select></label>` : '';
    mine = `<div class="cos-bt-pick"><p class="cos-bt-remind text-xs">⏳ Reaction (Response) cards are played <strong>before</strong> the tactics are chosen: play them first.</p>
      ${forSel}<strong>${S.forPower && S.forPower !== me ? `${esc(L(S.forPower))}'s tactic, in secret` : 'Your tactic, in secret'}</strong>${pick ? ` <span class="text-muted text-xs">(now: ${esc(TACTICS[pick.tactic])}, ${pick.units} unit(s); you can change it until all are in)</span>` : ''}
      <div class="cos-bt-tactics">${Object.entries(TACTICS).map(([k, t]) => `<label class="cos-bt-tactic" title="${esc(text[k] || '')}">
        <input type="radio" name="cos-bt-tactic" value="${k}"${pick && pick.tactic === k ? ' checked' : ''}> <strong>${esc(t)}</strong>
        <span class="text-muted text-xs">${esc(text[k] || '')}</span></label>`).join('')}</div>
      <div><strong>Committed units</strong> <div id="cos-bt-rowsbox">${rowsHtml()}</div></div>
      <label>Advantage dice <input type="number" id="cos-bt-adv" min="0" max="40" value="${pick ? pick.adv || 0 : 0}" title="Noble's tactical skill, fortification, port; the tactic's cavalry dice are added by the server"></label>
      ${b.defenders.includes(S.forPower || S.me) ? `<details class="cos-bt-fort"><summary>Advantage dice from the fortification or the port</summary>
        <select id="cos-ft-kind">${FORTS.map(([k, t]) => `<option value="${k}">${esc(t)}</option>`).join('')}</select>
        <span class="text-xs">For your committed units, counted from the table above (garrisons included)</span>
        <label>Breaches <input type="number" id="cos-ft-br" min="0" value="0"></label>
        <label>DV of the location <input type="number" id="cos-ft-dv" min="0" value="0" title="The most dice granted; 0 = not capped"></label>
        <button class="btn-ghost btn-sm" id="cos-ft-add">Add to the advantage dice</button>
        <span class="text-muted text-xs">At most the DV. Fortifications: not if you Vanguard Strike.</span></details>` : ''}
      <label>Dice granted to the opponent <input type="number" id="cos-bt-gift" min="0" max="40" value="${pick ? pick.gift || 0 : 0}" title="A noble with a negative tactical skill"></label>
      <label>Shields cancel first <select id="cos-bt-shields"><option value="shatters">shatters (each turns into a rout)</option><option value="routs"${pick && pick.shields === 'routs' ? ' selected' : ''}>routs</option></select></label>
      <label><input type="checkbox" id="cos-bt-forage"${pick && pick.foraging ? ' checked' : ''}> This stack has a Foraging token</label>
      <label>Noble <input type="text" id="cos-bt-noble" maxlength="80" value="${esc(pick ? pick.noble : '')}"></label>
      <label>Note <input type="text" id="cos-bt-note" maxlength="200" value="${esc(pick ? pick.note : '')}" placeholder="buffs, debuffs, cards…"></label>
      <button class="btn-primary btn-sm" id="cos-bt-pick">${pick ? 'Change' : 'Choose'}</button></div>`;
  }
  const older = (b.history || []).filter(r => !(revealedNow && r.engagement === b.engagement));
  const pairs = pairsOf(b);
  const canPair = inIt && stacks.some(f => b.attackers.includes(f)) && !revealedNow && !(b.picks_in || []).length
    && Math.min(b.attackers.length, b.defenders.length) >= 2;
  return `<div class="cos-bt-head"><strong>Battle at ${esc(b.where)}</strong> · engagement ${b.engagement} of 3${b.fortified ? ' · inside fortifications' : ''}
      <div class="text-xs">${pairs.length > 1 || b.attackers.length + b.defenders.length > 2 ? `Pairs: ${pairs.map(pairText).join('; ')}`
        : `${b.attackers.map(L).map(esc).join(', ')} against ${b.defenders.map(L).map(esc).join(', ')}`}</div>
      ${canPair ? pairEditor(b) : ''}
      <div class="text-muted text-xs">${revealedNow ? 'Revealed.' : `Tactics: ${status}`}</div></div>
    ${revealedNow ? picksTable(b.revealed) : ''}
    ${mine}
    ${boxesHtml(b, ro ? [] : stacks)}
    ${ro ? '' : `<div class="cos-bt-ctl">${revealedNow && !b.revealed.rolled && Object.values(b.revealed.picks).every(p => p.detail) ? '<button class="btn-primary btn-sm" id="cos-bt-roll">Roll the engagement</button>' : ''}
      ${revealedNow && b.engagement < 3 ? '<button class="btn-ghost btn-sm" id="cos-bt-next">Next engagement</button>' : ''}
      <button class="btn-ghost btn-sm" id="cos-bt-end">End the battle</button></div>`}
    ${older.length ? `<details><summary>Earlier engagements</summary>${older.map(r => `<div><em>Engagement ${r.engagement}</em>${picksTable(r)}</div>`).join('')}</details>` : ''}`;
}

// The units table is redrawn on its own, so the rest of the unsent pick stays as typed.
function wireRows(host) {
  const box = host.querySelector('#cos-bt-rowsbox');
  if (!box) return;
  const redraw = () => { box.innerHTML = rowsHtml(); wireRows(host); };
  box.querySelectorAll('.cos-bt-rows [data-row]').forEach(tr => {
    const i = Number(tr.dataset.row);
    tr.querySelectorAll('[data-k]').forEach(el => el.addEventListener('change', () => {
      const k = el.dataset.k;
      S.rows[i][k] = k === 'vet' ? el.checked : k === 'n' || k === 'buff' ? Number(el.value) : el.value;
    }));
  });
  box.querySelectorAll('[data-delrow]').forEach(bt => bt.addEventListener('click', () => { S.rows.splice(Number(bt.dataset.delrow), 1); redraw(); }));
  const add = box.querySelector('#cos-bt-addrow');
  if (add) add.onclick = () => { S.rows.push({ n: 1, s: 'M', vet: false, cav: '', buff: 0 }); redraw(); };
}

function wire(host, game, ctx, b, me) {
  const q = (s) => host.querySelector(s);
  const send = async (fn, btn) => {
    if (btn) btn.disabled = true;
    S.saving++;
    let r = null;
    try { r = await fn(); } catch (e) { alert(e.message || e); if (btn) btn.disabled = false; }
    finally { S.saving--; }
    S.mineKey = null;
    ctx.reload();
    return r;
  };
  const roll = q('#cos-dice-roll');
  if (roll) roll.onclick = async () => {
    const n = Number(q('#cos-dice-n').value);
    if (!Number.isInteger(n) || n < 1 || n > 40) { alert('Roll 1 to 40 dice.'); return; }
    const r = await send(() => ctx.api.cosDice(game.id, { kind: q('#cos-dice-kind').value, n, why: q('#cos-dice-why').value.trim() || null }, me), roll);
    if (r) { S.last = r.text; const out = q('#cos-dice-out'); if (out) out.textContent = r.text; }
  };
  const open = q('#cos-bt-open');
  if (open) open.onclick = () => {
    const side = (s) => [...host.querySelectorAll(`[data-side=${s}]:checked`)].map(i => i.value);
    send(() => ctx.api.cosBattle(game.id, { action: 'open', where: q('#cos-bt-where').value.trim(), attackers: side('a'),
      defenders: side('d'), fortified: q('#cos-bt-fort').checked }, me), open);
  };
  const pairB = q('#cos-bt-pair');
  if (pairB) pairB.onclick = () => {
    const aMore = b.attackers.length >= b.defenders.length;
    const few = aMore ? b.defenders : b.attackers;
    const by = Object.fromEntries(few.map(o => [o, []]));
    host.querySelectorAll('[data-pairof]').forEach(sel => by[sel.value].push(sel.dataset.pairof));
    const pairs = few.map(o => (aMore ? { attackers: by[o], defenders: [o] } : { attackers: [o], defenders: by[o] }));
    send(() => ctx.api.cosBattle(game.id, { action: 'pair', pairs }, me), pairB);
  };
  wireRows(host);
  const ft = q('#cos-ft-add');
  if (ft) ft.onclick = () => {
    const n = advantageDice(q('#cos-ft-kind').value, committed(), Number(q('#cos-ft-br').value) || 0, Number(q('#cos-ft-dv').value) || 0);
    q('#cos-bt-adv').value = Number(q('#cos-bt-adv').value || 0) + n;
  };
  const pick = q('#cos-bt-pick');
  if (pick) pick.onclick = () => {
    const t = host.querySelector('input[name=cos-bt-tactic]:checked');
    if (!t) { alert('Choose a tactic.'); return; }
    const detail = S.rows.map(r => ({ n: Number(r.n), s: r.s, vet: !!r.vet, cav: r.cav || '', buff: Number(r.buff) || 0 }));
    if (detail.some(r => !Number.isInteger(r.n) || r.n < 1)) { alert('Each row is 1 or more units.'); return; }
    send(() => ctx.api.cosBattle(game.id, { action: 'pick', power: S.forPower || me, tactic: t.value, detail,
      adv: Number(q('#cos-bt-adv').value) || 0, gift: Number(q('#cos-bt-gift').value) || 0,
      shields: q('#cos-bt-shields').value, foraging: q('#cos-bt-forage').checked,
      noble: q('#cos-bt-noble').value.trim() || null, note: q('#cos-bt-note').value.trim() || null }, me), pick);
  };
  const forSel = q('#cos-bt-for');
  if (forSel) forSel.onchange = () => { S.forPower = forSel.value; S.mineKey = null; ctx.reload(); };
  host.querySelectorAll('[data-boxsave]').forEach(bt => bt.addEventListener('click', () => {
    const tr = bt.closest('[data-boxes]');
    const boxes = Object.fromEntries(BOXES.map(([k]) => [k, Number(tr.querySelector(`[data-box=${k}]`).value) || 0]));
    send(() => ctx.api.cosBattle(game.id, { action: 'boxes', power: tr.dataset.boxes, boxes,
      note: tr.querySelector('[data-box=note]').value.trim() || null }, me), bt);
  }));
  const rollB = q('#cos-bt-roll');
  if (rollB) rollB.onclick = () => send(() => ctx.api.cosBattle(game.id, { action: 'roll' }, me), rollB);
  const next = q('#cos-bt-next');
  if (next) next.onclick = () => send(() => ctx.api.cosBattle(game.id, { action: 'next' }, me), next);
  const end = q('#cos-bt-end');
  if (end) end.onclick = () => {
    const result = prompt('End the battle. The result, for the journal (optional):', '');
    if (result === null) return;
    send(() => ctx.api.cosBattle(game.id, { action: 'end', result: result.trim() || null }, me), end);
  };
}
