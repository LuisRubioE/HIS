#!/usr/bin/env python3
"""The 1 VP Cartography counters of the Exploration Map (rules 16.6), one per
Ocean Zone (the module has no art for them): drawn on the 1 VP counter of
Portuguese Settlements, with the zone in the band.

    python -I scripts/tm/tm_cart_art.py      (writes img/tm/piece_cart_ocean_*.webp)"""
import os
from PIL import Image, ImageDraw, ImageFont, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..'))
R = os.path.join(REPO, 'frontend', 'castle', 'static', 'img', 'tm')
F = os.path.join(REPO, 'scripts', 'pip', 'aid', 'fonts', 'spectral-latin-600-normal.woff')
ZONES = ['1', '2', '3', '4', '5', '6', '7', '8', 'A', 'B']


def make():
    base = Image.open(os.path.join(R, 'piece_vp_settlements_p.webp')).convert('RGBA').resize((160, 160), Image.LANCZOS)
    for z in ZONES:
        im = base.copy(); d = ImageDraw.Draw(im)
        d.rounded_rectangle([0, 99, 159, 159], radius=10, fill=(145, 86, 113, 255))
        d.rectangle([0, 99, 159, 125], fill=(145, 86, 113, 255))
        for txt, size, y in ((f'Zone {z}', 27, 116), ('Cartography', 21, 143)):
            f = ImageFont.truetype(F, size)
            w = d.textlength(txt, font=f)
            sh = Image.new('RGBA', im.size, (0, 0, 0, 0))
            ImageDraw.Draw(sh).text(((160 - w) / 2 + 1, y + 1), txt, font=f, fill=(40, 10, 25, 170), anchor='lm')
            im = Image.alpha_composite(im, sh.filter(ImageFilter.GaussianBlur(1)))
            d = ImageDraw.Draw(im); d.text(((160 - w) / 2, y), txt, font=f, fill=(255, 248, 252, 255), anchor='lm')
        im.save(os.path.join(R, f'piece_cart_ocean_{z}.webp'), 'WEBP', quality=88, method=6)


if __name__ == '__main__':
    make()
