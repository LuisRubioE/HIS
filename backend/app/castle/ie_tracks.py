"""Imperial Elegy: the key tracks and power projection, worked out by the
server from the map (Phase 2, PR 2).

Until now the browser moved these markers (ie-map.js syncKeyTracks and
syncDerived) and the server read them: the colonial keys track decides a card
next turn (castle/hand_sizes.py). A value the server uses is worked out by the
server, the same way the page did, after every write to the game (as the TM
and PIP VP are, castle/derived.py); a browser's moves of these markers are
overwritten with what the map says.

  - Keys (3.2.1): territorial keys are controlled keys (squares and stars)
    with a land connection back to the capital through the player's own
    spaces; colonial keys are the others. RU and AU count all as territorial;
    OT counts its Arab and Egyptian keys apart (33.6), and Tunisia and Tripoli
    only if it reaches them by land. German unification spaces are always
    territorial for GE (33.1); India is two colonial keys for the UK (33.2). A
    key under a pacification marker does not count until pacified. A space in
    rebellion (a WoI marker, or rebel units in it) cannot be controlled (4.7,
    21.1): it counts as no key, gives no power projection, and a land
    connection cannot be traced through it.
  - Power projection (3.3.1): per naval box, 1 for controlling a port on it,
    2 for a port and a naval base; at most three European boxes count; never
    more than twice the naval units the player controls, those of their
    allied minor powers included (3.3.1; reduced ones count too, 12.4). For
    OT, Tunisia and Tripoli give power projection only if OT traces a LoC to
    them by land (33.6). Its marker stands on the VP track (at most 15).

ie-map.js counts the same way (keyCounts, powerProjection); the two are
checked against each other on random boards.
"""
import json
import os
import re
from typing import Dict, List, Optional, Tuple

from .hand_sizes import IE_PLAYERS, _ie_control_of

CAPITAL = {"germany": "berlin", "uk": "london", "france": "paris", "austria": "vienna",
           "russia": "st_petersburg", "ottoman": "istanbul"}
PP_TOP = 15
_B: Optional[dict] = None


def board() -> dict:
    global _B
    if _B is None:
        path = os.path.join(os.path.dirname(__file__), "..", "..", "..", "frontend", "castle", "static", "data", "ie-board.json")
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        adj: Dict[str, set] = {}
        for e in d.get("edges", []):
            adj.setdefault(e["a"], set()).add(e["b"])
            adj.setdefault(e["b"], set()).add(e["a"])
        slot_ids = [s["id"] for pn in d.get("panels", []) for s in pn.get("slots", [])]
        _B = {"spaces": d.get("spaces", []), "by_id": {s["id"]: s for s in d.get("spaces", [])},
              "seas": d.get("seas", []), "pieces": d.get("pieces", {}), "powers": d.get("powers", {}),
              "adj": adj, "edges_raw": d.get("edges", []), "sea_edges_raw": d.get("seaEdges", []),
              "cell_ids": slot_ids + [b["id"] for b in d.get("boxes", [])]}
    return _B


def _numbered(prefix: str) -> List[str]:
    ids = [i for i in board()["cell_ids"] if i.startswith(prefix) and i[len(prefix):].isdigit()]
    return sorted(ids, key=lambda i: int(i[len(prefix):]))


def _name(p: str) -> str:
    return (board()["powers"].get(p) or {}).get("name") or p or "—"


def in_rebellion(markers: list) -> set:
    """Spaces that cannot be controlled while rebels are in them (4.7, 21.1): a WoI
    marker (20.8), or a rebel army (the always-rebel ones: Zulu, Mahdi, Ethiopia,
    the Boxers...)."""
    pieces = board()["pieces"]
    return {m.get("space") for m in markers
            if m.get("type") == "woi" or (pieces.get(m.get("type")) or {}).get("power") == "rebels"
            or (pieces.get(m.get("type")) or {}).get("alwaysRebel") or m.get("rebel")}


def _owner(markers: list, p: str):
    reb = in_rebellion(markers)
    return lambda sid: sid not in reb and _ie_control_of(markers, sid) == p


def land_reach(markers: list, p: str) -> set:
    """The spaces player p reaches by land from their capital through their
    own spaces (never neutral or allied ones, nor ones in rebellion)."""
    b = board()
    own = _owner(markers, p)
    reach, cap = set(), CAPITAL.get(p)
    if cap and own(cap):
        q = [cap]
        reach.add(cap)
        while q:
            x = q.pop(0)
            for y in b["adj"].get(x, ()):
                if y not in reach and y in b["by_id"] and own(y):
                    reach.add(y)
                    q.append(y)
    return reach


# 33.6: OT's keys that need a LoC by land to count (as keys and for power projection)
OT_LAND_LOC = ("tunisia", "tripoli")


def key_counts(markers: list, p: str) -> Dict[str, int]:
    """{'t': territorial keys, 'c': colonial keys} of player p (3.2.1)."""
    b = board()
    own = _owner(markers, p)
    reach = land_reach(markers, p)
    pac = {m.get("space") for m in markers if m.get("type") == "pacification"}
    t = c = 0
    for sp in b["spaces"]:
        if sp.get("type") not in ("key", "capital", "subcapital") or sp.get("outOfPlay") or not own(sp["id"]) \
                or sp["id"] in pac:
            continue
        if p == "ottoman":
            if sp["id"] in OT_LAND_LOC and sp["id"] not in reach:
                continue
            if "arab" in (sp.get("nat") or []) or sp.get("egyptian"):
                c += 1
            else:
                t += 1
        elif p in ("austria", "russia"):
            t += 1
        elif p == "germany" and sp.get("unif") == "germany":
            t += 1
        elif sp["id"] in reach:
            t += 1
        else:
            c += 2 if (p == "uk" and sp["id"] == "india") else 1
    from .games.ie.card_rules import csa_ally                  # IE-032: the CSA's ally
    return {"t": t, "c": c + (1 if csa_ally(markers, p) else 0)}


def allied_minors(markers: list, p: str) -> set:
    """The minor powers allied with player p: each ally marker (a diplomacy
    marker on its ally side, 12.8) stands in a space of the minor power."""
    out = set()
    for m in markers:
        if m.get("type") == f"{p}_dipl" and (m.get("face") or 0) == 1:
            who = _ie_control_of(markers, m.get("space"))
            if who and who not in CAPITAL:
                out.add(who)
    return out


GENERIC_SQUADRON = "m_generic_sq"


def fleet_power(markers: list, m: dict, pieces: dict) -> Optional[str]:
    """Whose naval unit this is. The generic Minor power squadron has no power of its
    own: it belongs to the minor it was placed for (m["minor"], set when it is added in
    that minor's port), or else to the minor that controls the space it is in."""
    pw = (pieces.get(m.get("type")) or {}).get("power")
    if pw or m.get("type") != GENERIC_SQUADRON:
        return pw
    if m.get("minor"):
        return m["minor"]
    who = _ie_control_of(markers, m.get("space"))
    return who if who and who not in CAPITAL else None


def power_projection(markers: list, p: str) -> dict:
    """Player p's power projection (3.3.1): value, and how it comes."""
    b = board()
    pieces = b["pieces"]
    reach = land_reach(markers, p) if p == "ottoman" else set()
    own = _owner(markers, p)
    per = []
    for z in b["seas"]:
        ports = [sp for sp in b["spaces"] if z["id"] in (sp.get("ports") or []) and own(sp["id"])
                 and not (p == "ottoman" and sp["id"] in OT_LAND_LOC and sp["id"] not in reach)]
        if not ports:
            continue
        v = 2 if (any(sp.get("type") == "navalbase" for sp in ports)
                  and any(sp.get("type") != "navalbase" for sp in ports)) else 1
        per.append({"sea": z, "v": v})
    eu = sorted([x for x in per if x["sea"].get("european")], key=lambda x: -x["v"])
    counted = eu[:3] + [x for x in per if not x["sea"].get("european")]
    fleets = {p} | allied_minors(markers, p)
    naval = sum(1 for m in markers if (pieces.get(m.get("type")) or {}).get("group") == "naval"
                and fleet_power(markers, m, pieces) in fleets
                and not str(m.get("space") or "").startswith("pd."))
    raw = sum(x["v"] for x in counted)
    return {"value": min(raw, naval * 2), "raw": raw, "naval": naval,
            "boxes": sorted(x["sea"]["id"] for x in counted)}


def _track_at(markers: list, t: str) -> Optional[int]:
    m = next((x for x in markers if x.get("type") == t), None)
    k = re.search(r"\.(\d+)$", (m or {}).get("space") or "")
    return int(k.group(1)) if k else None


def sync(markers: list) -> List[str]:
    """In place: every player's key markers and power projection marker where
    the map puts them. Returns the changes, for the journal."""
    out = []
    for p in IE_PLAYERS:
        k = key_counts(markers, p)
        for kind, n, label in (("tkeys", k["t"], "territorial"), ("ckeys", k["c"], "colonial")):
            t = f"{p}_{kind}"
            m = next((x for x in markers if x.get("type") == t), None)
            cells = _numbered(f"pd.{p}.{kind}.")
            if not m or not cells:
                continue
            top = int(cells[-1].rsplit(".", 1)[1])
            want = f"pd.{p}.{kind}.{max(0, min(top, n))}"
            if m.get("space") != want and want in cells:
                was = _track_at(markers, t)
                m["space"] = want
                out.append(f"{_name(p)} {label} keys {was if was is not None else '?'} → {min(top, n)}")
    for p in IE_PLAYERS:
        m = next((x for x in markers if x.get("type") == f"{p}_pp"), None)
        pp = min(PP_TOP, power_projection(markers, p)["value"])
        if m and re.match(r"^vp\.\d+$", m.get("space") or "") and m["space"] != f"vp.{pp}":
            was = m["space"][3:]
            m["space"] = f"vp.{pp}"
            out.append(f"{_name(p)} power projection {was} → {pp}")
    return out


def refresh(db, game, user_id: Optional[int] = None, user_name: str = "system") -> List[str]:
    """Put the key and power projection markers where the map says, and
    journal the changes. IE with its map in use; nothing otherwise."""
    if getattr(game, "game_type_code", None) != "ie" or getattr(game, "status", None) not in ("active", None):
        return []
    gv = game.game_variables or {}
    ms = gv.get("ie_markers")
    if not (gv.get("ie_board") and isinstance(ms, list)):
        return []
    import copy
    markers = [copy.deepcopy(m) for m in ms if isinstance(m, dict)]
    changes = sync(markers)
    if not changes:
        return []
    gv = dict(gv)
    gv["ie_markers"] = markers
    game.game_variables = gv
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(game, "game_variables")
    db.flush()
    from .deck_engine import _log
    _log(db, game.id, game.current_turn or 1, user_id, user_name, "ie_tracks_from_map", {"changes": changes})
    return changes
