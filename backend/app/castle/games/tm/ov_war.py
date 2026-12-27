"""TM: the Ottoman-Venetian War (TM-129; 20.9 of the printed rulebook), a naval
Foreign War fought between Christian and Muslim naval units on its card.

When the event is played:
  - one Venetian and one Spanish squadron (the crossed-swords counters) and three
    Ottoman squadrons go onto the card; the Great Captain joins the Christians
    (even captured, besieged or off the map); Kemal Reis joins the Muslims (his
    Battle Rating 1 side): taken off the map if he was there, or back just for
    this war if Barbarossa had replaced him;
  - Venice allied to the Muslim is deactivated; the Venetian squadron is then
    Portugal's, as when Venice is neutral; while Venice is a Christian power's
    ally, that power fights it;
  - the player of the event may fight a first round for free.

A round (Fight Foreign War, 1 CP; a Christian may spend 2 for the Great Captain's
second die): every naval unit rolls 2 dice for its side, Kemal Reis 1, the Great
Captain 1 (2 on the free first round of an event played by a Christian, or for
2 CP), the side that acts 1 more. A 5 or 6 hits; every two full hits sink one
enemy unit. No retreat, leaders never die, units sunk leave the game; the player
spending the CP chooses the Christian losses.

When only one side has units (20.9): the survivors go home, one port per winning
power (the Spanish one to a Spanish-held port in Italy or Sicily; the Venetian one
to Venice; the Ottomans, as squadrons or corsairs, to one Berber home port or
Otranto if the Muslim holds it), each with one regular (Aragonese, Venetian,
Ottoman); Kemal Reis goes home (with the fleet if the Muslims won) unless
Barbarossa had replaced him; the Great Captain to an Aragonese or Castilian home
space under control and not besieged; the VP (Christians: Spain 1 and the power
of the Venetian squadron 1; the Muslim 2); the card leaves the game.

gv["tm_ov_war"] holds the war. The answers (the free round, the Christian losses,
the way home) are asked through the card's event form (events.py).
"""
import copy
from typing import List, Optional

from ... import deck_engine as de
from . import engagement as E
from . import moves as mv

BOX = "ottoman_venetian_war"
GC, KEMAL, BARBAROSSA = "gran_capitan", "kemal_reis", "barbarossa"
SPAIN_NS, VENICE_NS, OTTOMAN_NS = "spain.nsw", "venice.nsw", "ottoman.ns"
REGULAR = {"spain": "aragon.reg.1w", "venice": "venice.reg.1w"}
CHRISTIAN = ("spain", "venice")
NAME = {"spain": "Spanish", "venice": "Venetian", "ottoman": "Ottoman"}


def _ms(gv: dict) -> list:
    gv.setdefault("tm_markers", [])
    return gv["tm_markers"]


def _d():
    return de._tm_board_def()


def state(gv: dict) -> Optional[dict]:
    s = gv.get("tm_ov_war")
    return s if isinstance(s, dict) and s.get("active") else None


def venice_barred(gv: dict, m: str, player: Optional[str]) -> bool:
    """20.9: while the war is fought, Venice 'will not be able to ally to the Muslim player':
    he still rolls in its status checks; winning one takes Venice from its ally (21.6 step 4) but
    does not make it his: Venice is left inactive."""
    return m == "venice" and player == "muslim" and state(gv) is not None


def _power(m: dict) -> Optional[str]:
    return de._tm_unit_power(m, _d())


def ships(gv: dict, side: str) -> List[dict]:
    """The naval units on the card of one side ('christian' or 'muslim')."""
    want = CHRISTIAN if side == "christian" else ("ottoman",)
    return [m for m in _ms(gv) if m.get("space") == BOX and m.get("kind") == "unit" and _power(m) in want]


def _leader_on(gv: dict, lid: str) -> bool:
    return any(m.get("kind") == "leader" and m.get("id") == lid and m.get("space") == BOX for m in _ms(gv))


def venice_by(gv: dict) -> str:
    """Who fights the Venetian squadron: Venice's Christian ally; Portugal if Venice has none."""
    from . import minors as MN
    st = MN.minor_state(gv, "venice", _d()["powers"])
    p = E.player_of(MN.ally_power("venice", gv, st))
    return p if p in ("spain", "france", "portugal") else "portugal"


def fighters(gv: dict) -> List[str]:
    """The players who may take the Fight Foreign War action now."""
    out = []
    for m in ships(gv, "christian"):
        p = "spain" if _power(m) == "spain" else venice_by(gv)
        if p not in out:
            out.append(p)
    if ships(gv, "muslim"):
        out.append("muslim")
    return out


def setup(port, player: str) -> dict:
    """The war begins: the units and leaders onto the card."""
    from . import minors as MN
    gv = port.gv()
    rep = {"player": player}
    ms = _ms(gv)
    ms += [{"kind": "unit", "space": BOX, "ctype": SPAIN_NS, "v": 1, "face": "S"},
           {"kind": "unit", "space": BOX, "ctype": VENICE_NS, "v": 1, "face": "S"}]
    ms += [{"kind": "unit", "space": BOX, "ctype": OTTOMAN_NS, "v": 1, "face": "S"} for _ in range(3)]
    gc = next((m for m in ms if m.get("kind") == "leader" and m.get("id") == GC), None)
    rep["great_captain"] = gc.get("space") if gc else None
    if gc is None:
        ms.append({"kind": "leader", "id": GC, "space": BOX})
    else:
        gc["space"] = BOX                               # even captured, besieged or off the map
    barbarossa = any(m.get("kind") == "leader" and m.get("id") == BARBAROSSA for m in ms)
    kemal = next((m for m in ms if m.get("kind") == "leader" and m.get("id") == KEMAL), None)
    if kemal is None:
        ms.append({"kind": "leader", "id": KEMAL, "space": BOX})
    else:
        kemal["space"] = BOX
    gv["tm_markers"] = ms
    # Venice allied to the Muslim: deactivated for the war (and Portugal fights its squadron)
    st = MN.minor_state(gv, "venice", _d()["powers"])
    if E.player_of(MN.ally_power("venice", gv, st)) == "muslim":
        from .events import deactivate
        off = deactivate(gv, "venice", port.turn())
        rep["venice_deactivated"] = True
        rep.update({k: off[k] for k in ("displaced", "returned") if off.get(k)})
    gv["tm_ov_war"] = {"active": True, "player": player, "kemal_back": barbarossa, "since_turn": port.turn()}
    port.save_gv(gv)
    rep["venice_by"] = venice_by(gv)
    port.log("tm_ov_war_start", rep)
    return rep


def _hits(dice: list) -> int:
    return sum(1 for x in dice if x >= 5)


def fought_now(gv: dict, turn: int) -> bool:
    """20.9: "another Fight Foreign War action in a future impulse": the war was already fought in the
    impulse under way, the free action when the card is played included (the owner's ruling, 25 Dec 2026)."""
    from . import impulses as IMP
    imp = IMP.impulse_of(gv.get("tm_impulse"), turn)
    return bool(imp) and list((state(gv) or {}).get("fought") or []) == [turn, int(imp.get("n") or 0)]


ARQ = "TM-042"


def _arq_players(port, gv: dict) -> List[str]:
    """Who is asked for Arquebusiers before the dice ("the usual rules for naval combat", 20.9; 6.1):
    the players with units on the card, as in any combat (windows.COMBAT_GROUP: always, unless the
    player set otherwise in Combat cards management, or has nothing in hand but Home cards)."""
    from . import windows as W
    if not callable(getattr(port, "has_cards", None)):
        return []
    out = []
    for p in fighters(gv):
        st = {"step": "n_catt" if p != "muslim" else "n_cdef", "to": BOX, "picks": [], "turn": port.turn(), "mover": p}
        if W.wants(gv, st, p, port.holds, port.has_cards):
            out.append(p)
    return out


def _ask_arq(todo: List[str], data: dict) -> dict:
    return {"title": "Ottoman-Venetian War: Combat cards",
            "text": "Before the dice of this round: Arquebusiers, 3 more dice for your side (4 with the Great Captain on it).",
            "fields": [{"key": "arq", "label": "Arquebusiers", "min": 1, "max": 1,
                        "options": [{"value": "no", "label": "No Combat card"}, {"value": "yes", "label": "Play Arquebusiers"}]}],
            "who": todo[0], "data": dict(data, step="ov_arq", todo=todo)}


def arquebusiers(port, data: dict, yes: bool) -> Optional[dict]:
    """The answer of the player asked; then the next one's, or the round."""
    who = data["todo"][0]
    if yes:
        side = "muslim" if who == "muslim" else "christian"
        if side in data["played"]:
            raise E.Refused("Already played in this combat")
        if not port.holds(who, ARQ):
            raise E.Refused("Arquebusiers is not in your hand")
        name = port.play_out(who, ARQ)
        port.log("tm_naval_card", {"player": who, "card": name, "effect": "more dice in the Ottoman-Venetian War (20.9)"})
        data = dict(data, played=data["played"] + [side])
    todo = [p for p in data["todo"][1:] if ("muslim" if p == "muslim" else "christian") not in data["played"]]
    if todo:
        return _ask_arq(todo, data)
    return fight(port, data["actor"], cp=data["cp"], first=data["first"], arq=data["played"])


def fight(port, actor: str, cp: int = 1, first: bool = False, arq: Optional[list] = None) -> Optional[dict]:
    """One round. Returns a form when a player must choose (a Combat card, the Christian losses,
    the way home), else None. arq: the sides that played Arquebusiers (None: not asked yet)."""
    gv = port.gv()
    st = state(gv)
    if not st:
        raise E.Refused("The Ottoman-Venetian War is not being fought")
    if not first and actor not in fighters(gv):
        raise E.Refused("Only a player with a naval unit on the Ottoman-Venetian War card fights it")
    from . import impulses as IMP
    imp = IMP.impulse_of(gv.get("tm_impulse"), port.turn()) or {}
    gv["tm_ov_war"] = dict(st, fought=[port.turn(), int(imp.get("n") or 0)])     # once an impulse (fought_now)
    side = "muslim" if actor == "muslim" else "christian"
    if arq is None:
        todo = _arq_players(port, gv)
        if todo:
            port.save_gv(gv)                          # the war is fought in this impulse from now on
            return _ask_arq(todo, {"actor": actor, "cp": cp, "first": first, "played": []})
    cs, ms_ = ships(gv, "christian"), ships(gv, "muslim")
    gc = _leader_on(gv, GC)
    gc_dice = (2 if (first and st["player"] != "muslim") or (cp >= 2 and side == "christian") else 1) if gc else 0
    nc = 2 * len(cs) + gc_dice + (1 if side == "christian" else 0)
    nc += (4 if gc else 3) if "christian" in (arq or ()) else 0      # TM-042, and its die for the Great Captain
    nm = (3 if "muslim" in (arq or ()) else 0) + 2 * len(ms_) + (1 if _leader_on(gv, KEMAL) else 0) + (1 if side == "muslim" else 0)
    cd = port.roll(nc, "TM 20.9 Ottoman-Venetian War: the Christians")
    md = port.roll(nm, "TM 20.9 Ottoman-Venetian War: the Muslims")
    r = {"actor": actor, "side": side, "first": first, "gc_dice": gc_dice, "cd": cd, "md": md}
    if _ask_admiralty(port, gv, r):
        return None                                   # the round goes on in after_admiralty
    return _sink(port, gv, r)


def _ask_admiralty(port, gv: dict, r: dict) -> bool:
    """TM-047: 5 extra dice "in a naval combat ... Play after seeing both sides rolls", in the window of any naval
    combat (16.2), for whoever asked to be asked there. The attacker is the side that acts."""
    from . import windows as W
    if E.state(gv) or gv.get("tm_event_queue") or not callable(getattr(port, "holds", None)):
        return False
    sides = {"christian": sorted({_power(m) for m in ships(gv, "christian")}), "muslim": ["ottoman"]}
    dice = {"christian": r["cd"], "muslim": r["md"]}
    att, dfn = r["side"], "muslim" if r["side"] == "christian" else "christian"
    st = {"id": int(((gv.get("tm_engagement") or {}).get("id") or 0)) + 1, "kind": "ov_war", "turn": port.turn(),
          "mover": r["actor"], "powers": sides[att], "from": BOX, "to": BOX, "picks": [], "round": r,
          "fight": {"att_powers": sides[att], "def_powers": sides[dfn], "cards": {"att": [], "def": []},
                    "def_player": "muslim" if dfn == "muslim" else next(p for p in fighters(gv) if p != "muslim"),
                    "roll": {k: {"dice": dice[s], "hits": _hits(dice[s])} for k, s in (("att", att), ("def", dfn))}},
          "step": "n_after", "waiting": list(port.players()), "pending": {"cards": ["TM-047"]}, "notes": []}
    if not W.screen(gv, st, port.holds):
        return False
    port.save_gv(dict(gv, tm_engagement=st))
    E._advance(port)
    return True


def after_admiralty(port, st: dict) -> Optional[dict]:
    """The window over (closed by the moderator too): the round with the hits it left. A form as fight's."""
    r, roll = st["round"], st["fight"]["roll"]
    att, dfn = roll["att"], roll["def"]
    more = {r["side"]: att, "muslim" if r["side"] == "christian" else "christian": dfn}
    return _sink(port, port.gv(), dict(r, more=more))


def _sink(port, gv: dict, r: dict) -> Optional[dict]:
    """The hits applied, with Admiralty's (more: {side: its roll after the window})."""
    actor, side, first, gc_dice, cd, md = r["actor"], r["side"], r["first"], r["gc_dice"], r["cd"], r["md"]
    cs, ms_ = ships(gv, "christian"), ships(gv, "muslim")
    more = r.get("more") or {}
    hc, hm = (int((more.get(s) or {}).get("hits", _hits(d))) for s, d in (("christian", cd), ("muslim", md)))
    nc, nm = (len(d) + int((more.get(s) or {}).get("more") or 0) for s, d in (("christian", cd), ("muslim", md)))
    sink_m, sink_c = min(hc // 2, len(ms_)), min(hm // 2, len(cs))
    kept = None
    if sink_m == len(ms_) and sink_c == len(cs):
        # 16.2 step 8: both eliminated, the side with the most dice keeps one unit; with the same, the defender
        kept = "christian" if nc > nm else "muslim" if nm > nc else "muslim" if side == "christian" else "christian"
        sink_m, sink_c = sink_m - (kept == "muslim"), sink_c - (kept == "christian")
    gone = set(id(m) for m in ms_[:sink_m])
    gv["tm_markers"] = [m for m in _ms(gv) if id(m) not in gone]
    rep = {"player": actor, "christian": {"dice": cd, "hits": hc, "units": len(cs), "great_captain": gc_dice},
           "muslim": {"dice": md, "hits": hm, "units": len(ms_)}, "ottoman_sunk": sink_m, "christian_sunk": sink_c,
           "first": first, **({"kept": kept} if kept else {})}
    types = sorted({_power(m) for m in cs})
    if sink_c and sink_c < len(cs) and len(types) > 1:
        port.save_gv(gv)
        port.log("tm_ov_war_round", rep)
        return {"title": "Ottoman-Venetian War: Christian losses",
                "text": "The player spending the CP chooses the Christian squadron sunk (20.9).",
                "fields": [{"key": "lose", "label": f"Squadron sunk ({sink_c})", "min": sink_c, "max": sink_c,
                            "options": [{"value": t, "label": f"The {NAME[t]} squadron"} for t in types]}],
                "who": actor, "data": {"step": "ov_losses"}}
    if sink_c:
        lose = [m for m in ships(gv, "christian")][:sink_c]
        gv["tm_markers"] = [m for m in _ms(gv) if not any(m is x for x in lose)]
        rep["christian_lost"] = [NAME[_power(m)] for m in lose]
    port.save_gv(gv)
    port.log("tm_ov_war_round", rep)
    return after_round(port)


def take_losses(port, lose: List[str]) -> Optional[dict]:
    gv = port.gv()
    for t in lose:
        m = next((x for x in ships(gv, "christian") if _power(x) == t), None)
        if m is not None:
            gv["tm_markers"] = [x for x in _ms(gv) if x is not m]
    port.save_gv(gv)
    port.log("tm_ov_war_losses", {"lost": [NAME[t] for t in lose]})
    return after_round(port)


def _held_by(b, sid: str, player: str) -> bool:
    return E.player_of(b.controller(sid)) == player


def _spanish_ports(gv: dict, turn: int) -> List[str]:
    b = E.board(gv, turn)
    return sorted(s for s, sp in _d()["spaces"].items()
                  if sp.get("ports") and sp.get("zone") in ("Italy", "Sicily") and _held_by(b, s, "spain") and b.in_play(s))


def _muslim_ports(gv: dict, turn: int) -> List[str]:
    """20.9: "a single Berber home space or the Otranto space, if controlled": the ports of the
    Berber Sultanates (not those of Fez), Algiers among them once its Regency is played (20.2)."""
    b = E.board(gv, turn)
    out = ["otranto"] if _held_by(b, "otranto", "muslim") else []
    return out + sorted(s for s, sp in _d()["spaces"].items()
                        if sp.get("ports") and sp.get("berber") and _held_by(b, s, "muslim") and b.in_play(s)
                        and (sp.get("home") == "north_africa" or s == "algiers" and gv.get("algiers_regency")))


def after_round(port) -> Optional[dict]:
    """The war goes on while both sides have units; otherwise, its end."""
    gv = port.gv()
    cs, ms_ = ships(gv, "christian"), ships(gv, "muslim")
    if cs and ms_:
        return None
    winner = "christian" if cs else "muslim" if ms_ else None
    turn = port.turn()
    if winner == "muslim":
        opts = _muslim_ports(gv, turn)
        if opts:
            return {"title": "Ottoman-Venetian War won: the way home",
                    "text": "The surviving Ottoman units go to one Berber home port, or to Otranto if you hold it, as squadrons or "
                            "corsairs, each with an Ottoman regular; Kemal Reis goes with them (20.9).",
                    "fields": [{"key": "port", "label": "Home port", "min": 1, "max": 1,
                                "options": [{"value": s, "label": mv.place_name(s)} for s in opts]},
                               {"key": "as", "label": "They return as", "min": 1, "max": 1,
                                "options": [{"value": "S", "label": "Naval squadrons"}, {"value": "C", "label": "Corsairs"}]}],
                    "who": "muslim", "data": {"step": "ov_end"}}
    if winner == "christian" and any(_power(m) == "spain" for m in cs):
        opts = _spanish_ports(gv, turn)
        if len(opts) > 1:
            return {"title": "Ottoman-Venetian War won: the Spanish squadron home",
                    "text": "To a Spanish-held port in Italy or Sicily, with an Aragonese regular (20.9).",
                    "fields": [{"key": "port", "label": "Port", "min": 1, "max": 1,
                                "options": [{"value": s, "label": mv.place_name(s)} for s in opts]}],
                    "who": "spain", "data": {"step": "ov_end"}}
    finish(port, None, "S")
    return None


def finish(port, dest: Optional[str], face: str = "S") -> dict:
    """The end of the war (20.9), with the winners' answers (dest: the Muslim's or the
    Spanish port; face: the Ottomans as squadrons S or corsairs C)."""
    from .winter import naval_leader_home
    gv = port.gv()
    st = state(gv) or {}
    turn = port.turn()
    b = E.board(gv, turn)
    cs, ms_ = ships(gv, "christian"), ships(gv, "muslim")
    winner = "christian" if cs and not ms_ else "muslim" if ms_ and not cs else None
    rep = {"winner": winner, "home": {}, "vp": {}}
    ms = _ms(gv)
    if winner == "christian":
        for m in cs:
            pw = _power(m)
            if pw == "venice":
                to = "venice"
            else:
                opts = _spanish_ports(gv, turn)
                to = dest if dest in opts else (opts[0] if opts else naval_leader_home(b, "aragon"))
            if to:
                m["space"] = to
                ms.append({"kind": "unit", "space": to, "ctype": REGULAR[pw], "v": 1, "face": "R"})
                rep["home"][NAME[pw]] = mv.place_name(to)
            else:
                ms.remove(m)
                rep["home"][NAME[pw]] = None
        vby = venice_by(gv)
        rep["vp"] = {"spain": 1}
        rep["vp"][vby] = rep["vp"].get(vby, 0) + 1
    fleet_to = None
    if winner == "muslim":
        opts = _muslim_ports(gv, turn)
        to = fleet_to = dest if dest in opts else (opts[0] if opts else None)
        for m in ms_:
            if to:
                m["space"], m["face"] = to, ("C" if face == "C" else "S")
                ms.append({"kind": "unit", "space": to, "ctype": "ottoman.reg.1w", "v": 1})      # three of its own
            else:
                ms.remove(m)
        rep["home"]["Ottoman"] = mv.place_name(to) if to else None
        rep["as"] = "corsairs" if face == "C" else "squadrons"
        rep["vp"] = {"muslim": 2}
    # Kemal Reis: gone if Barbarossa had replaced him; else home (with the fleet if the Muslims won)
    kemal = next((m for m in ms if m.get("kind") == "leader" and m.get("id") == KEMAL), None)
    if kemal is not None:
        if st.get("kemal_back"):
            ms.remove(kemal)
            rep["kemal"] = None
        else:
            kemal["space"] = fleet_to or naval_leader_home(b, "north_africa") or "turn_track"
            rep["kemal"] = mv.place_name(kemal["space"])
    # the Great Captain: to a controlled Aragonese or Castilian home space not under siege
    gc = next((m for m in ms if m.get("kind") == "leader" and m.get("id") == GC), None)
    if gc is not None:
        sieges = E.sieges(gv)
        rank = {"key": 0, "fortified": 1, "strategic": 2, "simple": 3}
        spots = sorted((rank.get(sp.get("type"), 4), s) for s, sp in _d()["spaces"].items()
                       if set(b.homes(s)) & {"castile", "aragon"} and s not in sieges and b.in_play(s)
                       and E.player_of(b.controller(s)) == "spain")
        gc["space"] = spots[0][1] if spots else "turn_track"
        rep["great_captain"] = mv.place_name(gc["space"])
        if spots:                                         # Spain says which (the owner's ruling of 25 Dec 2026)
            from . import placement as PL
            PL.ask(gv, "spain", "castile", BOX, gc["space"], [s for _k, s in spots], leaders=[GC], why="gran_capitan")
    gv["tm_markers"] = ms
    for p, n in rep["vp"].items():
        de._tm_add_vp(gv, p, [{"type": "vp_ov_war", "label": f"Ottoman-Venetian War won (Turn {turn})", "vp": n}])
    gv["tm_ov_war"] = {"active": False, "winner": winner, "turn": turn}
    port.save_gv(gv)
    port.log("tm_ov_war_end", rep)
    remove = getattr(port, "remove_card", None)
    if remove:
        remove("TM-129", "the Ottoman-Venetian War is over (20.9)")
    return rep
