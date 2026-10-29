"""Imperial Elegy: find the land connections between spaces on the map art.

    python -I ie_connections.py VMOD_DIR data/ie-positions.json data/ie-connections-raw.json OVERLAY_PREFIX

For every pair of nearby spaces the cheapest route over ink is traced (other
spaces are walls) and classed by its colour and its gaps (rules 3.2.4):
  clear      solid dark line          difficult  dashed dark line
  severe     solid red line           xmap       dashed red line (to another map)
  tsrr       red dashes on yellow (Trans-Siberian Railroad)
A dashed red line ends at a bracket standing for a space on another map;
those brackets are traced as pseudo-spaces (LINKS) and resolved by
ie_build_board.py. Hand corrections live there too (CONNECTION_FIXES)."""
import json, os, sys
import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as ndi
from skimage.graph import MCP_Geometric

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ie_spaces import SPACES

Image.MAX_IMAGE_PIXELS = None
# brackets on the art standing for spaces on another map: id -> (x, y, the spaces they stand for)
LINKS = {
    '@urals_main': (4595, 861, ['urals']),                                   # main map, east of Moscow
    '@urals_asia': (5211, 763, ['st_petersburg', 'moscow', 'tsaritsyn']),   # Asia map, west of Urals
    '@persia_main': (5651, 2984, ['qajar_persia']),                         # main map, east of Baghdad
    '@persia_asia': (5377, 2451, ['mosul', 'baghdad', 'kuwait', 'baku']),   # Asia map, south of Qajar Persia
    '@sudan_main': (4134, 4515, ['sudan']),                                 # main map, below Egypt
    '@egypt_africa': (1556, 3608, ['egypt']),                               # Africa map, above Sudan
}


def main(vmod, posf, out, ovp):
    im = Image.open(os.path.join(vmod, 'images', 'Map-World f.jpg')).convert('RGB')
    a = np.asarray(im).astype(np.int16)
    H, W = a.shape[:2]
    R, G, B = a[..., 0], a[..., 1], a[..., 2]
    gray = (R + G + B) / 3
    pos = json.load(open(posf))
    nodes = {sid: (p['x'], p['y'], p['w'] / 2, p['h'] / 2) for sid, p in pos.items()}
    for lid, (x, y, _) in LINKS.items():
        nodes[lid] = (x, y, 26, 26)
    names = sorted(nodes)
    P = np.array([[nodes[n][0], nodes[n][1]] for n in names], float)

    # ink: warm dark lines (the coast outlines are a lighter teal), near-black where a
    # line crosses water, red lines, the yellow of the TSRR
    dark = ((gray < 105) & (R - B > 6) & (R >= G - 6)) | (gray < 62)
    red = (R > 125) & (G < 85) & (B < 90) & (R - G > 70)
    yellow = (R > 180) & (G > 125) & (B < 100) & (R - B > 110)
    ink = ndi.binary_opening(dark | red | yellow, structure=np.ones((4, 4)))   # drop lettering and hairlines
    # the cream name labels and the anchors' white discs are drawn over the lines:
    # a line passing under one is not cut there
    mx, mn = np.maximum(np.maximum(R, G), B), np.minimum(np.minimum(R, G), B)
    paper = ndi.binary_closing((gray > 200) & (mx - mn < 45), iterations=4)
    lbl, n = ndi.label(paper)
    sl = ndi.find_objects(lbl)
    small = np.zeros(n + 1, bool)                 # labels and anchor discs, not the frames of the insets
    for k, s_ in enumerate(sl, 1):
        h, w = s_[0].stop - s_[0].start, s_[1].stop - s_[1].start
        small[k] = h <= 90 and w <= 420
    over = ndi.binary_dilation(small[lbl] & paper, iterations=3)
    f = 2
    def halve(m): return m[: H // f * f, : W // f * f].reshape(H // f, f, W // f, f).max(axis=(1, 3))
    inkh, redh, yelh, darkh = halve(ink), halve(red & ink), halve(yellow & ink), halve(dark & ink)
    overh = halve(over)
    Hh, Wh = inkh.shape

    def foot(shape, n, pad, ox, oy):
        x, y, hw, hh = nodes[n]
        h, w = shape
        Y, X = np.ogrid[oy:oy + h, ox:ox + w]
        return (np.abs(X - x / f) <= (hw + pad) / f) & (np.abs(Y - y / f) <= (hh + pad) / f)

    def dist_out(n, px, py):
        x, y, hw, hh = nodes[n]
        dx = np.maximum(np.abs(px - x) - hw, 0); dy = np.maximum(np.abs(py - y) - hh, 0)
        return np.hypot(dx, dy)

    GAP_COST, INK_COST, MAXD = 14.0, 1.0, 1000

    def runs_of(on):
        out, run = [], 0
        for v in on:
            if v: run += 1
            elif run: out.append(run); run = 0
        if run: out.append(run)
        return out

    def trace(i, j):
        a_, b_ = names[i], names[j]
        (x1, y1), (x2, y2) = P[i] / f, P[j] / f
        m = 260 / f
        ox, oy = int(max(0, min(x1, x2) - m)), int(max(0, min(y1, y2) - m))
        ex, ey = int(min(Wh, max(x1, x2) + m)), int(min(Hh, max(y1, y2) + m))
        sub = inkh[oy:ey, ox:ex]
        cost = np.where(sub, INK_COST, GAP_COST).astype(np.float64)
        for k, n in enumerate(names):
            if k in (i, j): continue
            cx, cy = P[k] / f
            if cx + 120 < ox or cx - 120 > ex or cy + 120 < oy or cy - 120 > ey: continue
            cost[foot(sub.shape, n, 6, ox, oy)] = 1e6
        sa, sb = foot(sub.shape, a_, 10, ox, oy), foot(sub.shape, b_, 10, ox, oy)
        cost[sa] = 0.01; cost[sb] = 0.01
        mcp = MCP_Geometric(cost)
        starts = np.argwhere(sa)
        if len(starts) > 400: starts = starts[:: len(starts) // 400 + 1]
        cum, _ = mcp.find_costs(starts.tolist())
        ends = np.argwhere(sb)
        k = ends[np.argmin(cum[sb])]
        path = np.array(mcp.traceback(tuple(k)))
        py, px = path[:, 0] + oy, path[:, 1] + ox
        keep = (dist_out(a_, px * f, py * f) > 16) & (dist_out(b_, px * f, py * f) > 16)
        if keep.sum() < 6:
            keep = (dist_out(a_, px * f, py * f) > 2) & (dist_out(b_, px * f, py * f) > 2)
        blocked = bool((cost[path[:, 0], path[:, 1]] >= 1e6).any())
        keep &= ~(overh[py, px] & ~inkh[py, px])          # under a label or an anchor: not judged
        on = inkh[py[keep], px[keep]] if keep.any() else np.array([], bool)
        rec = dict(path=list(zip((px * f).tolist(), (py * f).tolist())), blocked=blocked, n=int(len(on)))
        if len(on) < 4:
            return dict(rec, kind='touch', frac=1.0)
        gaps, run = [], 0
        for v in on:
            if v:
                if run: gaps.append(run); run = 0
            else: run += 1
        if run: gaps.append(run)
        frac = float(on.mean()); g = max(gaps) if gaps else 0
        ngap = sum(1 for x in gaps if x >= 2)
        sel = keep.copy()
        inks = inkh[py[sel], px[sel]]
        rfrac = float(redh[py[sel], px[sel]][inks].mean()) if inks.any() else 0
        yfrac = float(yelh[py[sel], px[sel]][inks].mean()) if inks.any() else 0
        # dash gaps are short and repeat; a label, flag or dot cuts a line once and longer
        dash = [x for x in gaps if 1 <= x <= 4]
        dashed = len(dash) >= 2 or (len(dash) == 1 and len(on) < 45)
        if blocked or frac < 0.55 or g > 26: kind = 'none'
        elif yfrac > 0.12: kind = 'tsrr'
        elif rfrac > 0.45: kind = 'xmap' if dashed else 'severe'
        else: kind = 'difficult' if dashed else 'clear'
        return dict(rec, kind=kind, frac=round(frac, 3), gap=int(g), ngap=ngap, red=round(rfrac, 2), yellow=round(yfrac, 2),
                    gaps=gaps, runs=runs_of(on))

    pairs = [(i, j, float(np.hypot(*(P[i] - P[j])))) for i in range(len(names)) for j in range(i + 1, len(names))
             if np.hypot(*(P[i] - P[j])) < MAXD]
    print('candidate pairs', len(pairs), flush=True)
    res = []
    for c, (i, j, d) in enumerate(pairs):
        t = trace(i, j)
        t.update(a=names[i], b=names[j], dist=round(d))
        res.append(t)
        if c % 200 == 0: print(c, '/', len(pairs), flush=True)
    found = [r for r in res if r['kind'] not in ('none', 'touch')]
    print({k: sum(r['kind'] == k for r in found) for k in ('clear', 'difficult', 'severe', 'xmap', 'tsrr')})
    json.dump({'connections': [{k: r.get(k) for k in ('a', 'b', 'kind', 'frac', 'gap', 'ngap', 'red', 'yellow', 'dist', 'gaps', 'runs')} for r in found],
               'near_misses': [{k: r.get(k) for k in ('a', 'b', 'kind', 'frac', 'gap', 'ngap', 'dist')}
                               for r in res if r['kind'] == 'none' and r.get('frac', 0) > 0.55 and r['dist'] < 700]},
              open(out, 'w'), indent=1)
    ov = im.copy(); d = ImageDraw.Draw(ov)
    col = {'clear': (0, 200, 255), 'difficult': (255, 40, 200), 'severe': (255, 140, 0), 'xmap': (120, 255, 0), 'tsrr': (255, 255, 0)}
    for r in found:
        d.line([tuple(p) for p in r['path']], fill=col[r['kind']], width=10)
    for n in names:
        x, y, hw, hh = nodes[n]
        d.rectangle([x - hw, y - hh, x + hw, y + hh], outline=(255, 255, 255), width=3)
    ov.save(ovp + '_full.jpg', quality=85)


if __name__ == '__main__':
    main(*sys.argv[1:])
