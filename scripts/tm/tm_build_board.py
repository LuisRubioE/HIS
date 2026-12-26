# Tanto Monta: build everything the CASTLE map needs from the board art and
# the unofficial Vassal module (TM 4.1), plus the 1470 scenario from the final
# Scenario Book.
#
#   frontend/castle/static/img/tm-board.webp, tm-board-sm.webp   the map
#   frontend/castle/static/img/tm/*.webp                          counter art
#   frontend/castle/static/data/tm-board.json                     board, counter
#                                                                 catalogue, setup
#
# usage: tm_build_board.py <extracted vmod dir> <repo root>
# (the vmod dir holds buildFile.xml and images/; data/ jsons come from the
#  other scripts in this folder)
import sys, os, re, json, unicodedata
import numpy as np
from PIL import Image

Image.MAX_IMAGE_PIXELS = None
VMOD, REPO = sys.argv[1], sys.argv[2]
IMG = os.path.join(VMOD, 'images')
DATA = os.path.join(REPO, 'scripts', 'tm', 'data')
OUT_IMG = os.path.join(REPO, 'frontend', 'castle', 'static', 'img')
OUT_CTR = os.path.join(OUT_IMG, 'tm')
OUT_JSON = os.path.join(REPO, 'frontend', 'castle', 'static', 'data', 'tm-board.json')
os.makedirs(OUT_CTR, exist_ok=True)

conn = json.load(open(os.path.join(DATA, 'tm-connections.json')))
seas = json.load(open(os.path.join(DATA, 'tm-seas.json')))
vassal = json.load(open(os.path.join(DATA, 'tm-vassal.json')))['Map']


def slug(s):
    s = unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode()
    return re.sub(r'[^a-z0-9]+', '_', s.lower()).strip('_')


# ---------------------------------------------------------------- powers
# Colours sampled from the board's own space tokens.
POWERS = {
    'castile':      {'name': 'Castile',          'player': 'spain',    'color': '#c9a24a'},
    'aragon':       {'name': 'Aragon',           'player': 'spain',    'color': '#b5544a'},
    'spain':        {'name': 'Spain',            'player': 'spain',    'color': '#c27a48'},
    'portugal':     {'name': 'Portugal',         'player': 'portugal', 'color': '#8f3d5e'},
    'beltranejos':  {'name': 'Beltranejos',      'player': 'portugal', 'color': '#5fa595'},
    'france':       {'name': 'France',           'player': 'france',   'color': '#2a7da3'},
    'catalonia':    {'name': 'Catalonia',        'player': 'france',   'color': '#d9cfbd'},
    'north_africa': {'name': 'North Africa',     'player': 'muslim',   'color': '#3f9a50'},
    'nasrid':       {'name': 'Nasrids',          'player': 'muslim',   'color': '#4f6a37'},
    'ottoman':      {'name': 'Ottomans',         'player': 'muslim',   'color': '#7a2a2a'},
    'papacy':       {'name': 'Papacy',           'player': None,       'color': '#77568a'},
    'navarre':      {'name': 'Navarre',          'player': None,       'color': '#3b3a37'},
    'venice':       {'name': 'Venice',           'player': None,       'color': '#b8622c'},
    'genoa':        {'name': 'Genoa',            'player': None,       'color': '#c98a9a'},
    'florence':     {'name': 'Florence',         'player': None,       'color': '#6f8fbf'},
    'naples':       {'name': 'Naples',           'player': None,       'color': '#6b4a35'},
    'independent':  {'name': 'Independent',      'player': None,       'color': '#8a857a'},
    'ragusa':       {'name': 'Ragusa',           'player': None,       'color': '#8a857a'},
    'tunis':        {'name': 'Tunis-Djerba',     'player': None,       'color': '#8a857a'},
    'guanche':      {'name': 'Guanches',         'player': None,       'color': '#8a857a'},
    'morisco':      {'name': 'Moriscos',         'player': None,       'color': '#4f6a37'},
    'tribal':       {'name': 'Tribal insurgents', 'player': None,      'color': '#8a857a'},
}

# ---------------------------------------------------------------- counter art
def save_art(src, name, size=96):
    """Copy one module image to the site as a small webp; returns its file name."""
    p = os.path.join(IMG, src)
    if not os.path.exists(p):      # art the module only has as SVG, rendered once into scripts/tm/assets
        p = os.path.join(REPO, 'scripts', 'tm', 'assets', src)
    if not os.path.exists(p):
        raise SystemExit(f'missing art: {src}')
    im = Image.open(p).convert('RGBA')
    im.thumbnail((size, size), Image.LANCZOS)
    fn = slug(os.path.splitext(name)[0]) + '.webp'
    im.save(os.path.join(OUT_CTR, fn), 'WEBP', quality=88, method=6)
    return fn


def blackness(src):
    a = np.asarray(Image.open(os.path.join(IMG, src)).convert('RGBA').resize((110, 110))).astype(int)
    c = a[30:85, 30:80]
    return float(((c[..., :3].max(2) < 45) & (c[..., 3] > 200)).mean())


# The force pool, read off the module's 'Forces' board. Each entry: one kind of
# physical counter. Infantry counters are a regular on one face and a militia on
# the other, same value; cavalry, siege artillery and minor regulars carry a
# different value on each face.
#   (power, unit, count, [(image, value, face), ...])
INF = [  # power, module piece name -> counts come from the module
    ('castile', 'Spain 1', 1), ('castile', 'Spain 2', 2), ('castile', 'Spain 4', 4), ('castile', 'Spain 6', 6),
    ('aragon', 'Spain 1A', 1), ('aragon', 'Spain 2 A', 2), ('aragon', 'Spain 4A', 4), ('aragon', 'Spain 6a', 6),
    ('portugal', 'Portuguese 1', 1), ('portugal', 'Portuguese 2', 2), ('portugal', 'Portuguese 4', 4), ('portugal', 'Portuguese 6', 6),
    ('beltranejos', 'Beltranejos 1', 1), ('beltranejos', 'Beltranejos  2', 2), ('beltranejos', 'Beltranejos 4', 4),
    ('france', 'France 1', 1), ('france', 'France 2', 2), ('france', 'France 4', 4), ('france', 'France 6', 6),
    ('catalonia', 'Principality  1', 1), ('catalonia', 'Principality 2', 2), ('catalonia', 'Principality 4', 4), ('catalonia', 'Principality 6', 6),
    ('north_africa', 'N African 1', 1), ('north_africa', 'N African 2', 2), ('north_africa', 'N African 4', 4), ('north_africa', 'N African 6', 6),
    ('nasrid', 'Nasrid 1', 1), ('nasrid', 'Nasrid 2', 2), ('nasrid', 'Nasrid 4', 4), ('nasrid', 'Nasrid  6', 6),
]
# two-faced counters: (power, unit, piece name, {image: value})
TWO = [
    ('castile', 'cav', 'Spain Cav 1', {'33 cav sp 1.png': 1, '45.png': 2}),
    ('aragon', 'cav', 'Spain Cav 1 A', {'23 cav a 2.png': 2, '34 cav a.png': 1}),
    ('aragon', 'cav', 'Spain Cav 1 4', {'24 cav a 4.png': 4, '34 cav a.png': 1}),
    ('portugal', 'cav', 'Portuguese Cav 1', {'23 cav 2 port.png': 2, '37 port cab1.png': 1}),
    ('portugal', 'cav', 'Portuguese Cav 1-4', {'24 cav 4 port.png': 4, '37 port cab1.png': 1}),
    ('beltranejos', 'cav', 'Beltranejos Cav 1', {'35 cav belt 2.png': 2, '27 belt cab1.png': 1}),
    ('beltranejos', 'cav', 'Beltranejos Cav 1-4', {'36 belt cav 4.png': 4, '27 belt cab1.png': 1}),
    ('france', 'cav', 'France Cav', {'18 frn cav 2.png': 2, '27 frn cav 1.png': 1}),
    ('france', 'cav', 'France Cav 1-4', {'19 frn cav 4.png': 4, '27 frn cav 1.png': 1}),
    ('catalonia', 'cav', 'Principality Cavalry', {'30 prin cav 2.png': 2, '32 cat cab1.png': 1}),
    ('catalonia', 'cav', 'Principality Cavalry 1-4', {'31 prin cav 4.png': 4, '32 cat cab1.png': 1}),
    ('north_africa', 'cav', 'N African Cav', {'8 cav 2.png': 2, '10 n af cav 1.png': 1}),
    ('north_africa', 'cav', 'N African Cav 1-4', {'6 n a cav 4.png': 4, '10 n af cav 1.png': 1}),
    ('nasrid', 'cav', 'Nasrid Cavalry', {'22 nas cav 2.png': 2, '32 cav 1.png': 1}),
    ('nasrid', 'cav', 'Nasrid Cavalry 1-4', {'23 nas cav 4.png': 4, '32 cav 1.png': 1}),
    ('france', 'art', 'France Grav', {'17 frn grav 2.png': 2, '28 Frn grav 1.png': 1}),
    ('aragon', 'art', 'Spain Gravelina', {'29 Spa Grav 2.png': 2, '39 spain grav.png': 1}),
    ('papacy', 'reg', 'Papacy 1', {'2 papacy 2.png': 2, '3 papacy 1.png': 1}),
    ('navarre', 'reg', 'Navarre 1', {'1 Navarre 2.png': 2, '4 navarre.png': 1}),
    ('venice', 'reg', 'Venice 1', {'5 venice 2.png': 2, '7 venice 1.png': 1}),
    ('genoa', 'reg', 'Genoa 1', {'4 genoa 1.png': 2, '5 genoa.png': 1}),
    ('florence', 'reg', 'Florence 1', {'3 florence 2.png': 2, '9 florencia 1.png': 1}),
    ('naples', 'reg', 'Naples 1', {'7 naploes 2.png': 2, '8 Naples 1.png': 1}),
    ('independent', 'reg', 'Independent 1', {'2 independent 2.png': 2, '9 independent 1.png': 1}),
    ('independent', 'reg', 'Independent 1-5', {'1 independent 5.png': 5, '9 independent 1.png': 1}),
    ('tribal', 'reg', 'Unknown 2-1', {'2 unkown 2.png': 2, '3 unknown 1.png': 1}),
    ('morisco', 'reg', 'Morisco 2', {'3 Morisco 2.png': 2, '1 Morisco 1.png': 1}),
]
ONE = [  # single-faced: (power, unit, piece name, image, value)
    ('guanche', 'reg', 'Guanche 1', '2 guanche 1.png', 1),
    ('guanche', 'reg', 'Guanche 2', '1 Guanche 2.png', 2),
    ('morisco', 'reg', 'Morisco 1', '1 Morisco 1.png', 1),
    ('ottoman', 'reg', 'Ottoman 1', '4 ottoman 1.png', 1),
    ('ottoman', 'reg', 'Ottoman war 1', '4 ottoman war.png', 1),
    ('ottoman', 'reg', 'Ottoman war 11', '4 ottoman war.png', 1),      # three in all (Scenario Book, p. 3)
    ('ottoman', 'reg', 'Ottoman war 1x', '4 ottoman war.png', 1),
    ('castile', 'order', 'Military o 1', '6 ordenes mil.png', 1),
    ('castile', 'order', 'Military o 1a', '5 ordenes m.png', 1),
    ('aragon', 'reg', 'Aragon  war 1', '7 Aragon war 1.png', 1),
    ('venice', 'reg', 'Venecia  war 1', '8 Venecia 1.png', 1),
]
NAVAL = [  # (power, piece name, squadron image, corsair image or None)
    ('north_africa', 'N African Galley', '20 North african galley n.png', '6 N afric galley p.png'),
    ('nasrid', 'Nasrid Galley', '19 Nasrid galley n.png', '5 Nasrid galley p.png'),
    ('ottoman', 'Ottoman Galley', '14 ottoman galley war.png', '16 ottoman galley 1 war.png'),
    ('portugal', 'Portuguese Galley', '43 port galley.png', None),
    ('beltranejos', 'Beltranejo galley', '11 Beltranejo Galley.png', None),
    ('spain', 'Spanish Galley', '41.png', None),
    ('spain', 'Spanish Galley swords', '13 spai galley swords.png', None),
    ('france', 'French Galley', 'Barco FRN galley.png', None),
    ('catalonia', 'Principality Galley', '42 principality.png', None),
    ('genoa', 'Genoa galley', '17 Genoa Galley.png', None),
    ('papacy', 'Papacy galley', '15 Papacy Galley.png', None),
    ('venice', 'Venetian galley', '21 venice galley.png', None),
    ('venice', 'Venetian galley WAR', '14 venice war.png', None),
    ('naples', 'Naples galley', '22 Naples galley.png', None),
    ('florence', 'Florence galley', '10 Florence Galley.png', None),
    ('ragusa', 'Ragusa galley', '16 Ragusa Galley.png', None),
    ('tunis', 'Djerba galley', None, '12 Djerba galley.png'),
]
NAOS = [  # (power, id, crew, piracy, full image, damaged image)
    ('portugal', 'nao_p01', 0, 1, '21 port gall 0-1 n.png', '40 port 0-1 d.png'),
    ('portugal', 'nao_p11', 1, 1, '19 port 1-1 n.png', '38 port 1-1 d.png'),
    ('portugal', 'nao_p12', 1, 2, '18 port 1-2.png', '42 port 1-2 d.png'),
    ('portugal', 'nao_p20', 2, 0, '20 port 2-0 n.png', '39 port 2-0 d.png'),
    ('portugal', 'nao_p21', 2, 1, '17 port 2-1 n.png', '41 port 2-1 d.png'),
    ('portugal', 'vasco_da_gama', 3, 0, '16 vasco da gama.png', '16 vasco da gama d.png'),
    ('spain', 'nao_s01', 0, 1, '22 normal g esp.png', '22 galleon esp d 01.png'),
    ('spain', 'nao_s11', 1, 1, '23 normal 1-1 esp.png', '21 galleon esp d 1-1.png'),
    ('spain', 'nao_s12', 1, 2, '24 galleon 1-2 esp.png', '20 galleon esp 1-2 d.png'),
    ('spain', 'nao_s21', 2, 1, '25 galleon 2-1 esp.png', '19 galleon esp 2-1 d.png'),
    ('spain', 'columbus', 3, 0, '28 columbus normal.png', '7 columbus d.png'),
    ('north_africa', 'nao_m02', 0, 2, '15 N african galleon 02.png', '15 N african galleon 02 d.png'),
    ('north_africa', 'nao_m11', 1, 1, '14 N African Galleon 11.png', '14 N african Galleon 11 d.png'),
    ('north_africa', 'nao_m13', 1, 3, '13 N african Galleon 13.png', '11 N African Galleon 13 d.png'),
    ('france', 'nao_f00', 0, 0, '11 Fren galley 0-0.png', '13 frn gall 00 d.png'),
    ('france', 'nao_f12', 1, 2, '12 fren gall 1-2.png', '12 frn gall 1-2 d.png'),
]
LEADERS = [  # (id, name, power, image, naval)
    ('ferdinand_aragon', 'Ferdinand', 'aragon', '5 ferdinand aragon.png', False),
    ('ferdinand', 'Ferdinand', 'castile', 'Ferdinand.png', False),
    ('isabella', 'Isabella', 'castile', 'Isabella.png', False),
    ('mendoza', 'Mendoza', 'castile', 'Mendoza.png', False),
    ('gran_capitan', 'Gran Capitán', 'castile', 'G. Captain.png', False),
    ('duke_alba', 'Duke of Alba', 'castile', 'Duke Alba.png', False),
    ('john_ii', 'John II', 'aragon', 'John II.png', False),
    ('bernat', 'Bernat', 'aragon', 'Bernat.png', True),
    ('maximilian', 'Maximilian', 'independent', 'Maximilian.png', False),
    ('borgia', 'Borgia', 'independent', 'Borgia.png', False),
    ('alfonso_v', 'Afonso V', 'portugal', 'Alfonso V.png', False),
    ('joao_ii', 'João II', 'portugal', 'Joao II.png', False),
    ('manuel_i', 'Manuel I', 'portugal', 'Manuel I.png', False),
    ('braganza', 'Braganza', 'portugal', 'Braganza.png', False),
    ('a_leon', 'Lion of the Seas', 'portugal', 'A. Leon.png', True),
    ('a_carrillo', 'A. Carrillo', 'beltranejos', 'A. Carrillo.png', False),
    ('pacheco', 'Pacheco', 'beltranejos', 'Pacheco.png', False),
    ('louis_xi', 'Louis XI', 'france', 'Louis XI.png', False),
    ('charles_viii', 'Charles VIII', 'france', 'Charles viii.png', False),
    ('louis_xii', 'Louis XII', 'france', 'Louis xii.png', False),
    ('tremoille', 'La Trémoille', 'france', 'Tremoille.png', False),
    ('albret', 'Albret', 'france', 'Albret.png', False),
    ('anjou', 'Anjou', 'france', 'Anjou.png', False),
    ('casanove', 'Casanove', 'france', 'Casanove.png', True),
    ('roger', 'H. Roger', 'catalonia', 'Roger.png', False),
    ('muley_hacen', 'Muley Hacén', 'nasrid', 'M. Hacen.png', False),
    ('el_zagal', 'El Zagal', 'nasrid', 'El Zagal.png', False),
    ('boabdil', 'Boabdil', 'nasrid', 'Boabdil.png', False),
    ('ibn_yahya', 'Ibn Yahya', 'north_africa', 'Ibn Yahya.png', False),
    ('a_abdallah', 'A. Abdallah', 'north_africa', 'A. Abdallah.png', False),
    ('al_burgutali', 'Al-Burgutali', 'north_africa', 'Al-Burgutali.png', False),
    ('kemal_reis', 'Kemal Reis', 'north_africa', 'Kemal Reis.png', True),
    ('barbarossa', 'Barbarossa', 'north_africa', 'Barbarossa.png', True),
    ('bencomo', 'Bencomo', 'guanche', 'Bencomo.png', False),
]
CONTROL = {  # power -> {square, triangle, hex}
    # Castile and Aragon share one Spanish marker (power 'spain'); the castile
    # and aragon entries stay so older saves still draw.
    'spain': ('ESP Control.png', 'Esp TrianguloESC.png', 'ESp Hexag.png'),
    'castile': ('ESP Control.png', 'Esp TrianguloESC.png', 'ESp Hexag.png'),
    'aragon': ('ESP Control.png', 'Esp TrianguloESC.png', 'ESp Hexag.png'),
    'portugal': ('PRT Control 1.png', 'PRT Triangulo 1.png', 'PRT hex 1.png'),
    'beltranejos': ('PRT control 2.png', 'PRT Triangulo 1.png', 'PRT Hex 2.png'),
    'france': ('FRN control 1.png', 'FRN triangulo 1.png', 'FRN hex 1.png'),
    'catalonia': ('FRN control 2.png', 'FRN triangulo 2.png', 'FRN hex 2.png'),
    'north_africa': ('Muslim 1 control.png', 'Muslim Triangulo 1.png', 'Muslim Hex 1.png'),
    'nasrid': ('Muslim 2 control.png', 'Muslim Triangulo 2.png', 'Muslim Hex 2.png'),
    'papacy': (None, None, 'POP Hex.png'),
}
MARKERS = {  # kind -> image
    'fortress': '1 fort.png', 'mesta': '144 Mesta.png', 'plague': '178 plague.png',
    'unrest': 'Unrest.png',   # the module's Unrest.svg, rendered to PNG (scripts/tm/assets)
    'corsairs': '62 corsairs marker.png',
    'settlement_portugal': '9 asentamiento p.png', 'settlement_spain': '23 asentamiento.png',
    'settlement_france': '19 settlement frn.png', 'settlement_muslim': '18 settlement mus.png',
    'resource_caravan': 'caravan.png', 'resource_naval': 'shp.png',
}

# the module's piece -> image pairs on its Forces board
forces = {n: (c, ims) for n, c, ims in json.load(open(os.path.join(DATA, 'tm-forces-raw.json')))}

catalog = {}       # ctype -> {power, unit, count, faces:[{v, img, face}]}
def add(ctype, rec):
    if ctype in catalog: raise SystemExit('duplicate ' + ctype)
    catalog[ctype] = rec

for power, piece, v in INF:
    count, ims = forces[piece]
    pngs = [i for i in ims if i.endswith('.png')]
    reg, mil = sorted(pngs, key=blackness)[0], sorted(pngs, key=blackness)[-1]
    add(f'{power}.inf.{v}', {'power': power, 'unit': 'inf', 'count': count, 'faces': [
        {'v': v, 'face': 'R', 'img': save_art(reg, f'{power}_inf_{v}_r')},
        {'v': v, 'face': 'M', 'img': save_art(mil, f'{power}_inf_{v}_m')}]})
for power, unit, piece, faces in TWO:
    count = forces[piece][0]
    vs = sorted(set(faces.values()), reverse=True)
    key = f'{power}.{unit}.' + '-'.join(map(str, vs))
    add(key, {'power': power, 'unit': unit, 'count': count, 'faces': [
        {'v': v, 'img': save_art(i, f'{power}_{unit}_{"-".join(map(str, vs))}_{v}')}
        for i, v in sorted(faces.items(), key=lambda kv: -kv[1])]})
for power, unit, piece, img, v in ONE:
    count = forces[piece][0]
    key = f'{power}.{unit}.{v}' + ('w' if 'war' in piece else '')
    if key in catalog:            # a second piece of the same kind
        catalog[key]['count'] += count; continue
    add(key, {'power': power, 'unit': unit, 'count': count, 'special': 'war' in piece or unit == 'order',
              'faces': [{'v': v, 'img': save_art(img, key.replace('.', '_'))}]})
for power, piece, sq, cor in NAVAL:
    count = forces[piece][0]
    key = f'{power}.ns' + ('w' if 'WAR' in piece.upper() or 'swords' in piece else '')
    faces = []
    if sq: faces.append({'v': 1, 'face': 'S', 'img': save_art(sq, key.replace('.', '_') + '_s', 120)})
    if cor: faces.append({'v': 1, 'face': 'C', 'img': save_art(cor, key.replace('.', '_') + '_c', 120)})
    add(key, {'power': power, 'unit': 'ns', 'count': count, 'faces': faces,
              'special': 'war' in key[-1:] or key.endswith('nsw')})

# Battle and Command Ratings, read off the counters (top number, boxed number)
LEADER_RATINGS = {'ferdinand_aragon': (2, 10), 'ferdinand': (2, 10), 'isabella': (1, 8), 'mendoza': (1, 6), 'gran_capitan': (2, 12), 'duke_alba': (1, 8), 'john_ii': (1, 7), 'maximilian': (2, 8), 'borgia': (1, 7), 'alfonso_v': (1, 9), 'joao_ii': (2, 8), 'manuel_i': (1, 7), 'braganza': (1, 8), 'a_carrillo': (0, 6), 'pacheco': (1, 8), 'louis_xi': (1, 8), 'charles_viii': (2, 9), 'louis_xii': (1, 8), 'tremoille': (1, 10), 'albret': (1, 6), 'anjou': (1, 7), 'roger': (1, 6), 'muley_hacen': (1, 9), 'el_zagal': (2, 8), 'boabdil': (0, 7), 'ibn_yahya': (1, 7), 'a_abdallah': (1, 8), 'al_burgutali': (1, 9), 'bencomo': (1, 6)}
# Naval leaders: Battle Rating (beside the anchor) and Piracy Rating ("P"), read off the counters
# (Kemal Reis 2: 20.9 names "the counter with the Battle Rating of 2"; the Foreign War one is 1)
NAVAL_RATINGS = {'bernat': (1, 0), 'a_leon': (2, 0), 'casanove': (2, 1), 'kemal_reis': (2, 1), 'barbarossa': (1, 2)}
leaders = [dict({'id': i, 'name': n, 'power': p, 'naval': nav, 'img': save_art(img, 'leader_' + i)},
                **({'battle': LEADER_RATINGS[i][0], 'command': LEADER_RATINGS[i][1]} if i in LEADER_RATINGS else {}),
                **({'battle': NAVAL_RATINGS[i][0], **({'piracy': NAVAL_RATINGS[i][1]} if NAVAL_RATINGS[i][1] else {})}
                   if i in NAVAL_RATINGS else {}))
           for i, n, p, img, nav in LEADERS]
naos = [{'id': i, 'power': p, 'crew': c, 'piracy': pr,
         'img': save_art(f, i), 'img_d': save_art(d, i + '_d')} for p, i, c, pr, f, d in NAOS]
control = {p: {k: (save_art(f, f'control_{p}_{k}') if f else None) for k, f in zip(('square', 'triangle', 'hex'), fs)}
           for p, fs in CONTROL.items()}
for p in ('spain', 'castile', 'aragon'):
    control[p]['triangle'] += '?v=2'   # it used to be the special (Arabic) triangle
    # The special Spanish markers (the Arabic seal) go only on a Nasrid non-key
    # home space Spain took from the Nasrids this Action Phase (Reconquista
    # rules; turned to the normal face in the Winter Phase, 18.2).
    control[p]['triangle_special'] = save_art('Esp Triangulo2.png', f'control_{p}_triangle_special')
    control[p]['hex_special'] = save_art('ESp hexag 2.png', f'control_{p}_hex_special')
markers = {k: save_art(f, 'marker_' + k) for k, f in MARKERS.items()}
markers['settlement_portugal'] += '?v=2'   # it used to show the Portuguese settlements VP marker

# ---------------------------------------------------------------- the board
RENAME = {
    'A Coruña': 'Corunna', 'Sevilla': 'Seville', 'Girona': 'Gerona', 'Lleida': 'Lérida', 'Empuries': 'Ampurias',
    'Hondarribia': 'Fuenterrabía', 'Perpinya': 'Perpignan', 'Sant Jean': 'Saint-Jean-Pied-de-Port',
    'Bourdeaux': 'Bordeaux', 'LAquila': "L'Aquila", 'Carigliano': 'Garigliano', 'Bejaia': 'Béjaïa', 'Bone': 'Bône',
    'Sale': 'Salé', 'Alcacer Quibir': 'Alcácer Quibir', 'Tetouan': 'Tétouan', 'Marrakesh': 'Marrakech',
    'Puigcerda': 'Puigcerdà', 'Palamos': 'Palamós', 'Leon': 'León', 'Avila': 'Ávila', 'Arevalo': 'Arévalo',
    'Cordoba': 'Córdoba', 'Malaga': 'Málaga', 'Almeria': 'Almería', 'Dijon': 'Dijón', 'Galdar': 'Gáldar',
}
sid = {n: slug(RENAME.get(n, n)) for n in conn['spaces']}
ports = {}
for pname, zs in seas['ports'].items():
    ports[pname] = zs
spaces = []
for n, s in sorted(conn['spaces'].items(), key=lambda kv: sid[kv[0]]):
    rec = {'id': sid[n], 'name': RENAME.get(n, n), 'x': s['x'], 'y': s['y'], 'r': s['r'], 'zone': s['zone']}
    if n in ports: rec['ports'] = ports[n]
    if n == 'Paris': rec['box'] = [3425, 0, 3800, 248]
    spaces.append(rec)
# Seville is a river port of the Gulf of Cadiz while its holder controls Jerez (16.8)
for rec in spaces:
    if rec['id'] == 'seville': rec['ports'] = ['cadiz']; rec['riverPort'] = 'jerez'

# Space type, read off the token shapes by eye: square key, triangle strategic,
# 8-point star fortified, circle simple. A control marker takes the shape of its
# space: square on a key, triangle on a strategic space, hex anywhere else.
KEYS = '''oporto coimbra lisbon toro segovia toledo plasencia seville valladolid zaragoza valencia barcelona
  malaga granada almeria gibraltar pamplona orleans metz lyon marseille bordeaux milan venice genoa florence
  ragusa rome naples ceuta tangier tlemcen fez marrakech algiers tunis'''.split()
STRATEGIC = '''evora faro trujillo jerez calatrava vitoria vic ampurias zahara loja saint_jean_pied_de_port la_rochelle
  auch avignon modena nice ravenna gaeta garigliano cerignola cagliari palermo messina mallorca tetouan tefza
  agadir constantine taoro galdar'''.split()
FORTIFIED = '''braganza guarda castelo_branco sagres sanabria leon arevalo avila cordoba burgos fuenterrabia calatayud
  villena cartagena lerida gerona setenil baza alhama perpignan poitiers bourges limoges bayonne zara bastia
  l_aquila atella otranto asilah badis alcacer_quibir melilla oran anfa mazagan bejaia benahoare acentejo
  lanzarote la_gomera telde'''.split()
# Home power by colour. Split spaces (2.4): the bottom colour is the power that
# holds the space when no marker is on it; the top colour is a second home power.
SPLIT = {  # bottom (default holder), top
    'beltranejos/castile': 'tui sanabria toro arevalo toledo plasencia trujillo jerez burgos villena atienza',
    'catalonia/aragon': 'lerida puigcerda vic ampurias barcelona',
    'castile/nasrid': 'zahara gibraltar',
    'naples/independent': 'l_aquila pescara gaeta garigliano cerignola bari naples atella taranto otranto seminara',
    'independent/north_africa': 'algiers',
}
HOME_BY_ID = {
    'castile': 'corunna laredo vizcaya fuenterrabia leon segovia avila talavera valladolid vitoria guadalajara '
               'calatrava cordoba seville palos cartagena',
    'aragon': 'calatayud zaragoza teruel valencia denia jaca gerona palamos tarragona mallorca sasari cagliari '
              'palermo etna messina syracuse',
    'navarre': 'pamplona saint_jean_pied_de_port tudela',
    'independent': 'ceret perpignan metz milan trento turin pavia modena lucca ferrara nice siena',
    'venice': 'verona venice trieste zara', 'genoa': 'genoa bastia', 'florence': 'pisa florence',
    'papacy': 'ravenna ancona rome', 'ragusa': 'ragusa', 'tunis': 'tunis',
}
HOME_BY_ZONE = {'Portugal': 'portugal', 'Ceuta': 'portugal', 'Al-Andalus': 'nasrid', 'France': 'france',
                'North Africa': 'north_africa', 'Canarias': 'guanche'}
home_of = {}
for pair, ids in SPLIT.items():
    lo, hi = pair.split('/')
    for i in ids.split(): home_of[i] = (lo, hi)
for p, ids in HOME_BY_ID.items():
    for i in ids.split(): home_of.setdefault(i, (p, None))
for t in (KEYS, STRATEGIC, FORTIFIED):
    for i in t:
        if i not in sid.values(): raise SystemExit('unknown space in type lists: ' + i)
# The eight Berber (light green) spaces of the Sultanate of Tlemcen enter play
# on Turn 4; before then they are ignored as if they did not exist (2.4).
BERBER = set('oran tlemcen bejaia mascara setif bone constantine algiers'.split())
for rec in spaces:
    i = rec['id']
    if i in BERBER: rec['berber'] = True
    rec['type'] = 'key' if i in KEYS else 'strategic' if i in STRATEGIC else 'fortified' if i in FORTIFIED else 'simple'
    h = home_of.get(i) or (HOME_BY_ZONE.get(rec['zone']), None)
    if not h[0]: raise SystemExit('no home power for ' + i)
    rec['home'] = h[0]
    if h[1]: rec['home2'] = h[1]
edges = [{'a': sid[e['a']], 'b': sid[e['b']], 'kind': e['kind']} for e in conn['connections']]

sea_list = []
for zid, z in seas['seas'].items():
    lab = z.get('label')
    if not lab and z['polygons']:
        p = np.array(z['polygons'][0]); lab = [int(p[:, 0].mean()), int(p[:, 1].mean())]
    sea_list.append({'id': zid, 'name': z['name'], 'kind': z['kind'], 'label': lab,
                     'polygons': [[[int(x), int(y)] for x, y in poly] for poly in z['polygons']]})
adjacency = seas['adjacency']

# Holding boxes painted on the board (positions from the module's regions)
reg = {r['name'].strip(): (r['x'], r['y']) for r in vassal['regions']}
boxes = [
    # the Returning Units box, and over it the turn numbers, where the Turn marker
    # is drawn from the game's turn (read off the art)
    {'id': 'turn_track', 'name': 'Turn Track · Returning Units', 'x': 888, 'y': 345, 'w': 722, 'h': 201},
    *[{'id': f'turn.{n}', 'name': f'Turn Track: Turn {n}', 'x': x, 'y': 178, 'w': 104, 'h': 97, 'kind': 'turn'}
      for n, x in zip(range(1, 8), (570, 675, 781, 886, 992, 1096, 1199))],
    {'id': 'fez_caravan', 'name': 'Fez Caravan', 'x': reg['Fez CARAVAN'][0], 'y': reg['Fez CARAVAN'][1], 'w': 130, 'h': 130},
    {'id': 'marrakech_caravan', 'name': 'Marrakech Caravan', 'x': reg['Marrakesh CARAVAN'][0], 'y': reg['Marrakesh CARAVAN'][1], 'w': 130, 'h': 130},
    {'id': 'tlemcen_caravan', 'name': 'Tlemcen Caravan', 'x': reg['TLEMCEN CARAVAN'][0], 'y': reg['TLEMCEN CARAVAN'][1], 'w': 130, 'h': 130},
    {'id': 'built_naos', 'name': 'Built Naos', 'x': reg['Built naos 2'][0], 'y': reg['Built naos 2'][1], 'w': 330, 'h': 140},
    {'id': 'overseas_voyages', 'name': 'Overseas Voyages', 'x': reg['Overseas Voyages'][0], 'y': reg['Overseas Voyages'][1], 'w': 130, 'h': 130},
    {'id': 'pope', 'name': 'Papal Curia', 'x': reg['POPE'][0], 'y': reg['POPE'][1], 'w': 150, 'h': 150},
    # the printed "Djerba 1" box beside Tunis (read off the art; the module has no region for it)
    {'id': 'djerba', 'name': 'Djerba corsair box', 'x': 4022, 'y': 2570, 'w': 183, 'h': 91},
]
# Off-board boxes: the cards that sit on the map in the printed game
virtual_boxes = [
    {'id': 'england_garrison', 'name': 'Garrison against England', 'power': 'france'},
    {'id': 'war_burgundy', 'name': 'War against Burgundy', 'power': 'france', 'card': 'TM-??'},
    {'id': 'war_brittany', 'name': 'War in Brittany (Mad War)', 'power': 'france'},
    {'id': 'tribal_insurrection', 'name': 'Tribal Insurrection', 'power': 'portugal'},
    {'id': 'ottoman_venetian_war', 'name': 'Ottoman-Venetian War', 'power': None},
] + [{'id': f'dungeon.{pl}', 'name': f'Dungeon ({nm})', 'power': None} for pl, nm in
      (('muslim', 'Muslim'), ('portugal', 'Portugal'), ('spain', 'Spain'), ('france', 'France'))] + [
    # the scenario's counters out of the force pool until later (backend games/tm/set_aside.py)
    {'id': 'set_aside', 'name': 'Not yet available (set aside)', 'power': None},
]
# Exploration map: ocean zones (from the module's region points)
ocean_points = {}
for z in vassal['zones']:
    if z['name'].startswith('Zone'):
        for r in z['regions']:
            ocean_points.setdefault(z['name'], []).append({'name': r['name'].strip(), 'x': r['x'], 'y': r['y']})

# Settlements of the exploration map: ids are the server's colony names (the
# Settlements & Caravans panel), so the map shows their owner and resource.
SETTLEMENT_OCEAN = {
    'cape_verde': 1, 'elmina': 1, 'guinea': 1, 'sao_tome': 2, 'congo': 2, 'luanda': 2,
    'angola': 3, 'cape_town': 3, 'ascension': 3, 'mozambique': 4, 'madagascar': 4, 'mombasa': 4,
    'goa': 5, 'hormuz': 5, 'colombo': 5, 'macao': 6, 'timor': 6, 'malacca': 6,
    'cuba': 7, 'hispaniola': 7, 'panama': 7, 'porto_seguro': 8, 'salvador_bahia': 8, 'cumana': 8,
}
SETTLEMENT_NAME = {'elmina': 'Elmina', 'mombasa': 'Mombasa', 'sao_tome': 'São Tomé', 'salvador_bahia': 'Salvador de Bahía',
                   'cumana': 'Cumaná', 'cape_town': 'Cape Town', 'cape_verde': 'Cape Verde', 'porto_seguro': 'Porto Seguro',
                   'goa': 'Goa', 'ascension': 'Ascensión'}
MODULE_NAME = {'elmina': 'Elimina', 'mombasa': 'Bombasa', 'salvador_bahia': 'Salvador de Bahia', 'goa': 'goa'}
pts = {r['name'].strip(): r for zs in ocean_points.values() for r in zs}
settlements = []
for cid, oc in SETTLEMENT_OCEAN.items():
    nm = MODULE_NAME.get(cid) or ' '.join(w.capitalize() for w in cid.split('_'))
    r = pts.get(nm) or reg.get(nm)
    if not r: raise SystemExit('no position for settlement ' + cid)
    x, y = (r['x'], r['y']) if isinstance(r, dict) else r
    settlements.append({'id': cid, 'name': SETTLEMENT_NAME.get(cid, nm), 'x': x, 'y': y, 'r': 58, 'ocean': oc})

# ---------------------------------------------------------------- 1470 setup
# Scenario Book (final), 1470 scenario. Land strengths are made into counters
# from the pool, largest first. R regular, M militia, C cavalry, A siege
# artillery, NS naval squadrons; leaders by id; control: SCM/TCM/HCM.
SETUP = [
    # Muslim player — Nasrid Kingdom of Granada
    ('granada', 'nasrid', 'R1 C1 SCM', ['el_zagal']), ('almeria', 'nasrid', 'R1 SCM', []),
    ('malaga', 'nasrid', 'R1 NS1 SCM', []), ('sohail', 'nasrid', 'R2 M6', ['muley_hacen']),
    ('loja', 'nasrid', 'C1', []),
    # Sultanate of Fez
    ('fez', 'north_africa', 'R2 M2 SCM', ['ibn_yahya']), ('tangier', 'north_africa', 'R2 SCM', []),
    ('tetouan', 'north_africa', 'C1', []), ('marrakech', 'north_africa', 'M2 SCM', []),
    ('alcacer_quibir', 'north_africa', 'R1', []), ('anfa', 'north_africa', 'R2 C1', []),
    ('agadir', 'north_africa', 'C1 R1', []), ('melilla', 'north_africa', 'NS3', ['kemal_reis']),
    ('tlemcen', 'north_africa', 'HCM', []), ('algiers', 'north_africa', 'HCM', []),
    # Portuguese player — Kingdom of Portugal
    ('lisbon', 'portugal', 'R2 M2 NS2 SCM', ['joao_ii', 'a_leon']), ('coimbra', 'portugal', 'SCM', []),
    ('oporto', 'portugal', 'M1 SCM', []), ('faro', 'portugal', 'M1', []), ('trujillo', 'portugal', 'C1', []),
    ('plasencia', 'portugal', 'R1 M2 C1', ['alfonso_v']), ('ceuta', 'portugal', 'R4 SCM', []),
    ('asilah', 'portugal', 'R2 HCM', []), ('sale', 'portugal', 'HCM', []), ('mazagan', 'portugal', 'M4 HCM', []),
    # Beltranejos
    ('toledo', 'beltranejos', 'R1 M1 SCM', ['a_carrillo']), ('jerez', 'beltranejos', 'M2 C1', []),
    ('plasencia', 'beltranejos', 'M2 SCM', []), ('villena', 'beltranejos', 'M1', []),
    ('toro', 'beltranejos', 'R2 SCM', ['pacheco']), ('burgos', 'beltranejos', 'M1', []),
    # Spanish player — Crown of Aragon
    ('zaragoza', 'aragon', 'R4 M4 C1 SCM', ['ferdinand']),   # the two-colour side; red after Isabella Dies (20.5)
    ('valencia', 'aragon', 'R2 M4 C1 A1 SCM', ['john_ii']), ('gerona', 'aragon', 'R2', []),
    ('mallorca', 'aragon', 'R1', []), ('denia', 'spain', 'NS2', ['bernat']), ('messina', 'aragon', 'R1', []),
    ('cagliari', 'aragon', 'R1', []), ('palermo', 'aragon', 'R1', []),
    # Crown of Castile
    ('valladolid', 'castile', 'R2 M2 C1 SCM', ['isabella']), ('segovia', 'castile', 'R2 SCM', []),
    ('seville', 'castile', 'R2 M2 C1 SCM', ['mendoza']), ('seville', 'spain', 'NS1', []),
    ('gibraltar', 'castile', 'R4 SCM', []), ('cartagena', 'castile', 'R1', []),
    ('calatrava', 'castile', 'C1', []), ('fuenterrabia', 'castile', 'R2', []), ('leon', 'castile', 'R1', []),
    ('corunna', 'spain', 'NS1', []), ('lanzarote', 'castile', 'R1 HCM', []),
    ('fuerteventura', 'castile', 'R6 HCM', []), ('la_gomera', 'castile', 'M4 HCM', []),
    ('el_hierro', 'castile', 'M1 HCM', []),
    # French player — Principality of Catalonia
    ('barcelona', 'catalonia', 'R4 SCM', []), ('lion', 'catalonia', 'NS1', []), ('lerida', 'catalonia', 'M2', []),
    ('ampurias', 'catalonia', 'C1', []), ('vic', 'catalonia', 'R2 M2 C1', ['roger']),
    ('narbonne', 'catalonia', 'R1', []),
    # Kingdom of France
    ('paris', 'france', 'R4 M4 C1', ['tremoille']), ('la_rochelle', 'france', 'R1', []),
    ('orleans', 'france', 'SCM', []), ('bordeaux', 'france', 'M1 NS1 SCM', []),
    ('bayonne', 'france', 'R1 M2', ['albret']), ('lyon', 'france', 'M1 SCM', []),
    ('narbonne', 'france', 'M1', ['anjou']), ('marseille', 'france', 'R2 SCM', []), ('lion', 'france', 'NS1', []),
    ('perpignan', 'france', 'HCM', []), ('ceret', 'france', 'HCM', []),
    ('england_garrison', 'france', 'R6 C2 A1 NS1', ['casanove']),
    ('war_burgundy', 'france', 'M6 R2 C2', ['louis_xi']), ('war_burgundy', 'independent', 'R7', []),
    # Minor and independent powers
    ('rome', 'papacy', 'R4 NS1', []), ('rome', 'france', 'SCM', []),
    ('ravenna', 'papacy', 'R1', []), ('ravenna', 'france', 'TCM', []),
    ('ancona', 'france', 'HCM', []),
    ('galdar', 'guanche', 'R1', []), ('telde', 'guanche', 'R1', []), ('acentejo', 'guanche', 'R2', []),
    ('benahoare', 'guanche', 'R1', []), ('taoro', 'guanche', 'R1', []),
    ('pamplona', 'navarre', 'R2', []), ('saint_jean_pied_de_port', 'navarre', 'R1', []),
    ('venice', 'venice', 'R3 NS2', []), ('zara', 'venice', 'R2', []),
    ('genoa', 'genoa', 'R3 NS1', []), ('bastia', 'genoa', 'R1', []),
    ('florence', 'florence', 'R3', []),
    ('naples', 'naples', 'R2', []), ('l_aquila', 'naples', 'R1', []), ('atella', 'naples', 'R1', []),
    ('milan', 'independent', 'R8', []), ('metz', 'independent', 'R4', []),
    ('ragusa', 'independent', 'R5', []), ('ragusa', 'ragusa', 'NS1', []),
    ('tunis', 'independent', 'R4', []), ('djerba', 'tunis', 'NS1', []),
    ('modena', 'independent', 'R3', []), ('nice', 'independent', 'R2', []),
    ('guadalajara', None, 'MESTA', []),
]
UNIT_OF = {'R': 'inf', 'M': 'inf', 'C': 'cav', 'A': 'art'}
MAJOR_INF = {p for p, _, _ in INF}
used = {}


def kinds_for(power, unit):
    """Counter kinds a power can field for a unit type: [(ctype, values)]"""
    out = []
    for ct, rec in catalog.items():
        if rec['power'] != power or rec.get('special'):
            continue
        u = rec['unit']
        if unit == 'inf' and u == 'inf':
            out.append((ct, [rec['faces'][0]['v']]))
        elif unit in ('cav', 'art') and u == unit:
            out.append((ct, [f['v'] for f in rec['faces']]))
        elif unit == 'inf' and u == 'reg' and power not in MAJOR_INF:
            out.append((ct, [f['v'] for f in rec['faces']]))
    return out


def make_counters(power, unit, total):
    """Largest-first change-making against what is left in the pool."""
    # biggest face first; for a given face, the counter whose other face is
    # smallest (a '1' should not use up the only 4/1 counter)
    opts = [(v, ct) for v, mx, ct in sorted(((v, max(vs), ct) for ct, vs in kinds_for(power, unit) for v in vs),
                                            key=lambda t: (-t[0], t[1]))]
    picks, left = [], total
    while left > 0:
        for v, ct in opts:
            if v <= left and used.get(ct, 0) < catalog[ct]['count']:
                used[ct] = used.get(ct, 0) + 1
                picks.append((ct, v)); left -= v
                break
        else:
            raise SystemExit(f'cannot make {total} {unit} for {power}')
    return picks


space_ids = {s['id'] for s in spaces} | {b['id'] for b in boxes} | {b['id'] for b in virtual_boxes} | {z['id'] for z in sea_list}
markers0 = []
for where, power, spec, leads in SETUP:
    if where not in space_ids:
        raise SystemExit('unknown place ' + where)
    for tok in spec.split():
        if tok in ('SCM', 'TCM', 'HCM'):
            markers0.append({'kind': 'control', 'space': where, 'power': 'spain' if power in ('castile', 'aragon') else power,
                             'shape': {'SCM': 'square', 'TCM': 'triangle', 'HCM': 'hex'}[tok]})
        elif tok == 'MESTA':
            markers0.append({'kind': 'mesta', 'space': where})
        elif tok.startswith('NS'):
            ct = f'{power}.ns'
            for _ in range(int(tok[2:])):
                used[ct] = used.get(ct, 0) + 1
                if used[ct] > catalog[ct]['count']: raise SystemExit('no more squadrons for ' + power)
                face = 'C' if power == 'tunis' else 'S'
                markers0.append({'kind': 'unit', 'space': where, 'ctype': ct, 'v': 1, 'face': face})
        else:
            code, n = tok[0], int(tok[1:])
            unit = UNIT_OF[code]
            for ct, v in make_counters(power, unit, n):
                m = {'kind': 'unit', 'space': where, 'ctype': ct, 'v': v}
                if catalog[ct]['unit'] == 'inf': m['face'] = code
                markers0.append(m)
    for lid in leads:
        markers0.append({'kind': 'leader', 'space': where, 'id': lid})

# ---------------------------------------------------------------- boards
# The other boards of the game, each its own picture with its boxes, and the
# pieces that sit on them (art from the module). A piece is one more entry in
# tm_markers: {kind:'piece', type, space: <box id>, face?}. Some pieces are
# not stored but drawn from other state (the VP markers on the Victory Track
# from the computed VP, the square markers left on a Player Card from the
# keys held on the map, treaties from their toggles): see tm-map.js.
OUT_PAN = os.path.join(OUT_IMG, 'tm-boards')
os.makedirs(OUT_PAN, exist_ok=True)

def save_board(src, name, box=None, width=None):
    im = Image.open(os.path.join(IMG, src)).convert('RGB')
    if box: im = im.crop(box)
    w, h = im.size
    if width and w > width: im = im.resize((width, round(h * width / w)), Image.LANCZOS)
    im.save(os.path.join(OUT_PAN, name + '.webp'), 'WEBP', quality=80, method=5)
    return {'file': 'tm-boards/' + name + '.webp', 'w': w, 'h': h}

pieces = {}
def piece(t, name, img, back=None, value=None, group='marker', size=96, power=None):
    if t in pieces: raise SystemExit('duplicate piece ' + t)
    rec = {'name': name, 'img': save_art(img, 'piece_' + t, size), 'group': group}
    if back: rec['back'] = save_art(back, 'piece_' + t + '_b', size)
    if value is not None: rec['value'] = value
    if power: rec['power'] = power
    pieces[t] = rec

# influence on the minor powers (one marker per player and minor)
INFL = {
    'papacy':   {'france': '47 papacy.png', 'spain': '46 spn p.png', 'portugal': '45 port.png', 'muslim': '44 mus.png'},
    'navarre':  {'muslim': '48 n mus.png', 'spain': '50 n spn.png', 'portugal': '49 n prt.png', 'france': 'navarre french.png'},
    'venice':   {'france': '37 venice f.png', 'spain': '36 vn spn.png', 'portugal': '35 prt.png', 'muslim': '34 vn mus.png'},
    'genoa':    {'france': '184 frn g.png', 'spain': '183 spn g.png', 'muslim': '38 mus g.png', 'portugal': '182 prt g.png'},
    'florence': {'portugal': '42 prt f.png', 'spain': '41 flr spn.png', 'france': '40 flr fr.png', 'muslim': '43 mus fl.png'},
    'naples':   {'muslim': '39 nap mus.png', 'france': '187 frn n.png', 'spain': '186 spn n.png', 'portugal': '185 prt n.png'},
}
PLAYER_NAME = {'muslim': 'Muslim', 'spain': 'Spanish', 'portugal': 'Portuguese', 'france': 'French'}
for mn, d in INFL.items():
    for pl, img in d.items():
        piece(f'infl_{mn}_{pl}', f'{PLAYER_NAME[pl]} influence on {POWERS[mn]["name"]}', img, group='influence', power=pl)
# allied-minor hex control markers
for p in ('spain', 'france', 'portugal', 'north_africa', 'nasrid'):
    piece('hex_' + p, POWERS[p]['name'] + ' control (hex)', CONTROL[p][2], group='control', power=p)
# diplomacy
piece('allied', 'Allied / At war', '9 allied.png', back='17 at war.png', group='diplomacy')
piece('war_at_sea', 'War at sea', '11 war at sea.png', group='diplomacy')
piece('alcacovas', 'Peace of Alcaçovas in force', '16 alcacovas 1 vp.png', back='10 alcacovas t2.png', group='treaty')
piece('alcacovas_x', 'Alcaçovas: Spain no settlements', '15 alcacovas X.png', group='treaty')
piece('alcacovas_x_canary', 'Alcaçovas: Portugal no Canaries', 'alcacovas X canary is.png', group='treaty')
piece('tordesillas', 'Treaty of Tordesillas in force', '14 tordesillas in force.png', group='treaty')
piece('tordesillas_x', 'Tordesillas line', '13 Tordesillas X.png', group='treaty')
piece('barcelona', 'Treaty of Barcelona', '7 barna.png', group='treaty')
piece('etaples', 'Treaty of Étaples', '6 etaples.png', group='treaty')
piece('senlis', 'Treaty of Senlis', '9 senlis.png', group='treaty')
# French noble houses: loyalty and the 1 VP for first reaching 5
NOBLES = [('bourbon', 'Bourbon', '56 Borbon.png', '116 Borbon vp.png'), ('orleans', 'Orléans', '61 orleans.png', '113 orleans vp.png'),
          ('alencon', 'Alençon', '57 Alecon.png', '114 alencon vp.png'), ('anjou', 'Anjou', '58 anjou.png', '115 anjou vp.png'),
          ('armagnac', 'Armagnac', '59 armagnac.png', '117 armañac 1vp.png'), ('navarre', 'Foix-Navarre', '60 Foix navarre.png', None)]
for h, nm, img, vpimg in NOBLES:
    piece('noble_' + h, f'{nm} loyalty', img, group='noble')
    if vpimg: piece('noble_vp_' + h, f'{nm} 1 VP', vpimg, value=1, group='vp')
# VP markers (special and bonus), with their value
VPS = [  # (type, name, image, value)
    ('granada', 'Granada', '17 Granada.png', 1), ('anfa_m', 'Anfa (Muslim)', '16 anfa Muslim.png', 1), ('anfa_p', 'Anfa (Portugal)', '16 anfa Portugal 2PV.png', 2),
    ('gibraltar', 'Gibraltar', '19 gibraltar.png', 2), ('otranto', 'Otranto', '20 otranto.png', 2), ('zahara', 'Zahara', '21 zahara.png', 1),
    ('tunis', 'Tunis', '18 tunis.png', 1), ('oran_m', 'Oran (Muslim)', '44 oran muslim.png', 1), ('oran_s', 'Oran (Spain)', '44 oran spanish.png', 1),
    ('bejaia_m', 'Béjaïa (Muslim)', '43 bejaia muslim.png', 1), ('bejaia_s', 'Béjaïa (Spain)', '43 bejaia spanish.png', 1),
    ('naples_s', 'Naples (Spain)', '64 Naples  Spanish.png', 1), ('naples_f', 'Naples (France)', '64 Naples  French.png', 1),
    ('milan_f', 'Milan (France)', '62 mi.png', 1), ('metz_f', 'Metz (France)', '63 metx.png', 1),
    ('roussillon_s', 'Roussillon (Spain)', '65 rosellon Spanish.png', 1), ('roussillon_f', 'Roussillon (France)', '65 rosellon french.png', 1),
    ('ragusa_s', 'Ragusa (Spain)', 'Ragusa SPN.png', 1), ('ragusa_f', 'Ragusa (France)', 'Ragusa FRN.png', 1), ('ragusa_p', 'Ragusa (Portugal)', 'Ragusa PRT.png', 1), ('ragusa_m', 'Ragusa (Muslim)', 'Ragusa MSL.png', 1),
    ('allah', 'Allah is Great (Rome)', '22 alah.png', 5), ('alhambra', 'Alhambra', '163 Alhambra 1 vp.png', 1),
    ('alcacovas_1', 'Alcaçovas 1 VP', '175 alca 1vp.png', 1), ('alcacovas_3', 'Alcaçovas 3 VP', '176 alca prt.png', 3),
    ('atlantic_3', 'Atlantic Supremacy', '181 atl su.png', 3), ('barcelona_vp', 'Barcelona', 'Barcelona.png', 1),
    ('beltr_res', 'Beltranejos resistance', '172 bel res.png', 1), ('beltr_f', 'Beltranejos support (France)', '171 b frn.png', 2), ('beltr_p', 'Beltranejos support (Portugal)', '170 vbel po.png', 2),
    ('boabdil', 'Boabdil liberated', '135 boad l 1 vp.png', 1), ('borgia', 'Borgia', '101 borgia.png', 1),
    ('burgundy_war', 'Burgundy War', '149 bw.png', 1), ('brittany_war', 'Brittany War', '150 brtw.png', 1),
    ('canaries', 'Canaries conquest', '47 canar con.png', 1), ('gran_canaria', 'Gran Canaria', '49 gc.png', 1), ('tenerife', 'Tenerife', '48 tene.png', 1),
    ('consolidation', 'Consolidation of Power', '98 consol.png', 2), ('headline', 'Headline Event', '133 h l1.png', 1),
    ('henry', 'Henry the Navigator', '173 henry.png', 1), ('isolated_france', 'Isolated France', '143 ifr.png', 1), ('italy_master', 'Lord of Italy', '118 italy m.png', 1),
    ('jews', 'Jews expelled', '153 jews.png', 1), ('joanna', 'Joanna', '12 joanna.png', 1),
    ('captive_f', 'Leader captured (France)', '131 fff.png', 1), ('captive_p', 'Leader captured (Portugal)', '130 ppp.png', 1),
    ('captive_s', 'Leader captured (Spain)', '129 sss.png', 1), ('captive_m', 'Leader captured (Muslim)', '128 mmm.png', 1),
    ('lorenzo', 'Lorenzo', '151 lorezo.png', 1), ('master_3', 'Master of the Atlantic 3', '179 master 3.png', 3),
    ('master_2', 'Master of the Atlantic 2', 'master 2.png', 2), ('master_1', 'Master of the Atlantic 1', '180 master 1.png', 1),
    ('nasrid_res', 'Nasrid resistance', '142 ns res.png', -1), ('disaster_1', 'Natural disaster 1', '156 dis 1.png', 1), ('disaster_2', 'Natural disaster 2', '15 nat 2.png', 2),
    ('voyages_1', 'Overseas voyages', '12 overse.png', 1), ('voyages_s', 'Overseas voyages (Spain)', '168 over spn.png', 2), ('voyages_p', 'Overseas voyages (Portugal)', '169 over port.png', 2),
    ('piracy_s', 'Piracy (Spain)', '82 piracy sp.png', 1), ('piracy_f', 'Piracy (France)', '87 pir fr.png', 1), ('piracy_m', 'Piracy (Muslim)', '90 musl.png', 1), ('piracy_p', 'Piracy (Portugal)', '79 prt pr 1.png', 1),
    ('settlements_p', 'Portuguese settlements', '139 portuguese settlements.png', 1), ('reconquista', 'Reconquista', '136 Reconquista.png', 1),
    ('remences', 'Remences', '152 rem.png', 1), ('renaissance', 'Renaissance', 'renacimiento.png', 1), ('spanish_forts', 'Spanish forts', '134 spanis f.png', 1),
    ('spice_1', 'Spice trade 1', '132 spice t.png', 1), ('spice_2', 'Spice trade 2', '50 spice trade.png', 2), ('tordesillas_vp', 'Tordesillas', '155 torde.png', 2),
    ('tribal', 'Tribal insurrection', 'tribal.png', 1), ('tv_s', 'Ottoman-Venetian War (Spain)', 'tv war spn.png', 1),
    ('tv_c', 'Ottoman-Venetian War', 'tv war common.png', 1), ('tv_m', 'Ottoman-Venetian War (Muslim)', 'tv war mus.png', 2),
    ('univ_m1', 'University 1 (Muslim)', 'univ1m.png', 1), ('univ_s1', 'University 1 (Spain)', 'univ 1s.png', 1), ('univ_f1', 'University 1 (France)', 'univ 1f.png', 1), ('univ_p1', 'University 1 (Portugal)', 'univ1p.png', 1),
    ('univ_m3', 'University 3 (Muslim)', 'univ 3m.png', 3), ('univ_s3', 'University 3 (Spain)', 'univ 3s.png', 3), ('univ_f3', 'University 3 (France)', 'univ 3f.png', 3), ('univ_p3', 'University 3 (Portugal)', 'univ 3p.png', 3),
    ('wako', 'Wako pirates', '159 wakko.png', 1), ('wedding', 'Successful wedding', '145 wedding 1.png', 1),
]
for t, nm, img, v in VPS:
    piece('vp_' + t, f'{nm} ({v:+d} VP)'.replace('+', ''), img, value=v, group='vp')
# Victory Track markers (drawn from the computed VP)
for pl, img in (('muslim', 'Victory Marker M.png'), ('france', 'VP MArker F.png'), ('portugal', 'VP Marker P.png'), ('spain', 'VP Marker S.png')):
    piece('vpm_' + pl, {'muslim': 'Muslim', 'france': 'France', 'portugal': 'Portugal', 'spain': 'Spain'}[pl] + ' VP', img, group='track', power=pl)
# the Catholic Monarchs' children and their suitors
ROYALS = [('isabella', 'Isabella of Asturias', '32 isabella of asturias.png'), ('john', 'John of Asturias', '31 jonh prince.png'),
          ('joanna', 'Joanna of Castile', '30 joanna.png'), ('maria', 'Maria of Aragon', '26 Maria.png'), ('catherine', 'Catherine of Aragon', '25 Catalina.png'),
          ('afonso', 'Afonso of Portugal', '24 Alfonso of Port.png'), ('manuel', 'Manuel I', '23 Manuel I.png'), ('margaret', 'Margaret of Austria', '19 Margaret of Austria.png'),
          ('philip', 'Philip the Handsome', '20 philip el hermoso.png'), ('arthur', 'Arthur of Wales', '21 arturo de gales.png'), ('henry', 'Henry VIII', '22 Enrriquito VIII.png')]
for t, nm, img in ROYALS:
    piece('royal_' + t, nm, img, group='royal')
# other markers
for t, nm, img, back in [('card_plus', '+1 Card', '27 1 more card.png', None), ('card_minus', '−1 Card', '34 1 card less.png', None),
                         ('admin_1', 'Administration −1', '33 admin rat -1.png', None), ('admin_2', 'Administration −2', '33 adm rat -2.png', None),
                         ('north_sea', 'North Sea trade', '55 North sea.png', None), ('beltr_active', 'Beltranejos active', '96 beltranj ac.png', None),
                         ('moriscos_active', 'Moriscos active', '95 moriscos a.png', None), ('corsairs', 'Corsairs VP marker', '62 corsairs marker.png', None),
                         ('turn', 'Turn', 'Turn.png', None),
                         ('univ_rise_f', 'Rise of universities (France)', '72 rise frn.png', None), ('univ_rise_s', 'Rise of universities (Spain)', '74 rise ps.png', None),
                         ('univ_rise_p', 'Rise of universities (Portugal)', '76 portug uni.png', None), ('univ_rise_m', 'Rise of universities (Muslim)', '78 uni m.png', None),
                         ('mtech_p', 'Maritime technology (Portugal)', '28 M tech prt.png', None), ('mtech_s', 'Maritime technology (Spain)', '29 m tech spn.png', None),
                         ('maximilian_played', 'Maximilian played', '69 maxim pl.png', None), ('sagres_played', 'Sagres played', '65 sagres.png', None),
                         ('voyages_played', 'Overseas voyages played', '67 overseas.png', None), ('ruler_ill', 'Ruler ill', '66 ruler.png', None),
                         ('alhama', 'Alhama', '93 Alhama.png', None), ('boabdil_lib', 'Boabdil liberated', '92 boabdil liberated.png', None),
                         ('moriscos_up', 'Morisco uprising', '91 m uprising.png', None), ('pilot', 'Experienced pilot', '94 experien.png', None),
                         ('pirate_s', 'Pirate (Spain)', '52 p spn.png', None), ('pirate_p', 'Pirate (Portugal)', '54 p port.png', None),
                         ('pirate_f', 'Pirate (France)', '51 france.png', None), ('pirate_m', 'Pirate (Muslim)', '53 p muslim.png', None)]:
    piece(t, nm, img, back=back)
for pl, img in (('beltranejos', '37 beltra.png'), ('france', '3 captured frn.png'), ('nasrid', '36 captured Nasrid.png'), ('north_africa', 'capt N Afr.png'),
                ('portugal', 'capt port.png'), ('catalonia', '35 principality capt.png'), ('spain', '8 spain captured.png')):
    piece('captured_' + pl, f'Captured ({POWERS[pl]["name"]})', img)
for pl, img in (('beltranejos', '2 loan beltranejos.png'), ('france', '6 france loan.png'), ('nasrid', '3 loan Nasrid.png'), ('north_africa', '8 loan N African.png'),
                ('catalonia', '4 loan principality.png'), ('portugal', '7 loan portugal.png'), ('spain', '5 loan spain.png')):
    piece('loan_' + pl, f'Loan ({POWERS[pl]["name"]})', img)

# --- the boards and their boxes (coordinates in the board picture, read off the art)
def bx(id_, name, x, y, w, h, **kw):
    r = {'id': id_, 'name': name, 'x': x, 'y': y, 'w': w, 'h': h}; r.update(kw); return r

MINORS = ['papacy', 'navarre', 'venice', 'genoa', 'florence', 'naples']
MCOL = dict(zip(MINORS, [315, 490, 666, 842, 1018, 1195]))
MROW = [(450, 687), (687, 801), (801, 917), (917, 1034), (1034, 1151), (1151, 1267), (1267, 1383)]
minor_slots = []
for m in MINORS:
    x = MCOL[m]; nm = POWERS[m]['name']
    minor_slots.append(bx(f'mp.{m}.ctl', f'{nm}: control', x, 404, 150, 150, accept='control'))
    for lvl, (y0, y1) in enumerate(MROW):
        minor_slots.append(bx(f'mp.{m}.{lvl}', f'{nm}: {"start" if lvl == 0 else "level " + str(lvl)}', x, (y0 + y1) // 2, 172, y1 - y0 - 4, accept='influence', minor=m, level=lvl))
    minor_slots.append(bx(f'mp.{m}.res', f'{nm}: resolved this turn', x, 1606, 172, 160, accept='influence', minor=m))

DCOLS = ['north_africa', 'portugal', 'spain', 'france', 'beltranejos', 'catalonia', 'papacy', 'navarre', 'venice', 'genoa', 'florence', 'naples']
DCOLX = [577, 673, 770, 867, 964, 1060, 1156, 1252, 1348, 1445, 1542, 1638]
DROWS = [('nasrid', 1143, 0), ('north_africa', 1240, 1), ('portugal', 1338, 2), ('spain', 1436, 3), ('france', 1533, 4)]
COLNAME = {'north_africa': 'Fez', 'spain': 'Aragon/Castile'}
wed_slots = []   # the Victory Track down the left edge is cropped off: VP live on their own tab
for key, x in (('hre', 500), ('portugal', 747), ('england', 992)):
    wed_slots.append(bx(f'wed.ally.{key}', {'hre': 'Dynastic alliance: Holy Roman Empire', 'portugal': 'Dynastic alliance: Portugal', 'england': 'Dynastic alliance: England'}[key], x, 232, 136, 136))
for key, x in (('isabella', 512), ('john', 674), ('joanna', 838), ('maria', 1000), ('catherine', 1160)):
    nm = dict((r[0], r[1]) for r in ROYALS)[key]
    wed_slots.append(bx(f'wed.bride.{key}', nm, x, 455, 104, 88, accept='royal'))
    wed_slots.append(bx(f'wed.married.{key}', f'{nm}: married', x, 555, 104, 96, accept='royal'))
for key, x, y in (('afonso', 512, 715), ('manuel', 512, 815), ('margaret', 674, 715), ('philip', 838, 715), ('manuel_m', 1000, 715), ('arthur', 1160, 715), ('henry', 1160, 815)):
    nm = dict((r[0], r[1]) for r in ROYALS)[key.replace('_m', '')]
    wed_slots.append(bx(f'wed.suitor.{key}', f'Suitor: {nm}', x, y, 104, 96, accept='royal'))
for cp, y in zip(range(1, 6), (475, 563, 651, 740, 829)):
    wed_slots.append(bx(f'wed.dowry.{cp}', f'Dowry {cp} CP (+{cp - 1} drm)', 1536, y, 330, 82, accept='royal'))
for ri, (row, y, k) in enumerate(DROWS):
    for ci, (col, x) in enumerate(zip(DCOLS, DCOLX)):
        if ci < k: continue
        wed_slots.append(bx(f'dip.{row}.{col}', f'{POWERS[row]["name"] if row != "north_africa" else "Fez"} – {COLNAME.get(col, POWERS[col]["name"])}', x, y, 94, 93, accept='diplomacy', row=row, col=col))
for i, (x, y) in enumerate(((490, 1508), (617, 1508), (490, 1656), (617, 1656)), 1):
    wed_slots.append(bx(f'treaty.{i}', f'Treaty box {i}', x, y, 108, 108, accept='treaty'))
WED_CROP = (400, 0, 1752, 1770)   # the board without its Victory Track and the bare paper below
for b in wed_slots: b['x'] -= WED_CROP[0]; b['y'] -= WED_CROP[1]

panels = [
    {'id': 'minors', 'name': 'Minor Powers', 'image': save_board('Minor powers_Diplomacy table-01.jpg', 'minor-powers'), 'slots': minor_slots},
    {'id': 'weddings', 'name': 'Weddings · Diplomacy', 'image': save_board('Wedding table_vptrack.jpg', 'weddings', box=WED_CROP), 'slots': wed_slots},
]
for pnl in panels:
    pnl['viewBox'] = f"0 0 {pnl['image']['w']} {pnl['image']['h']}"

# Player aids: the two Tables sheets (Plunder is on Sheet 2) and each player's aid
aids = []
for aid_id, nm, src_name in (('tables1', 'Tables Sheet 1', 'Tables 01-01.jpg'), ('tables2', 'Tables Sheet 2 (Plunder)', 'Tables 02-01.jpg'),
                             ('muslim', 'Muslim player aid', 'Muslim player aid-01.jpg'), ('portugal', 'Portuguese player aid', 'Portuguese player aid-01.jpg'),
                             ('spain', 'Spanish player aid', 'Spanish player aid-01.jpg'), ('france', 'French player aid', 'French player aid-01.jpg')):
    im = Image.open(os.path.join(IMG, src_name)).convert('RGB')
    if aid_id == 'tables2':   # the Free Return column misprints the Plunder one (rules 18.8)
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from tm_fix_tables2 import build as _fix_free_return
        _a = np.asarray(im).astype(np.float32).copy(); _fix_free_return(_a, None)
        im = Image.fromarray(np.clip(_a, 0, 255).astype(np.uint8))
    os.makedirs(os.path.join(OUT_IMG, 'tm-aids'), exist_ok=True)
    im.save(os.path.join(OUT_IMG, 'tm-aids', aid_id + '.webp'), 'WEBP', quality=86, method=5)
    aids.append({'id': aid_id, 'name': nm, 'image': {'file': f'tm-aids/{aid_id}.webp' + ('?v=2' if aid_id == 'tables2' else ''), 'w': im.size[0], 'h': im.size[1]},
                 'viewBox': f'0 0 {im.size[0]} {im.size[1]}', 'slots': []})

# --- boxes on the main map: the French noble houses and the VP depot
NOBLE_ROWS = {'bourbon': (135, 4072, [4175, 4280, 4385, 4490, 4595, 4700]), 'orleans': (260, 4072, [4175, 4280, 4385, 4490, 4595, 4700]),
              'alencon': (135, 4826, [4932, 5037, 5142, 5247, 5352, 5455]), 'anjou': (258, 4826, [4932, 5037, 5142, 5247, 5352, 5455]),
              'armagnac': (383, 4826, [4932, 5037, 5142, 5247, 5352, 5455])}
NOBLE_NAME = dict((h, nm) for h, nm, _, _ in NOBLES)
for h, (y, sx, xs) in NOBLE_ROWS.items():
    boxes.append({'id': f'noble.{h}.start', 'name': f'{NOBLE_NAME[h]}: start', 'x': sx, 'y': y, 'w': 96, 'h': 98, 'kind': 'noble'})
    for lvl, x in enumerate(xs):
        boxes.append({'id': f'noble.{h}.{lvl}', 'name': f'{NOBLE_NAME[h]}: loyalty {lvl}', 'x': x, 'y': y, 'w': 102, 'h': 98, 'kind': 'noble'})
# Foix-Navarre: the map prints "3 Political / 5 Military"; the rules (20.7) say
# a French assault on Pamplona makes it level 3 and a diplomatic alliance with
# Navarre level 5, the other way round. The boxes follow the rules.
boxes.append({'id': 'noble.navarre.start', 'name': 'Foix-Navarre: start', 'x': 4492, 'y': 383, 'w': 96, 'h': 98, 'kind': 'noble'})
boxes.append({'id': 'noble.navarre.3', 'name': 'Foix-Navarre: 3 Military (Pamplona taken by assault; the map misprints "Political")', 'x': 4597, 'y': 383, 'w': 102, 'h': 98, 'kind': 'noble'})
boxes.append({'id': 'noble.navarre.5', 'name': 'Foix-Navarre: 5 Political (alliance with Navarre; the map misprints "Military")', 'x': 4700, 'y': 383, 'w': 102, 'h': 98, 'kind': 'noble'})
# Exploration Map (16.6): each Ocean Zone's Cartography box, holding its 1 VP
# "Mapping" counters (the module's "Map making" pieces) until players win them
MAP_MAKING = {'1': '112 map making 1.png', '2': '111 Map Making 2.png', '3': '110 Map making 3.png', '4': '109 Map making 4.png',
              '5': '108 map making 5.png', '6': 'Map Making 6.png', '7': '106 mm7.png', '8': '105 mm8.png', 'A': '103 mmA.png', 'B': '102 mmB.png'}
_mm = {p['name']: p for zs in ocean_points.values() for p in zs if p['name'].startswith('Map Making')}
for z, img in MAP_MAKING.items():
    piece(f'cart_ocean_{z}', f'Cartography Ocean Zone {z} (1 VP)', img, value=1, group='cartography')
    pieces[f'cart_ocean_{z}']['img'] += '?v=2'   # browsers may hold the stand-in art once shown under this name
    boxes.append({'id': f'cart.ocean_{z}', 'name': f'Ocean Zone {z}: Cartography box', 'x': _mm[f'Map Making {z}']['x'],
                  'y': _mm[f'Map Making {z}']['y'], 'w': 110, 'h': 110, 'kind': 'cart'})
for r, y in enumerate((267, 388, 508, 629, 749, 869, 986)):
    for c, x in enumerate((174, 291, 407)):
        boxes.append({'id': f'depot.{r * 3 + c + 1}', 'name': f'VP depot {r * 3 + c + 1}', 'x': x, 'y': y, 'w': 113, 'h': 116, 'kind': 'depot'})

# --- the 1470 pieces (Scenario Book)
INFL_START = {'papacy': {'portugal': 1}, 'navarre': {'spain': 1}, 'venice': {'muslim': 1, 'france': 2},
              'genoa': {'portugal': 2}, 'florence': {'france': 1, 'muslim': 2}, 'naples': {'portugal': 1, 'spain': 3}}
# The influence markers, the minors' control and their Allied pieces are drawn
# from game_variables.tm_minors (and papacy_ally), not stored as pieces.
for row, col, face in (('north_africa', 'portugal', 'atwar'), ('portugal', 'spain', 'atwar'), ('portugal', 'france', 'allied'),
                       ('spain', 'france', 'atwar')):
    m = {'kind': 'piece', 'type': 'allied', 'space': f'dip.{row}.{col}'}
    if face == 'atwar': m['face'] = 'back'
    markers0.append(m)
for h, lvl, vp in (('bourbon', 'start', True), ('orleans', 1, True), ('navarre', 'start', False), ('alencon', 'start', True), ('anjou', 1, True), ('armagnac', 2, True)):
    markers0.append({'kind': 'piece', 'type': 'noble_' + h, 'space': f'noble.{h}.{lvl}'})
    if vp: markers0.append({'kind': 'piece', 'type': 'noble_vp_' + h, 'space': f'noble.{h}.5'})
# Scenario Book, 1470, Muslim player: the counters separated from the force pool
# until Turn 4, Muley Hacen Seizes Zahara and the Algiers Regency (set_aside.py)
for ct, v, face, until in (('north_africa.inf.2', 2, 'R', 'turn4'), ('north_africa.inf.1', 1, 'R', 'turn4'),
                           ('north_africa.inf.1', 1, 'M', 'turn4'), ('north_africa.inf.1', 1, 'M', 'turn4'),
                           ('north_africa.ns', 1, 'S', 'turn4'), ('nasrid.inf.4', 4, 'R', 'zahara'),
                           ('north_africa.ns', 1, 'S', 'algiers'), ('north_africa.ns', 1, 'S', 'algiers'),
                           ('north_africa.ns', 1, 'S', 'algiers')):
    markers0.append({'kind': 'unit', 'space': 'set_aside', 'ctype': ct, 'v': v, 'face': face, 'until': until})
# What sat on the power cards (VP markers, card markers, fortresses, corsairs)
# lives in game_variables.tm_vp: the Victory Points tab.

# the setup's control markers must match the shape of their space
SHAPE_OF = {'key': 'square', 'strategic': 'triangle'}
by_id = {r['id']: r for r in spaces}
for m in markers0:
    if m['kind'] == 'control' and m['space'] in by_id:
        want = SHAPE_OF.get(by_id[m['space']]['type'], 'hex')
        if m['shape'] != want:
            print('setup marker shape differs:', m['space'], by_id[m['space']]['type'], m['power'], m['shape'], '->', want)

# Every key and every strategic space held by a major power carries that
# power's square or triangle, its home spaces included (as the squares on the
# home keys do). Berber spaces wait for Turn 4.
have = {m['space'] for m in markers0 if m['kind'] == 'control'}
added = 0
for sp in spaces:
    if sp['type'] not in SHAPE_OF or sp['id'] in have or sp.get('berber'):
        continue
    owner = sp.get('home')
    marker = 'spain' if owner in ('castile', 'aragon') else owner
    if not owner or not POWERS.get(owner, {}).get('player') or not (control.get(marker) or {}).get(SHAPE_OF[sp['type']]):
        continue
    if owner == 'nasrid' and not sp.get('home2'):   # no marker: the space is still a Nasrid home space (Reconquista rules)
        continue
    markers0.append({'kind': 'control', 'space': sp['id'], 'power': marker, 'shape': SHAPE_OF[sp['type']]})
    added += 1
print('home square / triangle markers added:', added)

# ---------------------------------------------------------------- images
src = Image.open(os.path.join(IMG, 'map.jpg')).convert('RGB')
W, H = src.size
# Foix-Navarre: the art prints "3 Political / 5 Military", the rules (20.7) the
# other way round (see the boxes below). Swap the two words so the map reads
# as the rules: 3 Military, 5 Political.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # run with python -I: put this folder back
from tm_navarre_words import swap as _navarre_swap   # moves only the ink: each box keeps its paper
src = _navarre_swap(src, 1.0)
src.resize((4400, round(H * 4400 / W)), Image.LANCZOS).save(os.path.join(OUT_IMG, 'tm-board.webp'), 'WEBP', quality=72, method=5)
src.resize((2400, round(H * 2400 / W)), Image.LANCZOS).save(os.path.join(OUT_IMG, 'tm-board-sm.webp'), 'WEBP', quality=70, method=5)

board = {
    '_source': 'Tanto Monta (GMT 2023) board art; space centres from the unofficial Vassal module 4.1; '
               'seas, ports and connections read off the art (scripts/tm); 1470 setup from the final Scenario Book.',
    'viewBox': f'0 0 {W} {H}', 'image': {'full': 'tm-board.webp?v=3', 'small': 'tm-board-sm.webp?v=3'},
    'powers': POWERS, 'spaces': spaces, 'edges': edges, 'seas': sea_list, 'seaAdjacency': adjacency,
    'boxes': boxes, 'virtualBoxes': virtual_boxes, 'oceanPoints': ocean_points, 'settlements': settlements,
    'pieces': pieces, 'panels': panels, 'aids': aids,
    'catalog': catalog, 'leaders': leaders, 'naos': naos, 'control': control, 'markers': markers,
    'initialMarkers': markers0,
}
json.dump(board, open(OUT_JSON, 'w'), ensure_ascii=False, separators=(',', ':'))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tm_power_boards; tm_power_boards.build(REPO)   # the Power Boards (pictures cut by that script from the photo)
print('spaces', len(spaces), 'edges', len(edges), 'seas', len(sea_list), 'counter kinds', len(catalog),
      'leaders', len(leaders), 'setup markers', len(markers0))
print('json', os.path.getsize(OUT_JSON) // 1024, 'KB; art files', len(os.listdir(OUT_CTR)))
