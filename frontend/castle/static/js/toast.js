// Short messages that do not stop the page (the owner, 21 Dec 2026: the browser's alert()
// boxes block everything until clicked). Errors stay longer and can be closed; a message
// repeated while it shows is not stacked twice. Screen readers hear them (aria-live).
let host = null;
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

export function toast(message, kind = 'info') {
  const text = String(message ?? '');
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
  while (box.children.length > 4) box.firstElementChild.remove();
}
