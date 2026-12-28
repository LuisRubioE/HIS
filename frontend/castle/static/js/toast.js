// Short messages that do not stop the page (the owner, 21 Dec 2026: the browser's alert()
// boxes block everything until clicked). Errors stay longer and can be closed; a message
// repeated while it shows is not stacked twice. Screen readers hear them (aria-live).
let host = null;
// The order whose answer never came may have been done (audit 4, PAGEC-1): nothing said with it ("Not done: …") stands
export const LOST = 'The connection failed before the answer came: this may have been done or not. The page is reading the game again; look at it before you repeat the order.';
export const onlyLost = (text) => String(text ?? '').includes(LOST) ? LOST : text;
function ensureHost() {
  if (host && document.body.contains(host)) return host;
  host = document.querySelector('.castle-toasts');
  if (host) return host;
  host = document.createElement('div');
  host.className = 'castle-toasts';
  host.setAttribute('aria-live', 'polite');
  document.body.appendChild(host);
  return host;
}

// One message that stays until what it says is over: a change of the game the page has not drawn yet
// (castle-app.js _held). No text: it goes away.
export function stayingToast(id, message, label, onClick) {
  const old = document.querySelector(`.castle-toast[data-stay="${id}"]`);
  if (!message) { old?.remove(); return; }
  const t = document.createElement('div');
  t.className = 'castle-toast'; t.classList.add('is-notice'); t.dataset.stay = id; t.setAttribute('role', 'status');
  const p = document.createElement('div');
  p.className = 'castle-toast-text';
  message.split('\n').forEach((line, i) => { const x = document.createElement(i ? 'strong' : 'span'); x.style.display = 'block'; x.textContent = line; p.appendChild(x); });
  const b = document.createElement('button');
  b.type = 'button'; b.className = 'btn-primary btn-sm'; b.textContent = label;
  b.addEventListener('click', () => { t.remove(); onClick(); });
  t.append(p, b);
  if (old) old.replaceWith(t); else ensureHost().prepend(t);
}

export function toast(message, kind = 'info') {
  const text = String(onlyLost(message) ?? '');
  if (!text) return;
  if (typeof document === 'undefined' || !document.body) { console.log(text); return; }
  const box = ensureHost();
  const same = [...box.children].find(n => n.dataset.text === text);
  if (same) same.remove();
  // 'notice' is what an alert() said: a refusal or a result, read at leisure
  const isErr = kind === 'error', long = kind !== 'info';
  const t = document.createElement('div');
  t.className = `castle-toast${isErr ? ' is-error' : kind === 'notice' ? ' is-notice' : ''}`;
  t.dataset.text = text;
  t.setAttribute('role', long ? 'alert' : 'status');
  const p = document.createElement('div');
  p.className = 'castle-toast-text';
  p.textContent = text;
  const x = document.createElement('button');
  x.type = 'button'; x.className = 'castle-toast-x'; x.setAttribute('aria-label', 'Close'); x.textContent = '×';
  t.append(p, x);
  box.appendChild(t);
  const close = () => { t.classList.add('is-out'); setTimeout(() => t.remove(), 250); };
  x.addEventListener('click', close);
  const ms = Math.min(15000, (long ? 7000 : 3500) + text.length * 40);
  let timer = setTimeout(close, ms);
  t.addEventListener('mouseenter', () => clearTimeout(timer));
  t.addEventListener('mouseleave', () => { timer = setTimeout(close, 2500); });
  while (box.children.length > 4) box.querySelector(':scope > :not([data-stay])').remove();
}
