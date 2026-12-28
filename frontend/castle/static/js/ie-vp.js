// Imperial Elegy, phase IE-8: the VP breakdown (the "VP" tab of the boards, as TM's "Power Boards
// & VP"). Each power's VP worked out by the server (GET /ie/vp, backend castle/games/ie/victory.py)
// from the map and its National Goals, line by line, against its VP track marker; a gap is
// flagged. A player sees his own National Goals and the revealed ones; another power's secret NG is
// only counted as "hidden" (the server never sends it). The moderator can set the VP track to the
// computed VP once no National Goal is secret (POST /ie/vp/apply). Presentation only: the server
// decides everything here. Only in games with the sequence of play (ie_seq).

import { toast } from './toast.js?v=3';

const ORDER = ['germany', 'uk', 'france', 'austria', 'russia', 'ottoman'];
const NAME = { germany: 'Germany', uk: 'United Kingdom', france: 'France', austria: 'Austria-Hungary',
  russia: 'Russia', ottoman: 'Ottoman Empire' };
// how an alliance's victory is judged (2.2.2; victory.gw_alliance_winner); b: 4 − the GW turn
const GW_BY = {
  team: () => 'no neutral: the alliance wins as a team',
  alliance: (b) => `${b} VP each: its best member beats the best neutral`,
  neutral: (b) => `${b} VP each for the alliance: a neutral has more`,
  tie: (b) => `${b} VP each for the alliance: level with a neutral, they win together`,
};
const SIDE = { ta: 'Triple Alliance', te: 'Triple Entente' };
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
const sgn = (n) => `${n > 0 ? '+' : ''}${n}`;

// The tab is there only in games with the sequence of play.
export function ieVpOn(game) {
  return !!(game && game.game_type_code === 'ie' && (game.game_variables || {}).ie_seq);
}

const val = (v) => v == null ? '' : typeof v === 'object' ? Object.entries(v).map(([k, x]) => `${k} ${x ?? '—'}`).join(', ') : String(v);

function ngLine(x) {
  const d = x.detail || {};
  const why = [d.need, d.place ? `place ${d.place}` : '', d.note].filter(Boolean).join(' · ');
  return `<div class="pip-vp-line" title="${esc(why)}"><span>${d.met ? '✔' : '✗'} <span class="tm-cref" data-iecard="${esc(x.nid)}">${esc(x.nid)}</span> ${esc(x.name)}
    <span class="text-muted text-xs">(${x.kind === 'ranked' ? 'ranked' : `${x.max} VP`}: ${esc(val(d.value))})</span></span><span>${x.vp}</span></div>`;
}

function card(p, r) {
  const gap = r.diff != null && r.diff !== 0;
  let h = `<div class="pip-vp-card ie-vp-card" data-p="${p}">
    <div class="pip-vp-head"><strong>${esc(NAME[p])}</strong><span class="pip-vp-total" title="Worked out by CASTLE">${r.total} VP${r.complete ? '' : ' + ?'}</span></div>
    <div class="pip-vp-lines">`;
  h += r.ng.map(ngLine).join('');
  if (r.hidden_ng) h += `<div class="pip-vp-line text-muted"><span>🔒 ${r.hidden_ng} secret National Goal${r.hidden_ng > 1 ? 's' : ''}</span><span>?</span></div>`;
  if (!r.ng.length && !r.hidden_ng) h += '<div class="pip-vp-line text-muted"><span>No National Goal in hand</span><span>0</span></div>';
  h += r.other.map(o => `<div class="pip-vp-line"><span>${esc(o.what)}</span><span>${sgn(o.vp)}</span></div>`).join('');
  h += `</div><div class="pip-vp-line ie-vp-track ${gap ? 'ie-vp-gap' : ''}"><span>VP track on the map</span><span>${r.track ?? '—'}${gap ? ` <strong title="Computed minus track">(${sgn(r.diff)} ⚠)</strong>` : ''}</span></div></div>`;
  return h;
}

/**
 * Draw the VP breakdown in host.  ctx: { api, reload() }.
 */
export async function renderIeVp(host, game, ctx) {
  if (!host) return;
  let v = null;
  try { v = await ctx.api.ieVpView(game.id); } catch (e) { host.innerHTML = `<p class="error-msg">${esc(e.message)}</p>`; return; }
  if (!v || !v.on) {
    host.innerHTML = `<p class="text-sm text-muted">${v && v.seq ? 'The map is off: the VP are worked out from it.' : 'The VP breakdown comes with the sequence of play.'}</p>`;
    return;
  }
  const gaps = ORDER.filter(p => v.powers[p].diff != null && v.powers[p].diff !== 0);
  let h = `<div class="ie-vp-sum">${ORDER.map(p => `<span class="tm-vp-chip">${esc(NAME[p])} <strong>${v.powers[p].total}${v.powers[p].complete ? '' : '+?'}</strong>
    <span class="text-muted text-xs">track ${v.powers[p].track ?? '—'}</span></span>`).join(' ')}</div>
    <p class="text-xs text-muted" style="margin:.4rem 0">${v.great_war ? 'The Great War has begun: the National Goals scored at its outbreak (25.5).'
      : `If the game ended now, at ${esc(v.moment_label)}.`} Rule group "vp": <strong>${esc(v.mode)}</strong>
      ${v.auto || v.mode === 'enforce' ? '(the server moves the VP track when the rules score)' : v.mode === 'warn' ? '(the server notes the computed VP in the journal when the rules score)' : '(off)'}.
      <span class="auto-badge auto-full" title="Worked out by CASTLE from the map">⚙ auto</span></p>`;
  if (gaps.length) h += `<p class="text-sm ie-vp-gaps">⚠ The VP track differs from the computed VP for ${gaps.map(p => esc(NAME[p])).join(', ')}.</p>`;
  if (v.leaders && v.leaders.length) h += `<p class="text-sm">Ahead now: <strong>${v.leaders.map(p => esc(NAME[p])).join(', ')}</strong>${v.leaders.length > 1 ? ' (tied: everyone tied wins, 2.3)' : ''}.</p>`;
  const auto = ORDER.filter(p => v.auto_victory[p].won);
  h += `<p class="text-xs text-muted">Automatic victory (2.2.4): ${ORDER.filter(p => v.auto_victory[p].need != null)
    .map(p => `${esc(NAME[p])} ${v.auto_victory[p].keys}/${v.auto_victory[p].need}`).join(' · ')}${auto.length ? ` — <strong>reached by ${auto.map(p => esc(NAME[p])).join(', ')}</strong>` : ''}</p>`;
  if (v.gw) {
    const t5 = v.gw.turn5;
    h += `<p class="text-xs text-muted">If the Great War ends after GW turn 5 (2.2.3): ${t5.winners.map(p => esc(NAME[p])).join(', ') || '—'} (${t5.by === 'stability' ? 'no neutral: highest stability' : 'most VP among the neutrals'}).</p>
      ${Object.entries(v.gw.if_won).map(([a, r]) => `<p class="text-xs text-muted">If the ${SIDE[a]} wins now (2.2.2): ${r.winners.map(p => esc(NAME[p])).join(', ') || '—'}${GW_BY[r.by] ? ` (${GW_BY[r.by](r.bonus > 0 ? `+${r.bonus}` : `${r.bonus}`.replace('-', '−'))})` : ''}.</p>`).join('')}`;
  }
  h += `<div class="pip-vp-grid">${ORDER.map(p => card(p, v.powers[p])).join('')}</div>`;
  if (v.can_apply) h += `<div class="tm-row" style="margin-top:.5rem"><button type="button" class="btn-secondary btn-sm" data-ie-vp-apply>Set the VP track to the computed VP</button>
    <span class="text-xs text-muted">Moderator; once no National Goal is secret (the track is public). Undo reverts it.</span></div>`;
  host.innerHTML = h;
  host.querySelector('[data-ie-vp-apply]')?.addEventListener('click', async (ev) => {
    const btn = ev.currentTarget;      // null after an await
    btn.disabled = true;
    try {
      const out = await ctx.api.ieVpApply(game.id);
      toast((out.moved || []).length ? `VP track: ${out.moved.join('; ')}` : 'The VP track already shows the computed VP', 'info');
      ctx.reload();
    } catch (e) { toast(e.message, 'error'); btn.disabled = false; }
  });
}
