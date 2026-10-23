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
Rewrites scripts/pip/print_layout/board-geo.json in place (coords + seas
+ viewBox only; shapes, colors, ports and edges are kept as-is). That is the
geographic board; the board CASTLE shows (frontend/.../pip-board.json) is
built from it by scripts/pip/print_layout/build.sh.
"""
import json, math, os

HERE = os.path.dirname(os.path.abspath(__file__))
JSON = os.path.join(HERE, "pip", "print_layout", "board-geo.json")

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
    "dorylaeum": (39.78, 30.52),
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
    "salonika": (40.64, 22.94), "larissa": (39.64, 22.42), "thebes": (38.55, 23.28),
    "athens": (37.90, 23.60), "corinth": (37.68, 22.78), "patras": (38.25, 21.73),
    # Dalmatia
    "dyrrhachion": (41.32, 19.45), "scutari": (42.07, 19.51), "ragusa": (42.65, 18.09),
    "spalato": (43.51, 16.44), "zara": (44.12, 15.23), "corfu": (39.62, 19.92),
    "rhodes": (36.58, 27.45), "chandax": (35.34, 25.13),   # pushed SW into open sea, clearly surrounded by water
    "paphos": (34.77, 32.42),
    # Italy
    "aquileia": (45.77, 13.37), "venice": (45.44, 12.34), "milan": (45.46, 9.19),
    "genoa": (44.41, 8.93), "canossa": (44.58, 10.45), "bologna": (44.49, 11.34),
    "pisa": (43.72, 10.40), "florence": (43.77, 11.26), "ravenna": (44.42, 12.20),
    "siena": (43.32, 11.33), "perugia": (43.11, 12.39), "rome": (41.90, 12.50),
    "civitate": (41.74, 15.13), "naples": (40.85, 14.27), "melfi": (40.99, 15.65),
    "bari": (41.12, 16.87), "taranto": (40.46, 17.24), "salerno": (40.00, 14.95),  # pushed south (schematic)
    "reggio": (38.45, 16.05),
    # Sicily / N. Africa
    "messina": (37.95, 15.32), "palermo": (38.12, 13.36), "syracuse": (37.07, 15.29),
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
    "basel": (46.52, 6.63), "lausanne": (47.37, 8.54), "cologne": (50.94, 6.96),   # basel->Lausanne pos, lausanne->Zurich pos
    "aachen": (50.78, 6.08), "trier": (49.75, 6.64), "metz": (49.12, 6.18),
    # Low Countries / France
    "utrecht": (52.09, 5.12), "antuerp": (51.22, 4.40), "liege": (50.63, 5.57),
    "cambrai": (50.18, 3.24), "besancon": (47.24, 6.02), "lyon": (45.76, 4.84),
    "vienne": (45.52, 4.87), "arles": (43.68, 4.63), "marseille": (43.30, 5.37),
    "france": (47.20, 1.80),
    "crusade": (31.50, 41.20),
    # British Isles / Normandy
    "rouen": (49.44, 1.10), "caen": (49.18, -0.37), "hastings": (50.85, 0.57),
    "canterbury": (51.75, 1.08), "london": (51.51, -0.13), "winchester": (51.06, -1.31),  # canterbury nudged north
    "york": (53.96, -1.08),
}

# =====================================================================
# One continuous coastline per water body (traced from real coast, lat/lon),
# then the named seas are just labels + divider lines drawn on top.
# Islands are land drawn over the water. Everything shares one projection.
# =====================================================================

# --- water bodies: outer coastline, going round (water on the inside) -------
WATERS = {
    # The whole Mediterranean as a single basin: European coast W->E around
    # every gulf and peninsula, the Levant, then the African coast back west.
    "mediterranean": [
        (42.4,1.0),                                                  # W map edge (off Catalonia)
        (43.0,3.0),(43.35,4.2),(43.3,5.36),(43.1,6.1),(43.55,7.05),(44.41,8.92),  # S France / Liguria
        (44.0,9.8),(43.5,10.3),(42.6,11.05),(41.9,12.34),(41.21,13.0),(40.83,14.0),
        (40.2,14.95),(39.4,15.6),(38.9,16.05),(37.9,15.62),         # Italy W coast -> toe (Reggio)
        (38.05,16.35),(38.9,16.95),(39.85,16.9),(40.15,17.4),(40.35,17.95),(40.5,18.5),  # Ionian instep -> heel
        (40.9,17.6),(41.13,16.87),(41.9,16.0),(42.0,14.8),(43.0,13.9),(43.62,13.51),
        (44.5,12.28),(45.4,12.5),(45.75,13.5),                      # Italy Adriatic coast -> head
        (45.15,14.5),(44.12,15.23),(43.51,16.44),(42.65,18.09),(42.07,19.1),(41.32,19.45),(40.45,19.35),  # Dalmatia
        (39.7,20.2),(39.0,20.75),(38.35,21.15),(37.65,21.3),(36.75,21.7),(36.4,22.5),(36.4,23.1),  # Greece W / Peloponnese
        (37.0,23.15),(37.45,23.55),(38.0,23.7),(38.9,23.1),(39.9,23.0),(40.55,22.95),  # Greece E
        (40.85,24.4),(40.9,25.7),(40.45,26.2),                      # Thrace -> Dardanelles
        (40.4,26.75),(40.7,27.9),(41.02,28.97),                     # Marmara -> Constantinople
        (40.35,27.1),(40.2,26.5),(39.5,26.2),(39.1,26.6),(38.42,27.14),(37.95,27.3),(37.0,27.45),  # Anatolia Aegean
        (36.7,28.1),(36.6,29.1),
        (36.2,29.7),(36.3,30.7),(36.0,31.5),(36.3,33.0),(36.42,34.0),(36.8,34.9),(36.6,35.5),(36.2,36.0),  # S Anatolia
        (35.5,35.8),(34.7,35.9),(34.0,35.65),(33.27,35.2),(32.5,34.9),(31.8,34.6),(31.3,34.25),  # Levant
        (31.35,32.2),(31.62,31.55),(31.6,31.0),(31.45,30.3),(31.25,30.0),(31.15,29.0),           # Nile delta bulge
        (31.05,28.0),(30.85,25.0),(32.1,23.0),(32.9,21.8),(31.0,18.5),(31.0,16.0),(32.9,13.2),  # Egypt -> Sirte
        (33.9,11.2),(34.7,11.0),(35.6,11.0),(37.05,11.05),(37.3,9.9),(37.0,8.2),(36.9,6.0),(36.8,3.0),  # Tunisia -> Algeria
        (36.3,1.0),(35.8,-0.5),(37.5,0.0),(40.0,0.6),               # W map edge (off Iberia)
    ],
    # Black Sea (Hospitable) — its own basin, joined to the Med at the Bosphorus.
    # The north coast traces around the Crimea peninsula so it reads as land.
    "black_sea": [
        (41.25,29.15),(41.35,31.5),(42.0,35.2),(41.0,39.8),(43.4,40.5),(44.9,37.9),  # S & E coast (Anatolia -> Caucasus -> Taman)
        (45.0,36.5),(44.4,35.0),(44.35,34.0),(44.4,33.3),(45.0,33.1),(45.4,33.0),     # around Crimea (S coast -> W coast)
        (46.15,31.6),(46.3,30.5),(45.2,29.7),(43.4,28.6),(42.0,27.95),(41.3,28.35),   # NW coast -> Bulgaria -> Bosphorus
    ],
    # Atlantic + the narrow seas around Britain (Channel, North Sea, Biscay).
    "atlantic": [
        (43.4,-1.8),(45.5,-1.2),(46.6,-1.9),(47.6,-3.2),(48.45,-4.7),(48.8,-2.5),(49.35,-1.0),(49.5,-0.1),  # France Atlantic/Channel
        (50.05,1.45),(51.05,1.9),(51.45,3.2),(52.4,4.6),(53.5,7.0),(53.95,8.5),(55.0,8.3),(56.0,8.3),  # Low Countries / German Bight / Jutland
        (56.6,3.5),(56.8,-1.5),(56.0,-6.8),(54.0,-7.2),(51.0,-7.3),(48.5,-6.0),(45.0,-3.6),  # off-map N then W (Atlantic)
    ],
}

# --- islands: land drawn over the water (dark fill + coast line) ------------
ISLANDS = {
    "sicily":   [(38.48,15.72),(38.35,15.15),(38.25,13.3),(38.05,12.4),(37.55,12.55),(36.6,15.0),(37.1,15.4),(38.0,15.35)],
    "sardinia": [(41.25,9.23),(40.85,8.2),(39.2,8.4),(38.9,9.1),(40.0,9.7),(41.0,9.72)],
    "corsica":  [(43.02,9.4),(42.35,8.55),(41.38,9.22),(42.0,9.55)],
    "crete":    [(35.5,23.5),(35.3,24.0),(35.18,24.8),(35.25,25.7),(35.3,26.3),(34.92,25.0),(34.8,24.0)],
    "cyprus":   [(35.18,32.27),(35.4,32.9),(35.7,34.55),(35.1,33.9),(34.63,32.95),(34.7,32.4)],
    "rhodes":   [(36.70,27.36),(36.43,27.62),(36.36,27.46),(36.60,27.24)],   # open sea, SW of the Anatolian coast
    "euboea":   [(38.95,22.95),(38.3,23.6),(38.0,24.1),(38.7,23.5)],
    "corfu":    [(39.82,19.85),(39.4,19.85),(39.62,20.12)],
    "britain":  [(50.05,-5.3),(50.5,-2.0),(51.4,1.5),(52.9,0.4),(54.0,-0.4),(55.0,-1.6),
                 (56.0,-2.4),(57.0,-3.6),(56.5,-5.2),(55.0,-5.9),(54.2,-4.5),(53.3,-4.6),
                 (52.0,-4.8),(51.2,-5.0)],
}

# --- named seas: label point (lat, lon) + which water they belong to --------
SEA_LABELS = [
    ("eastern_sea",     "Eastern Sea",     "mediterranean", (33.8,32.0)),
    ("aegean_sea",      "Aegean Sea",      "mediterranean", (38.6,25.0)),
    ("cretan_sea",      "Cretan Sea",      "mediterranean", (34.2,19.8)),
    ("adriatic_sea",    "Adriatic Sea",    "mediterranean", (42.8,16.3)),
    ("ionian_sea",      "Ionian Sea",      "mediterranean", (37.6,18.6)),
    ("tyrrhenian_sea",  "Tyrrhenian Sea",  "mediterranean", (40.0,11.9)),
    ("gulf_of_lyon",    "Gulf of Lyon",    "mediterranean", (42.0,5.0)),
    ("hospitable_sea",  "Hospitable Sea",  "black_sea",     (43.3,33.0)),
    ("english_channel", "English Channel", "atlantic",      (49.9,-2.6)),
    ("northern_sea",    "Northern Sea",    "atlantic",      (54.6,2.5)),
    ("atlantic",        "Atlantic Ocean",  "atlantic",      (46.7,-4.5)),   # clear of the map edge
]

# --- divider lines between adjacent named seas (white dashed straits, §C) ---
# Lines run coast-to-coast (or coast-to-island); islands are drawn on top, so a
# line crossing an island is visually interrupted there.
DIVISIONS = [
    # Gulf of Lyon | Tyrrhenian: Genoa -> through Corsica & Sardinia -> Africa.
    ("gulf_of_lyon", "tyrrhenian_sea",  [(44.41,8.92),(43.6,9.15),(43.0,9.25),(42.3,9.0),
                                         (41.6,9.1),(41.3,9.2),(40.6,8.8),(39.8,8.6),
                                         (39.0,8.7),(38.3,9.2),(37.3,9.9)]),
    ("tyrrhenian_sea", "cretan_sea",    [(38.0,12.4),(36.9,11.6),(35.6,11.1)]),           # Sicilian channel (W of Sicily -> Africa)
    ("tyrrhenian_sea", "ionian_sea",    [(38.27,15.55),(37.85,15.7)]),                    # Strait of Messina
    ("ionian_sea", "cretan_sea",        [(36.65,15.1),(36.4,18.5),(36.5,21.4),(36.4,22.6)]),  # Cape Passero -> Cape Matapan
    ("adriatic_sea", "ionian_sea",      [(40.45,18.38),(40.3,18.92),(40.45,19.42)]),      # Strait of Otranto (Italian heel coast -> Albania)
    ("cretan_sea", "aegean_sea",        [(36.42,23.0),(35.62,23.35)]),                    # Antikythera (Peloponnese -> Crete)
    ("cretan_sea", "eastern_sea",       [(35.35,26.8),(33.6,26.2),(31.0,26.0)]),          # Kasos junction -> Africa
    ("aegean_sea", "eastern_sea",       [(36.62,28.95),(36.0,27.9),(35.35,26.8)]),        # SW Anatolia coast -> Kasos junction (S of Rhodes)
    ("english_channel", "northern_sea", [(51.18,1.2),(50.86,1.7)]),                       # Dover Strait
    ("english_channel", "atlantic",     [(48.4,-4.8),(50.0,-5.5)]),                       # W approaches (Brittany -> Cornwall)
]

# --- double-headed "spend N CP to cross" arrows between two seas -------------
# (sea a, sea b, label, route). The Atlantic Ocean to the Gulf of Lyon is one
# naval move for 2 CP, round Iberia; the route cuts across Aquitaine because the
# map ends at the Iberian coast.
CP_ARROWS = [("atlantic", "gulf_of_lyon", "2 CP", [[-1860, -215], [-1650, 60], [-1265, 195]])]

# --- initial control markers (MC). Squares on the listed cities, hexagons on
# every other Byzantine (yellow/green) space; all Byzantine-owned at start. ----
MC_SQUARES = ["constantinople", "nicaea", "iconium", "trebizond", "antioch", "salonika"]

# Scenario-start troops (one token each: city, power, type R/M/C, denomination)
TROOP_SETUP = [
    ("mesopotamia", "seljuk", "R", 4), ("mesopotamia", "seljuk", "R", 1),
    ("mesopotamia", "seljuk", "C", 6), ("mesopotamia", "seljuk", "C", 1),
    ("aleppo", "grey", "R", 1), ("damascus", "grey", "R", 1), ("jerusalem", "grey", "R", 2),
    ("alexandria", "fatimids", "R", 2), ("fustat", "fatimids", "R", 1),
    ("antioch", "byzantium", "R", 2), ("tarsus", "byzantium", "R", 1),
    ("ani", "grey", "R", 2), ("trebizond", "byzantium", "R", 2), ("paphos", "byzantium", "R", 1),
    ("iconium", "byzantium", "R", 1), ("attaleia", "byzantium", "R", 1),
    ("ephesus", "byzantium", "R", 1), ("pergamon", "byzantium", "R", 1),
    ("smyrna", "byzantium", "R", 1), ("nicaea", "byzantium", "R", 1),
    ("constantinople", "byzantium", "R", 4), ("salonika", "byzantium", "R", 1),
    ("corfu", "byzantium", "R", 1), ("bari", "byzantium", "R", 2), ("bari", "byzantium", "R", 1),
    ("spalato", "byzantium", "R", 1),
    ("kyiv", "kievan_rus", "R", 2), ("kyiv", "kievan_rus", "R", 1), ("chernihiv", "kievan_rus", "R", 2),
    ("malta", "fatimids", "R", 1), ("western_tripoli", "fatimids", "R", 1),
    ("mahdia", "grey", "R", 2), ("syracuse", "grey", "R", 1), ("palermo", "grey", "R", 2),
    ("scutari", "grey", "R", 2), ("ragusa", "grey", "R", 1), ("zara", "grey", "R", 1),
    ("esztergom", "hungary", "R", 4), ("esztergom", "hungary", "R", 1),
    ("szekesfehervar", "hungary", "R", 2), ("szekesfehervar", "hungary", "R", 1),
    ("krakow", "poland", "R", 2), ("krakow", "poland", "R", 2),
    ("venice", "venice", "R", 2), ("venice", "venice", "R", 2),
    ("melfi", "normandy", "M", 2),
    ("civitate", "hre", "R", 2), ("salerno", "grey", "R", 2), ("naples", "grey", "R", 4),
    ("rome", "papacy", "R", 1), ("bologna", "papacy", "R", 1), ("florence", "hre", "R", 1),
    ("milan", "hre", "R", 1), ("lyon", "hre", "R", 1), ("trier", "hre", "R", 1),
    ("cologne", "hre", "R", 1), ("mainz", "hre", "R", 1), ("prague", "hre", "R", 1),
    ("magdeburg", "hre", "R", 1),
    ("regensburg", "hre", "R", 2), ("regensburg", "hre", "R", 1),
    ("canossa", "hre", "R", 2), ("canossa", "hre", "R", 1),
    ("strasbourg", "hre", "R", 2), ("strasbourg", "hre", "R", 1),
    ("aachen", "hre", "R", 4),
    ("france", "france", "R", 6), ("france", "france", "R", 2), ("france", "france", "R", 1),
    ("rouen", "normandy", "R", 6), ("rouen", "normandy", "R", 2), ("rouen", "normandy", "R", 1),
    ("hastings", "england", "R", 2), ("york", "england", "R", 2),
    ("london", "england", "R", 6), ("london", "england", "R", 6), ("london", "england", "R", 2),
]
# Scenario-start leaders: dict(city, power, name, mil, lead, [note]). mil/lead
# may be None for a religious leader (the Pope) — then only the name is shown.
LEADER_SETUP = [
    dict(city="mesopotamia", power="seljuk", name="Tughril", mil=2, lead=10),
    dict(city="mesopotamia", power="seljuk", name="Chaghri", mil=0, lead=6),
    dict(city="trebizond", power="byzantium", name="Gregory P", mil=0, lead=6),
    dict(city="iconium", power="byzantium", name="Nikephoros", mil=1, lead=8),
    dict(city="melfi", power="normandy", name="Rob. Guiscard", mil=1, lead=10, naval=2),
    dict(city="melfi", power="normandy", name="Roger of Sicily", mil=0, lead=6),
    dict(city="civitate", power="papacy", name="Pope", mil=None, lead=None),
    dict(city="regensburg", power="hre", name="Otto Nordh", mil=1, lead=6),
    dict(city="canossa", power="hre", name="Matilda", mil=1, lead=6),
    dict(city="strasbourg", power="hre", name="Rudolf R", mil=1, lead=6),
    dict(city="france", power="france", name="Philip I", mil=0, lead=10),
    dict(city="rouen", power="normandy", name="William II", mil=2, lead=12),
    dict(city="london", power="england", name="Harold II", mil=0, lead=10),
]
# Ships (each token = "2SQ", placed at the city's port/anchor): city, power, n
SHIP_SETUP = [
    ("constantinople", "byzantium", 1), ("belgorod", "kievan_rus", 1),
    ("venice", "venice", 2), ("corfu", "byzantium", 1),
    ("marseille", "hre", 1), ("caen", "normandy", 3),
]
# Naval leaders (placed at the port too): city, power, name, naval rating
NAVAL_LEADER_SETUP = [
    ("constantinople", "byzantium", "M. Maurex", 2),
]

# --- HRE stem duchies + kingdoms: a tinted background per group of cities ---
# (id, label, colour, [member city ids]). The region shape is an inflated
# convex hull of the members, so every city sits comfortably inside.
REGIONS = [
    ("swabia",      "Swabia",      "#2bb0a3", ["strasbourg", "lausanne", "augsburg"]),          # lausanne id == Zurich
    ("lotharingia", "Lotharingia", "#9a6fc0", ["aachen", "cologne", "trier", "metz", "liege", "cambrai", "antuerp", "utrecht"]),
    ("franconia",   "Franconia",   "#d99a2b", ["mainz", "bamberg", "speyer", "nuremberg"]),
    ("saxony",      "Saxony",      "#4a86d6", ["magdeburg", "hildesheim", "hamburg", "halberstadt", "merseburg"]),
    ("bavaria",     "Bavaria",     "#6ab04a", ["regensburg", "straubing", "passau", "vienna", "salzburg", "brixen", "freising"]),
    ("bohemia",     "Bohemia",     "#cf5b56", ["prague", "brunn", "olomouc", "cheb"]),
    ("burgundy",    "Burgundy",    "#cc5fae", ["lyon", "besancon", "basel", "vienne", "arles", "marseille"]),  # basel id == Lausanne
]


def _convex_hull(points):
    pts = sorted(set(points))
    if len(pts) <= 2:
        return pts
    def cross(o, a, b):
        return (a[0]-o[0])*(b[1]-o[1]) - (a[1]-o[1])*(b[0]-o[0])
    lower = []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    upper = []
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def region_polygon(member_pts, R=60, k=16):
    """Convex hull of small circles around each city -> a padded, smooth blob."""
    samples = []
    for (x, y) in member_pts:
        for j in range(k):
            a = 2 * math.pi * j / k
            samples.append((round(x + R*math.cos(a)), round(y + R*math.sin(a))))
    return _convex_hull(samples)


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

    def topoly(coast):
        return " ".join(f"{x},{y}" for (x, y) in (proj(lat, lon) for (lat, lon) in coast))

    # water bodies (one continuous coast each) and island landmasses
    d["waters"] = [{"id": wid, "points": topoly(coast)} for wid, coast in WATERS.items()]
    d["islands"] = [{"id": iid, "points": topoly(coast)} for iid, coast in ISLANDS.items()]

    # named seas: just a label + which water they sit in (used for labels + ports)
    d["seas"] = [{"id": sid, "name": name, "water": water, "label": list(proj(*ll))}
                 for (sid, name, water, ll) in SEA_LABELS]
    d.pop("seaZones", None)

    # divider lines between adjacent seas (white dashed straits)
    d["seaDivisions"] = [{"between": [a, b], "points": topoly(line)} for (a, b, line) in DIVISIONS]
    d.pop("seaBorders", None)

    # HRE stem-duchy / kingdom background regions (inflated hull per group)
    byid = {c["id"]: c for c in d["cities"]}
    regions = []
    for rid, name, color, members in REGIONS:
        mp = [(byid[m]["x"], byid[m]["y"]) for m in members if m in byid]
        if not mp:
            continue
        poly = region_polygon(mp)
        cx = round(sum(p[0] for p in mp) / len(mp))
        cy = round(sum(p[1] for p in mp) / len(mp))
        regions.append({"id": rid, "name": name, "color": color, "label": [cx, cy],
                        "points": " ".join(f"{x},{y}" for (x, y) in poly)})
    d["regions"] = regions

    # double-headed CP-cost arrows between two seas (bowed out into open water)
    sea_label = {s["id"]: s["label"] for s in d["seas"]}
    arrows = []
    for a, bb, lbl, route in CP_ARROWS:
        assert a in sea_label and bb in sea_label, (a, bb)
        arrows.append({"points": route, "label": lbl})
    d["cpArrows"] = arrows

    # initial control markers (scenario start)
    MAJORS = {"seljuk", "byzantium", "hre", "normandy", "papacy"}
    cset = lambda c: set(c.get("colors", []))
    shp = lambda cid: "square" if byid[cid].get("shape") == "key" else "hexagon"
    mk = {}  # city_id -> controlling power (later rules override earlier ones)
    # 1) Byzantine Anatolia: squares on the listed keys, hexagons on the rest of
    #    the yellow/green (byzantium+seljuk) spaces.
    for cid in MC_SQUARES:
        if cid in byid:
            mk[cid] = "byzantium"
    for c in d["cities"]:
        if c["id"] not in MC_SQUARES and cset(c) == {"byzantium", "seljuk"}:
            mk[c["id"]] = "byzantium"
    # 2) grey+normandy -> independent (grey)
    for c in d["cities"]:
        if cset(c) == {"grey", "normandy"}:
            mk[c["id"]] = "grey"
    # 3) byzantium+normandy -> byzantium (Civitate -> papacy)
    for c in d["cities"]:
        if cset(c) == {"byzantium", "normandy"}:
            mk[c["id"]] = "papacy" if c["id"] == "civitate" else "byzantium"
    # 4) papacy+hre -> hre (red)
    for c in d["cities"]:
        if cset(c) == {"papacy", "hre"}:
            mk[c["id"]] = "hre"
    # 5) single-colour keys of a major power -> a marker of that colour
    for c in d["cities"]:
        cols = c.get("colors", [])
        if c.get("shape") == "key" and len(cols) == 1 and cols[0] in MAJORS:
            mk[c["id"]] = cols[0]
    # 6) explicit independents
    for cid in ["aleppo", "homs", "damascus", "levantine_tripoli", "acre",
                "syracuse", "palermo", "messina", "salerno"]:
        if cid in byid:
            mk[cid] = "grey"
    # A grey (independent) CM is only skipped when the base is plain grey
    # already (single grey colour) — then absence = independent. Major-base or
    # bicolour cities always carry a marker (e.g. Damascus green -> grey CM).
    def _skip(cid, pw):
        c = byid[cid]
        return pw == "grey" and len(c.get("colors", [])) == 1 and c["colors"][0] == "grey"
    markers = [{"city": cid, "kind": "control", "power": pw, "shape": shp(cid)}
               for cid, pw in mk.items() if not _skip(cid, pw)]
    # troops (one marker per token) and military leaders
    for cid, pw, tt, n in TROOP_SETUP:
        if cid in byid:
            markers.append({"city": cid, "kind": "troops", "power": pw, "ttype": tt, "count": n})
    for L in LEADER_SETUP:
        if L["city"] not in byid:
            continue
        m = {"city": L["city"], "kind": "leader", "power": L["power"], "name": L["name"]}
        if L.get("mil") is not None:
            m["mil"] = L["mil"]
        if L.get("lead") is not None:
            m["lead"] = L["lead"]
        if L.get("naval") is not None:
            m["naval"] = L["naval"]
        if L.get("note"):
            m["note"] = L["note"]
        markers.append(m)
    # ships (one marker per ship, each 2SQ) and naval leaders — at the port
    for cid, pw, n in SHIP_SETUP:
        if cid in byid:
            for _ in range(n):
                markers.append({"city": cid, "kind": "ship", "power": pw, "count": 2, "unit": "SQ"})
    for cid, pw, nm, naval in NAVAL_LEADER_SETUP:
        if cid in byid:
            markers.append({"city": cid, "kind": "naval_leader", "power": pw, "name": nm, "naval": naval})
    d["initialMarkers"] = markers

    # viewBox from full bounding box (cities + all water/island/region points) + margin
    xs, ys = [], []
    for c in d["cities"]:
        xs.append(c["x"]); ys.append(c["y"])
    for grp in (d["waters"], d["islands"], d["regions"]):
        for s in grp:
            for tok in s["points"].split():
                x, y = tok.split(","); xs.append(float(x)); ys.append(float(y))
    M = 70
    minx, maxx = min(xs) - M, max(xs) + M
    miny, maxy = min(ys) - M, max(ys) + M
    d["viewBox"] = f"{round(minx)} {round(miny)} {round(maxx-minx)} {round(maxy-miny)}"

    d["_comment"] = (
        "PIP board (1053-1099). Cities placed by real (lat,lon) through one "
        "equirectangular projection (x=(lon-20)*82, y=(44-lat)*110; north=neg y, "
        "west=neg x). The sea is drawn as continuous water bodies (mediterranean, "
        "black_sea, atlantic) traced along the real coast; islands are land drawn "
        "over the water; named seas are labels (in 'seas') and the dashed dividers "
        "in 'seaDivisions'. Ports point toward their sea's label. Generated by "
        "scripts/pip_geocode.py; manual fine-tuning still expected. Region boxes "
        "(Mesopotamia, France) are abstract and placed by hand."
    )

    write(d)
    print(f"cities={len(d['cities'])} waters={len(d['waters'])} islands={len(d['islands'])} "
          f"seas={len(d['seas'])} divisions={len(d['seaDivisions'])} edges={len(d['edges'])} "
          f"viewBox={d['viewBox']}")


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
    # waters (continuous coastlines) and islands (land over water)
    for key in ("waters", "islands"):
        L.append(f'  "{key}": [')
        for i, s in enumerate(d[key]):
            comma = "," if i < len(d[key]) - 1 else ""
            L.append(f'    {{ "id": {json.dumps(s["id"])},')
            L.append(f'      "points": {json.dumps(s["points"])} }}{comma}')
        L.append('  ],')
    # seas (named zones: label + water)
    L.append('  "seas": [')
    for i, s in enumerate(d["seas"]):
        comma = "," if i < len(d["seas"]) - 1 else ""
        L.append(f'    {{ "id": {json.dumps(s["id"]):<20}, "name": {json.dumps(s["name"]):<20}, '
                 f'"water": {json.dumps(s["water"]):<16}, "label": [{s["label"][0]}, {s["label"][1]}] }}{comma}')
    L.append('  ],')
    # seaDivisions (white dashed straits)
    L.append('  "seaDivisions": [')
    for i, b in enumerate(d["seaDivisions"]):
        comma = "," if i < len(d["seaDivisions"]) - 1 else ""
        L.append(f'    {{ "between": {json.dumps(b["between"])}, '
                 f'"points": {json.dumps(b["points"])} }}{comma}')
    L.append('  ],')
    # regions (HRE stem-duchy / kingdom tinted backgrounds)
    if d.get("regions"):
        L.append('  "regions": [')
        for i, rg in enumerate(d["regions"]):
            comma = "," if i < len(d["regions"]) - 1 else ""
            L.append(f'    {{ "id": {json.dumps(rg["id"]):<16}, "name": {json.dumps(rg["name"]):<16}, '
                     f'"color": {json.dumps(rg["color"])}, "label": [{rg["label"][0]}, {rg["label"][1]}],')
            L.append(f'      "points": {json.dumps(rg["points"])} }}{comma}')
        L.append('  ],')
    # cpArrows (double-headed "spend N CP" arrows between seas)
    if d.get("cpArrows"):
        L.append('  "cpArrows": [')
        for i, ar in enumerate(d["cpArrows"]):
            comma = "," if i < len(d["cpArrows"]) - 1 else ""
            pts = ", ".join(f'[{int(p[0])}, {int(p[1])}]' for p in ar["points"])
            L.append(f'    {{ "label": {json.dumps(ar["label"])}, "points": [{pts}] }}{comma}')
        L.append('  ],')
    # initialMarkers (scenario start: control / troops / leaders)
    if d.get("initialMarkers"):
        L.append('  "initialMarkers": [')
        for i, m in enumerate(d["initialMarkers"]):
            comma = "," if i < len(d["initialMarkers"]) - 1 else ""
            L.append('    ' + json.dumps(m, separators=(', ', ': ')) + comma)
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
        if e.get("via"):
            via = ", ".join(f'[{int(round(p[0]))}, {int(round(p[1]))}]' for p in e["via"])
            line += f', "via": [{via}]'
        line += ' }' + comma
        L.append(line)
    L.append('  ]')
    L.append('}')
    with open(JSON, "w") as f:
        f.write("\n".join(L) + "\n")


if __name__ == "__main__":
    main()
