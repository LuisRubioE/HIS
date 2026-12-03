"""Castles of Sand: the named locations of the map, from its PDF.
usage: pdftotext -bbox "CoS Boards Map v20261101.pdf" map.html, turned into a JSON list
[[xMin, yMin, xMax, yMax, word], ...]; then python -I cos_locations.py words.json locations.json
The result feeds cos_assets.py, which writes frontend/castle/static/data/cos-board.json."""
import json, re, sys, unicodedata
w = json.load(open(sys.argv[1]))
def h(x): return round(x[3]-x[1],1)
NAME_H = {9.2, 9.3, 8.0, 8.3, 7.4, 4.6, 3.7, 5.5, 5.6}
def keep(x):
    t = x[4]
    if h(x) not in NAME_H or not re.search(r'[A-Za-zÀ-ž]{2}', t): return False
    if h(x) == 7.4 and not t.startswith(('CONSTAN', 'TINOPLE')): return False
    if h(x) == 8.3 and t not in ('KASTAMONE',): return False
    if t in ('VP:', 'WIN'): return False
    return True
cand = [x for x in w if keep(x)]
lines = []
for x in sorted(cand, key=lambda x: (x[1], x[0])):
    for L in lines:
        if L['h'] == h(x) and abs(L['y0'] - x[1]) < 1 and 0 <= x[0] - L['x1'] < 0.8 * h(x):
            L['t'] += ' ' + x[4]; L['x1'] = x[2]; break
    else:
        lines.append(dict(h=h(x), x0=x[0], y0=x[1], x1=x[2], y1=x[3], t=x[4]))
lines.sort(key=lambda L: (L['y0'], L['x0']))
blocks = []
def cx(B): return (B['x0'] + B['x1']) / 2
for L in lines:
    paren = L['t'].startswith('(')
    best, bd = None, 1e9
    for B in blocks:
        dx = abs(cx(L) - cx(B))
        if dx > 40: continue
        if not paren and B['h'] == L['h'] and not B['alt'] and 0 <= L['y0'] - B['y1'] < 0.6 * L['h']:
            d = dx + (L['y0'] - B['y1']) * 3
            if d < bd: best, bd, how = B, d, 'cont'
        if paren and B['t'] and not B['alt'] and 0 <= L['y0'] - B['y1'] < 1.2 * B['h']:
            d = dx + (L['y0'] - B['y1']) * 3
            if d < bd: best, bd, how = B, d, 'alt'
        # continuation of an alternative name split over two lines: "(Afyon-" / "karahisar)"
        if not paren and B['alt_open'] and L['t'].endswith(')') and 0 <= L['y0'] - B['ay1'] < 1.2 * L['h']:
            d = dx
            if d < bd: best, bd, how = B, d, 'altcont'
    if best is None:
        blocks.append(dict(h=L['h'], x0=L['x0'], y0=L['y0'], x1=L['x1'], y1=L['y1'], ay1=L['y1'],
                           t='' if paren else L['t'], alt=L['t'] if paren else '', alt_open=paren and not L['t'].endswith(')')))
        continue
    B = best
    if how == 'cont':
        B['t'] = (B['t'][:-1] if B['t'].endswith('-') else B['t'] + ' ') + L['t']
        B['x0'] = min(B['x0'], L['x0']); B['x1'] = max(B['x1'], L['x1']); B['y1'] = L['y1']; B['ay1'] = L['y1']
    elif how == 'alt':
        B['alt'] = L['t']; B['ay1'] = L['y1']; B['alt_open'] = not L['t'].endswith(')')
    else:
        B['alt'] = (B['alt'][:-1] if B['alt'].endswith('-') and not B['alt'].endswith('al-') else B['alt'] if B['alt'].endswith('-') else B['alt'] + ' ') + L['t']; B['ay1'] = L['y1']; B['alt_open'] = False
SMALL = {'on', 'the', 'of', 'ad', 'in', 'de', 'ez', 'al', 'l'}
def tc(s):
    out = []
    for i, part in enumerate(re.split(r'(\s+|-)', s)):
        if not part.strip() or part == '-': out.append(part); continue
        lw = part.lower()
        out.append(lw if (i and lw in SMALL) else (part if not part.isupper() else part[:1] + part[1:].lower()))
    return ''.join(out)
def slug(s):
    s = unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+', '-', s).strip('-')
FIX = {  # name as extracted -> (name, alt)
    'CYZIUS': ('Erdek + Cyzicus', ''), 'CAUNOS HEGIA': ('Caunos + Hegia', 'Kaunos'), 'Heraclea': ('Heraclea', 'Eregli'), 'Akçakoca': ('Akçakoca', ''),
    'MontMasayaf': ('Masayaf', ''), 'ferrand': ('Montferrand', 'Baarin'),
    'Hadrianopolis in Pisidia': ('Hadrianopolis in Pisidia', 'Şarkikaraağaç'),
    'JUSTINIAN -OPOLIS': ('Justinianopolis', 'Kırşehir'),
}
DROP = {'ERDEK', ''}
locs, seen = [], set()
for B in blocks:
    t = B['t'].strip(); alt = B['alt'].strip().strip('()').strip()
    if t in DROP: continue
    if t in FIX: name, alt = FIX[t]
    else: name = tc(t)
    if alt.isupper(): alt = tc(alt)
    alt = alt.replace('- ', '-') if alt.endswith(')') else alt
    major = B['h'] >= 7
    x = (B['x0'] + B['x1']) / 2; y = (B['y0'] + B['ay1']) / 2
    if name == 'Masayaf': x, y = 1125.0, 1908.0   # the star, left of its label
    pid = slug(name)
    if pid in seen: pid = slug(name + ' ' + alt) if alt else pid + '-2'
    seen.add(pid)
    locs.append({'id': pid, 'name': name, **({'alt': alt} if alt else {}), 'x': round(x, 1), 'y': round(y, 1),
                 'kind': 'major' if major else 'minor'})
json.dump(locs, open(sys.argv[2], 'w'), ensure_ascii=False, indent=1)
print(len(locs), sum(l['kind'] == 'major' for l in locs))
for l in locs: print(l['kind'][:3], l['x'], l['y'], l['id'], '|', l['name'], '|', l.get('alt', ''))
