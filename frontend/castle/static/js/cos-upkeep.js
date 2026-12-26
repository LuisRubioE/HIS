import { toast } from './toast.js?v=1';
// alert() no longer stops the page: a toast says the same (toast.js)
const alert = (m) => toast(m, 'notice');
// Castles of Sand: the long sums of the year (beta). A stack's attrition
// rolled by the server; a power's wages and its Foreign Trade worked out,
// charged or credited to the treasury and written in the journal
// (POST /cos/upkeep, castle/games/cos/upkeep.py). CASTLE cannot read armies,
// depots or agreements from the map, so each power says what it has.

let ME = null;  // the power whose wages the page shows
let S = null;   // { gid, open, saving, last, f: {stack, units, hostile:Set}, w: {...}, t: {...} }

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const MAJORS = ['jerusalem', 'antioch', 'artoquids', 'fatimids', 'byzantium', 'seljuk'];
const NAME = { jerusalem: 'Jerusalem', antioch: 'Antioch', artoquids: 'Artoquids', fatimids: 'Fatimids', byzantium: 'Byzantium', seljuk: 'Seljuks' };
// mirrors upkeep.HOSTILE, WAGE_RATES and TRADE_RATES
const HOSTILE = [
  ['season', 'In terrain bad for the time of year: mountains in winter (turns 1 and 6), swamp in spring and fall (2 and 5), desert in summer (3 and 4), deep desert all year'],
];
const WAGES = [['army', 'Army units', 1], ['siege', 'Siege weapons', 1], ['naval', 'Naval units', 5],
  ['depots', 'Depots', 5], ['embassies', 'Owned embassies', 5]];
const TREASURY_ONLY = ['depots', 'embassies'];
const TRADE = [['imports', 'Import agreements', 1], ['exports', 'Export agreements', 2],
  ['pilgrims', 'Pilgrimage sites matched by a pilgrim import', 3], ['bonus', 'Route bonuses (total)', 1]];

export function cosUpkeepBusy() {
  return !!(S && S.saving > 0);
}

const num = (v) => { const n = parseInt(v, 10); return Number.isFinite(n) && n > 0 ? n : 0; };

export async function renderCosUpkeep(game, ctx) {
  const host = document.getElementById('cos-upkeep-section');
  if (!host) return;
  if (!game || game.game_type_code !== 'cos') { host.hidden = true; host.innerHTML = ''; S = null; return; }
  if (!S || S.gid !== game.id) S = { gid: game.id, open: false, saving: 0, last: null,
    f: { stack: '', units: 4, hostile: new Set() },
    w: { counts: {}, unpaid: {}, baggage: 0 }, t: {} };
  host.hidden = false;
  if (cosUpkeepBusy()) return;
  if (host.contains(document.activeElement) && document.activeElement.tagName === 'INPUT') return;   // someone is typing
  const was = host.querySelector(':scope > details'); if (was && S.drawn) S.open = was.open; S.drawn = true;      // opened a moment ago, its toggle event still to come
  host.innerHTML = `<details class="cos-ctl cos-up" ${S.open ? 'open' : ''}>
    <summary>Upkeep: attrition, wages, Foreign Trade</summary>
    <div class="cos-ctl-body">${html(game, ctx)}</div></details>`;
  host.querySelector('details').addEventListener('toggle', (e) => { S.open = e.target.open; });
  wire(host, game, ctx);
}

function state(game) {
  const c = (game.game_variables || {}).cos || {};
  return { treasury: c.treasury || {}, upkeep: c.upkeep || {}, turn: game.current_turn || 1 };
}

function html(game, ctx) {
  const ro = ctx.readOnly();
  const me = ctx.faction();
  const mine = MAJORS.includes(me) && !ro ? me : null;
  ME = mine;
  return `${S.last ? `<div class="cos-up-last">${esc(S.last)}</div>` : ''}
    ${attritionHtml(ro)}
    ${mine ? wagesHtml(game, mine) + tradeHtml(game, mine) : '<p class="text-muted text-xs">Wages and Foreign Trade are each power\'s own: open the page as that power.</p>'}`;
}

function attritionHtml(ro) {
  const f = S.f;
  return `<div class="cos-ctl-box"><strong>Attrition</strong>
    <span class="text-muted text-xs">(Replenish Stockpiles, Foraging; also after a move or a failed force march.
      1 advantage die per 4 units, rounded up; each sword shatters 1 unit or destroys 2 econ, the owner's choice)</span>
    <div class="cos-ctl-set">
      <input id="cos-up-stack" type="text" maxlength="80" placeholder="Stack (e.g. Baldwin I at Ascalon)" value="${esc(f.stack)}" style="max-width:18rem">
      <label>Units <input id="cos-up-units" type="number" min="1" max="999" value="${esc(f.units)}" style="width:5rem"></label>
    </div>
    <div class="cos-up-checks">${HOSTILE.map(([id, t]) =>
      `<label><input type="checkbox" class="cos-up-h" data-id="${id}" ${f.hostile.has(id) ? 'checked' : ''}> ${esc(t)}</label>`).join('')}</div>
    <p class="text-muted text-xs">Acclimation (faction boards): deserts do not inflict attrition on stacks led by the Fatimids, mountains on stacks led by the Artoquids. Leave the terrain unticked for them there.</p>
    <div class="text-xs" id="cos-up-apre">${attritionPreview()}</div>
    ${ro ? '' : `<button class="btn-primary btn-sm" id="cos-up-roll" ${num(f.units) ? '' : 'disabled'}>Roll attrition</button>`}
  </div>`;
}

function attritionPreview() {
  const n = Math.ceil(num(S.f.units) / 4) * (S.f.hostile.size ? 2 : 1);
  return `${n} advantage ${n === 1 ? 'die' : 'dice'}${S.f.hostile.size ? ' (two sets)' : ''}; only swords count.`;
}

function wagesBill() {
  const w = S.w;
  let bill = 0, units = 0;
  const feudal = FEUDAL.includes(ME);
  const rows = WAGES.filter(([k]) => !(feudal && k === 'siege')).map(([k, name, rate]) => {
    const label = feudal && k === 'army' ? 'Mercenary units' : name;
    const count = num(w.counts[k]);
    const unpaid = Math.min(count, num(w.unpaid[k]));
    const cost = (count - unpaid) * rate;
    bill += cost;
    if (!TREASURY_ONLY.includes(k)) units += cost;
    return { k, label, rate, count, unpaid, cost };
  });
  const baggage = Math.min(num(w.baggage), units);
  return { rows, bill, units, baggage, charge: bill - baggage };
}

function halfText(r) {
  if (!r.unpaid) return '';
  return `${Math.ceil(r.unpaid / 2)} ${TREASURY_ONLY.includes(r.k) ? 'back to the pool' : 'disbanded'}`;
}

function wagesSum(b, tr) {
  return `Wages ${b.bill} econ${b.baggage ? `, ${b.baggage} from baggage and local draws` : ''}:
    <strong>${b.charge}</strong> from the treasury (${tr} → ${tr - b.charge})${b.charge > tr ? ' <span style="color:var(--rubric)">: the treasury cannot pay this</span>' : ''}.`;
}

// Every economy collects Foreign Trade whole: the Feudal and Nomad ones halve only
// their Regional Centers (Guidebook v20270101).
const tradeTotal = () => TRADE.reduce((a, [k, , r]) => a + num(S.t[k]) * r, 0);
// The Feudal economies pay no army units but mercenaries, and no siege weapons. Mirrors upkeep.FEUDAL.
const FEUDAL = ['jerusalem', 'antioch'];

function wagesHtml(game, me) {
  const st = state(game);
  const done = (st.upkeep.wages || {})[me] === st.turn;
  if (done) return `<div class="cos-ctl-box"><strong>Pay Wages, ${esc(NAME[me])}</strong>
    <span class="text-xs">Paid this year: the journal has the bill and what is disbanded.</span></div>`;
  const tr = Number(st.treasury[me] || 0);
  const b = wagesBill();
  const rows = b.rows.map(r => `<tr><td>${esc(r.label)}</td>
      <td><input type="number" class="cos-up-wc" data-k="${r.k}" min="0" max="999" value="${r.count || ''}" style="width:4.5rem"></td>
      <td><input type="number" class="cos-up-wu" data-k="${r.k}" min="0" max="999" value="${r.unpaid || ''}" style="width:4.5rem"></td>
      <td>× ${r.rate}</td><td><strong class="cos-up-wcost" data-k="${r.k}">${r.cost}</strong></td>
      <td class="text-xs cos-up-whalf" data-k="${r.k}">${halfText(r)}</td></tr>`).join('');
  const over = b.charge > tr;
  return `<div class="cos-ctl-box"><strong>Pay Wages, ${esc(NAME[me])}</strong>
    <span class="text-muted text-xs">(Interim Turn 4. Count every army unit, siege weapon and naval unit of your stacks,
      and your depots and owned embassies. Half of what goes unpaid is disbanded or returns to its pool)</span>
    ${FEUDAL.includes(me) ? '<p class="text-xs"><strong>Feudal Economy:</strong> only mercenary units, naval units, embassies and depots require maintenance: count only your mercenary army units.</p>' : ''}
    <table class="cos-ctl-table"><thead><tr><th></th><th>You have</th><th>Unpaid</th><th>Rate</th><th>Econ</th><th></th></tr></thead>
      <tbody>${rows}</tbody></table>
    <label class="text-xs">Paid by the stacks from baggage or local draws (units only):
      <input id="cos-up-bag" type="number" min="0" max="${b.units}" value="${num(S.w.baggage) || ''}" style="width:5rem"></label>
    <div class="text-xs"><span id="cos-up-wsum">${wagesSum(b, tr)}</span>
      Half of an odd number unpaid rounds up.</div>
    <button class="btn-primary btn-sm" id="cos-up-wages" ${done || over || !b.rows.some(r => r.count) ? 'disabled' : ''} data-done="${done ? 1 : ''}">${done ? 'Wages paid this year' : `Pay ${b.charge} econ from the treasury`}</button>
  </div>`;
}

function tradeHtml(game, me) {
  const st = state(game);
  const done = (st.upkeep.foreign || {})[me] === st.turn;
  if (done) return `<div class="cos-ctl-box"><strong>Foreign Trade, ${esc(NAME[me])}</strong>
    <span class="text-xs">Collected this year: the journal has the sum.</span></div>`;
  const total = tradeTotal();
  const tr = Number(st.treasury[me] || 0);
  return `<div class="cos-ctl-box"><strong>Foreign Trade, ${esc(NAME[me])}</strong>
    <span class="text-muted text-xs">(Interim Turn 3, after Local Trade. Count from the Agreement Board)</span>
    <table class="cos-ctl-table"><tbody>${TRADE.map(([k, label, r]) => `<tr><td>${esc(label)}</td>
      <td><input type="number" class="cos-up-t" data-k="${k}" min="0" max="999" value="${num(S.t[k]) || ''}" style="width:4.5rem"></td>
      <td>${k === 'bonus' ? '' : `× ${r}`}</td><td><strong class="cos-up-tpart" data-k="${k}">${num(S.t[k]) * r}</strong></td></tr>`).join('')}</tbody></table>
    <div class="text-xs" id="cos-up-tsum" data-tr="${tr}">Foreign Trade <strong>${total}</strong> econ into the treasury (${tr} → ${tr + total}).</div>
    <button class="btn-primary btn-sm" id="cos-up-trade" ${done ? 'disabled' : ''}>${done ? 'Collected this year' : `Collect ${total} econ`}</button>
  </div>`;
}

function wire(host, game, ctx) {
  const me = ctx.faction();
  const body = host.querySelector('.cos-ctl-body');
  // Typing never redraws the inputs (the caret would jump): only the figures change.
  const q = (sel) => body.querySelector(sel);
  const attritionFigures = () => {
    q('#cos-up-apre').innerHTML = attritionPreview();
    const roll = q('#cos-up-roll');
    if (roll) roll.disabled = !num(S.f.units);
  };
  const wageFigures = () => {
    const b = wagesBill();
    const tr = Number(state(game).treasury[me] || 0);
    b.rows.forEach(r => {
      q(`.cos-up-wcost[data-k="${r.k}"]`).textContent = r.cost;
      q(`.cos-up-whalf[data-k="${r.k}"]`).textContent = halfText(r);
    });
    q('#cos-up-wsum').innerHTML = wagesSum(b, tr);
    const btn = q('#cos-up-wages');
    if (!btn.dataset.done) {
      btn.disabled = b.charge > tr || !b.rows.some(r => r.count);
      btn.textContent = `Pay ${b.charge} econ from the treasury`;
    }
  };
  const tradeFigures = () => {
    TRADE.forEach(([k, , r]) => { q(`.cos-up-tpart[data-k="${k}"]`).textContent = num(S.t[k]) * r; });
    const sum = q('#cos-up-tsum');
    const tr = Number(sum.dataset.tr), total = tradeTotal();
    sum.innerHTML = `Foreign Trade <strong>${total}</strong> econ into the treasury (${tr} → ${tr + total}).`;
    const btn = q('#cos-up-trade');
    if (!btn.disabled) btn.textContent = `Collect ${total} econ`;
  };
  const send = async (payload, btn, after) => {
    if (btn) btn.disabled = true;
    S.saving++;
    try {
      const r = await ctx.api.cosUpkeep(game.id, payload, me);
      after(r);
    } catch (e) { alert(e.message || e); if (btn) btn.disabled = false; }
    finally { S.saving--; }
    ctx.reload();
  };
  const stack = body.querySelector('#cos-up-stack');
  if (stack) stack.oninput = () => { S.f.stack = stack.value; };
  const units = body.querySelector('#cos-up-units');
  if (units) units.oninput = () => { S.f.units = units.value; attritionFigures(); };
  body.querySelectorAll('.cos-up-h').forEach(cb => cb.addEventListener('change', () => {
    if (cb.checked) S.f.hostile.add(cb.dataset.id); else S.f.hostile.delete(cb.dataset.id);
    attritionFigures();
  }));
  const roll = body.querySelector('#cos-up-roll');
  if (roll) roll.onclick = () => send({ action: 'attrition', stack: S.f.stack, units: num(S.f.units), hostile: [...S.f.hostile] },
    roll, (r) => { S.last = r.text; });
  body.querySelectorAll('.cos-up-wc').forEach(i => { i.oninput = () => { S.w.counts[i.dataset.k] = i.value; wageFigures(); }; });
  body.querySelectorAll('.cos-up-wu').forEach(i => { i.oninput = () => { S.w.unpaid[i.dataset.k] = i.value; wageFigures(); }; });
  const bag = body.querySelector('#cos-up-bag');
  if (bag) bag.oninput = () => { S.w.baggage = bag.value; wageFigures(); };
  const wages = body.querySelector('#cos-up-wages');
  if (wages) wages.onclick = () => {
    const b = wagesBill();
    if (!confirm(`Pay ${b.bill} econ of wages, ${b.charge} from your treasury? Once a year.`)) return;
    const counts = {}, unpaid = {};
    b.rows.forEach(r => { counts[r.k] = r.count; unpaid[r.k] = r.unpaid; });
    send({ action: 'wages', counts, unpaid, baggage: b.baggage }, wages, (r) => {
      S.last = `Wages paid: ${r.wages.charge} econ from the treasury.`;
      S.w = { counts: {}, unpaid: {}, baggage: 0 };
    });
  };
  body.querySelectorAll('.cos-up-t').forEach(i => { i.oninput = () => { S.t[i.dataset.k] = i.value; tradeFigures(); }; });
  const trade = body.querySelector('#cos-up-trade');
  if (trade) trade.onclick = () => {
    const p = Object.fromEntries(TRADE.map(([k]) => [k, num(S.t[k])]));
    const total = tradeTotal();
    if (!confirm(`Collect ${total} econ of Foreign Trade into your treasury? Once a year.`)) return;
    send({ action: 'foreign', ...p }, trade, (r) => { S.last = `Foreign Trade collected: ${r.foreign.total} econ.`; S.t = {}; });
  };
}
