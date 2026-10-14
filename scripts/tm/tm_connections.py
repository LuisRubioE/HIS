# Tanto Monta: find the land connections between spaces on map.jpg.
# For every pair of nearby spaces, the cheapest route over ink is traced
# (other spaces are walls), and the route is classed by its gaps: a solid
# line has none, a pass (dashed line) has short regular ones, and no
# connection leaves long stretches of bare parchment.
# usage: tm_connections.py data/tm-vassal.json data/tm-seas.json map.jpg
#        data/tm-connections.json overlay_prefix
import sys, json, math
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage as ndi
from skimage.graph import MCP_Geometric
Image.MAX_IMAGE_PIXELS = None
vj, sj, img, out, ovp = sys.argv[1:6]

im = Image.open(img).convert('RGB')
a = np.asarray(im).astype(np.int16)
H, W = a.shape[:2]
R, G, B = a[..., 0], a[..., 1], a[..., 2]
gray = (R + G + B) / 3

# ---------------------------------------------------------------- spaces
LAND_ZONES = {'Portugal', 'France', 'Navarre', 'Ros', 'Ceuta', 'North Africa', 'Al-Andalus',
              'España', 'Italy', 'Canarias', 'Mallorca'}
SKIP = ('sea', 'cape bojador entry', 'pope')
vas = json.load(open(vj))['Map']
spaces = {}
for z in vas['zones']:
    if z['name'] not in LAND_ZONES: continue
    for r in z['regions']:
        n = r['name'].strip()
        if n.lower().startswith(SKIP) or 'CARAVAN' in n: continue
        spaces[n] = {'x': r['x'], 'y': r['y'], 'zone': z['name']}
for n, v in json.load(open(sj))['addedSpaces'].items():
    spaces[n] = {'x': v['x'], 'y': v['y'], 'zone': 'Sicily' if v['y'] > 2000 else 'Sardinia'}
# spaces drawn as something other than a token: their full footprint (x0, y0, x1, y1)
BOXES = {'Paris': (3425, 0, 3800, 248)}
names = sorted(spaces)
P = np.array([[spaces[n]['x'], spaces[n]['y']] for n in names], float)
print('spaces', len(names))

# ---------------------------------------------------------------- masks
water = (B - R > 10) & (B - R < 62) & (B < 190) & (G - R > 5) & (B - G > -12) & (G - R < 45)
water = ndi.uniform_filter(water.astype(np.float32), 9) > 0.45
parch = (R > 150) & (G > 125) & (B > 85) & (R - B > 25) & (R - B < 95) & (np.abs(R - G) < 40)
background = parch | water

# token radius: the first ring around the centre that is mostly background
radius = {}
ang = np.linspace(0, 2 * np.pi, 180, endpoint=False)
for n in names:
    x, y = spaces[n]['x'], spaces[n]['y']
    rr = 70
    for r in range(36, 112, 2):
        xs = np.clip((x + r * np.cos(ang)).astype(int), 0, W - 1)
        ys = np.clip((y + r * np.sin(ang)).astype(int), 0, H - 1)
        if background[ys, xs].mean() > 0.5: rr = r; break
    radius[n] = rr
    spaces[n]['r'] = rr

ink = (gray < 92) & (np.abs(R - B) < 60)
ink = ndi.binary_opening(ink, structure=np.ones((4, 4)))       # drop lettering, hairlines, dotted borders
# the sea proper: large bodies of water only (the shading of blue tokens reads as water too)
wl, _ = ndi.label(water)
ws = ndi.sum(water, wl, index=np.arange(1, wl.max() + 1))
sea = np.isin(wl, np.nonzero(ws > 20000)[0] + 1)
# the shoreline touches both sea and land; a line drawn across open water does not
coast = (ndi.binary_dilation(sea, iterations=12) & ~ndi.binary_erosion(sea, iterations=2)
         & ndi.binary_dilation(parch, iterations=10))
ink &= ~coast                                                   # the shoreline is not a road
near_sea = ndi.binary_dilation(sea[::2, ::2], iterations=24)    # half resolution, ~48 full px
# a stricter variant with the whole shoreline and its hatching gone, for routes that hug the coast
shore = ndi.binary_dilation(sea, iterations=34) & ndi.binary_dilation(parch, iterations=10)
ink_inland = ink & ~shore

# half resolution for the searches
f = 2
def halve(m): return m[: H // f * f, : W // f * f].reshape(H // f, f, W // f, f).max(axis=(1, 3))
inkh = halve(ink)
inkh_inland = halve(ink_inland)
# ink density around a route: a single drawn line is sparse, a hatched shore is dense
dens = ndi.uniform_filter(inkh.astype(np.float32), 11)
Hh, Wh = inkh.shape
yy, xx = np.mgrid[0:Hh, 0:Wh]

def disc_mask(shape, cx, cy, r, ox, oy):
    h, w = shape
    Y, X = np.ogrid[oy:oy + h, ox:ox + w]
    return (X - cx) ** 2 + (Y - cy) ** 2 <= r * r

def foot(shape, n, pad, ox, oy):
    # a space's footprint in half-resolution crop coordinates, grown by pad (full px)
    if n in BOXES:
        x0, y0, x1, y1 = [v / f for v in BOXES[n]]
        p = pad / f
        h, w = shape
        Y, X = np.ogrid[oy:oy + h, ox:ox + w]
        return (X >= x0 - p) & (X <= x1 + p) & (Y >= y0 - p) & (Y <= y1 + p)
    cx, cy = spaces[n]['x'] / f, spaces[n]['y'] / f
    return disc_mask(shape, cx, cy, (radius[n] + pad) / f, ox, oy)

def dist_out(n, px, py):
    # distance (full px) from points to the edge of a space's footprint
    if n in BOXES:
        x0, y0, x1, y1 = BOXES[n]
        dx = np.maximum(np.maximum(x0 - px, 0), px - x1); dy = np.maximum(np.maximum(y0 - py, 0), py - y1)
        return np.hypot(dx, dy)
    return np.hypot(px - spaces[n]['x'], py - spaces[n]['y']) - radius[n]

GAP_COST, INK_COST = 14.0, 1.0
MAXD = 900
pairs = []
for i in range(len(names)):
    for j in range(i + 1, len(names)):
        d = np.hypot(*(P[i] - P[j]))
        if d < MAXD: pairs.append((i, j, d))
print('candidate pairs', len(pairs))

def trace(i, j, inkh=inkh):
    a_, b_ = names[i], names[j]
    (x1, y1), (x2, y2) = P[i] / f, P[j] / f
    m = 260 / f
    ox, oy = int(max(0, min(x1, x2) - m)), int(max(0, min(y1, y2) - m))
    ex, ey = int(min(Wh, max(x1, x2) + m)), int(min(Hh, max(y1, y2) + m))
    sub = inkh[oy:ey, ox:ex]
    cost = np.where(sub, INK_COST, GAP_COST).astype(np.float64)
    # other spaces are walls
    for k, n in enumerate(names):
        if k in (i, j): continue
        cx, cy = P[k] / f
        if n not in BOXES and (cx + 70 < ox or cx - 70 > ex or cy + 70 < oy or cy - 70 > ey): continue
        cost[foot(sub.shape, n, 9, ox, oy)] = 1e6          # the token and its dark outline
    sa = foot(sub.shape, a_, 11, ox, oy)
    sb = foot(sub.shape, b_, 11, ox, oy)
    cost[sa] = 0.01; cost[sb] = 0.01
    mcp = MCP_Geometric(cost)
    starts = np.argwhere(sa)
    if len(starts) > 400: starts = starts[:: len(starts) // 400 + 1]
    cum, _ = mcp.find_costs(starts.tolist())
    ends = np.argwhere(sb)
    k = ends[np.argmin(cum[sb])]
    path = np.array(mcp.traceback(tuple(k)))
    # judge only the stretch clear of both tokens
    py, px = path[:, 0] + oy, path[:, 1] + ox
    keep = (dist_out(a_, px * f, py * f) > 14) & (dist_out(b_, px * f, py * f) > 14)
    if keep.sum() < 6:      # tokens almost touching: judge the whole stretch between them
        keep = (dist_out(a_, px * f, py * f) > 2) & (dist_out(b_, px * f, py * f) > 2)
    on = inkh[py[keep], px[keep]] if keep.any() else np.array([], bool)
    blocked = (cost[path[:, 0], path[:, 1]] >= 1e6).any()
    coastal = float(near_sea[py[keep], px[keep]].mean()) if keep.any() else 0.0
    density = float(np.median(dens[py[keep], px[keep]])) if keep.any() else 0.0
    if len(on) < 4:
        return dict(kind='touch', frac=1.0, gap=0, n=int(len(on)), path=list(zip((px * f).tolist(), (py * f).tolist())), blocked=bool(blocked))
    gaps, run = [], 0
    for v in on:
        if v:
            if run: gaps.append(run); run = 0
        else: run += 1
    if run: gaps.append(run)
    frac = float(on.mean()); g = max(gaps) if gaps else 0
    ngap = sum(1 for x in gaps if x >= 2)
    # a solid line may be cut once (a label, a river); a dashed one breaks
    # every ~11 half-px with gaps of ~4
    if blocked: kind = 'none'
    elif (frac >= 0.9 and g <= 6 and ngap <= 1) or (frac >= 0.85 and g <= 12 and ngap == 1): kind = 'road'
    elif g <= 8 and 0.40 <= frac < 0.9 and ngap >= max(1, len(on) // 30): kind = 'pass'
    else: kind = 'none'
    if kind != 'none' and coastal > 0.5 and density > 0.5: kind = 'coastal'   # rides the shoreline
    return dict(kind=kind, frac=round(frac, 3), gap=int(g), ngap=ngap, n=int(len(on)), coastal=round(coastal, 2),
                density=round(density, 2),
                path=list(zip((px * f).tolist(), (py * f).tolist())), blocked=bool(blocked))

if len(sys.argv) > 6:
    # debugging: trace only the named pairs ("A:B,C:D") and draw what the search sees
    for k, pr in enumerate(sys.argv[6].split(',')):
        a_, b_ = pr.split(':'); i, j = names.index(a_), names.index(b_)
        t = trace(i, j)
        print(a_, b_, {k2: v for k2, v in t.items() if k2 != 'path'}, 'r', radius[a_], radius[b_])
        x0, y0 = int(min(P[i][0], P[j][0])) - 200, int(min(P[i][1], P[j][1])) - 200
        x1_, y1_ = int(max(P[i][0], P[j][0])) + 200, int(max(P[i][1], P[j][1])) + 200
        x0, y0 = max(0, x0), max(0, y0)
        crop = np.asarray(im.crop((x0, y0, x1_, y1_))).copy()
        crop[ink[y0:y1_, x0:x1_]] = (255, 0, 0)
        cim = Image.fromarray(crop); cd = ImageDraw.Draw(cim)
        for n in names:
            x, y = spaces[n]['x'] - x0, spaces[n]['y'] - y0
            rr = radius[n] + (11 if n in (a_, b_) else 9)
            cd.ellipse([x - rr, y - rr, x + rr, y + rr], outline=(0, 255, 0) if n in (a_, b_) else (255, 255, 0), width=3)
        cd.line([(px - x0, py - y0) for px, py in t['path']], fill=(0, 120, 255), width=4)
        cim.save(f'{ovp}_dbg{k}.png')
    sys.exit()

res = []
for c, (i, j, d) in enumerate(pairs):
    t = trace(i, j)
    if t['kind'] == 'coastal':
        # the route found rode the shoreline: look again with the shore erased
        t2 = trace(i, j, inkh_inland)
        t = t2 if t2['kind'] in ('road', 'pass') else dict(t, kind='none')
        t['retraced'] = True
    t.update(a=names[i], b=names[j], dist=round(d))
    res.append(t)
    if c % 200 == 0: print(c, '/', len(pairs), flush=True)

found = [r for r in res if r['kind'] in ('road', 'pass', 'coastal')]
print('roads', sum(r['kind'] == 'road' for r in found), 'passes', sum(r['kind'] == 'pass' for r in found),
      'coastal', sum(r['kind'] == 'coastal' for r in found), 'touch', sum(r['kind'] == 'touch' for r in res))
json.dump({'spaces': {n: spaces[n] for n in names},
           'connections': [{k: r.get(k) for k in ('a', 'b', 'kind', 'frac', 'gap', 'ngap', 'coastal', 'density', 'retraced', 'dist')} for r in found],
           'touching': [{k: r.get(k) for k in ('a', 'b', 'dist')} for r in res if r['kind'] == 'touch'],
           'near_misses': [{k: r.get(k) for k in ('a', 'b', 'kind', 'frac', 'gap', 'ngap', 'dist')}
                           for r in res if r['kind'] == 'none' and r['frac'] > 0.6 and r['dist'] < 600]},
          open(out, 'w'), indent=1, ensure_ascii=False)
json.dump([{'a': r['a'], 'b': r['b'], 'kind': r['kind'], 'path': r['path'][::3]} for r in found],
          open(out.replace('.json', '-paths.json'), 'w'))

# ---------------------------------------------------------------- overlay
ov = im.copy(); d = ImageDraw.Draw(ov)
for r in found:
    col = {'road': (0, 200, 255), 'pass': (255, 40, 200), 'coastal': (255, 140, 0)}[r['kind']]
    d.line([tuple(p) for p in r['path']], fill=col, width=9)
for n in names:
    x, y, rr = spaces[n]['x'], spaces[n]['y'], spaces[n]['r']
    d.ellipse([x - rr, y - rr, x + rr, y + rr], outline=(255, 255, 0), width=3)
ov.resize((W // 3, H // 3), Image.LANCZOS).save(ovp + '_full.jpg', quality=88)
for nm, box in {'nw': (300, 100, 2300, 1500), 'ne': (2200, 0, 4300, 1500), 'it': (3600, 600, 5595, 2700),
                'sw': (0, 1500, 2000, 3100), 'se': (1800, 1700, 3800, 2700), 'can': (1450, 2600, 2600, 3649)}.items():
    ov.crop(box).resize(((box[2] - box[0]) * 9 // 20, (box[3] - box[1]) * 9 // 20), Image.LANCZOS).save(f'{ovp}_{nm}.jpg', quality=85)
