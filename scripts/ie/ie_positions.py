"""Imperial Elegy: where every space sits on the module's map art.

    python -I ie_positions.py VMOD_DIR BETA_VMOD_DIR OUT.json [REVIEW.jpg]

Starting points are the module's zones (1.0.0, plus the ten the 1.1.0 beta
adds) and, for the spaces the module leaves as free placement, centres read
off the art (ie_spaces.py). Each is snapped to the token drawn there
(ie_snap.py): its left, right and top edges are kept, its height is the
nominal one of its shape, because the white Russian tokens melt into the
cream name label below them. OVERRIDES holds the few the snap gets wrong.
Coordinates are those of the module's art (Map-World f.jpg)."""
import json, os, sys
import xml.etree.ElementTree as ET
import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # run with python -I
from ie_spaces import SPACES
from ie_snap import snap

Image.MAX_IMAGE_PIXELS = None
# nominal token size (w, h) by type, measured on the art
NOMINAL = {'key': (158, 158), 'capital': (176, 166), 'subcapital': (176, 166), 'territory': (171, 171),
           'navalbase': (189, 146), 'special': (155, 156)}
# centre (x, y) by hand where the snap is wrong
OVERRIDES = {
    'gibraltar': (782, 3191),
    'malta': (2643, 3450),
    'rhodes': (3679, 3536),
    'cyprus': (4227, 3551),
    'hong_kong': (6700, 1765),
    'new_caledonia': (6668, 3074),
    'oman': (5321, 1709),
    'aden': (5266, 1912),
    'caroline_islands': (6928, 1716),
    'new_guinea': (6912, 2103),
    'fiji': (6899, 3083),
    'macedonia': (3190, 3040),
}


def zones(vmod):
    short = lambda e: e.tag.split('.')[-1]
    r = ET.parse(os.path.join(vmod, 'buildFile.xml')).getroot()
    mm = [m for m in r if short(m) == 'Map' and m.attrib.get('mapName') == 'Main Map'][0]
    return {z.attrib['name'].strip(): [tuple(map(int, p.split(','))) for p in z.attrib['path'].split(';')]
            for z in mm.iter() if short(z) == 'Zone'}


def main(vmod, beta, out, review=None):
    zs = zones(beta)
    zs.update(zones(vmod))                 # the stable module wins where both have a zone
    img = np.asarray(Image.open(os.path.join(vmod, 'images', 'Map-World f.jpg')).convert('RGB'))
    res, notes = {}, []
    for sid, row in SPACES.items():
        typ, where = row[1], row[9]
        if isinstance(where, tuple):
            ax, ay = where
        else:
            pts = np.array(zs[where])
            ax, ay = pts.mean(0).astype(int)
        nw, nh = NOMINAL[typ]
        if sid in OVERRIDES:
            x, y = OVERRIDES[sid]; how = 'override'
        else:
            s = snap(img, int(ax), int(ay))
            if s and abs(s['w'] - nw) <= 14:
                x, y = s['x0'] + s['w'] / 2, s['y0'] + nh / 2; how = 'snap'
            elif s:
                x, y = s['x0'] + s['w'] / 2, s['y0'] + nh / 2; how = f"snap w={s['w']}"
                notes.append(f'{sid}: snapped width {s["w"]} (nominal {nw})')
            else:
                x, y = ax, ay; how = 'zone'
                notes.append(f'{sid}: no token found, zone centre used')
        res[sid] = {'x': int(round(x)), 'y': int(round(y)), 'w': nw, 'h': nh, 'how': how}
    json.dump(res, open(out, 'w'), indent=1)
    print('\n'.join(notes) or 'all snapped')
    if review:
        im = Image.fromarray(img).copy()
        d = ImageDraw.Draw(im)
        for sid, p in res.items():
            col = (255, 0, 255) if p['how'] == 'snap' else (0, 255, 255)
            d.rectangle([p['x'] - p['w'] / 2, p['y'] - p['h'] / 2, p['x'] + p['w'] / 2, p['y'] + p['h'] / 2], outline=col, width=6)
            d.line([p['x'] - 20, p['y'], p['x'] + 20, p['y']], fill=col, width=4)
            d.line([p['x'], p['y'] - 20, p['x'], p['y'] + 20], fill=col, width=4)
        im.save(review, quality=85)


if __name__ == '__main__':
    main(*sys.argv[1:])
