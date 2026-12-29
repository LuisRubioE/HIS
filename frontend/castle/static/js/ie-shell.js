// Imperial Elegy, the page as TM has it (22 Dec 2026, the owner: "following all the premises of
// what we have now in TM, including the latest visual changes"). tm-shell.js lays the page out
// and draws the powers in the masthead; this file gives it what is IE's own:
//
//   - the top bar: whom the table waits for and for what, from the sequence of play
//     (GET /ie/seq, waits.WAITING["ie"]), and for the power whose impulse it is, what is left
//     of it (the CP) with the way to its actions and "End impulse" (ie-impulse.js has the rest);
//   - the masthead's VP, read from the VP track on the map (the "<power>_vp" counters);
//   - who acts now, for the masthead (only in games with the sequence: without it, nobody).
//
// A game without `ie_seq` keeps a hidden top bar and the pills without "acting now".
// The page passes in what it owns (ctx): the API, the seat, the dialogs and the cue.
import { shellShow } from './tm-shell.js?v=15';
import { cardsAsText, cardTextHtml, fitWords, foreignPic } from './card-text.js?v=1';

const ORDER = ['germany', 'uk', 'france', 'austria', 'russia', 'ottoman'];
const NAME = { germany: 'Germany', uk: 'the UK', france: 'France', austria: 'Austria-Hungary', russia: 'Russia',
  ottoman: 'the Ottoman Empire', moderator: 'the moderator' };
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
const listOf = (names) => names.length > 1 ? `${names.slice(0, -1).join(', ')} and ${names.slice(-1)}` : (names[0] || '');

// The VP of each power, from the VP track on the map (ie-board.json: "<power>_vp" on "vp.N").
// null when the map is off: the masthead then shows no VP.
export function ieVp(game) {
  const gv = (game && game.game_variables) || {};
  if (!gv.ie_board || !Array.isArray(gv.ie_markers)) return null;
  const out = {};
  for (const m of gv.ie_markers) {
    const k = /^([a-z]+)_vp$/.exec(m && m.type || '');
    const v = /^vp\.(\d+)$/.exec(m && m.space || '');
    if (k && v && ORDER.includes(k[1])) out[k[1]] = +v[1];
  }
  return Object.keys(out).length ? out : null;
}

// The VP in the masthead open that power's Player Display (ie-map.js tabs).
export function ieShowDisplay(power) {
  document.querySelector('#ie-tabs .pip-tab[data-tab="displays"]')?.click();
  requestAnimationFrame(() => document.querySelector(`#ie-displays-pick [data-p="${power}"]`)?.click());
}

// To the impulse's panel in the side column (or the hand), flashed as TM's tmGoTo does.
export function ieGoTo(id) {
  const el = document.getElementById(id);
  if (!el || el.hidden || shellShow(el)) return;      // in the side column, or its sheet on a phone (tm-shell.js)
  el.scrollIntoView({ behavior: 'smooth', block: 'start' });
  el.classList.add('tm-flash');
  setTimeout(() => el.classList.remove('tm-flash'), 2200);
}

let _busy = false, _ticket = 0;

/**
 * The top bar of an IE game (#tm-waiting-bar). Resolves with who acts now ([] when the
 * game plays without the sequence, or nobody).
 *   ctx: { api, faction, isModerator(), current() → still the game shown, cue(mine), cueOff(),
 *          choice({title, html, options}) → Promise, toast(msg, kind), reload() }
 */
export async function renderIeWaiting(bar, game, ctx) {
  const ticket = ++_ticket;                 // a newer render (the live channel) wins over this one
  const current = () => ticket === _ticket && ctx.current();
  const hide = () => { bar.hidden = true; bar.innerHTML = ''; ctx.cueOff(); return []; };
  if (!game || game.game_type_code !== 'ie' || game.status !== 'active') return hide();
  let seq = null;
  try { seq = await ctx.api.ieSeq(game.id); } catch (_) { seq = null; }
  if (!current()) return null;
  if (!seq || !seq.on || !seq.waiting) return hide();
  const w = seq.waiting;
  const who = (w.who || []).slice();
  const me = ctx.faction;
  const mod = ctx.isModerator();
  const mine = (!!me && who.includes(me)) || (who.includes('moderator') && mod);
  const list = listOf(who.map(f => NAME[f] || f));
  bar.hidden = false;
  bar.classList.toggle('tm-waiting-mine', mine);
  bar.innerHTML = `<strong>${esc(w.phase || '')}</strong> · ${mine ? '<strong>⏳ Your move:</strong> '
    : (list ? `⏳ Waiting for <strong>${esc(list)}</strong>: ` : '⏳ Waiting for ')}${esc(w.what || '')}`;
  ctx.cue(mine);
  if (mine && me && ORDER.includes(me) && !_busy && !seq.great_war) await impulseStrip(bar, game, { ...ctx, current }, seq);
  else if (mine) {
    // the moderator's turn (the Diplomacy closes, the End Phase): his tools are in the side column
    bar.insertAdjacentHTML('beforeend', ' <button type="button" class="btn-primary btn-sm" data-ie-goto>Show me ↓</button>');
    bar.querySelector('[data-ie-goto]').addEventListener('click', () => ieGoTo(battleBox(game) || panelFor(seq)));
  }
  // a choice of mine that does not hold the table up (Metternich's Legacy, 33.4): said here too
  const owed = !mine && me ? ((seq.seq || {}).pending || []).filter(p => p.what === 'choice' && p.who === me).length : 0;
  if (owed) {
    bar.insertAdjacentHTML('beforeend', ' <span class="tm-imp-strip"><strong>· You have a choice to make</strong> <button type="button" class="btn-ghost btn-sm" data-ie-owed>Show me ↓</button></span>');
    bar.querySelector('[data-ie-owed]').addEventListener('click', () => ieGoTo('ie-impulse'));
  }
  return current() ? who : null;
}
// Where the question is: the Diplomacy's announcements are in the hand's column; the rest
// (the impulse, the Home Card, the End Phase) in the impulse's panel.
const panelFor = (seq) => (((seq.seq || {}).phase === 'diplomacy' || (seq.seq || {}).phase === 'prep')
  && document.querySelector('#diplomacy-section:not([hidden])') ? 'diplomacy-section' : 'ie-impulse');

// The panel of the battle under way, if one is (ie-map.js draws them).
const battleBox = (game) => {
  const gv = game.game_variables || {}, open = (b) => b && b.step && b.step !== 'done';
  return open(gv.ie_battle) ? 'ie-battle' : open(gv.ie_naval) ? 'ie-naval' : null;
};

// My impulse in the top bar: the CP still to spend, the way to the actions and the end of the
// impulse; before a card is played, the way to the hand. Every option comes from the server's
// menu (P1): this decides nothing itself.
async function impulseStrip(bar, game, ctx, seq) {
  let m = null;
  try { m = await ctx.api.ieImpulseMenu(game.id, ctx.faction); } catch (_) { return; }
  if (!ctx.current() || !m || !m.on) return;
  const strip = document.createElement('span');
  strip.className = 'tm-imp-strip';
  const opt = (kind) => (m.options || []).find(o => o.kind === kind && o.ok);
  const imp = m.impulse;
  const phase = (seq.seq || {}).phase;
  if ((m.responses || {}).ask) {               // a response card may be played: the question first
    strip.innerHTML = ' <button type="button" class="btn-primary btn-sm" data-ie-acts>Show me ↓</button>';
    strip.querySelector('[data-ie-acts]').addEventListener('click', () => ieGoTo('ie-impulse'));
  } else if (imp) {
    const end = opt('end_impulse');
    strip.innerHTML = ` <span class="tm-imp-cp" title="Command Points left in this impulse">${esc(imp.left)} of ${esc(imp.cp)} CP left</span>
      <button type="button" class="${end && !(+imp.left > 0) ? 'btn-ghost' : 'btn-primary'} btn-sm" data-ie-acts>Actions ↓</button>
      ${end ? `<button type="button" class="${+imp.left > 0 ? 'btn-ghost' : 'btn-primary'} btn-sm" data-ie-end title="${esc(end.label || '')}">End impulse</button>` : ''}`;
    strip.querySelector('[data-ie-acts]').addEventListener('click', () => ieGoTo('ie-impulse'));
    strip.querySelector('[data-ie-end]')?.addEventListener('click', async (ev) => {
      if (_busy) return;
      const btn = ev.currentTarget;      // null after an await
      if (+imp.left > 0) {
        const v = await ctx.choice({ title: 'End the impulse?',
          html: `<p><strong>${esc(imp.left)} CP</strong> of this impulse are not spent: they are lost (12.0).</p>`,
          options: [{ label: 'End impulse', value: 'end', primary: true }] });
        if (v !== 'end') return;
      }
      _busy = true; btn.disabled = true;
      try {
        const out = await ctx.api.ieAction(game.id, end.kind, end.args || {}, ctx.faction);
        const warns = (out && out.warnings) || [];
        ctx.toast(warns.length ? warns.map(x => x.msg || x).join(' · ') : 'Impulse ended', warns.length ? 'notice' : 'info');
      } catch (e) { ctx.toast(e.message, 'error'); } finally { _busy = false; }
      await ctx.reload();
    });
  } else if (battleBox(game)) {               // a battle waits for an answer: its panel, not the hand
    strip.innerHTML = ' <button type="button" class="btn-primary btn-sm" data-ie-acts>Show me ↓</button>';
    strip.querySelector('[data-ie-acts]').addEventListener('click', () => ieGoTo(battleBox(game)));
  } else if (phase === 'action' && (opt('play') || opt('pass'))) {
    strip.innerHTML = ' <button type="button" class="btn-primary btn-sm" data-ie-hand>Play a card ↓</button>'
      + ' <button type="button" class="btn-ghost btn-sm" data-ie-acts>Options ↓</button>';
    strip.querySelector('[data-ie-hand]').addEventListener('click', () =>
      (document.querySelector('#hand-section .tm-dock') || document.getElementById('hand-section'))?.scrollIntoView({ behavior: 'smooth', block: 'center' }));
    strip.querySelector('[data-ie-acts]').addEventListener('click', () => ieGoTo('ie-impulse'));
  } else {
    strip.innerHTML = ' <button type="button" class="btn-primary btn-sm" data-ie-acts>Show me ↓</button>';
    strip.querySelector('[data-ie-acts]').addEventListener('click', () => ieGoTo(panelFor(seq)));
  }
  if (!ctx.current()) return;
  bar.appendChild(strip);
}

// ── The card on hover (as TM's printed card on hover, castle-app.js _tmCardHover) ──────────
// The printed card (img/ie-cards, from the official Vassal module: scripts/ie/ie_cards.py) while
// the pointer is over a card's number (IE-NNN) or a card's name tagged in the journal
// (ieTagCard). As in TM, a picture only where the page already names the card: the hover shows
// nobody a card the page hides from them. A card the module has no picture of (IE_NO_PIC), or a
// picture that fails to load, shows the catalogue's name, kind, CP and text instead.
const IE_CARD_RE = /\bIE-(\d{3})\b/;
// KEEP IN SYNC with scripts/ie/data/ie-card-images.json ("missing" less "recreated": IE-082 and
// IE-222 are missing from the module and made by scripts/ie/recreate_missing.py)
const IE_NO_PIC = new Set([]);
// img/ie-cards holds IE-001 … IE-112 (action and home cards), IE-201 … IE-249 (National
// Goals) and IE-301 … IE-310 (Great War), but for IE_NO_PIC. '' when there is none.
export function ieCardPic(nid) {
  const m = /^IE-(\d{3})$/.exec(nid || '');
  if (!m || IE_NO_PIC.has(nid)) return '';
  const n = +m[1];
  return (n >= 1 && n <= 112) || (n >= 201 && n <= 249) || (n >= 301 && n <= 310)
    ? `/castle/static/img/ie-cards/${nid}.webp` : '';
}
let _cat = null;                  // { byNid: { 'IE-012': card } }, loaded once per page
function catalogue(api) {
  if (_cat) return _cat;
  _cat = { byNid: {} };
  api.listCards('ie').then(cs => (cs || []).forEach(c => { if (c && c.card_natural_id) _cat.byNid[c.card_natural_id] = c; })).then(() => { if (_cat) _cat.ready = true; })
    .catch(() => { _cat = null; });
  return _cat;
}
// The journal: the card named by a line, tagged for the hover (the first time it is named).
export function ieTagCard(e, html) {
  const d = (e && e.action_data) || {};
  const nid = d.card_natural_id || d.nid || (IE_CARD_RE.test(d.card || '') ? d.card : null);
  const name = d.card_name;
  if (!html || !nid || !IE_CARD_RE.test(nid) || !name) return html;
  const find = esc(name);
  const parts = html.split(/(<[^>]*>)/);
  for (let i = 0; i < parts.length; i += 2) {
    if (parts[i].includes(find)) {
      parts[i] = parts[i].replace(find, `<span class="tm-cref" data-iecard="${esc(nid)}">${find}</span>`);
      break;
    }
  }
  return parts.join('');
}
export function installIeCardHover(api, isIe) {
  if (installIeCardHover.done) return;
  installIeCardHover.done = true;
  let tip = null, cur = null, at = null;
  const ROWS = '.hand-card-header, .pile-card-name, .active-event-name, .tm-dock-name';
  const idOf = (t) => {
    if (!(t instanceof Element) || !isIe()) return null;
    if (t.closest('.tm-dock-full')) return null;          // the card open in the hand shows itself already
    if (t.closest('.tm-dock-card.has-pic')) return null;  // so does a card of the hand's row with its picture (as TM)
    const a = t.closest('[data-iecard]');
    if (a) return a.dataset.iecard;
    const row = t.closest(ROWS);
    const own = row || (/^(STRONG|B|SPAN|LABEL)$/.test(t.tagName) && (t.textContent || '').length < 90 ? t : null);
    const m = own && (own.textContent || '').match(IE_CARD_RE);
    return m ? `IE-${m[1]}` : null;
  };
  const place = (ev) => {
    const W = tip.offsetWidth || 300, H = tip.offsetHeight || 160, vw = window.innerWidth, vh = window.innerHeight;
    let x = ev.clientX + 18, y = ev.clientY - H / 2;
    if (x + W > vw - 8) x = ev.clientX - W - 18;
    tip.style.left = Math.max(8, x) + 'px';
    tip.style.top = Math.max(8, Math.min(y, vh - H - 8)) + 'px';
  };
  const hide = () => { if (tip) tip.hidden = true; cur = null; at = null; };
  const show = (ev) => {
    const nid = idOf(ev.target);
    if (!nid) { if (cur) hide(); return; }
    const c = catalogue(api).byNid[nid];
    if (!c && (!ieCardPic(nid) || (cardsAsText() || foreignPic(ieCardPic(nid))) && !_cat?.ready)) { hide(); return; }
    if (!tip) { tip = document.createElement('div'); tip.className = 'ie-card-tip'; tip.hidden = true; document.body.appendChild(tip); }
    if (cur !== nid) {
      cur = nid;
      const asText = () => {
        if (!c) { hide(); return; }
        const kind = c.card_type || (c.is_home_card ? 'home' : c.mandatory_event ? 'mandatory' : 'event');
        tip.classList.remove('is-pic');
        const beside = !cardsAsText() && foreignPic(ieCardPic(nid)) ? ieCardPic(nid) : '';
        tip.classList.toggle('card-words-tip', cardsAsText() || !!beside); tip.classList.toggle('has-pic', !!beside);
        if (cardsAsText() || beside) { tip.innerHTML = cardTextHtml(c, beside); requestAnimationFrame(() => { if (cur === nid && !tip.hidden) { fitWords(tip, c.description); place(ev); } }); return; }
        tip.innerHTML = `<div class="ie-card-tip-head"><strong>${esc(c.name)}</strong><span>${esc(nid)}</span></div>
          <div class="ie-card-tip-kind">${esc(kind)}${c.ops_value != null && !['response', 'combat'].includes(kind) ? ` · ${esc(c.ops_value)} CP` : ''}</div>
          ${c.description ? `<div class="ie-card-tip-text">${esc(c.description)}</div>` : ''}`;
      };
      const pic = c && (cardsAsText() || foreignPic(ieCardPic(nid))) ? '' : ieCardPic(nid);
      if (pic) {
        tip.classList.add('is-pic'); tip.classList.remove('card-words-tip', 'has-pic');
        tip.innerHTML = `<img src="${pic}" alt="${esc(c ? c.name : nid)}">`;
        tip.firstChild.addEventListener('error', () => { if (cur === nid) asText(); });
      } else asText();
    }
    at = ev.target;
    tip.hidden = false;
    place(ev);
  };
  document.addEventListener('mouseover', show);
  document.addEventListener('mousemove', (ev) => { if (cur && tip && !tip.hidden && ev.target === at) place(ev); else show(ev); }, { passive: true });
  // As TM's (castle-app.js _tmCardHover, the moderator's report of 17 Dec 2026): a scroll
  // anywhere else (the journal or the side column refreshing, a list of the impulse panel)
  // neither hides the card nor moves it; only a scroll of what holds the hovered card (the
  // page, the hand's row, the journal it is named in) hides it, since the card is no longer
  // under the mouse; the next move of the mouse brings it back where the mouse is.
  window.addEventListener('scroll', (ev) => {
    const t = ev.target;
    if (!at || t === document || t === window || (t instanceof Node && t.contains(at))) hide();
  }, { passive: true, capture: true });
  document.addEventListener('mouseleave', hide);
}
