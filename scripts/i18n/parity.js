// The browser's translation of a sample of texts, as JSON: [game, English, Spanish]. The server's Book
// (backend/app/i18n.py) must say the same: backend/tests/test_languages.py compares them.
const fs = require('fs'), path = require('path'), vm = require('vm'), L = require('./lib.js'), m = { exports: {} };
vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../frontend/static/js/i18n.js'), 'utf8'), { module: m });
const FILL = ['France', 'the Ottoman Empire', '3', 'Milan', 'a card', '[SPAIN]'], out = [];
for (const g of ['tm', 'ie']) {
  const b = new m.exports.Book(); ['castle', g, 'cards-' + g].forEach((s, i) => b.add(L.dict('es', s), i ? 1 : 0));
  [...L.source('castle'), ...L.source(g)].filter((k, i) => i % 9 === 0 && !/</.test(k)).forEach((k, i) => {
    const s = (i % 3 ? '' : '🎲 ') + k.replace(/\{(\d+)\}/g, (_, n) => FILL[(+n + i) % 6]) + (i % 5 ? '' : ' (Turn 2)');
    out.push([g, s, b.text(s)]);
  });
}
process.stdout.write(JSON.stringify(out));
