"""Spread the PIP spaces until no two centres are closer than D, keeping each
space as near its starting place as possible and the network's shape (no new
edge crossings).

    python spread.py BOARD.json START.json D OUT.json

START holds the starting place of each city ({id: [x, y]}); OUT gets the
spread places in the same form."""
import json, math, sys
SRC, START, D, OUT = sys.argv[1], sys.argv[2], float(sys.argv[3]), sys.argv[4]
d = json.load(open(SRC))
vx, vy, vw, vh = map(float, d["viewBox"].split())
cs = d["cities"]
ids = [c["id"] for c in cs]
P0 = {c["id"]: (c["x"], c["y"]) for c in cs}
st = json.load(open(START)); P0 = {k: tuple(st[k]) for k in P0}
P = {k: list(v) for k, v in P0.items()}
edges = [(e["from"], e["to"]) for e in d["edges"] if e["from"] in P and e["to"] in P]

def seg_cross(p1, p2, p3, p4):
    def o(a, b, c): return (b[0]-a[0])*(c[1]-a[1]) - (b[1]-a[1])*(c[0]-a[0])
    if len({tuple(p1), tuple(p2), tuple(p3), tuple(p4)}) < 4: return False
    return (o(p1,p2,p3) * o(p1,p2,p4) < 0) and (o(p3,p4,p1) * o(p3,p4,p2) < 0)
def crossings(Q):
    n = 0
    for i in range(len(edges)):
        a, b = edges[i]
        for j in range(i+1, len(edges)):
            c, e = edges[j]
            if len({a, b, c, e}) == 4 and seg_cross(Q[a], Q[b], Q[c], Q[e]): n += 1
    return n

c0 = crossings(P)
for it in range(1500):
    F = {k: [0.0, 0.0] for k in ids}
    worst = 0
    for i in range(len(ids)):
        for j in range(i+1, len(ids)):
            a, b = ids[i], ids[j]
            dx, dy = P[b][0]-P[a][0], P[b][1]-P[a][1]
            dist = math.hypot(dx, dy) or 0.01
            if dist < D:
                worst = max(worst, D - dist)
                push = (D - dist) / 2 * 0.5
                ux, uy = dx/dist, dy/dist
                F[a][0] -= ux*push; F[a][1] -= uy*push
                F[b][0] += ux*push; F[b][1] += uy*push
    for k in ids:      # a weak pull back to the true place
        F[k][0] += (P0[k][0]-P[k][0]) * 0.01
        F[k][1] += (P0[k][1]-P[k][1]) * 0.01
        P[k][0] = min(max(P[k][0] + F[k][0], vx + 60), vx + vw - 60)
        P[k][1] = min(max(P[k][1] + F[k][1], vy + 60), vy + vh - 60)
    if worst < 0.5: break
c1 = crossings(P)
mind = min(math.hypot(P[a][0]-P[b][0], P[a][1]-P[b][1]) for i, a in enumerate(ids) for b in ids[i+1:])
moves = sorted(((math.hypot(P[k][0]-P0[k][0], P[k][1]-P0[k][1]), next(c['name'] for c in cs if c['id']==k)) for k in ids), reverse=True)
print(f"D={D}: iterations {it+1}, min distance {mind:.0f} , edge crossings {c0} -> {c1}")
print("largest moves (units):", [(round(m), n) for m, n in moves[:12]])
print("median move:", round(sorted(m for m, _ in moves)[len(moves)//2]))
json.dump({k: [round(v[0]), round(v[1])] for k, v in P.items()}, open(OUT, "w"))

