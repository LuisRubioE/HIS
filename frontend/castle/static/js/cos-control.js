import { toast } from './toast.js?v=1';
// alert() no longer stops the page: a toast says the same (toast.js)
const alert = (m) => toast(m, 'notice');
// Castles of Sand: who controls each location, read from the map (beta).
// The printed control blocks of the map say who owns each location at the
// start; a control marker put on a block (or on the location) changes it.
// From that the server counts each power's locations, regional centres and
// areas, its Local Trade and the Harvest (GET/POST /cos/control,
// castle/games/cos/control.py). Nothing is enforced.

let S = null;   // { gid, key, data, saving, open, loc, what, besieged:Set, developed:Set, hBesieged:Set }

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const POWERS = ['jerusalem', 'antioch', 'artoquids', 'fatimids', 'byzantium', 'seljuk'];
const NAME = { jerusalem: 'Jerusalem', antioch: 'Antioch', artoquids: 'Artoquids', fatimids: 'Fatimids', byzantium: 'Byzantium',
  seljuk: 'Seljuks', danishmends: 'Danishmends', aleppo: 'Aleppo', damascus: 'Damascus', edessa: 'Edessa', hethumids: 'Hethumids',
  mosul: 'Mosul', rubenids: 'Rubenids', tripoli: 'Tripoli', vasilids: 'Vasilids', independent: 'Independent',
  hospitallers: 'Hospitallers', templars: 'Templars', nizari: 'Nizari', venice: 'Venice', genoa: 'Genoa', pisa: 'Pisa' };
const owner = (o) => o ? (NAME[o] || o) : 'Uncontrolled';
const REL = { latin: 'Latin', orthodox: 'Orthodox', armenian: 'Armenian', sunni: 'Sunni', shia: 'Shia', minor: 'Minor religions' };
const CUL = { arab: 'Arab', armenian: 'Armenian', byzantine: 'Byzantine', frank: 'Frankish', persian: 'Persian', turk: 'Turkic', E: 'Egyptian' };
const cul = (c) => c ? (CUL[c] || c) : 'none printed';
// who can be given a location with a marker (the NPPs only by going back to the printed block)
const OWNERS = [...POWERS, 'danishmends', 'hospitallers', 'templars', 'nizari', 'venice', 'genoa', 'pisa', 'independent'];

export function cosControlBusy() {
  return !!(S && S.saving > 0);
}

function boardKey(game) {
  const gv = game.game_variables || {};
  const b = gv.cos_board || {};
  const c = gv.cos || {};
  return JSON.stringify([(b.pieces || []).map(m => `${m.id}:${m.p}:${m.x},${m.y}:${m.f || 0}`), c.trade_done || [], !!c.harvest_done,
    c.treasury || {}, c.stage || '', c.turn_in_year || 0, c.construction_done || null]);
}

export async function renderCosControl(game, ctx) {
  const host = document.getElementById('cos-control-section');
  if (!host) return;
  if (!game || game.game_type_code !== 'cos') { host.hidden = true; host.innerHTML = ''; S = null; return; }
  if (!S || S.gid !== game.id) S = { gid: game.id, key: null, data: null, saving: 0, open: false, loc: '', what: 'owner',
    besieged: new Set(), developed: new Set(), hBesieged: new Set(), kBesieged: new Set(), repairs: new Set() };
  host.hidden = false;
  const key = boardKey(game);
  if (S.key !== key && !cosControlBusy()) {
    try { S.data = await ctx.api.cosControl(game.id); S.key = key; } catch (e) { if (!S.data) throw e; }
  }
  if (!S.data) return;
  const was = host.querySelector(':scope > details'); if (was && S.drawn) S.open = was.open; S.drawn = true;      // opened a moment ago, its toggle event still to come
  host.innerHTML = `<details class="cos-ctl" ${S.open ? 'open' : ''}>
    <summary>Map control: locations, Local Trade, Harvest, Construction</summary>
    <div class="cos-ctl-body">${html(ctx)}</div></details>`;
  host.querySelector('details').addEventListener('toggle', (e) => { S.open = e.target.open; });
  wire(host, game, ctx);
}

// Mirrors control.local_trade: the capital earns DV + 1, and 2 more as a
// regional centre when not besieged; a besieged centre earns nothing. A +1
// tile on the location (no build tokens left on it) is a Public Works.
const isDev = (r) => r.centre && (r.developed_tile || S.developed.has(r.id));
function tradeNet(r) {
  const bes = r.centre && S.besieged.has(r.id);
  if (bes && !r.capital) return 0;
  const base = (r.capital ? (r.dv || 0) + 1 : 0) + (r.centre && !bes ? 2 : 0);
  return base - r.minus.length + (isDev(r) ? 1 : 0);
}

// Faction boards: "Regional Center trade income is halved" (Feudal Economy: Jerusalem,
// Antioch; Nomad Economy: the Seljuks): all but the capital's DV, below 0 too, rounded
// up. Mirrors control.local_trade.
const HALF_TRADE = { jerusalem: 'Feudal Economy', antioch: 'Feudal Economy', seljuk: 'Nomad Economy' };
const tradeGross = (t) => t.rows.reduce((a, r) => a + tradeNet(r), 0);     // may be below 0 (Daniel Hartsig)
function tradeTotal(t) {
  const g = tradeGross(t);
  return HALF_TRADE[t.power] ? t.whole + Math.ceil((g - t.whole) / 2) : g;
}

function html(ctx) {
  const D = S.data;
  const me = ctx.faction();
  const ro = ctx.readOnly();
  const mePower = POWERS.includes(me) ? me : null;
  const rows = POWERS.map(p => {
    const v = D.powers[p];
    const t = D.trade[p];
    return `<tr><td class="faction-${p}">${esc(NAME[p])}</td><td>${v.locations}</td>
      <td title="${esc(v.centres.map(i => D.names[i]).join(', '))}">${v.centres.length}</td><td>${v.areas}</td>
      <td>${v.capital_held ? '✓' : '<strong>✗ lost</strong>'} ${esc(D.names[v.capital] || '')}</td>
      <td>${esc(REL[v.religion] || '')} ${v.religion_locations}</td>
      <td>${t.total}${D.trade_done.includes(p) ? ' <span class="text-muted text-xs">(collected)</span>' : ''}</td></tr>`;
  }).join('');
  const table = `<table class="cos-ctl-table"><thead><tr><th>Power</th><th title="Locations it owns">Locations</th>
    <th title="Regional centres it owns">Centres</th><th title="Areas where it owns more than half of the locations">Areas</th>
    <th>Capital</th><th title="Locations of its religion (patriarchs are not counted)">Religion</th><th title="Local Trade as the map stands, no siege">Trade</th></tr></thead>
    <tbody>${rows}</tbody></table>
    <p class="text-muted text-xs">Read from the printed control blocks and the markers on them. Religion counts locations only:
    the Religious VP track also counts patriarchs and is kept by hand in the VP panel.</p>`;
  return `${table}${mePower && !ro ? tradeHtml(mePower) : ''}${harvestHtml(ro)}${constructionHtml(ro)}${setHtml(ro)}${areasHtml()}`;
}

function tradeHtml(p) {
  const D = S.data;
  const t = D.trade[p];
  const done = D.trade_done.includes(p);
  const lines = t.rows.map(r => `<li data-id="${esc(r.id)}">${esc(r.name)}: ${r.capital ? `DV ${r.dv} +1 capital, +2 centre` : r.centre ? '2' : 'not a centre'}
      ${r.minus.length ? ` −${r.minus.length} (${esc(r.minus.join(', '))})` : ''}
      ${r.centre ? `<label class="text-xs"><input type="checkbox" class="cos-ctl-bes" ${S.besieged.has(r.id) ? 'checked' : ''}> besieged</label>
      ${r.developed_tile ? '<span class="text-xs">Public Works (+1 tile on the map)</span>'
        : `<label class="text-xs" title="Public Works: a +1 marker on the location's DV. CASTLE sees a +1 tile placed at the lower right of the location; tick it if the tile is elsewhere">
          <input type="checkbox" class="cos-ctl-dev" ${S.developed.has(r.id) ? 'checked' : ''}> Public Works (+1)</label>${r.developing ? ' <span class="text-xs text-muted">(+1 tile under build tokens: not yet)</span>' : ''}`}` : ''}
      → <strong>${tradeNet(r)}</strong></li>`).join('');
  return `<div class="cos-ctl-box"><strong>Your Local Trade</strong> <span class="text-muted text-xs">(Interim Turn 3: the capital earns its DV + 1;
      each owned regional centre not besieged, the capital too, 2; −1 per Italian Quarter, devastation and unrest in your locations; +1 per Public Works.
      As on the faction board's Finances. It may be below 0: a treasury that cannot pay stops at 0 and the power suffers Civil War)</span>
    ${t.capital_held ? '' : `<p class="text-xs"><strong>Your capital is not yours:</strong> it earns nothing.</p>`}
    <ul class="cos-ctl-list">${lines || '<li>No regional centre</li>'}</ul>
    ${HALF_TRADE[p] ? `<p class="text-xs">Your ${HALF_TRADE[p]} halves all but the capital's DV (rounded up): ${t.whole} + ${tradeGross(t) - t.whole} / 2 = <strong>${tradeTotal(t)}</strong>. Your harvest never produces econ.</p>` : ''}
    <button class="btn-primary btn-sm" id="cos-ctl-trade" ${done ? 'disabled' : ''}>${done ? 'Collected this year' : tradeTotal(t) < 0 ? `Pay ${-tradeTotal(t)} econ of Local Trade from the treasury` : `Collect ${tradeTotal(t)} econ into the treasury`}</button></div>`;
}

function harvestHtml(ro) {
  const D = S.data;
  const h = D.harvest;
  const rows = h.areas.map(a => {
    const locs = a.net_good ? ((D.areas[a.area] || {}).locations || []) : [];
    const owned = locs.filter(i => POWERS.includes(D.locations[i].owner));
    return `<li><strong>${esc(a.name)}</strong>: ${a.good} good, ${a.poor} poor
      ${Object.keys(a.income).length ? `→ ${Object.entries(a.income).map(([p, n]) => `${esc(NAME[p])} +${n}`).join(', ')}` : ''}
      ${a.notes.length ? `<span class="text-xs"> · ${a.notes.map(esc).join('; ')}</span>` : ''}
      ${!ro && owned.length ? `<div class="text-xs">Besieged: ${owned.map(i => `<label><input type="checkbox" class="cos-ctl-hbes" data-id="${esc(i)}" ${S.hBesieged.has(i) ? 'checked' : ''}> ${esc(D.names[i])}</label>`).join(' ')}</div>` : ''}</li>`;
  }).join('');
  const inc = Object.entries(h.income).filter(([, n]) => n).map(([p, n]) => `${esc(NAME[p])} +${n}`).join(', ');
  return `<div class="cos-ctl-box"><strong>Harvest</strong> <span class="text-muted text-xs">(Turn 5: put the Bumper crop (good) and
      Failed harvest (poor) tokens on the map; each counts in the area of the nearest location)</span>
    ${rows ? `<ul class="cos-ctl-list">${rows}</ul>` : '<p class="text-muted text-xs">No harvest token on the map.</p>'}
    <p class="text-xs">${inc ? `Income: ${inc}.` : 'No harvest income.'} Areas with no poor harvest lose their depletion
      (${h.depletion.length} token${h.depletion.length === 1 ? '' : 's'}).${h.stray.length ? ` ${h.stray.length} token(s) far from any location are not counted.` : ''}</p>
    ${ro ? '' : `<button class="btn-ghost btn-sm" id="cos-ctl-harvest" ${D.harvest_done ? 'disabled' : ''}>${D.harvest_done ? 'Resolved this year'
      : 'Resolve the Harvest: pay the income, take off the tokens and the depletion'}</button>`}</div>`;
}

// Interim step 3, Construction (castle/games/cos/construction.py): one build and
// one demolition token off each location not under siege, a breach for each
// demolition token. The tiles carry numbers: a "3" is three tokens.
function constructionHtml(ro) {
  const D = S.data;
  const rows = (D.construction || []).map(r => {
    const bes = r.invested || S.kBesieged.has(r.location);
    const parts = [];
    if (r.build) parts.push(`${r.build} build${r.developing ? ' (Public Works: +1 under them)' : r.fort ? ' (fortifications)' : ''}`);
    if (r.demolition) parts.push(`${r.demolition} demolition${r.razed ? ' (razing)' : ''}`);
    if (r.breaches) parts.push(`${r.breaches} breach${r.breaches === 1 ? '' : 'es'}`);
    return `<li data-loc="${esc(r.location)}"><strong>${esc(r.name)}</strong>: ${parts.join(', ')}
      ${r.invested ? ' <span class="text-xs">· invested: no work</span>'
        : ro ? '' : ` <label class="text-xs"><input type="checkbox" class="cos-ctl-kbes" ${bes ? 'checked' : ''}> under siege</label>`}
      ${!ro && r.build && r.breaches && !r.invested ? ` <label class="text-xs" title="Repair Defenses tops each breach with a build token: when the build token goes, a breach goes with it">
        <input type="checkbox" class="cos-ctl-rep" ${S.repairs.has(r.location) ? 'checked' : ''}> the build tokens repair breaches</label>` : ''}</li>`;
  }).join('');
  const can = D.stage === 'interim' && !D.construction_done;
  return `<div class="cos-ctl-box"><strong>Construction</strong> <span class="text-muted text-xs">(every interim, step 3: one build and
      one demolition token come off each location not under siege; each demolition token adds a breach. A tile's number is its tokens.
      What a finished work does is yours to apply: CASTLE says which finished)</span>
    ${rows ? `<ul class="cos-ctl-list">${rows}</ul>` : '<p class="text-muted text-xs">No build or demolition tokens on the map.</p>'}
    ${ro ? '' : `<button class="btn-ghost btn-sm" id="cos-ctl-construction" ${can ? '' : 'disabled'}>${D.construction_done ? 'Done in this interim'
      : D.stage !== 'interim' ? 'Construction is done in the interim' : 'Do the Construction step for everyone'}</button>`}</div>`;
}

function setHtml(ro) {
  if (ro) return '';
  const D = S.data;
  const names = Object.entries(D.names).sort((a, b) => a[1].localeCompare(b[1]));
  const cur = S.loc && D.locations[S.loc];
  const opts = S.what === 'owner'
    ? [['', 'Uncontrolled'], ...OWNERS.map(p => [p, NAME[p]])]
    : S.what === 'religion' ? Object.entries(REL) : Object.entries(CUL);
  return `<div class="cos-ctl-box"><strong>Change control</strong> <span class="text-muted text-xs">(the marker goes on the location's block)</span>
    <div class="cos-ctl-set">
      <select id="cos-ctl-loc"><option value="">Location…</option>${names.map(([i, n]) => `<option value="${esc(i)}" ${i === S.loc ? 'selected' : ''}>${esc(n)}</option>`).join('')}</select>
      <select id="cos-ctl-what">${['owner', 'religion', 'culture'].map(w => `<option ${w === S.what ? 'selected' : ''}>${w}</option>`).join('')}</select>
      <select id="cos-ctl-val">${opts.map(([v, t]) => `<option value="${esc(v)}">${esc(t)}</option>`).join('')}<option value="printed">As printed</option></select>
      <button class="btn-primary btn-sm" id="cos-ctl-set" ${S.loc ? '' : 'disabled'}>Set</button>
    </div>
    ${cur ? `<div class="text-xs">${esc(D.names[S.loc])}: ${esc(owner(cur.owner))}${cur.owner_by === 'marker' ? ' (marker)' : ''},
      ${esc(REL[cur.religion] || cur.religion)}${cur.religion_by === 'marker' ? ' (marker)' : ''},
      ${esc(cul(cur.culture))}${cur.culture_by === 'marker' ? ' (marker)' : ''}; printed ${esc(owner(['independent', 'uncontrolled-plains', 'uncontrolled-marsh', 'uncontrolled-mountains', 'uncontrolled-desert'].includes(cur.printed) ? null : cur.printed))}</div>` : ''}
  </div>`;
}

function areasHtml() {
  const D = S.data;
  const list = Object.entries(D.areas).filter(([, a]) => a.locations.length > 1)
    .sort((a, b) => (D.area_names[a[0]] || '').localeCompare(D.area_names[b[0]] || ''));
  return `<details><summary>Areas of several locations (${list.length})</summary><ul class="cos-ctl-list">${list.map(([id, a]) =>
    `<li>${esc(D.area_names[id])}: ${a.owner ? esc(owner(a.owner)) : '<em>contested</em>'}, ${a.religion ? esc(REL[a.religion]) : '<em>no religious majority</em>'},
      ${a.culture ? esc(cul(a.culture)) : '<em>no cultural majority</em>'}</li>`).join('')}</ul>
    <p class="text-muted text-xs">A regional centre is an area of its own. Coastal areas and river segments, counted from their connected ports, are not shown.</p></details>`;
}

function wire(host, game, ctx) {
  const me = ctx.faction();
  const send = async (body, btn) => {
    if (btn) btn.disabled = true;
    S.saving++;
    try {
      S.data = await ctx.api.cosControlDo(game.id, body, me);
      S.key = null;
    } catch (e) { alert(e.message || e); if (btn) btn.disabled = false; }
    finally { S.saving--; }
    ctx.reload();
  };
  const redraw = () => { host.querySelector('.cos-ctl-body').innerHTML = html(ctx); wire(host, game, ctx); };
  host.querySelectorAll('.cos-ctl-bes, .cos-ctl-dev').forEach(cb => cb.addEventListener('change', () => {
    const id = cb.closest('li').dataset.id;
    const set = cb.classList.contains('cos-ctl-bes') ? S.besieged : S.developed;
    if (cb.checked) set.add(id); else set.delete(id);
    redraw();
  }));
  host.querySelectorAll('.cos-ctl-hbes').forEach(cb => cb.addEventListener('change', () => {
    if (cb.checked) S.hBesieged.add(cb.dataset.id); else S.hBesieged.delete(cb.dataset.id);
  }));
  const trade = host.querySelector('#cos-ctl-trade');
  if (trade) trade.onclick = () => {
    const t = S.data.trade[me];
    const n = tradeTotal(t);
    if (confirm(n < 0 ? `Local Trade is ${n}: pay ${-n} econ from your treasury? If it cannot pay, it stops at 0 and you suffer Civil War. Once a year.`
      : `Collect ${n} econ of Local Trade into your treasury? Once a year.`))
      send({ action: 'trade', besieged: [...S.besieged], developed: [...S.developed] }, trade);
  };
  host.querySelectorAll('.cos-ctl-kbes, .cos-ctl-rep').forEach(cb => cb.addEventListener('change', () => {
    const id = cb.closest('li').dataset.loc;
    const set = cb.classList.contains('cos-ctl-kbes') ? S.kBesieged : S.repairs;
    if (cb.checked) set.add(id); else set.delete(id);
  }));
  const cons = host.querySelector('#cos-ctl-construction');
  if (cons) cons.onclick = () => {
    if (confirm('Do the Construction step for every location? One build and one demolition token come off each location not under siege. Once an interim.'))
      send({ action: 'construction', besieged: [...S.kBesieged], repairs: [...S.repairs] }, cons);
  };
  const harvest = host.querySelector('#cos-ctl-harvest');
  if (harvest) harvest.onclick = () => {
    if (confirm('Resolve the Harvest for everyone? The income goes into the treasuries, and the harvest tokens and the depletion come off the map. Once a year.'))
      send({ action: 'harvest', besieged: [...S.hBesieged] }, harvest);
  };
  const loc = host.querySelector('#cos-ctl-loc');
  if (loc) loc.onchange = () => { S.loc = loc.value; redraw(); };
  const what = host.querySelector('#cos-ctl-what');
  if (what) what.onchange = () => { S.what = what.value; redraw(); };
  const set = host.querySelector('#cos-ctl-set');
  if (set) set.onclick = () => {
    const v = host.querySelector('#cos-ctl-val').value;
    send({ action: 'set', location: S.loc, what: S.what, value: v === '' ? null : v }, set);
  };
}
