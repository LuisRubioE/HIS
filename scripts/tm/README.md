# Tanto Monta map data

Inputs live outside the repo: `map.jpg` (5595×3649, the final board, identical
to "complete art TM-NEW/map.jpg") and `buildFile.xml`, both inside the
unofficial Vassal module `TM 4-1.vmod`. Run every script with `python -I`.

1. `tm_vassal_parse.py buildFile.xml data/tm-vassal.json`
   Space centres (pixel coordinates on map.jpg) and the module's zones.
2. `tm_anchors.py map.jpg data/tm-anchors-raw.json`
   Port anchors by template matching.
3. `tm_seas.py data/tm-vassal.json map.jpg data/tm-anchors-raw.json data/tm-seas.json /tmp/tmsea data/tm-anchor-overrides.json`
   Adds the six spaces the module lacks (Sardinia and Sicily), segments the
   nine sea zones, the Canary box and the ten ocean zones along the blue and
   red dividers, gives every anchor its port and sea, derives zone adjacency
   and writes control overlays.

`data/tm-anchor-overrides.json` holds anchors checked by eye: the ones whose
nearest space is not their port, and the close calls confirmed as correct.
4. Land connections: `data/tm-connections.json` (space centres, radii and the
   connection list, `road` = solid line 1 CP, `pass` = dashed line 2 CP).
   Built from two independent detectors, `tm_connections.py` (cheapest route
   over ink between nearby spaces) and `tm_strands.py` (follows the drawn
   strokes with the tokens cut out), then every disagreement and every
   region checked by eye against the art (`tm_conn_*.py` draw the review
   sheets). Tunis has no land connection on the board: it is reached by sea.

## Cards in Spanish and in Chinese

`cards_i18n/build.py es|zh` makes `frontend/castle/static/img/tm-cards/es/TM-013…131.webp` and `zh/TM-001…131.webp` from the English pictures: it keeps the
art, the shield and the number, puts the clean parchment back under every printed word, and sets the text of the
site's dictionary in EB Garamond, the Chinese in Noto Serif SC (`render.js`, Playwright). `marks_es.json` and `marks_zh.json` holds what the dictionary cannot say: the phrases
in italics, forced line breaks, the captions and the words of cards 63 to 65 and 131, which the catalogue does not carry.
Run it again after changing a card's words: `python scripts/tm/cards_i18n/build.py zh 74 103` for some, no number for all.
For Chinese, first `npm i @fontsource/noto-serif-sc` somewhere and `CARD_FONTS=…/node_modules/@fontsource`; `made_zh.json` keeps the
mark of the words each picture was made with, and a test says which ones are old.
Cards 1 to 12 in Spanish are the author's own pictures: never made here.
