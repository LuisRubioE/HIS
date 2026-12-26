// The whole screen for the table (the map's ⤢), TM and IE: the map fills the window and all the rest
// floats over it, so that the game is played without leaving it (the owner, 26 Dec 2026). A bar on top
// has the powers, the board shown and what to open; the cards and the panel are where the player wants them.
//
// It moves nothing: the page is tm-shell.js's, and castle.css (body.tm-table-mode) lays it out again.
// What the player chose is kept in this browser.
const KEY = 'castle-full';
const DEF = { cards: 'foot', panel: 'auto', side: 'right', map: 'under', always: false };
const OPTIONS = [
  ['cards', 'My cards', [['foot', 'at the foot'], ['side', 'at the side'], ['off', 'hidden until I open them']]],
  ['panel', 'The panel', [['auto', 'opens on my move'], ['on', 'always open'], ['off', 'only when I open it']]],
  ['side', 'The panel’s side', [['right', 'right'], ['left', 'left']]],
  ['map', 'The map', [['under', 'fills the whole screen'], ['beside', 'in the room the rest leaves']]],
];
const body = () => document.body;
const narrow = () => matchMedia('(max-width: 1100px)').matches;

export function fullPrefs() {
  let p = {};
  try { p = JSON.parse(localStorage.getItem(KEY) || '{}') || {}; } catch (_) { /* private mode */ }
  for (const [k, , vs] of OPTIONS) if (!vs.some(([v]) => v === p[k])) delete p[k];
  return { ...DEF, ...p };
}
function setPref(k, v) {
  try { localStorage.setItem(KEY, JSON.stringify({ ...fullPrefs(), [k]: v })); } catch (_) { /* private mode */ }
}
export const fullOn = () => body().classList.contains('tm-table-mode');

const show = (cls, on) => { body().classList.toggle(cls, !!on); paint(); requestAnimationFrame(measure); };
export const fullPanel = (on) => { if (fullOn()) show('tm-full-panel', on); };
export const fullCards = (on) => { if (fullOn()) show('tm-full-cards', on); };
// what is asked of me opens the panel, and it goes when nothing is (the player's own choice wins)
export function fullMine(mine) { if (fullOn() && fullPrefs().panel === 'auto') fullPanel(mine); }

function apply() {
  const p = fullPrefs(), b = body();
  b.dataset.fullCards = p.cards; b.dataset.fullSide = p.side; b.dataset.fullMap = p.map;
}
// the room that the cards and the panel take, for a map that keeps clear of them
function measure() {
  if (!fullOn()) return;
  const st = document.documentElement.style, w = innerWidth, h = innerHeight, room = { l: 0, r: 0, b: 0 };
  const box = (q) => { const e = document.querySelector(q), r = e && e.getBoundingClientRect(); return r && r.width && r.height && getComputedStyle(e).visibility !== 'hidden' ? r : null; };
  const side = !narrow() && box('.tm-shell-side'), hand = !narrow() && box('.tm-shell-hand.is-dock');
  if (side) { if (side.left > w / 2) room.r = w - side.left; else room.l = side.right; }
  if (hand) { if (body().dataset.fullCards === 'side') { if (hand.left > w / 2) room.r = Math.max(room.r, w - hand.left); else room.l = Math.max(room.l, hand.right); } else room.b = h - hand.top; }
  st.setProperty('--full-side', `${side ? Math.round(side.width) + 10 : 0}px`);
  st.setProperty('--full-hand', `${hand && body().dataset.fullCards !== 'side' ? Math.round(h - hand.top) : 0}px`);
  for (const k of ['l', 'r', 'b']) st.setProperty(`--full-${k}`, `${Math.round(room[k])}px`);
  const head = document.querySelector('.tm-shell .game-head');
  if (head) st.setProperty('--full-top', `${Math.round(head.getBoundingClientRect().height)}px`);
}

// ── the bar: the board shown, the cards, the panel, how it is laid out, out ──────────────────────────
const bar = () => document.getElementById('tm-full-bar');
function buildBar() {
  const head = document.querySelector('#screen-game .game-head');
  if (!head || bar()) return;
  const el = document.createElement('div');
  el.id = 'tm-full-bar'; el.className = 'tm-full-bar';
  el.innerHTML = `<select data-board aria-label="Board shown"></select>
    <button type="button" class="btn-ghost btn-sm" data-cards>🂠 <span>Cards</span></button>
    <button type="button" class="btn-ghost btn-sm" data-panel>⏳ <span>Panel</span></button>
    <button type="button" class="btn-ghost btn-sm" data-opts title="How the full screen is laid out" aria-expanded="false">⚙</button>
    <button type="button" class="btn-ghost btn-sm" data-out title="Leave the full screen (Esc)">✕</button>`;
  head.appendChild(el);
  el.querySelector('[data-cards]').addEventListener('click', () => fullCards(!body().classList.contains('tm-full-cards')));
  el.querySelector('[data-panel]').addEventListener('click', () => fullPanel(!body().classList.contains('tm-full-panel')));
  el.querySelector('[data-out]').addEventListener('click', () => window.castleTableMode());
  el.querySelector('[data-opts]').addEventListener('click', () => (document.getElementById('tm-full-opts') ? closeOpts() : openOpts()));
  el.querySelector('[data-board]').addEventListener('change', (e) => {
    const v = e.target.value;
    body().classList.toggle('tm-full-boxes', v === '#boxes');
    tabOf(v === '#boxes' ? 'map' : v)?.click();
  });
}
const tabBar = () => [...document.querySelectorAll('#tm-tabs > .pip-tabbar, #ie-tabs > .pip-tabbar')].find(b => b.offsetParent || b.querySelector('.pip-tab.active'));
const tabOf = (k) => tabBar()?.querySelector(`.pip-tab[data-tab="${k}"]`);
function paint() {
  const el = bar(); if (!el || !fullOn()) return;
  const sel = el.querySelector('[data-board]'), tabs = [...(tabBar()?.querySelectorAll('.pip-tab') || [])].filter(t => !t.hidden);
  const opts = tabs.map(t => [t.dataset.tab, t.textContent.trim()]);
  const boxes = document.getElementById('tm-boxes');
  if (boxes && boxes.childElementCount && opts.length && document.getElementById('tm-tabs')?.contains(boxes)) opts.splice(1, 0, ['#boxes', 'Off-board boxes']);
  const sig = JSON.stringify(opts);
  if (sel._sig !== sig) { sel._sig = sig; sel.replaceChildren(...opts.map(([v, t]) => new Option(t, v))); }
  const on = tabs.find(t => t.classList.contains('active'))?.dataset.tab || 'map';
  if (on !== 'map') body().classList.remove('tm-full-boxes');
  body().dataset.fullBoard = on;
  sel.value = body().classList.contains('tm-full-boxes') ? '#boxes' : on;
  for (const [q, c] of [['[data-cards]', 'tm-full-cards'], ['[data-panel]', 'tm-full-panel']]) {
    const b = el.querySelector(q), y = body().classList.contains(c);
    b.classList.toggle('is-on', y); b.setAttribute('aria-pressed', y ? 'true' : 'false');
  }
}
export { paint as fullPaint };

function openOpts() {
  const p = fullPrefs(), box = document.createElement('div');
  box.id = 'tm-full-opts'; box.className = 'tm-full-opts'; box.setAttribute('role', 'dialog'); box.setAttribute('aria-label', 'Full screen');
  box.innerHTML = OPTIONS.map(([k, l, vs]) => `<label><span>${l}</span><select data-k="${k}">${vs.map(([v, t]) => `<option value="${v}"${p[k] === v ? ' selected' : ''}>${t}</option>`).join('')}</select></label>`).join('')
    + `<label class="is-check"><input type="checkbox" data-always${p.always ? ' checked' : ''}> <span>Open my games like this</span></label>`
    + '<p class="text-xs text-muted tm-full-keys">Keys: C your cards, P the panel, M the map, Esc to leave.</p>';
  box.addEventListener('change', (e) => {
    if (e.target.dataset.always != null) { setPref('always', e.target.checked); return; }
    setPref(e.target.dataset.k, e.target.value); start();
  });
  body().appendChild(box);
  bar().querySelector('[data-opts]').setAttribute('aria-expanded', 'true');
  setTimeout(() => document.addEventListener('pointerdown', away, true), 0);
}
const away = (e) => { if (!e.target.closest?.('#tm-full-opts, [data-opts]')) closeOpts(); };
function closeOpts() {
  document.getElementById('tm-full-opts')?.remove(); document.removeEventListener('pointerdown', away, true);
  bar()?.querySelector('[data-opts]')?.setAttribute('aria-expanded', 'false');
}

let ro = null, mo = null;
function start() {
  const p = fullPrefs(); apply();
  body().classList.toggle('tm-full-cards', p.cards !== 'off');
  body().classList.toggle('tm-full-panel', p.panel === 'on' || (p.panel === 'auto' && body().classList.contains('tm-my-move')));
  paint(); measure();
}
// a phone held upright: the whole map is a strip, so it opens nearer (↺ shows it whole)
function nearer(n = 0) {
  if (!fullOn() || !narrow() || innerHeight < innerWidth) return;
  const z = [...document.querySelectorAll('.tm-shell-main .pip-zoom-controls button')].find(x => x.offsetParent), svg = z?.closest('.pip-zoom-controls').parentNode.querySelector('svg'), im = svg?.querySelector('image');
  if (!im) { if (n < 40) setTimeout(() => nearer(n + 1), 250); return; }
  if (+(svg.getAttribute('viewBox') || '').split(/\s+/)[2] >= +im.getAttribute('width') * .98) for (let i = 0; i < 4; i++) z.click();
}
function watchTabs(n = 0) {        // the row of boards may be built after this (the game opens in full screen)
  const tb = fullOn() && !mo && tabBar();
  if (tb) { mo = new MutationObserver(paint); mo.observe(tb, { subtree: true, attributes: true, attributeFilter: ['class', 'hidden'] }); paint(); measure(); }
  else if (fullOn() && !mo && n < 40) setTimeout(() => watchTabs(n + 1), 250);
}
// tm-shell.js turns it on and off; `on` once the class is on the body
export function fullChanged(on) {
  const st = document.documentElement.style;
  ro?.disconnect(); mo?.disconnect(); ro = mo = null;
  if (!on) {
    closeOpts(); bar()?.remove();
    body().classList.remove('tm-full-panel', 'tm-full-cards', 'tm-full-boxes');
    ['side', 'hand', 'l', 'r', 'b', 'top'].forEach(k => st.removeProperty(`--full-${k}`));
    return;
  }
  buildBar(); start();
  if (typeof ResizeObserver !== 'undefined') {
    ro = new ResizeObserver(measure);
    document.querySelectorAll('.tm-shell-side, .tm-shell-hand, .tm-shell .game-head').forEach(x => ro.observe(x));
  }
  watchTabs();
  nearer();
}
document.addEventListener('keydown', (e) => {
  if (!fullOn() || e.ctrlKey || e.metaKey || e.altKey) return;
  const t = e.target;
  if (t && (/^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName) || t.isContentEditable)) return;
  const k = (e.key || '').toLowerCase();
  if (k === 'c') fullCards(!body().classList.contains('tm-full-cards'));
  else if (k === 'p') fullPanel(!body().classList.contains('tm-full-panel'));
  else if (k === 'm') { body().classList.remove('tm-full-boxes'); tabOf('map')?.click(); paint(); }
});
