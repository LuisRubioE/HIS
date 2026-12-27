// Imperial Elegy, phase IE-6: the choices the End Phase (and a stability loss) leaves to
// a player or the moderator (backend games/ie/end_steps.py, end_db.py): a port among the
// nearest ones, the armies over the manpower, where displaced units go, the flag of a new
// minor, Austria's Unstable Situation, Metternich's Legacy. The server lists them in the
// sequence's pending list with their options and default; this form only sends the picks
// back (POST /ie/action "end_choice") and the server judges them (P1).
//
// A player sees its own choices; the moderator sees all of them and answers for anyone (P9).

const ESC = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const CAP = (s) => (s === 'uk' ? 'UK' : String(s || '').charAt(0).toUpperCase() + String(s || '').slice(1));
const POWERS = ['germany', 'uk', 'france', 'austria', 'russia', 'ottoman'];

let _n = 0;

// The block of open choices for this viewer, or null. answer(faction, args) posts one.
// cards: {choice id: [{id, name, nid, cp}]}, the hand's cards an event asks for (ie/impulse/menu).
export function endChoicesBlock(seq, { faction, isModerator, answer, cards = {} }) {
  // a war's own choices are the war panel's (ie-war.js): they may carry a card from the hand
  const all = (((seq || {}).seq || {}).pending || []).filter(p => p.what === 'choice' && !String(p.kind || '').startsWith('war_'));
  const mine = all.filter(c => isModerator || (faction && c.who === faction));
  if (!mine.length) return null;
  const box = document.createElement('div');
  box.className = 'ie-end-choices';
  box.style.cssText = 'margin:.5rem 0;padding:.5rem;border:1px solid #c9a227;border-radius:6px;background:rgba(201,162,39,.08)';
  const t = document.createElement('div');
  t.className = 'text-sm';
  t.innerHTML = `<strong>To choose (${mine.length})</strong>`;
  box.appendChild(t);
  for (const c of mine) box.appendChild(_form(c, { faction, isModerator, answer, hand: cards[c.id] }));
  return box;
}

const MANY = 7;            // more options than this: a list to open, not a wall of buttons

function _form(c, { faction, isModerator, answer, hand }) {
  const f = document.createElement('form');
  f.className = 'ie-end-choice text-sm';
  f.dataset.choice = c.id;
  f.style.cssText = 'margin:.4rem 0;padding-top:.3rem;border-top:1px dashed rgba(0,0,0,.15)';
  const pick = Number(c.pick || 1);
  const head = document.createElement('div');
  head.innerHTML = (isModerator && c.who !== faction ? `<span class="faction-${ESC(c.who)}">${ESC(CAP(c.who === 'moderator' ? 'Moderator' : c.who))}</span>: ` : '')
    + `${ESC(c.msg)} <span class="text-muted">(${ESC(c.rule)}${pick > 1 ? `; choose ${pick}` : ''})</span>`;
  f.appendChild(head);
  const name = `ie-end-${++_n}`;
  const def = new Set(c.default || []);
  const many = pick === 1 && (c.options || []).length > MANY;
  if (many) {
    const s = document.createElement('select');
    s.setAttribute('aria-label', c.msg);
    for (const o of c.options) {
      const e = document.createElement('option');
      e.value = o.id; e.textContent = o.label; e.selected = def.has(o.id);
      s.appendChild(e);
    }
    f.appendChild(s);
  } else for (const o of c.options || []) {
    const l = document.createElement('label');
    l.style.cssText = 'display:inline-flex;align-items:center;gap:.25rem;margin:.15rem .6rem .15rem 0';
    const i = document.createElement('input');
    i.type = pick > 1 ? 'checkbox' : 'radio';
    i.name = name;
    i.value = o.id;
    i.checked = def.has(o.id);
    l.append(i, document.createTextNode(o.label));
    f.appendChild(l);
  }
  let card = null;
  if (c.card) {              // a card of the hand (the event names no card: the choice is private)
    card = document.createElement('select');
    card.className = 'ie-end-card';
    card.setAttribute('aria-label', 'The card');
    for (const x of hand || []) {
      const e = document.createElement('option');
      e.value = x.id; e.textContent = `${x.name} (${x.nid}${x.cp ? `, ${x.cp} CP` : ''})`;
      card.appendChild(e);
    }
    const on = () => { card.hidden = ![...f.querySelectorAll('input:checked')].some(i => i.value === 'card'); };
    f.appendChild(card);
    if (!(hand || []).length) {        // asked all the same: that nobody was asked would tell the table
      const c1 = f.querySelector('input[value="card"]');
      if (c1) { c1.disabled = true; c1.checked = false; c1.parentElement.title = 'You hold no card for this'; c1.parentElement.classList.add('text-muted'); }
    }
    f.addEventListener('change', on);
    on();
  }
  const b = document.createElement('button');
  b.type = 'submit';
  b.className = 'btn-primary btn-sm';
  b.textContent = 'Confirm';
  b.style.marginLeft = '.4rem';
  f.appendChild(b);
  f.addEventListener('submit', (ev) => {
    ev.preventDefault();
    const picks = many ? [f.querySelector('select').value] : [...f.querySelectorAll('input:checked')].map(i => i.value);
    // the moderator acts through a power's seat (P9): the choice's own, or any for its own choices
    const as = POWERS.includes(c.who) ? c.who : (POWERS.includes(faction) ? faction : POWERS[0]);
    answer(as, { id: c.id, picks, ...(card && picks.includes('card') ? { card: Number(card.value) } : {}) });
  });
  return f;
}
