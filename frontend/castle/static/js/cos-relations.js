// Castles of Sand: the Relationship Board (beta).
//
// The rows are the powers with relations to change (the six majors, the nine
// minors); the columns are everyone, the intervening powers and the religions
// too. The server keeps the board (game_variables.cos_rel) and works out what
// a relation means: the caps from rivalries and religions, friend or foe, the
// aggression allowed, truce, trade, alliance, reactions
// (castle/games/cos/relations.py). Changes go one by one through
// POST /cos/relations; the year's checks are rolled by the server (2d6).

let S = null;   // { gid, ctx, game, key, board, sel: [a, b], effects, saving, last }

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const fmt = (v) => v == null ? '' : v > 0 ? `+${v}` : v < 0 ? `−${-v}` : '0';
const pairKey = (a, b) => [a, b].sort().join('|');
const GROUP_LABEL = { major: 'Major powers', minor: 'Minor powers', intervening: 'Intervening powers', religion: 'Religions' };

export function cosRelBusy() {
  return !!(S && S.saving > 0);
}

export async function renderCosRelations(game, ctx) {
  const host = document.getElementById('cos-rel-section');
  if (!host) return;
  if (!game || game.game_type_code !== 'cos') { host.hidden = true; host.innerHTML = ''; S = null; return; }
  host.hidden = false;
  const gv = game.game_variables || {};
  const key = JSON.stringify([gv.cos_rel || null, (gv.cos || {}).rel_year_end ?? null, game.current_turn]);
  if (!S || S.gid !== game.id) {
    S = { gid: game.id, ctx, game, key: null, board: null, sel: null, effects: null, saving: 0, last: null, open: false };
    host.innerHTML = `<details class="cos-rel" id="cos-rel-details"><summary>Relationship Board</summary>
      <div class="cos-rel-body"><div id="cos-rel-top" class="cos-rel-top"></div>
      <div class="cos-rel-scroll"><table id="cos-rel-table" class="cos-rel-table"></table></div>
      <div id="cos-rel-cell" class="cos-rel-cell" hidden></div>
      <div id="cos-rel-last" class="cos-rel-last"></div></div></details>`;
    host.querySelector('#cos-rel-details').addEventListener('toggle', (e) => {
      S.open = e.target.open;
      if (S.open && !S.board) refresh();
    });
  }
  S.ctx = ctx; S.game = game;
  if (S.key !== key && !cosRelBusy()) {
    S.key = key;
    if (S.open || S.board) await refresh();
  }
}

async function refresh() {
  const gid = S.gid;
  const b = await S.ctx.api.cosRelationsBoard(gid);
  if (!S || S.gid !== gid) return;
  S.board = b;
  renderTop(); renderTable();
  if (S.sel) await showCell(...S.sel);
}

// ── above the table: the legend, the checks waiting, the year's end ─────────
function renderTop() {
  const box = document.getElementById('cos-rel-top');
  const b = S.board, ro = S.ctx.readOnly();
  const L = (x) => b.labels[x] || x;
  const checks = [];
  for (const [a, row] of Object.entries(b.state.checks || {}))
    for (const [o, n] of Object.entries(row)) if (n) checks.push(`${L(a)} → ${L(o)} ${fmt(n)}`);
  box.innerHTML = `
    <div class="cos-rel-legend">
      <span class="cos-rel-v v2">+2</span><span class="cos-rel-v v1">+1</span><span class="cos-rel-v v0">0</span><span class="cos-rel-v vm1">−1</span><span class="cos-rel-v vm2">−2</span>
      <span>T truce · t expiring · A allied · V vassal (♛ overlord) · ▲▼ check markers · a red frame: over its limit</span>
    </div>
    <div class="cos-rel-checks">${checks.length ? `Check markers to roll at the year's end: ${checks.map(esc).join('; ')}` : 'No check markers on the board.'}
      ${ro ? '' : b.year_end_done
        ? '<span class="text-muted"> · This year\'s relations are resolved.</span>'
        : ' <button class="btn-ghost btn-sm" id="cos-rel-yearend" title="Interim of turn 6: truces count down, the automatic checks with the caliphs and the vassals are added, every check is rolled (2d6)">Resolve the year\'s end</button>'}
    </div>`;
  const ye = box.querySelector('#cos-rel-yearend');
  if (ye) ye.onclick = async () => {
    if (!confirm('Resolve the relations of the year\'s end? Truces count down and every check is rolled (2d6). This is done once a year.')) return;
    ye.disabled = true;
    S.saving++;
    try {
      const r = await S.ctx.api.cosRelationsYearEnd(S.gid, S.ctx.faction());
      S.last = r.lines || [];
    } catch (e) { alert(e.message || e); }
    finally { S.saving--; }
    renderLast();
    S.ctx.reload();
  };
}

function renderLast() {
  const box = document.getElementById('cos-rel-last');
  if (!box) return;
  box.innerHTML = S.last && S.last.length
    ? `<details open><summary>What changed</summary><ul>${S.last.map(l => `<li>${esc(l)}</li>`).join('')}</ul></details>` : '';
}

// ── the matrix ───────────────────────────────────────────────────────────────
function cellHtml(a, o) {
  const b = S.board, st = b.state;
  if (a === o) return '<td class="cos-rel-self"></td>';
  const v = ((st.rel || {})[a] || {})[o];
  const k = pairKey(a, o);
  const tr = (st.status || {})[k];
  const bond = (st.bonds || {})[k];
  const chk = ((st.checks || {})[a] || {})[o] || 0;
  const cap = ((b.caps || {})[a] || {})[o];
  const over = v != null && cap != null && v > cap;
  const marks = [];
  if (tr) marks.push(tr.kind === 'expiring' ? 't' : 'T');
  if (bond) marks.push(bond.kind === 'ally' ? 'A' : bond.overlord === a ? '♛' : 'V');
  if (chk) marks.push(chk > 0 ? '▲'.repeat(Math.min(chk, 3)) : '▼'.repeat(Math.min(-chk, 3)));
  const cls = v == null ? 'none' : v >= 0 ? `v${v}` : `vm${-v}`;
  const sel = S.sel && S.sel[0] === a && S.sel[1] === o;
  const title = `${b.labels[a]} – ${b.labels[o]}: ${v == null ? 'no relations yet' : fmt(v)}${cap != null && cap < 2 ? ` (limit ${fmt(cap)})` : ''}`;
  return `<td class="cos-rel-c ${cls}${over ? ' over' : ''}${sel ? ' sel' : ''}" data-a="${a}" data-b="${o}" title="${esc(title)}">${fmt(v)}${marks.length ? `<sup>${esc(marks.join(''))}</sup>` : ''}</td>`;
}

function renderTable() {
  const t = document.getElementById('cos-rel-table');
  const b = S.board;
  const me = S.ctx.faction();
  const groups = ['major', 'minor', 'intervening', 'religion'];
  const cols = groups.flatMap(g => b.groups[g]);
  const short = (x) => esc((b.labels[x] || x).replace(/ Caliph$/, '').replace(/ religions$/, ''));
  t.innerHTML = `<thead>
      <tr><th></th>${groups.map(g => `<th colspan="${b.groups[g].length}" class="cos-rel-g">${GROUP_LABEL[g]}</th>`).join('')}<th></th></tr>
      <tr><th></th>${cols.map(c => `<th class="cos-rel-ch"><span>${short(c)}</span></th>`).join('')}<th title="Positive relations: the Political VP">VP</th></tr>
    </thead><tbody>
    ${b.rows.map((a, i) => {
      const sm = (b.summary || {})[a] || {};
      const sep = i === b.majors.length ? ' class="cos-rel-sep"' : '';
      return `<tr${sep}><th class="cos-rel-rh${a === me ? ' me' : ''}">${esc(b.labels[a])}</th>${cols.map(o => cellHtml(a, o)).join('')}
        <td class="cos-rel-vp${(sm.over_limit || []).length ? ' over' : ''}" title="${(sm.over_limit || []).length ? esc(`Over the limit with ${sm.over_limit.map(x => b.labels[x]).join(', ')}`) : ''}">${sm.positive ?? ''}</td></tr>`;
    }).join('')}
    </tbody>`;
  t.querySelectorAll('td[data-a]').forEach(td => td.addEventListener('click', () => showCell(td.dataset.a, td.dataset.b)));
}

// ── one pair: what it means, and the controls ───────────────────────────────
async function showCell(a, o) {
  S.sel = [a, o];
  document.querySelectorAll('#cos-rel-table td.sel').forEach(td => td.classList.remove('sel'));
  document.querySelector(`#cos-rel-table td[data-a="${a}"][data-b="${o}"]`)?.classList.add('sel');
  const gid = S.gid;
  let e;
  try { e = await S.ctx.api.cosRelationsEffects(gid, a, o); } catch (err) { alert(err.message || err); return; }
  if (!S || S.gid !== gid || !S.sel || S.sel[0] !== a || S.sel[1] !== o) return;
  S.effects = e;
  renderCell();
}

function renderCell() {
  const box = document.getElementById('cos-rel-cell');
  const [a, o] = S.sel, e = S.effects, b = S.board;
  const L = (x) => b.labels[x] || x;
  const ro = S.ctx.readOnly();
  const bothPowers = b.rows.includes(o);
  const chk = ((b.state.checks || {})[a] || {})[o] || 0;
  const tr = (b.state.status || {})[pairKey(a, o)] || null;
  const rows = [
    ['Relation', e.value == null ? 'none yet' : fmt(e.value)],
    ['Limit', `${fmt(e.limit)}${(e.limit_why || []).length ? ` (${e.limit_why.join('; ')})` : ''}${e.over_limit ? ' · over it: bring it down' : ''}`],
    ['Standing', e.friend], ['Aggression', e.aggression],
    ['Truce', tr ? `${tr.kind}${tr.kind === 'truce' ? `, ${tr.left} more year(s) before it starts expiring` : ''}` : e.truce_possible == null ? null : e.truce_possible ? 'possible' : 'not possible'],
    ['Trade', e.trade], ['Alliance', e.bond ? (e.bond === 'ally' ? 'allied' : `vassalage: ${L(e.overlord === a ? o : a)} vassal of ${L(e.overlord)}`) : e.alliance],
    ['Reactions', e.reactions],
  ].filter(([, v]) => v != null && v !== '');
  box.hidden = false;
  box.innerHTML = `<div class="cos-rel-cell-head"><strong>${esc(L(a))} – ${esc(L(o))}</strong>
      <button class="btn-ghost btn-sm" data-act="close" title="Close">✕</button></div>
    <dl class="cos-rel-eff">${rows.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join('')}</dl>
    ${(e.notes || []).length ? `<ul class="cos-rel-notes">${e.notes.map(n => `<li>${esc(n)}</li>`).join('')}</ul>` : ''}
    ${ro ? '' : `<div class="cos-rel-ctl">
      <span>Set:</span>${[-2, -1, 0, 1, 2].map(v => `<button class="btn-ghost btn-sm${e.value === v ? ' active' : ''}" data-set="${v}">${fmt(v)}</button>`).join('')}
      <span>Check:</span><button class="btn-ghost btn-sm" data-chk="1" title="A +1 check marker, rolled at the year's end">▲ +1</button>
      <button class="btn-ghost btn-sm" data-chk="-1" title="A −1 check marker">▼ −1</button>
      ${chk ? `<button class="btn-ghost btn-sm" data-act="uncheck">Take off (${fmt(chk)})</button>` : ''}
      ${bothPowers ? `<label>Truce <select data-act="truce">
          <option value="">none</option><option value="truce"${tr?.kind === 'truce' ? ' selected' : ''}>truce</option>
          <option value="expiring"${tr?.kind === 'expiring' ? ' selected' : ''}>expiring</option></select></label>
        <label title="Years the truce runs before it starts expiring">for <input type="number" min="0" max="20" data-act="left" value="${tr?.left ?? 1}"></label>
        <label>Bond <select data-act="bond">
          <option value="">none</option><option value="ally"${e.bond === 'ally' ? ' selected' : ''}>allied</option>
          <option value="vassal:${a}"${e.bond === 'vassal' && e.overlord === a ? ' selected' : ''}>${esc(L(o))} vassal of ${esc(L(a))}</option>
          <option value="vassal:${o}"${e.bond === 'vassal' && e.overlord === o ? ' selected' : ''}>${esc(L(a))} vassal of ${esc(L(o))}</option></select></label>` : ''}
    </div>`}`;
  box.querySelector('[data-act=close]').onclick = () => { S.sel = null; box.hidden = true; renderTable(); };
  if (ro) return;
  box.querySelectorAll('[data-set]').forEach(btn => btn.onclick = () => send([{ op: 'set', a, b: o, v: Number(btn.dataset.set) }]));
  box.querySelectorAll('[data-chk]').forEach(btn => btn.onclick = () => send([{ op: 'check', a, b: o, d: Number(btn.dataset.chk) }]));
  const un = box.querySelector('[data-act=uncheck]');
  if (un) un.onclick = () => send([{ op: 'uncheck', a, b: o }]);
  const tsel = box.querySelector('select[data-act=truce]');
  if (tsel) {
    const left = box.querySelector('input[data-act=left]');
    const sendTruce = () => send([{ op: 'truce', a, b: o, kind: tsel.value || null, left: Math.max(0, Number(left.value) || 0) }]);
    tsel.onchange = sendTruce;
    left.onchange = () => { if (tsel.value) sendTruce(); };
    box.querySelector('select[data-act=bond]').onchange = (ev) => {
      const [kind, ov] = (ev.target.value || '').split(':');
      send([{ op: 'bond', a, b: o, kind: kind || null, ...(ov ? { overlord: ov } : {}) }]);
    };
  }
}

async function send(ops) {
  const gid = S.gid;
  S.saving++;
  try {
    const r = await S.ctx.api.cosRelations(gid, ops, S.ctx.faction());
    if (!S || S.gid !== gid) return;
    if (r.refused && r.refused.length) alert(r.refused.join('\n'));
  } catch (e) {
    alert(`The relation was not saved: ${e.message || e}`);
  } finally {
    if (S && S.gid === gid) S.saving--;
  }
  S.key = null;
  S.ctx.reload();
}

export const _cosRel = { get state() { return S; }, showCell };
