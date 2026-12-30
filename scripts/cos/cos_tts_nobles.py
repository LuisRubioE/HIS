#!/usr/bin/env python3
"""The nobles of the 1110 set-up, read from the designer's Tabletop Simulator module.

In the module each noble's card lies in front of its player with its faction, title and
event cards under it and its units, econ and stack marker on it, off the boards that
cos_tts_setup.py reads. This writes them to games/cos/setup_1110_nobles.json, which
nobles.set_up_1110 deals out:

  python -I scripts/cos/cos_tts_nobles.py <TTS save.json> <cache folder> <repo root>

A card is known by its place on the card sheets: a CardID is sheet * 100 + row * 10 +
column, and the sheets are laid out in the catalogue's order (columns 0 to 4 one run,
5 to 9 another). A counter is known by its picture, as in cos_tts_setup.py; a repeat of one
already placed becomes one of the sheets' other copies.
"""
import csv
import importlib.util
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("cos_tts_setup", os.path.join(HERE, "cos_tts_setup.py"))
T = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(T)
import numpy as np  # noqa: E402

SHEETS = {4: 7, 5: 7, 6: 7, 7: 7, 8: 3}          # sheet: rows
REGENTS = [810, 811, 812, 813, 814, 820, 821, 822, 823]
# where each power's nobles lie, and the way it reads them (1: left to right on the table)
SEATS = {"byzantium": (-46, -20, -50, -30, 1), "antioch": (-12, 12, -40, -30, 1), "fatimids": (26, 48, -50, -30, 1),
         "seljuk": (-48, -26, 30, 46, -1), "artoquids": (-12, 12, 30, 46, -1), "jerusalem": (26, 48, 30, 46, -1)}
# copies the pictures' likeness misses (the sheets are not cut alike), told by eye
COPIES = {"a1-019": ["a1-020", "a1-021"], "b1-122": ["b1-123", "b1-124", "b1-125", "b1-122-5"], "b1-102": ["b1-107", "b1-108"],
          "b1-149": ["b1-236"], "b1-180": ["b1-182"], "b1-204": ["b1-213", "b1-214"], "b1-175": ["b1-109"],
          "b1-185": ["b1-186"], "b2-046": ["b2-047"], "b2-071": ["b2-072"], "b2-090": ["b2-091"]}
# at Tripoli's noble, the unit and the flags of the power's own pool beside it
NOT_HIS = {"tripoli": ("ctl-tripoli", "b1-070", "b1-074")}
RANK = ["Faction Head", "Faction Heir", "Marshall", "Treasurer", "Chancellor"]


def sheet_cards(rows):
    """CardID -> catalogue number."""
    by = {}
    for r in rows:
        by.setdefault(r["deck_type"], []).append(r["card_natural_id"])
    faction = [c for c in by["faction"] if not "COS-810" <= c <= "COS-818"]
    out = dict(zip(REGENTS, ["COS-%d" % n for n in range(810, 819)]))
    left = [s * 100 + r * 10 + c for s in SHEETS for r in range(SHEETS[s]) for c in range(5)]
    right = [s * 100 + r * 10 + c for s in SHEETS for r in range(SHEETS[s]) for c in range(5, 10)]
    out.update(zip([i for i in left if i not in REGENTS], faction + by["title"] + by["western"]))
    out.update(zip(right, by["eastern"] + by["southern"] + by["levant"]))
    return out


def main():
    save, cache, repo = sys.argv[1:4]
    objs = json.load(open(save, encoding="utf-8"))["ObjectStates"]
    cosdir = os.path.join(repo, "backend/app/castle/games/cos")
    with open(os.path.join(cosdir, "cards.csv"), encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    name = {r["card_natural_id"]: r["name"] for r in rows}
    home = {(r["home_card_faction"], r["name"].split(" (")[0]): r["card_natural_id"] for r in rows if r["type"] == "home"}
    at = sheet_cards(rows)
    defn = json.load(open(os.path.join(repo, "frontend/castle/static/data/cos-board.json"), encoding="utf-8"))
    cat = defn["pieces"]
    group = {p: g["id"] for g in defn["groups"] for p in g["p"]}
    pics = os.path.join(repo, "frontend/castle/static/img/cos/p")
    ids = [p for p, c in cat.items() if c.get("f")]
    F = np.stack([T.desc(os.path.join(pics, cat[p]["f"][0])) for p in ids])
    memo = {}

    def ident(url):
        if url not in memo:
            k = T.key_of(url)
            if k in T.KNOWN_BY_HASH:
                memo[url] = (T.KNOWN_BY_HASH[k], None)
            else:
                try:
                    d = T.desc(T.fetch(url, cache))
                    e = ((F - d) ** 2).mean(axis=(1, 2, 3))
                    i = int(e.argmin())
                    memo[url] = (ids[i] if e[i] < T.MATCH else None, d)
                except Exception:
                    memo[url] = (None, None)
        return memo[url]

    tokens = [o for o in objs if o["Name"] in T.PIECE_KINDS]
    # the counters already on the boards, and those the module has a picture of (never a "repeat")
    with open(os.path.join(cosdir, "setup_1110_tts.json"), encoding="utf-8") as f:
        used = {m["p"] for m in json.load(f)["pieces"]}
    module = {ident(o["CustomImage"]["ImageURL"])[0] for o in tokens}
    swapped, dropped = [], []

    def counter(url):
        """The counter of a picture, or a free copy of it when it is taken (one counter once)."""
        pid, d = ident(url)
        if pid is None:
            return None
        if group.get(pid) not in ("a1", "b1", "b2", "c1"):
            return pid
        if pid not in used:
            used.add(pid)
            return pid
        grey = T.desc(T.fetch(url, cache), 120, "L")
        best = None
        for i, q in enumerate(ids):
            if q in used or q in module or group.get(q) != group[pid]:
                continue
            e = float(((F[i] - d) ** 2).mean())
            if e < T.LOOKALIKE and (best is None or e < best[0]) and \
                    T.same_marks(grey, T.desc(os.path.join(pics, cat[q]["f"][0]), 120, "L")):
                best = (e, q)
        if best is None:
            best = next(((0, q) for q in COPIES.get(pid, []) if q not in used), None)
        if best is None:
            dropped.append(pid)
            return None
        used.add(best[1])
        swapped.append((pid, best[1]))
        return best[1]

    cards = [(at[o["CardID"]], o["Transform"]) for o in objs if o["Name"] == "Card" and o["CardID"] in at]

    def lies(t, x, z, dx, dz):
        return abs(t["posX"] - x) < dx and abs(t["posZ"] - z) < dz

    def noble(card, t, power, way):
        x, z = t["posX"], t["posZ"]
        under = [c for c, u in cards if c != card and lies(u, x, z, 1.4, 2.6)]
        under = [home.get((power, name[c].split(" (")[0]), c) for c in under]
        under.sort(key=lambda c: (c > "COS-900") is False)          # the office first, then the title
        on = sorted((o for o in tokens if lies(o["Transform"], x, z, 1.6, 2.6)),
                    key=lambda o: (-way * o["Transform"]["posZ"], way * o["Transform"]["posX"]))
        ps = []
        for o in on:
            url = o["CustomImage"]["ImageURL"]
            if (ident(url)[0] or "econ").startswith("econ") or ident(url)[0] in NOT_HIS.get(power, ()):
                continue                       # the econ is the guide's (nobles.set_up_1110)
            ps += [p for p in (counter(url) for _ in range(int(o.get("Number") or 1))) if p]
        return {"card": card, "with": under, "pieces": ps}

    out = {}
    for power, (x0, x1, z0, z1, way) in SEATS.items():
        mine = [(c, t) for c, t in cards if name[c].find("Noble") > 0 and x0 < t["posX"] < x1 and z0 < t["posZ"] < z1]
        mine.sort(key=lambda ct: (round(-way * ct[1]["posZ"] / 5), way * ct[1]["posX"]))
        nobles = [noble(c, t, power, way) for c, t in mine]
        nobles.sort(key=lambda n: next((RANK.index(name[c].split(" (")[0]) for c in n["with"]
                                        if name[c].split(" (")[0] in RANK), 9))
        out[power] = nobles
    # Tripoli's Italian noble (its Genoese Assistance) and the King of Norway of the Holy Warriors
    for key, card in (("tripoli", "COS-641"), ("holy", "COS-609")):
        out[key] = [noble(card, next(t for c, t in cards if c == card), key, 1)]
    out["hands"] = {"damascus": ["COS-746"]}         # the Title of Palmyra lies with Damascus' Head and Regent
    path = os.path.join(cosdir, "setup_1110_nobles.json")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, indent=1)
        f.write("\n")
    for p, ns in out.items():
        if p == "hands":
            continue
        print(p)
        for n in ns:
            print("  ", name[n["card"]], "|", ", ".join(name[c] for c in n["with"]), "|", " ".join(n["pieces"]))
    print("copies:", swapped, "\nno copy left:", dropped)


if __name__ == "__main__":
    main()
