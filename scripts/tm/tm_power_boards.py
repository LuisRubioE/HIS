# Tanto Monta: the four Power Boards (Player Cards), from a photo of the
# printed boards (all four on one sheet: Muslim and Spain above, France and
# Portugal below), cut into frontend/castle/static/img/tm-boards/<player>.webp.
#
# Each board is a panel like the Minor Powers one: its picture and its boxes
# (centre x, y and size, in the picture's pixels). CASTLE draws on them, read
# only, what the game's state says (square markers left on the track, the
# corsairs, the Nasrid Resistance, the dungeon, the VP markers...): see
# powerBoardPieces() in tm-map.js.
#
#   tm_power_boards.py <repo root> [<photo of the four boards>] [--debug <dir>]
#
# With the photo it cuts the four pictures again; without it, it only writes
# the boxes into tm-board.json (key "powerBoards"). --debug draws the boxes
# on the pictures, to check them by eye.
import sys, os, json

def bx(id_, name, x, y, w, h, **kw):
    r = {'id': id_, 'name': name, 'x': x, 'y': y, 'w': w, 'h': h}; r.update(kw); return r

CROPS = {   # player: (left, top, width, height) in the photo of the four boards (2000 x 1829)
    'muslim': (0, 0, 1000, 901), 'spain': (1000, 0, 1000, 901),
    'france': (0, 901, 1000, 928), 'portugal': (1000, 901, 1000, 928),
}
NAMES = {'muslim': 'Muslim', 'spain': 'Spain', 'france': 'France', 'portugal': 'Portugal'}

def row(p, ids_names, x0, step, y, w, h, **kw):
    return [bx(f'pb.{p}.{i}', n, round(x0 + k * step), y, w, h, **kw) for k, (i, n) in enumerate(ids_names)]

def square_track(p, n, x0, step, y):
    out = row(p, [(f'sq.{k}', f'Square markers: {k} VP') for k in range(1, n)], x0, step, y, 54, 58, track='square')
    out.append(bx(f'pb.{p}.sq.{n}', 'Square markers: Autowin', round(x0 + (n - 1) * step), y, 54, 58, track='square'))
    return out

def common(p, fort_y, uni_y, x1=282, x2=356, dx=533):
    return [bx(f'pb.{p}.fort.1', 'Fortress 1', x1, fort_y, 64, 74), bx(f'pb.{p}.fort.2', 'Fortress 2', x2, fort_y, 64, 74),
            bx(f'pb.{p}.dungeon', 'Dungeon', dx, fort_y, 244, 74), bx(f'pb.{p}.univ', 'University', x1, uni_y, 64, 74),
            bx(f'pb.{p}.warehouse', 'Warehouse', dx, uni_y, 244, 74)]

def home_cards(p, y, n=3):
    return [bx(f'pb.{p}.hc.{k}', f'Used Home Card {k + 1}', 125 + k * 242, y, 222, 330) for k in range(n)]

PIECE = {'vp': 46, 'garrison': 42, 'dungeon': 48, 'ruler': 44, 'northsea': 42, 'fort.1': 52, 'fort.2': 52}

def slots():
    S = {}
    p = 'muslim'
    S[p] = common(p, 120, 215) + [bx(f'pb.{p}.gibraltar', 'Gibraltar (+1 card)', 356, 215, 64, 74)]
    S[p] += row(p, [(f'home.{k}', f'Home key: {n}') for k, n in (('marrakech', 'Marrakesh'), ('fez', 'Fez'), ('tangier', 'Tangier'), ('tlemcen', 'Tlemcen'), ('algiers', 'Algiers'))], 285, 57.8, 309, 54, 74)
    S[p] += square_track(p, 7, 280, 57.6, 405)
    S[p] += [bx(f'pb.{p}.cors.0', 'Corsairs: start', 177, 495, 54, 58, track='corsairs')]
    S[p] += row(p, [(f'cors.{k}', f'Corsairs: {k} VP') for k in range(1, 13)], 235, 57.9, 495, 54, 58, track='corsairs')
    S[p] += [bx(f'pb.{p}.ruler', 'Ruler Card', 125, 285, 222, 316), bx(f'pb.{p}.vp', 'VP Markers', 861, 668, 244, 192)]
    S[p] += home_cards(p, 750)
    p = 'spain'
    S[p] = common(p, 197, 292) + [bx(f'pb.{p}.tech', 'Technologic', 356, 292, 64, 74)]
    S[p] += row(p, [(f'nasrid.{t}', f'Nasrid Resistance: Turn {t}') for t in (5, 6, 7)], 284, 57.5, 399, 54, 56)
    S[p] += square_track(p, 15, 66, 57.6, 506)
    S[p] += [bx(f'pb.{p}.ruler', 'Ruler Card', 125, 285, 222, 316), bx(f'pb.{p}.vp', 'VP Markers', 862, 668, 244, 192)]
    S[p] += home_cards(p, 745)
    p = 'france'
    S[p] = common(p, 126, 231, dx=531) + [bx(f'pb.{p}.foreign', 'Foreign Wars (−1 card): Burgundy, Brittany', 356, 231, 64, 74)]
    S[p] += [bx(f'pb.{p}.northsea', 'North Sea Trade', 372, 325, 238, 66), bx(f'pb.{p}.garrison', 'England Garrison', 583, 357, 142, 134)]
    S[p] += row(p, [(f'home.{k}', f'Home key: {n}') for k, n in (('bordeaux', 'Bordeaux'), ('orleans', 'Orleans'), ('lyon', 'Lyon'), ('marseille', 'Marseille'))], 284, 57.8, 409, 54, 74)
    S[p] += square_track(p, 8, 50, 57.7, 519)
    S[p] += [bx(f'pb.{p}.treaty.etaples', 'Treaty of Étaples 1492', 566, 494, 60, 62), bx(f'pb.{p}.treaty.barcelona', 'Treaty of Barcelona 1493', 733, 494, 62, 62),
             bx(f'pb.{p}.treaty.senlis', 'Treaty of Senlis 1493', 899, 494, 62, 62)]
    S[p] += [bx(f'pb.{p}.ruler', 'Ruler Card', 125, 284, 222, 316), bx(f'pb.{p}.vp', 'VP Markers', 861, 690, 244, 196)]
    S[p] += home_cards(p, 754)
    p = 'portugal'
    S[p] = common(p, 122, 219, x1=285, x2=360, dx=535) + [bx(f'pb.{p}.tech', 'Technologic', 360, 219, 64, 74)]
    S[p] += row(p, [(f'home.{k}', f'Home key: {n}') for k, n in (('ceuta', 'Ceuta'), ('coimbra', 'Coimbra'), ('oporto', 'Oporto'), ('lisbon', 'Lisbon'))], 282, 57.8, 321, 54, 74)
    S[p] += [bx(f'pb.{p}.foreign', 'Foreign War (−1 card, Tribal FW active)', 573, 312, 70, 74)]
    S[p] += square_track(p, 7, 278, 57.6, 417)
    S[p] += [bx(f'pb.{p}.ruler', 'Ruler Card', 125, 284, 222, 316), bx(f'pb.{p}.vp', 'VP Markers', 528, 507, 896, 62)]
    S[p] += home_cards(p, 749, 4)
    for p, lst in S.items():          # the boxes that hold several counters: a fixed counter size
        for b in lst:
            k = b['id'].split('.', 2)[2]
            if k in PIECE:
                b['piece'] = PIECE[k]
    return S

def build(repo, photo=None, debug=None):
    from PIL import Image, ImageDraw
    out_img = os.path.join(repo, 'frontend', 'castle', 'static', 'img', 'tm-boards')
    boards, S = [], slots()
    for p, (l, t, w, h) in CROPS.items():
        f = os.path.join(out_img, p + '.webp')
        if photo:
            Image.open(photo).convert('RGB').crop((l, t, l + w, t + h)).save(f, 'WEBP', quality=84, method=5)
        im = Image.open(f); w, h = im.size
        boards.append({'id': p, 'name': f'{NAMES[p]} Power Board', 'image': {'file': f'tm-boards/{p}.webp?v=1', 'w': w, 'h': h},
                       'viewBox': f'0 0 {w} {h}', 'slots': S[p]})
        if debug:
            im = im.convert('RGB'); d = ImageDraw.Draw(im)
            for b in S[p]:
                d.rectangle((b['x'] - b['w'] / 2, b['y'] - b['h'] / 2, b['x'] + b['w'] / 2, b['y'] + b['h'] / 2), outline=(255, 0, 0), width=2)
            im.save(os.path.join(debug, p + '.png'))
    fj = os.path.join(repo, 'frontend', 'castle', 'static', 'data', 'tm-board.json')
    board = json.load(open(fj))
    board['powerBoards'] = boards
    json.dump(board, open(fj, 'w'), ensure_ascii=False, separators=(',', ':'))
    return boards

if __name__ == '__main__':
    a = sys.argv[1:]
    dbg = None
    if '--debug' in a:
        i = a.index('--debug'); dbg = a[i + 1]; del a[i:i + 2]
    build(a[0], a[1] if len(a) > 1 else None, dbg)
