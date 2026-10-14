import sys, json, math
from PIL import Image, ImageDraw, ImageFont
Image.MAX_IMAGE_PIXELS = None
img, conn, paths, kind, out = sys.argv[1:6]
im = Image.open(img).convert('RGB')
d = json.load(open(conn)); P = json.load(open(paths))
sp = d['spaces']
sel = [p for p in P if p['kind'] == kind]
F = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 15)
T = 300; cols = 5; per = 20
for s0 in range(0, len(sel), per):
    chunk = sel[s0:s0 + per]
    rows = (len(chunk) + cols - 1) // cols
    sheet = Image.new('RGB', (cols * T, rows * (T + 22)), 'white'); sd = ImageDraw.Draw(sheet)
    for k, p in enumerate(chunk):
        a, b = sp[p['a']], sp[p['b']]
        cx, cy = (a['x'] + b['x']) / 2, (a['y'] + b['y']) / 2
        half = max(abs(a['x'] - b['x']), abs(a['y'] - b['y'])) / 2 + 110
        box = (int(cx - half), int(cy - half), int(cx + half), int(cy + half))
        c = im.crop(box); dc = ImageDraw.Draw(c)
        sc = c.width / T
        dc.line([(x - box[0], y - box[1]) for x, y in p['path']], fill=(255, 0, 255), width=max(2, int(3 * sc)))
        for n in (p['a'], p['b']):
            s = sp[n]; r = s['r'] + 6
            dc.ellipse([s['x'] - box[0] - r, s['y'] - box[1] - r, s['x'] - box[0] + r, s['y'] - box[1] + r], outline=(0, 230, 0), width=max(2, int(3 * sc)))
        c = c.resize((T, T))
        x0, y0 = (k % cols) * T, (k // cols) * (T + 22)
        sheet.paste(c, (x0, y0))
        sd.text((x0 + 3, y0 + T + 2), f"{s0 + k} {p['a'][:12]}–{p['b'][:12]}", font=F, fill='black')
    sheet.save(f'{out}_{kind}_{s0 // per}.jpg', quality=82)
    print(f'{out}_{kind}_{s0 // per}.jpg', len(chunk))
