"""TM, fourth audit (28 Dec 2026), part E: the event cards and their forms, and the forms of the page that
offered what the server then refuses. One case for each finding, its number in the comment."""
import copy
from types import SimpleNamespace

import pytest

from app.castle import deck_engine as de
from app.castle.games.tm import deals as TD
from app.castle.games.tm import diplomacy as DIP
from app.castle.games.tm import engagement as E
from app.castle.games.tm import events as EV
from app.castle.games.tm import exploration as XP
from app.castle.games.tm import ocean_piracy as OP
from app.castle.games.tm import sieges as SG
from tests.test_rules_tm_assault import _besieged, _start
from tests.test_rules_tm_engagement import D, _walk
from tests.test_rules_tm_events import FakeCols, FakeHands, _field_of, _gv, _own, _play
from tests.test_tm_audit2_c import table     # noqa: F401 (a fixture)


def _unit(space, ctype, face=None, v=1, **kw):
    return {"kind": "unit", "space": space, "ctype": ctype, "v": v, **({"face": face} if face else {}), **kw}


def _vals(p, key="option"):
    return [o["value"] for o in _field_of(p, key)["options"]]


def _spaces(p, key):
    return {v.split("|")[-1] for v in _vals(p, key)}


def _port(gv, turn=4, cls=FakeHands):
    port = cls(gv)
    port.turn = lambda: turn
    return port


def _nao(nid, space, **kw):
    return {"kind": "nao", "id": nid, "space": space, **kw}


# ── CORE-1: no units beside the enemy in an open space (17.2) ────────────────

def test_core1_mercenaries_never_where_the_enemy_stands_alone():
    gv = _gv()
    merc = lambda who="spain": {s for s, _q in EV._merc_spaces(gv, 4, who)}
    assert "calatrava" in merc()
    gv["tm_markers"].append(_unit("calatrava", "beltranejos.inf.1", "R", 3))
    assert "calatrava" not in merc() and "calatrava" in merc("portugal")      # its own stack: "a stack of your units"
    gv["tm_markers"].append(_unit("calatrava", "castile.inf.1", "R"))          # both there: the battle under way (the window)
    assert "calatrava" in merc()


def test_core1_mercenaries_inside_a_besieged_space_as_before():
    gv = _gv(castile=[("burgos", 1, None)], portugal=[("burgos", 3, None)])
    gv = SG.record(gv, "burgos", "portugal", ["portugal"], "spain", ["castile"], 4, 0)
    _own(gv, "burgos", "castile")
    assert ("burgos", "castile") in EV._merc_spaces(gv, 4, "spain")


def test_core1_north_african_aid():
    gv = _gv()
    DIP._set_relation(gv, "spain", "nasrid", "war")
    p = _play(_port(gv), "TM-113", "muslim")
    assert {"loja", "malaga"} <= _spaces(p, "u0")
    gv["tm_markers"] += [_unit("loja", "castile.inf.1", "R"), {"kind": "leader", "id": "mendoza", "space": "loja"},
                         _unit("malaga", "castile.inf.1", "R", 4), _unit("malaga", "nasrid.inf.1", "R")]
    gv = SG.record(gv, "malaga", "spain", ["castile"], "muslim", ["nasrid"], 4, 0)
    p = _play(_port(gv), "TM-113", "muslim")
    assert "loja" not in _spaces(p, "u0") and "malaga" in _spaces(p, "u0")      # "even besieged"


def test_core1_borgia():
    gv = _gv()
    for s in ("gaeta", "l_aquila"):
        _own(gv, s, "france")
    DIP._set_relation(gv, "spain", "france", "war")
    gv["tm_markers"].append(_unit("gaeta", "aragon.inf.1", "R", 2))
    p = _play(_port(gv, 6), "TM-120", "france")
    assert "l_aquila" in _vals(p, "space") and "gaeta" not in _vals(p, "space")


def test_core1_the_canary_port_of_the_seed_too():
    gv = _gv()
    _own(gv, "el_hierro", "castile")
    assert "el_hierro" in EV._seed_spaces(gv, 2)[1]
    DIP._set_relation(gv, "spain", "portugal", "war")
    gv["tm_markers"].append(_unit("el_hierro", "portugal.inf.1", "R"))
    assert "el_hierro" not in EV._seed_spaces(gv, 2)[1]


# ── CORE-2: who besieges is not under siege (15) ─────────────────────────────

def test_core2_joanna_rolls_where_the_beltranejos_besiege():
    gv = _gv()
    gv["tm_markers"] += [_unit("toro", "beltranejos.inf.1", "R", 3), _unit("toro", "castile.inf.1", "R"), _unit("toledo", "beltranejos.inf.1", "R"),
                         _unit("toledo", "castile.inf.1", "R", 3)]
    gv = SG.record(gv, "toro", "portugal", ["beltranejos"], "spain", ["castile"], 3, 0)
    gv = SG.record(gv, "toledo", "spain", ["castile"], "portugal", ["beltranejos"], 3, 0)
    sp = EV._joanna_spaces(gv, 3, "a")
    assert "toro" in sp and "toledo" not in sp


@pytest.mark.parametrize("sid", ["telde", "lanzarote"])
def test_core2_the_seed_where_ferdinand_besieges(sid):
    gv = _gv()
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("id") != "ferdinand"] + [
        {"kind": "leader", "id": "ferdinand", "space": sid}, _unit(sid, "castile.inf.1", "R", 2), _unit(sid, "guanche.reg.1")]
    out = SG.record(copy.deepcopy(gv), sid, "spain", ["castile"], None, ["guanche"], 2, 0)
    p = _play(_port(out, 2), "TM-006", "spain")
    assert f"mil|{sid}" in _vals(p, "u0") and f"ns|{sid}" not in _vals(p, "u0")       # the port is the besieged's
    inside = SG.record(copy.deepcopy(gv), sid, "portugal", ["portugal"], "spain", ["castile"], 2, 0)
    assert sid not in EV._seed_spaces(inside, 2)[1]


# ── CORE-4, 5, 7: the Naos ───────────────────────────────────────────────────

class LootPort(FakeCols):
    loot = {1: [11, 12], 2: [13]}

    def loot_ids(self, faction, c):
        return list(self.loot.get(c, []))


def test_core4_slave_trade_the_naos_with_room_wherever_on_the_map():
    gv = _gv()
    gv["colonies"] = {"cape_verde": {"owner": "portugal", "ocean": "ocean_1", "resource_id": 4}}
    gv[OP.LOOT_KEY] = {"nao_p01": 1, "nao_p11": 2, "nao_p12": 2}
    for naos, want in (([_nao("nao_p01", "ocean_1"), _nao("nao_p20", "cape_verde"), _nao("nao_s01", "ocean_1"), _nao("nao_p21", "built_naos")],
                        ["nao:nao_p20"]),                                            # nao_p01 is full
                       ([_nao("nao_p11", "ocean_1")], ["nao:nao_p11"]),              # one aboard: room for another
                       ([_nao("nao_p12", "ocean_1", damaged=True)], [])):            # damaged: it carries one
        g = copy.deepcopy(gv)
        g["tm_markers"] = [m for m in g["tm_markers"] if m.get("kind") != "nao"] + naos
        port = _port(g, cls=LootPort)
        _play(port, "TM-108", "portugal")
        p = EV.answer(port, "portugal", {"option": "res"})
        assert (_vals(p, "spot") if p else []) == want
    port = _port(dict(g, tm_markers=[_nao("nao_p20", "cape_verde")]), cls=LootPort)
    _play(port, "TM-108", "portugal")
    assert _field_of(EV.answer(port, "portugal", {"option": "res"}), "spot")["options"][0]["label"] == f"Nao {XP.nao_name('nao_p20')} in Cape Verde"


def _albuquerque(naos):
    gv = _gv()
    gv["colonies"] = {"cape_verde": {"owner": "portugal", "ocean": "ocean_1"}}
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("kind") != "nao"] + naos
    port = _port(gv)
    _play(port, "TM-067", "france")
    return port, EV.answer(port, "france", {"option": "nao"})


def _new(port, naos):
    return [m["space"] for m in port._gv["tm_markers"] if m.get("kind") == "nao" and m["id"] not in {n["id"] for n in naos}]


def test_core5_albuquerque_builds_in_the_box_with_two_naos_on_the_map():
    two = [_nao("nao_p01", "ocean_1"), _nao("nao_p20", "ocean_1")]
    port, p = _albuquerque(two)
    assert not p and _new(port, two) == ["built_naos"]                               # nothing to ask: the settlement is on the map
    port, p = _albuquerque(two[:1])
    assert _vals(p, "settle") == ["cape_verde"]
    port._gv["tm_markers"].append(two[1])                                          # asked before, by a game saved then
    EV.answer(port, "portugal", {"settle": ["cape_verde"]})
    assert _new(port, two) == ["built_naos"]
    port, p = _albuquerque(two[:1])
    EV.answer(port, "portugal", {"settle": ["cape_verde"]})
    assert _new(port, two[:1]) == ["cape_verde"]


def test_core5_portuguese_explorations_the_same_limit():
    gv = _gv()
    gv["colonies"] = {"cape_verde": {"owner": "portugal", "ocean": "ocean_1"}}
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("kind") != "nao"] + [_nao("nao_p01", "ocean_1"), _nao("nao_p20", "ocean_1")]
    port = _port(gv)
    _play(port, "TM-011", "portugal")
    p = EV.answer(port, "portugal", {"option": "a"})
    assert [f["key"] for f in p["form"]["fields"]] == ["u0"]


def test_core5_no_nao_left_is_said():
    ids = [x["id"] for x in EV.mv.raw()["naos"] if x.get("power") == "portugal" and x["id"] not in XP.SPECIAL_NAOS]
    port, p = _albuquerque([_nao(i, "built_naos") for i in ids])
    if p:
        EV.answer(port, "portugal", {"settle": []})
    assert port.logged("tm_event")[-1]["units"] == ["no Portuguese Nao left to place"]


@pytest.mark.parametrize("nid,who,nao,own,rival", [("TM-121", "spain", "nao_s01", "nao_s11", "muslim"),
                                                   ("TM-126", "portugal", "nao_p01", "nao_p11", "spain")])
def test_core7_a_boarded_nao_founds_for_nobody_but_its_captor(nid, who, nao, own, rival):
    gv = _gv()
    zone = EV.VOYAGE[nid]["zone"]
    spot = next(x["id"] for x in EV.mv.raw()["settlements"] if f"ocean_{x['ocean']}" == zone)
    gv["colonies"] = {spot: {"owner": "none", "ocean": zone, "resource_id": None}}
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("kind") != "nao"] + [_nao(nao, "ocean_1", boarded=rival)]
    assert "needs a Nao" in EV.event_problem(gv, 5, nid, who)
    port = _port(gv, 5, FakeCols)
    assert _play(port, nid, who) is None and "needs a Nao" in port.logged("tm_event")[-1]["note"]
    # one of its own beside it: only that one is offered, and an answer from a form of before is asked again
    gv["tm_markers"].append(_nao(own, "built_naos"))
    port = _port(gv, 5, FakeCols)
    p = _play(port, nid, who)
    assert _vals(p, "nao") == [own]
    ev = port._gv["tm_event"]
    _field_of(ev, "nao")["options"].append({"value": nao, "label": "x"})
    p = EV.answer(port, who, {"nao": nao, "spot": spot})
    assert _vals(p, "nao") == [own] and port._gv["colonies"][spot]["owner"] == "none"
    port.dice = [1, 1]
    EV.answer(port, who, {"nao": own, "spot": spot})
    assert port._gv["colonies"][spot]["owner"] == who


def test_core7_the_captor_spends_it_and_the_capture_is_over():
    gv = _gv()
    gv["colonies"] = {"cuba": {"owner": "none", "ocean": "ocean_7", "resource_id": None}}
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("kind") != "nao"] + [_nao("nao_p01", "ocean_2", boarded="spain")]
    gv[OP.LOOT_KEY] = {"nao_p01": 1}
    port, gone = _port(gv, 5, LootPort), []
    port.dice, port.discard_loot = [1, 1], gone.extend
    assert _vals(_play(port, "TM-121", "spain"), "nao") == ["nao_p01"]
    EV.answer(port, "spain", {"nao": "nao_p01", "spot": "cuba"})
    m = EV._nao_on(port._gv, "nao_p01")
    assert m["space"] == "turn_track" and "boarded" not in m and gone == [11, 12]      # its captor's cargo goes with it


# ── CORE-6: a minor ally's squadrons are its ally's (21.3) ───────────────────

def test_core6_boarding_sees_the_squadrons_of_the_minor_allies():
    sea = next(iter(D["seas"]))
    board = lambda ally, *cts: (lambda gv: gv.update(tm_minors={"genoa": {"control": ally}}) or gv)(
        dict(_gv(), tm_markers=[m for m in _gv()["tm_markers"]] + [_unit(sea, c, "S") for c in cts]))
    assert len(EV.boarding_targets(board("france", "genoa.ns", "spain.ns"), "spain")[1]) == 1          # the prey
    assert len(EV.boarding_targets(board("spain", "genoa.ns", "france.ns"), "spain")[1]) == 1          # sharing the zone
    assert EV.boarding_targets(board("spain", "genoa.ns", "spain.ns"), "spain")[1] == []               # his own
    gv = board("france", "genoa.ns", "spain.ns")
    port = _port(gv)
    p = _play(port, "TM-049", "spain")
    EV.answer(port, "spain", {"target": _vals(p, "target")[0]})
    m = next(m for m in port._gv["tm_markers"] if m.get("ctype") == "genoa.ns")
    assert m["boarded"] == "spain" and E.power_player(port._gv, E._power(m)) == "spain"
    port._gv["tm_markers"].append(_unit(sea, "france.ns", "S"))                                        # and its ally may recapture it
    p = _play(port, "TM-049", "france")
    EV.answer(port, "france", {"target": next(v for v in _vals(p, "target") if "genoa" in v)})
    m = next(m for m in port._gv["tm_markers"] if m.get("ctype") == "genoa.ns")
    assert "boarded" not in m and E.power_player(port._gv, E._power(m)) == "france"


# ── CORE-13: Leadership rerolls Master of Siege Artillery's dice too ─────────

def test_core13_leadership_rerolls_the_siege_dice_that_missed():
    gv, to = _besieged(n_out=4, n_in=2)
    port, st = _start(gv, to, dice=[2, 4] + [1, 1, 1] + [2, 1, 5] + [5, 6, 1, 1], hands={"portugal": ["TM-052", "TM-051"]})
    said = []

    def play(s):
        left = [n for n in ("TM-052", "TM-051") if s["waiting"][0] == "portugal" and n not in said]
        if not left:
            return "pass", {}
        said.append(left[0])
        return "card", {"nid": left[0], **({"option": "reroll"} if left[0] == "TM-051" else {})}
    _walk(port, st, {"a_after": play}, stop=("battle",))
    log = port.logged("tm_battle_leadership")[0]
    assert len(log["reroll"]) == 4 and log["added"] == 2


# ── FAQB-5: a resource's units may go to Paris (18.8, 20.7) ──────────────────

def _reveal(t, unrest=()):
    ms = [m for m in copy.deepcopy(t.gv["tm_markers"]) if m.get("kind") != "status"]
    t.set(tm_markers=ms + [{"kind": "status", "type": "unrest", "space": s} for s in unrest], tm_place_asks=[], tm_event=None, tm_event_queue=[])
    n = lambda: sum(int(m.get("v") or 1) for m in t.gv["tm_markers"] if m.get("space") == "paris" and m.get("ctype", "").startswith("france.inf"))
    before = n()
    inst = SimpleNamespace(card=SimpleNamespace(name="1 Regular"), state="in_hand", held_by_player_id=1, id=0)
    de._tm_reveal_resource(t.db, t.game(), inst, "france", None, "t")
    t.db.commit()
    from app.castle.games.tm import placement as PL
    asks = [x for x in t.gv.get(PL.ASKS) or [] if x["player"] == "france"]
    return n() - before, (asks[-1]["options"] if asks else None)


def test_faqb5_the_units_of_a_resource_may_go_to_paris(table):
    t = table()
    t.turn(3)
    _n, options = _reveal(t)
    assert "paris" in options and {"lyon", "marseille"} <= set(options)
    keys = [s for s in D["spaces"] if D["spaces"][s].get("type") == "key" and D["spaces"][s].get("home") == "france"]
    assert _reveal(t, unrest=keys) == (1, None)                     # the four keys shut: the one that is left


# ── CORG-9: which payments of the treaty France can make ─────────────────────

def test_corg9_the_spring_view_says_how_france_can_pay(table):
    import app.castle.models as cm
    t = table()
    see = lambda f="france": t.call(f, "GET", "/tm/spring").get("barcelona")
    for hand, res, want in (([], 0, (False, False)), (["TM-017"], 0, (False, False)), (["TM-017"], 1, (False, True)),
                            (["TM-017", "TM-081"], 0, (True, False)), (["TM-008", "TM-017"], 0, (False, False))):      # TM-008: a Home card
        t.ready("france", 3, {"france": hand})
        for i in range(res):
            c = cm.CastleCard(game_type_code="tm", card_natural_id=f"TM-NRE{i}", name="2 CP", deck_type="naval")
            t.db.add(c)
            t.db.flush()
            t.added.append(c.id)
            t.db.add(cm.CastleGameCardInstance(game_id=t.gid, card_id=c.id, deck_type="naval", state="in_hand", held_by_player_id=t.seat_id("france")))
        t.set(tm_spring={"turn": 3, "stage": "troops", "idx": 0, "order": ["france"], "done": {}})
        assert see() == {"two": want[0], "resource": want[1]}
        assert see("spain") is None


# ── CORG-10: the deal form offers what may be agreed (9.1) ───────────────────

def _every_offer(gv, turn, a, b):
    """Each influence and militia term the page can build from the options, one by one."""
    o = TD.options(gv, turn, a, b)
    inf = [{"kind": "influence", "from": x["from"], "to": x["to"], "minor": x["minor"], "n": n} for x in o["cede"] for n in range(1, x["n"] + 1)]
    mil = []
    for g, rs in o["militia_to"].items():
        for r in rs:
            for x in o["militia"][g]:
                for y in o["militia_homes"][r["power"]]:
                    n = min(x["n"], y["n"], r["n"])
                    mil.append((g, r["power"], {"kind": "militia", "from": g, "to": r["power"], "take": {x["space"]: n}, "place": {y["space"]: n}}))
    return o, inf, mil


@pytest.mark.parametrize("a,b", [("muslim", "spain"), ("muslim", "portugal"), ("spain", "france"), ("portugal", "france")])
def test_corg10_all_that_the_form_offers_is_accepted(a, b):
    gv = {"tm_board": True, "tm_markers": copy.deepcopy(D["initial"]), "tm_minors": {
        "papacy": {"infl": {"spain": 5}, "control": "spain"}, "navarre": {"infl": {"muslim": 1, "spain": 1, "france": 2, "portugal": 0}, "banned": ["france"]},
        "naples": {"infl": {"muslim": 0, "spain": 3, "france": 2, "portugal": 2}}}}
    gv["tm_markers"].append(_unit("granada", "north_africa.inf.1", "M", 2))
    o, inf, mil = _every_offer(gv, 4, a, b)
    for t in inf:
        TD.check(gv, 4, a, b, [t])
    for g, r, t in mil:
        war = DIP.relation(gv, g, r) == "war"
        TD.check(gv, 4, a, b, ([{"kind": "peace", "a": g, "b": r}] if war else []) + [t])
    # and nothing lawful is left out of the influence
    offered = {(t["from"], t["to"], t["minor"], t["n"]) for t in inf}
    for f, r in ((a, b), (b, a)):
        for m in o["minors"]:
            for n in (1, 2):
                try:
                    TD.check(gv, 4, a, b, [{"kind": "influence", "from": f, "to": r, "minor": m, "n": n}])
                    assert (f, r, m, n) in offered
                except TD.Refused:
                    assert (f, r, m, n) not in offered


def test_corg10_the_militia_homes_within_the_winter_limits():
    gv = {"tm_board": True, "tm_markers": [m for m in copy.deepcopy(D["initial"]) if m.get("kind") != "unit"]}
    DIP._set_relation(gv, "north_africa", "portugal", None)
    gv["tm_markers"] += [_unit("fez", "north_africa.inf.1", "M", 2), _unit("faro", "portugal.inf.1", "R")]
    homes = lambda: {x["space"]: x["n"] for x in TD.options(gv, 4, "muslim", "portugal")["militia_homes"]["portugal"]}
    assert D["spaces"]["faro"]["type"] == "strategic" and "faro" not in homes() and homes()["lisbon"] == 3
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("space") != "faro" or m.get("kind") != "unit"]
    assert homes()["faro"] == 1
    gv[TD.KEY] = {"turn": 4, "terms": {}, "given": {}, "ceded": {}, "no_roll": [], "militia": {"muslim>portugal": 2}, "lent": {}}
    o = TD.options(gv, 4, "muslim", "portugal")
    assert next(x["n"] for x in o["militia_to"]["north_africa"] if x["power"] == "portugal") == 1      # two given already this turn
    assert o["militia_to"]["portugal"] == [] and o["militia"]["portugal"] == []                        # one way only
