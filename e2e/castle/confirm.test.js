// The confirm step (frontend/castle/static/js/confirm-step.js): which writes are asked for first.
//   node --test confirm.test.js
'use strict';
const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const JS = path.join(__dirname, '../../frontend/castle/static/js');
const load = () => import(`data:text/javascript;base64,${Buffer.from(fs.readFileSync(path.join(JS, 'confirm-step.js'), 'utf8')).toString('base64')}`);

test('one click with no way back is asked for; a form or what can be taken back only by who wants all', async () => {
  const { bindingLevel: L } = await load();
  const g = (p, b, t = 'tm') => L('POST', `/games/7/${p}?faction=spain`, b, t);
  assert.equal(g('cards/12/play', { play_type: 'event' }), 'once');
  assert.equal(g('cards/12/play', { play_type: 'ops' }), 'all');            // TM: taken back while nothing else happened
  assert.equal(g('cards/12/play', { play_type: 'ops' }, 'ie'), 'once');
  assert.equal(g('tm/engagement', { action: 'charge' }), 'once');
  assert.equal(g('tm/engagement', { action: 'losses' }), 'all');
  assert.equal(g('tm/move', {}), 'once');
  assert.equal(g('tm/actions', { action: 'recruit' }), 'all');
  assert.equal(g('diplomacy/proposals/3/respond', { accept: true }), 'once');
  // TM's two passes: their own dialog asks which; that for the phase can be taken back (audit 3, NOV-9)
  assert.equal(g('end-turn'), 'all');
  assert.equal(L('POST', '/games/7/end-turn?faction=spain&once=true', null, 'tm'), 'all');
  assert.equal(g('end-turn', null, 'vq'), 'once');
});

test('what is no decision is never asked for', async () => {
  const { bindingLevel: L } = await load();
  for (const p of ['message', 'dice', 'presence', 'live-ticket', 'my-table', 'variables', 'actions', 'tm/plan', 'tm/actions/undo', 'tm/window-config', 'tm/battle-orders', 'tm/response-config', 'tm/toggle/x', 'moderator/undo'])
    assert.equal(L('POST', `/games/7/${p}`, {}, 'tm'), null, p);
  assert.equal(L('GET', '/games/7/tm/move', null, 'tm'), null);
  assert.equal(L('PATCH', '/games/7/variables', {}, 'tm'), null);
  assert.equal(L('POST', '/games/7/tm/pilot', {}, 'tm'), null);                  // changed whenever its player likes
});

test('every write of a game in the API client is known: a decision, or listed here as none', async () => {
  const { bindingLevel: L } = await load();
  const src = fs.readFileSync(path.join(JS, 'castle-api.js'), 'utf8');
  const NONE = /^(live-ticket|presence|remind|actions|moderator.*|rulers\/.*|variables|message|dice|start|draw|advance-turn|unpass|active-events\/.*|rename|admin\/.*|mod\/.*|hre-preference.*|board\/add-treasure|cards\/N\/(retrieve|return-to-deck|take-to-hand)|diplomacy\/(negotiation|mod-add)|pip\/(deal-.*|turn1\/(civitate|announce|close-diplo|macedonian\/tiebreak)|conclave\/set-dice|chivalry\/start|edicts\/(start|cancel|play-current|discard-current))|tm\/(plan|toggle\/.*|window-config|battle-orders|response-config|actions\/undo|pilot|combat|resources\/by-hand|victory\/revert|nasrid-evacuation|apply-forced-events|headlines\/(skip|admin-tradeoff)|foreign-war\/deploy|colonies\/x\/(owner|refill))|ie\/(detonate-war|ng\/draw|industrialize|alliance-resolution|naval-battle\/cancel|land-battle\/cancel|effects|combat-tech|end-phase-steps|vp\/apply|seq\/switch|auto-industrialization|chain\/clear)|cos\/(board|treasury|dice|nobles|timer|vp|relations))$/;
  const paths = [...src.matchAll(/'POST', `\/games\/\$\{\w+\}\/([^`]*)`/g)].map(m => m[1].replace(/\$\{q\}$|\$\{_fq\(faction\)\}$|\?.*$/g, '')
    .replace(/\$\{(instanceId|proposalId)\}/g, 'N').replace(/\$\{\w+(\([^)]*\))?\}/g, 'x'));
  assert.ok(paths.length > 120, `${paths.length} writes read`);
  const unknown = [...new Set(paths)].filter(p => !NONE.test(p) && !L('POST', `/games/7/${p.replace(/N/g, '5')}`, { play_type: 'event' }, 'tm'));
  assert.deepEqual(unknown, []);
});
