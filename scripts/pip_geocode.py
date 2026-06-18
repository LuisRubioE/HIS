#!/usr/bin/env python3
"""
Re-project the PIP board onto real geography.

Every city gets real-world (lat, lon); seas are traced from real coastline
vertices. Everything is run through the same equirectangular projection so
cities and coasts stay aligned. A light declutter pass nudges apart only
markers that would severely overlap (geography is otherwise preserved).

Board axes: north = small/negative y, west = negative x.

    x = (lon - LON0) * KX
    y = (LAT0 - lat) * KY

KY/KX ~= 1/cos(42°) keeps the Mediterranean looking right.

Usage: python3 scripts/pip_geocode.py
Rewrites frontend/castle/static/data/pip-board.json in place (coords + seas
+ viewBox only; shapes, colors, ports and edges are kept as-is).
"""
import json, math, os

HERE = os.path.dirname(os.path.abspath(__file__))
JSON = os.path.join(HERE, "..", "frontend", "castle", "static", "data", "pip-board.json")

LON0, LAT0 = 20.0, 44.0
KX, KY = 82.0, 110.0

def proj(lat, lon):
    return (round((lon - LON0) * KX), round((LAT0 - lat) * KY))

# --- real (lat, lon) for every city -----------------------------------------
LATLON = {
    # Egypt
    "alexandria": (31.20, 29.92), "damietta": (31.42, 31.81), "fustat": (30.01, 31.23),
    "ascalon": (31.67, 34.57),
    # Levant
    "jerusalem": (31.78, 35.23), "acre": (32.92, 35.07), "damascus": (33.51, 36.29),
    "levantine_tripoli": (34.44, 35.84), "homs": (34.73, 36.71), "aleppo": (36.20, 37.16),
    "antioch": (36.20, 36.16), "tarsus": (36.92, 34.89),
    # Mesopotamia / upper Tigris
    "mesopotamia": (36.30, 43.10), "edessa": (37.15, 38.79), "mardin": (37.31, 40.74),
    "amida": (37.91, 40.24), "manzikert": (39.15, 42.54), "melitene": (38.35, 38.32),
    "caesarea": (38.73, 35.49), "ani": (40.51, 43.57), "koloneia": (40.29, 38.42),
    "trebizond": (41.00, 39.72), "sinope": (42.03, 35.15), "pontoheracleia": (41.28, 31.42),
    "ancyra": (39.93, 32.86), "iconium": (37.87, 32.49), "amorium": (39.02, 31.30),
    "laodicea": (37.84, 29.11), "attaleia": (36.89, 30.71), "seleucia": (36.38, 33.93),
    # NW Anatolia / Aegean coast
    "nicaea": (40.43, 29.72), "nicomedia": (40.77, 29.92), "constantinople": (41.01, 28.98),
    "pergamon": (39.12, 27.18), "smyrna": (38.42, 27.14), "ephesus": (37.95, 27.37),
    # Thrace / Black Sea steppe / Rus
    "adrianopolis": (41.68, 26.56), "preslav": (43.16, 26.82), "alba_iulia": (46.07, 23.58),
    "belgorod": (46.19, 30.35), "chersonesus": (44.61, 33.49), "halych": (49.13, 24.72),
    "volodymir": (50.85, 24.32), "kyiv": (50.45, 30.52), "pereiaslav": (50.07, 31.45),
    "chernihiv": (51.49, 31.29),
    # Poland
    "lublin": (51.25, 22.57), "krakow": (50.06, 19.94), "gniezno": (52.53, 17.59),
    "breslau": (51.11, 17.04), "poznan": (52.41, 16.93), "steffin": (53.43, 14.55),
    # Hungary
    "belgrade": (44.79, 20.45), "pest": (47.49, 19.07), "esztergom": (47.79, 18.74),
    "szekesfehervar": (47.19, 18.41), "pecs": (46.07, 18.23), "agram": (45.81, 15.98),
    "buda": (47.50, 18.92), "pressburg": (48.15, 17.11),
    # Balkans / Greece
    "naissus": (43.32, 21.90), "serdica": (42.70, 23.32), "serres": (41.09, 23.55),
    "salonika": (40.64, 22.94), "larissa": (39.64, 22.42), "thebes": (38.32, 23.32),
    "athens": (37.98, 23.73), "corinth": (37.94, 22.93), "patras": (38.25, 21.73),
    # Dalmatia
    "dyrrhachion": (41.32, 19.45), "scutari": (42.07, 19.51), "ragusa": (42.65, 18.09),
    "spalato": (43.51, 16.44), "zara": (44.12, 15.23), "corfu": (39.62, 19.92),
    "rhodes": (36.43, 28.22), "chandax": (35.34, 25.13),
    # Italy
    "aquileia": (45.77, 13.37), "venice": (45.44, 12.34), "milan": (45.46, 9.19),
    "genoa": (44.41, 8.93), "canossa": (44.58, 10.45), "bologna": (44.49, 11.34),
    "pisa": (43.72, 10.40), "florence": (43.77, 11.26), "ravenna": (44.42, 12.20),
    "siena": (43.32, 11.33), "perugia": (43.11, 12.39), "rome": (41.90, 12.50),
    "civitate": (41.74, 15.13), "naples": (40.85, 14.27), "melfi": (40.99, 15.65),
    "bari": (41.12, 16.87), "taranto": (40.46, 17.24), "salerno": (40.68, 14.76),
    "reggio": (38.11, 15.65),
    # Sicily / N. Africa
    "messina": (38.19, 15.55), "palermo": (38.12, 13.36), "syracuse": (37.07, 15.29),
    "malta": (35.89, 14.51), "mahdia": (35.50, 11.07), "western_tripoli": (32.89, 13.19),
    # HRE - Bohemia / Austria / Bavaria
    "olomouc": (49.59, 17.25), "brunn": (49.20, 16.61), "prague": (50.08, 14.44),
    "cheb": (50.08, 12.37), "vienna": (48.21, 16.37), "passau": (48.57, 13.46),
    "straubing": (48.88, 12.57), "regensburg": (49.01, 12.10), "salzburg": (47.81, 13.05),
    "freising": (48.40, 11.75), "brixen": (46.72, 11.66), "augsburg": (48.37, 10.90),
    "nuremberg": (49.45, 11.08), "bamberg": (49.89, 10.90),
    # HRE - Saxony / north
    "merseburg": (51.36, 11.99), "magdeburg": (52.13, 11.63), "halberstadt": (51.90, 11.05),
    "hildesheim": (52.15, 9.96), "hamburg": (53.55, 9.99),
    # HRE - Rhine / Swabia / Burgundy
    "speyer": (49.32, 8.43), "mainz": (50.00, 8.27), "strasbourg": (48.58, 7.75),
    "basel": (47.56, 7.59), "lausanne": (46.52, 6.63), "cologne": (50.94, 6.96),
    "aachen": (50.78, 6.08), "trier": (49.75, 6.64), "metz": (49.12, 6.18),
    # Low Countries / France
    "utrecht": (52.09, 5.12), "antuerp": (51.22, 4.40), "liege": (50.63, 5.57),
    "cambrai": (50.18, 3.24), "besancon": (47.24, 6.02), "lyon": (45.76, 4.84),
    "vienne": (45.52, 4.87), "arles": (43.68, 4.63), "marseille": (43.30, 5.37),
    "france": (47.20, 1.80),
    # British Isles / Normandy
    "rouen": (49.44, 1.10), "caen": (49.18, -0.37), "hastings": (50.85, 0.57),
    "canterbury": (51.28, 1.08), "london": (51.51, -0.13), "winchester": (51.06, -1.31),
    "york": (53.96, -1.08),
}

# --- seas: traced from real coastline vertices (lat, lon), going round ------
SEAS = {
    "eastern_sea": ("Eastern Sea", [
        (36.9,30.7),(36.4,34.0),(36.2,36.2),(35.5,35.8),(34.4,35.9),(33.0,35.3),
        (32.5,34.9),(31.6,34.4),(31.2,30.0),(31.5,27.8),(34.2,25.0),(36.0,27.8),
        (36.7,29.6)]),
    "hospitable_sea": ("Hospitable Sea", [
        (41.2,29.0),(41.3,31.4),(42.0,35.2),(41.0,39.7),(43.2,40.3),(45.3,36.6),
        (44.4,33.5),(46.4,31.4),(46.1,30.2),(43.4,28.6),(42.0,27.9)]),
    "aegean_sea": ("Aegean Sea", [
        (40.55,23.05),(40.9,25.2),
        (40.15,26.25),(40.45,26.75),(40.75,27.9),(41.05,29.0),   # Marmara finger -> Constantinople
        (40.6,28.0),(40.2,26.9),(40.0,26.35),
        (39.1,26.5),(38.4,26.9),(37.9,27.4),(37.0,27.5),
        (36.0,26.4),(35.6,25.0),(35.65,23.6),                    # dips south to hug N. Crete (Chandax N port)
        (37.5,23.6),(38.4,24.1),(39.2,23.4),(39.9,22.9)]),
    "cretan_sea": ("Cretan Sea", [                               # big south-central basin (Crete -> Malta -> Africa)
        (35.5,11.0),(36.4,12.8),(36.6,15.0),(36.35,18.5),(36.4,21.5),
        (35.5,23.2),(34.85,24.8),(35.05,26.3),(33.8,25.0),(32.9,13.2)]),
    "adriatic_sea": ("Adriatic Sea", [
        (45.55,12.5),(44.5,12.3),(43.6,13.6),(42.0,14.8),(41.9,16.1),(40.5,18.5),
        (40.0,19.1),(41.4,19.4),(42.1,18.9),(42.65,18.0),(43.5,16.3),(44.1,15.2),
        (45.3,14.5),(45.75,13.3)]),
    "ionian_sea": ("Ionian Sea", [
        (40.45,18.5),(38.2,15.7),(37.0,15.3),(36.0,16.2),(36.0,20.6),(36.8,21.7),
        (37.6,21.3),(38.3,21.4),(39.6,20.1),(40.0,19.1)]),
    "tyrrhenian_sea": ("Tyrrhenian Sea", [
        (44.0,9.8),(43.7,10.3),(42.4,11.2),(41.9,12.3),(41.2,13.2),(40.8,14.1),
        (40.0,15.3),(38.9,15.9),(38.2,15.6),(38.1,13.4),(38.0,12.4),(39.2,8.4),
        (41.2,8.4),(43.0,9.4)]),
    "gulf_of_lyon": ("Gulf of Lyon", [
        (43.45,3.2),(43.55,4.0),(43.45,4.8),(43.35,5.4),(43.45,6.9),(43.75,7.6),
        (44.4,8.9),(43.2,8.2),(42.2,6.4),(41.6,4.6),(42.45,3.1)]),
    "english_channel": ("English Channel", [
        (50.85,0.6),(51.1,1.45),(50.95,1.6),(49.5,0.1),(49.3,-0.5),(49.7,-1.95),
        (50.2,-1.4),(50.7,-1.0)]),
    "northern_sea": ("Northern Sea", [
        (51.35,1.45),(52.0,1.75),(53.0,0.35),(54.1,-0.2),(55.2,-1.5),(55.6,0.3),
        (55.0,4.2),(53.8,7.2),(53.55,8.9),(52.4,4.6),(51.6,3.6),(51.4,2.0)]),
}

# --- borders between adjacent seas (the board's white dashed straits, §C) ---
# Each: (sea_a, sea_b, [polyline of (lat, lon) across the strait]).
SEA_BORDERS = [
    ("northern_sea", "english_channel", [(51.18,1.2),(50.88,1.7)]),            # Dover Strait
    ("gulf_of_lyon", "tyrrhenian_sea",  [(44.3,9.3),(42.8,9.5)]),              # off Corsica
    ("tyrrhenian_sea", "ionian_sea",    [(38.35,15.45),(37.9,15.75)]),         # Strait of Messina
    ("adriatic_sea", "ionian_sea",      [(40.15,18.5),(40.0,19.35)]),          # Strait of Otranto
    ("ionian_sea", "cretan_sea",        [(36.55,15.2),(36.4,18.5),(36.45,21.4)]),  # S of Sicily/Ionian
    ("cretan_sea", "aegean_sea",        [(35.6,23.3),(36.35,23.0)]),           # Antikythera (W of Crete)
    ("cretan_sea", "eastern_sea",       [(35.05,26.4),(36.2,27.2)]),           # Kasos/Karpathos (E of Crete)
    ("aegean_sea", "eastern_sea",       [(36.6,27.6),(36.0,28.3)]),            # by Rhodes
    ("aegean_sea", "hospitable_sea",    [(40.15,26.3),(41.05,29.05)]),         # straits at Constantinople
]


def main():
    with open(JSON) as f:
        d = json.load(f)

    ids = [c["id"] for c in d["cities"]]
    missing = [i for i in ids if i not in LATLON]
    if missing:
        raise SystemExit("No lat/lon for: " + ", ".join(missing))

    # project cities
    for c in d["cities"]:
        c["x"], c["y"] = proj(*LATLON[c["id"]])

    # light declutter: push apart non-region markers closer than MINDIST
    MINDIST = 60.0
    movable = [c for c in d["cities"] if c.get("shape") != "region"]
    for _ in range(14):
        moved = False
        for i in range(len(movable)):
            for j in range(i + 1, len(movable)):
                a, b = movable[i], movable[j]
                dx, dy = b["x"] - a["x"], b["y"] - a["y"]
                dist = math.hypot(dx, dy)
                if 0 < dist < MINDIST:
                    push = (MINDIST - dist) / 2.0
                    ux, uy = dx / dist, dy / dist
                    a["x"] -= ux * push; a["y"] -= uy * push
                    b["x"] += ux * push; b["y"] += uy * push
                    moved = True
                elif dist == 0:
                    b["x"] += MINDIST / 2; moved = True
        if not moved:
            break
    for c in movable:
        c["x"], c["y"] = round(c["x"]), round(c["y"])

    # rebuild seas from coastline vertices + centroid labels
    seas = []
    for sid, (name, coast) in SEAS.items():
        pts = [proj(lat, lon) for (lat, lon) in coast]
        cx = round(sum(p[0] for p in pts) / len(pts))
        cy = round(sum(p[1] for p in pts) / len(pts))
        seas.append({
            "id": sid, "name": name, "label": [cx, cy],
            "points": " ".join(f"{x},{y}" for (x, y) in pts),
        })
    d["seaZones"] = seas

    # sea-to-sea borders (white dashed straits)
    borders = []
    for a, b, line in SEA_BORDERS:
        pts = [proj(lat, lon) for (lat, lon) in line]
        borders.append({
            "between": [a, b],
            "points": " ".join(f"{x},{y}" for (x, y) in pts),
        })
    d["seaBorders"] = borders

    # viewBox from full bounding box (cities + sea points) + margin
    xs, ys = [], []
    for c in d["cities"]:
        xs.append(c["x"]); ys.append(c["y"])
    for s in seas:
        for tok in s["points"].split():
            x, y = tok.split(","); xs.append(float(x)); ys.append(float(y))
    M = 90
    minx, maxx = min(xs) - M, max(xs) + M
    miny, maxy = min(ys) - M, max(ys) + M
    d["viewBox"] = f"{round(minx)} {round(miny)} {round(maxx-minx)} {round(maxy-miny)}"

    d["_comment"] = (
        "PIP board (1053-1099). Cities placed by real (lat,lon) and seas traced "
        "from real coastline vertices, all run through one equirectangular "
        "projection (x=(lon-20)*82, y=(44-lat)*110; north=neg y, west=neg x). "
        "Generated by scripts/pip_geocode.py. A light declutter nudges apart "
        "only severely overlapping markers; manual fine-tuning still expected. "
        "Region boxes (Mesopotamia, France) are abstract and placed by hand."
    )

    write(d)
    print(f"cities={len(d['cities'])} seas={len(seas)} edges={len(d['edges'])} viewBox={d['viewBox']}")


def write(d):
    """Emit compact, one-entry-per-line JSON matching the board's house style."""
    def num(v):
        return str(int(v)) if isinstance(v, float) and v.is_integer() else json.dumps(v)

    L = ['{']
    L.append(f'  "_comment": {json.dumps(d["_comment"])},')
    L.append(f'  "viewBox": {json.dumps(d["viewBox"])},')
    # powers
    L.append('  "powers": {')
    pk = list(d["powers"].items())
    for i, (k, v) in enumerate(pk):
        comma = "," if i < len(pk) - 1 else ""
        L.append(f'    {json.dumps(k) + ":":<14}{json.dumps(v)}{comma}')
    L.append('  },')
    # seaZones
    L.append('  "seaZones": [')
    for i, s in enumerate(d["seaZones"]):
        comma = "," if i < len(d["seaZones"]) - 1 else ""
        L.append(f'    {{ "id": {json.dumps(s["id"])}, "name": {json.dumps(s["name"])}, '
                 f'"label": [{s["label"][0]}, {s["label"][1]}],')
        L.append(f'      "points": {json.dumps(s["points"])} }}{comma}')
    L.append('  ],')
    # seaBorders
    if d.get("seaBorders"):
        L.append('  "seaBorders": [')
        for i, b in enumerate(d["seaBorders"]):
            comma = "," if i < len(d["seaBorders"]) - 1 else ""
            L.append(f'    {{ "between": {json.dumps(b["between"])}, '
                     f'"points": {json.dumps(b["points"])} }}{comma}')
        L.append('  ],')
    # cities
    L.append('  "cities": [')
    for i, c in enumerate(d["cities"]):
        comma = "," if i < len(d["cities"]) - 1 else ""
        parts = [
            f'"id": {json.dumps(c["id"]):<22}',
            f'"name": {json.dumps(c["name"]):<24}',
            f'"x": {c["x"]:>6}, "y": {c["y"]:>6},',
            f'"shape": {json.dumps(c["shape"]):<11}',
            f'"colors": {json.dumps(c["colors"])}',
        ]
        line = '    { ' + ", ".join(p.rstrip() for p in parts[:2]) + ", " + parts[2] + " " + ", ".join(parts[3:])
        if c.get("ports"):
            ports = ", ".join('{ "sea": ' + json.dumps(p["sea"]) + ' }' for p in c["ports"])
            line += f', "ports": [{ports}]'
        line += ' }' + comma
        L.append(line)
    L.append('  ],')
    # edges
    L.append('  "edges": [')
    for i, e in enumerate(d["edges"]):
        comma = "," if i < len(d["edges"]) - 1 else ""
        line = f'    {{ "from": {json.dumps(e["from"]):<22}, "to": {json.dumps(e["to"]):<22}'
        if e.get("type"):
            line += f', "type": {json.dumps(e["type"])}'
        line += ' }' + comma
        L.append(line)
    L.append('  ]')
    L.append('}')
    with open(JSON, "w") as f:
        f.write("\n".join(L) + "\n")


if __name__ == "__main__":
    main()
