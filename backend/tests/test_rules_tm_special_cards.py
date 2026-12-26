import pytest
"""TM cards with rules of their own (games/tm/events.py): Muley-Hacen seizes Zahara,
Treaty of Barcelona, Papal Bull, Resistance of the Beltranejos (Tui), Morisco Uprising."""
from app.castle import deck_engine as de
from app.castle import tm_vp
from app.castle.games.tm import diplomacy as DIP
from app.castle.games.tm import engagement as E
from app.castle.games.tm import events as EV
from tests.test_rules_tm_engagement import _board
from tests.test_rules_tm_hand_cards import C, FakeCards


class Turn2(FakeCards):
    def turn(self):
        return 2


def _gv(**where):
    gv = _board(**where)
    gv["tm_vp"] = {"store": {p: [] for p in EV.PLAYERS}, "flags": {}}
    return gv


def _own(gv, sid, power):
    de._tm_set_control(gv["tm_markers"], de._tm_board_def(), sid, power)


def _n(port, sid, power):
    f = E.land_at(port._gv, sid).get(power)
    return E.n_units(f["units"]) if f else 0


def _vp(port, p, t):
    return sum(x["vp"] for x in port._gv["tm_vp"]["store"].get(p, []) if x.get("type") == t)


def test_zahara_seized():
    gv = _gv(castile=[("zahara", 2, "castile.inf.1")], portugal=[("zahara", 1, "portugal.inf.1")])
    port = FakeCards(gv, {})
    p = EV.on_play(port, "TM-022", "TM-022", "muslim")
    assert p["nid"] == "12.5/place" and p["asks"] == "portugal"          # the displaced Portuguese: their owner may say where (12.5)
    assert E.board(port._gv, 1).controller("zahara") == "nasrid"
    assert _n(port, "zahara", "castile") == 0 and _n(port, "zahara", "portugal") == 0 and _n(port, "zahara", "nasrid") == 4
    assert _vp(port, "muslim", "vp_zahara") == 1 and "TM-022" in EV.FORCED_EVENTS


def test_treaty_of_barcelona():
    gv = _gv(france=[("perpignan", 2, "france.inf.1")], castile=[("bayonne", 1, "castile.inf.1")])
    _own(gv, "perpignan", "france")
    _own(gv, "ceret", "france")
    _own(gv, "vitoria", "france")                      # a Castilian strategic space France holds
    _own(gv, "fuenterrabia", "france")                 # and a fortified one
    _own(gv, "bayonne", "spain")                       # a French fortified space Spain holds
    gv["tm_markers"].append({"kind": "leader", "id": "ferdinand", "space": "dungeon.france"})
    DIP._set_relation(gv, "france", "spain", "war")
    port = Turn2(gv, {})
    EV.on_play(port, "TM-118", "TM-118", "portugal")
    b = E.board(port._gv, 2)
    pl = lambda s: E.player_of(b.controller(s))
    assert pl("perpignan") == "spain" and pl("ceret") == "spain" and _n(port, "perpignan", "france") == 0
    assert b.controller("bayonne") == "france" and _n(port, "bayonne", "castile") == 0
    assert pl("vitoria") == "spain" and pl("fuenterrabia") == "spain"
    assert _vp(port, "france", "vp_barcelona") == 1                       # France gave back 2, Spain 1
    assert DIP.relation(port._gv, "france", "spain") is None
    assert any(m.get("id") == "ferdinand" and m.get("space") == "zaragoza" for m in port._gv["tm_markers"])   # Barcelona is Catalan


def test_no_treaty_on_turn_1():
    port = FakeCards(_gv(), {})
    EV.on_play(port, "TM-118", "TM-118", "spain")
    assert "Turn 1" in port.logged("tm_event")[0]["note"]


def test_papal_bull_only_for_the_papacys_ally():
    gv = _gv()
    gv["papacy_ally"] = "france"
    port = FakeCards(gv, {})
    assert EV.on_play(port, "TM-130", "TM-130", "spain") is None
    assert "only for the player who controls the Papacy" in port.logged("tm_event")[0]["note"]


def test_papal_bull_excommunication_discards_at_random():
    gv = _gv()
    gv["papacy_ally"] = "france"
    DIP._set_relation(gv, "spain", "north_africa", "allied")
    port = FakeCards(gv, {"spain": [C(1), C(2)]})
    p = EV.on_play(port, "TM-130", "TM-130", "france")
    assert {o["value"] for o in p["form"]["fields"][1]["options"]} == {"spain"}
    EV.answer(port, "france", {"bull": ["excom"], "target": ["spain"]})
    assert port.discarded == [("spain", 1)] and port.cps == [("france", 4)]


def test_papal_bull_crusade_war_and_the_muslims_card():
    gv = _gv()
    gv["papacy_ally"] = "france"
    DIP._set_relation(gv, "portugal", "nasrid", "allied")
    port = FakeCards(gv, {"muslim": [C(7)]})
    p = EV.on_play(port, "TM-130", "TM-130", "france")
    keys = [f["key"] for f in p["form"]["fields"]]
    assert "mdiscard" in keys
    ans = {"bull": ["crusade"], "mdiscard": ["yes"]}
    if "war" in keys:
        ans["war"] = [p["form"]["fields"][keys.index("war")]["options"][0]["value"]]
    EV.answer(port, "france", ans)
    assert port.discarded == [("muslim", 7)]
    if "war" in keys:
        by, tgt = ans["war"][0].split("|")
        assert DIP.relation(port._gv, by, tgt) == "war"


def test_tui_a_key_for_portugal_while_the_beltranejos_hold_it():
    gv = _gv(castile=[("tui", 1, "castile.inf.1")])
    gv["beltranejos_surrender"] = True
    port = FakeCards(gv, {})
    EV.on_play(port, "TM-107", "TM-107", "portugal")
    b = E.board(port._gv, 1)
    assert b.controller("tui") == "beltranejos" and b.controller("sanabria") == "beltranejos" and _n(port, "tui", "castile") == 0
    assert port._gv["tui_key"]
    with_key = tm_vp.compute(port._gv, 1)["portugal"]
    assert "tui" in with_key["spaces"]
    _own(port._gv, "tui", "castile")
    assert "tui" not in tm_vp.compute(port._gv, 1)["portugal"]["spaces"]


def test_morisco_uprising_draws_a_caravan_resource_with_cp():
    class P(FakeCards):
        def draw_cp_resource(self, f, deck):
            self.cp_draws = (f, deck)
            return True
    port = P(_gv(), {})
    EV.on_play(port, "TM-125", "TM-125", "muslim")
    assert port.cp_draws == ("muslim", "caravan") and port.logged("tm_event")[0]["resources"] == 1


# ── group 1: quick ones ─────────────────────────────────────────────────────

class FakeCols(FakeCards):
    def __init__(self, gv, hands=None, dice=()):
        super().__init__(gv, hands or {}, dice=dice)
        self.taken, self.filled, self.removed = [], [], []

    def colony_take(self, name, state, faction, why):
        self.taken.append((name, faction))
        gv = self._gv
        gv["colonies"][name] = dict(gv["colonies"][name], resource_id=None)

    def colony_refill(self, name):
        self.filled.append(name)
        return True

    def choose(self, items, why):
        return items[-1]

    def remove_card(self, nid, reason):
        self.removed.append(nid)


def test_marriage_policy_adds_three_to_up_to_two_daughters():
    from app.castle.games.tm import weddings as WD
    port = FakeCols(_gv())
    port.turn = lambda: 4
    p = EV.on_play(port, "TM-114", "TM-114", "france")
    assert p["asks"] == "spain"
    vals = [o["value"] for o in p["form"]["fields"][0]["options"]]
    assert "isabella" in vals and "joanna" in vals and "john" not in vals
    EV.answer(port, "spain", {"brides": ["isabella", "joanna"]})
    w = WD.wed_state(port._gv)
    assert w["dowry"] == {"isabella": 3, "joanna": 3}


def test_island_peoples_pride_reserves_5_cp_for_guanches_and_builds_them_from_the_menu():
    from app.castle.games.tm import actions as A
    from app.castle.games.tm import impulses as IMP
    gv = _gv()
    gv["tm_impulse"] = {"turn": 1, "n": 1, "current": "spain", "passes": 0,
                        "log": [{"n": 1, "player": "france", "kind": "event", "card": "x", "cp": 0}]}
    port = FakeCols(gv)
    EV.on_play(port, "TM-019", "TM-019", "france")
    assert port.cps == [("france", 8)]            # the 5 besides the general 3 (the owner's ruling of 26 Dec 2026)
    g = IMP.grants_of(port._gv["tm_impulse"], 1, "france")
    assert g["guanche_ok"] and g["guanche_cp"] == g["guanche_keep"] == 5 and not g.get("only")
    m = A.menu(dict(port._gv, tm_impulse=dict(port._gv["tm_impulse"], log=[dict(port._gv["tm_impulse"]["log"][0], cp=5)])), 1, "france")
    row = next(r for r in m["actions"] if r["key"] == "guanche")
    assert not row["why_not"] and row["cost"] == 1 and row["choices"]
    gv2, _r = A.execute(port._gv, 1, "france", "guanche", row["choices"][0]["value"])
    assert any(x.get("ctype") == "guanche.reg.1" and x.get("space") == row["choices"][0]["value"] for x in gv2["tm_markers"])


def test_guanche_builds_stay_within_the_force_pool():
    """The audit of 17 Dec 2026: a seventh 1-value Guanche counter went on the map (6 in the pool, 17.1)."""
    from app.castle.games.tm import actions as A
    from app.castle.games.tm import impulses as IMP
    gv = _gv()
    gv["tm_impulse"] = {"turn": 1, "n": 1, "current": "spain", "passes": 0,
                        "log": [{"n": 1, "player": "france", "kind": "event", "card": "x", "cp": 0}]}
    port = FakeCols(gv)
    EV.on_play(port, "TM-019", "TM-019", "france")
    g = dict(port._gv, tm_impulse=dict(port._gv["tm_impulse"], log=[dict(port._gv["tm_impulse"]["log"][0], cp=5)]))
    row = next(r for r in A.menu(g, 1, "france")["actions"] if r["key"] == "guanche")
    free = [c["value"] for c in row["choices"]]
    ms = [m for m in g["tm_markers"] if not (m.get("kind") == "unit" and str(m.get("ctype", "")).startswith("guanche."))]
    used = ["la_gomera", "el_hierro", "fuerteventura", "lanzarote", "benahoare", "telde"]
    ms += [{"kind": "unit", "space": s, "ctype": "guanche.reg.1", "v": 1} for s in used]
    ms += [{"kind": "unit", "space": s, "ctype": "guanche.reg.2", "v": 2} for s in ("galdar", "anaza", "taoro", "acentejo", "la_laguna", "real_de_las_palmas")]
    g = dict(g, tm_markers=ms)
    row = next(r for r in A.menu(g, 1, "france")["actions"] if r["key"] == "guanche")
    assert not row["choices"]
    with pytest.raises(A.Refused):
        A.execute(g, 1, "france", "guanche", free[0])
    g2, _r = A.execute(dict(g, tm_markers=[m for m in ms if m.get("space") != "telde"]), 1, "france", "guanche", "galdar")
    assert sum(1 for m in g2["tm_markers"] if m.get("ctype") == "guanche.reg.1") <= 6   # a 2 and a 1 in Galdar


def test_island_peoples_pride_leaves_the_game_with_no_independent_canary_space():
    gv = _gv()
    for s in EV.CANARIES:
        _own(gv, s, "castile")
    port = FakeCols(gv)
    EV.on_play(port, "TM-019", "TM-019", "france")
    assert port.removed == ["TM-019"]


def test_bencomo_already_there_takes_the_card_out():
    gv = _gv()
    gv["tm_markers"].append({"kind": "leader", "id": "bencomo", "space": "acentejo"})
    port = FakeCols(gv)
    EV.on_play(port, "TM-111", "TM-111", "spain")
    assert port.removed == ["TM-111"]


def test_portuguese_explorations_second_option_two_resources():
    gv = _gv()
    gv["colonies"] = {"cape_verde": {"owner": "portugal", "ocean": "ocean_1", "resource_id": 11},
                      "elmina": {"owner": "portugal", "ocean": "ocean_1", "resource_id": 12},
                      "congo": {"owner": "portugal", "ocean": "ocean_2", "resource_id": 13}}
    port = FakeCols(gv)
    EV.on_play(port, "TM-011", "TM-011", "portugal")
    p = EV.answer(port, "portugal", {"option": ["b"]})
    EV.answer(port, "portugal", {"first": ["cape_verde"], "zones": ["ocean_1", "ocean_2"]})
    assert port.taken[0] == ("cape_verde", "portugal") and port.taken[1][0] in ("elmina", "congo") and len(port.taken) == 2
    assert port.filled == [port.taken[0][0], port.taken[1][0]] and port.cps == [("portugal", 3)]


def test_barbary_pirates_second_option_takes_the_tlemcen_caravan():
    gv = _gv()
    gv["colonies"] = {"tlemcen": {"owner": "none", "ocean": None, "type": "caravan", "resource_id": 21}}
    port = FakeCols(gv)
    EV.on_play(port, "TM-012", "TM-012", "muslim")
    p = EV.answer(port, "muslim", {"option": ["units"]})
    p = EV.answer(port, "muslim", {"mix": ["reg"]})
    ans = {f["key"]: [f["options"][0]["value"]] for f in p["form"]["fields"]}
    EV.answer(port, "muslim", ans)
    assert port.taken == [("tlemcen", "muslim")] and port.filled == ["tlemcen"]


def test_ships_are_warned_off_a_plague_port():
    from app.castle.games.tm import movecheck as MC
    gv = _gv(castile=[])
    gv["tm_markers"] += [{"kind": "unit", "space": "cantabrian", "ctype": "spain.ns", "v": 1, "face": "S"},
                         {"kind": "status", "type": "plague", "space": "corunna"}]
    r = MC.check(gv, 1, "cantabrian", "corunna", [{"cls": "spain|ns|S", "n": 1}])
    assert any("Plague" in w for w in r["warnings"])
