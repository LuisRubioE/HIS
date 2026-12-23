// Which dictionary each source file's texts go to. A game's dictionary is looked up before "castle".
'use strict';
exports.scopeOf = (f) => {
  if (/node_modules|\/tests\/|\/static\/i18n\/|\/js\/i18n\.js$|\/migrations\/|\/email_texts\.py$/.test(f)) return null;
  let m;
  if (/\/js\/tm-(shell|dice)\.js$/.test(f)) return 'castle';       // every game's page uses these two
  if ((m = /^frontend\/castle\/static\/js\/(tm|ie|cos|pip)-/.exec(f))) return m[1];
  if (/^frontend\/castle\//.test(f)) return /\.(js|html)$/.test(f) ? 'castle' : null;
  if (/^frontend\//.test(f)) return /\.(js|html)$/.test(f) ? 'site' : null;
  if ((m = /^backend\/app\/castle\/games\/(tm|ie|cos|pip)\//.exec(f))) return f.endsWith('.py') ? m[1] : null;
  if (/^backend\/app\/castle\/.*\.py$/.test(f)) return 'castle';
  if (/^backend\/app\/.*\.py$/.test(f)) return 'site';
  return null;
};
