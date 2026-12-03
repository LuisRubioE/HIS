"""Castles of Sand: the 1110 relations, from Daniel Hartsig's relations workbook.
usage: python -I cos_relations.py "Relations Board for Play 20261101.xlsx" out.json
Reads the RELATIONS BOARD sheet: each power's row holds its relations (the
numbers), its truces (the row below) and its allies and vassals (two below).
Between two powers only the first row that names the pair is read (the sheet
mirrors the rest with formulas, a few of which point at the wrong cell)."""
import json, sys
import openpyxl

# The years left on each 1110 truce: the Truces box of the faction boards
# (CoS Boards Faction v20261101: Jerusalem "Dam (6)", Antioch "Byz (6), Het (6)",
# Byzantium "Ant (6), Sel (3)", Seljuks "Byz (3), Het (3), Dan (3), Mos (6)").
TRUCE_YEARS = {"antioch|byzantium": 6, "antioch|hethumids": 6, "byzantium|seljuk": 3, "damascus|jerusalem": 6, "danishmends|seljuk": 3, "hethumids|seljuk": 3, "mosul|seljuk": 6}

COLS = {  # sheet column -> CASTLE id
    "D": "antioch", "E": "artoquids", "F": "byzantium", "G": "fatimids", "H": "jerusalem", "I": "seljuk",
    "K": "aleppo", "L": "damascus", "M": "danishmends", "N": "edessa", "O": "hethumids", "P": "mosul",
    "Q": "rubenids", "R": "tripoli", "S": "vasilids",
    "U": "abbasid", "V": "fatimid_caliph", "W": "nizari", "X": "pontiff", "Y": "hospitaliers", "Z": "templars",
    "AA": "genoa", "AB": "pisa", "AC": "venice",
    "AE": "armenian", "AF": "greek", "AG": "latin", "AH": "shia", "AI": "sunni", "AJ": "other",
}
ROWS = {5: "antioch", 8: "artoquids", 11: "byzantium", 14: "fatimids", 17: "jerusalem", 20: "seljuk",
        24: "aleppo", 27: "damascus", 30: "danishmends", 33: "edessa", 36: "hethumids", 39: "mosul",
        42: "rubenids", 45: "tripoli", 48: "vasilids"}

ws = openpyxl.load_workbook(sys.argv[1])["RELATIONS BOARD"]
rel, status, bonds = {}, {}, {}
for r, a in ROWS.items():
    for col, b in COLS.items():
        if b == a:
            continue
        v = ws[f"{col}{r}"].value
        if isinstance(v, (int, float)):
            rel.setdefault(a, {})[b] = int(v)
        t = ws[f"{col}{r + 1}"].value
        if isinstance(t, str) and t.strip().lower() in ("truce", "expiring"):
            key = "|".join(sorted((a, b)))
            status[key] = {"kind": t.strip().lower(), "left": TRUCE_YEARS.get(key, 0)}
        k = ws[f"{col}{r + 2}"].value
        if isinstance(k, str) and k.strip().lower() in ("ally", "vassal"):
            kind = k.strip().lower()
            bonds["|".join(sorted((a, b)))] = {"kind": kind, **({"overlord": a} if kind == "vassal" else {})}
json.dump({"source": "Relations Board for Play 20261101.xlsx", "relations": rel, "status": status, "bonds": bonds},
          open(sys.argv[2], "w"), indent=1, sort_keys=True)
print(sum(len(v) for v in rel.values()), "values,", len(status), "truces,", len(bonds), "bonds")
