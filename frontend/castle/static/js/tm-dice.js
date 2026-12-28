// TM dice tray (the owner, 22 Dec 2026: "the dice are lost in the journal, with no weight at
// all; at least the last roll should be seen, physically"). The masthead shows the dice of the
// latest roll as dice, with what they were rolled for; a roll new since this browser last saw
// one tumbles in, and a larger tray shows it for a few seconds. A click lists the last rolls.
// The server gives only the dice (GET /games/{id}/tm/last-roll), which the journal shows anyway.
// IE has the same tray (22 Dec 2026): GET /games/{id}/last-roll, the rules' dice ("IE ...") and
// the free dice roller's (any number of sides: a die over 6 shows its number).

import { IE_JOURNAL, iePlaceName } from './ie-journal.js?v=20';       // the same version as castle-app.js

const PIPS = { 1: [5], 2: [1, 9], 3: [1, 5, 9], 4: [1, 3, 7, 9], 5: [1, 3, 5, 7, 9], 6: [1, 3, 4, 6, 7, 9] };
const STYLE = `
.tm-dice { order: 3; display: inline-flex; align-items: center; gap: .35rem; margin-left: .5rem; cursor: pointer;
  background: rgba(255,255,255,.06); border: 1px solid rgba(255,255,255,.18); border-radius: 8px; padding: .15rem .45rem;
  color: var(--on-night, #f3ead7); font-size: .7rem; max-width: 26rem; }
.tm-dice[hidden] { display: none; }
.tm-dice:hover { background: rgba(255,255,255,.12); }
.tm-dice-lbl { opacity: .8; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 9rem; }
.tm-dice > .tm-dice-lbl { flex: 0 1 auto; min-width: 4.6rem; }
.tm-dice > .tm-dice-grp { flex: none; }
.tm-dice > .tm-dice-grp + .tm-dice-grp { border-left: 1px solid rgba(255,255,255,.28); padding-left: .35rem; }
.tm-dice > .tm-dice-grp .tm-die { --s: 16px; }
.tm-dice-grp { display: inline-flex; align-items: center; gap: .18rem; }
.tm-die { --s: 18px; width: var(--s); height: var(--s); display: inline-grid; grid-template: repeat(3, 1fr) / repeat(3, 1fr);
  padding: calc(var(--s) * .12); box-sizing: border-box; background: linear-gradient(145deg, #fffdf6, #e9dfc8);
  border-radius: calc(var(--s) * .2); box-shadow: inset 0 -2px 0 rgba(0,0,0,.18), 0 1px 2px rgba(0,0,0,.45); }
.tm-die i { width: 70%; height: 70%; margin: auto; border-radius: 50%; background: transparent; }
.tm-die i.on { background: #3a2412; box-shadow: inset 0 1px 1px rgba(0,0,0,.5); }
.tm-die.six i.on, .tm-die.five i.on { background: #8b1a1a; }
.tm-die.num { display: inline-flex; align-items: center; justify-content: center; padding: 0; font: 700 calc(var(--s) * .55)/1 system-ui, sans-serif; color: #3a2412; }
.tm-die.rolling { animation: tm-die-tumble .9s cubic-bezier(.2,.7,.3,1) both; animation-delay: var(--d, 0s); }
@keyframes tm-die-tumble {
  0% { transform: translateY(-14px) rotate(-200deg) scale(.6); opacity: 0; }
  60% { transform: translateY(2px) rotate(12deg) scale(1.08); opacity: 1; }
  80% { transform: translateY(-1px) rotate(-5deg); }
  100% { transform: none; }
}
.tm-dice-more { opacity: .75; }
.tm-dice-big { position: fixed; left: 50%; bottom: 1.4rem; transform: translateX(-50%); z-index: 900;
  background: #2b1d12; color: #f3ead7; border: 1px solid #a8823d; border-radius: 12px; padding: .7rem 1rem .8rem;
  box-shadow: 0 10px 30px rgba(0,0,0,.45); max-width: min(46rem, 94vw); font-size: .8rem; transition: opacity .5s; }
.tm-dice-big .tm-die { --s: 34px; }
.tm-dice-big .tm-dice-row { display: flex; align-items: center; gap: .5rem; margin: .3rem 0; flex-wrap: wrap; }
.tm-dice-big .tm-dice-lbl { max-width: none; min-width: 11rem; opacity: .9; }
.tm-dice-big.fade { opacity: 0; }
.tm-dice-pop { position: absolute; z-index: 950; background: #fffaf0; color: #2b1d12; border: 1px solid #c9b48a; border-radius: 8px;
  padding: .5rem .7rem; box-shadow: 0 8px 24px rgba(0,0,0,.3); font-size: .75rem; max-width: 30rem; }
.tm-dice-pop .tm-dice-roll { border-top: 1px solid #e6d9bd; padding: .35rem 0; }
.tm-dice-pop .tm-dice-roll:first-of-type { border-top: 0; }
.tm-dice-pop .tm-dice-row { display: flex; align-items: center; gap: .4rem; margin: .15rem 0; flex-wrap: wrap; }
.tm-dice-pop .tm-dice-lbl { max-width: none; min-width: 10rem; opacity: 1; }
`;

function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}
// "TM 14 field battle: attacker" -> "Field battle: attacker"; "TM-014 ..." stays as it is;
// "IE 18.4 land battle ..." -> "Land battle ..."
// The names the server keeps as ids in a roll's reason ("Intervention in florence: france", "Militia: disband:portugal")
const NAMED = /\b(?:disband:)?(muslim|portugal|spain|france|castile|aragon|catalonia|granada|navarre|naples|florence|venice|genoa|milan|papacy|burgundy|brittany|england)\b/g;
export function rollLabel(why) {
  let s = String(why || '').replace(/^(TM|IE)\s+/, '').replace(/^\d+(\.\d+)*:?\s+/, '');
  // IE names a battle's places and a power by their ids: "land battle berlin → saxony: attacker"
  if (/^IE\s/.test(why || '')) s = s.replace(/^(land battle )([a-z_]+)( → )([a-z_]+)/, (m, a, x, b, y) => a + iePlaceName(x) + b + iePlaceName(y))
    .replace(/^((?:naval battle|mines) in |avoid battle from )([a-z_]+)/, (m, a, x) => a + iePlaceName(x))
    .replace(/^(Alliance Resolution: |interception from )([a-z]+)/, (m, a, p) => a + (IE_JOURNAL.label[p] || p));
  if (/^TM\s/.test(why || '')) s = s.replace(/\bnao_[a-z]\d+\b/g, 'Nao')
    .replace(/\b[a-z0-9]+(?:_[a-z0-9]+)+\b/g, m => m.split('_').map(x => x === 'of' ? x : x[0].toUpperCase() + x.slice(1)).join(' '))
    .replace(/^((?:naval )?interception into |(?:naval )?avoid battle (?:in|from) |plague: )([a-z])/, (m, a, x) => a + x.toUpperCase())       // a place of one word
    .replace(/ \((\d+) of (\d+)\)$/, ' ($1/$2)');
  s = s.replace(NAMED, (m, n) => n[0].toUpperCase() + n.slice(1));
  return s ? s[0].toUpperCase() + s.slice(1) : 'Roll';
}
export function dieHtml(v, cls = '', delay = 0, sides = 6) {
  if (sides > 6 || !PIPS[v]) {          // a d8 or d20 of the free roller: its number on the die
    return `<span class="tm-die num${cls ? ' ' + cls : ''}" style="--d:${delay}s" title="${v} (d${sides})" aria-label="${v}">${esc(v)}</span>`;
  }
  const on = new Set(PIPS[v] || []);
  const name = v === 6 ? ' six' : v === 5 ? ' five' : '';
  return `<span class="tm-die${name}${cls ? ' ' + cls : ''}" style="--d:${delay}s" title="${v}" aria-label="${v}">${
    [1, 2, 3, 4, 5, 6, 7, 8, 9].map(k => `<i class="${on.has(k) ? 'on' : ''}"></i>`).join('')}</span>`;
}
function groupsHtml(groups, { rolling = false, max = 99 } = {}) {
  let n = 0;
  return groups.map(g => {
    const dice = g.dice.slice(0, Math.max(0, max - n));
    const html = dice.map((v, i) => dieHtml(v, rolling ? 'rolling' : '', (n + i) * 0.07, g.sides || 6)).join('');
    const more = g.dice.length - dice.length;
    n += dice.length;
    return `<div class="tm-dice-row"><span class="tm-dice-lbl">${esc(rollLabel(g.why))}</span><span class="tm-dice-grp">${html}${more > 0 ? `<span class="tm-dice-more">+${more}</span>` : ''}</span></div>`;
  }).join('');
}
const when = (iso) => { try { return new Date(iso + (/[zZ]|[+-]\d\d:?\d\d$/.test(iso) ? '' : 'Z')).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }); } catch (_) { return ''; } };

let _state = { game: null, key: null, rolls: [], busy: false };
const seenKey = (gid) => `tm-dice-seen:${gid}`;
function seen(gid) { try { return +localStorage.getItem(seenKey(gid)) || 0; } catch (_) { return 0; } }
function setSeen(gid, seq) { try { localStorage.setItem(seenKey(gid), String(seq)); } catch (_) { /* private mode */ } }

function ensureStyle() {
  if (document.getElementById('tm-dice-style')) return;
  const st = document.createElement('style');
  st.id = 'tm-dice-style';
  st.textContent = STYLE;
  document.head.appendChild(st);
}
function closePop() { document.querySelector('.tm-dice-pop')?.remove(); }
function openPop(anchor) {
  closePop();
  const pop = document.createElement('div');
  pop.className = 'tm-dice-pop';
  pop.innerHTML = `<div style="font-weight:600;margin-bottom:.2rem">🎲 The last rolls</div>${_state.rolls.map(r =>
    `<div class="tm-dice-roll"><div class="text-muted" style="opacity:.75">${esc(when(r.at))}${r.by ? ` · ${esc(r.by)}` : ''}${r.log_from ? ` · journal #${r.log_from}${r.log_to && r.log_to !== r.log_from ? `–${r.log_to}` : ''}` : ''}</div>${groupsHtml(r.groups)}</div>`).join('') || '<div>No roll yet.</div>'}`;
  document.body.appendChild(pop);
  const b = anchor.getBoundingClientRect();
  pop.style.top = `${window.scrollY + b.bottom + 6}px`;
  pop.style.left = `${Math.max(8, Math.min(window.scrollX + b.right - pop.offsetWidth, window.innerWidth - pop.offsetWidth - 8))}px`;
  // at once, not after a timer: a busy page runs a click before a timer (input first), and that
  // click left the list open for good. The click that opened it stops at the tray (below).
  document.addEventListener('click', function off(e) {
    if (!pop.contains(e.target)) { closePop(); document.removeEventListener('click', off); }
  });
}
function showBig(roll) {
  document.querySelector('.tm-dice-big')?.remove();
  const big = document.createElement('div');
  big.className = 'tm-dice-big';
  big.setAttribute('role', 'status');
  big.innerHTML = `<div style="opacity:.8">🎲 ${roll.by ? `${esc(roll.by)} rolled` : 'Rolled'}${roll.log_from ? ` · journal #${roll.log_from}` : ''}</div>${groupsHtml(roll.groups, { rolling: true, max: 30 })}`;
  big.addEventListener('click', () => big.remove());
  document.body.appendChild(big);
  setTimeout(() => big.classList.add('fade'), 5200);
  setTimeout(() => big.remove(), 5800);
}
function draw(fresh) {
  const head = document.querySelector('#screen-game .game-head');
  if (!head) return;
  let tray = document.getElementById('tm-dice');
  if (!tray) {
    tray = document.createElement('button');
    tray.type = 'button';
    tray.id = 'tm-dice';
    tray.className = 'tm-dice';
    tray.title = 'The last roll (click: the last rolls)';
    tray.addEventListener('click', (e) => { e.stopPropagation(); openPop(tray); });
    const pills = document.getElementById('tm-pills');
    head.insertBefore(tray, pills ? pills.nextSibling : document.getElementById('live-dot'));
  }
  const r = _state.rolls[0];
  tray.hidden = !r;
  if (!r) return;
  const g = r.groups;
  // what the roll was for once, then its dice: two labels side by side left two letters of each
  const names = g.map(x => rollLabel(x.why)), common = names[0].split(':')[0];
  const lbl = names.length > 1 && names.every(n => n.split(':')[0] === common) ? common : names[0];
  let room = 9;
  const shown = [];
  for (const x of g) { if (room < 1) break; const n = Math.min(x.dice.length, room, 6); shown.push([x, n]); room -= n; }
  tray.innerHTML = `<span aria-hidden="true">🎲</span><span class="tm-dice-lbl" title="${esc(names.join(' · '))}">${esc(lbl)}</span>${shown.map(([x, n]) =>
    `<span class="tm-dice-grp" title="${esc(rollLabel(x.why))}">${x.dice.slice(0, n).map((v, i) => dieHtml(v, fresh ? 'rolling' : '', i * 0.07, x.sides || 6)).join('')}${x.dice.length > n ? `<span class="tm-dice-more">+${x.dice.length - n}</span>` : ''}</span>`).join('')}${g.length > shown.length ? `<span class="tm-dice-more">+${g.length - shown.length} more</span>` : ''}`;
}

// Called with each render of a TM or IE game: fetches the last rolls when the game changed
// (force: now, after a roll of the free dice roller, which does not render the game again).
export function renderTmDice(game, api, { force = false } = {}) {
  const code = game && game.game_type_code;
  // TM's rolls are read by an observer too, as the journal is; IE's tray is its players' (403)
  const fetchRolls = !api ? null : code === 'tm' ? api.tmLastRoll : code === 'ie' && !api.readOnly ? api.lastRoll : null;
  if (!fetchRolls) {
    document.getElementById('tm-dice')?.remove();
    return;
  }
  ensureStyle();
  const key = `${game.id}:${game.sync_token || game.state_version || ''}:${game.updated_at || ''}`;
  if (_state.game !== game.id) _state = { game: game.id, key: null, rolls: [], busy: false };
  else draw(false);
  if (force && _state.busy) { setTimeout(() => renderTmDice(game, api, { force }), 400); return; }
  if (force) _state.key = null;
  if (_state.key === key || _state.busy) return;
  _state.key = key;
  _state.busy = true;
  fetchRolls.call(api, game.id).then(d => {
    _state.busy = false;
    if (_state.game !== game.id) return;
    const rolls = (d && d.rolls) || [];
    const before = seen(game.id), top = rolls[0];
    _state.rolls = rolls;
    const fresh = !!(top && before && top.seq > before);
    draw(fresh);
    if (fresh) showBig(top);
    if (top && top.seq !== before) setSeen(game.id, top.seq);
  }).catch(() => { _state.busy = false; });
}
