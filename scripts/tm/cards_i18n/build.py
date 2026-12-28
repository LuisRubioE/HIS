"""The cards in Spanish (13 to 131) and in Chinese (1 to 131): the printed English picture with its art, shield and
number kept and every word set again.

The parchment is the same picture under all of them, so it is recovered once from the 119 files (the pixels where
most of them agree) and put back wherever there was text. The words come from the site's own dictionary, so a
change there only needs this to be run again. Cards 1 to 12 in Spanish are the author's own pictures and are never touched.

  python build.py es|zh [numbers...]     needs pillow, numpy and opencv, and Node with Playwright; for zh, also
                                         CARD_FONTS=<node_modules/@fontsource> with noto-serif-sc (npm; OFL)
"""
import json, os, subprocess, sys, tempfile
from pathlib import Path
import cv2, numpy as np
from PIL import Image
from words import BANNER, CAT, FIRST, HERE, HOME, LANG, M, PLAQUE, RIBBON, ROOT, SUPPORT, TURN, html, said, words

PICS = ROOT / "frontend/castle/static/img/tm-cards"
W, H, Z = 560, 784, 560 / 407


def pictures():
    return np.stack([np.asarray(Image.open(PICS / f"TM-{i:03d}.webp").convert("RGB")).astype(np.float32) for i in range(13, 132)])


def parchment(a):
    med = np.median(a, 0)
    bad = np.zeros(med.shape[:2], "uint8"); bad[24:282, 28:376] = 1
    b3 = bad[..., None] > 0
    sm = cv2.GaussianBlur(cv2.inpaint(np.clip(med, 0, 255).astype("uint8"), bad, 9, cv2.INPAINT_TELEA).astype(np.float32), (0, 0), 6)
    for tol in (30, 20, 14, 12):
        w = (np.abs(a - sm).max(-1) < tol)[..., None]; k = w.sum(0)
        est = np.where(k > 5, (a * w).sum(0) / np.maximum(k, 1), sm)
        if tol == 12:
            break
        o = (k > 5).astype(np.float32); g = cv2.GaussianBlur(o[..., 0], (0, 0), 5)[..., None]
        sm = np.where(b3 & (g > .05), cv2.GaussianBlur(est * o, (0, 0), 5) / np.maximum(g, 1e-3), sm)
    return np.where(b3, est, med)


def cut(n, pic, bg):
    """The first blank row under the art, above the printed title."""
    if str(n) in M["cut"]:
        return M["cut"][str(n)]
    d = (np.abs(pic - bg).max(-1) > 38)[:, 34:372].sum(1)
    return next(y for y in range(140, 345) if d[y] == 0)


def smooth_fill(p, y0, y1, x0, x1, pad):
    """Fill a printed strip's text with the colours to its left and right, row by row."""
    l = np.median(p[y0:y1, x0 - pad:x0], 1); r = np.median(p[y0:y1, x1:x1 + pad], 1)
    t = np.linspace(0, 1, x1 - x0)[None, :, None]
    p[y0:y1, x0:x1] = l[:, None] * (1 - t) + r[:, None] * t


def home(n, bg):
    """Cards 1 to 12: the words of the caption, of the coloured strip and under it taken off."""
    src = np.asarray(Image.open(PICS / f"TM-{n:03d}.webp").convert("RGB")).astype(np.float32); out = src.copy()
    y = HOME[n]
    out[8:46, 211:384] = bg[8:46, 211:384]
    out[y + 47:548, 22:386] = bg[y + 47:548, 22:386]
    for x0, x1 in ((48, 197), (206, 356)) if n == 5 else ((48, 356),):          # Tanto Monta: half gold, half red
        smooth_fill(out, y + 6, y + 40, x0, x1, 4)
    if n in RIBBON:
        pennant(out, src, bg, 33, 85)
    return Image.fromarray(np.clip(out, 0, 255).astype("uint8")).resize((W, H), Image.LANCZOS), y + 47, y, None


def pennant(out, src, bg, x0, x1):
    out[100:192, 24:x0] = bg[100:192, 24:x0]
    flag = np.median(src[100:108, 38:42], (0, 1)) / np.median(bg[100:108, 38:42], (0, 1))
    for y in range(104, 192):
        tip = 180 + 11
        for x in range(x0, x1):
            if y < 181 or abs(x - (x0 + x1) / 2) * 10 / ((x1 - x0) / 2) > y - 180:
                if (np.abs(src[y, x] - bg[y, x]).max() > 6) and not (y < 112 and src[y, x, 0] - src[y, x, 2] > 40):
                    out[y, x] = bg[y, x] * flag


def base(n, a, bg):
    if n in HOME:
        return home(n, bg)
    src = a[n - 13]; out = bg.copy(); c = cut(n, src, bg); strip_at = None
    kind = CAT[n]["type"] if n in CAT else "event"
    out[:c, :] = src[:c, :]
    if kind in BANNER:
        # the strip is not printed at the same place on every card: its right end says how far it goes
        strip = np.abs(src[60:78] - bg[60:78]).max(-1).mean(0) > 60
        end = next(x for x in range(384, 340, -1) if strip[x]) + 1
        bar = next(y for y in range(38, 56) if (np.abs(src[y, 240:340] - bg[y, 240:340]).max(-1) > 70).mean() > .9)
        out[24:bar, 222:end] = bg[24:bar, 222:end]; out[24:bar - 5, end:384] = bg[24:bar - 5, end:384]
        low = bar + 36
        smooth_fill(out, bar + 5, low - 1, 160 if kind != "cp" else 180, end - 4, 3)
        strip_at = [round(end * Z), round((bar + 5) * Z), round(low * Z)]
    else:
        ink = (np.abs(src[:, 222:300] - bg[:, 222:300]).max(-1) > 24).mean(1)
        art = next((y for y in range(34, 70) if (ink[y:y + 12] > .5).all()), 48)
        out[24:min(art, 47), 222:380] = bg[24:min(art, 47), 222:380]
    if n in RIBBON:
        # the grey pennant under the shield: its own colour again, without the words
        x0, x1 = 37, 91 if n != 130 else 87
        if n in (64, 65):
            x0 = 33
        pennant(out, src, bg, x0, x1)
    top = None
    if n in PLAQUE:
        s16 = a[3]; c16 = cut(16, s16, bg); y16 = plaque_top(s16, bg, c16)
        p = s16[y16:y16 + 49, 30:375].copy(); q = p.copy()
        smooth_fill(q, 3, 46, 36, 306, 5)
        out[c:c + 60, :] = bg[c:c + 60, :]
        top = plaque_top(src, bg, c); out[top:top + 49, 30:375] = q
    im = Image.fromarray(np.clip(out, 0, 255).astype("uint8")).resize((W, H), Image.LANCZOS)
    return im, c, top, strip_at


def plaque_top(pic, bg, c):
    return next(y for y in range(c - 2, 345) if (np.abs(pic[y, 40:360] - bg[y, 40:360]).max(-1) > 90).mean() > .6)


def main():
    want = [int(x) for x in sys.argv[1:] if x.isdigit()] or list(range(FIRST, 132))
    a = pictures(); bg = parchment(a)
    tmp = Path(tempfile.mkdtemp(prefix="tm-cards-")); jobs = []
    for n in want:
        im, c, top, strip_at = base(n, a, bg); im.save(tmp / f"{n}.png")
        kind = CAT[n]["type"] if n in CAT else "event"; turn = CAT[n]["available_from_turn"] if n in CAT else 1
        jobs.append({"n": n, "kind": kind, "cut": round(c * Z), "plaque": top and [round(top * Z), round((top + 49) * Z)],
                     "banner": BANNER.get(kind, ""), "ribbon": n in RIBBON and SUPPORT.format(RIBBON[n]), "home": n in HOME and n, "strip": strip_at,
                     "caption": M["caption"].get(str(n)) or (f"<b>{TURN.format(turn)}</b>" if turn > 1 else ""),
                     "title": M["title"].get(str(n)) or said(CAT[n]["name"]), "body": html(n)})
    (tmp / "jobs.json").write_text(json.dumps(jobs, ensure_ascii=False))
    subprocess.run(["node", str(HERE / "render.js"), str(tmp), str(ROOT / "frontend/static/fonts"), LANG, os.environ.get("CARD_FONTS", "")], check=True)
    for n in want:
        Image.open(tmp / f"{n}.out.png").convert("RGB").save(PICS / LANG / f"TM-{n:03d}.webp", quality=86, method=6)
    if LANG == "zh":
        f = HERE / "made_zh.json"; made = json.loads(f.read_text()) if f.exists() else {}
        made.update({str(n): words(n) for n in want}); f.write_text(json.dumps(dict(sorted(made.items(), key=lambda x: int(x[0]))), indent=0) + "\n")
    print(len(want), "cards", tmp)


if __name__ == "__main__":
    main()
