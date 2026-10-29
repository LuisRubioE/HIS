# Tanto Monta: read the land connections off map.jpg by following the drawn
# strokes themselves. With every space token (and its dark rim) cut out of
# the ink, each connection is left as a free-standing strand that starts at
# one token and ends at another: a solid line is one long piece, a pass is a
# chain of short dashes. A strand that reaches exactly two tokens is a
# connection between them; anything else is reported for a look by eye.
# usage: tm_strands.py data/tm-connections.json(spaces) map.jpg out.json overlay_prefix
import sys, json
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage as ndi
Image.MAX_IMAGE_PIXELS = None
cj, img, out, ovp = sys.argv[1:5]

im = Image.open(img).convert('RGB')
a = np.asarray(im).astype(np.int16)
H, W = a.shape[:2]
R, G, B = a[..., 0], a[..., 1], a[..., 2]
spaces = json.load(open(cj))['spaces']
names = sorted(spaces)
BOXES = {'Paris': (3425, 0, 3800, 248)}

# ---------------------------------------------------------------- masks
water = (B - R > 10) & (B - R < 62) & (B < 190) & (G - R > 5) & (B - G > -12) & (G - R < 45)
water = ndi.uniform_filter(water.astype(np.float32), 9) > 0.45
parch = (R > 150) & (G > 125) & (B > 85) & (R - B > 25) & (R - B < 95) & (np.abs(R - G) < 40)
ink = (a.mean(2) < 92) & (np.abs(R - B) < 60)
ink = ndi.binary_opening(ink, structure=np.ones((4, 4)))          # lettering, hairlines, hatching
# the coastline: ink lying between water and land
coastline = ndi.binary_dilation(water, iterations=6) & ndi.binary_dilation(parch, iterations=6)
ink &= ~coastline

# token footprints, grown over their dark rims
tok = Image.new('I', (W, H), 0); td = ImageDraw.Draw(tok)
for k, n in enumerate(names, 1):
    s = spaces[n]
    if n in BOXES:
        x0, y0, x1, y1 = BOXES[n]; td.rectangle([x0 - 9, y0 - 9, x1 + 9, y1 + 9], fill=k)
    else:
        r = s['r'] + 9; td.ellipse([s['x'] - r, s['y'] - r, s['x'] + r, s['y'] + r], fill=k)
tok = np.asarray(tok)
# where a strand may attach: a band just outside each footprint
grown = ndi.grey_dilation(tok, size=(29, 29))
band = np.where(tok == 0, grown, 0)

# the map proper and the Canary box; no furniture
area = np.zeros((H, W), bool); area[:2620, :] = True; area[2620:, 1480:2570] = True
for x0, y0, x1, y1 in [(0, 0, 640, 1180), (5050, 0, 5595, 330)]:   # VP depot and noble tracks
    area[y0:y1, x0:x1] = False
lines = ink & (tok == 0) & area

# ---------------------------------------------------------------- pieces
lab, n = ndi.label(lines, structure=np.ones((3, 3)))
objs = ndi.find_objects(lab)
sizes = ndi.sum(lines, lab, index=np.arange(1, n + 1))
ext = np.array([max(o[0].stop - o[0].start, o[1].stop - o[1].start) for o in objs])
SOLID, DASH_MIN, DASH_MAX = 48, 9, 47
solid_ids = np.nonzero((ext >= SOLID) & (sizes >= 160))[0] + 1
dash_ids = np.nonzero((ext >= DASH_MIN) & (ext < SOLID) & (sizes >= 40))[0] + 1
solid = np.isin(lab, solid_ids)
dash = np.isin(lab, dash_ids)
print('pieces', n, 'solid', len(solid_ids), 'dash', len(dash_ids))

def touches(mask):
    t = band[mask]; t = t[t > 0]
    return sorted({names[v - 1] for v in np.unique(t)})

# a solid line may be cut by a name label or a river; mend gaps of up to ~36 px
# between solid pieces before reading them
solid_m = ndi.binary_closing(solid, structure=np.ones((3, 3)), iterations=1)
# chains of dashes: dashes ~20 px long with ~10 px gaps
dash_m = ndi.binary_dilation(dash, iterations=7)

found = {}
report = []
def read(mask, kind):
    lb, m = ndi.label(mask, structure=np.ones((3, 3)))
    for k, sl in enumerate(ndi.find_objects(lb), 1):
        sub = lb[sl] == k
        e = max(sub.shape)
        if e < 40: continue
        full = np.zeros((H, W), bool); full[sl] = sub
        ts = touches(full)
        k_ = kind
        if kind == 'pass' and len(np.unique(lab[full & dash])) < 2:
            k_ = 'road'          # one short stroke between two close tokens: a solid line
        cy, cx = (sl[0].start + sl[0].stop) // 2, (sl[1].start + sl[1].stop) // 2
        if len(ts) == 2:
            key = tuple(ts)
            prev = found.get(key)
            if prev and prev != k_: report.append({'why': 'both kinds', 'pair': key, 'at': [int(cx), int(cy)]})
            found[key] = k_ if not prev else prev
        else:
            report.append({'why': f'{kind} touching {len(ts)}', 'spaces': ts, 'at': [int(cx), int(cy)], 'extent': int(e)})
read(solid_m, 'road')
read(dash_m, 'pass')
print('connections', len(found), 'roads', sum(v == 'road' for v in found.values()), 'passes', sum(v == 'pass' for v in found.values()))
print('to check', len(report))
json.dump({'connections': [{'a': k[0], 'b': k[1], 'kind': v} for k, v in sorted(found.items())], 'check': report},
          open(out, 'w'), indent=1, ensure_ascii=False)

# ---------------------------------------------------------------- overlay
vis = np.asarray(im).copy()
vis[solid] = (0, 170, 255); vis[dash] = (255, 0, 200)
ov = Image.fromarray(vis); d = ImageDraw.Draw(ov, 'RGBA')
F = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 26)
for k, (pair, kind) in enumerate(sorted(found.items())):
    A, Bb = spaces[pair[0]], spaces[pair[1]]
    d.line([(A['x'], A['y']), (Bb['x'], Bb['y'])], fill=(255, 255, 255, 150), width=3)
for r in report:
    x, y = r['at']; d.ellipse([x - 26, y - 26, x + 26, y + 26], outline=(255, 0, 0, 255), width=6)
tiles = {'1': (450, 80, 1850, 1300), '2': (1650, 80, 3050, 1300), '3': (2850, 0, 4250, 1250),
         '4': (4100, 300, 5595, 1500), '5': (0, 1250, 1400, 2700), '6': (1250, 1250, 2650, 2450),
         '7': (2550, 1100, 3950, 2600), '8': (3800, 1300, 5200, 2700), '9': (1450, 2600, 2600, 3649)}
for k, box in tiles.items():
    t = ov.crop(box); t.resize((int(t.width * 0.62), int(t.height * 0.62)), Image.LANCZOS).save(f'{ovp}_{k}.jpg', quality=86)
