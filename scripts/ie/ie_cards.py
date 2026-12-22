"""Imperial Elegy: the card pictures, from the official Vassal module.

    python -I scripts/ie/ie_cards.py VMOD_DIR REPO

VMOD_DIR is the unpacked module (ie110b4.vmod, 1.1.0-b4: the same card art as
1.0.0). Writes frontend/castle/static/img/ie-cards/IE-NNN.webp (as img/tm-cards
does for TM) and scripts/ie/data/ie-card-images.json, the mapping that
backend/tests/test_ie_card_images.py checks.

How a picture is matched to a card of the catalogue (backend/tests/data_ie_catalog.json):

  action cards  IE-013 ... IE-112  "Action Card N_result.jpg", N the printed number;
                the module's piece with that picture must carry the card's name
                (normalised; NAME_FIX lists the module's misspellings)
  home cards    IE-001 ... IE-012  "Home Card N XX.png", N the printed number,
                XX the owner, both checked against the catalogue
  National Goals IE-2NN            "Card XX Objective NN.png", the number and the
                owner checked; the module names these pieces by number only, so
                the names were read off the pictures (VISUAL below)
  Great War     IE-3NN             "Great War Card N.png", N = NN; names read off
                the pictures (VISUAL)

A card without a picture in the module is listed in MISSING with the reason,
never matched by guess. The script stops on any other mismatch.
"""
import json, os, re, sys, unicodedata
import xml.etree.ElementTree as ET
from PIL import Image

VMOD, REPO = sys.argv[1], sys.argv[2]
IMG = os.path.join(VMOD, 'images')
OUT = os.path.join(REPO, 'frontend', 'castle', 'static', 'img', 'ie-cards')
MAP = os.path.join(REPO, 'scripts', 'ie', 'data', 'ie-card-images.json')
CATALOG = json.load(open(os.path.join(REPO, 'backend', 'tests', 'data_ie_catalog.json'), encoding='utf-8'))['cards']
QUALITY = 85                   # the art is 247x385 (TM's is 407x568): kept at its size, not blown up

POWER = {'GE': 'germany', 'UK': 'uk', 'FR': 'france', 'AU': 'austria', 'RU': 'russia', 'OT': 'ottoman'}
# the module's piece name -> the card's printed name (checked on the picture)
NAME_FIX = {
    'power projection': 'influence of sea power',   # the 1.1 piece keeps an old title; the art reads "The Influence of Sea Power"
    'power keg': 'powder keg',
    'dreadnaught': 'dreadnought',
    'prussian military tradidtion': 'prussian military tradition',
    'city of lights': 'city of light',
}
MISSING = {
    'IE-082': 'The module has no picture for Wilhelm II (card 82): its piece reuses "Action Card 81_result.jpg", '
              'which is Conquest of Central Asia. Shown with the catalogue text.',
    'IE-222': 'The module has no "Card FR Objective 22.png" (France\'s Peace in Our Time). Shown with the catalogue text.',
}
VISUAL = 'number and owner from the file name; name read off the picture (the module names the piece by number only)'


def norm(s):
    s = unicodedata.normalize('NFKD', s.replace('’', "'")).encode('ascii', 'ignore').decode().lower()
    s = re.sub(r"[^a-z0-9 ]+", ' ', s)
    s = re.sub(r'\s+', ' ', s).strip()
    s = re.sub(r'^the ', '', s)
    return NAME_FIX.get(s, s)


def pieces():
    """{picture: [piece names]} of the module's card slots"""
    out = {}
    for e in ET.parse(os.path.join(VMOD, 'buildFile.xml')).getroot().iter():
        if e.tag.split('.')[-1] not in ('CardSlot', 'PieceSlot'):
            continue
        m = re.search(r'piece;;;([^;]*);', e.text or '')
        if m:
            out.setdefault(m.group(1), []).append(e.attrib.get('entryName', ''))
    return out


def main():
    slots = pieces()
    files = set(os.listdir(IMG))
    os.makedirs(OUT, exist_ok=True)
    rows, problems = {}, []
    for c in CATALOG:
        nid, n = c['card_natural_id'], int(c['card_natural_id'][3:])
        if nid in MISSING:
            continue
        if c['deck_type'] == 'main' and c['card_type'] == 'home':
            want = [f for f in files if re.fullmatch(r'Home Card %d ([A-Z]{2})\.png' % n, f)]
            if len(want) != 1:
                problems.append(f'{nid}: {len(want)} home pictures'); continue
            pic = want[0]
            if POWER[pic.split()[-1][:2]] != c['home_card_faction']:
                problems.append(f'{nid}: {pic} is not {c["home_card_faction"]}\'s')
            how = 'printed number, owner and the piece name'
        elif c['deck_type'] == 'main':
            pic = 'Action Card %d_result.jpg' % n
            how = 'printed number and the piece name'
        elif c['deck_type'] == 'ng':
            want = [f for f in files if re.fullmatch(r'Card ([A-Z]{2}) Objective %d\.png' % (n - 200), f)]
            if len(want) != 1:
                problems.append(f'{nid}: {len(want)} objective pictures'); continue
            pic = want[0]
            if POWER[pic.split()[1]] != c['home_card_faction']:
                problems.append(f'{nid}: {pic} is not {c["home_card_faction"]}\'s')
            how = VISUAL
        elif c['deck_type'] == 'gw':
            pic = 'Great War Card %d.png' % (n - 300)
            how = VISUAL
        else:
            problems.append(f'{nid}: deck {c["deck_type"]}?'); continue
        if pic not in files:
            problems.append(f'{nid}: no {pic}'); continue
        names = slots.get(pic, [])
        piece = names[0] if len(set(names)) == 1 else None
        if how != VISUAL:
            # Conquest of Central Asia's picture is also (wrongly) Wilhelm II's piece: one name must match
            hit = sorted({x for x in names if norm(x) == norm(c['name'])})
            if len(hit) != 1:
                problems.append(f'{nid} {c["name"]!r}: {pic} is the piece(s) {names}'); continue
            piece = hit[0]
        rows[nid] = {'name': c['name'], 'vassal_image': pic, 'vassal_piece': piece, 'matched_by': how}
        im = Image.open(os.path.join(IMG, pic)).convert('RGB')
        im.save(os.path.join(OUT, nid + '.webp'), 'WEBP', quality=QUALITY, method=6)
    if problems:
        sys.exit('\n'.join(problems))
    json.dump({'_source': 'Imperial Elegy Vassal module ie110b4.vmod (1.1.0-b4), images/ and buildFile.xml; '
                          'written by scripts/ie/ie_cards.py',
               'cards': rows, 'missing': MISSING,
               'recreated': json.load(open(MAP, encoding='utf-8')).get('recreated', {}) if os.path.exists(MAP) else {}}, open(MAP, 'w', encoding='utf-8'), indent=1, ensure_ascii=False)
    print(f'{len(rows)} pictures, {len(MISSING)} missing, of {len(CATALOG)} cards')


main()
