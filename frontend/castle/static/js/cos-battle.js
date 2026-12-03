// Castles of Sand: the game's own dice and battles with secret tactics (beta).
// The server rolls (POST /cos/dice) and keeps each side's tactic secret until
// all are in (POST /cos/battle, castle/games/cos/battle.py); each power reads
// its own pick at /cos/battle/mine.

let S = null;   // { gid, saving, mine, mineKey, last, locs }

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const POWERS = ['jerusalem', 'antioch', 'artoquids', 'fatimids', 'byzantium', 'seljuk'];
const LABEL = { jerusalem: 'Jerusalem', antioch: 'Antioch', artoquids: 'Artoquids', fatimids: 'Fatimids', byzantium: 'Byzantium', seljuk: 'Seljuks' };
const L = (f) => LABEL[f] || f;
const DICE = [['combat', 'Combat (d10)'], ['advantage', 'Advantage (fort)'], ['move-plains', 'Move event: plains'],
  ['move-desert', 'Move event: desert'], ['move-mountains', 'Move event: mountains'], ['move-water', 'Move event: water'],
  ['pip', 'Pip (explodes on 2)'], ['d10', 'd10 (0-9)'], ['2d6', '2d6']];
const TACTICS = { F: 'Feint', S: 'Skirmish', VS: 'Vanguard Strike', FD: 'Full Deployment', FR: 'Fighting Retreat' };

export function cosBattleBusy() {
  return !!(S && S.saving > 0);
}

async function locations() {
  if (S.locs) return S.locs;
  try {
    const r = await fetch('/castle/static/data/cos-board.json?v=1');
    S.locs = r.ok ? (await r.json()).locations.map(l => l.name).sort() : [];
  } catch (e) { S.locs = []; }
  return S.locs;
}

export async function renderCosBattle(game, ctx) {
  const host = document.getElementById('cos-battle-section');
  if (!host) return;
  if (!game || game.game_type_code !== 'cos') { host.hidden = true; host.innerHTML = ''; S = null; return; }
  if (!S || S.gid !== game.id) S = { gid: game.id, saving: 0, mine: null, mineKey: null, last: null, locs: null, open: false };
  host.hidden = false;
  const b = (game.game_variables || {}).cos_battle || null;
  const me = ctx.faction();
  const ro = ctx.readOnly();
  const inIt = b && b.open && me && [...b.attackers, ...b.defenders].includes(me) && !ro;
  const key = JSON.stringify([me, b && b.seq, b && b.engagement, b && b.picks_in]);
  if (inIt && S.mineKey !== key) {
    try { S.mine = await ctx.api.cosBattleMine(game.id, me); S.mineKey = key; } catch (e) { S.mine = null; }
  } else if (!inIt) S.mine = null;
  const locs = ro ? [] : await locations();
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

function picksTable(rec) {
  return `<table class="cos-battle-picks"><thead><tr><th>Power</th><th>Tactic</th><th>Units</th><th>Noble</th><th>Note</th></tr></thead><tbody>
    ${Object.entries(rec.picks).map(([f, p]) => `<tr><td><span class="faction-${esc(f)}">${esc(L(f))}</span></td><td>${esc(TACTICS[p.tactic] || p.tactic)}</td>
      <td>${p.units}</td><td>${esc(p.noble || '')}</td><td>${esc(p.note || '')}</td></tr>`).join('')}</tbody></table>
    ${(rec.warnings || []).length ? `<ul class="cos-battle-warn">${rec.warnings.map(w => `<li>⚠ ${esc(w)}</li>`).join('')}</ul>` : ''}`;
}

function battleHtml(b, me, ro, inIt, locs) {
  if (!b || !b.open) {
    const last = b && b.history && b.history.length ? `<p class="text-muted text-xs">Last battle: ${esc(b.where)}${b.result ? `, ${esc(b.result)}` : ''}.</p>` : '';
    if (ro) return last;
    return `${last}<div class="cos-battle-new"><strong>A new battle</strong>
      <label>Where <input type="text" id="cos-bt-where" list="cos-bt-locs" maxlength="80" placeholder="A location"></label>
      <datalist id="cos-bt-locs">${locs.map(n => `<option value="${esc(n)}">`).join('')}</datalist>
      <div class="cos-bt-sides"><span>Attackers:</span>${POWERS.map(f => `<label><input type="checkbox" data-side="a" value="${f}"${f === me ? ' checked' : ''}> ${esc(L(f))}</label>`).join('')}</div>
      <div class="cos-bt-sides"><span>Defenders:</span>${POWERS.map(f => `<label><input type="checkbox" data-side="d" value="${f}"> ${esc(L(f))}</label>`).join('')}</div>
      <label><input type="checkbox" id="cos-bt-fort"> The defenders are inside fortifications</label>
      <button class="btn-primary btn-sm" id="cos-bt-open">Open the battle</button></div>`;
  }
  const sides = [...b.attackers, ...b.defenders];
  const status = sides.map(f => `${esc(L(f))} ${(b.picks_in || []).includes(f) ? '✓' : '…'}`).join(' · ');
  const revealedNow = b.revealed && b.revealed.engagement === b.engagement;
  const m = S.mine || {};
  const pick = m.pick || null;
  const text = m.text || {};
  let mine = '';
  if (inIt && !revealedNow) {
    mine = `<div class="cos-bt-pick"><strong>Your tactic, in secret</strong>${pick ? ` <span class="text-muted text-xs">(now: ${esc(TACTICS[pick.tactic])}, ${pick.units} unit(s); you can change it until all are in)</span>` : ''}
      <div class="cos-bt-tactics">${Object.entries(TACTICS).map(([k, t]) => `<label class="cos-bt-tactic" title="${esc(text[k] || '')}">
        <input type="radio" name="cos-bt-tactic" value="${k}"${pick && pick.tactic === k ? ' checked' : ''}> <strong>${esc(t)}</strong>
        <span class="text-muted text-xs">${esc(text[k] || '')}</span></label>`).join('')}</div>
      <label>Units committed <input type="number" id="cos-bt-units" min="1" max="99" value="${pick ? pick.units : 1}"></label>
      <label>Noble <input type="text" id="cos-bt-noble" maxlength="80" value="${esc(pick ? pick.noble : '')}"></label>
      <label>Note <input type="text" id="cos-bt-note" maxlength="200" value="${esc(pick ? pick.note : '')}" placeholder="buffs, debuffs, cards…"></label>
      <button class="btn-primary btn-sm" id="cos-bt-pick">${pick ? 'Change' : 'Choose'}</button></div>`;
  }
  const older = (b.history || []).filter(r => !(revealedNow && r.engagement === b.engagement));
  return `<div class="cos-bt-head"><strong>Battle at ${esc(b.where)}</strong> · engagement ${b.engagement} of 3${b.fortified ? ' · inside fortifications' : ''}
      <div class="text-xs">${b.attackers.map(L).map(esc).join(', ')} against ${b.defenders.map(L).map(esc).join(', ')}</div>
      <div class="text-muted text-xs">${revealedNow ? 'Revealed.' : `Tactics: ${status}`}</div></div>
    ${revealedNow ? picksTable(b.revealed) : ''}
    ${mine}
    ${ro ? '' : `<div class="cos-bt-ctl">${revealedNow && b.engagement < 3 ? '<button class="btn-ghost btn-sm" id="cos-bt-next">Next engagement</button>' : ''}
      <button class="btn-ghost btn-sm" id="cos-bt-end">End the battle</button></div>`}
    ${older.length ? `<details><summary>Earlier engagements</summary>${older.map(r => `<div><em>Engagement ${r.engagement}</em>${picksTable(r)}</div>`).join('')}</details>` : ''}`;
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
  const pick = q('#cos-bt-pick');
  if (pick) pick.onclick = () => {
    const t = host.querySelector('input[name=cos-bt-tactic]:checked');
    if (!t) { alert('Choose a tactic.'); return; }
    send(() => ctx.api.cosBattle(game.id, { action: 'pick', tactic: t.value, units: Number(q('#cos-bt-units').value),
      noble: q('#cos-bt-noble').value.trim() || null, note: q('#cos-bt-note').value.trim() || null }, me), pick);
  };
  const next = q('#cos-bt-next');
  if (next) next.onclick = () => send(() => ctx.api.cosBattle(game.id, { action: 'next' }, me), next);
  const end = q('#cos-bt-end');
  if (end) end.onclick = () => {
    const result = prompt('End the battle. The result, for the journal (optional):', '');
    if (result === null) return;
    send(() => ctx.api.cosBattle(game.id, { action: 'end', result: result.trim() || null }, me), end);
  };
}
