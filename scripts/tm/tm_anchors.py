# Tanto Monta: find the port anchor icons on map.jpg by template matching.
# Scores of 0.8 and above are anchors; just below sit the ocean zone numbers.
# usage: tm_anchors.py map.jpg data/tm-anchors-raw.json
import sys, json
import numpy as np, cv2
img, out = sys.argv[1], sys.argv[2]
g = cv2.cvtColor(cv2.imread(img), cv2.COLOR_BGR2GRAY)
cx, cy, h = 4455, 2099, 22
t = g[cy - h:cy + h, cx - h:cx + h]
res = cv2.matchTemplate(g, t, cv2.TM_CCOEFF_NORMED)
pts = []
r = res.copy()
while True:
    _, mx, _, loc = cv2.minMaxLoc(r)
    if mx < 0.45: break
    x, y = loc
    pts.append((x + h, y + h, round(float(mx), 3)))
    r[max(0, y - 25):y + 25, max(0, x - 25):x + 25] = -1
print(len(pts))
sc = sorted(p[2] for p in pts)
print('scores low end', sc[:25])
json.dump(pts, open(out, 'w'))
