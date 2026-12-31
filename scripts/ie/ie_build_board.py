"""Imperial Elegy: build the CASTLE board from the official Vassal module.

    python -I scripts/ie/ie_build_board.py VMOD_DIR BETA_VMOD_DIR REPO

VMOD_DIR is the unpacked official module (1.0.0), BETA_VMOD_DIR the 1.1.0
beta (ten more zones). Writes the board art, the counter art and
frontend/castle/static/data/ie-board.json, as tm_build_board.py does for TM.

What comes from where:
  spaces        ie_spaces.py (rules 3.0-4.7, read off the art) and
                data/ie-positions.json (ie_positions.py: module zones snapped
                to the art)
  connections   data/ie-connections-raw.json (ie_connections.py) corrected by
                hand in data/ie-connection-fixes.json
  ports         PORTS below: every anchor on the art, by colour
  boxes, tracks the module's zones where it has them, else measured off the art
  counters      the module's own art; army numbers and the reserve badge,
                which Vassal draws at run time, are baked in
  setup         Playbook, Scenario 1 - Campaign (1850)
"""
import json, os, re, sys
import xml.etree.ElementTree as ET
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # run with python -I
from ie_spaces import SPACES
from ie_connections import LINKS

Image.MAX_IMAGE_PIXELS = None
VMOD, BETA, REPO = sys.argv[1], sys.argv[2], sys.argv[3]
IMG = os.path.join(VMOD, 'images')
HERE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(REPO, 'frontend', 'castle', 'static')
OUT_CTR = os.path.join(STATIC, 'img', 'ie')
OUT_PNL = os.path.join(STATIC, 'img', 'ie-panels')
for d in (OUT_CTR, OUT_PNL):
    os.makedirs(d, exist_ok=True)
FONT = '/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf'
short = lambda e: e.tag.split('.')[-1]


def slug(s):
    return re.sub(r'[^a-z0-9]+', '_', s.lower()).strip('_')


# ---------------------------------------------------------------- module zones
def module_maps(vmod):
    """{map or display name: {zone name: [(x, y)...]}}"""
    r = ET.parse(os.path.join(vmod, 'buildFile.xml')).getroot()
    out = {}
    for m in r.iter():
        if short(m) in ('Map', 'WidgetMap', 'PrivateMap'):
            zs = {}
            for z in m.iter():
                if short(z) == 'Zone':
                    zs.setdefault(z.attrib['name'].strip(), [tuple(map(int, p.split(','))) for p in z.attrib['path'].split(';')])
            out[m.attrib.get('mapName')] = zs
    return out


ZONES = module_maps(VMOD)
BETA_ZONES = module_maps(BETA)


def bbox(pts):
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def rect(pts, **kw):
    x0, y0, x1, y1 = bbox(pts)
    return dict(x=round((x0 + x1) / 2), y=round((y0 + y1) / 2), w=x1 - x0, h=y1 - y0, **kw)


# ---------------------------------------------------------------- powers
POWERS = {
    'germany': {'name': 'Germany', 'short': 'GE', 'color': '#4a4a4a', 'player': True},
    'uk':      {'name': 'United Kingdom', 'short': 'UK', 'color': '#b3262b', 'player': True},
    'france':  {'name': 'France', 'short': 'FR', 'color': '#1f6fb0', 'player': True},
    'austria': {'name': 'Austria-Hungary', 'short': 'AU', 'color': '#e3b11f', 'player': True},
    'russia':  {'name': 'Russia', 'short': 'RU', 'color': '#e9e4d8', 'player': True},
    'ottoman': {'name': 'Ottoman Empire', 'short': 'OT', 'color': '#1d7a3a', 'player': True},
}
MINORS = {
    'belgium': 'Belgium', 'netherlands': 'Netherlands', 'denmark': 'Denmark', 'hanover': 'Hanover', 'saxony': 'Saxony',
    'bavaria': 'Bavaria', 'sardinia': 'Sardinia-Piedmont', 'tuscany': 'Tuscany', 'papal_states': 'Papal States',
    'two_sicilies': 'Kingdom of the Two Sicilies', 'romania': 'Romania', 'greece': 'Greece', 'serbia': 'Serbia',
    'bosnia': 'Bosnia', 'bulgaria': 'Bulgaria', 'egypt': 'Egypt', 'persia': 'Persia', 'qing': 'Qing China', 'japan': 'Japan',
    'mexico': 'Mexico', 'usa': 'United States', 'csa': 'Confederate States', 'italy': 'Kingdom of Italy', 'poland': 'Poland',
    'ireland': 'Ireland', 'india': 'India', 'rebels': 'Rebels',
}
for k, n in MINORS.items():
    POWERS[k] = {'name': n, 'color': '#8e6fae', 'player': False}
ART = {'germany': 'GE', 'uk': 'UK', 'france': 'FR', 'austria': 'AU', 'russia': 'RU', 'ottoman': 'OT'}

# ---------------------------------------------------------------- the map
X0, Y0, X1, Y1 = 482, 548, 7160, 4910          # the board's paper inside the wooden frame
src = Image.open(os.path.join(IMG, 'Map-World f.jpg')).convert('RGB').crop((X0, Y0, X1, Y1))
src.resize((5600, round(src.height * 5600 / src.width)), Image.LANCZOS).save(os.path.join(STATIC, 'img', 'ie-board.webp'), 'WEBP', quality=74, method=5)
src.resize((2600, round(src.height * 2600 / src.width)), Image.LANCZOS).save(os.path.join(STATIC, 'img', 'ie-board-sm.webp'), 'WEBP', quality=70, method=5)

POS = json.load(open(os.path.join(HERE, 'data', 'ie-positions.json')))

# Every anchor on the art, by colour (3.2.7): the sea each port opens onto.
PORTS = {
    'north_atlantic': 'scotland ireland wales london brittany picardy aquitaine belgium netherlands hanover schleswig denmark '
                      'canada the_south mexico morocco gibraltar west_africa',
    'baltic': 'finland st_petersburg riga prussia pomerania schleswig denmark',
    'west_med': 'provence piedmont tuscany naples morocco gibraltar algeria tunisia malta tripoli',
    'east_med': 'croatia greece macedonia dardanelles izmir rhodes cyprus syria benghazi egypt',
    'black_sea': 'istanbul sevastopol',
    'south_atlantic': 'west_africa nigeria cameroon west_congo southwest_africa south_africa',
    'indian': 'qajar_persia oman aden balochistan india bengal singapore australia kuwait east_africa somalia madagascar south_africa egypt',
    'pacific': 'russian_far_east korea manchuria japan shandong shanghai guangzhou hong_kong indochina singapore caroline_islands new_guinea',
    'sc_pacific': 'caroline_islands new_guinea australia new_caledonia fiji',
}
SUEZ_PORTS = {('egypt', 'indian')}                 # only once the Suez Canal is built (3.4.3)
SEAS = [  # id, name, module zone, European waters (3.2.9)
    ('north_atlantic', 'North Atlantic', 'North Atlantic Box', True),
    ('baltic', 'Baltic Sea', 'Baltic Sea Box', True),
    ('west_med', 'Western Mediterranean', 'Western Mediterranean Box', True),
    ('east_med', 'Eastern Mediterranean', 'Eastern Mediterranean Box', True),
    ('black_sea', 'Black Sea', 'Black Sea Box', True),
    ('south_atlantic', 'South Atlantic', 'South Atlantic Box', False),
    ('indian', 'Indian Ocean', 'Indian Ocean Box', False),
    ('pacific', 'Pacific Ocean', 'Pacific Ocean Box', False),
    ('sc_pacific', 'South & Central Pacific', 'South & Central Pacific Ocean Box', False),
]
SEA_EDGES = [('north_atlantic', 'baltic'), ('north_atlantic', 'west_med'), ('north_atlantic', 'south_atlantic'),
             ('west_med', 'east_med'), ('west_med', 'south_atlantic'), ('east_med', 'black_sea'),
             ('south_atlantic', 'indian'), ('south_atlantic', 'sc_pacific'), ('indian', 'pacific'), ('pacific', 'sc_pacific'),
             ('east_med', 'indian')]
SEA_EDGE_NOTE = {('east_med', 'black_sea'): 'through the Dardanelles (3.4.1)', ('east_med', 'indian'): 'once the Suez Canal is built (3.4.3)'}

mz = ZONES['Main Map']
port_of = {}
for sea, ids in PORTS.items():
    for sid in ids.split():
        assert sid in SPACES, sid
        port_of.setdefault(sid, []).append(sea)

spaces = []
for sid, (name, typ, home, owner, nat, unif, fp, mp, cont, _) in SPACES.items():
    p = POS[sid]
    s = {'id': sid, 'name': name, 'type': typ, 'home': home, 'x': p['x'], 'y': p['y'], 'w': p['w'], 'h': p['h'], 'map': mp, 'cont': cont}
    if owner: s['owner'] = owner
    if nat: s['nat'] = nat
    if unif: s['unif'] = unif
    if fp: s['fp'] = fp
    if sid in port_of:
        s['ports'] = port_of[sid]
        if any((sid, z) in SUEZ_PORTS for z in port_of[sid]):
            s['suezPort'] = 'indian'
    if sid in ('egypt', 'great_sand_sea', 'sinai'): s['egyptian'] = True          # 3.4.4
    if sid in ('tripoli', 'benghazi'): s['tripolitania'] = True
    if sid == 'the_south': s['outOfPlay'] = True                                    # 3.4.5
    spaces.append(s)

seas = []
for sid, name, zone, eu in SEAS:
    seas.append(rect(mz[zone], id=sid, name=name, european=eu))

# connections: the tracer's, corrected by hand
raw = json.load(open(os.path.join(HERE, 'data', 'ie-connections-raw.json')))['connections']
fx = json.load(open(os.path.join(HERE, 'data', 'ie-connection-fixes.json')))
key = lambda a, b: '|'.join(sorted((a, b)))
removed = {key(*p) for p in fx['remove']}
E = {}
for c in raw:
    k = key(c['a'], c['b'])
    if k not in removed:
        E[k] = fx['kind'].get(k, c['kind'])
for a, b, kd in fx['add']:
    E[key(a, b)] = kd
# a bracket stands for the spaces on the other map: a line to it joins those spaces
edges, seen = [], set()
for k, kind in sorted(E.items()):
    a, b = k.split('|')
    ends_a = LINKS[a][2] if a in LINKS else [a]
    ends_b = LINKS[b][2] if b in LINKS else [b]
    for x in ends_a:
        for y in ends_b:
            if x == y: continue
            kk = key(x, y)
            if kk in seen: continue
            seen.add(kk)
            e = {'a': min(x, y), 'b': max(x, y), 'kind': kind}
            if a in LINKS or b in LINKS: e['crossMap'] = True
            edges.append(e)
# the brackets themselves are drawn on the art; nothing more to keep of them
# A bracket's line is one line for several spaces (the Asia map's Urals bracket
# carries Moscow's Trans-Siberian Railroad for St Petersburg and Tsaritsyn too),
# so a kind can also be fixed on the connection it becomes.
for e in edges:
    e['kind'] = fx.get('kind_final', {}).get(key(e['a'], e['b']), e['kind'])

# ---------------------------------------------------------------- boxes and tracks on the map
boxes = []
def box(id_, name, x, y, w, h, kind, **kw):
    boxes.append(dict(id=id_, name=name, x=round(x), y=round(y), w=round(w), h=round(h), kind=kind, **kw))

b = rect(BETA_ZONES['Main Map']['End Phase Build Box'])   # the stable module's zone is off to the right
box('build_box', 'End Phase Build Box', b['x'], b['y'], b['w'], b['h'], 'box')
ax0, ay0, ax1, ay1 = bbox(mz['The Alliance Track'])
for i, (aid, an) in enumerate([('ta_committed', 'Triple Alliance (committed)'), ('ta_aligned', 'Triple Alliance (aligned)'),
                               ('neutral', 'Neutral'), ('te_aligned', 'Triple Entente (aligned)'), ('te_committed', 'Triple Entente (committed)')]):
    cw = (ax1 - ax0) / 5
    box('alliance.' + aid, 'Alliance Track: ' + an, ax0 + cw * (i + 0.5), (ay0 + ay1) / 2, cw - 16, ay1 - ay0 - 16, 'alliance')
q = mz['Wartime Initiative Order']        # a slanted strip of seven boxes
for i in range(7):
    t = (i + 0.5) / 7
    tx = q[0][0] + (q[1][0] - q[0][0]) * t; ty = q[0][1] + (q[1][1] - q[0][1]) * t
    bx = q[3][0] + (q[2][0] - q[3][0]) * t; by = q[3][1] + (q[2][1] - q[3][1]) * t
    box(f'initiative.{i + 1}', f'Wartime Initiative Order: {i + 1}' + (' (US / Italy)' if i == 6 else ''), (tx + bx) / 2 + 12, (ty + by) / 2 + 22, 130, 150, 'track')
for i in range(7):        # measured off the art
    box(f'turn.{i + 1}', f'Turn Track: {i + 1} ({1850 + 10 * i}s)', 5917 + 179.5 * i, 3540, 128, 128, 'track')
for i in range(6):
    box(f'gwturn.{i}', f'Great War Turn Track: {i}', 5917 + 180 * i, 3760, 128, 128, 'track')
    box(f'wtt.{i}', f'World Tension Track: {i}', 5919 + 180.4 * i, 3973, 128, 128, 'track')
FLASHPOINTS = [('italy', 'Italy'), ('china_japan', 'Qing China and Japan'), ('germany', 'Germany'), ('africa', 'Africa'),
               ('balkans', 'Balkans'), ('central_europe', 'Central Europe'), ('low_countries', 'Low Countries'),
               ('great_game', 'Great Game'), ('caucasus', 'Caucasus'), ('suez', 'Suez Canal'),
               ('power_projection_1', 'Power Projection (1st)'), ('power_projection_2', 'Power Projection (2nd)')]
for i, (fid, fn) in enumerate(FLASHPOINTS):
    box(f'fp.{fid}', f'Flashpoint Track: {fn}', 6017 + 160.4 * (i - 5), 4248, 146, 146, 'track')
for i in range(16):
    r_, c_ = divmod(i, 8)
    box(f'vp.{i}', f'VP and Power Projection Track: {i}', 5877 + 74 + 148 * c_, 4592 + 146 * r_, 136, 130, 'track')
box('event.italy', 'Italy Unified?', 1875, 2817, 180, 180, 'event')
box('event.berlin', 'Berlin Conference Played?', 1237, 3694, 175, 175, 'event')
box('event.suez', 'Suez Canal?', 4371, 4263, 185, 185, 'event')
box('reserve.poland', 'Polish Reserve Armies Holding Box', 5896, 3245, 330, 270, 'box')
box('reserve.italy', 'Italian Reserve Armies Holding Box', 6256, 3245, 330, 270, 'box')

# ---------------------------------------------------------------- counter art
_art_done = {}
def save_art(files, name, size=112, label=None, reserve=False):
    """Compose one counter face (module images stacked, optional army
    number and reserve badge, as Vassal draws them) into a small webp."""
    if isinstance(files, str): files = [files]
    key_ = (tuple(files), label, reserve, size)
    if key_ in _art_done: return _art_done[key_]
    base = None
    for f in files:
        p = os.path.join(IMG, f)
        if not os.path.exists(p): raise SystemExit(f'missing art: {f}')
        im = Image.open(p).convert('RGBA')
        if base is None: base = im
        else: base.alpha_composite(im.resize(base.size) if im.size != base.size else im)
    w, h = base.size
    if label:
        d = ImageDraw.Draw(base)
        F = ImageFont.truetype(FONT, round(h * 0.17))
        tw = d.textlength(label, font=F)
        d.text(((w - tw) / 2, h * 0.585), label, font=F, fill=(255, 255, 255), stroke_width=2, stroke_fill=(40, 28, 20))
    if reserve:
        rb = Image.open(os.path.join(IMG, 'Mkr Reserve Army.jpg')).convert('RGBA')
        rb = rb.resize((round(w * 0.15), round(w * 0.15)))
        base.alpha_composite(rb, (round(w * 0.06), round(h * 0.73)))
    base.thumbnail((size, size), Image.LANCZOS)
    fn = slug(name) + '.webp'
    base.save(os.path.join(OUT_CTR, fn), 'WEBP', quality=88, method=6)
    _art_done[key_] = fn
    return fn


pieces = {}
def piece(t, name, faces, group, power=None, count=1, face_names=None, size=112, labels=None, reserve=False, **kw):
    """faces: list of image files (or lists of files to stack), front first."""
    imgs = []
    for i, f in enumerate(faces):
        lab = labels[i] if labels else None
        imgs.append(save_art(f, f'{t}_{i}', size, lab, reserve))
    pc = {'name': name, 'group': group, 'faces': imgs}
    if face_names: pc['faceNames'] = face_names
    if power: pc['power'] = power
    if count > 1: pc['count'] = count
    pc.update(kw)
    pieces[t] = pc


def ordinal(n): return f'{n}{"th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")}'

FULL_RED = ['full strength', 'reduced']
# (power, armies, reserves, squadrons, dreadnoughts, EC, EF, elite colonial EF)
UNITS = {
    'germany': dict(army=('Army GE.png', 'Army GE B.png', range(1, 6)), reserve=range(6, 17),
                    sq=('Sq GE.png', 'Sq GE B.png', 4), dn=('Dn GE.png', 'Dn GE B.png', 4), ec=('GE Elite CORPS.png', 4),
                    ef=('GE EXP Force.png', 4), col=('GE Elite Col Inf.png', 'GE Elite Col Inf b.png')),
    'uk':      dict(army=('Army UK.png', 'Army UK B.png', range(2, 6)), reserve=range(0),
                    sq=('Sq UK 2.png', 'Sq UK 2 b.png', 6), dn=('Dn UK 3.png', 'Dn UK 3 b.png', 6), ec=('UK Elite Corps.png', 2),
                    ef=('UK Exp Force.png', 5), col=('UK Exp Force 1 DRM.png', 'UK Exp Force 1 DRM b.png')),
    'france':  dict(army=('Army France.png', 'Army France b.png', range(1, 6)), reserve=range(6, 15),
                    sq=('Sq FR 2.png', 'Sq FR 1.png', 4), dn=('Dn FR 3.png', 'Dn FR 2.png', 4), ec=('FR Elite Corps.png', 3),
                    ef=('FR Exp Force.png', 4), col=('FR Elite Col EF.png', 'FR Elite Col EF 1 step.png')),
    'austria': dict(army=('Army AU.png', 'Army AU B.png', range(1, 6)), reserve=range(6, 15),
                    sq=('Sq AU 2.png', 'Sq AU B.png', 2), dn=('Dn AU 3.png', 'Dn AU 3 b.png', 2), ec=('AU Elite Corps.png', 2),
                    ef=('AU Exp Force.png', 1), col=None),
    'russia':  dict(army=('Army RU.png', 'Army RU Back.png', range(1, 7)), reserve=range(7, 18),
                    sq=('RU Sq.png', 'RU Sq B.png', 4), dn=('RU Dn.png', 'RU Dn B.png', 4), ec=('RU Elite Corp.png', 2),
                    ef=('RU Exp Force.png', 3), col=('RU Elite Col EF.png', 'RU Elite Col EF b.png')),
    'ottoman': dict(army=('OT Army.png', 'OT Army b.png', range(1, 5)), reserve=range(5, 7),
                    sq=('OT Sq.png', 'OT Sq B.png', 2), dn=('OT Dn.png', 'OT Dn B.png', 2), ec=('OT Elite Corps.png', 1),
                    ef=('OT Exp Force.png', 1), col=None),
}
DIPLO = {'germany': ('GE Influence ally.png', 'GE Ally.png'), 'uk': ('UK Influence Blue.png', 'UK Ally.png'),
         'france': ('FR Influence Blue.png', 'FR Ally.png'), 'austria': ('AU Ally B.png', 'AU Ally.png'),
         'russia': ('Ru Influence Blue.png', 'RU Ally.png'), 'ottoman': ('OT Ally B.png', 'OT Ally.png')}
TRUCE = {'germany': 'GE {} Turn Truce.png', 'uk': 'UK {} Turn Truce.png', 'france': 'Fr {} Turn Truce.png',
         'austria': 'AU {} Turn Truce.png', 'russia': 'RU {} turn truce.png', 'ottoman': 'OT {} Turn Truce.png'}
INFL_N = {'germany': 4, 'uk': 4, 'france': 4, 'austria': 4, 'russia': 5, 'ottoman': 4}
TRACK_ART = {  # stability, manpower, industry, territorial keys, colonial keys
    'germany': ('GE Stability.png', 'GE Manpower.png', 'GE Industry.png', 'GE Keys.png', 'GE Colonial Keys.png'),
    'uk': ('UK Stability.png', 'UK Manpower.png', 'UK Industry.png', 'UK Territorial Keys.png', 'UK Colonial Keys.png'),
    'france': ('FR Stability.png', 'FR Manpower.png', 'FR Industry.png', 'FR Keys.png', 'FR Colonial Keys.png'),
    'austria': ('AU Stability.png', 'AU Manpower.png', 'AU Industry.png', 'AU Keys.png', None),
    'russia': ('RU Stability.png', 'RU Manpower.png', 'RU Industry.png', 'RU Territorial Keys.png', None),
    'ottoman': ('Ot Stability.png', 'OT Turkish Manpower.png', 'Ot Industry.png', 'OT all other Keys.png', 'Ot Arab Keys.png'),
}
ALLIANCE = {'germany': 'GE Alliance.png', 'uk': 'UK Alliance Blue.png', 'france': 'FR Alliance Blue.png', 'austria': 'AU Alliance.png',
            'russia': 'RU Alliance.png', 'ottoman': 'OT Alliance.png'}

for p, u in UNITS.items():
    a = ART[p]; nm = POWERS[p]['name']
    full, red, ids = u['army']
    for n in ids:
        piece(f'{p}_army_{n}', f'{nm} {ordinal(n)} Army', [full, red], 'army', p, face_names=FULL_RED, labels=[ordinal(n)] * 2, army=n)
    for n in u['reserve']:
        piece(f'{p}_army_{n}', f'{nm} {ordinal(n)} Army (reserve)', [full, red], 'army', p, face_names=FULL_RED,
              labels=[ordinal(n)] * 2, reserve=True, army=n, reserveArmy=True)
    piece(f'{p}_sq', f'{nm} squadron', [u['sq'][0], u['sq'][1]], 'naval', p, u['sq'][2], FULL_RED, size=128)
    piece(f'{p}_dn', f'{nm} dreadnought', [u['dn'][0], u['dn'][1]], 'naval', p, u['dn'][2], FULL_RED, size=128)
    piece(f'{p}_ec', f'{nm} Elite Corps', [u['ec'][0]], 'ec', p, u['ec'][1])
    piece(f'{p}_ef', f'{nm} Expeditionary Force', [u['ef'][0]], 'ef', p, u['ef'][1], size=96)
    if u['col']:
        piece(f'{p}_colef', f'{nm} elite colonial EF', list(u['col']), 'ef', p, face_names=['full', 'used'], size=96)
    piece(f'{p}_infl', f'{nm} influence / control', [f'{a} Influence.png', f'{a} Control.png'], 'influence', p, 99,
          ['influence', 'control'])
    piece(f'{p}_dipl', f'{nm} diplomacy / ally', list(DIPLO[p]), 'diplomacy', p, 5, ['diplomacy', 'ally'])
    piece(f'{p}_truce', f'{nm} truce', [TRUCE[p].format(1), TRUCE[p].format(2)], 'truce', p, 3, ['1 turn', '2 turns'])
    piece(f'{p}_wb', f'{nm} war budget', [f'{a} War Budget.png'], 'track', p)
    piece(f'{p}_cpchain', f'{nm} CP chain', [f'{a} CP Chain.png'], 'marker', p)
    piece(f'{p}_jno', f'{nm} joint naval operation', [f'{a} Joint Naval Op.png'], 'marker', p)
    piece(f'{p}_pp', f'{nm} power projection', [f'{a} Power Projection.png'], 'track', p)
    piece(f'{p}_vp', f'{nm} VPs', [f'{a} VPs.png'], 'track', p)
    piece(f'{p}_ind', f'{nm} industrialization', ['IND Card.png', 'ind Auto.png'], 'marker', p, face_names=['card played', 'auto industrialization'])
    piece(f'{p}_alliance', f'{nm} alliance', [ALLIANCE[p]], 'track', p)
    piece(f'{p}_initiative', f'{nm} wartime initiative', [f'{a} Wartime Initiative.png'], 'track', p)
    piece(f'{p}_occupied', f'{nm} occupied', [f'{a} Occupied.png'], 'occupied', p, 99)
    piece(f'{p}_mpit_ta', f'{nm} Triple Alliance influence', [f'{a} TA Influence.png', f'{a} TA Influence +10.png'], 'mpit', p, face_names=['', '+10'])
    piece(f'{p}_mpit_te', f'{nm} Triple Entente influence', [f'{a} TE Influence.png', f'{a} TE Influence +10.png'], 'mpit', p, face_names=['', '+10'])
    piece(f'{p}_mpit_neutral', f'{nm} neutral influence', ['Neutral Influence.png', 'Neutral Influence +10.png'], 'mpit', p, face_names=['', '+10'])
    st, mp, ind, tk, ck = TRACK_ART[p]
    piece(f'{p}_stability', f'{nm} stability', [st], 'track', p)
    piece(f'{p}_manpower', f'{nm} manpower' if p not in ('uk', 'ottoman') else f'{nm} {"British" if p == "uk" else "Turkish"} manpower', [mp], 'track', p)
    piece(f'{p}_industry', f'{nm} industry', [ind], 'track', p)
    piece(f'{p}_tkeys', f'{nm} {"keys" if p in ("russia",) else "all other keys" if p == "ottoman" else "territorial keys"}', [tk], 'track', p)
    if ck:
        piece(f'{p}_ckeys', f'{nm} {"Arab" if p == "ottoman" else "colonial"} keys', [ck], 'track', p)

# player specials (33.0)
piece('uk_army_1', 'United Kingdom 1st Army (British)', ['Army 1st UK.png', 'Army UK B.png'], 'army', 'uk', face_names=FULL_RED,
      labels=[None, '1st'], army=1)
for n in range(1, 5):
    piece(f'uk_indian_{n}', f'UK {ordinal(n)} Indian Army', ['Army UK IND.png', 'Army UK IND B.png'], 'army', 'uk', face_names=FULL_RED,
          labels=[ordinal(n)] * 2, indian=True)
piece('uk_cw', 'UK Commonwealth Army', ['Army UK CW.png', 'Army UK CW B.png'], 'army', 'uk', face_names=FULL_RED)
piece('uk_colmanpower', 'United Kingdom colonial manpower', ['UK Colonial Manpower.png'], 'track', 'uk')
piece('uk_india', 'India stability', ['India Stable.png', 'India Unstable.png'], 'marker', 'uk', face_names=['stable', 'unstable'])
piece('uk_india_fort', 'Indian Fort', ['Fort 1 ind.png', 'Fort 2 ind.png'], 'fort', 'uk', face_names=['level 1', 'level 2'])
piece('france_zouave', 'Zouaves', ['FR Zouave.png', 'FR Zouave b.png'], 'ef', 'france', face_names=['full', 'used'], size=96)
piece('france_government', 'French government', ['FR Second Empire.png', 'Third Republic.png', 'Third Republic Used.png'], 'marker', 'france',
      face_names=['Second Empire', 'Third Republic', 'Third Republic (used)'])
piece('france_city_of_light', 'City of Light', ['City of Lights 0.jpg', 'City of Lights 1.png', 'City of Lights 2.png', 'City of Lights 3.png',
      'City of Lights 4.png'], 'marker', 'france', face_names=['0', '1', '2', '3', '4'])
piece('austria_sq_nar', 'Austria-Hungary squadron (Naval Arms Race)', ['Sq AU NAR 2.png', 'Sq AU NAR 1.png'], 'naval', 'austria', 2, FULL_RED, size=128)
piece('austria_dn_nar', 'Austria-Hungary dreadnought (Naval Arms Race)', ['Dn AU 3 NAR.png', 'Dn AU 3 b.png'], 'naval', 'austria', 2, FULL_RED, size=128)
piece('austria_citizenship', 'Austrian rights / citizenship', ['AU Rights Granted.png', 'AU Full Citizenship.png'], 'marker', 'austria', 8,
      ['rights granted', 'full citizenship'])
piece('russia_tsrr', 'Trans-Siberian Railroad', ['Mkr- Trans-Siberian RR x.png', 'Mkr- Trans-Siberian RR.png'], 'marker', 'russia',
      face_names=['incomplete', 'complete'])
for n in (7, 8):
    piece(f'ottoman_army_{n}', f'Ottoman {ordinal(n)} Army (Arab)', ['OT Arab Army.png', 'OT Arab Army b.png'], 'army', 'ottoman',
          face_names=FULL_RED, labels=[ordinal(n)] * 2, army=n, arab=True)
for n in (9, 10):
    piece(f'ottoman_army_{n}', f'Ottoman {ordinal(n)} Army (Arab reserve)', ['OT Arab Army.png', 'OT Arab Army b.png'], 'army', 'ottoman',
          face_names=FULL_RED, labels=[ordinal(n)] * 2, reserve=True, army=n, arab=True, reserveArmy=True)
piece('ottoman_sq_nar', 'Ottoman squadron (Naval Arms Race)', ['OT Sq NAR.png', 'OT Sq NAR B.png'], 'naval', 'ottoman', 2, FULL_RED, size=128)
piece('ottoman_dn_nar', 'Ottoman dreadnought (Naval Arms Race)', ['OT Dn NAR B.png'], 'naval', 'ottoman', 2, size=128)
piece('ottoman_ec_yt', 'Ottoman Elite Corps (Young Turks)', ['OT Elite Corps YT.png'], 'ec', 'ottoman')
piece('ottoman_arabmanpower', 'Ottoman Arab manpower', ['OT Arab Manpower.png'], 'track', 'ottoman')
piece('ottoman_jihad', 'Jihad', ['Jihad.png'], 'marker', 'ottoman', 3)

# minor powers and the two non-player majors
MINOR_ARMIES = [  # type, name, power, art (full, reduced), how many
    ('belgium', 'Belgian Army', 'belgium', 'Belgum Army', 1), ('netherlands', 'Dutch Army', 'netherlands', 'Netherlands Army', 1),
    ('denmark', 'Danish Army', 'denmark', 'Denmark Army', 1), ('hanover', 'Hanoverian Army', 'hanover', 'Hanover Army', 1),
    ('saxony', 'Saxon Army', 'saxony', 'Saxony Army', 1), ('bavaria', 'Bavarian Army', 'bavaria', 'Barvia Army', 1),
    ('piedmont', 'Piedmontese Army', 'sardinia', 'Piedmont Army', 2), ('tuscany', 'Tuscan Army', 'tuscany', 'Tuscany Army', 1),
    ('papal', 'Papal Army', 'papal_states', 'Vatican Army', 1), ('naples', 'Neapolitan Army', 'two_sicilies', 'Naples Army', 2),
    ('romania', 'Romanian Army', 'romania', 'Romanian Army', 2), ('greece', 'Greek Army', 'greece', 'Greek Army', 2),
    ('serbia', 'Serbian Army', 'serbia', 'Serbia Army', 2), ('bosnia', 'Bosnian Army', 'bosnia', 'Bos-Heg Army', 1),
    ('bulgaria', 'Bulgarian Army', 'bulgaria', 'Bulgaria Army', 2), ('egypt', 'Egyptian Army', 'egypt', 'Egypy Army', 1),
    ('persia', 'Persian Army', 'persia', 'Persia Army', 1), ('china', 'Chinese Army', 'qing', 'China Army', 1),
    ('japan', 'Japanese Army', 'japan', 'Japan Army', 2), ('poland', 'Polish Army', 'poland', 'Poland Army', 3),
    ('italy', 'Italian Army', 'italy', 'Italy Army', 3), ('usa', 'US Army', 'usa', 'USA Army', 3),
    ('generic', 'Minor power army', None, 'MP Army', 4),
    ('ethiopia', 'Ethiopian Army (rebels)', 'rebels', 'Ethiopia Army', 1), ('zulu', 'Zulu Army (rebels)', 'rebels', 'Zulu Army', 1),
    ('mahdi', 'Mahdist Army (rebels)', 'rebels', 'Mah Army', 1), ('boxer', 'Boxer Army (rebels)', 'rebels', 'Boxer Army', 3),
    ('irish', 'Irish rebels', 'rebels', 'Irish Army', 1), ('sepoy', 'Sepoy rebels', 'rebels', 'India Army', 1),
]
REBEL_TYPES = {'ethiopia', 'zulu', 'mahdi', 'boxer'}   # 21.0: always rebels, marked with a dagger
for t, nm, pw, art, n in MINOR_ARMIES:
    fr = f'{art}.png'; rd = f'{art} b.png'
    if n == 1:
        piece(f'm_{t}_army', nm, [fr, rd], 'army', pw, face_names=FULL_RED, minor=True, alwaysRebel=t in REBEL_TYPES or None)
    else:
        for k in range(1, n + 1):
            if t == 'generic':
                piece(f'm_{t}_army_{k}', nm, [fr, rd], 'army', pw, face_names=FULL_RED, minor=True)
                continue
            res = (t in ('italy', 'poland') and k >= 4)
            piece(f'm_{t}_army_{k}', f'{nm} {ordinal(k)}' + (' (reserve)' if res else ''), [fr, rd], 'army', pw, face_names=FULL_RED,
                  labels=[ordinal(k)] * 2, reserve=res, minor=True, alwaysRebel=t in REBEL_TYPES or None)
for k in (4, 5):
    piece(f'm_italy_army_{k}', f'Italian Army {ordinal(k)} (reserve)', ['Italy Army.png', 'Italy Army b.png'], 'army', 'italy',
          face_names=FULL_RED, labels=[ordinal(k)] * 2, reserve=True, minor=True)
    piece(f'm_poland_army_{k}', f'Polish Army {ordinal(k)} (reserve)', ['Poland Army.png', 'Poland Army b.png'], 'army', 'poland',
          face_names=FULL_RED, labels=[ordinal(k)] * 2, reserve=True, minor=True)
for pc in pieces.values():
    if pc.get('alwaysRebel') is None: pc.pop('alwaysRebel', None)
piece('m_generic_ec', 'Minor power Elite Corps', ['MP Elite Corps.png'], 'ec', None, 5, minor=True)
piece('m_poland_ec', 'Polish Elite Corps', ['POL Elite Corps.png'], 'ec', 'poland', minor=True)
MINOR_NAVAL = [('denmark', 'Danish squadron', 'denmark', 'Sq Denmark 2.png', 'Denmark Squadron b.png', 1),
               ('greece', 'Greek squadron', 'greece', 'Sq Greek 2.png', 'Greek Squadron b.png', 1),
               ('naples', 'Neapolitan squadron', 'two_sicilies', 'Sq Naples 2.png', 'Naples Squadron b.png', 1),
               ('netherlands', 'Dutch squadron', 'netherlands', 'Sq Netherlands 2.png', 'Netherlands Squadron b.png', 1),
               ('piedmont', 'Piedmontese squadron', 'sardinia', 'Sq Sardina-Piedmont 2.png', 'Piedmont Squadron b.png', 1),
               ('japan', 'Japanese squadron', 'japan', 'Sq Japan 2.png', 'Japan Squadron b.png', 2),
               ('italy', 'Italian squadron', 'italy', 'Sq IT 2.png', 'Italy Squadron b.png', 2),
               ('usa', 'US squadron', 'usa', 'USA Squadron .png', 'USA Squadron b.png', 2),
               ('generic', 'Minor power squadron', None, 'Sq MP 2.png', 'MP Squadron b.png', 3)]
for t, nm, pw, fr, rd, n in MINOR_NAVAL:
    piece(f'm_{t}_sq', nm, [fr, rd], 'naval', pw, n, FULL_RED, size=128, minor=True)
piece('m_japan_dn', 'Japanese dreadnought', ['Dn Japan 3.png', 'Japan Dreadnought b.png'], 'naval', 'japan', 1, FULL_RED, size=128, minor=True)
piece('m_italy_dn', 'Italian dreadnought', ['Dn IT 3.png', 'Dn IT 2.png'], 'naval', 'italy', 1, FULL_RED, size=128, minor=True)
# 32.1: "all 4 US naval units", two of them if Dreadnought has not been played
piece('m_usa_dn', 'US dreadnought', ['Dn USA 3.png', 'USA Dreadnought b.png'], 'naval', 'usa', 2, FULL_RED, size=128, minor=True)
MINOR_CONTROL = [('belgium', 'Belgium Control - Copy.png'), ('bosnia', 'Bosnia Control.png'), ('bulgaria', 'Bulgaria Control.png'),
                 ('csa', 'CSA Control.png'), ('greece', 'Greece Control.png'), ('two_sicilies', 'Naples Control.png'),
                 ('romania', 'Rumania Control.png'), ('sardinia', 'Sardina-Piedmont Control.png'), ('serbia', 'Serbia Control.png')]
for pw, f in MINOR_CONTROL:
    piece(f'm_{pw}_control', f'{POWERS[pw]["name"]} control', [f], 'minor_control', pw, 99, minor=True)
piece('m_italy_control', 'Italian influence / control', ['IT Influence.png', 'IT Control.png'], 'influence', 'italy', 99, ['influence', 'control'], minor=True)
piece('m_japan_control', 'Japanese influence / control', ['Japan Influence.png', 'Japan Control.png'], 'influence', 'japan', 99, ['influence', 'control'], minor=True)
piece('m_usa_control', 'US influence / control', ['USA Influence.png', 'USA Control.png'], 'influence', 'usa', 99, ['influence', 'control'], minor=True)
piece('italy_alliance', 'Italian alliance', ['IT Alliance.png'], 'track', 'italy')
piece('usa_alliance', 'US alliance', ['USA Alliance.png'], 'track', 'usa')
piece('italy_mpit_ta', 'Italy Triple Alliance influence', ['Neutral TA Influence.png', 'Neutral TA Influence +10.png'], 'mpit', 'italy', face_names=['', '+10'])
piece('italy_mpit_te', 'Italy Triple Entente influence', ['Neutral TE Influence.png', 'Neutral TE Influence +10.png'], 'mpit', 'italy', face_names=['', '+10'])
piece('italy_mpit_neutral', 'Italy neutral influence', ['Neutral Influence.png', 'Neutral Influence +10.png'], 'mpit', 'italy', face_names=['', '+10'])
piece('italy_cp', 'Italian ally CP', ['IT ally 2CP.png', 'Italian Ally 1 CP.png'], 'track', 'italy', face_names=['2 CP', '1 CP'])
piece('italy_ef', 'Italian Expeditionary Force', ['IT Exp Force.png', 'IT Exp Force  1 step.png'], 'ef', 'italy', size=96)
piece('italy_home', 'Italian home space', ['kingdom of Italy.png'], 'marker', 'italy', 20)
piece('italy_rome', 'Kingdom of Italy (Rome)', ['kingdom of Italy Rome.png'], 'marker', 'italy')
piece('italy_stability', 'Italian stability', ['IT Stability.png'], 'track', 'italy')
piece('italy_manpower', 'Italian manpower', ['Italian Manpower.png'], 'track', 'italy')
piece('italy_truce', 'Italian truce', ['IT Truce 1 turn.png', 'FR Truce 2 turns.png'], 'truce', 'italy', 3, ['1 turn', '2 turns'])
piece('usa_cp', 'US ally CP', ['US Ally 4CP.png', 'US Ally 3CP.png', 'US Ally 2 CP.png', 'US Ally 1 CP.png'], 'track', 'usa',
      face_names=['4 CP', '3 CP', '2 CP', '1 CP'])
piece('usa_stability', 'US stability', ['US Stability.png'], 'track', 'usa')
piece('usa_manpower', 'US manpower', ['USA Manpower.png'], 'track', 'usa')

# markers anyone uses (6.0)
GENERIC = [
    ('pacification', 'Pacification', ['Pacification 0.png'] + [f'Pacification {i}.png' for i in range(1, 7)], 'pacification', 99, [str(i) for i in range(7)]),
    ('woi', 'War of Independence', ['WOI 0.png', 'WOI +1.png'], 'woi', 99, ['0', '+1']),
    ('fort', 'Fort', ['Fort 1.png', 'Fort 2.png', 'Fort 3.png'], 'fort', 99, ['level 1', 'level 2', 'level 3']),
    ('war_aim', 'War aim', ['War Aim.png'], 'marker', 4, None),
    ('land_battle', 'Land battle', ['Land Battle.png', 'Land Battle Left.png'], 'marker', 1, None),
    ('trench_battle', 'Trench battle', ['Trench Battle Defender Deadlock.png', 'Trench Battle Defender Adv.png', 'Trench Battle Attacker Adv.png'],
     'marker', 8, ['deadlock', 'defender advantage', 'attacker advantage']),
    ('imp', 'Independent minor power', ['Minor Power Ind.png'], 'imp', 99, None),
    ('important_power', 'Important secondary power', ['Minor Important Power.png'], 'marker', 6, None),
    ('strictly_neutral', 'Strictly neutral', ['Minor Power Srrictly Neutral.png'], 'marker', 6, None),
    ('boers', 'Boers / Graveyard of Empires', ['Boers PAC 11.png', 'GeO PAC 12.png'], 'marker', 2, ['Boers (PAC 11)', 'Graveyard of Empires (PAC 12)']),
    ('uk_gw_armies', 'UK armies (Great War)', ['BR GW F.png', 'BR GW b.png'], 'marker', 1, None),
    ('india_card', 'India +1 card', ['India +1 Card.png', 'India +1 Card b.png'], 'marker', 1, None),
    ('naval_arms_race', 'Naval Arms Race', ['Naval arms race.png', 'Naval arms race 2t.png'], 'marker', 2, None),
    ('scorched_earth', 'Scorched Earth', ['Schorched Earth.png', 'Schorched earth used.png'], 'marker', 1, ['ready', 'used']),
    ('national_will', 'National Will', ['National Will.png'], 'marker', 6, None),
    ('master_caucasus', 'Master of the Caucasus', ['Master of the C.png', 'Plus half card.png'], 'marker', 1, None),
    ('card_plus1', '+1 card', ['Card +1.png'], 'card', 12, None),
    ('card_minus1', '-1 card', ['Card -1.png'], 'card', 12, None),
    ('card_plus_half', '+1/2 card', ['Card +half.png'], 'card', 6, None),
    ('vp_minus1', '-1 VP', ['Mkr -1 VP.png'], 'vpm', 12, None),
    ('vp_minus2', '-2 VP', ['Mkr -2 VP.png'], 'vpm', 6, None),
    ('cp_bonus', 'CP bonus', ['Mkr CP Bonus.png'], 'marker', 2, None),
    ('bonus_impulse_ta', 'Bonus impulse (Triple Alliance)', ['Bonus Impulse TA.png'], 'marker', 1, None),
    ('bonus_impulse_te', 'Bonus impulse (Triple Entente)', ['TE Bonus Impulse.png'], 'marker', 1, None),
    ('turn', 'Turn', ['Mkr-Turn.png'], 'track', 1, None),
    ('gw_turn', 'Great War turn', ['Mkr-Turn GW.png'], 'track', 1, None),
    ('wtt', 'World Tension', ['Mkr World Tension.png'], 'track', 1, None),
    ('suez', 'Suez Canal', ['Suez Canal x.png', 'Suez Canal.png'], 'event', 1, ['not built', 'built']),
    ('italy_unified', 'Italy unified', ['Italy United x.png', 'Italy United.png'], 'event', 1, ['no', 'yes']),
    ('berlin_conference', 'Berlin Conference', ['Berlin Confrence x.png', 'Berlin Confrence.png'], 'event', 1, ['not played', 'played']),
]
for t, nm, faces, grp, n, fn in GENERIC:
    piece(t, nm, faces, grp, None, n, fn)
FP_ART = {'italy': ('FP Italy.png', 'FP 1 Card.png'), 'china_japan': ('FP Qing China and Japan.png', 'FP 1 Card.png'),
          'germany': ('FP Germany.png', 'FP 1 Card.png'), 'africa': ('FP Africa.png', 'FP 1 Card.png'),
          'balkans': ('FP Balkans.png', 'FP Half Card.png'), 'central_europe': ('FP Central Eurpoe.png', 'FP Half Card.png'),
          'low_countries': ('FP Lowlands.png', 'FP Half Card.png'), 'great_game': ('FP Great Game.png', 'FP Half Card.png'),
          'caucasus': ('FP Caucuses.png', 'FP Half Card.png'), 'suez': ('FP Suez Canal.png', 'FP Half Card.png'),
          # Power Projection gives no cards, only +1 on industrialization (3.3): one face
          'power_projection_1': ('FP Power Projection.png',), 'power_projection_2': ('FP PP 2nd.png',)}
for fid, fn in FLASHPOINTS:
    piece(f'fp_{fid}', f'Flashpoint: {fn}', list(FP_ART[fid]), 'flashpoint', None, face_names=['', 'card bonus'][:len(FP_ART[fid])], flashpoint=fid)

# ---------------------------------------------------------------- the other boards
panels, aids = [], []
def save_panel(img_file, pid, crop=None, width=2000):
    im = Image.open(os.path.join(IMG, img_file)).convert('RGB')
    if crop: im = im.crop(crop)
    W, H = im.size
    im.resize((width, round(H * width / W)), Image.LANCZOS).save(os.path.join(OUT_PNL, pid + '.webp'), 'WEBP', quality=80, method=5)
    return {'file': f'ie-panels/{pid}.webp', 'w': W, 'h': H}

DISPLAY = {'germany': ('Germany', 'Playerboard Germany.jpg'), 'uk': ('United Kingdom', 'Playerboard UK.png'),
           'france': ('France', 'Playerboard France.jpg'), 'austria': ('Austria-Hungary', 'Playerboard Austria.jpg'),
           'russia': ('Russia', 'Playerboard Russia.jpg'), 'ottoman': ('Ottoman', 'Playerboard Ottoman.jpg')}
N_CELLS = {  # stability, manpower, industry: cells on each display (0 first)
    'germany': (7, 6, 8), 'uk': (7, 5, 7), 'france': (7, 6, 7), 'austria': (7, 6, 7), 'russia': (7, 7, 7), 'ottoman': (7, 6, 7)}
DISPLAY_H = 1610           # the printed display; below it the module keeps its counter trays
for p, (mapname, img_file) in DISPLAY.items():
    zs = ZONES[mapname]
    slots = []
    sx0, sy0, sx1, sy1 = bbox(zs['Stability'])
    pitch = (sx1 - sx0) / 7
    for track, n in zip(('Stability', 'Manpower', 'Industry'), N_CELLS[p]):
        x0, y0, x1, y1 = bbox(zs[track])
        for i in range(n):
            slots.append(dict(id=f'{track.lower()}.{i}', name=f'{track}: {"exhausted (0)" if track == "Manpower" and i == 0 else i}',
                              x=round(x0 + pitch * (i + 0.5)), y=round((y0 + y1) / 2), w=round(pitch - 12), h=y1 - y0 - 8, accept='track'))
    tk = sorted([k for k in zs if k.startswith('Territoral Key-')], key=lambda k: int(k.split('-')[1]))
    for k in tk:
        i = int(k.split('-')[1]); r = rect(zs[k])
        slots.append(dict(id=f'tkeys.{i}', name=f'{"Keys" if p == "russia" else "All other keys" if p == "ottoman" else "Territorial keys"}: {i}',
                          x=r['x'], y=r['y'], w=r['w'] - 6, h=r['h'] - 6, accept='track'))
    ck = sorted([k for k in zs if k.startswith('Colonial Key-')], key=lambda k: int(k.split('-')[1]))
    if p == 'germany':      # the module has one zone; the display shows seven boxes, four and three
        z0 = bbox(zs['Colonial Key-0'])
        ck_cells = [(z0[0] + 151 * (i % 4), z0[1] + 162 * (i // 4), 143, 141) for i in range(7)]
    else:
        ck_cells = [(lambda b: (b[0], b[1], b[2] - b[0], b[3] - b[1]))(bbox(zs[k])) for k in ck]
    for i, (x, y, w, h) in enumerate(ck_cells):
        slots.append(dict(id=f'ckeys.{i}', name=f'{"Arab" if p == "ottoman" else "Colonial"} keys: {i}' + ('+' if i == len(ck_cells) - 1 else ''),
                          x=round(x + w / 2), y=round(y + h / 2), w=w - 6, h=h - 6, accept='track'))
    if 'VP & Event Holding Box' in zs:
        r = rect(zs['VP & Event Holding Box']); slots.append(dict(id='events', name='VP & Event Holding Box', x=r['x'], y=r['y'] + 20, w=r['w'] - 20, h=r['h'] - 60))
    if 'Reserve Armies Holding Box' in zs:
        r = rect(zs['Reserve Armies Holding Box']); slots.append(dict(id='reserve', name='Reserve Armies Holding Box', x=r['x'], y=r['y'] + 40, w=r['w'] - 20, h=r['h'] - 100))
    if p == 'austria':
        x0, y0, x1, y1 = bbox(zs['Relations'])
        for i, nat in enumerate(['italian', 'polish', 'czech', 'bosnian', 'hungarian', 'croat', 'serbian', 'romanian']):
            cw, ch = (x1 - x0) / 2, (y1 - y0) / 4
            slots.append(dict(id=f'citizenship.{nat}', name=f'Rights and citizenship: {nat.capitalize()}s',
                              x=round(x0 + cw * (i % 2 + 0.5)), y=round(y0 + ch * (i // 2 + 0.5)), w=round(cw - 10), h=round(ch - 10)))
    W = Image.open(os.path.join(IMG, img_file)).size[0]
    image = save_panel(img_file, f'display_{p}', (0, 0, W, DISPLAY_H), 1600)
    panels.append({'id': f'display.{p}', 'name': f'{POWERS[p]["name"]}', 'power': p, 'image': image,
                   'viewBox': f'0 0 {image["w"]} {image["h"]}', 'slots': [dict(s, id=f'pd.{p}.{s["id"]}') for s in slots]})

# Major Power Influence Track (8.5): seven columns, 0-10
mp_slots = []
for c, p in enumerate(['germany', 'uk', 'france', 'austria', 'russia', 'ottoman', 'italy']):
    for k in range(11):
        mp_slots.append(dict(id=f'mpit.{p}.{k}', name=f'MPIT {POWERS[p]["name"]}: {k}', x=[216, 451, 686, 921, 1149, 1384, 1623][c],
                             y=round(613 + 169.2 * k), w=150, h=140, accept='mpit'))
im = save_panel('Chart Mjr Pwr Influence.png', 'mpit', None, 1200)
panels.append({'id': 'mpit', 'name': 'Major Power Influence Track', 'image': im, 'viewBox': f'0 0 {im["w"]} {im["h"]}', 'slots': mp_slots})

# the module's Great War board: its tracks and trench battle boxes
gz = ZONES['Great War']
gw_slots = []
for track in ('War Budget', 'Stability', 'Manpower'):
    x0, y0, x1, y1 = bbox(gz[track]); cw = (x1 - x0) / 8
    for i in range(8):
        gw_slots.append(dict(id=f'gw.{slug(track)}.{i}', name=f'Great War {track}: {i}', x=round(x0 + cw * (i + 0.5)), y=round((y0 + y1) / 2),
                             w=round(cw - 10), h=y1 - y0 - 10, accept='track'))
for i in range(1, 9):
    r = rect(gz[f'Trench Holding Box {i}'])
    for side, dx in (('attacker', -0.25), ('defender', 0.25)):
        gw_slots.append(dict(id=f'gw.trench{i}.{side}', name=f'Trench Battle Holding Box {i}: original {side}',
                             x=round(r['x'] + r['w'] * dx), y=r['y'] + 40, w=round(r['w'] * 0.42), h=r['h'] - 140))
for nm, zn in (('germany', 'German GW Cards'), ('uk', 'UK GW Cards'), ('france', 'French GW Cards'), ('austria', 'Austrian GW Cards'),
               ('russia', 'Russian GW Cards'), ('ottoman', 'Ottoman GW Cards'), ('italy', 'Italy GW Cards'), ('usa', 'USA GW Cards')):
    r = rect(gz[zn]); gw_slots.append(dict(id=f'gw.cards.{nm}', name=f'Great War cards: {POWERS[nm]["name"]}', x=r['x'], y=r['y'], w=r['w'], h=r['h']))
im = save_panel('GW Main Map T3.jpg', 'great_war', None, 2000)
panels.append({'id': 'great_war', 'name': 'Great War', 'image': im, 'viewBox': f'0 0 {im["w"]} {im["h"]}', 'slots': gw_slots})

for aid, nm, f in [('seq', 'Sequence of Play', 'Chart Seq-of-Play.png'), ('italy', 'Italy and Legend', 'Chart Italy and Legend.png'),
                   ('flashpoints', 'Map and Flashpoints', 'Chart Flag and Flashpoints.png'), ('combat', 'Combat and CRT', 'Chart Combat and CRT.png'),
                   ('wars', 'Colonial and Great Wars', 'Chart Colonial and Great Wars.png'), ('war_aims', 'War Aims and Minors', 'Chart War-Aims and Minors.png'),
                   ('crisis', 'Crisis Chart', 'Chart Crisis b.png'), ('counters', 'Counter Count', 'Chart Counter count.png'),
                   ('bot1', 'Bot 1', 'Chart Bot 1.png'), ('bot2', 'Bot 2', 'Chart Bot 2.png')]:
    aids.append({'id': aid, 'name': nm, 'image': save_panel(f, f'aid_{aid}', None, 1400)})

# ---------------------------------------------------------------- Campaign setup (Playbook, Scenario 1)
M = []
def put(t, where, face=0, n=1):
    assert t in pieces, t
    for _ in range(n):
        m = {'kind': 'piece', 'type': t, 'space': where}
        if face: m['face'] = face
        M.append(m)
R = 1   # reduced face
put('germany_army_1', 'berlin'); put('germany_ec', 'berlin'); put('germany_army_2', 'prussia'); put('germany_army_6', 'pd.germany.reserve')
put('uk_army_1', 'london'); put('uk_sq', 'london', n=2); put('uk_sq', 'scotland'); put('uk_sq', 'malta')
put('uk_indian_1', 'india'); put('uk_ef', 'south_africa'); put('uk_dipl', 'belgium'); put('uk_india', 'pd.uk.events')
put('france_army_1', 'paris'); put('france_ec', 'paris'); put('france_army_2', 'alsace_lorraine'); put('france_army_3', 'champagne')
put('fort', 'champagne'); put('france_army_4', 'provence'); put('france_sq', 'provence'); put('france_sq', 'brittany')
put('france_dipl', 'piedmont'); put('france_zouave', 'algeria'); put('pacification', 'algeria'); put('france_infl', 'west_africa')
put('france_government', 'pd.france.events'); put('france_city_of_light', 'pd.france.events')
put('austria_army_1', 'vienna'); put('austria_army_2', 'lombardy'); put('fort', 'lombardy'); put('austria_army_3', 'hungary'); put('austria_army_4', 'bohemia')
put('russia_army_1', 'st_petersburg'); put('russia_sq', 'st_petersburg'); put('fort', 'st_petersburg'); put('russia_army_2', 'riga')
put('russia_army_3', 'west_ukraine', R); put('russia_army_4', 'bessarabia'); put('russia_army_5', 'georgia', R)
put('russia_sq', 'sevastopol'); put('fort', 'sevastopol'); put('russia_ef', 'dagestan'); put('pacification', 'dagestan', 1)
put('russia_dipl', 'romania'); put('russia_ef', 'russian_far_east'); put('russia_army_7', 'pd.russia.reserve'); put('russia_tsrr', 'pd.russia.events')
put('ottoman_army_1', 'istanbul'); put('ottoman_army_2', 'macedonia'); put('ottoman_army_3', 'erzurum', R); put('ottoman_army_7', 'syria', R)
put('m_belgium_army', 'belgium'); put('m_netherlands_army', 'netherlands'); put('m_hanover_army', 'hanover', R); put('m_saxony_army', 'saxony', R)
put('m_bavaria_army', 'bavaria'); put('m_denmark_army', 'schleswig'); put('m_denmark_sq', 'denmark', R); put('m_piedmont_army_1', 'piedmont')
put('m_naples_army_1', 'naples', R); put('m_greece_army_1', 'greece', R); put('m_ethiopia_army', 'ethiopia'); put('m_persia_army', 'qajar_persia')
put('m_egypt_army', 'egypt'); put('imp', 'egypt'); put('imp', 'great_sand_sea'); put('imp', 'sinai')
for t in ('m_tuscany_army', 'm_serbia_army_1', 'm_bosnia_army', 'm_bulgaria_army_1', 'm_romania_army_1'):
    put(t, 'build_box', R)                                     # 20.3: they start with an army in the build box
STARTS = {  # display tracks (the circled numbers)
    'germany': dict(stability=3, manpower=2, industry=1, tkeys=5, ckeys=0),
    'uk': dict(stability=3, manpower=3, colmanpower=1, industry=2, tkeys=5, ckeys=7),
    'france': dict(stability=3, manpower=4, industry=1, tkeys=9, ckeys=0),
    'austria': dict(stability=3, manpower=4, industry=1, tkeys=9),
    'russia': dict(stability=3, manpower=5, industry=0, tkeys=12),
    'ottoman': dict(stability=3, manpower=3, arabmanpower=1, industry=0, tkeys=8, ckeys=5),
}
TRACK_SLOT = {'colmanpower': 'manpower', 'arabmanpower': 'manpower'}
for p, vals in STARTS.items():
    for k, v in vals.items():
        put(f'{p}_{k}', f'pd.{p}.{TRACK_SLOT.get(k, k)}.{v}')
    put(f'{p}_alliance', 'alliance.neutral')
    put(f'{p}_mpit_neutral', f'mpit.{p}.1'); put(f'{p}_mpit_ta', f'mpit.{p}.0'); put(f'{p}_mpit_te', f'mpit.{p}.0')
    put(f'{p}_vp', 'vp.0')
for p, v in dict(uk=8, france=3, russia=3, ottoman=0, austria=0, germany=0).items():
    put(f'{p}_pp', f'vp.{v}')
put('turn', 'turn.1'); put('gw_turn', 'gwturn.0'); put('wtt', 'wtt.0')
put('suez', 'event.suez'); put('italy_unified', 'event.italy'); put('berlin_conference', 'event.berlin')
for fid, _ in FLASHPOINTS:
    put(f'fp_{fid}', 'pd.ottoman.events' if fid == 'balkans' else 'pd.uk.events' if fid == 'power_projection_1' else f'fp.{fid}')

# ---------------------------------------------------------------- checks and output
places = {s['id'] for s in spaces} | {s['id'] for s in seas} | {b['id'] for b in boxes} | {s['id'] for pn in panels for s in pn['slots']}
bad = [m for m in M if m['space'] not in places]
if bad: raise SystemExit(f'setup on unknown places: {bad[:5]}')
ids = {s['id'] for s in spaces}
bad = [e for e in edges if e['a'] not in ids or e['b'] not in ids]
if bad: raise SystemExit(f'connections to unknown spaces: {bad[:5]}')
isolated = sorted(ids - {e['a'] for e in edges} - {e['b'] for e in edges})
print('spaces without land connections:', isolated)

board = {
    '_source': 'Imperial Elegy (VUCA Simulations) board and counters from the official Vassal module 1.0.0 (zones also from 1.1.0 beta 4); '
               'spaces, connections and ports read off the art (scripts/ie); setup: Playbook, Scenario 1 - Campaign.',
    'viewBox': f'{X0} {Y0} {X1 - X0} {Y1 - Y0}', 'image': {'full': 'ie-board.webp?v=1', 'small': 'ie-board-sm.webp?v=1'},
    'powers': POWERS, 'spaces': spaces, 'edges': edges, 'seas': seas,
    'seaEdges': [dict(a=a, b=b, **({'note': SEA_EDGE_NOTE[(a, b)]} if (a, b) in SEA_EDGE_NOTE else {})) for a, b in SEA_EDGES],
    'boxes': boxes, 'pieces': pieces, 'panels': panels, 'aids': aids, 'initialMarkers': M,
}
out = os.path.join(STATIC, 'data', 'ie-board.json')
json.dump(board, open(out, 'w'), ensure_ascii=False, separators=(',', ':'))
print(f'spaces {len(spaces)} edges {len(edges)} seas {len(seas)} boxes {len(boxes)} pieces {len(pieces)} panels {len(panels)} '
      f'setup {len(M)}; json {os.path.getsize(out) // 1024} KB; art files {len(os.listdir(OUT_CTR))}')
