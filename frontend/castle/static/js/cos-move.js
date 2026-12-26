import { toast } from './toast.js?v=1';
// alert() no longer stops the page: a toast says the same (toast.js)
const alert = (m) => toast(m, 'notice');
// Castles of Sand: the hidden speed roll of a moving stack (beta).
// The server rolls for the next player in turn order, who keeps the result
// (GET /cos/move/mine); the mover spends MP crossing by crossing until it runs
// out, and only then is the roll revealed (POST /cos/move, castle/games/cos/move.py).

let S = null;   // { gid, saving, keeping, keepKey, open, form, rows }
// What the player is typing survives a re-render (any reload of the page, a
// die rolled elsewhere): the new-move form and each moving stack's crossing.
const FORM0 = () => ({ stack: '', kind: 'land', fm: false, forage: false });

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const LABEL = { jerusalem: 'Jerusalem', antioch: 'Antioch', artoquids: 'Artoquids', fatimids: 'Fatimids', byzantium: 'Byzantium', seljuk: 'Seljuks' };
const L = (f) => LABEL[f] || f;
const KINDS = [['land', 'On land (1d10)'], ['light', 'On land, no infantry, 5 econ or less (2d10)'], ['water', 'On water (3d10)'],
  ['holy_war', 'Holy War stack on land (2d10)'], ['convoy_land', 'Convoy on land (1d10)'], ['convoy_water', 'Convoy on water (3d10)']];
const KIND = Object.fromEntries(KINDS);
const STATUS = { expended: 'movement spent', stopped: 'could not pay a crossing', ended: 'stopped', merged: 'merged' };

export function cosMoveBusy() {
  return !!(S && S.saving > 0);
}

export async function renderCosMove(game, ctx) {
  const host = document.getElementById('cos-move-section');
  if (!host) return;
  if (!game || game.game_type_code !== 'cos') { host.hidden = true; host.innerHTML = ''; S = null; return; }
  if (!S || S.gid !== game.id) S = { gid: game.id, saving: 0, keeping: [], keepKey: null, open: false, form: FORM0(), rows: {} };
  host.hidden = false;
  const st = (game.game_variables || {}).cos_move || { moves: [] };
  const moves = st.moves || [];
  const me = ctx.faction();
  if (S.formFor !== me) { S.form = FORM0(); S.rows = {}; S.formFor = me; }   // each power its own form
  const ro = ctx.readOnly();
  const mustKeep = !ro && me && moves.some(m => m.open && m.keeper === me);
  const key = JSON.stringify([me, moves.map(m => [m.id, m.open, m.spent, m.medium, m.steps.length])]);
  if (mustKeep && S.keepKey !== key && !cosMoveBusy()) {
    try { S.keeping = (await ctx.api.cosMoveMine(game.id, me)).keeping || []; S.keepKey = key; } catch (e) { S.keeping = []; }
  } else if (!mustKeep) S.keeping = [];
  const open = moves.filter(m => m.open);
  const was = host.querySelector(':scope > details'); if (was && S.drawn) S.open = was.open; S.drawn = true;      // opened a moment ago, its toggle event still to come
  host.innerHTML = `<details class="cos-move" ${S.open || S.keeping.length || (me && open.some(m => m.power === me)) ? 'open' : ''}>
    <summary>Movement: hidden speed${open.length ? ` · ${open.length} moving` : ''}</summary>
    <div class="cos-move-body">${html(moves, me, ro)}</div></details>`;
  host.querySelector('details').addEventListener('toggle', (e) => { S.open = e.target.open; });
  if (!ro) wire(host, game, ctx);
}

function speed(r) {
  if (!r) return '';
  if (r.from) return `${r.from_left} MP split from #${r.from}`;
  const f = r.faces || [];
  return f.length > 1 ? `${f.join('+')} = ${r.total} MP` : `${r.total} MP`;
}

function steps(m) {
  return (m.steps || []).map(s => s.mp ? `${s.mp}${s.note ? ` (${esc(s.note)})` : ''}` : esc(s.note)).join(', ');
}

function html(moves, me, ro) {
  const open = moves.filter(m => m.open);
  const mine = open.filter(m => m.power === me && !ro);
  const others = open.filter(m => !(m.power === me && !ro));
  const ended = moves.filter(m => !m.open && m.reveal).slice(-6).reverse();
  const form = ro || !me ? '' : `<div class="cos-move-new"><strong>Move a stack</strong>
      <label>Stack <input type="text" id="cos-mv-stack" maxlength="80" placeholder="Its noble, or where it is" value="${esc(S.form.stack)}"></label>
      <label>Speed <select id="cos-mv-kind">${KINDS.map(([k, t]) => `<option value="${k}"${S.form.kind === k ? ' selected' : ''}>${esc(t)}</option>`).join('')}</select></label>
      <label title="Only after the strategy check succeeds: one die more"><input type="checkbox" id="cos-mv-fm"${S.form.fm ? ' checked' : ''}> Force march (check passed)</label>
      <label title="A stack with a Foraging token moves at half its MP"><input type="checkbox" id="cos-mv-forage"${S.form.forage ? ' checked' : ''}> Foraging</label>
      <button class="btn-primary btn-sm" id="cos-mv-roll">Roll the speed, hidden</button></div>`;
  const keeping = S.keeping.length ? `<div class="cos-move-keep"><strong>You keep these speeds</strong> <span class="text-muted text-xs">(the next player in turn order keeps the roll; do not tell the mover)</span>
      <ul>${S.keeping.map(k => `<li>${esc(L(k.power))}, ${esc(k.stack)} (#${k.id}): ${esc(speed(k))}, <strong>${k.left} MP left</strong></li>`).join('')}</ul></div>` : '';
  const myRows = mine.map(m => {
    const merge = mine.filter(x => x.id !== m.id), typed = S.rows[m.id] || {};
    return `<div class="cos-move-mine" data-id="${m.id}">
      <div><strong>${esc(m.stack)}</strong> <span class="text-muted text-xs">#${m.id} · ${esc(KIND[m.kind] || m.kind)} · on ${esc(m.medium)} · kept by ${m.keeper ? esc(L(m.keeper)) : 'the server'}</span></div>
      <div class="text-xs">${m.spent} MP spent${m.steps.length ? `: ${steps(m)}` : ''}</div>
      <div class="cos-move-ctl">
        <select class="cos-mv-mp" title="The crossing's cost">${[1, 2, 3, 6].map(n => `<option value="${n}"${Number(typed.mp) === n ? ' selected' : ''}>${n} MP</option>`).join('')}</select>
        <input type="text" class="cos-mv-note" maxlength="120" placeholder="Where to (journal)" value="${esc(typed.note || '')}">
        <button class="btn-primary btn-sm" data-act="step">Cross</button>
        <button class="btn-ghost btn-sm" data-act="medium" title="At a neutral or friendly port: half of what is left, then ${m.medium === 'water' ? 'a third' : 'three times'}">${m.medium === 'water' ? 'Debark' : 'Embark'}</button>
        <button class="btn-ghost btn-sm" data-act="split" title="The new stack keeps the MP left">Split</button>
        ${merge.length ? `<select class="cos-mv-into"><option value="">Merge into…</option>${merge.map(x => `<option value="${x.id}">${esc(x.stack)} (#${x.id})</option>`).join('')}</select>` : ''}
        <button class="btn-ghost btn-sm" data-act="end">End the move</button>
      </div></div>`;
  }).join('');
  const otherRows = others.length ? `<ul class="cos-move-list">${others.map(m => `<li><span class="faction-${esc(m.power)}">${esc(L(m.power))}</span>
      ${esc(m.stack)} (#${m.id}), on ${esc(m.medium)}: ${m.spent} MP spent${m.steps.length ? ` (${steps(m)})` : ''}</li>`).join('')}</ul>` : '';
  const endedRows = ended.length ? `<details><summary>Ended moves</summary><ul class="cos-move-list">${ended.map(m => `<li><span class="faction-${esc(m.power)}">${esc(L(m.power))}</span>
      ${esc(m.stack)} (#${m.id}): ${esc(STATUS[m.status] || m.status)}. Speed ${esc(speed(m.reveal))}, ${m.spent} MP spent${m.reveal.left ? `, ${m.reveal.left} left` : ''}</li>`).join('')}</ul></details>` : '';
  return `${form}${keeping}${myRows}${otherRows}${endedRows}
    ${!form && !keeping && !myRows && !otherRows && !endedRows ? '<p class="text-muted text-xs">No stack is moving.</p>' : ''}`;
}

function wire(host, game, ctx) {
  const me = ctx.faction();
  const send = async (body, btn) => {
    if (btn) btn.disabled = true;
    S.saving++;
    let r = null;
    try { r = await ctx.api.cosMove(game.id, body, me); } catch (e) { alert(e.message || e); if (btn) btn.disabled = false; }
    finally { S.saving--; }
    S.keepKey = null;
    ctx.reload();
    return r;
  };
  const f = (sel, ev, fn) => { const el = host.querySelector(sel); if (el) el.addEventListener(ev, () => fn(el)); };
  f('#cos-mv-stack', 'input', el => { S.form.stack = el.value; });
  f('#cos-mv-kind', 'change', el => { S.form.kind = el.value; });
  f('#cos-mv-fm', 'change', el => { S.form.fm = el.checked; });
  f('#cos-mv-forage', 'change', el => { S.form.forage = el.checked; });
  const roll = host.querySelector('#cos-mv-roll');
  if (roll) roll.onclick = async () => {
    const stack = host.querySelector('#cos-mv-stack').value.trim();
    if (!stack) { alert('Name the stack (its noble or where it is).'); return; }
    const form = S.form;
    S.form = FORM0();             // rolled: the form starts afresh (given back if the roll failed)
    const r = await send({ action: 'roll', stack, kind: host.querySelector('#cos-mv-kind').value,
      force_march: host.querySelector('#cos-mv-fm').checked, foraging: host.querySelector('#cos-mv-forage').checked }, roll);
    if (!r) S.form = form;
  };
  host.querySelectorAll('.cos-move-mine').forEach(row => {
    const id = Number(row.dataset.id);
    const typed = () => (S.rows[id] = S.rows[id] || {});
    row.querySelector('.cos-mv-mp')?.addEventListener('change', e => { typed().mp = e.target.value; });
    row.querySelector('.cos-mv-note')?.addEventListener('input', e => { typed().note = e.target.value; });
    row.querySelectorAll('button[data-act]').forEach(b => b.addEventListener('click', async () => {
      const act = b.dataset.act;
      if (act === 'step') {
        const r = await send({ action: 'step', move: id, mp: Number(row.querySelector('.cos-mv-mp').value),
          note: row.querySelector('.cos-mv-note').value.trim() || null }, b);
        if (r && r.taken === false) alert(r.lines.join('\n'));
        else if (r) delete S.rows[id];    // crossed: the next crossing starts afresh
      } else if (act === 'split') {
        const stack = prompt('Name the new stack:', '');
        if (stack && stack.trim()) send({ action: 'split', move: id, stack: stack.trim() }, b);
      } else if (act === 'end') {
        if (confirm('End this move? Its speed is revealed.')) send({ action: 'end', move: id }, b);
      } else send({ action: act, move: id }, b);
    }));
    const into = row.querySelector('.cos-mv-into');
    if (into) into.addEventListener('change', () => {
      if (!into.value) return;
      if (confirm('Merge these stacks? The merged stack keeps the lesser speed.')) send({ action: 'merge', move: id, into: Number(into.value) }, into);
      else into.value = '';
    });
  });
}
