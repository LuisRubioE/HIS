// Imperial Elegy: a card's event under way and the response cards (backend games/ie/events.py,
// responses.py). The event's questions are choices like the End Phase's (ie-endphase.js); here, the
// line that says which event it is, and the private question "do you play a card now?" of a moment
// some card answers to, with how often each player wants to be asked. Every card and every way to
// play it comes from the server's menu; nobody else is told whom the game waits for.

const ESC = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const NAMES = { germany: 'Germany', uk: 'the UK', france: 'France', austria: 'Austria-Hungary', russia: 'Russia', ottoman: 'the Ottoman Empire' };
const who = (p) => NAMES[p] || (p === 'moderator' ? 'the moderator' : p);
const button = (text, cls, fn) => {
  const b = document.createElement('button');
  b.type = 'button';
  b.className = `${cls} btn-sm`;
  b.textContent = text;
  b.addEventListener('click', fn);
  return b;
};
const row = () => { const d = document.createElement('div'); d.className = 'ie-ev-row'; return d; };

// The event being resolved, for everybody; the moderator may end it (the rest by hand).
export function eventLine(ev, { isModerator, skip }) {
  if (!ev) return null;
  const d = row();
  d.classList.add('ie-ev-now', 'text-sm');
  const s = document.createElement('span');
  s.innerHTML = `🃏 Event under way: <strong>${ESC(ev.name)}</strong> (<span class="faction-${ESC(ev.who)}">${ESC(who(ev.who))}</span>)`;
  d.appendChild(s);
  if (isModerator) {
    const b = button('End it: the rest by hand', 'btn-ghost', skip);
    b.title = 'What the event has already done stays; its open questions are closed';
    d.appendChild(b);
  }
  return d;
}

// 8.6: a power tied in the Alliance Resolution chooses where it shifts; choose(kind) sends it.
const SHIFT = { te: 'Towards the Triple Entente', ta: 'Towards the Triple Alliance', neutral: 'Towards neutrality' };
const SIDE = { te: 'Triple Entente', ta: 'Triple Alliance', neutral: 'Neutrality' };
export function tieBlock(tie, { mine, choose }) {
  if (!tie || !mine) return null;
  const box = document.createElement('div');
  box.className = 'ie-end-choices ie-ev-tie text-sm';
  box.style.cssText = 'margin:.5rem 0;padding:.5rem;border:1px solid #c9a227;border-radius:6px;background:rgba(201,162,39,.08)';
  const t = document.createElement('div');
  const totals = Object.entries(tie.rolls || {}).map(([k, r]) => `${SIDE[k] || k} ${r.total}`).join(', ');
  t.innerHTML = `<strong>Alliance Resolution</strong>: <span class="faction-${ESC(tie.power)}">${ESC(who(tie.power))}</span> is tied (${ESC(totals)}): where does it shift? (8.6)`;
  const d = row();
  for (const k of tie.ask || []) d.appendChild(button(SHIFT[k] || k, 'btn-primary', () => choose(k)));
  box.append(t, d);
  return box;
}

// The private question. respond(args) posts the answer.
export function responseBlock(r, { respond }) {
  const a = (r || {}).ask;
  if (!a) return null;
  const box = document.createElement('div');
  box.className = 'ie-end-choices ie-ev-ask text-sm';
  box.style.cssText = 'margin:.5rem 0;padding:.5rem;border:2px solid #8a1c1c;border-radius:6px;background:rgba(138,28,28,.06)';
  const t = document.createElement('div');
  t.innerHTML = `<strong>Response cards</strong>: ${ESC(a.text)}`;
  box.appendChild(t);
  for (const c of a.cards || []) {
    const d = row();
    const n = document.createElement('span');
    n.innerHTML = `<strong>${ESC(c.name)}</strong>${c.iid > 0 ? ` <span class="text-muted">(${ESC(c.nid)})</span>` : ''}`;
    d.appendChild(n);
    const play = (option) => respond({ window: a.id, card: c.iid, option });
    const opts = c.options || [];
    if (opts.length === 1 && opts[0].id === 'play') d.appendChild(button('Play it', 'btn-primary', () => play('play')));
    else if (opts.length <= 3) opts.forEach(o => d.appendChild(button(o.label, 'btn-primary', () => play(o.id))));
    else {
      const s = document.createElement('select');
      s.setAttribute('aria-label', c.name);
      for (const o of opts) { const e = document.createElement('option'); e.value = o.id; e.textContent = o.label; s.appendChild(e); }
      d.append(s, button('Play it', 'btn-primary', () => play(s.value)));
    }
    box.appendChild(d);
  }
  if (!(a.cards || []).length) {
    const d = document.createElement('div');
    d.className = 'text-muted';
    d.textContent = 'You hold no card for this moment: you are asked because you chose to be asked always.';
    box.appendChild(d);
  }
  const no = row();
  no.appendChild(button((a.cards || []).length ? 'Not now' : 'Go on', 'btn-secondary', () => respond({ window: a.id })));
  if ((a.cards || []).length && a.quiet) {
    no.append(button('Not again this turn', 'btn-ghost', () => respond({ window: a.id, quiet: 'turn' })),
      button('Never for these cards', 'btn-ghost', () => respond({ window: a.id, quiet: 'game' })));
  }
  box.appendChild(no);
  return box;
}

// When I want to be asked.
const MODES = [['ask', 'Only when I hold a card that answers'], ['always', 'At every such moment (nobody can guess what I hold)'],
  ['never', 'Never: the game does not wait for me']];
export function responseMode(r, { setMode }) {
  if (!r || !r.on || !r.mode) return null;
  const d = document.createElement('details');
  d.className = 'text-xs ie-ev-mode';
  const s = document.createElement('summary');
  const quiet = (r.mode.never || []).length + Object.keys(r.mode.turn || {}).length;
  s.textContent = 'When I am asked for response and combat cards';
  d.appendChild(s);
  const l = document.createElement('select');
  l.setAttribute('aria-label', s.textContent);
  for (const [v, t] of MODES) {
    const o = document.createElement('option');
    o.value = v; o.textContent = t; o.selected = r.mode.mode === v;
    l.appendChild(o);
  }
  l.addEventListener('change', () => setMode(l.value));
  d.appendChild(l);
  if (quiet) d.append(' ', button('Ask me again about the cards I silenced', 'btn-ghost', () => setMode(l.value)));
  return d;
}

// The moderator: whom a private question waits for, and a way to close it for them.
export function windowForModerator(r, { close }) {
  const w = (r || {}).window;
  if (!w) return null;
  const d = row();
  d.classList.add('ie-ev-now', 'ie-ev-window', 'text-sm');
  const s = document.createElement('span');
  s.innerHTML = `✋ Response cards (${ESC(w.text)}): waiting for ${(w.left || []).map(p => `<strong class="faction-${ESC(p)}">${ESC(who(p))}</strong>`).join(', ')}`;
  const b = button('Nobody answers: go on', 'btn-ghost', close);
  b.title = 'Only you see whom it waits for';
  d.append(s, b);
  return d;
}
