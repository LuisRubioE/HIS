import sys, json
import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as ndi
Image.MAX_IMAGE_PIXELS = None
img, conn, paths, out = sys.argv[1:5]
im = Image.open(img).convert('RGB')
a = np.asarray(im).astype(np.int16); H, W = a.shape[:2]
R, G, B = a[..., 0], a[..., 1], a[..., 2]
f = 2
gray = a.mean(2)
ink = (gray < 92) & (np.abs(R - B) < 60); ink = ndi.binary_opening(ink, structure=np.ones((4, 4)))
water = (B - R > 10) & (B - R < 62) & (B < 190) & (G - R > 5) & (B - G > -12) & (G - R < 45)
water = ndi.uniform_filter(water.astype(np.float32), 9) > 0.45
wl, _ = ndi.label(water); ws = ndi.sum(water, wl, index=np.arange(1, wl.max() + 1))
sea = np.isin(wl, np.nonzero(ws > 20000)[0] + 1)
parch = (R > 150) & (G > 125) & (B > 85) & (R - B > 25) & (R - B < 95) & (np.abs(R - G) < 40)
shore = ndi.binary_dilation(sea, iterations=34) & ndi.binary_dilation(parch, iterations=10)
D = json.load(open(conn)); sp = D['spaces']
P = json.load(open(paths))
tok = Image.new('L', (W, H), 0); td = ImageDraw.Draw(tok)
for n, s in sp.items():
    r = s['r'] + 16; td.ellipse([s['x'] - r, s['y'] - r, s['x'] + r, s['y'] + r], fill=255)
td.rectangle([3410, 0, 3815, 262], fill=255)              # Paris cartouche
tok = np.asarray(tok) > 0
# main map and Canary box only
area = np.zeros((H, W), bool); area[:2620, :] = True; area[2620:, 1480:2570] = True
lineink = ink & ~tok & ~shore & area
# what the accepted routes explain
ex = Image.new('L', (W, H), 0); ed = ImageDraw.Draw(ex)
for p in P: ed.line([tuple(q) for q in p['path']], fill=255, width=26)
ex = np.asarray(ex) > 0
resid = lineink & ~ex
lab, n = ndi.label(resid, structure=np.ones((3, 3)))
objs = ndi.find_objects(lab)
cands = []
for k, sl in enumerate(objs, 1):
    h, w = sl[0].stop - sl[0].start, sl[1].stop - sl[1].start
    size = int((lab[sl] == k).sum())
    if max(h, w) >= 45 and size >= 120:
        cy, cx = (sl[0].start + sl[0].stop) // 2, (sl[1].start + sl[1].stop) // 2
        near = sorted(sp, key=lambda m: (sp[m]['x'] - cx) ** 2 + (sp[m]['y'] - cy) ** 2)[:3]
        cands.append({'x': int(cx), 'y': int(cy), 'len': int(max(h, w)), 'px': size, 'near': near})
print('residual line pieces', len(cands))
# overlap / detour of accepted routes
segs = {}
for p in P:
    m = Image.new('L', (W // 4, H // 4), 0); md = ImageDraw.Draw(m)
    md.line([(x / 4, y / 4) for x, y in p['path']], fill=255, width=3)
    segs[(p['a'], p['b'])] = np.asarray(m) > 0
cov = sum(v.astype(np.uint8) for v in segs.values())
rides = []
for p in P:
    k = (p['a'], p['b']); m = segs[k]
    shared = float((cov[m] > 1).mean()) if m.any() else 0
    pts = np.array(p['path']); L = float(np.hypot(*np.diff(pts, axis=0).T).sum())
    A, Bb = sp[p['a']], sp[p['b']]
    chord = max(1.0, float(np.hypot(A['x'] - Bb['x'], A['y'] - Bb['y'])) - A['r'] - Bb['r'])
    rides.append({'a': p['a'], 'b': p['b'], 'kind': p['kind'], 'shared': round(shared, 2), 'detour': round(L / chord, 2)})
json.dump({'residual': cands, 'routes': rides}, open(out, 'w'), indent=0)
for r in sorted(rides, key=lambda r: -max(r['shared'], (r['detour'] - 1) / 2)):
    if r['shared'] > 0.35 or r['detour'] > 1.6: print('SUSPECT', r)
for c in cands: print('MISS?', c)
# picture of the residue
vis = np.asarray(im).copy(); vis[resid] = (255, 0, 0)
Image.fromarray(vis).resize((W // 3, H // 3), Image.LANCZOS).save(out.replace('.json', '.jpg'), quality=85)
