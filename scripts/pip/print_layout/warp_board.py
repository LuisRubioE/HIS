"""Carry the board's vector layers through the warp.

    python warp_board.py pre  BOARD.json WARP.json POSITIONS.json
    python warp_board.py post BOARD.json WARP.json -

'pre' (before the bake) sets the cities to their spread places and warps the
roads' bends, the sea names, waters, islands and the CP arrows; 'post' (after
the bake has rewritten the territories) warps the territory names and arms."""
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
import pip_bake_board as pb
stage, board_p, warp_p, pos_p = sys.argv[1:5]
text = open(board_p).read()
b = json.loads(text)
W = pb.Warp(warp_p, tuple(map(float, b['viewBox'].split())))
f = lambda x, y: tuple(round(v) for v in W.fwd(x, y))
def pts(s):
    return ' '.join('%d,%d' % f(*map(float, p.split(','))) for p in s.split())
if stage == 'pre':
    pos = json.load(open(pos_p))
    for c in b['cities']:
        c['x'], c['y'] = pos[c['id']]
    for e in b['edges']:
        if e.get('via'):
            e['via'] = [list(f(*p)) for p in e['via']]
    for s in b['seas']:
        s['label'] = list(f(*s['label']))
    for k in ('waters', 'islands'):
        for w in b[k]:
            w['points'] = pts(w['points'])
    for a in b['cpArrows']:
        a['points'] = [list(f(*p)) for p in a['points']]
else:
    for r in b['regions']:
        r['label'] = list(f(*r['label']))
        r['arms'] = list(f(*r['arms']))
json.dump(b, open(board_p, 'w'), ensure_ascii=False, indent=1)
print(stage, 'done')
