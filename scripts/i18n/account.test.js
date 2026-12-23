// The language on the account (I18N.account in frontend/static/js/i18n.js): a tab that loads the page,
// signs in, and loads it again each time the page asks for it. node --test scripts/i18n/*.test.js
'use strict';
const test = require('node:test'), assert = require('node:assert');
const vm = require('vm'), fs = require('fs'), path = require('path');
const SRC = fs.readFileSync(path.join(__dirname, '../../frontend/static/js/i18n.js'), 'utf8');

// One browser: its storage (`broken`: throws; `forgets`: lost at every load), its tab's window.name, and the accounts.
function browser({ stored = null, mode = null, accounts = {} } = {}) {
  const b = { store: new Map(), name: '', loads: 0, saves: [], page: null, reload: false, failing: false, slow: false };
  if (stored) b.store.set('his_lang', stored);
  const no = () => { if (mode === 'broken') throw new Error('denied'); };
  const localStorage = { getItem: k => { no(); return b.store.has(k) ? b.store.get(k) : null; },
    setItem: (k, v) => { no(); b.store.set(k, String(v)); }, removeItem: k => { no(); b.store.delete(k); } };
  const el = () => ({ classList: { add() {}, remove() {} }, appendChild() {}, style: {} });
  b.lang = () => b.page.I18N.lang;
  b.load = (user) => {
    b.loads++; b.reload = false; if (mode === 'forgets') b.store.clear();
    const timers = [];
    const win = { get name() { return b.name; }, set name(v) { b.name = String(v); }, alert() {}, confirm() {}, prompt() {} };
    const document = { readyState: 'loading', documentElement: el(), head: el(), addEventListener() {}, dispatchEvent() {}, querySelectorAll: () => [], createElement: el };
    vm.runInNewContext(SRC, { window: win, document, localStorage, location: { pathname: '/', reload() { b.reload = true; } },
      setTimeout: f => timers.push(f), CustomEvent: class {}, fetch: () => new Promise(() => {}), console });
    b.page = win; b.tick = () => timers.splice(0).forEach(f => f());
    if (user) b.signIn(user);
  };
  b.signIn = (user) => {
    b.page.I18N.account(user, accounts[user], v => {
      b.saves.push([user, v]);
      if (b.failing) return Promise.reject(new Error('lost'));
      if (!b.slow) accounts[user] = v;
      return b.slow ? new Promise(() => {}) : Promise.resolve();
    });
    b.tick();
  };
  // the page loads again as long as it asks to; more than a few times is a loop
  b.settle = async (user) => { for (let i = 0; b.reload; i++) { assert.ok(i < 5, 'reload loop'); b.load(user); await null; await null; } };
  b.pick = async (v, user) => { b.page.I18N.set(v); b.tick(); await null; await null; await b.settle(user); };
  return b;
}
const start = async (o, user) => { const b = browser(o); b.load(user); await b.settle(user); return b; };

test('an account that never chose leaves the browser as it is', async () => {
  for (const stored of [null, 'en', 'es']) {
    const b = await start({ stored, accounts: { 1: null } }, 1);
    assert.deepEqual([b.loads, b.lang(), b.saves], [1, stored || 'en', []]);
  }
});
test('the account\'s choice is taken with one reload', async () => {
  for (const [stored, saved] of [[null, 'es'], ['es', 'zh'], ['zh', 'en']]) {
    const b = await start({ stored, accounts: { 1: saved } }, 1);
    assert.deepEqual([b.loads, b.lang(), b.saves], [2, saved, []]);
    b.load(1); await b.settle(1); assert.equal(b.loads, 3);
  }
});
test('a language chosen before signing in stays, and goes to an account that never chose', async () => {
  const accounts = { 1: null, 2: 'zh' }, b = await start({ accounts });
  await b.pick('es'); assert.deepEqual([b.loads, b.lang()], [2, 'es']);
  b.signIn(1); await null; await null; await b.settle(1);
  assert.deepEqual([b.loads, b.lang(), accounts[1]], [2, 'es', 'es']);
  b.page.I18N.account(null); b.signIn(2); await b.settle(2);         // another member, who has chosen, on the same browser
  assert.deepEqual([b.loads, b.lang(), accounts], [3, 'zh', { 1: 'es', 2: 'zh' }]);
});
test('a choice whose save is late or lost is not undone by the old one, and is sent again', async () => {
  for (const trouble of ['failing', 'slow']) {
    const accounts = { 1: 'zh', 2: null }, b = await start({ stored: 'zh', accounts }, 1);
    b[trouble] = true; await b.pick('es', 1);
    assert.deepEqual([b.loads, b.lang(), accounts[1]], [2, 'es', 'zh']);
    b[trouble] = false; b.load(1); await null; await null; await b.settle(1);
    assert.deepEqual([b.loads, b.lang(), accounts[1]], [3, 'es', 'es']);
    b.saves.length = 0; b.load(1); assert.deepEqual(b.saves, []);
  }
});
test('one member\'s unsaved choice does not go to another', async () => {
  const accounts = { 1: null, 2: null }, b = await start({ accounts }, 1);
  b.failing = true; await b.pick('es', 1); b.failing = false; b.saves.length = 0;
  b.load(2); await b.settle(2);
  assert.deepEqual([b.saves, accounts[2]], [[], null]);
});
test('no loop where the browser keeps nothing', async () => {
  for (const mode of ['broken', 'forgets']) for (const saved of ['es', 'zh', 'en', null]) {
    const b = await start({ mode, accounts: { 1: saved } }, 1);
    assert.ok(b.loads <= 2, `${mode} ${saved}: ${b.loads}`);
    await b.pick('es', 1); assert.ok(b.loads <= 4, `${mode} ${saved}: ${b.loads}`);
  }
});
