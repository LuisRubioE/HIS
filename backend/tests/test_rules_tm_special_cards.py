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
    assert EV.on_play(port, "TM-022", "TM-022", "muslim") is None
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
