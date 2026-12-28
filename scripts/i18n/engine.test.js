// node --test scripts/i18n/*.test.js
'use strict';
const test = require('node:test'), assert = require('node:assert');
const vm = require('vm'), fs = require('fs'), path = require('path');
const m = { exports: {} };
vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/static/js/i18n.js'), 'utf8'), { module: m, Map, Set, WeakMap, RegExp });
const { units } = require('./htmlunits.js');
const { problem } = require('./lib.js');
const book = () => { const b = new m.exports.Book(); b.add({
  'Turn {0}': 'Turno {0}', 'France': 'Francia', 'uncontrolled': 'sin control', 'the port is blockaded': 'el puerto está bloqueado',
  '{0} placed influence in {1}': '{0} colocó influencia en {1}', '{0} card{1} left': 'Queda{1?n|} {0} carta{1?s|}',
  'Now <1>{0}</1> plays <2>{1}</2>': '<2>{1}</2>: juega <1>{0}</1>', '{0} and {1}': '{0} y {1}', 'Pass': 'Pasar', 'Lost {0} CP': '{0} CP perdidos', 'Left {0} cards (in all)': '{0} cartas (en total) fuera',
}, 0); return b; };
test('whole texts, patterns, and what fills them', () => {
  const b = book();
  assert.equal(b.text(' France '), ' Francia ');
  assert.equal(b.text('Turn 4'), 'Turno 4');
  assert.equal(b.text('France placed influence in Morocco'), 'Francia colocó influencia en Morocco');
  assert.equal(b.text('3 cards left'), 'Quedan 3 cartas');
  assert.equal(b.text('1 card left'), 'Queda 1 carta');
  assert.equal(b.text('The port is blockaded.'), 'El puerto está bloqueado.');
  assert.equal(b.text('⚠ Turn 2: uncontrolled · France'), '⚠ Turno 2: sin control · Francia');
  assert.equal(b.text('France and Lost 2 CP'), 'Francia y 2 CP perdidos');
});
test('a small pattern takes a name that is the same in both languages', () => {
  const b = book(); b.add({ 'For {0}': 'Para {0}', 'Portugal': 'Portugal' }, 0);
  assert.equal(b.text('For Portugal'), 'Para Portugal');
  assert.equal(b.text('For nobody knows what'), 'For nobody knows what');
});
test('what a roll is for, without its rule number, or its first part alone', () => {
  const b = book(); b.add({ 'TM 14 field battle: attacker': 'TM 14 batalla campal: atacante', 'TM 13.2 interception into {0}': 'TM 13.2 intercepción en {0}', 'TM 9.1: a card for {0}': 'TM 9.1: una carta para {0}' }, 0);
  assert.equal(b.text('Field battle: attacker'), 'Batalla campal: atacante');
  assert.equal(b.text('Field battle'), 'Batalla campal');
  assert.equal(b.text('Interception into Baza'), 'Intercepción en Baza');
  assert.equal(b.text('A card for France'), 'Una carta para Francia');
});
test('a small pattern does not swallow a sentence', () => {
  const b = book(); b.add({ '{0} option{1}': '{0} {1?opciones|opción}', 'Victory': 'Victoria', 'a major victory for {0}': 'una gran victoria para {0}', '{0}\'s': '{0}' }, 0);
  assert.equal(b.text('Victory: a major victory for France, 2 options'), 'Victoria: una gran victoria para Francia, 2 opciones');
  assert.equal(b.text('Sword and Buckler'), 'Sword and Buckler');
  assert.equal(b.text('France\'s'), 'Francia');
  assert.equal(b.text('France is still and sadly in progress'), 'France is still and sadly in progress');
  assert.equal(b.text('France and Rio Tinto'), 'Francia y Rio Tinto');
});
test('a sentence is cut where its pieces are known, and tags and signs teach their insides', () => {
  const b = new m.exports.Book(); b.add({ 'Pass': 'Pasar', 'It is on — wait': 'Está en curso: espera', '<1>Map</1> <2>— drag {0} to pan</2>': '<1>Mapa</1> <2>— arrastra {0}</2>',
    '⏳ Waiting for {0}': '⏳ Esperando a {0}', 'France': 'Francia' }, 0);
  assert.equal(b.text('Pass: It is on — wait'), 'Pasar: Está en curso: espera');
  assert.equal(b.text('Map'), 'Mapa');
  assert.equal(b.text('— drag it to pan'), '— arrastra it');
  assert.equal(b.text('Waiting for France'), 'Esperando a Francia');
});
test('two holes side by side, a sign, a list, units: the reading that leaves least in English', () => {
  const b = new m.exports.Book(); b.add({ 'added {0} to {1} {2} influence': 'añadió {0} a la influencia {2} de {1}', '{0}\'s': '{0}', 'United Kingdom': 'Reino Unido', 'Neutral': 'Neutral', 'Italy': 'Italia',
    '{0} infl{1}': '{0} infl.{1}', '{0} influence in {1}': 'influencia de {0} en {1}', '{0} and {1}': '{0} y {1}', 'France': 'Francia', '{0}\'s war is under way': 'La guerra de {0} está en curso', 'moved {0} by sea': 'movió por mar {0}',
    'moved {0}': 'movió {0}', 'France squadron': 'Escuadra de Francia' }, 0);
  assert.equal(b.text('added 1 to United Kingdom\'s neutral influence'), 'añadió 1 a la influencia Neutral del Reino Unido');
  assert.equal(b.text('+ France influence in Korea'), '+ Influencia de Francia en Korea');
  assert.equal(b.text('France and Italy'), 'Francia e Italia');
  assert.equal(b.text('CP: France\'s war is under way'), 'CP: La guerra de Francia está en curso');
  assert.equal(b.text('moved France squadron ×2 by sea'), 'movió por mar Escuadra de Francia ×2');
  assert.equal(b.text('Lyon (France)'), 'Lyon (Francia)');
  assert.equal(b.text('2R France + 1M France'), '2R Francia + 1M Francia');
});
test('capitals, and marks round a text with tags', () => {
  const b = book();
  assert.equal(b.text('FRANCE'), 'FRANCIA');
  assert.equal(b.text('✓ France 11'), '✓ Francia 11');
  assert.equal(b.text('💎 Left 2 cards (in all).'), '💎 2 cartas (en total) fuera.');
  assert.equal(b.text('France → Pass'), 'Francia → Pasar');
  assert.equal(b.edges('• Now <1>France</1> plays <2>x</2>.', 0), '• <2>x</2>: juega <1>Francia</1>.');
});
test('the journal: who, then what; "{0} left" takes only its own', () => {
  const b = book(); b.add({ '{0} CP left': 'quedan {0} CP', '{0} left': 'quedan {0}', 'built {0} in {1}': 'construyó {0} en {1}', 'a fort': 'un fuerte', '{0} CP': '{0} CP',
    'die {0}: {1}': 'dado {0}: {1}', 'success': 'éxito', 'in an ocean': 'en un océano', 'no port': 'sin puerto', '{0}\'s capital': 'la capital de {0}', 'United Kingdom': 'Reino Unido' }, 0);
  assert.equal(b.text('🔨 [FRANCE] built a fort in Toledo · 1 CP · 2 CP left'), '🔨 [FRANCIA] construyó un fuerte en Toledo · 1 CP · quedan 2 CP');
  assert.equal(b.text('die 4 +1 (in an ocean) +1 (no port): success'), 'dado 4 +1 (en un océano) +1 (sin puerto): éxito');
  assert.equal(b.text('United Kingdom\'s capital'), 'La capital del Reino Unido');
});
test('what has no translation, and names, stay as they are', () => {
  const b = book(); b.names.add('France Dupont');
  assert.equal(b.text('Something else entirely'), 'Something else entirely');
  assert.equal(b.text('France Dupont'), 'France Dupont');
  assert.equal(b.text('\uE002Pass\uE003'), '\uE002Pass\uE003');
});
test('tags keep the page\'s own numbers when the sentence turns round', () => {
  assert.equal(book().whole('Now <3>France</3> plays <4>x <5>y</5></4>', 0), '<4>x <5>y</5></4>: juega <3>Francia</3>');
});
test('the extractor reads HTML as the page does', () => {
  assert.deepEqual(units('<p class="a">Now <strong>\uE0000\uE001</strong> plays <em>\uE0001\uE001</em></p><button title="Go on">Pass</button>'),
    ['Now <1>{0}</1> plays <2>{1}</2>', 'Go on', 'Pass']);
});
test('a broken translation is refused', () => {
  assert.ok(problem('es', 'Turn {0}', 'Turno')); assert.ok(problem('es', '<1>a</1> b', 'b')); assert.equal(problem('es', 'Turn {0}', 'Turno {0}'), null);
});
test('a long text is quick', () => {
  const b = new m.exports.Book(), d = {}; for (let n = 0; n < 200; n++) d[`{0} moves {1} to {2}, and {3} takes part ${n} of {4}`] = '{0} {1} {2} {3} {4}';
  b.add(d, 0); const t = Date.now(); b.text('France moves an army to Milan, and nobody takes part 7 in it; '.repeat(60)); assert.ok(Date.now() - t < 2000);
});

// 26 Dec 2026: "{0} resource{1}" read this line with half of the bold in each hole, and the page looped for ever on it
test('a hole never takes half of a tag', () => {
  const b = new m.exports.Book(); b.add({ '{0} resource{1}': '{0} recurso{1?s|}', 'played {0} for {1} CP': 'jugó {0} por {1} CP', 'caravan resource': 'recurso de caravana', 'caravan': 'caravana' });
  for (const s of ['played <1>caravan resource</1> for 2 CP', 'he <1>caravan resource</1> x 2'])
    for (const t of [b.edges(s, 0, true), b.edges(s, 0), b.text(s)]) if (t !== null) assert.ok(/<1>[^<]*<\/1>/.test(t), t);
  assert.equal(b.text('played <1>caravan resource</1> for 2 CP'), 'jugó <1>recurso de caravana</1> por 2 CP');
});
// the journal of TM with its real dictionaries: the lines come out whole, with no word left in English or out of place
test('the journal of TM reads whole in Spanish and Chinese', () => {
  const dic = l => { const b = new m.exports.Book(); [['castle', 0], ['tm', 1], ['cards-tm', 1]].forEach(([s, r]) => b.add(JSON.parse(fs.readFileSync(path.join(__dirname, `../../frontend/static/i18n/${l}/${s}.json`))), r)); return b; };
  const es = dic('es'), zh = dic('zh');
  for (const [en, e, z] of [
    ['📰 The impulse of [SPAIN]\'s Headline is over', '📰 Terminó el impulso del evento cabecera de [ESPAÑA]', '📰 [西班牙]的头条行动轮已结束'],
    ['Portugal stays outside to fight', null, null], ['Spain charges with its cavalry', null, null], ['Spain does not charge', null, null],
    ['6+5 + leader 2 +1 cavalry = 14: succeeds', '6+5 + líder 2 +1 por caballería = 14: lo logra', '6+5 + 领袖 2 + 骑兵 1 = 14：成功'],
    ['Fez arrives', 'Fez llega', '非斯 Fez 抵达'],
    ['Aragon regular in Zaragoza', 'Aragón: regular en Zaragoza', 'Zaragoza 的阿拉贡正规军'],
    ['2 Castile militia', '2 milicias de Castilla', '2 个卡斯蒂利亚民兵'], ['1 Nasrids cavalry', '1 caballería nazarí', '1 个奈斯尔王朝骑兵'],
    ['The defender wins (2 hits to 2: a tie goes to the defender)', 'El defensor gana (impactos: 2 a 2; el empate favorece al defensor)', '防守方获胜（命中 2 比 2：平手时防守方获胜）'],
  ]) {
    if (e) { assert.equal(es.text(en), e); assert.equal(zh.text(en), z); }
    else for (const b of [es, zh]) { b.text(en); assert.equal(/\b(stays|outside|charges?|with|does|cavalry)\b/.test(b.text(en)), false, b.text(en)); }
  }
});
