// What a player keeps for a game (26 Dec 2026; backend castle/prefs.py, routers/table.py): private
// notes, which notifications, the reminders of a slow game and "away until". Under the head of the
// page; in TM and IE in the "Table" part of the side column (tm-shell.js moves it there).
// Also who is at the table now: which pages of the game are in view (castle/live.py).
import { shellPresence } from './tm-shell.js?v=14';
import { confirmMode, setConfirmMode } from './confirm-step.js?v=3';
import { animSpeed, setAnimSpeed } from './play-anim.js?v=2';
import { cardsMode, setCardsMode } from './card-text.js?v=1';

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const WAITED = new Set(['tm', 'ie']);            // CASTLE can say whom these games wait for
let _gid = null, _data = null, _busy = false, _noteTimer = null;

export const dayText = (iso) => new Date(`${iso}T12:00:00`).toLocaleDateString(undefined, { day: 'numeric', month: 'short' });
const hours = (n) => (n === 0 ? 'never' : n < 24 ? `after ${n} hours` : n === 24 ? 'after a day' : `after ${n / 24} days`);

export function renderMyTable(game, api, { member = false } = {}) {
  const box = document.getElementById('my-table');
  if (!box) return;
  if (!member) { box.hidden = true; box.innerHTML = ''; _gid = null; return; }
  if (_gid === game.id || _busy) { box.hidden = !_data; return; }         // once a visit: nobody else changes it
  _busy = true;
  api.myTable(game.id).then(d => { _gid = game.id; _data = d; draw(box, game, api); })
    .catch(() => { box.hidden = true; }).finally(() => { _busy = false; });
}

function draw(box, game, api) {
  const d = _data, waited = WAITED.has(game.game_type_code), opt = (v, l, on) => `<option value="${v}" ${on ? 'selected' : ''}>${l}</option>`;
  const today = new Date(); today.setDate(today.getDate() + 1);
  const min = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, '0')}-${String(today.getDate()).padStart(2, '0')}`;
  box.hidden = false;
  box.innerHTML = `<details class="mt-card mt-notes" ${d.note || box.closest('.tm-side-table') ? 'open' : ''}><summary>📝 <strong>My notes</strong> <span class="text-muted text-sm">(only you read them)</span></summary>
      <textarea class="mt-note" rows="4" maxlength="10000" placeholder="Plans, promises, what to remember when you come back…" aria-label="My notes">${esc(d.note)}</textarea></details>
    <details class="mt-card mt-set"><summary>🔔 <strong>Notifications</strong> <span class="text-muted text-sm mt-sum"></span></summary>
      <div class="mt-device text-sm"></div>
      <label class="mt-row"><span>Tell me</span><select data-mt="notify">
        ${opt('all', 'everything, grouped', d.notify === 'all')}
        ${opt('mine', waited ? 'only what is mine' : 'only messages and deals', d.notify === 'mine')}
        ${opt('off', 'nothing', d.notify === 'off')}</select></label>
      <p class="text-xs text-muted">${waited ? 'One notification per game: your move, messages and deals ring; what the others do comes together and in silence.' : 'One notification per game: messages and deals ring; the rest comes together and in silence.'}</p>
      ${waited ? `<label class="mt-row"><span>If the table waits for me, remind me</span><select data-mt="remind_hours">${[6, 12, 24, 48, 72, 0].map(n => opt(n, hours(n), d.remind_hours === n)).join('')}</select></label>
      <label class="mt-row mt-check"><input type="checkbox" data-mt="email" ${d.email ? 'checked' : ''}> <span>The reminder by email too</span></label>` : ''}
      <label class="mt-row"><span>I am away until</span><input type="date" data-mt="away_until" min="${min}" value="${esc(d.away_until || '')}"></label>
      <p class="text-xs text-muted">The table sees that date next to your name, and no reminder is sent until then.</p>
      <button type="button" class="btn-ghost btn-sm" data-mt-all>Use the same in all my games</button></details>
    <details class="mt-card mt-conf"><summary>✋ <strong>Confirm my decisions</strong> <span class="text-muted text-sm mt-csum"></span></summary>
      <label class="mt-row"><span>Ask me once more</span><select data-conf>
        <option value="all">before every decision</option>
        <option value="once">only before what cannot be undone</option>
        <option value="never">never</option></select></label>
      <p class="text-xs text-muted">One more click before CASTLE sends it. It holds for all your games in this browser.</p></details>
    <details class="mt-card mt-cards"><summary>🔍 <strong>Read the cards</strong> <span class="text-muted text-sm mt-rsum"></span></summary>
      <label class="mt-row"><span>Show the cards</span><select data-cards-as>
        <option value="pic">${['tm', 'ie'].includes(game.game_type_code) ? 'as they are printed' : 'in letters of the usual size'}</option>
        <option value="large">as text, in large letters</option>
        <option value="huge">as text, in very large letters</option></select></label>
      <p class="text-xs text-muted">For those who cannot read the small print. It holds for all your games in this browser.</p></details>
    ${['tm', 'ie'].includes(game.game_type_code) ? `<details class="mt-anim"><summary>▶ The others' plays on the map <span class="mt-asum"></span></summary>
      <label class="mt-row"><span>Show them moving</span><select data-anim>
        <option value="slow">slowly</option><option value="normal">at a normal pace</option><option value="fast">fast</option><option value="off">do not show them</option></select></label>
      <p class="text-xs text-muted">The card, the counters on their way, the dice and the outcome. It holds for all your games in this browser.</p></details>` : ''}
    <p class="mt-said text-xs" role="status" aria-live="polite"></p>`;
  const said = box.querySelector('.mt-said');
  const tell = (t, bad) => { said.textContent = t; said.classList.toggle('error-msg', !!bad); if (!bad) setTimeout(() => { if (said.textContent === t) said.textContent = ''; }, 2500); };
  const sum = () => { box.querySelector('.mt-sum').textContent = _data.away_until ? `away until ${dayText(_data.away_until)}` : { all: '', mine: 'only what is mine', off: 'none' }[_data.notify] || ''; };
  const save = async (body, word = 'Saved') => {
    try { _data = await api.setMyTable(game.id, body); sum(); tell(word); }
    catch (e) { tell(e.message, true); }
  };
  sum();
  const conf = box.querySelector('[data-conf]'), csum = () => { conf.value = confirmMode(game.id); box.querySelector('.mt-csum').textContent = { all: 'every one', once: '', never: 'never' }[conf.value]; };
  csum();
  conf.addEventListener('change', () => { setConfirmMode(conf.value, game.id); csum(); tell('Saved'); });
  box.querySelector('.mt-conf').addEventListener('toggle', csum);        // "don't ask me again" may have been ticked meanwhile
  const anim = box.querySelector('[data-anim]'), asum = () => { anim.value = animSpeed(); box.querySelector('.mt-asum').textContent = anim.value === 'off' ? 'not shown' : ''; };
  if (anim) { asum(); anim.addEventListener('change', () => { setAnimSpeed(anim.value); asum(); tell('Saved'); }); box.querySelector('.mt-anim').addEventListener('toggle', asum); }
  const as = box.querySelector('[data-cards-as]'), rsum = () => { as.value = cardsMode(); box.querySelector('.mt-rsum').textContent = { pic: '', large: 'large letters', huge: 'very large letters' }[as.value]; };
  rsum();
  as.addEventListener('change', () => { setCardsMode(as.value); tell('Saved'); });
  if (!draw.heard) { draw.heard = true; document.addEventListener('castle-cards', () => draw.cards && draw.cards()); }      // chosen on a card itself
  draw.cards = rsum;
  const note = box.querySelector('.mt-note');
  const saveNote = () => { clearTimeout(_noteTimer); _noteTimer = null; if (note.value.replace(/^\n+|\n+$/g, '') !== (_data.note || '')) save({ note: note.value }); };
  note.addEventListener('input', () => { clearTimeout(_noteTimer); _noteTimer = setTimeout(saveNote, 1200); });
  note.addEventListener('blur', saveNote);
  const read = (x) => (x.type === 'checkbox' ? x.checked : x.dataset.mt === 'remind_hours' ? +x.value : x.dataset.mt === 'away_until' ? (x.value || null) : x.value);
  const fields = [...box.querySelectorAll('[data-mt]')];
  fields.forEach(x => x.addEventListener('change', () => save({ [x.dataset.mt]: read(x) })));
  box.querySelector('[data-mt-all]').addEventListener('click', () => save({ ...Object.fromEntries(fields.map(x => [x.dataset.mt, read(x)])), all: true }, 'Saved in all your games'));
  box.querySelector('.mt-set').addEventListener('toggle', (e) => { if (e.target.open) device(box); });
}

// Whether this very device gets them: the choice above says which, this says where
async function device(box) {
  const el = box.querySelector('.mt-device'), ui = window.CastlePushUI;
  if (!el || !ui || !ui.state) return;
  const s = await ui.state();
  const say = { subscribed: 'This device gets them.', unsubscribed: 'This device does not get them yet.', denied: 'This browser blocks them: allow them in its settings for this site.',
    ios_needs_pwa: 'On an iPhone: Share, “Add to Home Screen”, and open CASTLE from there.', unsupported: 'This browser has no notifications.' }[s.kind] || '';
  el.innerHTML = `<span>${esc(say)}</span>${s.kind === 'unsubscribed' ? ' <button type="button" class="btn-primary btn-sm" data-mt-on>Turn them on here</button>' : ''}`;
  el.querySelector('[data-mt-on]')?.addEventListener('click', async () => { await ui.toggle(); device(box); });
}

// ── Who is at the table ──────────────────────────────────────────────────────────────────
let _where = { gid: null, here: [], away: {} }, _asking = null;
export const pageId = globalThis.crypto?.randomUUID ? crypto.randomUUID() : `${Date.now().toString(36)}-${Math.round(performance.now() * 1000).toString(36)}`;   // only tells this tab from my others
export async function readPresence(gid, api, done) {
  if (_asking === gid) return;
  _asking = gid;
  await new Promise(r => setTimeout(r, 250));                  // a burst (somebody's page reloading) is one question
  _asking = null;
  let p;
  try { p = await api.presence(gid); } catch (_) { return; }
  _where = { gid, here: p.here || [], away: p.away || {} };
  shellPresence(_where);
  if (done) done();
}
// The players' table of the games without the masthead's pills (and theirs too)
export function paintPlayers(gid) {
  document.querySelectorAll('#players-tbody .pl-name').forEach(td => {
    const w = whereIs(gid, +td.dataset.uid);
    td.classList.toggle('is-here', w === 'here');
    td.title = w === 'here' ? 'At the table now' : '';
    let a = td.querySelector('.pl-away');
    if (!w || w === 'here') { a?.remove(); return; }
    if (!a) { a = document.createElement('div'); a.className = 'pl-away'; td.appendChild(a); }
    a.textContent = `away until ${dayText(w)}`;
  });
}
/** 'here', the day they come back ("2027-01-03"), or null; of a member of this game. */
export function whereIs(gid, userId) {
  if (_where.gid !== gid || userId == null) return null;
  return _where.here.includes(userId) ? 'here' : _where.away[userId] || null;
}
