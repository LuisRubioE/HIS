import { toast } from './toast.js?v=1';
// alert() no longer stops the page: a toast says the same (toast.js)
const alert = (m) => toast(m, 'notice');
// Castles of Sand: victory points on each power's own tracks (beta).
// The tracks are the faction boards'; the server scores them and counts the
// political VP from the Relationship Board (GET /cos/vp, castle/games/cos/vp.py).
// The counts behind the other tracks are set by hand (POST /cos/vp).

let S = null;   // { gid, key, data, saving, open }

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const LABEL = { jerusalem: 'Jerusalem', antioch: 'Antioch', artoquids: 'Artoquids', fatimids: 'Fatimids', byzantium: 'Byzantium', seljuk: 'Seljuks' };
const COLS = [['campaign', 'titles', 'Campaign', 'titles'], ['civic', 'routes', 'Civic', 'route bonuses'],
  ['political', null, 'Political', 'positive relations'], ['religious', 'majority', 'Religious', 'majority locations'],
  ['mission', 'mission', 'Mission', 'mission VP']];

export function cosVpBusy() {
  return !!(S && S.saving > 0);
}

export async function renderCosVp(game, ctx) {
  const host = document.getElementById('cos-vp-section');
  if (!host) return;
  if (!game || game.game_type_code !== 'cos') { host.hidden = true; host.innerHTML = ''; S = null; return; }
  if (!S || S.gid !== game.id) S = { gid: game.id, key: null, data: null, saving: 0, open: false };
  host.hidden = false;
  const gv = game.game_variables || {};
  const key = JSON.stringify([(gv.cos || {}).vp_in, gv.cos_rel, (gv.cos || {}).winner]);
  if (S.key !== key && !cosVpBusy()) {
    S.data = await ctx.api.cosVp(game.id);
    S.key = key;
  }
  if (!S.data) return;
  const was = host.querySelector(':scope > details'); if (was && S.drawn) S.open = was.open; S.drawn = true;      // opened a moment ago, its toggle event still to come
  host.innerHTML = html(S.data, ctx.readOnly(), ctx.faction());
  host.querySelector('details').addEventListener('toggle', (e) => { S.open = e.target.open; });
  if (!ctx.readOnly()) wire(host, game, ctx);
}

function cell(v) {
  return v === 'WIN' ? '<strong class="cos-vp-win">WIN</strong>' : esc(v);
}

function html(d, ro, me) {
  const order = Object.keys(LABEL);
  const w = d.winner;
  const banner = w ? `<div class="cos-vp-banner">🏆 ${w.power ? `${esc(LABEL[w.power] || w.power)} wins` : 'Victory to settle'}: ${esc(w.how)}</div>`
    : d.leader ? `<div class="cos-vp-banner">🏆 ${d.leader.power ? `${esc(LABEL[d.leader.power])} would win now` : 'Victory to settle'}: ${esc(d.leader.how)}</div>` : '';
  const rows = order.map(p => {
    const s = d.scores[p]; if (!s) return '';
    const inp = s.inputs || {};
    const tds = COLS.map(([cat, field, , what]) => {
      const n = field ? inp[field] ?? 0 : s.positive;
      const edit = field && !ro
        ? `<input type="number" min="0" max="${field === 'mission' ? 5 : 999}" value="${n}" data-p="${p}" data-f="${field}" title="${esc(what)}">`
        : `<span class="cos-vp-n" title="${esc(what)}${field ? '' : ', counted from the Relationship Board'}">${n}</span>`;
      return field === 'mission' ? `<td>${edit}</td>` : `<td>${edit} → ${cell(s.vp[cat])}</td>`;
    }).join('');
    const pol = (d.policies[p] || []);
    const cur = pol.find(x => x.name === inp.policy) || pol[0];
    return `<tr class="${p === me ? 'me' : ''}"><td><span class="faction-${esc(p)}">${esc(LABEL[p])}</span>
        <div class="text-muted text-xs">${esc(d.religion[p] || '')}${d.main_cp[p] ? ` · ${esc(d.main_cp[p])} Main Event CP` : ''}</div></td>
      ${tds}<td class="cos-vp-total">${s.total}${s.wins.length ? ' <strong class="cos-vp-win">WIN</strong>' : ''}</td>
      <td class="cos-vp-pol">${ro ? `<strong>${esc(cur ? cur.name : '')}</strong>` : `<select data-p="${p}" data-f="policy">${pol.map(x => `<option${x.name === (cur && cur.name) ? ' selected' : ''}>${esc(x.name)}</option>`).join('')}</select>`}
        <div class="text-muted text-xs">${esc(cur ? cur.text : '')}</div></td></tr>`;
  }).join('');
  return `<details class="cos-vp" ${S.open ? 'open' : ''}><summary>Victory points${w ? ' · 🏆' : ''}</summary>
    ${banner}
    <p class="text-muted text-xs">Each power scores on its own board's tracks. Political VP counts the positive relations on the Relationship Board; the other counts are set by hand. A WIN box wins at once; otherwise more than 20 VP and the most, checked at the year's end (Year End interim, after Relations).</p>
    <div class="cos-vp-scroll"><table class="cos-vp-table"><thead><tr><th>Power</th>${COLS.map(([, , l, what]) => `<th title="${esc(what)}">${esc(l)}</th>`).join('')}<th>Total</th><th>Policy</th></tr></thead>
    <tbody>${rows}</tbody></table></div></details>`;
}

function wire(host, game, ctx) {
  const save = async (el, value) => {
    el.disabled = true;
    S.saving++;
    try { await ctx.api.cosVpSet(game.id, { power: el.dataset.p, field: el.dataset.f, value }, ctx.faction()); }
    catch (e) { alert(e.message || e); }
    finally { S.saving--; S.key = null; }
    ctx.reload();
  };
  host.querySelectorAll('input[data-f]').forEach(i => i.addEventListener('change', () => {
    const v = Number(i.value);
    if (!Number.isInteger(v) || v < 0) { alert('A count is a whole number, 0 or more.'); return; }
    save(i, v);
  }));
  host.querySelectorAll('select[data-f]').forEach(s => s.addEventListener('change', () => save(s, s.value)));
}
