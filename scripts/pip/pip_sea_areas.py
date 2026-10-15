# PIP: the area of each sea zone, read off the board art, so a sea lights up
# whole under the pointer (as on the TM map). Water is the art's dark blue;
# the zones are cut apart along the board's sea divisions (the dashed lines
# printed on the art), lengthened a little so each cut reaches both coasts.
# Every water region holding a sea's label belongs to that sea.
# usage: pip_sea_areas.py pip-board.webp pip-board.json  (writes seaAreas into the json)
import sys, json, re
import numpy as np, cv2
img_path, board_path = sys.argv[1:3]
txt = open(board_path).read()
d = json.loads(txt)
vx, vy, vw, vh = map(float, d['viewBox'].split())
im = cv2.imread(img_path, cv2.IMREAD_COLOR)            # BGR
H, W = im.shape[:2]
sx, sy = W / vw, H / vh
b, g, r = [im[..., i].astype(int) for i in range(3)]
water = ((b > r + 8) & (b < 170) & (r < 110)).astype(np.uint8)   # the dark vignette at the edges included
water = cv2.morphologyEx(water, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))   # the wave hatching
water = cv2.morphologyEx(water, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
P = lambda s: [((float(x) - vx) * sx, (float(y) - vy) * sy) for x, y in (p.split(',') for p in s.split())]
cut = water.copy()
for dv in d['seaDivisions']:
    pts = P(dv['points'])
    if len(pts) < 2: continue
    def ext(a, c, k=70):
        dx, dy = a[0] - c[0], a[1] - c[1]; n = (dx * dx + dy * dy) ** .5 or 1
        return (a[0] + dx / n * k, a[1] + dy / n * k)
    pts = [ext(pts[0], pts[1])] + pts + [ext(pts[-1], pts[-2])]
    cv2.polylines(cut, [np.array(pts, np.int32)], False, 0, thickness=9)
n, lab = cv2.connectedComponents(cut, connectivity=4)
areas, missing = {}, []
for s in d['seas']:
    if not s.get('label'): continue
    x, y = int((s['label'][0] - vx) * sx), int((s['label'][1] - vy) * sy)
    win = lab[max(0, y - 25):y + 26, max(0, x - 25):x + 26]
    ids, cnt = np.unique(win[win > 0], return_counts=True)
    if not len(ids): missing.append(s['id']); continue
    k = ids[cnt.argmax()]
    mask = (lab == k).astype(np.uint8)
    cs, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    polys = []
    for c in cs:
        if cv2.contourArea(c) < 400: continue
        c = cv2.approxPolyDP(c, 2.5, True)
        polys.append([[round(px / sx + vx), round(py / sy + vy)] for px, py in c[:, 0, :]])
    areas[s['id']] = polys
    print(s['id'], 'pieces', len(polys), 'px', int(mask.sum()))
# the same region claimed by two labels means a division failed to close
seen = {}
for sid, polys in areas.items():
    key = json.dumps(polys[0][:3]) if polys else None
    if key in seen: print('SHARED REGION', sid, seen[key])
    seen[key] = sid
print('missing', missing)
d['seaAreas'] = areas
# write back keeping the file's layout: append the key before the final brace
blob = json.dumps(areas, separators=(',', ':'))
txt2 = re.sub(r',\s*"seaAreas"\s*:\s*\{.*?\}\s*(?=\n\}\s*$)', '', txt, flags=re.S)
txt2 = txt2.rstrip().rstrip('}').rstrip() + ',\n  "seaAreas": ' + blob + '\n}\n'
json.loads(txt2)
open(board_path, 'w').write(txt2)
