"""Work out the warp that turns the geographic board into the print layout.

    python fit_warp.py layout.json board-geo.json OUTDIR

1. squeeze/crop east-west (layout "xmap") and magnify with the lenses
   (layout "lenses", centres given on the geographic board),
2. spread the spaces apart until no two centres are closer than "spacing",
3. fit a smooth displacement from the magnified places to the spread ones
   ("sigma", "smooth"; coastal cities are held closer by "coastal"),
and write OUTDIR/positions.json (the spread places) and OUTDIR/warp.json
(the spec pip_bake_board.py --warp and warp_board.py read).
"""
import json, os, subprocess, sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..'))
import pip_bake_board as pb

cfg = json.load(open(sys.argv[1]))
b = json.load(open(sys.argv[2]))
out = sys.argv[3]
box = tuple(map(float, b['viewBox'].split())); vx, vy, vw, vh = box

json.dump({'sigma': 60, 'pairs': [[0, 0, 0, 0]], 'xmap': cfg['xmap']}, open(os.path.join(out, '_x.json'), 'w'))
w = pb.Warp(os.path.join(out, '_x.json'), box, step=50)
os.remove(os.path.join(out, '_x.json'))
lenses = []
for x, y, rx, ry, a in cfg['lenses']:
    w.lenses = list(lenses)
    cx, cy = w.magnify(np.array(w.squeeze(float(x))), np.array(float(y)))
    lenses.append({'c': [float(cx), float(cy)], 'R': [rx, ry], 'a': a})
w.lenses = lenses

start = {}
for c in b['cities']:
    if c['shape'] == 'region':                 # off-map boxes: moved, not magnified
        start[c['id']] = [float(w.squeeze(float(c['x']))), float(c['y'])]
    else:
        x, y = w.magnify(np.array(w.squeeze(float(c['x']))), np.array(float(c['y'])))
        start[c['id']] = [float(x), float(y)]
for cid, (dx, dy, xmax) in cfg.get('boxes', {}).items():   # keep the boxes inside the frame
    x, y = start[cid]
    start[cid] = [min(x + dx, vx + vw - xmax) if xmax else x + dx, y + dy]
for cid, (xmin,) in cfg.get('boxes_min', {}).items():
    start[cid][0] = max(start[cid][0], vx + xmin)
json.dump(start, open(os.path.join(out, 'start.json'), 'w'))

subprocess.run([sys.executable, os.path.join(HERE, 'spread.py'), sys.argv[2], os.path.join(out, 'start.json'),
                str(cfg['spacing']), os.path.join(out, 'positions.json')], check=True)
pos = json.load(open(os.path.join(out, 'positions.json')))
sm, coastal = cfg['smooth'], cfg['coastal']
pairs = [start[c['id']] + pos[c['id']] + [sm * (coastal if c.get('ports') else 1.0)]
         for c in b['cities'] if c['shape'] != 'region']
json.dump({'sigma': cfg['sigma'], 'xmap': cfg['xmap'], 'lenses': lenses, 'pairs': pairs},
          open(os.path.join(out, 'warp.json'), 'w'))
pb.Warp(os.path.join(out, 'warp.json'), box, step=8)
