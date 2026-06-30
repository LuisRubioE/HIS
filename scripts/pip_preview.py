#!/usr/bin/env python3
"""Render pip-board.json to a PNG preview (mirrors pip-board.js drawing)."""
import json, math, os, cairosvg

HERE = os.path.dirname(os.path.abspath(__file__))
JSON = os.path.join(HERE, "..", "frontend", "castle", "static", "data", "pip-board.json")
OUT = os.path.join(HERE, "..", "pip-board-preview.png")
DEF_COL = "#8a8a8a"

def poly(s): return [tuple(map(float, p.split(","))) for p in s.split()]

def closest_on_poly(p, pts):
    best, bd = None, 1e18
    for i in range(len(pts)):
        a, b = pts[i], pts[(i+1) % len(pts)]
        dx, dy = b[0]-a[0], b[1]-a[1]; L = dx*dx+dy*dy
        t = 0 if not L else max(0, min(1, ((p[0]-a[0])*dx+(p[1]-a[1])*dy)/L))
        c = (a[0]+t*dx, a[1]+t*dy); d = math.hypot(p[0]-c[0], p[1]-c[1])
        if d < bd: bd, best = d, c
    return best

def shape_svg(shape, cx, cy, r, fill, dual=None):
    stroke = '#1a1a1a'
    if shape == 'region':
        w, h = 132, 66
        return (f'<rect x="{cx-w/2}" y="{cy-h/2}" width="{w}" height="{h}" rx="9" '
                f'fill="{fill}" stroke="{stroke}" stroke-width="2"/>')
    if shape == 'key':
        s = r*1.7
        return _maybe_dual('rect', cx, cy, dict(x=cx-s/2, y=cy-s/2, width=s, height=s, rx=2), fill, dual, s/2, cx, cy)
    if shape == 'fortress':
        outer, inner = r*1.5, r*0.62; pts = []
        for i in range(16):
            rad = outer if i % 2 == 0 else inner
            a = math.pi/8*i - math.pi/2
            pts.append(f'{cx+math.cos(a)*rad:.1f},{cy+math.sin(a)*rad:.1f}')
        return _maybe_dual('polygon', cx, cy, dict(points=' '.join(pts)), fill, dual, outer, cx, cy)
    return _maybe_dual('circle', cx, cy, dict(cx=cx, cy=cy, r=r), fill, dual, r, cx, cy)

def _attrs(d): return ' '.join(f'{k}="{v}"' for k, v in d.items())

def _maybe_dual(tag, cx, cy, attrs, fill, dual, cover, ox, oy):
    stroke = '#1a1a1a'
    if not dual:
        return f'<{tag} {_attrs(attrs)} fill="{fill}" stroke="{stroke}" stroke-width="2"/>'
    cid = f'c{ox}_{oy}_{tag}'
    out = [f'<clipPath id="{cid}"><{tag} {_attrs(attrs)}/></clipPath>']
    out.append(f'<rect x="{ox-cover}" y="{oy-cover}" width="{cover*2}" height="{cover}" fill="{dual[0]}" clip-path="url(#{cid})"/>')
    out.append(f'<rect x="{ox-cover}" y="{oy}" width="{cover*2}" height="{cover}" fill="{dual[1]}" clip-path="url(#{cid})"/>')
    out.append(f'<{tag} {_attrs(attrs)} fill="none" stroke="{stroke}" stroke-width="2"/>')
    return ''.join(out)

def main():
    d = json.load(open(JSON))
    P = d['powers']; byid = {c['id']: c for c in d['cities']}
    vb = d['viewBox']; vbx, vby, vw, vh = map(float, vb.split())
    S = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{vb}" '
         f'width="{vw}" height="{vh}">']
    S.append(f'<rect x="{vbx}" y="{vby}" width="{vw}" height="{vh}" fill="#0e1320"/>')
    # water bodies (fill + coast line)
    for w in d.get('waters', []):
        S.append(f'<polygon points="{w["points"]}" fill="rgba(70,130,180,.16)" '
                 f'stroke="rgba(120,170,210,.7)" stroke-width="2.5" stroke-linejoin="round"/>')
    # sea dividers (white dashed straits), drawn before islands
    for b in d.get('seaDivisions', []):
        S.append(f'<polyline points="{b["points"]}" fill="none" stroke="rgba(235,242,255,.95)" '
                 f'stroke-width="8" stroke-linecap="round" stroke-dasharray="6 9"/>')
    # islands (land over water AND over dividers -> lines break at islands)
    for isl in d.get('islands', []):
        S.append(f'<polygon points="{isl["points"]}" fill="#0e1320" '
                 f'stroke="rgba(120,170,210,.7)" stroke-width="2" stroke-linejoin="round"/>')
    # sea labels
    for s in d.get('seas', []):
        lx, ly = s['label']
        S.append(f'<text x="{lx}" y="{ly}" text-anchor="middle" fill="rgba(150,190,230,.85)" '
                 f'font-size="22" font-style="italic" font-weight="600">{s["name"]}</text>')
    # HRE stem-duchy / kingdom regions (tinted backgrounds)
    for rg in d.get('regions', []):
        S.append(f'<polygon points="{rg["points"]}" fill="{rg["color"]}" fill-opacity="0.14" '
                 f'stroke="{rg["color"]}" stroke-opacity="0.5" stroke-width="2" stroke-linejoin="round"/>')
        lx, ly = rg['label']
        S.append(f'<text x="{lx}" y="{ly}" text-anchor="middle" fill="{rg["color"]}" fill-opacity="0.85" '
                 f'font-size="24" font-weight="700" letter-spacing="2">{rg["name"].upper()}</text>')
    # edges
    for e in d['edges']:
        a, b = byid[e['from']], byid[e['to']]
        isp = e.get('type') == 'pass'
        dash = ' stroke-dasharray="9 7"' if isp else ''
        col = "#caa45a" if isp else "#6b7280"; sw = 3 if isp else 3.5
        if e.get('via'):
            pts = " ".join(f'{x},{y}' for x, y in [[a['x'], a['y']], *e['via'], [b['x'], b['y']]])
            S.append(f'<polyline points="{pts}" fill="none" stroke="{col}" stroke-width="{sw}" '
                     f'stroke-linecap="round" stroke-linejoin="round"{dash}/>')
        else:
            S.append(f'<line x1="{a["x"]}" y1="{a["y"]}" x2="{b["x"]}" y2="{b["y"]}" '
                     f'stroke="{col}" stroke-width="{sw}" stroke-linecap="round"{dash}/>')
    # cities
    r = 22
    for c in d['cities']:
        shape = c.get('shape', 'space')
        cols = [P.get(x, DEF_COL) for x in (c.get('colors') or ['grey'])]
        dual = (cols[0], cols[1]) if len(cols) > 1 else None
        cx, cy = c['x'], c['y']
        if c['id'] == 'crusade':
            S.append(f'<rect x="{cx-125}" y="{cy-75}" width="250" height="150" rx="10" '
                     f'fill="rgba(123,77,150,.10)" stroke="rgba(180,150,210,.7)" stroke-width="2.5" stroke-dasharray="8 6"/>')
            S.append(f'<text x="{cx}" y="{cy-53}" text-anchor="middle" fill="rgba(205,178,228,.95)" '
                     f'font-size="20" font-weight="800" letter-spacing="3">CRUSADE</text>')
            continue
        # ports: an anchor just offshore, toward the sea's label (no connector)
        for p in c.get('ports', []):
            sea = next((s for s in d.get('seas', []) if s['id'] == p['sea']), None)
            if p.get('off') or sea:
                if p.get('off'):
                    px, py = cx + p['off'][0], cy + p['off'][1]
                else:
                    dx, dy = sea['label'][0]-cx, sea['label'][1]-cy; L = math.hypot(dx, dy) or 1
                    dist = min(L, 46); px, py = cx+dx/L*dist, cy+dy/L*dist
                S.append(f'<g transform="translate({px},{py})" stroke="#cfe6f5" stroke-width="2.2" '
                         f'fill="none" stroke-linecap="round" stroke-linejoin="round">'
                         f'<circle cx="0" cy="-8.5" r="2.8"/><line x1="0" y1="-6" x2="0" y2="9"/>'
                         f'<line x1="-6.5" y1="-3.5" x2="6.5" y2="-3.5"/>'
                         f'<path d="M -7.5 2.5 Q -6.6 9 0 9.5 Q 6.6 9 7.5 2.5"/>'
                         f'<path d="M -7.5 2.5 L -10.2 3.5 M -7.5 2.5 L -5.7 5.4"/>'
                         f'<path d="M 7.5 2.5 L 10.2 3.5 M 7.5 2.5 L 5.7 5.4"/></g>')
        S.append(shape_svg(shape, cx, cy, r, cols[0], dual))
        isreg = shape == 'region'
        ly = cy+5 if isreg else cy+r+18
        S.append(f'<text x="{cx}" y="{ly}" text-anchor="middle" '
                 f'fill="{"#fff" if isreg else "#e8e8e8"}" font-size="{14 if isreg else 15}" '
                 f'font-weight="{700 if isreg else 600}">{c["name"]}</text>')
    # markers: land (control/troops/leader) stacked at the city, ships/naval
    # leaders stacked at the city's port anchor.
    byid = {c['id']: c for c in d['cities']}
    seas = {s['id']: s for s in d.get('seas', [])}
    def _contrast(hexc):
        h = hexc.lstrip('#'); r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        return '#161616' if (0.299*r+0.587*g+0.114*b) > 140 else '#ffffff'
    def _port_off(c):
        ports = c.get('ports', [])
        if not ports: return (0, -36)
        p = ports[0]
        if p.get('off'): return (p['off'][0], p['off'][1])
        s = seas.get(p['sea'])
        if s:
            dx, dy = s['label'][0]-c['x'], s['label'][1]-c['y']; L = math.hypot(dx, dy) or 1
            dd = min(L, 46); return (dx/L*dd, dy/L*dd)
        return (0, -36)
    def _draw(m, x, y):
        col = P.get(m['power'], DEF_COL); ink = _contrast(col); k = m['kind']
        if k == 'troops':
            S.append(f'<circle cx="{x}" cy="{y}" r="16" fill="{col}" stroke="#15151a" stroke-width="2"/>')
            S.append(f'<text x="{x}" y="{y+5}" text-anchor="middle" font-size="14" font-weight="800" fill="{ink}">{m["count"]}{m["ttype"]}</text>')
        elif k == 'ship':
            S.append(f'<rect x="{x-20}" y="{y-11}" width="40" height="22" rx="4" fill="{col}" stroke="#15151a" stroke-width="2"/>')
            S.append(f'<g transform="translate({x-11},{y+1})" stroke="{ink}" stroke-width="1.2" stroke-linejoin="round">'
                     f'<path d="M -5 0 L 5 0 L 3 4 L -3 4 Z" fill="{ink}" stroke="none"/><line x1="0" y1="0" x2="0" y2="-6"/>'
                     f'<path d="M 0.5 -6 L 0.5 -0.5 L 5 -0.5 Z" fill="{ink}" stroke="none"/></g>')
            S.append(f'<text x="{x+7}" y="{y+5}" text-anchor="middle" font-size="12" font-weight="800" fill="{ink}">{m["count"]}{m.get("unit","SQ")}</text>')
        elif k in ('leader', 'naval_leader'):
            S.append(f'<circle cx="{x}" cy="{y}" r="19" fill="{col}" stroke="#15151a" stroke-width="2"/>')
            nm = m['name'][:10]; hasML = m.get('mil') is not None and m.get('lead') is not None; hasNav = m.get('naval') is not None
            if hasML and hasNav:
                S.append(f'<text x="{x}" y="{y-8}" text-anchor="middle" font-size="6.5" font-weight="800" fill="{ink}">{nm}</text>')
                S.append(f'<text x="{x}" y="{y+2}" text-anchor="middle" font-size="9" font-weight="800" fill="{ink}">{m["mil"]}/{m["lead"]}</text>')
                S.append(f'<text x="{x}" y="{y+11}" text-anchor="middle" font-size="7" font-weight="800" fill="{ink}">{m["naval"]}Nav</text>')
            elif hasML:
                S.append(f'<text x="{x}" y="{y-4}" text-anchor="middle" font-size="7.5" font-weight="800" fill="{ink}">{nm}</text>')
                S.append(f'<text x="{x}" y="{y+9}" text-anchor="middle" font-size="11" font-weight="800" fill="{ink}">{m["mil"]}/{m["lead"]}</text>')
            elif hasNav:
                S.append(f'<text x="{x}" y="{y-4}" text-anchor="middle" font-size="7.5" font-weight="800" fill="{ink}">{nm}</text>')
                S.append(f'<text x="{x}" y="{y+9}" text-anchor="middle" font-size="10" font-weight="800" fill="{ink}">{m["naval"]}Nav</text>')
            else:
                S.append(f'<text x="{x}" y="{y+4}" text-anchor="middle" font-size="10" font-weight="800" fill="{ink}">{nm}</text>')
        else:
            R = 17
            if m['shape'] == 'square':
                S.append(f'<rect x="{x-R}" y="{y-R}" width="{2*R}" height="{2*R}" rx="3" fill="{col}" stroke="#15151a" stroke-width="2"/>')
            else:
                pts = " ".join(f'{x+R*math.cos(math.radians(-90+60*i2)):.1f},{y+R*math.sin(math.radians(-90+60*i2)):.1f}' for i2 in range(6))
                S.append(f'<polygon points="{pts}" fill="{col}" stroke="#15151a" stroke-width="2"/>')
            S.append(f'<text x="{x}" y="{y+5}" text-anchor="middle" font-size="14" font-weight="800" fill="{ink}">CM</text>')
    land_order = {'control': 0, 'troops': 1, 'leader': 2}
    naval_order = {'ship': 0, 'naval_leader': 1}
    bycity = {}
    for m in d.get('initialMarkers', []):
        bycity.setdefault(m['city'], []).append(m)
    for cid, ms in bycity.items():
        c = byid.get(cid)
        if not c: continue
        land = sorted([m for m in ms if m['kind'] in land_order], key=lambda m: land_order[m['kind']])
        naval = sorted([m for m in ms if m['kind'] in naval_order], key=lambda m: naval_order[m['kind']])
        for i, m in enumerate(land):
            _draw(m, c['x'] + i*4, c['y'] - i*4)
        if naval:
            opx, opy = _port_off(c)
            for i, m in enumerate(naval):
                _draw(m, c['x'] + opx + i*4, c['y'] + opy - i*4)
    # CP-cost double arrows
    for ar in d.get('cpArrows', []):
        pts = ar['points']; col = '#e8c14f'
        S.append(f'<polyline points="{" ".join(f"{p[0]},{p[1]}" for p in pts)}" fill="none" stroke="{col}" stroke-width="6" stroke-linecap="round" stroke-linejoin="round" opacity="0.92"/>')
        for tip, frm in ((pts[0], pts[1]), (pts[-1], pts[-2])):
            dx, dy = tip[0]-frm[0], tip[1]-frm[1]; L = math.hypot(dx, dy) or 1
            ux, uy = dx/L, dy/L; s, w = 22, 13
            S.append(f'<polygon points="{tip[0]},{tip[1]} {tip[0]-ux*s-uy*w},{tip[1]-uy*s+ux*w} {tip[0]-ux*s+uy*w},{tip[1]-uy*s-ux*w}" fill="{col}"/>')
        mid = pts[len(pts)//2]
        S.append(f'<rect x="{mid[0]-32}" y="{mid[1]-16}" width="64" height="32" rx="6" fill="#15100a" stroke="{col}" stroke-width="2"/>')
        S.append(f'<text x="{mid[0]}" y="{mid[1]+7}" text-anchor="middle" fill="{col}" font-size="19" font-weight="800">{ar["label"]}</text>')
    S.append('</svg>')
    svg = '\n'.join(S)
    cairosvg.svg2png(bytestring=svg.encode(), write_to=OUT, output_width=2600)
    print("wrote", OUT)

if __name__ == "__main__":
    main()
