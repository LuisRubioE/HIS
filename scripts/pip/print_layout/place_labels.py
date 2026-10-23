"""Place the port anchors and the city names of a scaled PIP board.

Ports: each anchor sits on the edge of its own space, pointing at the nearest
water of its sea zone, so it reads as that space's port; anchors of one space
are spread apart, and turned a little if they would land on a neighbour.
Names: each label picks, among eight places round its space, the one that
covers least of the other spaces, ports, roads, sea names, the room a stack of
counters needs (up and to the right of each space) and the names already set.

    python place.py BOARD.json        (rewrites it in place)
"""
import json, math, sys
import numpy as np
from PIL import Image, ImageDraw

P = sys.argv[1]
b = json.load(open(P))
S = float(b.get('symbolScale', 1))
vx, vy, vw, vh = map(float, b['viewBox'].split())
R = 2.0                                     # raster: board units per pixel
W, H = int(vw / R) + 1, int(vh / R) + 1
FRAME = 62                                  # the painted frame, board units

def px(x, y):
    return ((x - vx) / R, (y - vy) / R)

def cover(c):
    return {'key': 22 * 0.95 * 1.2, 'fortress': 22 * 1.34}.get(c['shape'], 22) * S

cities = [c for c in b['cities']]
byid = {c['id']: c for c in cities}
boxes = {'turn_track': (250, 120)}

# ── ports ────────────────────────────────────────────────────────────────────
areas = b.get('seaAreas', {})
_masks = {}
def sea_mask(sea):
    if sea not in _masks:
        m = Image.new('L', (W, H), 0); d = ImageDraw.Draw(m)
        for poly in areas.get(sea, []):
            d.polygon([px(x, y) for x, y in poly], fill=255)
        _masks[sea] = np.asarray(m) > 0
    return _masks[sea]

def nearest_water(c, sea):
    """Direction from the space to the open water of its sea close by: the
    mean of that sea's water within a little more than the nearest reach."""
    m = sea_mask(sea)
    X, Y = px(c['x'], c['y'])
    r0 = int(200 / R)
    j0, j1, i0, i1 = max(0, int(Y) - r0), min(H, int(Y) + r0), max(0, int(X) - r0), min(W, int(X) + r0)
    sub = m[j0:j1, i0:i1]
    jj, ii_ = np.nonzero(sub)
    if len(jj) == 0:
        lab = next(s['label'] for s in b['seas'] if s['id'] == sea)
        return math.atan2(lab[1] - c['y'], lab[0] - c['x'])
    dx, dy = (ii_ + i0 - X) * R, (jj + j0 - Y) * R
    dist = np.hypot(dx, dy)
    near = dist < dist.min() + 70
    return math.atan2(dy[near].mean(), dx[near].mean())

AR = 13 * S                                       # anchor radius
anchors = []                                      # (x, y, city id)
for c in cities:
    ports = c.get('ports') or []
    if not ports:
        continue
    angs = [nearest_water(c, p['sea']) for p in ports]
    # spread the anchors of one space at least 55 degrees apart
    if len(angs) > 1:
        order = sorted(range(len(angs)), key=lambda i: angs[i])
        for _ in range(20):
            for a_, b_ in zip(order, order[1:]):
                d = angs[b_] - angs[a_]
                if d < math.radians(55):
                    push = (math.radians(55) - d) / 2
                    angs[a_] -= push; angs[b_] += push
    rad = cover(c) + AR * 0.45
    for p, a0 in zip(ports, angs):
        best = None
        for da in (0, 15, -15, 30, -30, 45, -45):
            a = a0 + math.radians(da)
            x, y = c['x'] + math.cos(a) * rad, c['y'] + math.sin(a) * rad
            cost = abs(da) * 0.02
            for o in cities:
                if o is c or o['shape'] == 'region':
                    continue
                d = math.hypot(o['x'] - x, o['y'] - y)
                cost += max(0, cover(o) + AR - d) * 2
            for (ax, ay, _) in anchors:
                cost += max(0, 2 * AR + 12 - math.hypot(ax - x, ay - y)) * 2
            own = math.hypot(x - c['x'], y - c['y'])
            if any(math.hypot(x - o['x'], y - o['y']) < own for o in cities if o is not c and o['shape'] != 'region'):
                cost += 30
            if best is None or cost < best[0]:
                best = (cost, x, y)
        _, x, y = best
        anchors.append((x, y, c['id']))
        p['off'] = [round((x - c['x']) / S, 1), round((y - c['y']) / S, 1)]

# ── the cost raster for names ───────────────────────────────────────────────
cost = np.zeros((H, W), np.float32)
def paint(draw_fn, w):
    m = Image.new('L', (W, H), 0)
    draw_fn(ImageDraw.Draw(m))
    cost[:] += (np.asarray(m) > 0) * w

def disc(d, x, y, r):
    X, Y = px(x, y); d.ellipse([X - r / R, Y - r / R, X + r / R, Y + r / R], fill=255)
def rect(d, x0, y0, x1, y1):
    a, b_ = px(x0, y0); c_, d_ = px(x1, y1); d.rectangle([a, b_, c_, d_], fill=255)

# frame and off-board
paint(lambda d: (rect(d, vx, vy, vx + vw, vy + FRAME), rect(d, vx, vy + vh - FRAME, vx + vw, vy + vh),
                 rect(d, vx, vy, vx + FRAME, vy + vh), rect(d, vx + vw - FRAME, vy, vx + vw, vy + vh)), 60)
# spaces, boxes, ports
def spaces(d):
    for c in cities:
        if c['shape'] == 'region':
            rect(d, c['x'] - 66 * S, c['y'] - 33 * S, c['x'] + 66 * S, c['y'] + 33 * S)
        elif c['id'] in boxes:
            w, h = boxes[c['id']]; rect(d, c['x'] - w / 2 * S, c['y'] - h / 2 * S, c['x'] + w / 2 * S, c['y'] + h / 2 * S)
        else:
            disc(d, c['x'], c['y'], cover(c) + 3)
    for x, y, _ in anchors:
        disc(d, x, y, AR + 2)
paint(spaces, 40)
# room for a stack (three counters up-right), for ships at the port, and for
# the status markers at the lower left
# the opening stacks say how tall each stack will be at least
nstack = {}
for m in b.get('initialMarkers', []):
    if m.get('kind') in ('control', 'troops', 'leader', 'antipope'):
        nstack[m['city']] = nstack.get(m['city'], 0) + (2 if m.get('kind') == 'troops' and (m.get('count') or 1) > 6 else 1)
def stacks(d):
    for c in cities:
        if c['shape'] == 'region' or c['id'] in boxes:
            continue
        n = max(3, nstack.get(c['id'], 0))
        rect(d, c['x'] - 23 * S, c['y'] - 17 * S - (n - 1) * 10 * S, c['x'] + 23 * S + (n - 1) * 11 * S, c['y'] + 17 * S)
    for x, y, _ in anchors:
        rect(d, x - 23 * S, y - 15 * S - 10 * S, x + 23 * S + 11 * S, y + 15 * S)
paint(stacks, 8)
def status(d):
    for c in cities:
        if c['shape'] == 'region' or c['id'] in boxes:
            continue
        rc = (29 if c['shape'] == 'fortress' else 22) * S
        rect(d, c['x'] - rc * 0.72 - 13 * S - 20 * S, c['y'] + rc * 0.72 - 13 * S, c['x'] - rc * 0.72 + 13 * S, c['y'] + rc * 0.72 + 13 * S)
paint(status, 14)
# roads
def roads(d):
    for e in b['edges']:
        a, z = byid.get(e['from']), byid.get(e['to'])
        if not a or not z:
            continue
        pts = [px(a['x'], a['y'])] + [px(*v) for v in (e.get('via') or [])] + [px(z['x'], z['y'])]
        d.line(pts, fill=255, width=int(8 / R))
paint(roads, 3)
# sea and territory names
def names(d):
    for s in b['seas']:
        w = len(s['name']) * (25 * 0.72 + 6); x, y = s['label']
        rect(d, x - w / 2, y - 22, x + w / 2, y + 6)
    for r in b.get('regions', []):
        w = len(r['name']) * 22; x, y = r['label']
        rect(d, x - w / 2, y - 22, x + w / 2, y + 8)
paint(names, 8)

ii = np.zeros((H + 1, W + 1), np.float64)
def rebuild():
    ii[1:, 1:] = cost.cumsum(0).cumsum(1)
def rect_cost(x0, y0, x1, y1):
    a, b_ = px(x0, y0); c_, d_ = px(x1, y1)
    a, c_ = int(max(0, min(W, a))), int(max(0, min(W, c_)))
    b_, d_ = int(max(0, min(H, b_))), int(max(0, min(H, d_)))
    if c_ <= a or d_ <= b_:
        return 1e6
    return float(ii[d_, c_] - ii[b_, c_] - ii[d_, a] + ii[b_, a])

def label_box(c):
    cap = bool(c.get('capital'))
    n = c['name']
    w = len(n) * (11.6 if cap else 8.3) + (14 if cap else 12)
    return w

def candidates(c):
    k = cover(c); w = label_box(c); out = []
    g = 5
    # (anchor, lx, ly, preference)
    out.append(('middle', 0, k + g + 14, 0))
    out.append(('middle', 0, -(k + g + 6), 1.2))
    out.append(('start', k + g + 6, 4, 1.6))
    out.append(('end', -(k + g + 6), 4, 1.6))
    d = k * 0.72
    out.append(('start', d, d + g + 14, 2.2))
    out.append(('end', -d, d + g + 14, 2.2))
    out.append(('start', d, -(d + g + 6), 2.6))
    out.append(('end', -d, -(d + g + 6), 2.6))
    return out

def rect_of(c, cand):
    anc, lx, ly, _ = cand; w = label_box(c)
    x0 = c['x'] + (lx - w / 2 if anc == 'middle' else (lx - w if anc == 'end' else lx - 6))
    return (x0, c['y'] + ly - 13.5, x0 + w, c['y'] + ly + 6)

labelled = [c for c in cities if c['shape'] != 'region' and c['id'] not in boxes]
choice = {}
def place(c):
    best = None
    for cand in candidates(c):
        r = rect_of(c, cand)
        area = (r[2] - r[0]) * (r[3] - r[1]) / (R * R)
        v = rect_cost(*r) / area + cand[3] * 1.5
        # a name must read as its own space's: none nearer to another space
        mx, my = (r[0] + r[2]) / 2, (r[1] + r[3]) / 2
        own = math.hypot(mx - c['x'], my - c['y'])
        if any(math.hypot(mx - o['x'], my - o['y']) < own for o in labelled if o is not c):
            v += 8
        if best is None or v < best[0]:
            best = (v, cand, r)
    return best

def stamp(r, w):
    m = Image.new('L', (W, H), 0); d = ImageDraw.Draw(m)
    a, b_ = px(r[0] - 3, r[1] - 2); c_, d_ = px(r[2] + 3, r[3] + 2); d.rectangle([a, b_, c_, d_], fill=255)
    cost[:] += (np.asarray(m) > 0) * w

rebuild()
first = sorted(labelled, key=lambda c: -place(c)[0])
for c in first:
    v, cand, r = place(c)
    choice[c['id']] = (cand, r); stamp(r, 40); rebuild()
for _ in range(2):                     # second thoughts, each with all the others set
    for c in first:
        cand, r = choice[c['id']]
        stamp(r, -40); rebuild()
        v, cand, r = place(c)
        choice[c['id']] = (cand, r); stamp(r, 40); rebuild()

bad = []
for c in labelled:
    cand, r = choice[c['id']]
    c['labelAnchor'], c['labelDx'], c['labelDy'] = cand[0], round(cand[1], 1), round(cand[2], 1)
    stamp(r, -40)
rebuild()
for c in labelled:
    cand, r = choice[c['id']]
    area = (r[2] - r[0]) * (r[3] - r[1]) / (R * R)
    v = rect_cost(*r) / area
    if v > 4:
        bad.append((c['id'], round(v, 1)))
json.dump(b, open(P, 'w'), ensure_ascii=False, indent=1)
print('ports placed:', len(anchors), ' labels:', len(labelled), ' still crowded:', sorted(bad, key=lambda t: -t[1])[:25])
