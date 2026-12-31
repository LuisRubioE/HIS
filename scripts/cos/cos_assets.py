"""Build the Castles of Sand board assets for CASTLE from the TTS folder.
usage: python -I cos_assets.py <TTS dir> <locations.json> <repo root>"""
import json, os, re, subprocess, sys, glob, tempfile, unicodedata
from PIL import Image
Image.MAX_IMAGE_PIXELS = None
TTS, LOCS, REPO = sys.argv[1:4]
IMG = os.path.join(REPO, 'frontend/castle/static/img/cos')
DATA = os.path.join(REPO, 'frontend/castle/static/data/cos-board.json')
os.makedirs(os.path.join(IMG, 'p'), exist_ok=True); os.makedirs(os.path.join(IMG, 'boards'), exist_ok=True)

def slug(s):
    s = unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+', '-', s).strip('-')

def webp(im, out, q=80, max_side=None):
    if max_side:
        im = im.copy(); im.thumbnail((max_side, max_side), Image.LANCZOS)
    im.save(out, 'WEBP', quality=q, method=6)
    return im.size

# ── the map ──
m = Image.open(os.path.join(TTS, '01 Boards/CoS Map v20261101.png')).convert('RGB')
webp(m, os.path.join(IMG, 'map.webp'), q=72)
webp(m.resize((m.width // 2, m.height // 2), Image.LANCZOS), os.path.join(IMG, 'map-sm.webp'), q=78)
boards = {'map': {'name': 'Map', 'image': {'full': 'cos/map.webp', 'small': 'cos/map-sm.webp'}, 'w': 2016, 'h': 3168}}

# ── the faction boards: page 1 the board, page 2 the 1110 situation ──
FB = [('jerusalem', 'Jerusalem'), ('antioch', 'Antioch'), ('artoquids', 'Artoquids'), ('fatimids', 'Egypt'),
      ('byzantium', 'Byzantine'), ('seljuk', 'Seljuk')]
DPI = 150
TITLES = {'jerusalem': 'Kingdom of Jerusalem', 'antioch': 'Principality of Antioch', 'artoquids': 'Artoquids',
          'fatimids': 'Fatimid Caliphate', 'byzantium': 'Empire of Byzantium', 'seljuk': 'Seljuks of Rum'}
for key, fn in FB:
    pdf = os.path.join(TTS, f'01 Boards/Faction {fn} v20261101.pdf')
    with tempfile.TemporaryDirectory() as td:
        subprocess.run(['pdftoppm', '-r', str(DPI), '-f', '1', '-l', '1', '-png', pdf, os.path.join(td, 'b')], check=True)
        im = Image.open(glob.glob(os.path.join(td, 'b*.png'))[0]).convert('RGB')
    # the page is letter size, the board smaller: keep the board
    box = Image.eval(im.convert('L'), lambda v: 255 if v < 240 else 0).getbbox()
    if box: im = im.crop((max(0, box[0] - 4), max(0, box[1] - 4), min(im.width, box[2] + 4), min(im.height, box[3] + 4)))
    webp(im, os.path.join(IMG, 'boards', f'{key}.webp'), q=80)
    # page 2, the power's situation in 1110: a picture (the PDF has no text layer)
    with tempfile.TemporaryDirectory() as td:
        subprocess.run(['pdftoppm', '-r', '110', '-f', '2', '-l', '2', '-png', pdf, os.path.join(td, 's')], check=True)
        sit = Image.open(glob.glob(os.path.join(td, 's*.png'))[0]).convert('L')
    bbox = Image.eval(sit, lambda v: 255 - v).getbbox()
    if bbox: sit = sit.crop((0, 0, sit.width, min(sit.height, bbox[3] + 30)))
    webp(sit, os.path.join(IMG, 'boards', f'{key}-1110.webp'), q=70)
    boards[key] = {'name': TITLES[key], 'image': {'full': f'cos/boards/{key}.webp'}, 'situation': f'cos/boards/{key}-1110.webp',
                   'w': round(im.width * 72 / DPI, 1), 'h': round(im.height * 72 / DPI, 1)}
t = Image.open(os.path.join(TTS, '01 Boards/CoS Boards Trade v20261101.png')).convert('RGB')
webp(t, os.path.join(IMG, 'boards', 'trade.webp'), q=82)
boards['trade'] = {'name': 'Agreement Board', 'image': {'full': 'cos/boards/trade.webp'}, 'w': round(t.width * 0.75, 1), 'h': round(t.height * 0.75, 1)}

# ── the pieces ──
pieces, groups = {}, []
def size_of(im, base=156, unit=40, lo=18, hi=44):
    return int(max(lo, min(hi, round(unit * max(im.size) / base))))
def add(group, pid, name, files, size=None):
    assert pid not in pieces, pid
    faces = []
    for i, f in enumerate(files):
        im = Image.open(f).convert('RGBA')
        out = f'{pid}{"" if i == 0 else "-b"}.webp'
        webp(im, os.path.join(IMG, 'p', out), q=82, max_side=128)
        faces.append(out)
    s = size or size_of(Image.open(files[0]))
    pieces[pid] = {'n': name, 'f': faces, 's': s}
    group['p'].append(pid)
def grp(gid, name):
    g = {'id': gid, 'n': name, 'p': []}; groups.append(g); return g

def nat(s): return [int(x) if x.isdigit() else x for x in re.split(r'(\d+)', s)]
CH = os.path.join(TTS, '04 Units/Chits')
for sheet, label in (('A1d', 'Sheet A1'), ('B1d', 'Sheet B1'), ('B2d', 'Sheet B2'), ('C1d', 'Sheet C1 (mercenaries)')):
    g = grp(slug(sheet[:2]), f'Units and nobles: {label}')
    for f in sorted(glob.glob(os.path.join(CH, sheet, '*.jpg')), key=lambda p: nat(os.path.basename(p))):
        b = os.path.splitext(os.path.basename(f))[0]
        add(g, slug(b), b, [f], 40)
g = grp('militia', 'Militia (Anatolia, Levant, Sinai)')
for f in sorted(glob.glob(os.path.join(CH, 'A3d', '*', '*.jpg'))):
    b = os.path.splitext(os.path.basename(f))[0]
    add(g, slug('militia ' + b), b, [f], 40)

def paired(files):
    """Group 'X Front'/'X Back' and 'X'/'X Back' files into one two-faced piece."""
    by = {}
    for f in files:
        b = os.path.splitext(os.path.basename(f))[0]
        m_ = re.match(r'(.*?)\s+(Front|Back)(\s+x\d+)?$', b)
        key, side = (m_.group(1), m_.group(2)) if m_ else (b, 'Front')
        key = key.replace('Caslte', 'Castle').replace('TIle', 'Tile')
        by.setdefault(key, {})[side] = by.get(key, {}).get(side) or f
    return [(k, [v[s] for s in ('Front', 'Back') if s in v]) for k, v in sorted(by.items(), key=lambda kv: nat(kv[0]))]

g = grp('mercs', 'Mercenary engineers and weapons')
for k, fs in paired(glob.glob(os.path.join(TTS, '04 Units/Mercs/*'))):
    add(g, slug(k), k, fs, 44)
add(g, 'weapons', 'Weapons', [os.path.join(TTS, '04 Units/Weapons.png')], 30)

FA = os.path.join(TTS, '02 Factions')
NAMES = {'Ant': 'Antioch', 'Art': 'Artoquids', 'Byz': 'Byzantium', 'Egy': 'Fatimids', 'Jer': 'Jerusalem', 'Sel': 'Seljuks',
         'Ale': 'Aleppo', 'Dam': 'Damascus', 'Dan': 'Danishmends', 'Ede': 'Edessa', 'Het': 'Hethumids', 'Mos': 'Mosul',
         'Rub': 'Rubenids', 'Tri': 'Tripoli', 'Vas': 'Vassal'}
g = grp('stacks', 'Stack markers')
for ab in ('Byz', 'Sel', 'Ant', 'Art', 'Jer', 'Egy', 'Ale', 'Dam', 'Dan', 'Ede', 'Het', 'Mos', 'Rub', 'Tri', 'Vas'):
    for f in sorted(glob.glob(os.path.join(FA, f'{ab} *.jpg')), key=lambda p: nat(os.path.basename(p))):
        n = re.search(r'(\d+)', os.path.basename(f)).group(1)
        add(g, slug(f'{ab} {n}'), f'{NAMES[ab]} {n}', [f], 16)   # the printed control box (Daniel Hartsig, 18 Dec 2026)
g = grp('culture', 'Cultures and uncontrolled areas')
for f in sorted(glob.glob(os.path.join(FA, 'Culture - *.png'))) + sorted(glob.glob(os.path.join(FA, 'Uncontrolled - *.png'))):
    b = os.path.splitext(os.path.basename(f))[0]
    add(g, slug(b), b.replace(' - ', ': '), [f], 30)

GT = os.path.join(TTS, '03 Game Tokens')
g = grp('tokens', 'Econ, depletion, unrest and other tokens')
for b, s in (('Econ 1', 20), ('Econ 3', 22), ('Econ 5', 24), ('Econ 10', 26), ('Depletion 1', 16), ('Devastation 1', 16),
             ('Unrest 1', 16), ('Invested', 28), ('Turn Token', 32), ('Bagdad Policy Token', 32)):
    f = glob.glob(os.path.join(GT, b + '.*'))[0]
    add(g, slug(b.replace(' 1', '') if b.endswith(' 1') and not b.startswith('Econ') else b).replace('bagdad', 'baghdad'),
        b.replace('Bagdad', 'Baghdad'), [f], s)
for k, fs in paired(glob.glob(os.path.join(GT, '*1 Tile*.png'))):
    add(g, slug(k.replace('+', 'plus ').replace('-1', 'minus 1')), k, fs, 30)
for b in ('bumper crop', 'failed harvest'):
    add(g, slug(b), b.capitalize(), [os.path.join(GT, b + '.jpg')], 60)
g = grp('vp', 'Victory point markers')
for i in range(1, 7):
    add(g, f'vp-{i}', f'VP player {i}', [os.path.join(GT, f'VP Player {i}.png')], 32)
g = grp('actions', 'Council (action) tokens')
POW = {'Byz': 'Byzantium', 'Seljuk': 'Seljuks', 'Antioch': 'Antioch', 'Antioc': 'Antioch', 'Artoquid': 'Artoquids', 'Jerusalem': 'Jerusalem', 'Egypt': 'Fatimids'}
for f in sorted(glob.glob(os.path.join(GT, 'Action Tokens', '*.png'))):
    b = os.path.splitext(os.path.basename(f))[0].replace('Action ', '')
    parts = b.split(' ')
    name = f'{parts[0]} ({POW[parts[1]]})' if len(parts) > 1 else f'{parts[0]} (blank)'
    add(g, slug('action ' + name), name, [f], 36)
g = grp('holywar', 'Holy war and religious fervor')
for f in sorted(glob.glob(os.path.join(GT, 'Holy War', '*.png')), key=lambda p: nat(os.path.basename(p))):
    b = os.path.splitext(os.path.basename(f))[0]
    add(g, slug(b), b, [f], size_of(Image.open(f)))
g = grp('construction', 'Construction, demolition and breaches')
for k, fs in paired(glob.glob(os.path.join(GT, 'Construction Demo', '*.png'))):
    add(g, slug(k), k, fs, 32)
g = grp('trade', 'Trade: caravans and destinations')
for k, fs in paired(glob.glob(os.path.join(GT, 'Trade', '*.png'))):
    add(g, slug(k), k, fs, 30)

# Markers the TTS module has no picture for, drawn by the page (print-and-play sheet A).
g = grp('drawn', 'Control, Italian quarters, no trade')
for key, col, lab, name in (('byzantium', '#800001', 'B', 'Byzantine control'), ('seljuk', '#2d74b6', 'S', 'Seljuk control'),
                            ('antioch', '#a67c00', 'An', 'Antioch control'), ('artoquids', '#7e1801', 'Ar', 'Artoquid control'),
                            ('jerusalem', '#0b4fd8', 'J', 'Jerusalem control'), ('fatimids', '#006401', 'F', 'Fatimid control'),
                            ('danishmends', '#5a5a5a', 'D', 'Danishmend control')):
    pieces[f'ctl-{key}'] = {'n': name, 'draw': {'bg': col, 'fg': '#fff', 't': lab}, 's': 16}; g['p'].append(f'ctl-{key}')
# the other minors, in the colours of their flags in the TTS module (24 Dec 2026)
for key, col, fg, lab, name in (('aleppo', '#c4161c', '#111', 'Al', 'Aleppo control'),
                                ('damascus', '#151515', '#ffd21f', 'Da', 'Damascus control'),
                                ('edessa', '#1c5b2b', '#ffd21f', 'Ed', 'Edessa control'),
                                ('hethumids', '#f2c200', '#b3121d', 'He', "Het'umid control"),
                                ('mosul', '#ffe14a', '#111', 'Mo', 'Mosul control'),
                                ('rubenids', '#fafafa', '#b3121d', 'Ru', 'Rubenid control'),
                                ('tripoli', '#b3121d', '#fff', 'Tr', 'Tripoli control'),
                                ('vasilids', '#22408f', '#fff', 'Va', 'Vasilid control')):
    pieces[f'ctl-{key}'] = {'n': name, 'draw': {'bg': col, 'fg': fg, 't': lab}, 's': 16}; g['p'].append(f'ctl-{key}')
for key, col, lab, name in (('venice', '#b8860b', 'V', 'Venetian Quarter'), ('genoa', '#c0392b', 'G', 'Genoese Quarter'),
                            ('pisa', '#1f6fb2', 'P', 'Pisan Quarter')):
    pieces[f'iq-{key}'] = {'n': name, 'draw': {'bg': '#f6f0dc', 'fg': col, 't': lab, 'ring': col}, 's': 26}; g['p'].append(f'iq-{key}')
pieces['no-trade'] = {'n': 'No trade', 'f': ['trade-disrupted-tile-b.webp'], 's': 30}; g['p'].append('no-trade')

# Daniel Hartsig, 30 Dec 2026: a location has one Depletion, Devastation or Unrest at most, and
# the Trade Disrupted side is not used. Those pieces are no longer offered; a game may still have them.
for k in ('trade-disrupted-tile', 'depletion-tile-1', 'depleted-tile-1'):
    pieces[k]['old'] = 1
    for h in groups: h['p'] = [q for q in h['p'] if q != k]
for k in ('depletion', 'devastation', 'unrest'): pieces[k]['n'] = k.capitalize() + ' marker'
# and the counters the TTS module has more of than the sheets print (Daniel Hartsig, 24 and 31 Dec 2026:
# "in general, go with TTS for caps", "TTS is correct"): {counter: (after which one it is listed, the copies)}
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cos_copies import EXTRA   # noqa: E402
for pid, (last, nums) in EXTRA.items():
    ids = next(h for h in groups if pid in h['p'])['p']
    for k, q in enumerate(f'{pid}-{i}' for i in nums):
        pieces[q] = {**pieces[pid], 'n': f"{pieces[pid]['n']} (copy {nums[k]})"}
        ids.insert(ids.index(last) + 1 + k, q)

locs = json.load(open(LOCS))
out = {'version': 'v20261101', 'boards': boards, 'locations': locs, 'groups': groups, 'pieces': pieces}
json.dump(out, open(DATA, 'w'), ensure_ascii=False, separators=(',', ':'))
print(len(pieces), 'pieces', len(groups), 'groups', len(locs), 'locations')
