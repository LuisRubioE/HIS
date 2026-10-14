#!/usr/bin/env python3
"""Bake the static terrain of the PIP board into one image.

The board's interactive layer (cities, connections, markers, regions) stays
vector in the browser; everything that never changes during a game is
painted once, here, into a WebP that pip-board.js lays underneath:

  * land in hypsometric tints with real shaded relief (ETOPO1 elevation),
  * the sea tinted by its real depth, with a surf line and engraved ripples,
  * true coastlines, islands and lakes (Natural Earth 1:10m),
  * rivers (Natural Earth 1:10m centrelines),
  * each power's home territory as a flat tint with a fine border, worked
    out from the printed colours of its cities (the HRE stem-duchy regions
    are left untinted so they read in their own colours on top),
  * the dividers between sea zones, clipped to the real water.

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
      --texture frontend/castle/static/img/pip-land.webp \
      --out frontend/castle/static/img/pip-board.webp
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


def lerp_stops(v, stops):
    """Piecewise-linear colour ramp. stops: [(value, (r,g,b)), ...] ascending."""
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
    ap.add_argument('--texture', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--scale', type=float, default=1.0, help='pixels per board unit')
    ap.add_argument('--territories', action='store_true',
                    help='also tint the land around each city in its power colour')
    a = ap.parse_args()

    board = json.load(open(a.board))
    vx, vy, vw, vh = map(float, board['viewBox'].split())
    S = a.scale
    W, H = int(round(vw * S)), int(round(vh * S))
    SS = 2                                     # supersampling for crisp lines
    print(f'canvas {W}x{H}')

    def to_px(lon, lat, k=1):
        return (((lon - 20) * 82 - vx) * S * k, ((44 - lat) * 110 - vy) * S * k)

    # ── elevation, resampled onto the board ─────────────────────────────────
    f = netcdf_file(a.etopo, 'r', mmap=False)
    z = f.variables['altitude'].data.astype(np.float32)
    lat0 = float(f.variables['latitude'].data[0]); lon0 = float(f.variables['longitude'].data[0])
    jj, ii = np.mgrid[0:H, 0:W].astype(np.float32)
    lon = (vx + (ii + 0.5) / S) / 82 + 20
    lat = 44 - (vy + (jj + 0.5) / S) / 110
    elev = ndimage.map_coordinates(z, [(lat - lat0) * 60, (lon - lon0) * 60], order=3, mode='nearest')
    del jj, ii
    elev = ndimage.gaussian_filter(elev, 0.8)

    # ── land, lakes, rivers as supersampled masks ───────────────────────────
    def poly_mask(features, fill_holes=True, filt=None):
        img = Image.new('L', (W * SS, H * SS), 0)
        d = ImageDraw.Draw(img)
        for ft in features:
            if filt and not filt(ft):
                continue
            g = ft['geometry']
            polys = g['coordinates'] if g['type'] == 'MultiPolygon' else [g['coordinates']]
            for poly in polys:
                for ri, ring in enumerate(poly):
                    pts = [to_px(x, y, SS) for x, y in ring]
                    if len(pts) > 2:
                        d.polygon(pts, fill=0 if (ri and fill_holes) else 255)
        return img

    def load(name):
        return json.load(open(os.path.join(a.ne, name + '.geojson')))['features']

    land_img = poly_mask(load('ne_10m_land'))
    isl = poly_mask(load('ne_10m_minor_islands'))
    land_img = Image.fromarray(np.maximum(np.array(land_img), np.array(isl)))
    lakes_img = poly_mask(load('ne_10m_lakes'), filt=lambda ft: (ft['properties'].get('scalerank') or 0) <= 8)
    land_ss = (np.array(land_img) > 0) & ~(np.array(lakes_img) > 0)
    land = np.array(Image.fromarray((land_ss * 255).astype(np.uint8)).resize((W, H), Image.LANCZOS)).astype(np.float32) / 255
    lake = np.array(lakes_img.resize((W, H), Image.LANCZOS)).astype(np.float32) / 255
    del land_img, isl, lakes_img

    # ── shaded relief ───────────────────────────────────────────────────────
    zl = np.where(land > 0.5, np.maximum(elev, 0), 0)
    zs = ndimage.gaussian_filter(zl, 1.4)
    px_m = 1000.0 / S                                  # ≈ metres per pixel
    exag = 9.0
    dzdy, dzdx = np.gradient(zs * exag / px_m)
    slope = np.arctan(np.hypot(dzdx, dzdy))
    aspect = np.arctan2(-dzdx, dzdy)
    az, alt = math.radians(315), math.radians(42)
    shade = np.sin(alt) * np.cos(slope) + np.cos(alt) * np.sin(slope) * np.cos(az - aspect)
    shade = np.clip(shade, 0, 1)

    # Hypsometric tints in the soft, painted key of a printed board
    hyps = lerp_stops(zs, [
        (0,    (193, 205, 156)),
        (120,  (205, 210, 160)),
        (350,  (222, 211, 160)),
        (700,  (219, 194, 146)),
        (1200, (203, 170, 125)),
        (1900, (183, 154, 120)),
        (2600, (200, 190, 176)),
        (3400, (238, 236, 230)),
    ])
    # Aridity: toward the south (Maghreb, Egypt, Syria, Mesopotamia) the
    # ground turns to sand, with the Nile valley and the coasts kept greener
    arid = np.clip((35.0 - lat) / 4.5, 0, 1)
    coastal = np.clip(1 - ndimage.distance_transform_edt(land > 0.5) / (55 * S), 0, 1)
    arid = arid * (1 - 0.45 * coastal)
    sand = lerp_stops(zs, [(0, (232, 210, 160)), (600, (222, 196, 148)), (1500, (205, 175, 130)), (3000, (215, 200, 180))])
    hyps = hyps * (1 - arid[..., None]) + sand * arid[..., None]
    flat = np.sin(alt)                                 # shade of flat ground
    relief = 1.0 + (shade - flat) * 1.15
    land_rgb = hyps * relief[..., None]

    # Paper / pigment texture
    tex = np.array(Image.open(a.texture).convert('RGB'), dtype=np.float32)
    ty, tx = tex.shape[:2]
    tex_full = np.tile(tex, (H // ty + 1, W // tx + 1, 1))[:H, :W]
    tex_lum = tex_full.mean(axis=2, keepdims=True)
    land_rgb *= 0.9 + 0.2 * (tex_lum / tex_lum.mean())
    # Mute the atlas tints towards parchment, so the board reads as a print
    land_rgb = land_rgb * 0.78 + np.array([226, 214, 184], np.float32) * relief[..., None] * 0.22
    del tex_full

    # ── political territories ────────────────────────────────────────────────
    # Each point of land belongs to its nearest city (a Voronoi cell), within a
    # reach; the cell takes that city's printed colour. Dual-coloured cities
    # are contested ground and take the blend of their two powers. The HRE
    # stem-duchy / kingdom regions are painted in their own colours instead.
    powers = board['powers']
    holding = {'crusade', 'foreign_war_1', 'foreign_war_2', 'turn_track'}
    def hexrgb(h):
        return np.array([int(h[j:j + 2], 16) for j in (1, 3, 5)], np.float32)
    combos, seeds = [], []
    for c in board['cities']:
        if c['id'] in holding or c.get('shape') == 'region':
            continue
        cols = tuple(c.get('colors') or ['grey'])
        if cols not in combos:
            combos.append(cols)
        seeds.append((c['x'], c['y'], combos.index(cols)))
    combo_rgb = []
    for cols in combos:
        real = [k for k in cols if k != 'grey']
        combo_rgb.append(None if not real else np.mean([hexrgb(powers.get(k, '#8a8a8a')) for k in real], axis=0))
    q = 2
    Wq, Hq = W // q + 1, H // q + 1
    seed_lab = np.full((Hq, Wq), -1, np.int32)
    for x, y, ci in seeds:
        xi, yi = int((x - vx) * S / q), int((y - vy) * S / q)
        if 0 <= xi < Wq and 0 <= yi < Hq:
            seed_lab[yi, xi] = ci
    dist_q, (iy, ix) = ndimage.distance_transform_edt(seed_lab < 0, return_indices=True)
    lab_q = seed_lab[iy, ix]
    reach = 175 * S / q
    lab_q = np.where(dist_q <= reach, lab_q, -1)
    fade_q = np.clip((reach - dist_q) / (40 * S / q), 0, 1)
    lab = np.array(Image.fromarray(lab_q.astype(np.int32)).resize((Wq * q, Hq * q), Image.NEAREST))[:H, :W]
    fade = np.array(Image.fromarray(fade_q.astype(np.float32)).resize((Wq * q, Hq * q), Image.BILINEAR))[:H, :W]

    tint = np.zeros((H, W, 3), np.float32)
    alpha = np.zeros((H, W), np.float32)
    for ci, col in enumerate(combo_rgb):
        if col is None or not a.territories:
            continue
        m = lab == ci
        tint[m] = col
        alpha[m] = 0.44
    # Regions over the top, in their own colours
    reg_img = Image.new('L', (W, H), 0)
    dr = ImageDraw.Draw(reg_img)
    reg_lab = np.zeros((H, W), np.int16)
    for ri, rg in enumerate(board.get('regions', [])):
        pts = [((float(p.split(',')[0]) - vx) * S, (float(p.split(',')[1]) - vy) * S) for p in rg['points'].split()]
        one = Image.new('L', (W, H), 0)
        ImageDraw.Draw(one).polygon(pts, fill=255)
        m = np.array(one) > 127
        tint[m] = hexrgb(rg['color'])
        alpha[m] = 0.5
        fade[m] = 1
        reg_lab[m] = ri + 1
        dr.polygon(pts, fill=255)
    reg = np.array(reg_img) > 127
    alpha = ndimage.gaussian_filter(alpha * fade, 1.2 * S) * land
    tint = np.stack([ndimage.gaussian_filter(tint[..., c], 1.2 * S) for c in range(3)], -1)
    # Half multiply (keeps the relief showing through), half paint
    painted = (land_rgb * tint / 255) * 0.62 + tint * 0.38
    land_rgb = land_rgb * (1 - alpha[..., None]) + painted * alpha[..., None]

    # Borders between two different owners (not to unclaimed ground), and
    # around the regions, on land only
    ok = (lab >= 0) if a.territories else np.zeros((H, W), bool)
    edge = np.zeros((H, W), bool)
    edge[:, 1:] |= (lab[:, 1:] != lab[:, :-1]) & ok[:, 1:] & ok[:, :-1]
    edge[1:, :] |= (lab[1:, :] != lab[:-1, :]) & ok[1:, :] & ok[:-1, :]
    edge &= ~reg
    redge = np.zeros((H, W), bool)
    redge[:, 1:] |= reg_lab[:, 1:] != reg_lab[:, :-1]
    redge[1:, :] |= reg_lab[1:, :] != reg_lab[:-1, :]
    edge &= land > 0.5
    redge &= land > 0.5
    border = ndimage.gaussian_filter(edge.astype(np.float32), 0.8)
    land_rgb = land_rgb * (1 - 0.5 * border[..., None]) + np.array([112, 64, 40], np.float32) * 0.5 * border[..., None]
    rborder = ndimage.gaussian_filter(ndimage.binary_dilation(redge, iterations=max(1, int(1.5 * S))).astype(np.float32), 0.8)
    land_rgb = land_rgb * (1 - 0.7 * rborder[..., None]) + np.array([80, 40, 30], np.float32) * 0.7 * rborder[..., None]
    del lab, edge, redge, tint

    # ── the sea ─────────────────────────────────────────────────────────────
    depth = np.clip(-elev, 0, None)
    sea_rgb = lerp_stops(ndimage.gaussian_filter(depth, 2.5), [
        (0,    (178, 207, 223)),
        (60,   (150, 189, 214)),
        (200,  (122, 166, 202)),
        (1000, (98, 144, 187)),
        (2500, (80, 124, 170)),
        (4500, (66, 106, 152)),
    ])
    sea_rgb[lake > 0.5] = (150, 190, 214)
    tex = np.array(Image.open(a.texture).convert('L'), dtype=np.float32)
    tex_full = np.tile(tex, (H // ty + 1, W // tx + 1))[:H, :W]
    sea_rgb *= (0.95 + 0.1 * (tex_full / tex_full.mean()))[..., None]
    del tex_full

    # Engraved ripples parallel to the coast, a surf line, then the coast ink
    water = land < 0.5
    dist = ndimage.distance_transform_edt(water) / S
    rip = np.zeros_like(dist)
    for d0, op in ((9, 0.55), (18, 0.38), (28, 0.24), (40, 0.14)):
        rip = np.maximum(rip, op * np.clip(1 - np.abs(dist - d0) / 1.1, 0, 1))
    surf = np.clip(1 - dist / 4.5, 0, 1) * water
    sea_rgb = sea_rgb * (1 - rip[..., None] * 0.6) + 245 * rip[..., None] * 0.6
    sea_rgb = sea_rgb * (1 - surf[..., None] * 0.55) + np.array([236, 244, 248]) * surf[..., None] * 0.55

    rgb = land_rgb * land[..., None] + sea_rgb * (1 - land[..., None])

    # ── rivers and coast ink, drawn supersampled ────────────────────────────
    lines = Image.new('L', (W * SS, H * SS), 0)
    dl = ImageDraw.Draw(lines)
    for ft in load('ne_10m_rivers_lake_centerlines'):
        r = ft['properties'].get('scalerank') or 10
        if r > 7:
            continue
        wpx = {0: 7, 1: 7, 2: 6, 3: 5, 4: 5, 5: 4, 6: 3, 7: 3}.get(r, 3) * S * SS / 2
        g = ft['geometry']
        parts = g['coordinates'] if g['type'] == 'MultiLineString' else [g['coordinates']]
        for part in parts:
            pts = [to_px(x, y, SS) for x, y in part]
            if len(pts) > 1:
                dl.line(pts, fill=255, width=max(2, int(round(wpx))), joint='curve')
    river = np.array(lines.resize((W, H), Image.LANCZOS)).astype(np.float32) / 255 * (land > 0.3)
    rgb = rgb * (1 - river[..., None]) + np.array([79, 124, 168]) * river[..., None]

    coast_ss = Image.fromarray((land_ss * 255).astype(np.uint8))
    edges_ss = np.array(coast_ss.filter(ImageFilter.FIND_EDGES)) > 40
    edges_ss = ndimage.binary_dilation(edges_ss, iterations=int(round(1.6 * S * SS / 2)))
    coast = np.array(Image.fromarray((edges_ss * 255).astype(np.uint8)).resize((W, H), Image.LANCZOS)).astype(np.float32) / 255
    rgb = rgb * (1 - coast[..., None] * 0.85) + np.array([38, 52, 64]) * coast[..., None] * 0.85
    del lines, coast_ss, edges_ss, land_ss

    # ── sea-zone dividers, white dashes clipped to the water ────────────────
    div = Image.new('L', (W * SS, H * SS), 0)
    dd = ImageDraw.Draw(div)
    dash, gap = 15 * S * SS, 9 * S * SS
    for b in board.get('seaDivisions', []):
        pts = [((float(p.split(',')[0]) - vx) * S * SS, (float(p.split(',')[1]) - vy) * S * SS) for p in b['points'].split()]
        # reach the real coast: extend both ends outward
        def ext(p, q2, L=220 * S * SS):
            dx, dy = p[0] - q2[0], p[1] - q2[1]; n = math.hypot(dx, dy) or 1
            return (p[0] + dx / n * L, p[1] + dy / n * L)
        pts = [ext(pts[0], pts[1])] + pts + [ext(pts[-1], pts[-2])]
        carry = 0.0
        for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
            L = math.hypot(x2 - x1, y2 - y1); t = -carry
            while t < L:
                t0, t1 = max(t, 0), min(t + dash, L)
                if t1 > t0:
                    dd.line([(x1 + (x2 - x1) * t0 / L, y1 + (y2 - y1) * t0 / L), (x1 + (x2 - x1) * t1 / L, y1 + (y2 - y1) * t1 / L)], fill=255, width=int(4 * S * SS))
                t += dash + gap
            carry = t - L
    divider = np.array(div.resize((W, H), Image.LANCZOS)).astype(np.float32) / 255 * np.clip(1 - land * 2, 0, 1) * (lake < 0.5)
    rgb = rgb * (1 - divider[..., None] * 0.85) + 255 * divider[..., None] * 0.85

    # ── a soft vignette, as the printed board darkens toward its edge ───────
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    r = np.hypot((xx / W - 0.5) / 0.62, (yy / H - 0.5) / 0.62)
    vig = np.clip((r - 0.62) / 0.5, 0, 1) ** 1.6 * 0.22
    rgb = rgb * (1 - vig[..., None]) + np.array([70, 48, 18]) * vig[..., None]

    out = Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8))
    out.save(a.out, 'WEBP', quality=84, method=6)
    small = out.resize((W // 2, H // 2), Image.LANCZOS)
    root, ext_ = os.path.splitext(a.out)
    small.save(root + '-sm' + ext_, 'WEBP', quality=84, method=6)
    print('written', a.out, os.path.getsize(a.out), 'bytes;', root + '-sm' + ext_, os.path.getsize(root + '-sm' + ext_), 'bytes')


if __name__ == '__main__':
    main()
