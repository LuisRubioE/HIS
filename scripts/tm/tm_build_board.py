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
    'spain': ('ESP Control.png', 'Esp Triangulo2.png', 'ESp Hexag.png'),
    'castile': ('ESP Control.png', 'Esp Triangulo2.png', 'ESp Hexag.png'),
    'aragon': ('ESP Control.png', 'Esp Triangulo2.png', 'ESp Hexag.png'),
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
    'corsairs': '62 corsairs marker.png',
    'settlement_portugal': '139 portuguese settlements.png', 'settlement_spain': '23 asentamiento.png',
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

leaders = [{'id': i, 'name': n, 'power': p, 'naval': nav, 'img': save_art(img, 'leader_' + i)}
           for i, n, p, img, nav in LEADERS]
naos = [{'id': i, 'power': p, 'crew': c, 'piracy': pr,
         'img': save_art(f, i), 'img_d': save_art(d, i + '_d')} for p, i, c, pr, f, d in NAOS]
control = {p: {k: (save_art(f, f'control_{p}_{k}') if f else None) for k, f in zip(('square', 'triangle', 'hex'), fs)}
           for p, fs in CONTROL.items()}
markers = {k: save_art(f, 'marker_' + k) for k, f in MARKERS.items()}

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
KEYS = '''paris oporto coimbra lisbon toro segovia toledo plasencia seville valladolid zaragoza valencia barcelona
  malaga granada almeria gibraltar pamplona orleans metz lyon marseille bordeaux milan venice genoa florence
  ragusa rome naples ceuta tangier tlemcen fez marrakech algiers tunis'''.split()
STRATEGIC = '''evora faro trujillo jerez calatrava vitoria vic ampurias zahara loja saint_jean_pied_de_port la_rochelle
  auch avignon modena nice ravenna gaeta garigliano cerignola cagliari palermo messina mallorca tetouan tefza
  agadir constantine taoro galdar'''.split()
FORTIFIED = '''braganza guarda castelo_branco sagres sanabria leon arevalo avila cordoba burgos fuenterrabia calatayud
  villena cartagena lerida gerona setenil baza alhama perpignan poitiers bourges limoges bayonne zara bastia
  l_aquila atella otranto asilah badis alcacer_quibir melilla oran anfa mazagan bejaia benahoare acentejo
  lanzarote anaza la_gomera telde'''.split()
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
for rec in spaces:
    i = rec['id']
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
    # the turn numbers and the Returning Units box under them (read off the art)
    {'id': 'turn_track', 'name': 'Turn Track · Returning Units', 'x': 886, 'y': 287, 'w': 735, 'h': 313},
    {'id': 'fez_caravan', 'name': 'Fez Caravan', 'x': reg['Fez CARAVAN'][0], 'y': reg['Fez CARAVAN'][1], 'w': 130, 'h': 130},
    {'id': 'marrakech_caravan', 'name': 'Marrakech Caravan', 'x': reg['Marrakesh CARAVAN'][0], 'y': reg['Marrakesh CARAVAN'][1], 'w': 130, 'h': 130},
    {'id': 'tlemcen_caravan', 'name': 'Tlemcen Caravan', 'x': reg['TLEMCEN CARAVAN'][0], 'y': reg['TLEMCEN CARAVAN'][1], 'w': 130, 'h': 130},
    {'id': 'built_naos', 'name': 'Built Naos', 'x': reg['Built naos 2'][0], 'y': reg['Built naos 2'][1], 'w': 330, 'h': 140},
    {'id': 'overseas_voyages', 'name': 'Overseas Voyages', 'x': reg['Overseas Voyages'][0], 'y': reg['Overseas Voyages'][1], 'w': 130, 'h': 130},
    {'id': 'pope', 'name': 'Papal Curia', 'x': reg['POPE'][0], 'y': reg['POPE'][1], 'w': 150, 'h': 150},
]
# Off-board boxes: the cards that sit on the map in the printed game
virtual_boxes = [
    {'id': 'england_garrison', 'name': 'Garrison against England', 'power': 'france'},
    {'id': 'war_burgundy', 'name': 'War against Burgundy', 'power': 'france', 'card': 'TM-??'},
    {'id': 'war_brittany', 'name': 'War in Brittany (Mad War)', 'power': 'france'},
    {'id': 'tribal_insurrection', 'name': 'Tribal Insurrection', 'power': 'portugal'},
    {'id': 'ottoman_venetian_war', 'name': 'Ottoman-Venetian War', 'power': None},
    {'id': 'djerba', 'name': 'Djerba corsair box', 'power': 'tunis'},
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
    ('zaragoza', 'aragon', 'R4 M4 C1 SCM', ['ferdinand_aragon']),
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
    ('ancona', 'france', 'HCM', []), ('pope', 'france', 'HCM', []),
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

# the setup's control markers must match the shape of their space
SHAPE_OF = {'key': 'square', 'strategic': 'triangle'}
by_id = {r['id']: r for r in spaces}
for m in markers0:
    if m['kind'] == 'control' and m['space'] in by_id:
        want = SHAPE_OF.get(by_id[m['space']]['type'], 'hex')
        if m['shape'] != want:
            print('setup marker shape differs:', m['space'], by_id[m['space']]['type'], m['power'], m['shape'], '->', want)

# ---------------------------------------------------------------- images
src = Image.open(os.path.join(IMG, 'map.jpg')).convert('RGB')
W, H = src.size
src.resize((4400, round(H * 4400 / W)), Image.LANCZOS).save(os.path.join(OUT_IMG, 'tm-board.webp'), 'WEBP', quality=72, method=5)
src.resize((2400, round(H * 2400 / W)), Image.LANCZOS).save(os.path.join(OUT_IMG, 'tm-board-sm.webp'), 'WEBP', quality=70, method=5)

board = {
    '_source': 'Tanto Monta (GMT 2023) board art; space centres from the unofficial Vassal module 4.1; '
               'seas, ports and connections read off the art (scripts/tm); 1470 setup from the final Scenario Book.',
    'viewBox': f'0 0 {W} {H}', 'image': {'full': 'tm-board.webp', 'small': 'tm-board-sm.webp'},
    'powers': POWERS, 'spaces': spaces, 'edges': edges, 'seas': sea_list, 'seaAdjacency': adjacency,
    'boxes': boxes, 'virtualBoxes': virtual_boxes, 'oceanPoints': ocean_points, 'settlements': settlements,
    'catalog': catalog, 'leaders': leaders, 'naos': naos, 'control': control, 'markers': markers,
    'initialMarkers': markers0,
}
json.dump(board, open(OUT_JSON, 'w'), ensure_ascii=False, separators=(',', ':'))
print('spaces', len(spaces), 'edges', len(edges), 'seas', len(sea_list), 'counter kinds', len(catalog),
      'leaders', len(leaders), 'setup markers', len(markers0))
print('json', os.path.getsize(OUT_JSON) // 1024, 'KB; art files', len(os.listdir(OUT_CTR)))
