# PIP: place the city name banners so they clear each other, the tokens,
# the port anchors, the painted names and, where they can, the roads.
# Geometry comes from the rendered board (boxes measured in the browser);
# the result is written back to pip-board.json as labelDx / labelDy /
# labelAnchor on the cities whose banner moves.
# usage: pip_place_labels.py geom.json pip-board.json [--write]
import sys, json, re, itertools
import numpy as np

geom_p, board_p = sys.argv[1], sys.argv[2]
WRITE = '--write' in sys.argv
G = json.load(open(geom_p))
board = json.load(open(board_p))
cities = {c['id']: c for c in G['cities']}
bcity = {c['id']: c for c in board['cities']}

def inter(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0]); h = min(a[3], b[3]) - max(a[1], b[1])
    return w * h if w > 0 and h > 0 else 0.0

def shrink(b, k): return [b[0] + k, b[1] + k, b[2] - k, b[3] - k]
def grow(b, k): return shrink(b, -k)

# road and pass segments, with their bends
segs = []
for e in board.get('edges', []):
    a, b = bcity.get(e['from']), bcity.get(e['to'])
    if not a or not b: continue
    pts = [(a['x'], a['y'])] + [tuple(v) for v in e.get('via', [])] + [(b['x'], b['y'])]
    segs += list(zip(pts, pts[1:]))

def seg_len_in(box, p, q, n=12):
    # rough length of a segment inside a box, by sampling
    xs = np.linspace(p[0], q[0], n); ys = np.linspace(p[1], q[1], n)
    inside = (xs > box[0]) & (xs < box[2]) & (ys > box[1]) & (ys < box[3])
    return inside.mean() * np.hypot(q[0] - p[0], q[1] - p[1])

obst = [o['b'] for o in G['obst']]
movable = [c for c in G['cities'] if not c['region'] and c['label']]
fixed_label_boxes = [c['label'] for c in G['cities'] if c['region'] and c['label']]
shapes = {c['id']: shrink(c['shape'], 3) for c in G['cities']}
ports = [p for c in G['cities'] for p in c['ports']]
vb = [float(v) for v in G['vb'].split()]
bounds = [vb[0] + 56, vb[1] + 56, vb[0] + vb[2] - 56, vb[1] + vb[3] - 56]

# candidate centres for a banner of size w x h around a token of half-size r
def candidates(c):
    s = c['shape']; r = max(s[2] - s[0], s[3] - s[1]) / 2
    lb = c['label']; w, h = lb[2] - lb[0], lb[3] - lb[1]
    g = 3
    out = [('below', 0, r + g + h / 2, 0), ('above', 0, -(r + g + h / 2), 220),
           ('right', r + g + w / 2, 0, 420), ('left', -(r + g + w / 2), 0, 420)]
    for sx, sy, nm in ((1, 1, 'below-right'), (-1, 1, 'below-left'), (1, -1, 'above-right'), (-1, -1, 'above-left')):
        out.append((nm, sx * (r * 0.55 + w / 2), sy * (r * 0.75 + h / 2), 520))
    for dy in (-16, 16):
        out.append((f'right{dy:+d}', r + g + w / 2, dy, 470))
        out.append((f'left{dy:+d}', -(r + g + w / 2), dy, 470))
    for k, extra in ((1, 16), (2, 32)):
        out.append((f'below+{k}', 0, r + g + h / 2 + extra, 300 * k))
        out.append((f'above+{k}', 0, -(r + g + h / 2 + extra), 300 * k + 220))
        for sx in (1, -1):
            out.append((f'below{"r" if sx > 0 else "l"}{k}', sx * 22 * k, r + g + h / 2, 260 * k))
            out.append((f'above{"r" if sx > 0 else "l"}{k}', sx * 22 * k, -(r + g + h / 2), 260 * k + 220))
    for sx in (1, -1):
        out.append((f'below{"r" if sx > 0 else "l"}3', sx * min(w / 2, 66), r + g + h / 2, 700))
        out.append((f'above{"r" if sx > 0 else "l"}3', sx * min(w / 2, 66), -(r + g + h / 2), 900))
    return out, w, h

def box_at(c, dx, dy, w, h):
    cx, cy = c['x'] + dx, c['y'] + dy
    return [cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2]

cand = {}
for c in movable:
    cs, w, h = candidates(c)
    cand[c['id']] = [(nm, dx, dy, pref, box_at(c, dx, dy, w, h)) for nm, dx, dy, pref in cs]

# where each banner sits now
def current_choice(c):
    lb = c['label']; cx, cy = (lb[0] + lb[2]) / 2 - c['x'], (lb[1] + lb[3]) / 2 - c['y']
    best = min(range(len(cand[c['id']])), key=lambda k: abs(cand[c['id']][k][1] - cx) + abs(cand[c['id']][k][2] - cy))
    return best

# counters stack up and to the right of a city, the leader medallion beside
# them: banners keep out of that corner wherever troops may stand
def marker_zone(c):
    s = c['shape']; r = max(s[2] - s[0], s[3] - s[1]) / 2
    return [c['x'] - 14, c['y'] - r - 50, c['x'] + r + 56, c['y'] + 6]
zones = {c['id']: marker_zone(c) for c in G['cities'] if not c['region']}

def box_gap(box, c):
    # distance from a banner to a token's rim
    s = c['shape']; r = max(s[2] - s[0], s[3] - s[1]) / 2
    dx = max(box[0] - c['x'], 0, c['x'] - box[2]); dy = max(box[1] - c['y'], 0, c['y'] - box[3])
    return max(0.0, float(np.hypot(dx, dy)) - r)

towns = [c for c in G['cities'] if not c['region']]
def ambiguity(cid, box):
    # a banner must read as its own town's: clearly nearer to it than to any other
    own = box_gap(box, cities[cid]); worst = 0.0
    for o in towns:
        if o['id'] == cid or abs(o['x'] - cities[cid]['x']) > 320 or abs(o['y'] - cities[cid]['y']) > 320: continue
        d = box_gap(box, o)
        if d < own + 4: worst = max(worst, own + 4 - d)
    return worst

def static_cost(cid, box):
    cost = 0.0
    amb = ambiguity(cid, box)
    if amb: cost += 3000 + 80 * amb
    for oid, z in zones.items(): cost += (11 if oid == cid else 4) * inter(box, z)
    for oid, sb in shapes.items():
        cost += 12 * inter(box, grow(sb, 2) if oid != cid else sb)
    for p in ports: cost += 12 * inter(box, grow(p, 2))
    for o in obst: cost += 5 * inter(box, o)
    for o in fixed_label_boxes: cost += 12 * inter(box, o)
    for p, q in segs: cost += 7 * seg_len_in(box, p, q)
    if box[0] < bounds[0] or box[1] < bounds[1] or box[2] > bounds[2] or box[3] > bounds[3]: cost += 1e5
    return cost

st = {cid: [static_cost(cid, cb[4]) + cb[3] for cb in cands] for cid, cands in cand.items()}
choice = {c['id']: current_choice(c) for c in movable}

def label_overlap(cid, box):
    t = 0.0
    for oid, k in choice.items():
        if oid == cid: continue
        t += 15 * inter(grow(box, 3), cand[oid][k][4])
    return t

def total():
    return sum(st[cid][k] + label_overlap(cid, cand[cid][k][4]) / 2 for cid, k in choice.items())

before = {cid: k for cid, k in choice.items()}
print('cost before', round(total()))
for it in range(40):
    changed = 0
    for cid in sorted(choice, key=lambda c: -st[c][choice[c]]):
        best = min(range(len(cand[cid])), key=lambda k: st[cid][k] + label_overlap(cid, cand[cid][k][4]))
        if best != choice[cid]: choice[cid] = best; changed += 1
    if not changed: break
print('cost after', round(total()), 'iterations', it + 1)

# report remaining clashes
bad = []
for (a, ka), (b, kb) in itertools.combinations(choice.items(), 2):
    if inter(cand[a][ka][4], cand[b][kb][4]) > 0: bad.append(('label', a, b))
for cid, k in choice.items():
    box = cand[cid][k][4]
    for oid, sb in shapes.items():
        if oid != cid and inter(box, sb) > 4: bad.append(('token', cid, oid))
    for c2 in G['cities']:
        for p in c2['ports']:
            if inter(box, p) > 4: bad.append(('port', cid, c2['id']))
for cid, k in choice.items():
    if ambiguity(cid, cand[cid][k][4]): bad.append(('ambiguous', cid))
print('remaining clashes', len(bad)); [print(' ', b) for b in bad]

moved = {cid: k for cid, k in choice.items() if k != before[cid]}
print('moved', len(moved), sorted((cid, cand[cid][k][0]) for cid, k in moved.items()))
if not WRITE: sys.exit()

# write: banner centred on (dx, dy); the text baseline keeps its measured offset to the box centre
out = {}
for cid, k in moved.items():
    c = cities[cid]
    lb = c['label']; base_off = c['ly'] - ((lb[1] + lb[3]) / 2 - c['y'])
    nm, dx, dy, pref, box = cand[cid][k]
    out[cid] = (round(dx), round(dy + base_off))
lines = open(board_p).read().split('\n')
n = 0
for i, ln in enumerate(lines):
    m = re.match(r'\s*\{ "id": "([^"]+)"', ln)
    if not m or m.group(1) not in out or '"x":' not in ln: continue
    dx, dy = out[m.group(1)]
    ln = re.sub(r', "label(Dx|Dy|Anchor)": [^,}]+', '', ln)
    ln = re.sub(r'\s*\}\s*(,?)\s*$', lambda mm: f', "labelDx": {dx}, "labelDy": {dy}, "labelAnchor": "middle" }}{mm.group(1)}', ln)
    lines[i] = ln; n += 1
open(board_p, 'w').write('\n'.join(lines))
json.load(open(board_p))
print('written', n)
