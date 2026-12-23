# Languages: Spanish and Simplified Chinese

English is the source. The server, the journal, the rules and the tests speak it; nothing a game stores is ever translated.
`frontend/static/js/i18n.js` replaces what the page shows with its translation as it is drawn, for the hub and CASTLE. In
English it does nothing. A text with no translation is shown in English.

- `source/<scope>.json`: the English texts in the code (made by `extract.js`; not to be edited).
- `frontend/static/i18n/<es|zh>/<scope>.json`: English text → translation. Scopes: `site`, `castle`, one for each game and
  one for each game's cards.
- `GLOSSARY.md`: the terms and the style of each language.

## When the English changes
```sh
npm install -g typescript                                    # once: extract.js reads JavaScript with it
node scripts/i18n/extract.js                                 # the texts in the code
node scripts/i18n/check.js                                   # what is missing, what is broken
node scripts/i18n/chunk.js es /tmp/es castle                 # the missing ones, as "<id>\t<English>"
# translate /tmp/es/castle.01.en.tsv into /tmp/es/castle.01.es.tsv, "<id>\t<translation>"
node scripts/i18n/merge.js es /tmp/es
```
Then raise `VERSION` in `i18n.js` and its `?v=` in both `index.html`.

## The format of a text
- `{0}`, `{1}`: what the code puts there. All must appear in the translation, in any order. What fills them is translated too.
- `{1?a|b}`: `a` when `{1}` is not empty, else `b`. For English plurals: `{0} card{1}` → `{0} carta{1?s|}`; Chinese: `{0} 张牌{1?|}`.
- `<1>…</1>`, `<2/>`: bold, a link, an icon. The same tags must appear; the sentence round them may turn.

## The account, the notifications and the emails
- The choice is kept on the account (`users.lang_pref`, empty until chosen); `I18N.account` in `i18n.js` joins it with the
  browser's (`account.test.js`: no save lost in the reload, no reload loop).
- `backend/app/i18n.py` follows the same rules as `Book` in `i18n.js`, for the push notifications: change the two together.
- The two emails to members have their own small tables in `backend/app/email_texts.py`. The admin's emails are in English.
