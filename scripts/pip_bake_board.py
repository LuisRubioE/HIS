#!/usr/bin/env python3
"""Bake the static map of the PIP board into one image.

The board's interactive layer (roads, cities, markers, labels) stays vector
in the browser; everything that never changes during a game is painted once,
here, into a WebP that pip-board.js lays underneath. The picture imitates a
chart hand painted on vellum:

  * a calfskin ground: uneven tone, hair follicles, foxing, stains, a fold
    and a darkened, handled edge,
  * true coastlines, islands and lakes (Natural Earth 1:10m), inked, with
    the coastal shading and water lines of the old chart makers,
  * relief from real elevation (ETOPO1) laid as a sepia wash with pen
    hatching on the shaded slopes, not as an atlas colour ramp,
  * the seas in an indigo ink that lets the skin show through, darker over
    deep water, with drawn wave marks in the open sea,
  * rivers (Natural Earth 1:10m centrelines) in a thin blue-grey ink,
  * the eight territories of the Empire (five stem duchies, three kingdoms)
    as a watercolour wash with pooled edges and inked frontiers. Their
    borders are drawn below in longitude/latitude as shared polylines, so
    the territories tile the Empire with no gap and no overlap,
  * the dividers between sea zones, clipped to the real water.

With --write-regions the script also writes the territories (projected,
before the hand-drawn wobble) into pip-board.json, where the browser uses
them for the names and hover targets.

It uses the board's own projection, so the paint lines up with the cities:
    x = (lon - 20) * 82        y = (44 - lat) * 110

Inputs (downloaded once, not kept in the repository):
  ETOPO1 subset, netCDF3, lat 28..59, lon -10..46, e.g. from NOAA ERDDAP:
    https://coastwatch.pfeg.noaa.gov/erddap/griddap/etopo180.nc?altitude[(28.0):1:(59.0)][(-10.0):1:(46.0)]
  Natural Earth 10m GeoJSON: ne_10m_land, ne_10m_minor_islands, ne_10m_lakes,
    ne_10m_rivers_lake_centerlines (github.com/nvkelso/natural-earth-vector).

Usage:
  python scripts/pip_bake_board.py --etopo etopo.nc --ne DIR \
      --board frontend/castle/static/data/pip-board.json \
      --out frontend/castle/static/img/pip-board.webp [--write-regions]
Requires numpy, scipy, Pillow.
"""
import argparse
import json
import math
import os

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy import ndimage
from scipy.io import netcdf_file


# ── The Empire c. 1050: frontiers as shared polylines (lon, lat) ────────────
# Junctions where three frontiers meet; points out at sea close the rings
# and are cut back to the real coast by the land mask.
J = {
    'L_coast':   (6.9, 53.75),    # Lotharingia | Saxony, off the Ems
    'LSF':       (7.25, 51.4),    # Lotharingia | Saxony | Franconia
    'LFSw':      (7.35, 49.1),    # Lotharingia | Franconia | Swabia
    'LSwB':      (6.85, 47.82),   # Lotharingia | Swabia | Burgundy (Belfort gap)
    'LB_out':    (5.95, 47.95),   # Lotharingia | Burgundy | France (Saône springs)
    'SwBI':      (8.4, 46.52),    # Swabia | Burgundy | Italy (Furka)
    'SwBaI':     (10.45, 46.78),  # Swabia | Bavaria | Italy (Reschen)
    'SwBaF':     (10.95, 48.85),  # Swabia | Bavaria | Franconia (Lech mouth)
    'FSaBo':     (12.1, 50.27),   # Franconia | Saxony | Bohemia
    'FBaBo':     (12.2, 49.8),    # Franconia | Bavaria | Bohemia
    'SaBo_out':  (14.65, 50.92),  # Saxony | Bohemia | the Slavs
    'BaBo_out':  (16.95, 48.6),   # Bavaria | Bohemia | Hungary (Thaya-Morava)
    'BaI_coast': (13.6, 45.6),    # Bavaria | Italy, in the Gulf of Trieste
    'BI_coast':  (7.25, 43.45),   # Burgundy | Italy, off the Var
    'Scheldt':   (3.45, 51.7),    # Lotharingia | Flanders, off the Scheldt
}
B = {
    # Lotharingia
    'L_Sa':   ['L_coast', (7.15, 53.25), (7.05, 52.6), (6.75, 52.25), (6.7, 51.9), (6.85, 51.6), 'LSF'],
    'L_F':    ['LSF', (7.55, 50.9), (7.6, 50.45), (7.85, 50.0), (7.75, 49.7), (7.45, 49.4), 'LFSw'],
    'L_Sw':   ['LFSw', (7.25, 48.85), (7.15, 48.45), (7.05, 48.1), 'LSwB'],
    'L_B':    ['LSwB', (6.4, 47.92), 'LB_out'],
    'L_out':  ['LB_out', (5.6, 48.1), (5.35, 48.55), (5.05, 49.0), (4.85, 49.45), (4.55, 49.85), (4.1, 50.0),
               (3.4, 49.95), (2.95, 50.2), (3.3, 50.6), (3.65, 51.0), (3.75, 51.3), 'Scheldt'],
    'L_sea':  ['Scheldt', (4.3, 52.6), (5.3, 53.65), 'L_coast'],
    # Saxony: the North Sea coast to the Eider, the Limes Saxoniae, the
    # Elbe and Saale, with the Meissen march
    'Sa_out': ['L_coast', (7.6, 54.1), (8.4, 54.45), (8.85, 54.32), (9.5, 54.38), (10.15, 54.45),
               (10.25, 54.3), (10.35, 53.9), (10.55, 53.4), (11.2, 53.15), (11.9, 52.95), (12.05, 52.6),
               (11.9, 52.3), (11.85, 52.1), (11.95, 51.95), (12.6, 51.85), (13.3, 51.65), (14.0, 51.4),
               (14.55, 51.15), 'SaBo_out'],
    'Sa_F':   ['LSF', (7.9, 51.2), (8.6, 51.45), (9.6, 51.4), (9.95, 51.1), (10.05, 50.7), (10.7, 50.5),
               (11.5, 50.4), 'FSaBo'],
    'Sa_Bo':  ['FSaBo', (12.6, 50.4), (13.2, 50.55), (13.9, 50.75), 'SaBo_out'],
    # Franconia
    'F_Bo':   ['FSaBo', (12.05, 50.08), 'FBaBo'],
    'F_Ba':   ['FBaBo', (11.75, 49.7), (11.4, 49.35), (11.15, 49.05), 'SwBaF'],
    'Sw_F':   ['LFSw', (7.95, 49.02), (8.3, 48.98), (8.9, 49.1), (9.6, 49.15), (10.2, 49.1), (10.55, 48.95), 'SwBaF'],
    # Swabia
    'Sw_Ba':  ['SwBaI', (10.2, 47.15), (10.7, 47.55), (10.9, 47.85), (11.05, 48.35), (10.95, 48.72), 'SwBaF'],
    'Sw_I':   ['SwBI', (8.9, 46.45), (9.35, 46.5), (9.9, 46.38), 'SwBaI'],
    'Sw_B':   ['LSwB', (7.2, 47.5), (7.6, 47.55), (8.2, 47.6), (8.3, 47.1), (8.1, 46.75), 'SwBI'],
    # Bavaria: the Nordgau, the Austrian march to the Leitha, Tyrol and
    # Carinthia with Carniola and Istria
    'Ba_Bo':  ['FBaBo', (12.5, 49.55), (12.9, 49.3), (13.5, 48.95), (13.85, 48.75), (14.7, 48.6),
               (15.1, 48.95), (15.9, 48.85), 'BaBo_out'],
    'Ba_out': ['BaBo_out', (16.95, 48.15), (16.55, 47.95), (16.1, 47.35), (16.1, 46.65), (15.6, 46.05),
               (15.3, 45.5), (14.5, 45.3), (14.3, 45.05), (13.9, 44.7), (13.35, 44.9), (13.3, 45.4), 'BaI_coast'],
    'Ba_I':   ['SwBaI', (10.55, 46.5), (11.0, 46.35), (11.25, 46.22), (11.7, 46.1), (12.3, 46.45), (13.0, 46.58),
               (13.7, 46.5), (13.85, 46.05), (13.75, 45.75), 'BaI_coast'],
    # Bohemia and Moravia
    'Bo_out': ['BaBo_out', (17.55, 48.85), (18.2, 49.2), (18.5, 49.55), (18.15, 49.95), (17.6, 50.2),
               (16.9, 50.4), (16.3, 50.65), (15.4, 50.85), 'SaBo_out'],
    # Burgundy (Arles): the Saône and the Rhône, the Alps
    'B_I':    ['SwBI', (8.0, 46.2), (7.85, 45.95), (7.17, 45.87), (6.85, 45.65), (7.0, 45.2), (7.0, 44.65),
               (7.4, 44.15), (7.25, 43.75), 'BI_coast'],
    'B_out':  ['LB_out', (5.6, 47.5), (5.2, 47.05), (4.85, 46.75), (4.75, 46.3), (4.62, 45.8), (4.6, 45.5),
               (4.55, 45.0), (4.5, 44.4), (4.45, 43.9), (4.38, 43.6), (4.35, 43.15), (5.5, 42.85), (6.5, 42.9),
               'BI_coast'],
    # Italy, to the Papal lands of Tuscia, Umbria and the Romagna
    'I_out':  ['BI_coast', (7.6, 43.4), (8.8, 43.9), (9.6, 43.3), (10.0, 42.6), (11.0, 42.2), (11.25, 42.4),
               (11.65, 42.65), (12.0, 43.0), (12.05, 43.4), (11.8, 43.75), (11.55, 44.1), (11.15, 44.35),
               (11.12, 44.62), (11.25, 44.95), (11.9, 44.98), (12.6, 44.98), (12.8, 45.05), (13.0, 45.45),
               (13.35, 45.55), 'BaI_coast'],
}
# Each territory: its frontiers in ring order; '-' reverses one.
T = [
    ('lotharingia', 'Lotharingia', ['L_sea', 'L_Sa', 'L_F', 'L_Sw', 'L_B', 'L_out']),
    ('saxony',      'Saxony',      ['Sa_out', '-Sa_Bo', '-Sa_F', '-L_Sa']),
    ('franconia',   'Franconia',   ['Sa_F', 'F_Bo', 'F_Ba', '-Sw_F', '-L_F']),
    ('swabia',      'Swabia',      ['Sw_F', '-Sw_Ba', '-Sw_I', '-Sw_B', '-L_Sw']),
    ('bavaria',     'Bavaria',     ['Ba_Bo', 'Ba_out', '-Ba_I', 'Sw_Ba', '-F_Ba']),
    ('bohemia',     'Bohemia',     ['Sa_Bo', '-Bo_out', '-Ba_Bo', '-F_Bo']),
    ('burgundy',    'Burgundy',    ['Sw_B', 'B_I', '-B_out', '-L_B']),
    ('italy',       'Italy',       ['Sw_I', 'Ba_I', '-I_out', '-B_I']),
]
# Wash colours, from the tinctures traditionally borne for each land
COLOR = {
    'lotharingia': (108, 62, 150),   # purpure: the double cross of Lorraine
    'saxony':      (38, 126, 92),   # vert: the crancelin of Saxony
    'franconia':   (214, 94, 34),    # gules: the Franconian rake
    'swabia':      (216, 162, 28),   # or: the lions of Swabia
    'bavaria':     (38, 84, 178),    # azure: the lozenges of Bavaria
    'bohemia':     (176, 40, 86),   # gules: the lion of Bohemia
    'burgundy':    (26, 138, 150),   # azure: the billets of Burgundy
    'italy':       (124, 150, 36),   # vert: the Iron Crown of Lombardy
}
# Where each name and its arms sit, in board units, clear of the cities and
# their names (found by a clearance search over the board): name x, y,
# angle; arms x, y
LABEL = {
    'lotharingia': ((-1161, -964), -15, (-1191, -630)),
    'saxony': ((-991, -1022), 0, (-991, -944)),
    'franconia': ((-909, -758), 0, (-861, -698)),
    'swabia': ((-821, -376), -30, (-859, -306)),
    'bavaria': ((-441, -424), 0, (-441, -346)),
    'bohemia': ((-453, -584), 0, (-299, -686)),
    'burgundy': ((-1117, -62), 30, (-1133, -154)),
    'italy': ((-825, -248), 0, (-797, -170)),
}
# ── Frontiers between the sea zones (lon, lat) ─────────────────────────────
# Drawn on the real coast: each end is cut, or carried on, to the first
# shore it meets coming from the water. Checked against the board's ports:
# every port touches the seas it is given, and no zone runs into another.
SEA_DIVIDERS = [
    (('english_channel', 'northern_sea'), [(1.25, 51.2), (1.5, 51.02), (1.75, 50.82)]),
    (('english_channel', 'atlantic'), [(-4.6, 48.42), (-5.0, 49.2), (-5.4, 50.1)]),
    (('gulf_of_lyon', 'tyrrhenian_sea'), [(8.93, 44.5), (9.2, 43.7), (9.38, 43.0), (9.2, 41.32), (8.85, 39.9), (8.75, 39.1), (9.2, 38.3), (9.85, 37.15)]),
    (('tyrrhenian_sea', 'cretan_sea'), [(12.6, 37.85), (11.8, 37.45), (10.95, 36.95)]),
    (('tyrrhenian_sea', 'ionian_sea'), [(15.46, 38.22), (15.6, 38.16), (15.74, 38.12)]),
    (('ionian_sea', 'cretan_sea'), [(15.1, 36.85), (14.45, 35.9), (18.5, 36.4), (21.4, 36.5), (22.45, 36.5)]),
    (('adriatic_sea', 'ionian_sea'), [(18.3, 40.25), (19.55, 39.86), (19.92, 39.62), (20.4, 39.5)]),
    (('cretan_sea', 'aegean_sea'), [(23.05, 36.6), (23.25, 36.1), (23.62, 35.5)]),
    (('aegean_sea', 'eastern_sea'), [(28.3, 37.0), (28.22, 36.44), (27.2, 35.75), (26.9, 35.4), (26.2, 35.2)]),
    (('cretan_sea', 'eastern_sea'), [(26.3, 35.25), (26.2, 33.6), (26.0, 31.2)]),
    (('aegean_sea', 'hospitable_sea'), [(28.95, 41.12), (29.2, 41.12)]),
]
VENICE = (12.34, 45.44, 0.18, 0.14)      # the Dogado: lon, lat, radii, left out


def ring(parts):
    out = []
    for p in parts:
        rev = p.startswith('-')
        seq = [J[q] if isinstance(q, str) else q for q in B[p.lstrip('-')]]
        if rev:
            seq = seq[::-1]
        out.extend(seq if not out else seq[1:])
    return out[:-1] if out[0] == out[-1] else out


WARP = None      # set by --warp: a smooth displacement of the board plane


class Warp:
    """A smooth displacement of the board plane that carries every city from
    its projected place to the place it has on the board: an exact Gaussian
    RBF interpolation of the cities' displacements, so the coast, rivers and
    frontiers follow the spaces that were pulled apart for legibility.

    The file is JSON: {"sigma": 70, "pairs": [[x0, y0, x1, y1], ...]} in
    board units (projected place -> board place). An optional "lens"
    {"c": [x, y], "R": [rx, ry], "a": 0.35} (or a list of them, "lenses",
    applied in turn) first magnifies the plane round c (by 1 + a at the
    centre, fading out over about R) and the pairs then start from the
    magnified places. An optional "xmap" {"knots": [[x, slope], ...]}
    comes before both: it squeezes or stretches the plane east-west, with the
    slope interpolated between the knots. With "offset" the far west moves by
    that much and nothing is rescaled (a crop of the west, the room given to
    the east); without it the whole is rescaled to keep the board's width.
    "smooth" (default 1e-6; or a fifth number per pair) relaxes the fit: the art then follows the cities
    only on average, which keeps it from kinking where neighbours moved apart
    in different directions; "residual" in the log says how far a city then
    sits from its own place on the art."""

    def __init__(self, path, box, step=4.0):
        spec = json.load(open(path))
        self.lenses = spec.get('lenses') or ([spec['lens']] if spec.get('lens') else [])
        self.xmap = None
        if spec.get('xmap'):
            vx, vy, vw, vh = box
            xs = np.linspace(vx - 400, vx + vw + 400, 8001)
            kx, ks = np.array(spec['xmap']['knots'], np.float64).T
            G = np.concatenate([[0], np.cumsum((np.interp(xs[1:], kx, ks) + np.interp(xs[:-1], kx, ks)) / 2 * np.diff(xs))])
            if 'offset' in spec['xmap']:
                g0 = np.interp(xs[0], xs, G)
                self.xmap = (xs, xs[0] + spec['xmap']['offset'] + (G - g0))
            else:
                g0, g1 = np.interp([vx, vx + vw], xs, G)
                self.xmap = (xs, vx + (G - g0) * vw / (g1 - g0))
        P = np.array(spec['pairs'], np.float64)
        lam = P[:, 4] if P.shape[1] > 4 else np.full(len(P), float(spec.get('smooth', 1e-6)))
        P = P[:, :4]
        self.c, d = P[:, :2], P[:, 2:] - P[:, :2]
        self.s2 = 2.0 * float(spec.get('sigma', 70)) ** 2
        K = self._k(self.c[:, 0], self.c[:, 1])
        self.w = np.linalg.solve(K + np.diag(lam), d)
        res = np.hypot(*(K @ self.w - d).T)
        # the forward field on a fine grid, for fast per-point lookups
        vx, vy, vw, vh = box
        self.x0, self.y0, self.st = vx - 200, vy - 200, step
        gx = np.arange(self.x0, vx + vw + 200, step)
        gy = np.arange(self.y0, vy + vh + 200, step)
        X, Y = np.meshgrid(gx, gy)
        LX, LY = self.magnify(self.squeeze(X), Y)
        D = self.disp(LX, LY)
        self.gx, self.gy = LX + D[..., 0] - X, LY + D[..., 1] - Y
        jx = np.gradient(X + self.gx, step, axis=1), np.gradient(X + self.gx, step, axis=0)
        jy = np.gradient(Y + self.gy, step, axis=1), np.gradient(Y + self.gy, step, axis=0)
        det = jx[0] * jy[1] - jx[1] * jy[0]
        print(f'warp: {len(self.c)} cities, max shift {np.hypot(*d.T).max():.0f}, '
              f'jacobian {det.min():.2f}..{det.max():.2f}, residual max {res.max():.0f} mean {res.mean():.0f}' + ('  FOLDS!' if det.min() <= 0 else ''))

    @staticmethod
    def _lens_k(L, x, y):
        (cx, cy), (rx, ry), a = L['c'], L['R'], L['a']
        return 1 + a * np.exp(-(((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2))

    def squeeze(self, x):
        return np.interp(x, *self.xmap) if self.xmap else x

    def unsqueeze(self, x):
        return np.interp(x, self.xmap[1], self.xmap[0]) if self.xmap else x

    def magnify(self, x, y):
        for L in self.lenses:
            cx, cy = L['c']
            k = self._lens_k(L, x, y)
            x, y = cx + (x - cx) * k, cy + (y - cy) * k
        return x, y

    def _k(self, x, y):
        return np.exp(-((x[..., None] - self.c[:, 0]) ** 2 + (y[..., None] - self.c[:, 1]) ** 2) / self.s2)

    def disp(self, x, y, chunk=20000):
        """Exact displacement at arrays of points."""
        x, y = np.asarray(x, np.float64), np.asarray(y, np.float64)
        fx, fy = x.ravel(), y.ravel()
        out = np.empty((fx.size, 2))
        for i in range(0, fx.size, chunk):
            out[i:i + chunk] = self._k(fx[i:i + chunk], fy[i:i + chunk]) @ self.w
        return out.reshape(x.shape + (2,))

    def fwd(self, x, y):
        """One point, by bilinear lookup in the precomputed field."""
        u, v = (x - self.x0) / self.st, (y - self.y0) / self.st
        i, j = int(u), int(v)
        if not (0 <= j < self.gx.shape[0] - 1 and 0 <= i < self.gx.shape[1] - 1):
            return x, y
        a, b = u - i, v - j
        def bl(g):
            return (g[j, i] * (1 - a) + g[j, i + 1] * a) * (1 - b) + (g[j + 1, i] * (1 - a) + g[j + 1, i + 1] * a) * b
        return x + bl(self.gx), y + bl(self.gy)

    def inv(self, qx, qy, it=30):
        """Where a board point came from (fixed point of p = q - D(p))."""
        px, py = qx.copy(), qy.copy()
        for _ in range(it):
            D = self.disp(px, py)
            px, py = qx - D[..., 0], qy - D[..., 1]
        for L in reversed(self.lenses):
            cx, cy = L['c']
            ux, uy = px, py
            for _ in range(it):
                k = self._lens_k(L, px, py)
                px, py = cx + (ux - cx) / k, cy + (uy - cy) / k
        return self.unsqueeze(px), py


def bxy(lon, lat):
    """The board's projection (then the warp, if one is given)."""
    x, y = (lon - 20) * 82, (44 - lat) * 110
    return WARP.fwd(x, y) if WARP else (x, y)


def _replace_block(path, key, items):
    """Replace one top-level array of the board JSON, one item per line: the
    rest of the file is laid out by hand and is left as it is."""
    text = open(path).read()
    i = text.index(f'"{key}"')
    j = text.index('[', i)
    depth, k = 0, j
    while True:
        depth += {'[': 1, ']': -1}.get(text[k], 0)
        if depth == 0:
            break
        k += 1
    body = ',\n'.join('    ' + json.dumps(r, ensure_ascii=False) for r in items)
    with open(path, 'w') as fh:
        fh.write(text[:j] + '[\n' + body + '\n  ]' + text[k + 1:])


def snap_divider(pts, is_land, step=1.0, over=60):
    """Cut or carry each end of a polyline to the first coast it meets coming
    from the water, going no further than `over` past the given end."""
    def walk(a, e):
        dx, dy = e[0] - a[0], e[1] - a[1]
        L = math.hypot(dx, dy) or 1
        ux, uy = dx / L, dy / L
        seen, t = False, 0.0
        while t < L + over:
            x, y = a[0] + ux * t, a[1] + uy * t
            if not is_land(x, y):
                seen = True
            elif seen:
                return (x + ux * 3, y + uy * 3)
            t += step
        return e
    pts = list(pts)
    pts[0] = walk(pts[1], pts[0])
    pts[-1] = walk(pts[-2], pts[-1])
    return pts


def write_regions(path, rings):
    """Write the territories into the board JSON, touching nothing else."""
    regions = []
    for tid, name, rg in rings:
        pts = ' '.join(f'{x:.0f},{y:.0f}' for x, y in (bxy(lo, la) for lo, la in rg))
        (lx, ly), ang, arms = LABEL[tid]
        reg = {'id': tid, 'name': name, 'color': '#%02x%02x%02x' % COLOR[tid], 'label': [lx, ly]}
        if ang:
            reg['labelAngle'] = ang
        reg.update({'arms': list(arms), 'points': pts})
        regions.append(reg)
    _replace_block(path, 'regions', regions)
    print('regions written to', path)


def lerp_stops(v, stops):
    xs = np.array([s[0] for s in stops], dtype=np.float32)
    out = np.zeros(v.shape + (3,), dtype=np.float32)
    for c in range(3):
        out[..., c] = np.interp(v, xs, np.array([s[1][c] for s in stops], dtype=np.float32))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--etopo', required=True)
    ap.add_argument('--ne', required=True, help='folder with the Natural Earth GeoJSON files')
    ap.add_argument('--board', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--scale', type=float, default=1.0, help='pixels per board unit')
    ap.add_argument('--write-regions', action='store_true', help='write the territories into the board JSON')
    ap.add_argument('--regions-only', action='store_true', help='only write the territories, bake nothing')
    ap.add_argument('--warp', help='JSON of city displacements (see Warp) to bend the map with')
    a = ap.parse_args()
    global WARP
    if a.warp:
        WARP = Warp(a.warp, tuple(map(float, json.load(open(a.board))['viewBox'].split())))
    if a.regions_only:
        write_regions(a.board, [(tid, name, ring(parts)) for tid, name, parts in T])
        return

    board = json.load(open(a.board))
    vx, vy, vw, vh = map(float, board['viewBox'].split())
    S = a.scale
    W, H = int(round(vw * S)), int(round(vh * S))
    SS = 2                                     # supersampling for crisp lines
    print(f'canvas {W}x{H}')

    def to_px(lon, lat, k=1):
        x, y = bxy(lon, lat)
        return ((x - vx) * S * k, (y - vy) * S * k)

    def noise(cell, seed):
        """Smooth value noise in 0..1 with features about `cell` pixels wide."""
        cell = max(2, int(cell * S))
        gw, gh = W // cell + 3, H // cell + 3
        g = np.random.default_rng(seed).random((gh, gw)).astype(np.float32)
        return np.array(Image.fromarray(g, 'F').resize((gw * cell, gh * cell), Image.BICUBIC))[:H, :W]

    def fbm(seed, cells):
        tot, acc = 0.0, np.zeros((H, W), np.float32)
        for i, c in enumerate(cells):
            amp = 0.55 ** i
            acc += noise(c, seed + i) * amp
            tot += amp
        return acc / tot

    def ss_down(img):
        return np.array(img.resize((W, H), Image.LANCZOS)).astype(np.float32) / 255

    # ── elevation, resampled onto the board ─────────────────────────────────
    f = netcdf_file(a.etopo, 'r', mmap=False)
    z = f.variables['altitude'].data.astype(np.float32)
    lat0 = float(f.variables['latitude'].data[0]); lon0 = float(f.variables['longitude'].data[0])
    jj, ii = np.mgrid[0:H, 0:W].astype(np.float32)
    bx, by = vx + (ii + 0.5) / S, vy + (jj + 0.5) / S
    if WARP:
        # unwarp on a coarse grid, then interpolate up to every pixel
        k = 8
        cy_, cx_ = np.mgrid[0:H + k:k, 0:W + k:k].astype(np.float64)
        ux, uy = WARP.inv(vx + (cx_ + 0.5) / S, vy + (cy_ + 0.5) / S)
        bx = ndimage.map_coordinates(ux, [jj / k, ii / k], order=1, mode='nearest').astype(np.float32)
        by = ndimage.map_coordinates(uy, [jj / k, ii / k], order=1, mode='nearest').astype(np.float32)
    lon = bx / 82 + 20
    lat = 44 - by / 110
    del bx, by
    elev = ndimage.map_coordinates(z, [(lat - lat0) * 60, (lon - lon0) * 60], order=3, mode='nearest')
    elev = ndimage.gaussian_filter(elev, 0.8)
    del z

    # ── land, lakes as supersampled masks ───────────────────────────────────
    def poly_mask(features, filt=None):
        img = Image.new('L', (W * SS, H * SS), 0)
        d = ImageDraw.Draw(img)
        for ft in features:
            if filt and not filt(ft):
                continue
            g = ft['geometry']
            polys = g['coordinates'] if g['type'] == 'MultiPolygon' else [g['coordinates']]
            for poly in polys:
                for ri, rg in enumerate(poly):
                    pts = [to_px(x, y, SS) for x, y in rg]
                    if len(pts) > 2:
                        d.polygon(pts, fill=0 if ri else 255)
        return img

    def load(name):
        return json.load(open(os.path.join(a.ne, name + '.geojson')))['features']

    land_img = poly_mask(load('ne_10m_land'))
    isl = poly_mask(load('ne_10m_minor_islands'))
    land_img = Image.fromarray(np.maximum(np.array(land_img), np.array(isl)))
    lakes_img = poly_mask(load('ne_10m_lakes'), filt=lambda ft: (ft['properties'].get('scalerank') or 0) <= 8)
    land_ss = (np.array(land_img) > 0) & ~(np.array(lakes_img) > 0)
    land = ss_down(Image.fromarray((land_ss * 255).astype(np.uint8)))
    lake = ss_down(lakes_img)
    del land_img, isl, lakes_img
    water = land < 0.5

    # ── the vellum ──────────────────────────────────────────────────────────
    print('vellum')
    tone = fbm(11, [900, 420, 170, 60])
    skin = lerp_stops(tone, [(0.25, (214, 190, 146)), (0.5, (232, 214, 176)), (0.72, (240, 226, 194))])
    # hair follicles and fibre: fine speckle, a little stretched
    fib = noise(2.2, 21) - 0.5
    fib = ndimage.gaussian_filter1d(fib, 1.2, axis=1)
    skin *= (1 + fib * 0.07)[..., None]
    rng = np.random.default_rng(31)
    # foxing: small rust spots
    spots = np.zeros((H, W), np.float32)
    for _ in range(int(260 * W * H / 13.4e6)):
        x, y, r = rng.uniform(0, W), rng.uniform(0, H), rng.uniform(1.5, 6) * S
        x0, x1, y0, y1 = int(max(0, x - 3 * r)), int(min(W, x + 3 * r)), int(max(0, y - 3 * r)), int(min(H, y + 3 * r))
        if x1 <= x0 or y1 <= y0:
            continue
        yy, xx = np.mgrid[y0:y1, x0:x1]
        spots[y0:y1, x0:x1] = np.maximum(spots[y0:y1, x0:x1], np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / (r * r)) * rng.uniform(0.25, 0.7))
    # tide-mark stains, a few broad rings
    for _ in range(5):
        x, y, R = rng.uniform(0.1, 0.9) * W, rng.uniform(0.1, 0.9) * H, rng.uniform(90, 260) * S
        x0, x1, y0, y1 = int(max(0, x - R * 1.3)), int(min(W, x + R * 1.3)), int(max(0, y - R * 1.3)), int(min(H, y + R * 1.3))
        yy, xx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
        rr = np.hypot(xx - x, (yy - y) * rng.uniform(0.8, 1.2))
        wob = 1 + 0.08 * np.sin(np.arctan2(yy - y, xx - x) * rng.integers(3, 7) + rng.uniform(0, 6))
        rr = rr / wob
        st = np.exp(-((rr - R) / (5 * S)) ** 2) * 0.45 + (rr < R) * 0.07
        spots[y0:y1, x0:x1] = np.maximum(spots[y0:y1, x0:x1], st * rng.uniform(0.5, 1))
    skin = skin * (1 - spots[..., None] * 0.28) + np.array([150, 104, 56], np.float32) * spots[..., None] * 0.28
    del spots, fib

    # ── relief: sepia wash and pen hatching ─────────────────────────────────
    print('relief')
    zl = np.where(land > 0.5, np.maximum(elev, 0), 0)
    zs = ndimage.gaussian_filter(zl, 1.6)
    px_m = 1000.0 / S
    dzdy, dzdx = np.gradient(zs * 8.0 / px_m)
    slope = np.arctan(np.hypot(dzdx, dzdy))
    aspect = np.arctan2(-dzdx, dzdy)
    az, alt = math.radians(315), math.radians(40)
    shade = np.clip(np.sin(alt) * np.cos(slope) + np.cos(alt) * np.sin(slope) * np.cos(az - aspect), 0, 1)
    flat = math.sin(alt)
    dark = np.clip((flat - shade) / flat, 0, 1)
    light = np.clip((shade - flat) / (1 - flat), 0, 1)
    del dzdx, dzdy, slope, aspect, shade
    height = np.clip(zs / 2400, 0, 1)

    land_rgb = skin.copy()
    # the south dries to a warmer, darker sand
    arid = np.clip((35.0 - lat) / 5.0, 0, 1) * (0.5 + 0.5 * fbm(41, [300, 90]))
    land_rgb *= (1 - arid[..., None] * np.array([0.03, 0.08, 0.17], np.float32))
    # high ground takes an umber wash
    land_rgb *= (1 - (height ** 0.8)[..., None] * np.array([0.10, 0.15, 0.22], np.float32))
    # the sepia shading
    sep = np.array([112, 78, 46], np.float32)
    k = (dark ** 0.85 * 0.62)[..., None]
    land_rgb = land_rgb * (1 - k) + (land_rgb * sep / 255) * k
    land_rgb = land_rgb + (np.array([252, 246, 230], np.float32) - land_rgb) * (light * 0.35)[..., None]
    # pen hatching on the shaded slopes, at 45 degrees
    jj, ii = np.mgrid[0:H, 0:W].astype(np.float32)
    u = (ii + jj) / (4.6 * S)
    tri = np.abs((u % 1.0) - 0.5) * 2                    # 0 on a line, 1 between
    hat = np.clip((dark * 1.25 - 0.3) * (zs > 180), 0, 1)
    pen = np.clip((hat - tri) / 0.25 + 0.5, 0, 1) * hat
    pen = ndimage.gaussian_filter(pen, 0.45)
    land_rgb = land_rgb * (1 - pen[..., None] * 0.55) + np.array([88, 60, 36], np.float32) * pen[..., None] * 0.55
    del u, tri, hat, pen, jj, ii, dark, light

    # ── the eight territories of the Empire ─────────────────────────────────
    print('territories')
    rings = [(tid, name, ring(parts)) for tid, name, parts in T]
    lab0 = Image.new('L', (W, H), 0)
    dl = ImageDraw.Draw(lab0)
    for i, (tid, name, rg) in enumerate(rings):
        dl.polygon([to_px(lo, la) for lo, la in rg], fill=i + 1)
    vlon, vlat, vrx, vry = VENICE
    cx, cy = to_px(vlon, vlat)
    dl.ellipse([cx - vrx * 82 * S, cy - vry * 110 * S, cx + vrx * 82 * S, cy + vry * 110 * S], fill=0)
    lab0 = np.array(lab0)
    # a hand-drawn frontier wanders a little
    jj, ii = np.mgrid[0:H, 0:W].astype(np.float32)
    wx = (fbm(51, [110, 34, 11]) - 0.5) * 15 * S
    wy = (fbm(61, [110, 34, 11]) - 0.5) * 15 * S
    lab = ndimage.map_coordinates(lab0, [jj + wy, ii + wx], order=0, mode='nearest').astype(np.uint8)
    del jj, ii, wx, wy, lab0
    lab_all = lab
    lab = np.where(land > 0.5, lab, 0).astype(np.uint8)

    # check every imperial city lands in its own territory
    expect = {
        'lotharingia': ['cologne', 'aachen', 'trier', 'metz', 'utrecht', 'antuerp', 'liege', 'cambrai'],
        'saxony': ['merseburg', 'magdeburg', 'halberstadt', 'hildesheim', 'hamburg'],
        'franconia': ['nuremberg', 'bamberg', 'speyer', 'mainz'],
        'swabia': ['augsburg', 'strasbourg', 'lausanne'],
        'bavaria': ['vienna', 'passau', 'straubing', 'regensburg', 'salzburg', 'freising', 'brixen'],
        'bohemia': ['olomouc', 'brunn', 'prague', 'cheb'],
        'burgundy': ['basel', 'besancon', 'lyon', 'vienne', 'arles', 'marseille'],
        'italy': ['aquileia', 'milan', 'genoa', 'canossa', 'pisa', 'florence'],
        '': ['venice', 'bologna', 'ravenna', 'perugia', 'rome'],
    }
    cities = {c['id']: c for c in board['cities']}
    ids = [''] + [t[0] for t in T]
    bad = []
    for tid, lst in expect.items():
        for cid in lst:
            c = cities[cid]
            got = ids[lab_all[int((c['y'] - vy) * S), int((c['x'] - vx) * S)]]
            if got != tid:
                bad.append(f'{cid}: {got or "none"} (want {tid or "none"})')
    print('territory check:', 'all cities in place' if not bad else bad)

    # watercolour: a light wash that pools darker along its edge
    edge = np.zeros((H, W), bool)
    edge[:, 1:] |= lab[:, 1:] != lab[:, :-1]
    edge[1:, :] |= lab[1:, :] != lab[:-1, :]
    edge[:, :-1] |= lab[:, :-1] != lab[:, 1:]
    edge[:-1, :] |= lab[:-1, :] != lab[1:, :]
    d_edge = ndimage.distance_transform_edt(~edge) / S
    gran = fbm(71, [40, 9, 3])
    inside = lab > 0
    alpha = (0.4 + 0.3 * np.exp(-d_edge / 7.0) + 0.18 * np.exp(-d_edge / 2.0)) * (0.84 + 0.32 * gran)
    alpha = np.clip(alpha, 0, 0.9) * inside * land
    tint = np.zeros((H, W, 3), np.float32)
    for i, (tid, _, _) in enumerate(rings):
        tint[lab == i + 1] = COLOR[tid]
    tint = np.stack([ndimage.gaussian_filter(tint[..., c], 0.7 * S) for c in range(3)], -1)
    alpha = ndimage.gaussian_filter(alpha, 0.6 * S)
    wash = land_rgb * tint / 255 * 0.62 + tint * 0.38    # mostly glaze, so the relief shows
    land_rgb = land_rgb * (1 - alpha[..., None]) + wash * alpha[..., None]
    del tint, wash, alpha, gran

    # frontiers in ink: fine between the territories, heavier round the Empire
    inner = np.zeros((H, W), bool)
    outer = np.zeros((H, W), bool)
    for sl_a, sl_b in (((slice(None), slice(1, None)), (slice(None), slice(None, -1))),
                       ((slice(1, None), slice(None)), (slice(None, -1), slice(None)))):
        la, lb = lab[sl_a], lab[sl_b]
        both_land = (land[sl_a] > 0.5) & (land[sl_b] > 0.5)
        diff = (la != lb) & both_land
        inner[sl_a] |= diff & (la > 0) & (lb > 0)
        outer[sl_a] |= diff & ((la == 0) | (lb == 0))
    inner_l = ndimage.gaussian_filter(ndimage.binary_dilation(inner, iterations=max(1, int(0.8 * S))).astype(np.float32), 0.7)
    outer_l = ndimage.gaussian_filter(ndimage.binary_dilation(outer, iterations=max(1, int(1.5 * S))).astype(np.float32), 0.8)
    ink = np.array([58, 36, 24], np.float32)
    land_rgb = land_rgb * (1 - inner_l[..., None] * 0.8) + ink * inner_l[..., None] * 0.8
    # the Empire's frontier: a dotted red-brown band just outside, then the ink
    d_out = ndimage.distance_transform_edt(~outer) / S
    outside = (lab == 0) & (land > 0.5)
    jj, ii = np.mgrid[0:H, 0:W].astype(np.float32)
    band = np.exp(-((d_out - 5.5) / 2.6) ** 2) * outside
    land_rgb = land_rgb * (1 - band[..., None] * 0.32) + np.array([168, 66, 44], np.float32) * band[..., None] * 0.32
    land_rgb = land_rgb * (1 - outer_l[..., None] * 0.88) + ink * outer_l[..., None] * 0.88
    del inner, outer, inner_l, outer_l, d_out, band, edge, d_edge, jj, ii

    # ── coastal shading on the land, inside the shore ───────────────────────
    d_land = ndimage.distance_transform_edt(land > 0.5) / S
    cs = np.exp(-d_land / 3.2) * (land > 0.5)
    land_rgb = land_rgb * (1 - cs[..., None] * 0.35) + np.array([120, 84, 50], np.float32) * cs[..., None] * 0.35

    # ── the sea ─────────────────────────────────────────────────────────────
    print('sea')
    depth = np.clip(-elev, 0, None)
    deep = np.clip(ndimage.gaussian_filter(depth, 3) / 2600, 0, 1) ** 0.7
    mott = fbm(81, [520, 200, 70, 18])
    ink_sea = lerp_stops(mott, [(0.25, (24, 40, 58)), (0.5, (34, 56, 76)), (0.75, (46, 72, 90))])
    ink_sea *= (1 - deep * 0.32)[..., None]
    # the vellum shows through the ink
    sk = skin.mean(axis=2) / skin.mean()
    sea_rgb = ink_sea * (0.75 + 0.3 * sk)[..., None]
    # tiny islets would ring the water with bull's-eyes: the lines follow
    # only the larger shores
    lbl, n = ndimage.label(land > 0.5)
    sizes = ndimage.sum(np.ones_like(lbl), lbl, index=np.arange(1, n + 1))
    big = np.isin(lbl, np.nonzero(sizes >= 900 * S * S)[0] + 1)
    del lbl
    d_sea = ndimage.distance_transform_edt(~big) / S
    # shallows: a lighter, greener band along the shore
    shallow = np.exp(-d_sea / 16) * 0.55 + np.exp(-d_sea / 5) * 0.25
    sea_rgb = sea_rgb + (np.array([88, 122, 124], np.float32) - sea_rgb) * shallow[..., None]
    # the land throws a shadow to the south-east over the water
    sh = np.array(Image.fromarray((land > 0.5).astype(np.uint8) * 255).transform(
        (W, H), Image.AFFINE, (1, 0, -6 * S, 0, 1, -7 * S))).astype(np.float32) / 255
    sh = ndimage.gaussian_filter(sh, 4 * S) * water
    sea_rgb *= (1 - sh * 0.5)[..., None]
    # water lines scratched parallel to the coast
    wl = np.zeros_like(d_sea)
    for d0, op in ((4.5, 0.55), (9.5, 0.4), (15.5, 0.28), (23, 0.16), (32, 0.08)):
        wl = np.maximum(wl, op * np.clip(1 - np.abs(d_sea - d0) / 0.9, 0, 1))
    sea_rgb = sea_rgb + (np.array([226, 214, 184], np.float32) - sea_rgb) * (wl * 0.75)[..., None]
    sea_rgb[lake > 0.5] = sea_rgb[lake > 0.5] * 0.85 + np.array([70, 104, 116], np.float32) * 0.15
    del depth, deep, mott, ink_sea, shallow, sh, wl

    # wave marks in the open sea, as the illuminators drew them
    waves = Image.new('L', (W * SS, H * SS), 0)
    dw = ImageDraw.Draw(waves)
    step = 64 * S
    for gy in np.arange(step / 2, H, step * 0.62):
        off = (int(gy / (step * 0.62)) % 2) * step / 2
        for gx in np.arange(step / 2 + off, W, step):
            x = gx + rng.uniform(-10, 10) * S; y = gy + rng.uniform(-7, 7) * S
            xi, yi = int(x), int(y)
            if not (0 <= xi < W and 0 <= yi < H) or d_sea[yi, xi] < 40 or lake[yi, xi] > 0.5:
                continue
            w = rng.uniform(7, 10) * S
            for k_ in (-1, 0, 1):
                bx = (x + k_ * w * 1.05) * SS; by = (y + abs(k_) * 2.5 * S) * SS
                dw.arc([bx - w * SS / 2, by - w * SS / 2.6, bx + w * SS / 2, by + w * SS / 2.6], 200, 340,
                       fill=255, width=max(1, int(1.3 * S * SS)))
    wv = ss_down(waves) * water
    sea_rgb = sea_rgb + (np.array([214, 202, 170], np.float32) - sea_rgb) * (wv * 0.42)[..., None]
    del waves, wv

    rgb = land_rgb * land[..., None] + sea_rgb * (1 - land[..., None])
    del land_rgb, sea_rgb

    # ── rivers and coast ink, drawn supersampled ────────────────────────────
    lines = Image.new('L', (W * SS, H * SS), 0)
    dr = ImageDraw.Draw(lines)
    for ft in load('ne_10m_rivers_lake_centerlines'):
        r = ft['properties'].get('scalerank') or 10
        if r > 7:
            continue
        wpx = {0: 3.4, 1: 3.4, 2: 3.0, 3: 2.6, 4: 2.3, 5: 2.0, 6: 1.6, 7: 1.4}.get(r, 1.4) * S * SS
        g = ft['geometry']
        parts = g['coordinates'] if g['type'] == 'MultiLineString' else [g['coordinates']]
        for part in parts:
            pts = [to_px(x, y, SS) for x, y in part]
            if len(pts) > 1:
                dr.line(pts, fill=255, width=max(2, int(round(wpx))), joint='curve')
    river = ss_down(lines) * (land > 0.3)
    rgb = rgb * (1 - river[..., None] * 0.85) + np.array([58, 88, 108], np.float32) * river[..., None] * 0.85

    coast_ss = Image.fromarray((land_ss * 255).astype(np.uint8))
    edges_ss = np.array(coast_ss.filter(ImageFilter.FIND_EDGES)) > 40
    edges_ss = ndimage.binary_dilation(edges_ss, iterations=int(round(1.5 * S * SS / 2)))
    coast = ss_down(Image.fromarray((edges_ss * 255).astype(np.uint8)))
    rgb = rgb * (1 - coast[..., None] * 0.9) + np.array([40, 28, 20], np.float32) * coast[..., None] * 0.9
    del lines, coast_ss, edges_ss, land_ss, river, coast

    # ── sea-zone dividers, pale dashes clipped to the water ─────────────────
    div = Image.new('L', (W * SS, H * SS), 0)
    dd = ImageDraw.Draw(div)
    dash, gap = 16 * S * SS, 9 * S * SS
    def is_land(x, y):
        i, j = int((x - vx) * S), int((y - vy) * S)
        return 0 <= i < W and 0 <= j < H and land[j, i] > 0.5
    sea_divs = []
    for between, lonlat in SEA_DIVIDERS:
        bpts = snap_divider([bxy(lo, la) for lo, la in lonlat], is_land)
        sea_divs.append((between, bpts))
        pts = [((x - vx) * S * SS, (y - vy) * S * SS) for x, y in bpts]
        carry = 0.0
        for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
            L = math.hypot(x2 - x1, y2 - y1); t = -carry
            while t < L:
                t0, t1 = max(t, 0), min(t + dash, L)
                if t1 > t0:
                    dd.line([(x1 + (x2 - x1) * t0 / L, y1 + (y2 - y1) * t0 / L),
                             (x1 + (x2 - x1) * t1 / L, y1 + (y2 - y1) * t1 / L)], fill=255, width=int(3.6 * S * SS))
                t += dash + gap
            carry = t - L
    divider = ss_down(div) * np.clip(1 - land * 2, 0, 1) * (lake < 0.5)
    rgb = rgb * (1 - divider[..., None] * 0.8) + np.array([238, 226, 196], np.float32) * divider[..., None] * 0.8

    # ── a fold, and the handled, darkened edge of the skin ──────────────────
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    fold_x = W * 0.5 + (noise(300, 91) - 0.5) * 8 * S
    fd = (xx - fold_x) / S
    fold = np.exp(-(fd / 1.6) ** 2) * 0.22 - np.exp(-((fd - 3) / 3) ** 2) * 0.06
    rgb *= (1 - fold)[..., None]
    ex = np.minimum(xx, W - 1 - xx) / S
    ey = np.minimum(yy, H - 1 - yy) / S
    ed = np.minimum(ex, ey) + (fbm(95, [160, 40]) - 0.5) * 50
    burn = np.clip(1 - ed / 170, 0, 1) ** 2.2 * 0.55
    r_ = np.hypot((xx / W - 0.5) / 0.6, (yy / H - 0.5) / 0.6)
    burn = np.maximum(burn, np.clip((r_ - 0.62) / 0.5, 0, 1) ** 1.6 * 0.3)
    rgb = rgb * (1 - burn[..., None]) + np.array([66, 40, 18], np.float32) * burn[..., None]

    out = Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8))
    out.save(a.out, 'WEBP', quality=86, method=6)
    small = out.resize((W // 2, H // 2), Image.LANCZOS)
    root, ext_ = os.path.splitext(a.out)
    small.save(root + '-sm' + ext_, 'WEBP', quality=86, method=6)
    print('written', a.out, os.path.getsize(a.out), 'bytes;', root + '-sm' + ext_, os.path.getsize(root + '-sm' + ext_), 'bytes')
    if a.write_regions:
        write_regions(a.board, rings)
        _replace_block(a.board, 'seaDivisions', [
            {'between': list(bt), 'points': ' '.join(f'{x:.0f},{y:.0f}' for x, y in pts)} for bt, pts in sea_divs])
        print('sea dividers written to', a.board)

if __name__ == '__main__':
    main()
