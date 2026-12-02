"""Tanto Monta: each player's VP, worked out by the server from the map.

Until November 2026 every browser worked the VP out (tm-map.js, computeVP) and
saved them; two tabs on different versions of the code overwrote each other
for days (France 17 <-> 18). Now the server works them out, the same way, and
the browser only shows them: every write to a TM game ends with ``refresh``,
and VP sent by a browser are ignored.

The sum, as computeVP has it (rules 22.3):
  * each key and strategic space in play, not in unrest or plague, held by a
    player's power: 1 VP, 2 for a key that is a home key of France, North
    Africa or Portugal held by that same power;
  * the VP markers on the player's card (game_variables.tm_vp.store), the old
    Roussillon markers left out;
  * Muslim: the corsair track (0..12);
  * Spain: -1 per Nasrid Resistance the server has recorded;
  * Roussillon: 1 to whoever (Spain or France) holds both Perpignan and Ceret.
Berber spaces enter play on turn 4.
"""
from typing import Dict, Optional

PLAYERS = ("muslim", "portugal", "spain", "france")
SPANISH = {"castile", "aragon", "spain"}
ROUSSILLON_VP = {"vp_roussillon_f", "vp_roussillon_s"}
DOUBLE_HOME = {"france", "north_africa", "portugal"}
VP_START_STORE = {"muslim": [{"type": "vp_granada", "vp": 1}, {"type": "vp_anfa_m", "vp": 1}],
                  "portugal": [], "spain": [], "france": []}


class _Map:
    def __init__(self, gv: dict, turn: int):
        from .deck_engine import _tm_board_def
        d = _tm_board_def()
        self.spaces, self.powers, self.turn = d["spaces"], d["powers"], turn
        ms = gv.get("tm_markers")
        ms = ms if isinstance(ms, list) else d["initial"]
        self.markers = [m for m in ms if isinstance(m, dict)]
        self.ctrl = {}
        for m in self.markers:                     # the first marker on a space counts, as in the browser
            if m.get("kind") == "control" and m.get("space") not in self.ctrl:
                self.ctrl[m.get("space")] = m.get("power")

    def controller(self, sid):
        sp = self.spaces.get(sid)
        p = self.ctrl.get(sid) or (sp or {}).get("home") or None
        if p and sp and p in SPANISH:
            hs = (sp.get("home"), sp.get("home2"))
            return "castile" if "castile" in hs else "aragon" if "aragon" in hs else "spain"
        return p

    def player_of(self, power):
        if not power:
            return None
        if power in SPANISH:
            return "spain"
        return (self.powers.get(power) or {}).get("player") or None

    def in_play(self, sp):
        return not (sp.get("berber") and self.turn < 4)


def _num(x) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def compute(gv: dict, turn: int) -> Dict[str, dict]:
    """Each player's VP and where they come from."""
    gv = gv or {}
    mp = _Map(gv, turn)
    out = {p: {"base": 0, "items": 0, "corsairs": 0, "nasrid": 0, "roussillon": 0, "spaces": []} for p in PLAYERS}
    blocked = {m.get("space") for m in mp.markers
               if m.get("kind") == "status" and m.get("type") in ("unrest", "plague")}
    for sid, sp in mp.spaces.items():
        if sp.get("type") not in ("key", "strategic") or not mp.in_play(sp) or sid in blocked:
            continue
        who = mp.controller(sid)
        pl = mp.player_of(who)
        if pl not in out:
            continue
        two = sp.get("type") == "key" and who in DOUBLE_HOME and who in (sp.get("home"), sp.get("home2"))
        out[pl]["base"] += 2 if two else 1
        out[pl]["spaces"].append(sid)
    # Ottomans Seize Otranto (TM-023): 2 VP to the Muslim while he holds Otranto
    if gv.get("otranto_seized") and mp.player_of(mp.controller("otranto")) == "muslim" and "otranto" not in blocked:
        out["muslim"]["base"] += 2
        out["muslim"]["spaces"].append("otranto")
    # 20.4 Resistance of the Beltranejos: Tui is a key worth 1 VP to Portugal while the Beltranejos hold it
    if gv.get("tui_key") and mp.controller("tui") == "beltranejos" and "tui" not in blocked:
        out["portugal"]["base"] += 1
        out["portugal"]["spaces"].append("tui")
    raw = gv.get("tm_vp")
    tv = raw if isinstance(raw, dict) else {"store": VP_START_STORE, "corsairs": 0}
    store = tv.get("store") if isinstance(tv.get("store"), dict) else {}
    corsairs = int(max(0, min(12, _num(tv.get("corsairs")))))
    nres = len(gv.get("tm_nasrid_resistance") or [])
    a, b = mp.player_of(mp.controller("perpignan")), mp.player_of(mp.controller("ceret"))
    rous = a if a and a == b and a in ("spain", "france") else None
    for p in PLAYERS:
        items = [x for x in (store.get(p) or []) if isinstance(x, dict) and x.get("type") not in ROUSSILLON_VP]
        o = out[p]
        o["items"] = sum(_num(x.get("vp")) for x in items)
        o["corsairs"] = corsairs if p == "muslim" else 0
        o["nasrid"] = -nres if p == "spain" else 0
        o["roussillon"] = 1 if p == rous else 0
        total = o["base"] + o["items"] + o["corsairs"] + o["nasrid"] + o["roussillon"]
        o["total"] = int(total) if float(total).is_integer() else total
    return out


def totals(gv: dict, turn: int) -> Dict[str, int]:
    return {p: v["total"] for p, v in compute(gv, turn).items()}


def refresh(db, game, user_id: Optional[int] = None, user_name: str = "system",
            turn: Optional[int] = None) -> Dict[str, int]:
    """Set each TM player's current_vp to what the map gives, and journal the
    changes. Returns the changes {faction: new VP}."""
    if getattr(game, "game_type_code", None) != "tm" or getattr(game, "status", None) not in ("active", None):
        return {}
    from . import models as m
    from .deck_engine import _log
    t = turn if turn is not None else (game.current_turn or 1)
    gv0 = game.game_variables or {}
    if gv0.get("tui_key") and _Map(gv0, t).controller("tui") != "beltranejos":
        # 20.4: once another power holds Tui, the square marker goes and it is a simple space again
        from .deck_engine import _tm_save_gv
        _tm_save_gv(db, game, dict(gv0, tui_key=False))
        _log(db, game.id, t, user_id, user_name, "tm_tui_key_lost", {})
    want = totals(game.game_variables or {}, t)
    players = db.query(m.CastleGamePlayer).filter(m.CastleGamePlayer.game_id == game.id,
                                                   m.CastleGamePlayer.faction.in_(PLAYERS)).all()
    new, old = {}, {}
    for p in players:
        v = want.get(p.faction)
        if v is not None and p.current_vp != v:
            old[p.faction], new[p.faction] = p.current_vp, v
            p.current_vp = v
    if new:
        db.flush()
        _log(db, game.id, game.current_turn or 1, user_id, user_name, "tm_vp_from_map", {"vp": new, "old_vp": old})
    return new
