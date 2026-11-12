"""TM Diplomacy Phase, after the Negotiation Segment (9.3, 9.4).

Ransom Segment (9.3), all players at once:
  - the owner of each captured army leader ransoms him (one resource, taken at
    random by the captor, or one card he picks from his hand) and places him
    on a controlled home key, or leaves him captive;
  - the captor may instead release him, as agreed in the negotiations;
  - then, for every leader still captive, the captor may roll one die + the
    leader's Battle Rating: on 5 or more he draws a resource from the pool or
    puts Unrest in up to three home spaces of the leader's power.

War Segment (9.4), one player after another in impulse order:
  - CASTLE lists the declarations he may legally make (Diplomatic Status
    Display, 9.4 restrictions, 21.7) and their cost; he picks none, one or
    several and pays them with cards or CP resources (never Home cards or
    Mandatory Events; War Preparations pays them all);
  - a war on a Muslim power lets the Muslim player bring in his other power;
  - each minor power declared on is resolved at once: the Activate powers
    other than the declarer roll; the winner intervenes (the minor becomes his
    ally and he is at war with the declarer) or leaves it isolated. The
    declarer's influence marker on that minor is gone for the rest of the game.

The Headline Phase opens only when both segments are over.
State: game_variables.tm_dipl (this turn's), tm_dip_start (the chart at the
start of the turn, to know the peace made in the negotiations).
"""
from .rng import rng_for
import re
from typing import Optional

from sqlalchemy.orm import Session

from . import models
from . import deck_engine as de

MAJORS = ("nasrid", "north_africa", "portugal", "spain", "france")
MINORS = ("navarre", "venice", "genoa", "florence", "naples")      # the Papacy: 21.7, by card in the Action Phase
ORDER = ("muslim", "portugal", "spain", "france")
_ROW = {p: i for i, p in enumerate(MAJORS)}

# Diplomatic Status Display (Diplomacy Chart). int = CP; strings: NA, ALLIED,
# WAR (printed: never ends), CARD (the Papacy), PS (Portugal-Castile: 1, 4
# after Alcacovas, 6 after Tordesillas). A trailing * on Navarre: only two
# influence levels below another player.
_COST = {
    ("nasrid", "north_africa"): "ALLIED", ("nasrid", "portugal"): 3, ("nasrid", "spain"): "NA",
    ("nasrid", "france"): 4, ("nasrid", "navarre"): "3*", ("nasrid", "venice"): "NA",
    ("nasrid", "genoa"): "NA", ("nasrid", "florence"): "NA", ("nasrid", "naples"): "NA",
    ("north_africa", "portugal"): 1, ("north_africa", "spain"): 5, ("north_africa", "france"): 2,
    ("north_africa", "navarre"): "3*", ("north_africa", "venice"): 1, ("north_africa", "genoa"): 1,
    ("north_africa", "florence"): 2, ("north_africa", "naples"): 1,
    ("portugal", "spain"): "PS", ("portugal", "france"): 3, ("portugal", "navarre"): "3*",
    ("portugal", "venice"): 1, ("portugal", "genoa"): 1, ("portugal", "florence"): 1, ("portugal", "naples"): 3,
    ("spain", "france"): 2, ("spain", "navarre"): "4*", ("spain", "venice"): 1, ("spain", "genoa"): 1,
    ("spain", "florence"): 2, ("spain", "naples"): "NA",
    ("france", "navarre"): "4*", ("france", "venice"): 2, ("france", "genoa"): 1,
    ("france", "florence"): 2, ("france", "naples"): 1,
}
# Diplomatic Influence Table: Activate players in tie order, the Deactivate
# player, and which Muslim power a Muslim win activates (as on the Minor Powers tab).
MINOR_LINES = {
    "navarre": {"act": ["spain", "france", "portugal"], "deact": "muslim"},
    "venice": {"act": ["france", "spain", "muslim"], "deact": "portugal", "muslim": "north_africa"},
    "genoa": {"act": ["france", "spain", "muslim"], "deact": "portugal", "muslim": "nasrid"},
    "florence": {"act": ["france", "portugal", "spain"], "deact": "muslim"},
    "naples": {"act": ["spain", "portugal", "muslim"], "deact": "france", "muslim": "north_africa"},
}
INFL_START = {"navarre": {"spain": 1}, "venice": {"muslim": 1, "france": 2}, "genoa": {"portugal": 2},
              "florence": {"france": 1, "muslim": 2}, "naples": {"portugal": 1, "spain": 3}}
MAIN_POWER = {"muslim": "north_africa", "portugal": "portugal", "spain": "spain", "france": "france"}
WAR_PREPARATIONS = "TM-097"
NAMES = {"nasrid": "Nasrids", "north_africa": "North Africa", "portugal": "Portugal", "spain": "Spain",
         "france": "France", "navarre": "Navarre", "venice": "Venice", "genoa": "Genoa",
         "florence": "Florence", "naples": "Naples", "muslim": "Muslim"}


def player_of(power: str) -> Optional[str]:
    if power in ("nasrid", "north_africa"):
        return "muslim"
    if power in ("spain", "castile", "aragon"):
        return "spain"
    return power if power in ORDER else None


def powers_of(game: models.CastleGame, player: str) -> list:
    if player == "muslim":
        gv = game.game_variables or {}
        return ["north_africa"] + ([] if gv.get("nasrids_surrender") else ["nasrid"])
    return [player]


def _slot(a: str, b: str) -> str:
    if b in _ROW and (a not in _ROW or _ROW[b] < _ROW[a]):
        a, b = b, a
    return f"dip.{a}.{b}"


def _cost_raw(a: str, b: str):
    return _COST.get((a, b), _COST.get((b, a), "NA"))


def _markers(game) -> list:
    gv = game.game_variables or {}
    ms = gv.get("tm_markers")
    if not (gv.get("tm_board") and isinstance(ms, list)):
        ms = de._tm_board_def()["initial"]
    return [m for m in ms if isinstance(m, dict)]


def _minors(game) -> dict:
    raw = (game.game_variables or {}).get("tm_minors") or {}
    out = {}
    for m in MINORS:
        src = raw.get(m) if isinstance(raw.get(m), dict) else {}
        infl = {p: (src.get("infl") or {}).get(p, INFL_START[m].get(p, 0)) for p in ORDER}
        out[m] = dict(src, infl=infl, resolved=bool(src.get("resolved")), control=src.get("control"),
                      banned=list(src.get("banned") or []))
    return out


def relation(game, a: str, b: str) -> Optional[str]:
    """'war', 'allied' or None between a major and another power."""
    if b in MINORS or a in MINORS:
        maj, mn = (a, b) if b in MINORS else (b, a)
        ctrl = _minors(game)[mn].get("control")
        if ctrl and player_of(ctrl) == player_of(maj):
            return "allied"
    slot = _slot(a, b)
    for m in _markers(game):
        if m.get("kind") == "piece" and m.get("type") == "allied" and m.get("space") == slot:
            return "war" if m.get("face") == "back" else "allied"
    raw = _cost_raw(a, b)
    if raw == "WAR":
        return "war"
    if raw == "ALLIED":
        return "allied"
    return None


def chart_snapshot(game) -> dict:
    wars, allies = [], []
    for a in MAJORS:
        for b in MAJORS + MINORS:
            if a == b or (b in MAJORS and _ROW[b] < _ROW[a]):
                continue
            r = relation(game, a, b)
            if r == "war":
                wars.append(f"{a}.{b}")
            elif r == "allied":
                allies.append(f"{a}.{b}")
    return {"war": wars, "allied": allies}


def _key(a, b):
    if b in _ROW and (a not in _ROW or _ROW[b] < _ROW[a]):
        a, b = b, a
    return f"{a}.{b}"


def _cost(db, game, a: str, b: str):
    raw = _cost_raw(a, b)
    if raw == "PS":
        if de._tm_card_in_state(db, game, de.TM_TORDESILLAS_CARD, "removed") or \
                de._tm_card_in_state(db, game, de.TM_TORDESILLAS_CARD, "discarded"):
            return 6
        return 4 if (game.game_variables or {}).get("peace_alcacovas") else 1
    if isinstance(raw, str) and raw.endswith("*"):
        return int(raw[:-1])
    return raw


def dow_options(db: Session, game: models.CastleGame, player: str) -> list:
    """Every declaration this player's powers may make now, with its cost, and
    the ones he may not, with the reason."""
    gv = game.game_variables or {}
    turn = game.current_turn or 1
    start = gv.get("tm_dip_start") if (gv.get("tm_dip_start") or {}).get("turn") == turn else None
    mins = _minors(game)
    flags_fr = (((gv.get("tm_vp") or {}).get("flags") or {}).get("france") or {})
    out = []
    for by in powers_of(game, player):
        for tgt in MAJORS + MINORS:
            if tgt == by or player_of(tgt) == player:
                continue
            if tgt == "nasrid" and gv.get("nasrids_surrender"):
                continue
            raw = _cost_raw(by, tgt)
            why = None
            rel = relation(game, by, tgt)
            if rel == "war":
                continue                      # already at war: nothing to declare
            if raw in ("NA", "ALLIED", "WAR"):
                why = "not possible (N/A on the Diplomacy Chart)"
            elif raw == "CARD":
                why = "only in the Action Phase, by a random card (21.7)"
            elif rel == "allied":
                why = "allied with you"
            elif tgt in MINORS and mins[tgt].get("control"):
                why = f"allied to {NAMES.get(mins[tgt]['control'], mins[tgt]['control'])}: declare war on that power instead"
            elif tgt in MINORS and mins[tgt].get("resolved"):
                why = "already resolved this turn"
            elif start and _key(by, tgt) in start.get("war", []):
                why = "peace was made with it in this Diplomacy Phase"
            elif tgt == "spain" and by == "north_africa" and (not gv.get("muley_hacen_zahara") or turn in (2, 3)):
                why = "not before Muley Hacen Seizes Zahara, nor on Turns 2 and 3"
            elif tgt == "navarre":
                me = mins["navarre"]["infl"].get(player, 0)
                if not any(mins["navarre"]["infl"].get(p, 0) - me >= 2 for p in ORDER if p != player):
                    why = "only with your influence two levels below another player's"
            elif by == "france" and tgt in ("genoa", "florence", "venice") and not (
                    flags_fr.get("etaples") and flags_fr.get("senlis") and gv.get("treaty_barcelona")):
                why = "France needs the three treaties (Etaples, Barcelona, Senlis)"
            cost = None if why else _cost(db, game, by, tgt)
            out.append({"by": by, "target": tgt, "cost": cost, "why_not": why,
                        "minor": tgt in MINORS})
    return out


# ── state ───────────────────────────────────────────────────────────────────

def _negotiation_done(db: Session, game: models.CastleGame) -> bool:
    ph = db.query(models.CastleDiplomacyPhase).filter(
        models.CastleDiplomacyPhase.game_id == game.id,
        models.CastleDiplomacyPhase.turn_number == (game.current_turn or 1),
    ).first()
    return bool(ph and ph.status == "completed")


def _players(game) -> list:
    return [f for f in ORDER if de._tm_res_player(game, f)]


def _captives(game) -> list:
    d = de._tm_board_def()
    out = []
    for m in _markers(game):
        sp = str(m.get("space") or "")
        if m.get("kind") != "leader" or not sp.startswith("dungeon."):
            continue
        captor = sp.split(".", 1)[1]
        L = d["leaders"].get(m.get("id")) or {}
        owner = player_of(L.get("power") or "")
        out.append({"id": m.get("id"), "name": L.get("name", m.get("id")), "power": L.get("power"),
                    "battle": int(L.get("battle") or 0), "captor": captor,
                    "owner": owner if owner in ORDER and owner != captor else None,
                    "status": "open" if owner in ORDER and owner != captor else "kept", "roll": None})
    return out


def state(db: Session, game: models.CastleGame, uid=None, uname="system") -> Optional[dict]:
    """This turn's segments, created when the negotiations end. None when they
    do not apply (not TM, Turn 1, negotiations still open)."""
    if game.game_type_code != "tm" or (game.current_turn or 1) < 2:
        return None
    gv = game.game_variables or {}
    st = gv.get("tm_dipl")
    turn = game.current_turn or 1
    if isinstance(st, dict) and st.get("turn") == turn:
        return st
    if not _negotiation_done(db, game):
        return None
    if db.query(models.CastleHeadlinesPhase).filter(
            models.CastleHeadlinesPhase.game_id == game.id,
            models.CastleHeadlinesPhase.turn_number == turn).first():
        # this turn went on to the Headlines before these segments existed
        return {"turn": turn, "stage": "done", "captives": [], "war": {}}
    caps = _captives(game)
    st = {"turn": turn, "stage": "ransom", "captives": caps,
          "war": {"order": _players(game), "idx": 0, "step": "declare", "done": [], "queue": [], "cur": None}}
    _save(db, game, st)
    de._log(db, game.id, turn, uid, uname, "tm_dipl_started", {"turn": turn, "captives": len(caps)})
    _advance(db, game, st, uid, uname)
    return st


def _save(db, game, st):
    gv = dict(game.game_variables or {})
    gv["tm_dipl"] = st
    de._tm_save_gv(db, game, gv)


def done(db: Session, game: models.CastleGame) -> bool:
    """May the Headline Phase open?"""
    if game.game_type_code != "tm" or (game.current_turn or 1) < 2:
        return True
    st = state(db, game)
    return bool(st and st.get("stage") == "done")


def _advance(db, game, st, uid, uname):
    turn = game.current_turn or 1
    if st["stage"] == "ransom":
        open_ = [c for c in st["captives"] if c["status"] == "open"]
        rolls = [c for c in st["captives"] if c["status"] == "kept" and c["captor"] in ORDER
                 and (c["roll"] is None or (isinstance(c["roll"], dict) and c["roll"].get("ok") and not c["roll"].get("choice")))]
        if not open_ and not rolls:
            st["stage"] = "war"
            de._log(db, game.id, turn, uid, uname, "tm_dipl_war_started", {"turn": turn})
    if st["stage"] == "war":
        w = st["war"]
        # Every player takes his turn, even with nothing to declare: a turn
        # that also carries the Espionage question must look like any other.
        if w["step"] == "declare" and w["idx"] >= len(w["order"]):
            st["stage"] = "done"
            de._log(db, game.id, turn, uid, uname, "tm_dipl_done", {"turn": turn})
    _save(db, game, st)


# ── Ransom Segment ──────────────────────────────────────────────────────────

def _cap(st, lid):
    c = next((c for c in st["captives"] if c["id"] == lid), None)
    if not c:
        raise ValueError("That leader is not captive")
    return c


def _home_keys(game, power: str) -> list:
    d = de._tm_board_def()
    b = de._TmBoard(game, game.current_turn or 1)
    keys = [sid for sid, sp in d["spaces"].items() if sp.get("type") == "key"
            and power in (sp.get("home"), sp.get("home2")) and b.in_play(sid) and b.controller(sid) == power]
    best = de._tm_leader_home(b, power)      # key with most of his units first (8.1)
    if best in keys:
        keys = [best] + [k for k in keys if k != best]
    elif not keys and best:
        keys = [best]
    return keys


def _place_leader(game, lid: str, where: Optional[str]):
    gv = dict(game.game_variables or {})
    ms = [m for m in (gv.get("tm_markers") or []) if isinstance(m, dict)]
    for m in ms:
        if m.get("kind") == "leader" and m.get("id") == lid:
            if where:
                m["space"] = where
            else:
                ms.remove(m)          # nowhere to go: off the map until a home key is held
            break
    gv["tm_markers"] = ms
    return gv


def ransom(db: Session, game, player: str, lid: str, action: str, pay: Optional[str] = None,
           card_id: Optional[int] = None, key: Optional[str] = None, uid=None, uname="") -> dict:
    st = state(db, game)
    if not st or st["stage"] != "ransom":
        raise ValueError("The Ransom Segment is not open")
    c = _cap(st, lid)
    turn = game.current_turn or 1
    d = de._tm_board_def()
    if action == "release":
        if c["captor"] != player or c["status"] not in ("open", "kept") or c.get("roll"):
            raise ValueError("Only the captor can release him, before any roll")
        where = de._tm_leader_home(de._TmBoard(game, turn), c["power"])
        gv = _place_leader(game, lid, where)
        de._tm_save_gv(db, game, gv)
        c["status"] = "released"
        de._log(db, game.id, turn, uid, uname, "tm_leader_released", {
            "faction": player, "leader": c["name"], "owner": c["owner"],
            "space": (d["spaces"].get(where) or {}).get("name", where)})
    else:
        if c["owner"] != player or c["status"] != "open":
            raise ValueError("Not yours to ransom")
        if action == "keep":
            c["status"] = "kept"
            de._log(db, game.id, turn, uid, uname, "tm_ransom_declined", {"faction": player, "leader": c["name"]})
        elif action == "pay":
            payer = de._tm_res_player(game, player)
            captor = de._tm_res_player(game, c["captor"])
            if not payer or not captor:
                raise ValueError("Both players must be in the game")
            keys = _home_keys(game, c["power"])
            if key and key not in keys:
                raise ValueError("Place him on a home key his power controls")
            where = key or (keys[0] if keys else None)
            Q = db.query(models.CastleGameCardInstance).filter(
                models.CastleGameCardInstance.game_id == game.id,
                models.CastleGameCardInstance.state == "in_hand",
                models.CastleGameCardInstance.held_by_player_id == payer.id)
            if pay == "resource":
                res = Q.filter(models.CastleGameCardInstance.deck_type.in_(("naval", "caravan"))).all()
                if not res:
                    raise ValueError("You have no resource")
                inst = rng_for(db, game).choice(res, key=lambda i: i.id, why="TM 9.3 ransom resource")
                paid = {"type": "resource"}
            elif pay == "card":
                inst = Q.filter(models.CastleGameCardInstance.id == card_id).first()
                if not inst or inst.deck_type in ("naval", "caravan") or inst.card.is_home_card \
                        or inst.card.card_type == "home":
                    raise ValueError("Pick a card from your hand (not a Home card)")
                paid = {"type": "card", "card": inst.card.name}
            else:
                raise ValueError("Pay with a resource or a card")
            inst.held_by_player_id = captor.id
            gv = _place_leader(game, lid, where)
            de._tm_save_gv(db, game, gv)
            c["status"] = "ransomed"
            de._log(db, game.id, turn, uid, uname, "tm_ransom_paid", dict(paid, faction=player, captor=c["captor"],
                    leader=c["name"], space=(d["spaces"].get(where) or {}).get("name", where)),
                    card_instance_id=inst.id)
        else:
            raise ValueError("Unknown action")
    _advance(db, game, st, uid, uname)
    return st


def benefit(db: Session, game, player: str, lid: str, action: str, spaces: Optional[list] = None,
            uid=None, uname="") -> dict:
    """The captor's extra benefit for a leader still captive: roll or skip, and
    on 5+ a resource or Unrest in up to three home spaces of his power."""
    st = state(db, game)
    if not st or st["stage"] != "ransom":
        raise ValueError("The Ransom Segment is not open")
    c = _cap(st, lid)
    if c["captor"] != player or c["status"] != "kept":
        raise ValueError("Not your captive")
    if any(x["status"] == "open" for x in st["captives"]):
        raise ValueError("Wait until every ransom has been answered")
    turn = game.current_turn or 1
    d = de._tm_board_def()
    if action in ("roll", "skip"):
        if c["roll"] is not None:
            raise ValueError("Already decided")
        if action == "skip":
            c["roll"] = "skip"
        else:
            die = rng_for(db, game).die(why=f"TM 9.3 captive {lid}")
            tot = die + c["battle"]
            c["roll"] = {"die": die, "battle": c["battle"], "total": tot, "ok": tot >= 5}
            de._log(db, game.id, turn, uid, uname, "tm_captive_roll", {
                "faction": player, "leader": c["name"], "die": die, "battle": c["battle"], "total": tot, "ok": tot >= 5})
    elif action in ("resource", "unrest"):
        r = c["roll"]
        if not (isinstance(r, dict) and r.get("ok") and not r.get("choice")):
            raise ValueError("No benefit to take")
        if action == "resource":
            pl = de._tm_res_player(game, player)
            inst = de._lock_deck_rows(db.query(models.CastleGameCardInstance).filter(
                models.CastleGameCardInstance.game_id == game.id,
                models.CastleGameCardInstance.deck_type == "naval",
                models.CastleGameCardInstance.state == "in_deck",
            ).order_by(models.CastleGameCardInstance.draw_order.asc().nullslast(),
                  models.CastleGameCardInstance.id)).first()
            if not inst:
                raise ValueError("The naval pool is empty")
            inst.state, inst.held_by_player_id = "in_hand", pl.id
            db.flush()
            r["choice"] = "resource"
            de._log(db, game.id, turn, uid, uname, "tm_captive_benefit", {
                "faction": player, "leader": c["name"], "choice": "resource"})
            de._tm_reveal_resource(db, game, inst, player, uid, uname, now=True)
        else:
            opts = unrest_options(game, c["power"])
            sel = [s for s in (spaces or []) if s in opts][:3]
            if not sel:
                raise ValueError("Pick up to three of his power's home spaces")
            gv = dict(game.game_variables or {})
            ms = [m for m in (gv.get("tm_markers") or []) if isinstance(m, dict)]
            ms += [{"kind": "status", "type": "unrest", "space": s} for s in sel]
            gv["tm_markers"] = ms
            de._tm_save_gv(db, game, gv)
            r["choice"] = "unrest"
            r["spaces"] = sel
            de._log(db, game.id, turn, uid, uname, "tm_captive_benefit", {
                "faction": player, "leader": c["name"], "choice": "unrest",
                "spaces": [(d["spaces"].get(s) or {}).get("name", s) for s in sel]})
    else:
        raise ValueError("Unknown action")
    _advance(db, game, st, uid, uname)
    return st


def unrest_options(game, power: str) -> list:
    d = de._tm_board_def()
    b = de._TmBoard(game, game.current_turn or 1)
    have = {m.get("space") for m in b.markers if m.get("kind") == "status" and m.get("type") == "unrest"}
    return [sid for sid, sp in d["spaces"].items()
            if power in (sp.get("home"), sp.get("home2")) and b.in_play(sid) and sid not in have]


# ── War Segment ─────────────────────────────────────────────────────────────

def _set_relation(gv: dict, a: str, b: str, rel: str):
    slot = _slot(a, b)
    ms = [m for m in (gv.get("tm_markers") or []) if isinstance(m, dict)
          and not (m.get("kind") == "piece" and m.get("type") == "allied" and m.get("space") == slot)]
    m = {"kind": "piece", "type": "allied", "space": slot}
    if rel == "war":
        m["face"] = "back"
    ms.append(m)
    gv["tm_markers"] = ms


def _payment_cards(db, game, player: str) -> list:
    pl = de._tm_res_player(game, player)
    rows = db.query(models.CastleGameCardInstance).filter(
        models.CastleGameCardInstance.game_id == game.id,
        models.CastleGameCardInstance.state == "in_hand",
        models.CastleGameCardInstance.held_by_player_id == pl.id).all() if pl else []
    out = []
    for i in rows:
        c = i.card
        if not c:
            continue
        if i.deck_type in ("naval", "caravan"):
            if (c.ops_value or 0) > 0:
                out.append({"id": i.id, "name": c.name, "cp": c.ops_value, "resource": True})
            continue
        if c.is_home_card or c.card_type == "home" or de._is_mandatory(c):
            continue
        out.append({"id": i.id, "name": c.name, "nid": c.card_natural_id, "cp": c.ops_value or 0,
                    "war_prep": c.card_natural_id == WAR_PREPARATIONS})
    return out


def declare(db: Session, game, player: str, decls: list, pay: list, uid=None, uname="",
            espionage: Optional[dict] = None) -> dict:
    """decls: [{'by': power, 'target': power}], [] for none. pay: card ids.
    espionage: the holder's private answer {use, target}, given with his turn."""
    st = state(db, game)
    if not st or st["stage"] != "war" or st["war"]["step"] != "declare":
        raise ValueError("The War Segment is not waiting for declarations")
    w = st["war"]
    if w["order"][w["idx"]] != player:
        raise ValueError(f"It is {NAMES[w['order'][w['idx']]]}'s turn to declare")
    turn = game.current_turn or 1
    from . import tm_espionage
    if tm_espionage.holder(db, game) == player:
        e = espionage or {}
        use = bool(e.get("use"))
        if use:
            esp_inst = tm_espionage._inst(db, game)
            if esp_inst and esp_inst.id in (pay or []):
                raise ValueError("You cannot pay with Espionage and also play it before the Headlines")
        tm_espionage.decide(db, game, player, use, e.get("target") if use else None)
        st = state(db, game)
        w = st["war"]
    if not decls:
        de._log(db, game.id, turn, uid, uname, "tm_dow_none", {"faction": player})
        w["done"].append(player)
        w["idx"] += 1
        _advance(db, game, st, uid, uname)
        return st
    opts = {(o["by"], o["target"]): o for o in dow_options(db, game, player)}
    legal = {k: o for k, o in opts.items() if o["cost"] is not None}
    seen = set()
    per_target = {}
    for dc in decls:
        k = (dc.get("by"), dc.get("target"))
        if k not in legal:
            why = (opts.get(k) or {}).get("why_not") or "already at war, or not a power you can target"
            raise ValueError(f"{NAMES.get(k[0], k[0])} cannot declare war on {NAMES.get(k[1], k[1])}: {why}")
        if k in seen:
            continue
        seen.add(k)
        per_target[k[1]] = max(per_target.get(k[1], 0), legal[k]["cost"])   # 9.4 step 3: the higher cost only
    total = sum(per_target.values())
    cards = {c["id"]: c for c in _payment_cards(db, game, player)}
    if any(p not in cards for p in pay):
        raise ValueError("Pay with cards or CP resources from your hand (not Home cards or Mandatory Events)")
    warprep = any(cards[p].get("war_prep") for p in pay)
    paid = sum(cards[p]["cp"] for p in pay)
    if not warprep and paid < total:
        raise ValueError(f"The declarations cost {total} CP; the cards chosen give {paid}")
    for p in pay:
        inst = db.query(models.CastleGameCardInstance).filter(models.CastleGameCardInstance.id == p).first()
        inst.state, inst.held_by_player_id = "discarded", None
    db.flush()
    gv = dict(game.game_variables or {})
    mins = dict(gv.get("tm_minors") or {})
    for by, tgt in seen:
        _set_relation(gv, by, tgt, "war")
        if tgt in MINORS:
            mv = dict(mins.get(tgt) or {})
            infl = dict(mv.get("infl") or {p: INFL_START[tgt].get(p, 0) for p in ORDER})
            infl[player] = 0
            mv["infl"] = infl
            mv["banned"] = sorted(set(mv.get("banned") or []) | {player})
            mins[tgt] = mv
    gv["tm_minors"] = mins
    de._tm_save_gv(db, game, gv)
    de._log(db, game.id, turn, uid, uname, "tm_dow", {
        "faction": player, "wars": [{"by": NAMES[b], "target": NAMES[t]} for b, t in sorted(seen)],
        "cost": total, "paid": [cards[p]["name"] for p in pay], "war_preparations": warprep})
    # the Muslim may bring in his other power (9.4 1a); the minors resolve (step 4)
    muslim_hit = sorted({t for _b, t in seen if t in ("nasrid", "north_africa")})
    w["queue"] = [t for _b, t in sorted(seen) if t in MINORS]
    w["declarer"] = player
    w["by_of"] = {t: b for b, t in seen}
    if muslim_hit and player != "muslim":
        other = "nasrid" if muslim_hit[0] == "north_africa" else "north_africa"
        dclr = w["by_of"][muslim_hit[0]]
        if other in powers_of(game, "muslim") and relation(game, dclr, other) != "war" and _cost_raw(dclr, other) not in ("NA", "ALLIED", "WAR"):
            w["step"] = "muslim_join"
            w["cur"] = {"declarer_power": dclr, "other": other}
            _save(db, game, st)
            return st
    _next_minor(db, game, st, uid, uname)
    return st


def muslim_join(db: Session, game, player: str, join: bool, uid=None, uname="") -> dict:
    st = state(db, game)
    w = (st or {}).get("war") or {}
    if not st or w.get("step") != "muslim_join" or player != "muslim":
        raise ValueError("Nothing to answer")
    cur = w["cur"]
    turn = game.current_turn or 1
    if join:
        gv = dict(game.game_variables or {})
        _set_relation(gv, cur["declarer_power"], cur["other"], "war")
        de._tm_save_gv(db, game, gv)
    de._log(db, game.id, turn, uid, uname, "tm_dow_muslim_join", {
        "faction": "muslim", "join": join, "power": NAMES[cur["other"]], "against": NAMES[cur["declarer_power"]]})
    w["step"], w["cur"] = "declare", None
    _next_minor(db, game, st, uid, uname)
    return st


def _next_minor(db, game, st, uid, uname):
    """Resolve the next minor declared on (21.6 1a, without the declarer and the
    Deactivate player), then hand the choice to the winner."""
    w = st["war"]
    turn = game.current_turn or 1
    while w["queue"]:
        m = w["queue"].pop(0)
        mins = _minors(game)
        L = MINOR_LINES[m]
        comps = [p for p in L["act"] if p != w["declarer"] and de._tm_res_player(game, p)]
        if not comps:
            _resolved(db, game, m)
            de._log(db, game.id, turn, uid, uname, "tm_minor_dow_resolved", {"minor": NAMES[m], "rolls": [], "winner": None})
            continue
        rolls = []
        for p in comps:
            die = rng_for(db, game).die(why=f"TM 9.4 intervention in {m}: {p}")
            rolls.append({"faction": p, "die": die, "infl": mins[m]["infl"].get(p, 0),
                          "total": die + mins[m]["infl"].get(p, 0)})
        best = max(r["total"] for r in rolls)
        winner = next(p for p in L["act"] if any(r["faction"] == p and r["total"] == best for r in rolls))
        de._log(db, game.id, turn, uid, uname, "tm_minor_dow_resolved", {
            "minor": NAMES[m], "rolls": rolls, "winner": winner, "declarer": w["declarer"]})
        w["step"] = "intervene"
        w["cur"] = {"minor": m, "winner": winner, "rolls": rolls, "declarer_power": w["by_of"][m]}
        _save(db, game, st)
        return
    w["done"].append(w["declarer"])
    w["idx"] += 1
    w["step"], w["cur"], w["declarer"] = "declare", None, None
    _advance(db, game, st, uid, uname)


def _resolved(db, game, m):
    gv = dict(game.game_variables or {})
    mins = dict(gv.get("tm_minors") or {})
    mv = dict(mins.get(m) or {})
    mv["resolved"] = True
    mins[m] = mv
    gv["tm_minors"] = mins
    de._tm_save_gv(db, game, gv)


def intervene(db: Session, game, player: str, yes: bool, uid=None, uname="") -> dict:
    st = state(db, game)
    w = (st or {}).get("war") or {}
    if not st or w.get("step") != "intervene" or (w.get("cur") or {}).get("winner") != player:
        raise ValueError("Nothing to answer")
    cur = w["cur"]
    m = cur["minor"]
    turn = game.current_turn or 1
    d = de._tm_board_def()
    moved = []
    if yes:
        power = MINOR_LINES[m].get("muslim", "north_africa") if player == "muslim" else MAIN_POWER[player]
        gv = dict(game.game_variables or {})
        mins = dict(gv.get("tm_minors") or {})
        mv = dict(mins.get(m) or {})
        mv["control"] = power
        mins[m] = mv
        gv["tm_minors"] = mins
        _set_relation(gv, power, cur["declarer_power"], "war")
        # the minor's own spaces pass to its new ally (as the Minor Powers tab does)
        ms = [x for x in (gv.get("tm_markers") or []) if isinstance(x, dict)]
        b = de._TmBoard(game, turn)
        for sid, sp in d["spaces"].items():
            if b.controller(sid) == m and (sp.get("home") == m or any(
                    x.get("kind") == "control" and x.get("space") == sid and x.get("power") == m for x in ms)):
                de._tm_set_control(ms, d, sid, power)
                moved.append(sp.get("name", sid))
        gv["tm_markers"] = ms
        de._tm_save_gv(db, game, gv)
    _resolved(db, game, m)
    de._log(db, game.id, turn, uid, uname, "tm_minor_intervention", {
        "faction": player, "minor": NAMES[m], "intervene": yes, "against": NAMES[cur["declarer_power"]],
        "spaces": moved})
    w["step"], w["cur"] = "declare", None
    _next_minor(db, game, st, uid, uname)
    return st


def skip(db: Session, game, uid=None, uname="") -> dict:
    """Moderator: close both segments (when the players did them by hand)."""
    st = state(db, game) or {"turn": game.current_turn or 1, "captives": [], "war": {}}
    st["stage"] = "done"
    _save(db, game, st)
    de._log(db, game.id, game.current_turn or 1, uid, uname, "tm_dipl_done", {"turn": st["turn"], "by_hand": True})
    return st


# ── what one player sees ────────────────────────────────────────────────────

def view(db: Session, game, me: Optional[str]) -> Optional[dict]:
    st = state(db, game)
    if not st:
        return None
    d = de._tm_board_def()
    sname = lambda s: (d["spaces"].get(s) or {}).get("name", s)
    out = {"turn": st["turn"], "stage": st["stage"], "captives": [], "war": None, "names": NAMES}
    for c in st["captives"]:
        x = dict(c)
        if me and c["owner"] == me and c["status"] == "open":
            x["keys"] = [{"id": k, "name": sname(k)} for k in _home_keys(game, c["power"])]
        if me and c["captor"] == me and isinstance(c["roll"], dict) and c["roll"].get("ok") and not c["roll"].get("choice"):
            x["unrest_options"] = [{"id": s, "name": sname(s)} for s in unrest_options(game, c["power"])]
            x["pool"] = db.query(models.CastleGameCardInstance).filter(
                models.CastleGameCardInstance.game_id == game.id,
                models.CastleGameCardInstance.deck_type == "naval",
                models.CastleGameCardInstance.state == "in_deck").count()
        out["captives"].append(x)
    if me in ORDER:
        pl = de._tm_res_player(game, me)
        if pl and any(c["owner"] == me and c["status"] == "open" for c in st["captives"]):
            rows = db.query(models.CastleGameCardInstance).filter(
                models.CastleGameCardInstance.game_id == game.id,
                models.CastleGameCardInstance.state == "in_hand",
                models.CastleGameCardInstance.held_by_player_id == pl.id).all()
            out["ransom_cards"] = [{"id": i.id, "name": i.card.name} for i in rows
                                   if i.deck_type not in ("naval", "caravan") and not i.card.is_home_card and i.card.card_type != "home"]
            out["has_resource"] = any(i.deck_type in ("naval", "caravan") for i in rows)
    w = st.get("war") or {}
    if st["stage"] in ("war", "done") and w:
        cur = w.get("idx", 0) < len(w.get("order") or []) and w["order"][w["idx"]]
        out["war"] = {"order": w.get("order"), "current": cur if st["stage"] == "war" else None,
                      "step": w.get("step"), "done": w.get("done"), "cur": w.get("cur")}
        if me and st["stage"] == "war" and w.get("step") == "declare" and cur == me:
            out["war"]["options"] = dow_options(db, game, me)
            out["war"]["pay_cards"] = _payment_cards(db, game, me)
            from . import tm_espionage
            if tm_espionage.holder(db, game) == me:
                out["war"]["espionage"] = {"opponents": [f for f in ORDER if f != me and de._tm_res_player(game, f)]}
    return out
