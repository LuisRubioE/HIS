# Tanto Monta: map the six spaces the Vassal module lacks, the sea and ocean
# zones, every port anchor and the adjacency between zones.
# usage: tm_seas.py data/tm-vassal.json map.jpg data/tm-anchors-raw.json
#        data/tm-seas.json overlay_prefix data/tm-anchor-overrides.json
import sys, json
import numpy as np, cv2
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage as ndi
Image.MAX_IMAGE_PIXELS = None
vj, img, anj, out, ovp = sys.argv[1:6]

im = Image.open(img).convert('RGB')
a = np.asarray(im).astype(np.int16)
H, W = a.shape[:2]
R, G, B = a[..., 0], a[..., 1], a[..., 2]

# ---------------------------------------------------------------- spaces
SERVICE = ('sea', 'map making', 'built', 'land', 'turn', 'overseas', 'cape bojador entry', 'pope')
vas = json.load(open(vj))['Map']
spaces = {}
for r in vas['regions']:
    n = r['name'].strip()
    if n.lower().startswith(SERVICE) or 'CARAVAN' in n: continue
    spaces[n] = {'x': r['x'], 'y': r['y'], 'src': 'vassal'}
zone_of = {}
for z in vas['zones']:
    for r in z['regions']: zone_of.setdefault(r['name'].strip(), z['name'])

# the six spaces drawn on the map but absent from the module; seed points
# are refined to the centroid of the red (Aragonese) fill around them
MISSING = {'Sasari': (3870, 1575, 'circle'), 'Cagliari': (3848, 1795, 'triangle'),
           'Palermo': (4403, 2160, 'triangle'), 'Messina': (4827, 2205, 'triangle'),
           'Etna': (4555, 2302, 'circle'), 'Syracuse': (4747, 2453, 'circle')}
red = (np.abs(R - 174) < 22) & (np.abs(G - 88) < 22) & (np.abs(B - 73) < 22)
red = ndi.binary_closing(red, iterations=3)
rlab, _ = ndi.label(red)
for n, (x, y, shape) in MISSING.items():
    k = rlab[y, x]
    ys, xs = np.nonzero(rlab[y - 90:y + 90, x - 90:x + 90] == k)
    cx, cy = int(round(xs.mean())) + x - 90, int(round(ys.mean())) + y - 90
    spaces[n] = {'x': cx, 'y': cy, 'src': 'added', 'shape': shape, 'home': 'aragon'}
    zone_of[n] = 'Sicily' if n in ('Palermo', 'Messina', 'Etna', 'Syracuse') else 'Sardinia'

# ---------------------------------------------------------------- water
water = (B - R > 10) & (B - R < 62) & (B < 190) & (G - R > 5)
water &= (B - G > -12) & (G - R < 45)
water = ndi.uniform_filter(water.astype(np.float32), 9) > 0.45
# the space tokens are never water, whatever their colour
disc = Image.new('L', (W, H), 0); dd = ImageDraw.Draw(disc)
for v in spaces.values(): dd.ellipse([v['x'] - 62, v['y'] - 62, v['x'] + 62, v['y'] + 62], fill=255)
water &= np.asarray(disc) == 0
blue = (B > 175) & (B - R > 85) & (G - R > 40) & (G > 130)
blue = ndi.binary_opening(blue, iterations=1)
redline = (R > 150) & (G < 90) & (B < 90) & (R - G > 90)
# the Gulf of Cadiz / Cape Bojador divider fades out for a stretch: bridge it
BRIDGES = [((100, 1925), (142, 1990)), ((537, 2650), (585, 2730))]
bimg = Image.new('L', (W, H), 0); bd = ImageDraw.Draw(bimg)
for p, q in BRIDGES: bd.line([p, q], fill=255, width=12)
barrier = ndi.binary_dilation(blue, iterations=3) | (np.asarray(bimg) > 0)
lab, n = ndi.label(water & ~barrier)

# zone names, with a point inside (or next to) each zone's water
SEAS = {
    'cantabrian':     ('Cantabrian Sea', 'sea', (2250, 330)),
    'portuguese':     ('Portuguese Coast', 'sea', (790, 690)),
    'cadiz':          ('Gulf of Cadiz', 'sea', (770, 2020)),
    'bojador':        ('Cape Bojador', 'sea', (224, 2668)),
    'alboran':        ('Alboran Sea', 'sea', (2360, 2110)),
    'lion':           ('Gulf of Lion', 'sea', (3530, 1470)),
    'barbary':        ('Barbary Coast', 'sea', (3300, 1860)),
    'tyrrhenian':     ('Tyrrhenian Sea', 'sea', (4390, 1910)),
    'central_med':    ('Central Mediterranean', 'sea', (5240, 2360)),
    'canaries':       ('Canary Islands', 'box', None),
    'ocean_1': ('Ocean Zone 1', 'ocean', (3597, 3014)), 'ocean_2': ('Ocean Zone 2', 'ocean', (3626, 3243)),
    'ocean_3': ('Ocean Zone 3', 'ocean', (3640, 3410)), 'ocean_4': ('Ocean Zone 4', 'ocean', (4416, 3499)),
    'ocean_5': ('Ocean Zone 5', 'ocean', (4819, 3484)), 'ocean_6': ('Ocean Zone 6', 'ocean', (5382, 3312)),
    'ocean_7': ('Ocean Zone 7', 'ocean', (3099, 3026)), 'ocean_8': ('Ocean Zone 8', 'ocean', (3072, 3486)),
    'ocean_A': ('Ocean Zone A', 'ocean', (3270, 3026)), 'ocean_B': ('Ocean Zone B', 'ocean', (3326, 3466)),
}
CANARY_BOX = (1484, 2682, 2562, 3620)
big = lab > 0
dist, (iy, ix) = ndi.distance_transform_edt(~big, return_indices=True)
zmask = {}
for zid, (name, kind, pt) in SEAS.items():
    if pt is None: continue
    x, y = pt
    k = lab[iy[y, x], ix[y, x]]
    zmask[zid] = lab == k
# the Canary box is one zone: its water is cut up by the island connections
x0, y0, x1, y1 = CANARY_BOX
cm = np.zeros_like(big); cm[y0:y1, x0:x1] = big[y0:y1, x0:x1]
zmask['canaries'] = cm
labels = np.zeros((H, W), np.int16)
ids = list(SEAS)
for i, zid in enumerate(ids, 1):
    if zid != 'canaries' and np.any(zmask[zid] & cm): print('WARN zone overlaps canary box', zid)
    labels[zmask[zid]] = i
for i, zid in enumerate(ids, 1):
    print(f'{zid:12} {int((labels == i).sum()):>9} px')

# ---------------------------------------------------------------- polygons
def polygon(mask):
    sm = cv2.resize(mask.astype(np.uint8), (W // 4, H // 4), interpolation=cv2.INTER_AREA)
    cs, _ = cv2.findContours(sm, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cs = [c for c in cs if cv2.contourArea(c) > 150]
    polys = []
    for c in sorted(cs, key=cv2.contourArea, reverse=True):
        c = cv2.approxPolyDP(c, 2.0, True)
        polys.append([[int(p[0][0]) * 4, int(p[0][1]) * 4] for p in c])
    return polys

# ---------------------------------------------------------------- anchors
anchors = [p for p in json.load(open(anj)) if p[2] >= 0.8]
# the two large anchors of the Strait of Gibraltar, joined by white dashed
# arcs, are shared: Gibraltar, Tangier and Ceuta each reach both seas
STRAIT_PORTS = ['Gibraltar', 'Tangier', 'Ceuta']
STRAIT = [(1066, 2013, STRAIT_PORTS), (1371, 2099, STRAIT_PORTS)]
# anchors whose nearest space is not the port they belong to (checked by eye)
OVERRIDE = json.load(open(sys.argv[6])) if len(sys.argv) > 6 else {}
named = labels > 0
_, (ay, ax) = ndi.distance_transform_edt(~named, return_indices=True)
names = list(spaces)
P = np.array([[spaces[k]['x'], spaces[k]['y']] for k in names])
ports, anc_out, flags = {}, [], []
for x, y, s in anchors:
    zid = ids[labels[ay[y, x], ax[y, x]] - 1]
    d = np.hypot(P[:, 0] - x, P[:, 1] - y)
    o = np.argsort(d)
    port, d1, d2 = names[o[0]], float(d[o[0]]), float(d[o[1]])
    key = f'{x},{y}'
    if key in OVERRIDE: port = OVERRIDE[key]
    rec = {'x': x, 'y': y, 'score': s, 'sea': zid, 'port': port, 'd': round(d1), 'next': names[o[1]], 'd2': round(d2)}
    if key in OVERRIDE: rec['override'] = True
    elif d1 > 140 or d2 / d1 < 1.35: rec['check'] = True; flags.append(rec)
    anc_out.append(rec)
    ports.setdefault(port, [])
    if zid in ports[port]: flags.append({'dup': port, 'sea': zid})
    else: ports[port].append(zid)

for x, y, ps in STRAIT:
    zid = ids[labels[ay[y, x], ax[y, x]] - 1]
    anc_out.append({'x': x, 'y': y, 'score': 1, 'sea': zid, 'port': ps[0], 'shared': ps})
    for pn in ps:
        ports.setdefault(pn, [])
        if zid not in ports[pn]: ports[pn].append(zid)
# contact sheet of every anchor with the port it was given
T = 200; cols = 10
rows = (len(anc_out) + cols - 1) // cols
sheet = Image.new('RGB', (cols * T, rows * (T + 26)), 'white'); sd = ImageDraw.Draw(sheet)
try: Fc = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 17)
except Exception: Fc = ImageFont.load_default()
for i, rec in enumerate(anc_out):
    cx0, cy0 = (i % cols) * T, (i // cols) * (T + 26)
    tile = im.crop((rec['x'] - 130, rec['y'] - 130, rec['x'] + 130, rec['y'] + 130)).resize((T, T))
    td = ImageDraw.Draw(tile); td.ellipse([T/2-20, T/2-20, T/2+20, T/2+20], outline=(255, 0, 0), width=3)
    sheet.paste(tile, (cx0, cy0))
    col = (200, 0, 0) if rec.get('check') else (0, 0, 0)
    sd.text((cx0 + 3, cy0 + T + 3), f"{i} {rec['port'][:13]}>{rec['sea'][:7]}", font=Fc, fill=col)
sheet.save(ovp + '_anchors.jpg', quality=85)
# ---------------------------------------------------------------- adjacency
f = 2
lab2 = labels[::f, ::f]
blue2 = ndi.binary_dilation(blue[::f, ::f] | (np.asarray(bimg)[::f, ::f] > 0), iterations=6)
red2 = ndi.binary_dilation(redline[::f, ::f], iterations=6)
dil = {i: ndi.binary_dilation(lab2 == i, iterations=12) for i in range(1, len(ids) + 1)}
adj = []
for i in range(1, len(ids) + 1):
    for j in range(i + 1, len(ids) + 1):
        ov = dil[i] & dil[j]
        c = int(ov.sum())
        if c < 40: continue
        nb, nr = int((ov & blue2).sum()), int((ov & red2).sum())
        kind = 'blue' if nb > 0.5 * c else 'red' if nr > 0.5 * c else 'other'
        adj.append({'a': ids[i - 1], 'b': ids[j - 1], 'border': kind, 'px': c, 'blue': nb, 'red': nr})
# adjacency the drawing cannot show, from rules 2.4
SPECIAL = [
    {'a': 'tyrrhenian', 'b': 'central_med', 'border': 'conditional',
     'note': 'adjacent only if you control Messina, are allied to its controller, or are allowed through'},
    {'a': 'alboran', 'b': 'cadiz', 'border': 'conditional',
     'note': 'adjacent only if you control Tangier, Ceuta or Gibraltar, are allied to a controller, or are allowed through'},
    {'a': 'canaries', 'b': 'bojador', 'border': 'direct', 'note': 'the Canary box connects directly to Cape Bojador'},
]

# corner touches at line crossings and the box frames are not borders;
# the rules turn two drawn borders into conditional ones
sp = {frozenset((e['a'], e['b'])): e for e in SPECIAL}
adj = [e for e in adj if e['px'] >= 500 and e['border'] != 'other']
for e in adj:
    k = frozenset((e['a'], e['b']))
    if k in sp: e.update(border=sp[k]['border'], note=sp[k]['note']); sp.pop(k)
adj += list(sp.values())
res = {
    'image': {'file': 'map.jpg', 'width': W, 'height': H},
    'addedSpaces': {k: v for k, v in spaces.items() if v['src'] == 'added'},
    'seas': {zid: {'name': SEAS[zid][0], 'kind': SEAS[zid][1], 'label': SEAS[zid][2],
                   'polygons': polygon(labels == i)} for i, zid in enumerate(ids, 1)},
    'ports': ports,
    'inlandPorts': {'Sevilla': {'sea': 'cadiz', 'requires': 'Jerez', 'rule': '16.8'}},
    'adjacency': adj, 'special': SPECIAL, 'anchors': anc_out, 'bridges': BRIDGES,
}
json.dump(res, open(out, 'w'), indent=1, ensure_ascii=False)
print('anchors', len(anchors), 'ports', len(ports), 'two-zone', sum(len(v) > 1 for v in ports.values()))
print('FLAGS', json.dumps(flags, ensure_ascii=False, indent=0))
for e in adj: print('ADJ', e)

# ---------------------------------------------------------------- overlay
PAL = [(230, 25, 75), (60, 180, 75), (255, 225, 25), (0, 130, 200), (245, 130, 48), (145, 30, 180),
       (70, 240, 240), (240, 50, 230), (210, 245, 60), (250, 190, 212), (0, 128, 128), (220, 190, 255),
       (170, 110, 40), (255, 250, 200), (128, 0, 0), (170, 255, 195), (128, 128, 0), (255, 215, 180),
       (0, 0, 128), (128, 128, 128)]
tint = np.zeros((H, W, 3), np.float32); alpha = np.zeros((H, W), np.float32)
for i in range(1, len(ids) + 1):
    m = labels == i; tint[m] = PAL[(i - 1) % len(PAL)]; alpha[m] = 0.42
base = np.asarray(im).astype(np.float32)
mix = base * (1 - alpha[..., None]) + tint * alpha[..., None]
ov = Image.fromarray(mix.astype(np.uint8))
d = ImageDraw.Draw(ov)
try:
    F = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 26)
    Fs = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 19)
except Exception:
    F = Fs = ImageFont.load_default()
for i, zid in enumerate(ids, 1):
    pt = SEAS[zid][2] or (2000, 2750)
    d.text((pt[0], pt[1] + 40), zid, font=F, fill=PAL[(i - 1) % len(PAL)], stroke_width=4, stroke_fill=(0, 0, 0))
for rec in anc_out:
    c = PAL[ids.index(rec['sea']) % len(PAL)]
    sp = spaces[rec['port']]
    d.line([(rec['x'], rec['y']), (sp['x'], sp['y'])], fill=(255, 255, 255), width=3)
    d.ellipse([rec['x'] - 21, rec['y'] - 21, rec['x'] + 21, rec['y'] + 21], outline=c, width=7)
    d.text((rec['x'] + 22, rec['y'] - 8), rec['sea'], font=Fs, fill=c, stroke_width=3, stroke_fill=(0, 0, 0))
    if rec.get('check'):
        d.rectangle([rec['x'] - 30, rec['y'] - 30, rec['x'] + 30, rec['y'] + 30], outline=(255, 0, 0), width=5)
for k, v in spaces.items():
    if v['src'] == 'added':
        d.ellipse([v['x'] - 16, v['y'] - 16, v['x'] + 16, v['y'] + 16], fill=(255, 255, 0), outline=(0, 0, 0), width=4)
        d.text((v['x'] + 20, v['y'] - 34), k, font=F, fill=(255, 255, 0), stroke_width=4, stroke_fill=(0, 0, 0))
for p, q in BRIDGES: d.line([p, q], fill=(255, 0, 0), width=10)
ov.resize((W // 3, H // 3), Image.LANCZOS).save(ovp + '_full.jpg', quality=88)
for nm, box in {'west': (0, 0, 2000, 2700), 'centre': (1700, 700, 3700, 2500), 'east': (3500, 700, 5595, 2700),
                'south': (1400, 2600, 5595, 3649)}.items():
    ov.crop(box).resize(((box[2] - box[0]) * 3 // 5, (box[3] - box[1]) * 3 // 5), Image.LANCZOS).save(f'{ovp}_{nm}.jpg', quality=86)
