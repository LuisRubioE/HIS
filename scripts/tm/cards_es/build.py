"""Cards 13 to 131 in Spanish: the printed English picture with its art, shield and number kept and every word set again.

The parchment is the same picture under all of them, so it is recovered once from the 119 files (the pixels where
most of them agree) and put back wherever there was text. The words come from the site's own Spanish dictionary, so a
change there only needs this to be run again. Cards 1 to 12 are the author's own pictures and are never touched.

  python build.py [numbers...]     needs pillow, numpy and opencv, and Node with Playwright
"""
import json, re, subprocess, sys, tempfile
from pathlib import Path
import cv2, numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PICS = ROOT / "frontend/castle/static/img/tm-cards"
W, H, Z = 560, 784, 560 / 407
M = json.loads((HERE / "marks.json").read_text())
CAT = {int(c["card_natural_id"][3:]): c for c in json.loads((ROOT / "backend/app/castle/games/tm/catalog.json").read_text())}
DIC = {}
for f in ("castle", "tm", "cards-tm"):
    DIC.update(json.loads((ROOT / f"frontend/static/i18n/es/{f}.json").read_text()))
BANNER = {"mandatory": "OBLIGATORIO", "combat": "COMBATE", "response": "RESPUESTA", "cp": "SIN EVENTO"}
PLAQUE = (16, 17, 24, 129)
RIBBON = {63: 7, 64: 8, 65: 7, 74: 4, 130: 5}


def es(s):
    return DIC.get(s) or DIC.get(re.sub(r"\s+", " ", s).strip())


def paragraphs(n):
    """The Spanish text, a list of paragraphs; fails on any line the dictionary lacks."""
    if str(n) in M["text"]:
        return M["text"][str(n)]
    out = []
    for p in re.split(r"\n\s*\n", CAT[n]["description"]):
        p = p.strip()
        if not p or re.match(r"\*\d ?CP", p):
            continue
        for q in [p] if es(p) and not re.search(r"\n\s*\*", p) else p.split("\n"):
            if re.match(r"\s*\*\d ?CP", q):
                continue
            t = es(q.strip())
            assert t, (n, q)
            out.append(t)
    return out


def html(n):
    out = []
    for p in paragraphs(n):
        if p.strip(" .").upper() in ("O", "O BIEN"):
            out.append("<p class='or'>-O-</p>"); continue
        p = re.sub(r"\s*O BIEN, (\w)", lambda m: "\n-O-\n" + m[1].upper(), p)
        for q in p.split("\n"):
            if q == "-O-":
                out.append("<p class='or'>-O-</p>"); continue
            red = re.match(r"(Retír|Retira este evento|Obligatoria a más|Vuelve a comprobar|El jugador cristiano que controla al papa)", q)
            if re.search(r"\w$", q) and not re.match(r"(Carisma|Administración|Afinidad)", q):
                q += "."
            if red:
                out.append(f"<p class='red'>{q.rstrip('.')}</p>"); continue
            for b in M["breaks"].get(str(n), []):
                assert b in q or any(b in x for x in paragraphs(n)), (n, b)
                q = re.sub(r"\s*" + re.escape(b), "\n" + b, q) if b in q and not q.startswith(b) else q
            for i in M["italic"].get(str(n), []):
                q = q.replace(i, f"<i>{i}</i>")
            q = re.sub(r"^((Afinidad|Carisma|Administración|Hitos \w+|Nota):)", r"<b>\1</b>", q)
            if n in (16, 17, 24):
                q = q.replace("guerra exterior", "<b>guerra exterior</b>")
            if re.match(r"<b>(Carisma|Administración)", q):
                q = q.rstrip(";.")
            if q == "Debe jugarse por sus PA.":
                q = f"<i>{q}</i>"
            out += [f"<p>{x}</p>" for x in q.split("\n")]
    s = re.sub(r"(\d|=) (?=PA|PV|\d|LdC)", lambda m: m[1] + "\u00a0", "".join(out))
    for i in M["italic"].get(str(n), []):
        assert f"<i>{i}</i>" in s, (n, i)
    return s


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


def base(n, a, bg):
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
        out[100:192, 24:x0] = bg[100:192, 24:x0]
        flag = np.median(src[100:108, 38:42], (0, 1)) / np.median(bg[100:108, 38:42], (0, 1))
        for y in range(104, 192):
            tip = 180 + 11
            for x in range(x0, x1):
                if y < 181 or abs(x - (x0 + x1) / 2) * 10 / ((x1 - x0) / 2) > y - 180:
                    if (np.abs(src[y, x] - bg[y, x]).max() > 6) and not (y < 112 and src[y, x, 0] - src[y, x, 2] > 40):
                        out[y, x] = bg[y, x] * flag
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
    want = [int(x) for x in sys.argv[1:]] or list(range(13, 132))
    a = pictures(); bg = parchment(a)
    tmp = Path(tempfile.mkdtemp(prefix="tm-cards-")); jobs = []
    for n in want:
        im, c, top, strip_at = base(n, a, bg); im.save(tmp / f"{n}.png")
        kind = CAT[n]["type"] if n in CAT else "event"; turn = CAT[n]["available_from_turn"] if n in CAT else 1
        jobs.append({"n": n, "kind": kind, "cut": round(c * Z), "plaque": top and [round(top * Z), round((top + 49) * Z)],
                     "banner": BANNER.get(kind, ""), "ribbon": RIBBON.get(n), "strip": strip_at,
                     "caption": M["caption"].get(str(n)) or (f"<b>Turno {turn}</b>" if turn > 1 else ""),
                     "title": M["title"].get(str(n)) or es(CAT[n]["name"]), "body": html(n)})
    (tmp / "jobs.json").write_text(json.dumps(jobs, ensure_ascii=False))
    subprocess.run(["node", str(HERE / "render.js"), str(tmp), str(ROOT / "frontend/static/fonts")], check=True)
    for n in want:
        Image.open(tmp / f"{n}.out.png").convert("RGB").save(PICS / "es" / f"TM-{n:03d}.webp", quality=86, method=6)
    print(len(want), "cards", tmp)


if __name__ == "__main__":
    main()
