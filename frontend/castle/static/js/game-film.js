// The replay of a finished game (26 Dec 2026): from the set-up to the end, one recorded play at a time, on
// the game's own map and boards, with what was done, the card, the dice, the VP and every hand face up.
// The states come from the server once (GET /games/{id}/replay, backend castle/film.py): the first one
// and, for each play, the operations that turn the state before it into the one after. Here they are
// carried out forwards and backwards; the map is drawn by the game's own module (tm-map.js, ie-map.js),
// with a copy of the game as it was then and a read-only context that never asks the server.
import { dieHtml, rollLabel } from './tm-dice.js?v=16';

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
const SPEEDS = [['Slow', 5000], ['Normal', 2600], ['Fast', 1200], ['Very fast', 500]];
const SPEED_KEY = 'castle-film-speed';
const RESOURCES = new Set(['naval', 'caravan', 'treasure', 'treasures']);
// where a card a player keeps is not in his hand
const NOT_IN_HAND = new Set(['in_deck', 'discarded', 'hc_discarded', 'removed', 'in_play', 'on_colony', 'on_board', 'on_board_pt']);
const calm = () => matchMedia('(prefers-reduced-motion: reduce)').matches;

let F = null;                    // the replay that is open

/* o: { game, api, tabs (id of the boards' box), render(game, ctx), ctx, live(), line(e) → html, fold(lines),
 *      scheme (tm-journal.js TM_SCHEME, ie-journal.js IE_JOURNAL), order, spot(ids), places() → ids, marks (gv key),
 *      vp(game) → {power: vp} | null (then the map says it: ctx.onVp), cardPic(nid) → url, resPic(card) → url,
 *      cardAttr (data-tmcard, data-iecard), won: who won and how (html) } */
export function filmBar(o) {
  let bar = document.getElementById('film-bar');
  const on = !!o && o.game.status === 'completed';
  if (!on) { bar?.remove(); return; }
  if (!bar) {
    bar = document.createElement('div');
    bar.id = 'film-bar'; bar.className = 'film-offer';
    const at = document.getElementById('end-pending-bar');
    at.parentNode.insertBefore(bar, at.nextSibling);
    style();
  }
  bar.innerHTML = `${o.won || ''} ` + '<span>This game is over.</span> <button type="button" class="btn-primary btn-sm">▶ Watch the replay</button> <span class="film-offer-n text-xs">Play by play, with every hand face up</span><span class="error-msg" role="alert"></span>';
  bar.querySelector('button').addEventListener('click', (e) => open(o, e.currentTarget, bar.querySelector('.error-msg')));
}
export const filmOpen = () => !!F;

async function open(o, btn, err) {
  if (F) return;
  btn.disabled = true; err.textContent = '';
  const was = btn.textContent; btn.textContent = 'Preparing the replay…';
  let film;
  try { film = await o.api.gameReplay(o.game.id); }
  catch (e) { err.textContent = e.message; return; }
  finally { btn.disabled = false; btn.textContent = was; }
  if (F || !btn.isConnected || !film.steps.length) return;
  F = { o, film, st: film.start, at: 0, undo: [], play: 0, speed: speed(), chapters: [], gained: new Set(), back: btn, vp: null, vpWas: null };
  chapters();
  build();
  document.addEventListener('keydown', onKey, true);
  window.addEventListener('popstate', gone);
  history.pushState({ ...(history.state || {}), film: true }, '', location.href);      // the phone's Back closes the replay
  go(0);
  F.box.querySelector('[data-f="play"]').focus({ preventScroll: true });
}
const speed = () => { try { const n = +localStorage.getItem(SPEED_KEY); return n >= 0 && n < SPEEDS.length && localStorage.getItem(SPEED_KEY) !== null ? n : 1; } catch (_) { return 1; } };

export function closeFilm() {
  if (!F) return;
  shut();
  if (history.state?.film) history.back();       // (the page draws the game again as it is: its own popstate)
}
function gone() { if (F) shut(); }
function shut() {
  const f = F; F = null;
  clearTimeout(f.timer);
  document.removeEventListener('keydown', onKey, true);
  window.removeEventListener('popstate', gone);
  f.o.spot([]);
  f.hole.replaceWith(f.tabs);
  f.inert.forEach(x => { x.inert = false; });
  document.body.classList.remove('film-on');
  f.sizes?.disconnect();
  f.box.remove();
  f.o.live();
  if (f.back.isConnected) f.back.focus({ preventScroll: true });
}

// ── the states ──────────────────────────────────────────────────────────────
function apply(st, op) {         // carries it out in place; answers what takes it back
  const path = op.path, last = path[path.length - 1];
  let at = st;
  for (let i = 0; i < path.length - 1; i++) at = at[path[i]];
  if (op.op === 'splice') {
    const gone = at[last].splice(op.at, op.del, ...op.ins);
    return { op: 'splice', path, at: op.at, del: op.ins.length, ins: gone };
  }
  const back = Object.prototype.hasOwnProperty.call(at, last) ? { op: 'set', path, value: at[last] } : { op: 'del', path };
  if (op.op === 'set') at[last] = op.value; else delete at[last];
  return back;
}
function seek(n) {
  while (F.at < n) { F.undo[F.at] = F.film.steps[F.at].ops.map(op => apply(F.st, op)).reverse(); F.at += 1; }
  while (F.at > n) { F.at -= 1; F.undo[F.at].forEach(op => apply(F.st, op)); F.undo[F.at] = null; }
}
const bySpace = () => {          // what lies where, to tell where a play changed something
  const out = new Map(), put = (k, v) => { if (k) out.set(k, [...(out.get(k) || []), JSON.stringify(v)]); };
  (F.st.gv[F.o.marks] || []).forEach(m => put(m.space, m));
  Object.entries(F.st.gv.colonies || {}).forEach(([k, c]) => put(k, c));
  return new Map([...out].map(([k, v]) => [k, v.sort().join()]));
};
const held = () => new Set(Object.entries(F.st.cards).filter(([, c]) => c[1] && !NOT_IN_HAND.has(c[0])).map(([i, c]) => `${i}:${c[1]}`));

// n: how many plays have been made; 0 is the set-up
function go(n) {
  const N = F.film.steps.length;
  n = Math.max(0, Math.min(N, n));
  const moved = n !== F.at || !F.drawn;
  if (!moved) return;
  const next = n === F.at + 1;
  let where = [], had = new Set();
  if (n > 0) {
    seek(n - 1);
    const a = bySpace(); had = held();
    seek(n);
    const b = bySpace(), ok = new Set(F.o.places());
    where = [...new Set([...a.keys(), ...b.keys()])].filter(k => ok.has(k) && a.get(k) !== b.get(k));
  } else seek(0);
  F.gained = n > 0 ? new Set([...held()].filter(k => !had.has(k)).map(k => k.split(':')[0])) : new Set();
  F.where = where.length > 24 || F.film.steps[n - 1]?.leap ? [] : where;      // a whole turn's upkeep says nothing on the map
  F.vpWas = next ? F.vp : null;
  F.drawn = true;
  paint();
  board();
}
function gameThen() {
  const { o, st } = F, by = st.players;
  return { ...o.game, status: 'completed', current_turn: st.turn, game_variables: structuredClone(st.gv),
    players: (o.game.players || []).map(p => ({ ...p, ...(by[p.id] || {}) })) };
}
// The map, one drawing at a time: while one is under way only the last play asked for waits
async function board() {
  const f = F;
  if (f.drawing) { f.again = true; return; }
  f.drawing = true;
  do {
    f.again = false;
    const g = gameThen();
    try { await f.o.render(g, f.ctx); } catch (e) { console.warn('replay:', e); }
    if (F !== f) return;
    if (f.o.vp) { f.vp = f.o.vp(g); vps(); }
    f.o.spot(f.where);
  } while (f.again);
  f.drawing = false;
  if (f.play) tick();
}

// ── the context the map is drawn with: it changes nothing and asks nothing ──
function faces() {               // every resource face up (as GET /tm/colonies/faces for its owner)
  const { film, st, o } = F, face = (i) => {
    const [cid, deck] = film.cards[i] || [], c = film.catalog[cid] || {};
    return { deck_type: deck, hidden: false, name: c.name, natural_id: c.nid };
  };
  const out = { settlements: {}, warehouses: {}, naos: {} };
  Object.entries(st.gv.colonies || {}).forEach(([k, c]) => { if (c && c.resource_id != null && film.cards[c.resource_id]) out.settlements[k] = face(c.resource_id); });
  const who = Object.fromEntries((o.game.players || []).map(p => [p.id, p.faction]));
  Object.entries(st.cards).forEach(([i, [state, by]]) => {
    if (state === 'in_hand' && who[by] && RESOURCES.has(film.cards[i]?.[1])) (out.warehouses[who[by]] = out.warehouses[who[by]] || []).push(face(i));
  });
  Object.entries(st.gv.tm_nao_loot || {}).forEach(([nao, box]) => {
    const rows = box ? Object.entries(st.cards).filter(([, c]) => c[0] === 'stored_loot' && c[2] === +box).map(([i]) => face(i)) : [];
    if (rows.length) out.naos[nao] = rows;
  });
  return out;
}
function context(ctx) {
  const never = () => new Promise(() => {});
  const known = {
    tmColonyFaces: () => Promise.resolve(faces()),
    getActiveEvents: () => Promise.resolve(Object.entries(F ? F.st.cards : {}).filter(([, c]) => c[0] === 'in_play')
      .map(([i]) => ({ card: { card_natural_id: F.film.catalog[F.film.cards[i][0]]?.nid } }))),
  };
  return { ...ctx, api: new Proxy(known, { get: (t, k) => t[k] || never }), faction: () => null, readOnly: () => true, canEnable: () => false,
    openHands: true, log: () => {}, reload: () => {}, spring: () => null, onVp: (v) => { if (F) { F.vp = v; vps(); } } };
}

// ── the chapters: the journal's phases and impulses ─────────────────────────
function chapters() {
  const { film, o } = F, sc = o.scheme;
  const lines = [...film.start_log, ...film.steps.flatMap(s => s.log)];
  const of = new Map();
  sc.group(lines).forEach(g => g.lines.forEach(e => of.set(e.sequence_number, g)));
  let cur = null;
  film.steps.forEach((s, i) => {
    const g = s.leap ? { kind: 'leap', turn: s.log[0]?.turn_number || s.turn } : s.log.map(e => of.get(e.sequence_number)).filter(Boolean).pop();
    s.g = g || cur?.g || null;
    if (!cur || (g && g !== cur.g)) { cur = { g: s.g, from: i + 1, n: 0 }; F.chapters.push(cur); }
    cur.n += 1; s.ch = F.chapters.length - 1;
    cur.turn = cur.g?.turn || s.turn;
  });
}
const chName = (c) => { const g = c.g, sc = F.o.scheme; return !g ? '' : g.kind === 'leap' ? 'All of it, in one go' : g.kind === 'impulse' ? `Impulse ${g.n}, ${sc.label[g.faction] || g.faction}` : sc.phaseLabel(g.phase); };
const chColor = (c) => (c.g?.kind === 'impulse' && F.o.scheme.color[c.g.faction]) || '#8d7f68';
const chapterAt = () => (F.at ? F.film.steps[F.at - 1].ch : -1);
function jump(d) {               // to the first play of the impulse or phase before, or after
  const i = chapterAt();
  if (d > 0) go(i + 1 < F.chapters.length ? F.chapters[i + 1].from : F.film.steps.length);
  else go(i < 0 ? 0 : F.at > F.chapters[i].from ? F.chapters[i].from : i ? F.chapters[i - 1].from : 0);
}

// ── play ────────────────────────────────────────────────────────────────────
function tick() {
  clearTimeout(F.timer);
  if (!F.play) return;
  if (F.at >= F.film.steps.length) { playing(false); return; }
  F.timer = setTimeout(() => { if (F?.play) go(F.at + 1); }, SPEEDS[F.speed][1]);
}
function playing(on) {
  if (on && F.at >= F.film.steps.length) go(0);
  F.play = on;
  clearTimeout(F.timer);
  const b = F.box.querySelector('[data-f="play"]');
  b.innerHTML = on ? '❚❚ <span>Pause</span>' : '▶ <span>Play</span>';
  F.box.querySelector('.film-what').setAttribute('aria-live', on ? 'off' : 'polite');
  if (on && !F.drawing) { if (F.at < F.film.steps.length) go(F.at + 1); else tick(); }
}
function step(d) { playing(false); go(F.at + d); }
function faster(d) {
  F.speed = Math.max(0, Math.min(SPEEDS.length - 1, d));
  F.box.querySelector('.film-speed').value = String(F.speed);
  try { localStorage.setItem(SPEED_KEY, String(F.speed)); } catch (_) { /* private mode */ }
  if (F.play && !F.drawing) tick();
}
function onKey(e) {
  if (!F || e.ctrlKey || e.metaKey || e.altKey) return;
  const t = e.target, pick = t.tagName === 'SELECT', button = t.tagName === 'BUTTON' && t.dataset.f !== 'play';
  const big = F.box.querySelector('.film-big');
  const act = e.key === 'Escape' ? () => (big ? big.remove() : closeFilm())
    : pick ? null
    : e.key === 'ArrowRight' ? () => (e.shiftKey ? (playing(false), jump(1)) : step(1))
    : e.key === 'ArrowLeft' ? () => (e.shiftKey ? (playing(false), jump(-1)) : step(-1))
    : e.key === 'PageDown' ? () => { playing(false); jump(1); } : e.key === 'PageUp' ? () => { playing(false); jump(-1); }
    : e.key === 'Home' ? () => { playing(false); go(0); } : e.key === 'End' ? () => { playing(false); go(F.film.steps.length); }
    : e.key === ' ' && !button ? () => playing(!F.play)
    : e.key === '+' ? () => faster(F.speed + 1) : e.key === '-' ? () => faster(F.speed - 1) : null;
  if (!act) { if (!pick) e.stopPropagation(); return; }
  e.preventDefault(); e.stopPropagation();
  act();
}

// ── the page ────────────────────────────────────────────────────────────────
function build() {
  const { o, film } = F, N = film.steps.length;
  style();
  F.ctx = context(o.ctx);
  const box = F.box = document.createElement('div');
  box.id = 'film'; box.className = `film gtype-${o.game.game_type_code}`;
  box.setAttribute('role', 'dialog'); box.setAttribute('aria-modal', 'true'); box.setAttribute('aria-label', 'Replay of the game');
  const turns = [];
  F.chapters.forEach((c, i) => { if (!turns.length || turns[turns.length - 1].turn !== c.turn) turns.push({ turn: c.turn, from: c.from, n: 0, ch: [] }); const t = turns[turns.length - 1]; t.n += c.n; t.ch.push(i); });
  const told = film.leaps || film.patched ? '<div class="film-note" role="note">CASTLE did not keep every play of this game: the parts it has no record of are told in one go, up to the next state it kept.</div>' : '';
  box.innerHTML = `<header class="film-head"><strong>Replay</strong><span class="film-name" translate="no">${esc(o.game.name)}</span><span class="film-where"></span>
      <button type="button" class="film-x" data-f="close" title="Close the replay (Esc)">✕ <span>Close</span></button></header>${told}
    <div class="film-map"></div>
    <aside class="film-side" tabindex="0" aria-label="What was done, the VP and the hands">
      <section class="film-what" aria-live="polite"></section>
      <section class="film-hands" aria-label="All the hands"></section></aside>
    <footer class="film-foot">
      <div class="film-tl"><div class="film-turns">${turns.map(t => `<button type="button" data-to="${t.from}" style="flex:${t.n} 1 0" title="Go to Turn ${t.turn}">${N / t.n > 14 ? t.turn : `Turn ${t.turn}`}</button>`).join('')}</div>
        <div class="film-chs" aria-hidden="true">${F.chapters.map((c, i) => `<i data-c="${i}" style="flex:${c.n} 1 0;background:${chColor(c)}"></i>`).join('')}</div>
        <input type="range" class="film-range" min="0" max="${N}" step="1" value="0" aria-label="The play shown"></div>
      <div class="film-ctl">
        <button type="button" data-f="prev" title="The impulse or phase before (Shift + ←)" aria-label="The impulse or phase before">«</button>
        <button type="button" data-f="back" title="One play back (←)" aria-label="One play back">‹</button>
        <button type="button" data-f="play" class="film-play" title="Play or pause (space)">▶ <span>Play</span></button>
        <button type="button" data-f="fwd" title="One play forward (→)" aria-label="One play forward">›</button>
        <button type="button" data-f="next" title="The next impulse or phase (Shift + →)" aria-label="The next impulse or phase">»</button>
        <span class="film-n"></span>
        <label class="film-lab"><span>Speed</span> <select class="film-speed">${SPEEDS.map(([l], i) => `<option value="${i}" ${i === F.speed ? 'selected' : ''}>${l}</option>`).join('')}</select></label>
        <label class="film-lab film-go"><span>Go to</span> <select class="film-ch"><option value="0">Set-up</option>${turns.map(t => `<optgroup label="Turn ${t.turn}">${t.ch.map(i => `<option value="${F.chapters[i].from}">${esc(chName(F.chapters[i]))}</option>`).join('')}</optgroup>`).join('')}</select></label>
      </div></footer>`;
  document.body.appendChild(box);
  F.tabs = document.getElementById(o.tabs);
  F.hole = document.createComment('the boards are in the replay');
  F.tabs.replaceWith(F.hole);
  const map = box.querySelector('.film-map');
  map.appendChild(F.tabs);
  F.tabs.querySelector('.pip-tab[data-tab="map"]')?.click();
  F.inert = [...document.body.children].filter(x => x !== box && !x.inert && x.tagName !== 'SCRIPT');
  F.inert.forEach(x => { x.inert = true; });
  document.body.classList.add('film-on');
  const fit = () => box.style.setProperty('--film-h', `${Math.max(180, map.clientHeight - (F?.tabs.querySelector('.pip-tabbar')?.offsetHeight || 0) - 14)}px`);
  F.sizes = new ResizeObserver(fit); F.sizes.observe(map); fit();
  const does = { close: closeFilm, prev: () => { playing(false); jump(-1); }, next: () => { playing(false); jump(1); }, back: () => step(-1), fwd: () => step(1), play: () => playing(!F.play) };
  box.addEventListener('click', (e) => {
    const b = e.target.closest('[data-f], [data-to], .film-card, .film-big');
    if (!b) return;
    if (b.classList.contains('film-big')) b.remove();
    else if (b.dataset.f) does[b.dataset.f]();
    else if (b.dataset.to) { playing(false); go(+b.dataset.to); }
    else if (b.dataset.big) big(b.dataset.big, b.title);
  });
  box.querySelector('.film-range').addEventListener('input', (e) => { playing(false); go(+e.target.value); });
  box.querySelector('.film-ch').addEventListener('change', (e) => { playing(false); go(+e.target.value); });
  box.querySelector('.film-speed').addEventListener('change', (e) => faster(+e.target.value));
}
function big(src, name) {
  F.box.querySelector('.film-big')?.remove();
  const d = document.createElement('button');
  d.type = 'button'; d.className = 'film-big'; d.title = 'Close';
  d.innerHTML = `<img src="${esc(src)}" alt="${esc(name || '')}">`;
  F.box.appendChild(d); d.focus();
}

const cardOf = (i) => { const [cid, deck] = F.film.cards[i] || []; return { ...(F.film.catalog[cid] || {}), deck }; };
function paint() {
  const { box, film, at, o } = F, N = film.steps.length, s = at ? film.steps[at - 1] : null, c = s ? F.chapters[s.ch] : null;
  box.querySelector('.film-range').value = String(at);
  const range = box.querySelector('.film-range'), now = s ? `Turn ${s.leap ? c.turn : s.turn}${chName(c) ? ` · ${chName(c)}` : ''}` : 'Set-up';
  range.setAttribute('aria-valuetext', now);
  box.querySelector('.film-where').textContent = now;
  box.querySelector('.film-n').textContent = `${at} / ${N}`;
  box.querySelectorAll('.film-chs i.on').forEach(x => x.classList.remove('on'));
  if (s) box.querySelector(`.film-chs i[data-c="${s.ch}"]`)?.classList.add('on');
  box.querySelector('.film-ch').value = String(c ? c.from : 0);
  ['back', 'prev'].forEach(k => { box.querySelector(`[data-f="${k}"]`).disabled = !at; });
  ['fwd', 'next'].forEach(k => { box.querySelector(`[data-f="${k}"]`).disabled = at >= N; });
  what(s, c);
  hands();
}
function what(s, c) {
  const { o, film } = F, el = F.box.querySelector('.film-what');
  let lines = o.fold(s ? s.log : film.start_log);
  const said = lines.filter(e => e.action_type !== 'tm_impulse_gate');      // the pause for Response cards: nothing was played
  if (said.length) lines = said;
  const all = lines.length;
  // the leap of a part without its plays, the set-up, a whole phase in one command: its results only
  if (lines.length > 14) { const key = lines.filter(e => o.scheme.levelOf(e.action_type) === 1); lines = (key.length ? key : lines).slice(0, 40); }
  const nid = s && !s.leap ? (s.log.find(e => o.isPlay(e.action_type) && e.action_data.card_natural_id) || s.log.find(e => e.action_data?.card_natural_id))?.action_data.card_natural_id : null;
  const pic = nid && o.cardPic(nid);
  const dice = s?.dice || [], roll = calm() || F.speed === 3 ? '' : 'rolling';
  let k = 0;
  const diceHtml = s?.leap ? '' : dice.map(g => `<div class="film-roll"><span>${esc(rollLabel(g.why))}</span><span class="film-dice">${g.dice.map(v => dieHtml(v, roll, (k++) * 0.05, g.sides || 6)).join('')}</span></div>`).join('');
  el.style.setProperty('--pc', c ? chColor(c) : '#8d7f68');
  el.innerHTML = `<h3>${s ? esc(chName(c) || `Turn ${s.turn}`) : 'Set-up'}</h3>
    ${s?.leap ? '<p class="film-leap">CASTLE did not keep these plays one by one: here is what they came to.</p>' : ''}
    <div class="film-told">${pic ? `<button type="button" class="film-card film-played" data-big="${esc(pic)}" ${o.cardAttr}="${esc(nid)}" title="${esc(nid)}"><img src="${esc(pic)}" alt=""></button>` : ''}
      <ul>${lines.map(e => `<li>${o.line(e)}</li>`).join('') || (s ? '' : '<li>The game as it was set up</li>')}</ul></div>
    ${all > lines.length ? `<p class="text-muted text-xs">and ${all - lines.length} more in the journal</p>` : ''}${diceHtml}`;
  el.querySelectorAll('.log-card-desc, details').forEach(x => x.remove());
  F.box.querySelector('.film-side').scrollTop = 0;
}
function hands() {
  const { o, st } = F, by = {};
  Object.entries(st.cards).forEach(([i, [state, pid]]) => { if (pid && !NOT_IN_HAND.has(state)) (by[pid] = by[pid] || []).push({ ...cardOf(i), i, state }); });
  const rank = (c) => (RESOURCES.has(c.deck) ? 2 : /home/i.test(c.type || '') ? 0 : 1);
  const seats = o.order.filter(f => f !== 'moderator').map(f => (o.game.players || []).find(p => p.faction === f)).filter(Boolean);
  F.box.querySelector('.film-hands').innerHTML = `<h3>All the hands</h3>${seats.map(p => {
    const row = st.players[p.id] || {}, cs = (by[p.id] || []).sort((a, b) => rank(a) - rank(b) || String(a.nid).localeCompare(String(b.nid)));
    return `<div class="film-hand" style="--pc:${o.scheme.color[p.faction] || '#888'}"><div class="film-who"><i></i><b>${esc(o.scheme.label[p.faction] || p.faction)}</b>
        <span class="film-user" translate="no">${esc(p.user_display_name || p.user_name || '')}</span>${row.passed_current_turn ? '<span class="film-tag">passed</span>' : ''}<span class="film-vp" data-p="${p.faction}"></span></div>
      <div class="film-cards">${cs.map(card).join('') || '<span class="text-muted text-xs">No cards</span>'}</div></div>`;
  }).join('')}`;
  vps();
}
function card(c) {
  const { o } = F, res = RESOURCES.has(c.deck), pic = res ? o.resPic(c) : o.cardPic(c.nid);
  const cls = `film-card${res ? ' is-res' : ''}${F.gained.has(c.i) ? ' is-new' : ''}${c.state !== 'in_hand' ? ' is-out' : ''}`;
  const say = `${c.name || c.nid || ''}${c.state === 'in_hand' ? '' : c.state === 'stored_loot' ? ' (loot on its way)' : ' (chosen, not shown yet)'}`;
  return pic ? `<button type="button" class="${cls}" title="${esc(say)}" aria-label="${esc(say)}" ${res ? '' : `data-big="${esc(pic)}" ${o.cardAttr}="${esc(c.nid)}"`}><img src="${esc(pic)}" alt="" loading="lazy"></button>`
    : `<span class="${cls} is-text" title="${esc(say)}"${res || !c.nid ? '' : ` ${o.cardAttr}="${esc(c.nid)}"`}>${esc(c.name || c.nid || '?')}</span>`;
}
function vps() {
  const v = F.vp || {};
  F.box.querySelectorAll('.film-vp').forEach(el => {
    const n = v[el.dataset.p], was = F.vpWas?.[el.dataset.p];
    const d = n != null && was != null ? n - was : 0;
    el.innerHTML = n == null ? '' : `${d ? `<em class="${d > 0 ? 'up' : 'down'}">${d > 0 ? '+' : '−'}${Math.abs(d)}</em> ` : ''}<strong>${n}</strong> VP`;
  });
}

function style() {
  if (document.getElementById('film-style')) return;
  const st = document.createElement('style');
  st.id = 'film-style'; st.textContent = STYLE;
  document.head.appendChild(st);
}
const STYLE = `
.film-offer { display: flex; align-items: center; gap: .7rem; flex-wrap: wrap; margin: .4rem 0 .6rem; padding: .5rem .9rem; border-radius: 8px;
  background: var(--night, #17130f); color: #f3ead6; border: 1px solid var(--leaf, #b88a2e); }
.film-offer .film-offer-n { color: #c8b99b; }
.film-offer .error-msg { color: #ffb4a8; }
#screen-game.observer-ro #film-bar button { display: inline-flex !important; }      /* an observer watches it too */
body.film-on { overflow: hidden; }
.film { position: fixed; inset: 0; z-index: 1500; display: grid; grid-template: auto auto minmax(0, 1fr) auto / minmax(0, 1fr) min(27rem, 34vw);
  background: var(--paper, #f6f1e6); color: var(--ink, #211c16); }
.film-head { grid-column: 1 / -1; display: flex; align-items: center; gap: .8rem; padding: .45rem .9rem; background: var(--night, #17130f); color: #f3ead6; }
.film-head strong { color: var(--leaf-bright, #d9b25a); letter-spacing: .04em; text-transform: uppercase; font-size: .8rem; }
.film-name { opacity: .8; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; min-width: 3rem; }
.film-where { flex: 1; text-align: center; font-weight: 600; white-space: nowrap; }
.film-x, .film-ctl button { border: 1px solid rgba(243, 234, 214, .35); background: rgba(255, 255, 255, .08); color: #f3ead6; border-radius: 7px;
  font: inherit; font-weight: 600; min-height: 2.2rem; padding: 0 .75rem; cursor: pointer; }
.film-x:hover, .film-ctl button:hover:not(:disabled) { background: rgba(255, 255, 255, .2); }
.film-ctl button:disabled { opacity: .35; cursor: default; }
.film :is(button, select, input):focus-visible { outline: 2px solid var(--leaf-bright, #d9b25a); outline-offset: 2px; }
.film-note { grid-row: 2; grid-column: 1 / -1; padding: .35rem .9rem; background: var(--leaf-wash, #f5ead0); color: #5b4312; font-size: .84rem; }
.film-map { grid-row: 3; grid-column: 1; overflow: auto; padding: .4rem .5rem 0; min-height: 0; }
.film-map > * { margin-bottom: 0 !important; }
.film-map .pip-tabbar { flex-wrap: nowrap; overflow-x: auto; }
.film-map .pip-tab { flex: none; }
.film-map .pip-board-head, .film-map .tm-replay, .film-map .tm-map-hint, .film-map #tm-autowin-alert, .film-map .tm-back-map, .film-map #tm-radial { display: none !important; }
.film-map button, .film-map input, .film-map select { display: none !important; }
.film-map :is(.pip-tab, .tm-aid-btn, .tm-vbox, .tm-pill-vp, .ie-place-panel [data-act="close"], .tm-place-panel [data-act="close"], .pip-zoom-controls button) { display: inline-flex !important; align-items: center; justify-content: center; }
.film-map .pip-zoom-controls button[title="Full screen"] { display: none !important; }
.film-map :is(#tm-board-canvas, #ie-board-canvas) { max-width: calc(var(--film-h, 60vh) * var(--map-ratio, 100)) !important; margin-inline: auto; }
.film-map :is(#tm-board-canvas, #ie-board-canvas) svg { max-height: var(--film-h, 60vh) !important; }
.film-map .tm-dim { display: none; }          /* a play after another: the map does not darken and clear each time */
.film-map .tm-target { stroke: #ffd84a; stroke-width: 14; fill: rgba(255, 216, 74, .22); }
.film-side { grid-row: 3; grid-column: 2; overflow-y: auto; border-left: 1px solid #d9cdb2; padding: .7rem .8rem; min-height: 0; }
.film-side h3 { margin: 0 0 .35rem; font-size: 1rem; }
.film-what { border-left: 4px solid var(--pc); padding: .1rem 0 .3rem .7rem; margin-bottom: 1rem; min-height: 8.5rem; font-size: .92rem; line-height: 1.45; }
.film-told { display: flex; gap: .7rem; align-items: flex-start; }
.film-told ul { margin: 0; padding-left: 1.05rem; flex: 1; min-width: 0; }
.film-told li { margin: .15rem 0; overflow-wrap: anywhere; }
.film-leap { font-size: .84rem; color: var(--ink-soft, #4f463a); margin: 0 0 .4rem; }
.film-roll { display: flex; align-items: center; gap: .5rem; flex-wrap: wrap; margin-top: .4rem; font-size: .82rem; }
.film-roll .tm-die { --s: 22px; }
.film-dice { display: inline-flex; gap: .2rem; flex-wrap: wrap; }
.film-card { padding: 0; border: 0; background: none; border-radius: 5px; line-height: 0; cursor: zoom-in; box-shadow: 0 1px 3px rgba(0, 0, 0, .35); }
.film-card img { width: 54px; height: auto; border-radius: 5px; display: block; }
.film-played { flex: none; } .film-played img { width: 104px; }
.film-card.is-res { cursor: default; box-shadow: none; align-self: center; } .film-card.is-res img { width: 34px; }
.film-card.is-new { outline: 3px solid #3ea35c; outline-offset: 1px; }
.film-card.is-out { opacity: .72; outline: 2px dashed var(--leaf, #b88a2e); }
.film-card.is-text { line-height: 1.25; font-size: .74rem; padding: .3rem .4rem; background: #fffaf0; border: 1px solid #d9cdb2; cursor: default; max-width: 9rem; }
.film-hand { border-left: 4px solid var(--pc); padding: .1rem 0 .2rem .6rem; margin-bottom: .75rem; }
.film-who { display: flex; align-items: baseline; gap: .45rem; font-size: .88rem; margin-bottom: .3rem; }
.film-who i { display: none; }
.film-user { color: var(--ink-soft, #4f463a); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.film-tag { font-size: .72rem; border: 1px solid currentColor; border-radius: 99px; padding: 0 .4rem; color: var(--ink-soft, #4f463a); }
.film-vp { margin-left: auto; white-space: nowrap; font-variant-numeric: tabular-nums; }
.film-vp em { font-style: normal; font-weight: 700; } .film-vp .up { color: #1f7a3a; } .film-vp .down { color: var(--rubric, #a3241c); }
.film-cards { display: flex; flex-wrap: wrap; gap: .3rem; }
.film-foot { grid-row: 4; grid-column: 1 / -1; background: var(--night, #17130f); color: #f3ead6; padding: .4rem .9rem calc(.5rem + env(safe-area-inset-bottom)); }
.film-turns { display: flex; gap: 2px; }
.film-turns button { min-width: 0; border: 0; border-left: 1px solid rgba(243, 234, 214, .4); background: none; color: #d8c9a8; font: 600 .72rem/1.5 inherit; font-size: .72rem;
  text-align: left; padding: .1rem .3rem; cursor: pointer; overflow: hidden; white-space: nowrap; }
.film-turns button:hover { color: #fff; background: rgba(255, 255, 255, .1); }
.film-tl { position: relative; }
.film-chs { display: flex; height: 10px; border-radius: 4px; overflow: hidden; margin: 0 8px; }
.film-chs i { opacity: .62; min-width: 0; } .film-chs i.on { opacity: 1; box-shadow: inset 0 0 0 1px #fff; }
.film-range { display: block; width: 100%; margin: -13px 0 0; height: 16px; background: transparent; -webkit-appearance: none; appearance: none; cursor: pointer; }
.film-range::-webkit-slider-runnable-track { height: 16px; background: transparent; }
.film-range::-moz-range-track { height: 16px; background: transparent; }
.film-range::-webkit-slider-thumb { -webkit-appearance: none; width: 16px; height: 16px; border-radius: 50%; background: #fff; border: 3px solid var(--rubric, #a3241c); box-shadow: 0 1px 4px #000; }
.film-range::-moz-range-thumb { width: 11px; height: 11px; border-radius: 50%; background: #fff; border: 3px solid var(--rubric, #a3241c); box-shadow: 0 1px 4px #000; }
.film-ctl { display: flex; align-items: center; gap: .4rem; margin-top: .45rem; flex-wrap: wrap; }
.film-ctl button { min-width: 2.6rem; font-size: 1rem; }
.film-ctl .film-play { min-width: 7rem; background: var(--rubric, #a3241c); border-color: transparent; }
.film-n { margin: 0 .6rem; font-variant-numeric: tabular-nums; min-width: 6rem; }
.film-lab { display: inline-flex; align-items: center; gap: .35rem; font-size: .82rem; }
.film-lab select { font: inherit; min-height: 2.1rem; max-width: 17rem; background: #2c241b; color: #f3ead6; border: 1px solid rgba(243, 234, 214, .35); border-radius: 6px; padding: 0 .3rem; width: auto; }
.film-go { margin-left: auto; }
.film-big { position: absolute; inset: 0; z-index: 5; border: 0; background: rgba(15, 10, 6, .78); display: flex; align-items: center; justify-content: center; cursor: zoom-out; }
.film-big img { max-height: 88%; max-width: 92%; border-radius: 12px; box-shadow: 0 20px 60px #000; }
@media (max-width: 900px) {
  .film { grid-template: auto auto minmax(0, 46fr) minmax(0, 54fr) auto / minmax(0, 1fr); }
  .film-map { padding: 0 .2rem; border-bottom: 1px solid #d9cdb2; }
  .film-map .tm-board-section { padding: .2rem !important; margin-top: .2rem !important; }
  .film-side { grid-row: 4; grid-column: 1; border-left: 0; padding: .5rem .7rem; }
  .film-what { min-height: 0; margin-bottom: .7rem; }
  .film-played img { width: 72px; } .film-card img { width: 46px; }
  .film-foot { grid-row: 5; padding: .3rem .6rem calc(.4rem + env(safe-area-inset-bottom)); }
  .film-ctl { justify-content: space-between; gap: .3rem; margin-top: .4rem; } .film-ctl button { min-height: 2.75rem; min-width: 2.75rem; }
  .film-ctl .film-play { flex: 1; min-width: 5rem; padding-inline: .3rem; white-space: nowrap; font-size: .92rem; }
  .film-n { margin: 0; min-width: 0; font-size: .8rem; }
  .film-lab > span, .film-x span, .film-name, .film-head strong { display: none; }
  .film-where { text-align: left; overflow: hidden; text-overflow: ellipsis; }
  .film-go { margin-left: 0; flex: 1; } .film-go select { width: 100%; max-width: none; } .film-lab select { min-height: 2.6rem; }
}
@media (max-width: 900px) and (orientation: landscape) and (max-height: 520px) {
  .film { grid-template: auto auto minmax(0, 1fr) auto / minmax(0, 1fr) 16rem; }
  .film-side { grid-row: 3; grid-column: 2; } .film-foot { grid-row: 4; }
}
@media (prefers-reduced-motion: reduce) { .film * { animation: none !important; transition: none !important; } }
`;
