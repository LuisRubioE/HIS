"""Who holds Rome (21.7, 20.2), checked after every write (castle/derived.py).

Conquest of Rome: a Christian power at war with the Papacy that gains control
of Rome takes the Papal alliance. The steps of the Succession for the Papacy
follow (deactivation, Christian control markers off the Papal home spaces,
Christian units displaced, 1 VP once a game for giving back Rome and Ravenna,
the war with the Papacy over, five regulars and a squadron restored), and the
Papacy becomes the conqueror's ally.

The Muslim takes Rome: every Christian major power is at war, for good, with
both Muslim powers; every minor power's status is checked, the Papacy's too
(events.py, ROME_CHECKS, queued here); the Christian ally of the Papacy is its
ally in exile (the 5 VP are tm_vp's Allah is Great)."""
from typing import List, Tuple

from ... import deck_engine as de
from . import diplomacy as DIP
from . import minors as MN

CHRISTIAN = ("spain", "france", "portugal")
MUSLIM_POWERS = ("nasrid", "north_africa")


def _board(gv: dict, turn: int):
    from types import SimpleNamespace
    return de._TmBoard(SimpleNamespace(game_variables=gv), turn)


def watch(gv: dict, turn: int) -> Tuple[dict, List[tuple]]:
    """(new gv, [(journal kind, data)]); gv unchanged when nothing happens."""
    if not (gv.get("tm_board") and isinstance(gv.get("tm_markers"), list)):
        return gv, []
    b = _board(gv, turn)
    pl = b.player_of(b.controller("rome"))
    if pl in CHRISTIAN and DIP.relation(gv, pl, "papacy") == "war" and MN.papacy_ally(gv) != pl:
        return _christian_conquest(dict(gv), turn, pl)
    # 21.7: "the first time" is said of the 5 VP only; each new conquest has its checks (the owner's ruling
    # of 26 Dec 2026). tm_rome_muslim_held False: a Christian took it back since
    if pl == "muslim" and (gv.get("tm_rome_muslim_turn") is None or gv.get("tm_rome_muslim_held") is False):
        return _muslim_conquest(dict(gv), turn)
    if pl != "muslim" and gv.get("tm_rome_muslim_turn") is not None and gv.get("tm_rome_muslim_held"):
        gv = dict(gv)
        gv["tm_rome_muslim_held"] = False                    # the perpetual wars stay; Rome is back in Christian hands
        return gv, [("tm_rome_retaken", {"by": pl})]
    return gv, []


def _christian_conquest(gv: dict, turn: int, pl: str):
    from . import events as EV
    gv["tm_markers"] = list(gv["tm_markers"])
    b = _board(gv, turn)
    held = {s: b.player_of(b.controller(s)) for s in ("rome", "ravenna")}
    at_war = [q for q in CHRISTIAN if DIP.relation(gv, q, "papacy") == "war"]
    from . import borgia as BG
    rep = {"by": pl, "returned": []}
    if BG.active(gv):                                     # the addendum, 11: taken back from the Muslim's Papacy too
        rep["muslim_papacy_ended"] = BG.end(gv, turn, "rome")
    rep["deactivated"] = EV.deactivate(gv, "papacy", turn)
    for s in EV._papal_spaces():                          # Christian control markers off the Papal home spaces
        if b.player_of(b.controller(s)) in CHRISTIAN:
            de._tm_set_control(gv["tm_markers"], de._tm_board_def(), s, "papacy")
            rep["returned"].append(s)
    rep.update(EV._papal_succession(gv, turn, held, at_war))
    # the Papacy allied with the conqueror (21.2)
    on = MN.activate(gv, "papacy", MN.MAIN_POWER[pl], turn, ())
    rep["moved"] = on["moved"]
    rep["displaced"] = list(rep.get("displaced") or []) + (on.get("displaced") or [])
    return gv, [("tm_rome_conquered", rep)]


def _muslim_conquest(gv: dict, turn: int):
    from . import events as EV
    exile = MN.papacy_ally(gv)
    again = gv.get("tm_rome_muslim_turn") is not None
    if not again:
        gv["tm_rome_muslim_turn"] = turn
    gv["tm_rome_muslim_held"] = True
    gv["tm_markers"] = [dict(m) if isinstance(m, dict) else m for m in gv["tm_markers"]]
    if exile:
        gv["papacy_ally_exile"] = exile
    wars, displaced = [], []
    for q in CHRISTIAN:
        for mu in MUSLIM_POWERS:
            if mu == "nasrid" and gv.get("nasrids_surrender"):
                continue
            if DIP.relation(gv, q, mu) != "war":
                DIP._set_relation(gv, q, mu, "war")
                wars.append(f"{q}-{mu}")
                displaced += EV.separate_new_war(gv, turn, q, mu)      # allies until now (9.4, 12.5)
    gv["tm_muslim_perpetual_war"] = True
    gv["tm_event_queue"] = list(gv.get("tm_event_queue") or []) + [
        {"nid": EV.ROME_CHECKS, "name": EV.ROME_CHECKS_NAME, "player": "muslim", "headline": False}]
    return gv, [("tm_rome_muslim", dict(
        {"turn": turn, "exile": exile, "wars": wars}, **({"again": True} if again else {}),
        **({"displaced": displaced} if displaced else {})))]
