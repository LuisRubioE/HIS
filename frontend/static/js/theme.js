// Colour scheme for the hub and CASTLE, applied before the first paint.
// The choice ("auto", "light" or "dark") is kept on the player's account and
// mirrored here in localStorage so the page opens in the right colours; "auto"
// follows the device and changes with it. Boards and maps ignore it.
(function () {
  var KEY = 'his_theme';
  var mq = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;

  function pref() {
    try {
      var v = localStorage.getItem(KEY);
      return v === 'light' || v === 'dark' ? v : 'auto';
    } catch (e) { return 'auto'; }
  }

  function apply(p) {
    var dark = p === 'dark' || (p === 'auto' && !!(mq && mq.matches));
    var root = document.documentElement;
    root.setAttribute('data-theme', dark ? 'dark' : 'light');
    root.setAttribute('data-theme-pref', p);
    root.style.colorScheme = dark ? 'dark' : 'light';
  }

  function set(p, quiet) {
    p = p === 'light' || p === 'dark' ? p : 'auto';
    try { localStorage.setItem(KEY, p); } catch (e) { /* private mode: this page only */ }
    apply(p);
    if (!quiet) document.dispatchEvent(new CustomEvent('his-theme', { detail: p }));
  }

  apply(pref());
  if (mq) {
    var onChange = function () { if (pref() === 'auto') apply('auto'); };
    if (mq.addEventListener) mq.addEventListener('change', onChange);
    else if (mq.addListener) mq.addListener(onChange);
  }

  window.HISTheme = {
    get: pref,
    set: set,
    // adopt the account's choice after sign-in, without echoing it back
    sync: function (p) { if (p && p !== pref()) set(p, true); },
  };
})();
