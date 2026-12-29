// The page's side of the sound (sound.js plays, sound-cues.js decides what): the button and its
// settings, the "Sound credits" window, the choice kept in this browser, and the page's events. The
// game page tells it three things: soundGame (what is on screen), soundJournal (the journal) and
// soundTurn (my move or not).
import { SoundManager, cleanPrefs } from './sound.js?v=2';
import { sceneOf, cueOfLines, freshLines, nearVictory, fanfareOf, WEIGHT, EFFECTS_OF } from './sound-cues.js?v=5';

const BASE = '/castle/static/audio/', KEY = 'castle-sound';
const SETTLE_MS = 1500;                // a scene must hold this long before the music follows it
const OPENING_MS = 8000;               // while a game opens, what is found is how things stood, not news
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);

const STYLE = `
.castle-sound { display: inline-flex; flex: none; }
.game-head > .castle-sound { order: 3; }
#screen-game.observer-ro .castle-sound button { display: inline-flex !important; }
@media (max-width: 760px) { .tm-shell .game-head > .castle-sound { order: 1; } }
/* IE's six powers in a narrow window: the dice tray gives way here too, as castle.css has it from 1400px */
@media (min-width: 1200px) and (max-width: 1399px) { .tm-shell .game-head > .tm-dice { overflow: hidden; } .tm-shell .game-head .tm-dice .tm-dice-lbl { min-width: 0; } }
.castle-sound button { font-size: 1.05rem; line-height: 1; padding: .3rem .45rem; }
.castle-sound button:first-child { border-top-right-radius: 0; border-bottom-right-radius: 0; }
.castle-sound button:last-child { border-top-left-radius: 0; border-bottom-left-radius: 0; border-left: 0; padding: .3rem .35rem; font-size: .7rem; }
.castle-sound-box { position: fixed; z-index: 950; width: min(20rem, calc(100vw - 1.2rem)); padding: .9rem 1rem 1rem; box-shadow: var(--lift-3); margin: 0; }
.castle-sound-box h2 { font-size: 1.05rem; margin: 0 0 .6rem; }
.castle-sound-row { display: grid; grid-template-columns: 1fr; gap: .15rem; margin-top: .7rem; }
.castle-sound-row label { display: flex; align-items: center; gap: .5rem; cursor: pointer; font-weight: 600; min-height: 28px; }
.castle-sound-row input[type=checkbox] { width: 1.1rem; height: 1.1rem; margin: 0; flex: none; accent-color: var(--leaf); }
.castle-sound-row input[type=range] { width: 100%; min-height: 28px; margin: 0; accent-color: var(--leaf); }
.castle-sound-row p, .castle-sound-foot { font-size: .8rem; color: var(--ink-soft); margin: 0; }
.castle-sound-foot { margin-top: .8rem; }
.castle-sound-link { background: none; border: 0; padding: .2rem 0; font: inherit; color: inherit; text-decoration: underline; cursor: pointer; }
.castle-sound-credits { max-width: 640px; max-height: 88vh; overflow-y: auto; }
.castle-sound-head { display: flex; justify-content: space-between; align-items: center; gap: 1rem; }
.castle-sound-head h2 { margin: 0; }
.castle-sound-credits h3 { font-size: 1rem; margin: 1rem 0 .3rem; }
.castle-sound-credits ul { list-style: none; margin: 0; padding: 0; }
.castle-sound-credits li { padding: .45rem 0; border-top: 1px solid var(--line); font-size: .88rem; overflow-wrap: anywhere; }
.castle-sound-credits li span { color: var(--ink-soft); }
`;

// ── the choice, in this browser ──
let prefs = read();
function read() { try { return cleanPrefs(JSON.parse(localStorage.getItem(KEY))); } catch (_) { return cleanPrefs(null); } }
function choose(p) {
  prefs = cleanPrefs(p);
  try { localStorage.setItem(KEY, JSON.stringify(prefs)); } catch (_) { /* private mode: for this visit */ }
  apply();
}

const player = new SoundManager({
  createContext: () => { const C = window.AudioContext || window.webkitAudioContext; try { return C ? new C() : null; } catch (_) { return null; } },
  fetchBytes: async (url) => { const r = await fetch(url); if (!r.ok) throw new Error(String(r.status)); return r.arrayBuffer(); },
  base: BASE, setTimeout: (f, ms) => setTimeout(f, ms), clearTimeout: (t) => clearTimeout(t),
});
window.castleSound = () => player.state();       // to look into a report: castleSound() in the console

// The list of the files: asked for once, when the sound is turned on or its settings opened
let list = null, listAsked = null;
function manifest() {
  return listAsked ||= fetch(`${BASE}manifest.json`, { cache: 'no-cache' }).then(r => (r.ok ? r.json() : null)).catch(() => null)
    .then(m => { if (m) { list = m; scene = null; player.setScene(null); player.setManifest(m); follow(); prepare(); } else listAsked = null; paint(); return m; });
}
function apply() {
  if (prefs.on) manifest();
  player.setPrefs(prefs);
  prepare();
  paint();
}

// ── what the game page tells ──
const at = { gid: null, game: null, since: 0, seen: null, mine: null, near: null, told: false };
function open(game) {
  if (at.gid === (game ? game.id : null)) return;
  player.dropFanfare();
  Object.assign(at, { gid: game ? game.id : null, game, since: Date.now(), seen: null, mine: null, near: null, told: false });
}
const prepare = () => { if (at.game && EFFECTS_OF[at.game.game_type_code]) player.prepare(EFFECTS_OF[at.game.game_type_code]); };
const effect = (id) => player.play(id, WEIGHT[id]);

/** The game on screen as it is now (TM and IE; any other page has the music of the lists). */
export function soundGame(game, { vp = null } = {}) {
  if (!game) return;
  open(game);
  at.game = game;
  follow(); prepare();
  if (!vp) return;
  const near = nearVictory(game, vp), was = at.near;
  at.near = near;
  if (was && Date.now() - at.since > OPENING_MS && near.some(f => !was.includes(f))) effect('near');
}
/** The journal as the reader's page shows it; userId: the reader, for the piece of a shared victory. */
export function soundJournal(game, entries, userId = null) {
  if (!game || !['tm', 'ie'].includes(game.game_type_code)) return;
  open(game);
  const news = freshLines(entries, at.seen, Date.now());
  at.seen = entries.reduce((m, e) => Math.max(m, e.sequence_number || 0), at.seen || 0);
  const mine = (game.players || []).filter(p => p.user_id === userId && userId != null).map(p => p.faction);
  // The end, as it comes; and once for whoever opens a game that ended before (the owner, 29 Dec 2026)
  const lines = game.status === 'completed' && !at.told ? entries : news;
  const pieces = () => fanfareOf(game, entries, lines, mine, (id) => player.has(id));
  if (pieces()) { at.told = true; player.playFanfare(pieces); return; }
  if (!news.length) return;
  const cue = cueOfLines(news);
  if (cue) player.play(cue[0], cue[1]);
}
/** My move or not: the bell when it becomes mine, never for a move that was mine when the page opened. */
export function soundTurn(game, mine) {
  if (!game) return;
  open(game);
  const was = at.mine;
  at.mine = !!mine;
  if (mine && was === false) effect('turn');
}

// The music follows the scene once it has settled (a battle of one die does not turn the music round)
let settle = null, scene = null;
function follow() {
  const s = sceneOf(at.game, (id) => player.has(id));
  if (settle && settle.key === s.key) return;
  if (settle) { clearTimeout(settle.id); settle = null; }
  if (scene && s.key === scene.key) return;
  const go = () => { settle = null; scene = s; player.setScene(s); };
  if (scene && player.track) settle = { key: s.key, id: setTimeout(go, SETTLE_MS) }; else go();
}

// ── one tab only ──
const line = 'BroadcastChannel' in window ? new BroadcastChannel(KEY) : null;
function claim() {            // the tab the reader is in sounds; the others, told so, are silent
  if (!prefs.on || !player.ctx || document.hidden) return;
  player.setHolder(true);
  line?.postMessage('mine');
}
if (line) line.onmessage = (e) => { if (e.data === 'mine') player.setHolder(false); else if (e.data === 'free') claim(); };
window.addEventListener('pagehide', () => { if (player.holder && player.ctx) line?.postMessage('free'); player.setHidden(true); });
window.addEventListener('pageshow', () => player.setHidden(document.hidden));
window.addEventListener('focus', claim);
document.addEventListener('visibilitychange', () => { player.setHidden(document.hidden); claim(); });
window.addEventListener('storage', (e) => { if (e.key === KEY) { prefs = read(); apply(); } });
// The browser lets a page sound from a click, a tap or a key on
for (const ev of ['pointerup', 'keydown', 'touchend', 'click']) {
  document.addEventListener(ev, () => {
    if (!prefs.on || (player.ctx && player.ctx.state === 'running' && player.holder)) return;
    player.gesture(); claim(); prepare();
  }, { capture: true, passive: true });
}

// ── the button and its settings ──
// two of them: the site's masthead, and a game's own, where the site's is hidden
const hosts = [];
let box = null, opener = null;
const TODO = 'The music is still to come.';
function paint() {
  for (const h of hosts) {
    const b = h.querySelector('[data-toggle]');
    b.textContent = prefs.on ? '🔊' : '🔇';
    b.setAttribute('aria-pressed', String(prefs.on));
    b.title = prefs.on ? 'Sound: on' : 'Sound: off';
    b.setAttribute('aria-label', b.title);
  }
  if (!box) return;
  box.querySelector('[data-k="on"]').checked = prefs.on;
  for (const ch of ['music', 'effects']) {
    const none = ch === 'music' && !!list && !player.hasMusic, c = box.querySelector(`[data-k="${ch}"]`), v = box.querySelector(`[data-v="${ch}"]`);
    c.checked = prefs[ch].on && !none; c.disabled = none;
    if (document.activeElement !== v) v.value = String(Math.round(prefs[ch].volume * 100));
    v.disabled = none || !prefs[ch].on;
    if (ch === 'music') box.querySelector('[data-todo]').hidden = !none;
  }
}
function settings(from) {
  if (!from) { if (box) { box.remove(); box = null; opener.setAttribute('aria-expanded', 'false'); } return; }
  if (box) return;
  opener = from;
  manifest();
  box = document.createElement('div');
  box.className = 'panel castle-sound-box';
  box.setAttribute('role', 'dialog'); box.setAttribute('aria-label', 'Sound');
  const row = (ch, label) => `<div class="castle-sound-row"><label><input type="checkbox" data-k="${ch}"> <span>${label}</span></label>
    <input type="range" min="0" max="100" step="5" data-v="${ch}" aria-label="${label}, volume">${ch === 'music' ? `<p data-todo hidden>${TODO}</p>` : ''}</div>`;
  box.innerHTML = `<h2>Sound</h2>
    <div class="castle-sound-row" style="margin-top:0"><label><input type="checkbox" data-k="on"> <span>Sound on</span></label></div>
    ${row('music', 'Music')}${row('effects', 'Effects')}
    <p class="castle-sound-foot">Kept in this browser. With CASTLE open in several tabs, only the one you are in sounds.</p>
    <button type="button" class="castle-sound-link" data-credits>Sound credits</button>`;
  document.body.appendChild(box);
  const r = opener.getBoundingClientRect(), w = box.offsetWidth;
  box.style.left = `${Math.max(8, Math.min(innerWidth - w - 8, r.right - w))}px`;
  box.style.top = `${Math.max(8, Math.min(innerHeight - box.offsetHeight - 8, r.bottom + 6))}px`;
  box.addEventListener('change', (e) => {
    const k = e.target.dataset.k, v = e.target.dataset.v;
    if (k === 'on') { choose({ ...prefs, on: e.target.checked }); player.gesture(); claim(); }
    else if (k) choose({ ...prefs, [k]: { ...prefs[k], on: e.target.checked } });
    if (v === 'effects' || (k === 'effects' && e.target.checked)) player.play('card', 1);        // how loud it is now
  });
  box.addEventListener('input', (e) => { const v = e.target.dataset.v; if (v) choose({ ...prefs, [v]: { ...prefs[v], volume: +e.target.value / 100 } }); });
  box.querySelector('[data-credits]').addEventListener('click', () => { settings(null); credits(); });
  opener.setAttribute('aria-expanded', 'true');
  paint();
  box.querySelector('[data-k="on"]').focus();
}
async function credits() {
  const m = list || await manifest();
  const back = document.createElement('div'), from = document.activeElement;
  back.className = 'overlay';
  const li = (c) => `<li><strong>${esc(c.title)}</strong><br><span>${c.author.startsWith('The site owner') ? esc(c.author) : `<span translate="no">${esc(c.author)}</span>`}</span>
    ${c.source ? `<br><span>CC0 1.0, public domain</span> · <a href="${esc(c.source)}" target="_blank" rel="noopener noreferrer">Source</a> <span translate="no">(${esc(c.recording)})</span>` : ''}</li>`;
  const ul = (o) => `<ul>${[...new Map(Object.values(o || {}).map(e => [e.credit.title, e.credit])).values()].map(li).join('')}</ul>`;      // the takes of a piece, once
  back.innerHTML = `<div class="overlay-box castle-sound-credits" role="dialog" aria-modal="true" aria-label="Sound credits">
    <div class="castle-sound-head"><h2>Sound credits</h2><button type="button" class="btn-ghost btn-sm" data-x>Close</button></div>
    ${m ? `<h3>Music</h3>${Object.keys(m.music || {}).length ? ul(m.music) : `<p class="text-sm">${TODO}</p>`}<h3>Effects</h3>${ul(m.effects)}` : '<p>The list could not be loaded.</p>'}</div>`;
  const close = () => { document.removeEventListener('keydown', key); back.remove(); from?.focus?.(); };
  const key = (e) => { if (e.key === 'Escape') close(); };
  document.addEventListener('keydown', key);
  back.addEventListener('click', (e) => { if (e.target === back || e.target.closest('[data-x]')) close(); });
  document.body.appendChild(back);
  back.querySelector('[data-x]').focus();
}

function button(place) {
  const host = document.createElement('span');
  host.className = 'castle-sound';
  host.innerHTML = `<button type="button" class="btn-ghost btn-sm" data-toggle></button><button type="button" class="btn-ghost btn-sm" data-more
    title="Sound settings" aria-label="Sound settings" aria-expanded="false" aria-haspopup="dialog">▾</button>`;
  place(host);
  hosts.push(host);
  host.querySelector('[data-toggle]').addEventListener('click', () => {
    const on = !prefs.on;
    choose({ ...prefs, on });
    if (on) { player.gesture(); claim(); prepare(); }
  });
  const more = host.querySelector('[data-more]');
  more.addEventListener('click', () => settings(box ? null : more));
}
function install() {
  const bar = document.getElementById('user-info'), refresh = document.getElementById('refresh-game-btn');
  if (!bar || hosts.length) return;
  const st = document.createElement('style'); st.textContent = STYLE; document.head.appendChild(st);
  button(h => bar.prepend(h));
  if (refresh) button(h => refresh.before(h));
  document.addEventListener('pointerdown', (e) => { if (box && !box.contains(e.target) && !hosts.some(h => h.contains(e.target))) settings(null); });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && box) { settings(null); opener.focus(); } });
  const foot = document.querySelector('.castle-notice-inner');
  if (foot) {
    const p = document.createElement('p');
    p.innerHTML = '<button type="button" class="castle-sound-link">Sound credits</button>';
    p.firstChild.addEventListener('click', credits);
    foot.appendChild(p);
  }
  // Which screen: the lists have their own music, and a game opened again is a game just opened
  new MutationObserver(() => { open(null); follow(); }).observe(document.body, { attributes: true, attributeFilter: ['data-screen'] });
  player.setHidden(document.hidden);
  follow();
  apply();
}
install();
