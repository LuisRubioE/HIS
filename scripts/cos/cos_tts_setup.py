"""Castles of Sand: the 1110 opening set-up of the boards, read from the
designer's Tabletop Simulator save.

usage: python -I cos_tts_setup.py <TTS save .json> <image cache dir> <repo root> [unmatched.png]

Every token and tile lying on the map, on a faction board or on the Agreement
Board in the save is turned into a catalogue piece (cos-board.json "pieces")
at the same point of the same board, and written to
backend/app/castle/games/cos/setup_1110_tts.json, which set_up_1110 places.
Pieces off the boards (the cards in front of each player with their units and
econ, the bags, the supply) are counted and left out.

How a TTS object is read
- The map and the Agreement Board are Custom_Tokens: TTS draws a token with
  the area TOKEN_AREA x scale², in the picture's proportions (fitted on the map
  and on the bonus markers of the Agreement Board). The faction
  boards are Custom_PDFs, PDF_W x scale wide (fitted on the VP markers of five
  boards, 18 Dec 2026). At rotation 180 a picture is upright for the player at
  -z: its top towards +z, its left towards -x.
- A piece is known by its picture: each picture of the save is downloaded (to
  the cache dir) and compared with the catalogue pictures, small and blurred
  (mean square difference under MATCH). A few pictures the catalogue draws
  instead of showing (control flags, religion markers, Italian Quarters) are
  known by their address (KNOWN_BY_HASH).
- A Custom_Token_Stack / Custom_Tile_Stack is "Number" copies of one piece:
  they are fanned a little so that all show.
- A unit or noble counter (groups a1, b1, b2, c1, militia) is one physical
  counter and is placed once (militia: every copy the save has, the sheets'
  copies being the cap; cos-caps.json counts them). The sheets repeat some counters, and the module
  draws all the copies with one picture: when the save has a picture more than
  once, the next copy takes a look-alike counter of the catalogue (one the
  module has no picture of, so a repeat, not another counter), if one is left.
  Stack markers: at most 8 of each on these boards (the 9th tags its noble).
"""
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cos_copies import NOBLES, REPEATS  # noqa: E402

Image.MAX_IMAGE_PIXELS = None

TOKEN_AREA = 14.14  # table units², a Custom_Token of scale 1
PDF_W = 3.91        # table units per unit of scale, Custom_PDF
MATCH = 0.002       # catalogue picture: mean square difference at 32 x 32
LOOKALIKE = 0.012   # a repeat of the same counter on the sheets, at 32 x 32
UNIT_GROUPS = ("a1", "b1", "b2", "c1", "militia")
STACK_CAP = 8       # on the map and the power boards; the 9th is on a Noble board
# Not read from the save: 20 of each a player, and the religion markers up to the WIN
# box of the Religious VP track (Daniel Hartsig, 24 Dec 2026; no cap for the minor religions)
TOKEN_CAPS = {"depletion": 120, "devastation": 120, "unrest": 120, "rel-armenian": 35, "rel-latin": 35,
              "rel-orthodox": 85, "rel-shia": 55, "rel-sunni": 85}

# Pictures of the module the catalogue draws rather than shows (TTS folder
# "Archive/02 Factions": "<power> Flag", "Religions", "<city> Quarter Token").
# A piece the catalogue does not know is written all the same: set_up_1110 leaves it out.
KNOWN_BY_HASH = {   # the first 16 hex digits of sha1(picture address) -> catalogue piece
    "b7aab07df0c0307d": "ctl-antioch", "c63a6c7a4c0ba3ec": "ctl-byzantium", "fa3fad24de41feb4": "ctl-fatimids",
    "c63322ab58bf9a18": "ctl-jerusalem", "907cae560a2ac055": "ctl-artoquids", "9b6616a44850d8f8": "ctl-seljuk",
    "a12bbb8f85618c68": "ctl-danishmends", "d5a9dee99a500542": "ctl-independent",
    "56993b2cb417ec50": "ctl-hospitallers", "4d01487397297033": "ctl-templars", "e4b5bdf48b049f3c": "ctl-nizari",
    "166361e2a0e8f91e": "ctl-venice", "b7f0ae706c7c8c36": "ctl-genoa", "1ec262c61f5162ad": "ctl-pisa",
    # the minor powers' flags: no catalogue piece yet
    "06087749fb3acd8c": "ctl-aleppo", "b884cadb69f59d9f": "ctl-damascus", "e3fdd2bf55e0fc8e": "ctl-edessa",
    "244d6ecd7dd8bce2": "ctl-hethumids", "c52eab05e29c89ee": "ctl-mosul", "8ec843bf584cf8a8": "ctl-rubenids",
    "ed1cddb5d022f294": "ctl-tripoli", "e4a38359611e49bc": "ctl-vasilids",
    # religion markers
    "28c8d86646503375": "rel-sunni", "f82abe075bdc07f7": "rel-shia", "c21f913714dea149": "rel-armenian",
    "ee92dc505b419bde": "rel-latin", "b7722eadc85eba7b": "rel-orthodox",
    # Italian Quarters
    "7b4b5c22fa2ff9f8": "iq-genoa", "d04b8982c8e3f116": "iq-pisa", "1b86fb71da7b2cec": "iq-venice",
}
# Pieces of the save that set_up_1110 places itself, the save being wrong:
# the save has the Sunni fervor marker in the Shia row and the Shia one in the
# Sunni row (the boxes are right: Shia 3rd, Sunni 2nd).
LEAVE_OUT = {"fervor-christian", "fervor-shia", "fervor-sunni"}

PIECE_KINDS = ("Custom_Token", "Custom_Tile", "Custom_Token_Stack", "Custom_Tile_Stack")


def key_of(url):
    return hashlib.sha1(url.encode()).hexdigest()[:16]


def fetch(url, cache):
    path = os.path.join(cache, key_of(url))
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        subprocess.run(["curl", "-sS", "-L", "--max-time", "120", "-o", path, url], check=True)
    return path


def desc(path, n=32, mode="RGB"):
    im = Image.open(path).convert("RGBA")
    bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
    bg.alpha_composite(im)
    return np.asarray(bg.convert(mode).resize((n, n), Image.BILINEAR), dtype=np.float32) / 255


def _region(a, b, box, shift=6):
    """Mean difference of one region of two pictures, the second shifted up to
    ``shift`` pixels to fit best (the sheets are not cut alike)."""
    x0, y0, x1, y1 = box
    bp = np.pad(b, shift, mode="edge")
    t = a[y0:y1, x0:x1]
    return min(float(np.abs(t - bp[y0 + shift + dy:y1 + shift + dy, x0 + shift + dx:x1 + shift + dx]).mean())
               for dy in range(-shift, shift + 1) for dx in range(-shift, shift + 1))


# The marks of a unit counter (120 x 120): its religion sign and letter at the
# top, the letters of its kind down the left side. Two copies of one counter
# differ there by less than these (measured on the sheets' repeats).
MARKS = (((45, 0, 85, 30), 0.065), ((85, 0, 120, 30), 0.05), ((0, 30, 30, 75), 0.05), ((0, 75, 30, 120), 0.05))


def same_marks(a, b):
    return all(_region(a, b, box) < lim for box, lim in MARKS)


def token_w(board):
    """The width of a Custom_Token of scale 1 showing this board."""
    return math.sqrt(TOKEN_AREA * board["w"] / board["h"])


def frame(o, w_per_scale, wb, hb):
    """An image object as a board: its centre, its direction vectors and its
    size on the table (w_per_scale: its width for a scale of 1)."""
    t = o["Transform"]
    a = math.radians(180 - t["rotY"])
    wt = w_per_scale * t["scaleX"]
    return {"x": t["posX"], "z": t["posZ"], "y": t["posY"], "r": (math.cos(a), math.sin(a)),
            "d": (math.sin(a), -math.cos(a)), "wt": wt, "ht": wt * hb / wb, "wb": wb, "hb": hb}


def on_board(fr, x, z):
    dx, dz = x - fr["x"], z - fr["z"]
    a = dx * fr["r"][0] + dz * fr["r"][1]
    b = dx * fr["d"][0] + dz * fr["d"][1]
    return (a / fr["wt"] + 0.5) * fr["wb"], (b / fr["ht"] + 0.5) * fr["hb"]


def main():
    save_path, cache, repo = sys.argv[1:4]
    sheet = sys.argv[4] if len(sys.argv) > 4 else None
    os.makedirs(cache, exist_ok=True)
    defn = json.load(open(os.path.join(repo, "frontend/castle/static/data/cos-board.json"), encoding="utf-8"))
    cat, boards = defn["pieces"], defn["boards"]
    group = {p: g["id"] for g in defn["groups"] for p in g["p"]}
    img = os.path.join(repo, "frontend/castle/static/img")
    objs = json.load(open(save_path, encoding="utf-8"))["ObjectStates"]

    # ── the boards ──
    frames = {}
    tokens = [o for o in objs if o["Name"] == "Custom_Token"]
    mp = max(tokens, key=lambda o: o["Transform"]["scaleX"])
    frames["map"] = frame(mp, token_w(boards["map"]), boards["map"]["w"], boards["map"]["h"])
    trade_ref = desc(os.path.join(img, boards["trade"]["image"]["full"]), 24)
    best = None
    for o in tokens:
        if o["Transform"]["scaleX"] < 2 or o is mp:
            continue
        p = fetch(o["CustomImage"]["ImageURL"], cache)
        w, h = Image.open(p).size
        if abs(w / h - boards["trade"]["w"] / boards["trade"]["h"]) > 0.05:
            continue
        e = float(((desc(p, 24) - trade_ref) ** 2).mean())
        if best is None or e < best[0]:
            best = (e, o)
    assert best and best[0] < 0.01, "no Agreement Board in the save"
    frames["trade"] = frame(best[1], token_w(boards["trade"]), boards["trade"]["w"], boards["trade"]["h"])
    powers = [k for k in boards if k not in ("map", "trade")]
    refs = {k: desc(os.path.join(img, boards[k]["image"]["full"]), 24) for k in powers}
    for o in objs:
        if o["Name"] != "Custom_PDF":
            continue
        p = fetch(o["CustomPDF"]["PDFUrl"], cache)
        with tempfile.TemporaryDirectory() as td:
            subprocess.run(["pdftoppm", "-cropbox", "-r", "20", "-f", "1", "-l", "1", "-png", p,
                            os.path.join(td, "b")], check=True)
            page = [os.path.join(td, f) for f in os.listdir(td)][0]
            d = desc(page, 24)
        k = min(powers, key=lambda k: float(((d - refs[k]) ** 2).mean()))
        assert k not in frames, f"two boards look like {k}"
        frames[k] = frame(o, PDF_W, boards[k]["w"], boards[k]["h"])
    assert set(frames) == set(boards), f"boards not found: {set(boards) - set(frames)}"

    # ── the catalogue pictures ──
    faces, F = [], []
    for pid, pc in cat.items():
        for i, f in enumerate(pc.get("f") or []):
            faces.append((pid, i))
            F.append(desc(os.path.join(img, "cos", "p", f)))
    F = np.stack(F)
    face_index = {fc: i for i, fc in enumerate(faces)}
    memo = {}

    def identify(url):
        """(piece, face, error, small picture) of a TTS picture, piece None if unknown."""
        if url in memo:
            return memo[url]
        k = key_of(url)
        p = fetch(url, cache)
        try:
            im = Image.open(p)
            big = max(im.size) > 800
        except Exception:
            memo[url] = (None, 0, 9.0, None)
            return memo[url]
        if k in KNOWN_BY_HASH:
            memo[url] = (KNOWN_BY_HASH[k], 0, 0.0, None)
            return memo[url]
        if big:
            memo[url] = (None, 0, 9.0, None)
            return memo[url]
        d = desc(p)
        err = ((F - d) ** 2).mean(axis=(1, 2, 3))
        i = int(np.argmin(err))
        pid, f = faces[i]
        memo[url] = (pid if err[i] < MATCH else None, f, float(err[i]), d)
        return memo[url]

    # ── the pieces on the boards ──
    order = sorted(frames, key=lambda b: -frames[b]["y"])        # the highest board first
    found, unknown, off = [], Counter(), Counter()
    for o in objs:
        if o["Name"] not in PIECE_KINDS:
            continue
        t = o["Transform"]
        if any(abs(t["posX"] - fr["x"]) < 1e-6 and abs(t["posZ"] - fr["z"]) < 1e-6 for fr in frames.values()):
            continue                                              # a board itself
        ci = o["CustomImage"]
        flipped = abs(((t["rotZ"] + 180) % 360) - 180) > 90
        url = ci["ImageSecondaryURL"] if flipped and ci.get("ImageSecondaryURL") else ci["ImageURL"]
        where = None
        for b in order:
            fr = frames[b]
            if not fr["y"] - 0.4 < t["posY"] < fr["y"] + 2.6:
                continue
            u, v = on_board(fr, t["posX"], t["posZ"])
            if -2 <= u <= fr["wb"] + 2 and -2 <= v <= fr["hb"] + 2:
                where = (b, u, v)
                break
        n = int(o.get("Number") or 1)
        pid, f, e, _ = identify(url)
        if where is None:
            off[pid or "?"] += n
            continue
        if pid is None:
            unknown[(url, where[0])] += n
            continue
        if pid in LEAVE_OUT:
            continue
        b, u, v = where
        if not cat.get(pid, {}).get("f") and f:
            f = 0
        found.append({"p": pid, "b": b, "x": u, "y": v, "f": f, "n": n, "h": t["posY"], "url": url,
                      "stack": o["Name"].endswith("_Stack")})

    # ── one counter once; stack markers at most 8 ──
    used = Counter()
    lookalike_memo = {}

    # The counters the module has a picture of: each is a counter of its own.
    # The catalogue's other counters are the sheets' repeats (A1-020 and A1-021
    # are two copies of one knight; the module draws both with one picture).
    # And how many copies of each the save has, on the table and in its bags
    # (an infinite bag's piece counted once).
    module_ids, copies = set(), Counter()

    def walk(o):
        if o["Name"] in ("Deck", "Card", "DeckCustom", "CardCustom"):
            return
        if o["Name"] in PIECE_KINDS:
            for k in ("ImageURL", "ImageSecondaryURL"):
                if o["CustomImage"].get(k):
                    pid = identify(o["CustomImage"][k])[0]
                    if pid:
                        module_ids.add(pid)
                        if k == "ImageURL":
                            copies[pid] += int(o.get("Number") or 1)
        for c in o.get("ContainedObjects") or []:
            walk(c)
    for o in objs:
        walk(o)

    def lookalikes(url, pid):
        """The repeats of a counter: catalogue counters of its group that look
        like its picture and that the module has no picture of."""
        if (url, pid) in lookalike_memo:
            return lookalike_memo[(url, pid)]
        d = identify(url)[3]
        grey = desc(fetch(url, cache), 120, "L")
        g = group[pid]
        out = []
        for q in (p for gg in defn["groups"] if gg["id"] == g for p in gg["p"]):
            if q == pid or q in module_ids:
                continue
            e = float(((F[face_index[(q, 0)]] - d) ** 2).mean())
            if e < LOOKALIKE and same_marks(grey, desc(os.path.join(img, "cos", "p", cat[q]["f"][0]), 120, "L")):
                out.append((e, q))
        like = sorted((q for _, q in sorted(out)), key=lambda q: q.startswith(pid + "-"))   # the sheets' own first
        like += [q for q in REPEATS.get(pid, []) if q not in like]       # those the likeness misses, told by eye
        lookalike_memo[(url, pid)] = [q for q in like if q not in NOBLES]
        return lookalike_memo[(url, pid)]

    pieces, dropped, swapped, dropped_at = [], Counter(), [], []
    # copies inside TTS stacks first, then single tokens, those on the map
    # first: a stack marker over 8 is a single one on a faction board (the
    # module keeps one above the Titles box, for the noble's card)
    for m in sorted(found, key=lambda m: (not m["stack"], m["b"] not in ("map", "trade"), m["h"])):
        s = cat[m["p"]]["s"] if m["p"] in cat else 16
        step = max(2.0, s * 0.12)
        for k in range(m["n"]):
            pid = m["p"]
            g = group.get(pid)
            if g == "militia":
                pass        # the sheets' copies are the cap: all are placed (Daniel Hartsig, 18 Dec 2026)
            elif g in UNIT_GROUPS and used[pid] >= 1:
                alt = next((q for q in lookalikes(m["url"], pid) if not used[q]), None)
                if alt is None:
                    dropped[pid] += 1
                    continue
                swapped.append((pid, alt, m["b"]))
                pid = alt
            elif g == "stacks" and used[pid] >= STACK_CAP:
                dropped[pid] += 1
                dropped_at.append((pid, m["b"], round(m["x"]), round(m["y"])))
                continue
            used[pid] += 1
            bw, bh = boards[m["b"]]["w"], boards[m["b"]]["h"]
            pieces.append({"p": pid, "b": m["b"],
                           "x": round(min(max(m["x"] + k * step, 0.0), bw), 1),
                           "y": round(min(max(m["y"] + k * step, 0.0), bh), 1),
                           "f": m["f"], "_h": m["h"] + k * 0.01})
    # a religion marker over the same religion printed on the map says nothing: Usak had one,
    # taken off by the author (Daniel Hartsig, 31 Dec 2026)
    printed = [(l["blk"][0] + 18.15, l["blk"][1], "rel-" + l["ctl"][1])
               for l in defn["locations"] if l.get("blk") and l.get("ctl")]
    pieces = [m for m in pieces if not (m["b"] == "map" and any(
        m["p"] == rel and math.hypot(m["x"] - x, m["y"] - y) < 11 for x, y, rel in printed))]
    pieces.sort(key=lambda m: m["_h"])                             # drawing order: the lowest first
    for m in pieces:
        del m["_h"]

    out = os.path.join(repo, "backend/app/castle/games/cos/setup_1110_tts.json")
    with open(out, "w", encoding="utf-8") as fh:
        fh.write('{"source": %s,\n "pieces": [\n' % json.dumps(os.path.basename(save_path)))
        fh.write(",\n".join("  " + json.dumps(m, separators=(",", ":")) for m in pieces))
        fh.write("\n]}\n")

    # the copies of each counter in the save, for the caps of the pieces
    caps = {"militia": {p: copies[p] for p in sorted(copies) if group.get(p) == "militia"},
            "tokens": TOKEN_CAPS,
            "units_seen": {p: copies[p] for p in sorted(copies)
                           if group.get(p) in UNIT_GROUPS and group.get(p) != "militia" and copies[p] > 1}}
    with open(os.path.join(repo, "frontend/castle/static/data/cos-caps.json"), "w", encoding="utf-8") as fh:
        json.dump(caps, fh, indent=1, sort_keys=True)
        fh.write("\n")

    by_board = Counter(m["b"] for m in pieces)
    print("placed", len(pieces), dict(sorted(by_board.items())))
    missing = Counter(m["p"] for m in pieces if m["p"] not in cat)
    if missing:
        print("not in the catalogue (left out by set_up_1110):", dict(missing))
    if swapped:
        print("look-alike counters for repeated pictures:", len(swapped))
        for a, b, where in swapped:
            print(f"  {a} -> {b} ({where})")
    if dropped:
        print("left out, no counter left:", dict(sorted(dropped.items())))
        for pid, b, x, y in dropped_at:
            print(f"  stack marker {pid} over {STACK_CAP}: the single one on {b} at ({x}, {y})")
    if unknown:
        print("unknown pictures on the boards:")
        for (url, b), n in sorted(unknown.items(), key=lambda kv: kv[0][1]):
            print(f"  {b:10} x{n:<3} {key_of(url)} {url}")
    print("off the boards (not placed):", sum(off.values()))
    if sheet and unknown:
        cells = sorted({u for u, _ in unknown})
        W = 6
        c = Image.new("RGB", (W * 130, ((len(cells) + W - 1) // W) * 140), "white")
        from PIL import ImageDraw
        dr = ImageDraw.Draw(c)
        for i, u in enumerate(cells):
            im = Image.open(fetch(u, cache)).convert("RGBA")
            im.thumbnail((120, 120))
            c.paste(im, ((i % W) * 130, (i // W) * 140), im)
            dr.text(((i % W) * 130, (i // W) * 140 + 122), key_of(u), fill="black")
        c.save(sheet)


if __name__ == "__main__":
    main()
