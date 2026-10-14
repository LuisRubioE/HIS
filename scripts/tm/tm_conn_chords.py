import sys, json
from PIL import Image, ImageDraw, ImageFont
Image.MAX_IMAGE_PIXELS = None
img, conn, out = sys.argv[1:4]
im = Image.open(img).convert('RGB'); d = ImageDraw.Draw(im, 'RGBA')
D = json.load(open(conn)); sp = D['spaces']
F = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 30)
for k, c in enumerate(D['connections']):
    a, b = sp[c['a']], sp[c['b']]
    col = (0, 190, 255, 230) if c['kind'] == 'road' else (255, 0, 200, 230)
    d.line([(a['x'], a['y']), (b['x'], b['y'])], fill=col, width=7)
    mx, my = (a['x'] + b['x']) / 2, (a['y'] + b['y']) / 2
    d.text((mx + 6, my - 16), str(k), font=F, fill=col[:3], stroke_width=4, stroke_fill=(255, 255, 255))
for n, s in sp.items():
    d.ellipse([s['x'] - 9, s['y'] - 9, s['x'] + 9, s['y'] + 9], fill=(255, 230, 0), outline=(0, 0, 0), width=2)
tiles = {'1': (450, 80, 1850, 1300), '2': (1650, 80, 3050, 1300), '3': (2850, 0, 4250, 1250),
         '4': (4100, 300, 5500, 1500), '5': (0, 1250, 1400, 2700), '6': (1250, 1250, 2650, 2450),
         '7': (2550, 1100, 3950, 2600), '8': (3800, 1300, 5200, 2700), '9': (1450, 2600, 2600, 3649)}
for k, box in tiles.items():
    t = im.crop(box); t = t.resize((int(t.width * 0.62), int(t.height * 0.62)), Image.LANCZOS)
    t.save(f'{out}_{k}.jpg', quality=86)
