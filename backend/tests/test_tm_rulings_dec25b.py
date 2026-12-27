"""TM: the owner's second batch of rulings of 25 Dec 2026 (docs/CASTLE_FASE2_DISENO.md, section 71)."""
import copy
from types import SimpleNamespace as NS

import pytest

from app.castle import deck_engine as de
from app.castle.games.tm import engagement as E
from app.castle.games.tm import events as EV
from app.castle.games.tm import placement as PL
from app.castle.games.tm import winter_home as WH
from tests.test_rules_tm_events import FakeHands, _field_of, _play
from tests.test_rules_tm_events import _gv as _ev_gv
from tests.test_rules_tm_ocean_piracy import OFake
from tests.test_rules_tm_special_cards import Turn2
from tests.test_tm_audit_move import _gv, _lead, _status, _u

D = de._tm_board_def()


def _mil(sid, power, n):
    return [dict(m, face="M") for m in _u(sid, power, n)]


def _elig(gv, player):
    return de._tm_militia_eligible(de._TmBoard(NS(game_variables=gv), 3), player)


def _have(gv, sid, power):
    return sum(int(m.get("v") or 1) for m in gv["tm_markers"] if m.get("kind") == "unit" and m.get("space") == sid
               and (D["catalog"].get(m.get("ctype")) or {}).get("power") == power)


# ── 18.5, the militia: WINTER-14 and the Moriscos ────────────────────────────

def test_a_leader_keeps_only_the_militia_of_his_formation():
    big = _mil("talavera", "castile", 12)
    assert _elig(_gv(big), "spain") == {"talavera": 12}
    assert _elig(_gv(big, _lead("talavera", "mendoza")), "spain") == {"talavera": 6}            # Command Rating 6
    # two leaders, each his own; the regulars do not take the militia's places
    assert "talavera" not in _elig(_gv(big, _u("talavera", "castile", 3), _lead("talavera", "mendoza"), _lead("talavera", "duke_alba")), "spain")
    # a leader keeps only those he may command (5.1)
    both = _mil("talavera", "castile", 3) + _mil("talavera", "aragon", 4)
    assert _elig(_gv(both, _lead("talavera", "duke_alba")), "spain") == {"talavera": 4}
    assert "talavera" not in _elig(_gv(both, _lead("talavera", "gran_capitan")), "spain")


def test_the_militia_no_leader_commands_goes_first():
    gv = _gv(_mil("talavera", "castile", 1), _mil("talavera", "aragon", 2), _lead("talavera", "duke_alba"))
    b = de._TmBoard(NS(game_variables=gv), 3)
    ms = gv["tm_markers"]
    assert de._tm_remove_militia(ms, "spain", "talavera", 1, b) == 1
    assert (_have(gv, "talavera", "castile"), _have(gv, "talavera", "aragon")) == (1, 1)


def test_the_morisco_militia_rolls_too():
    mor = [{"kind": "unit", "space": s, "ctype": "morisco.reg.2-1", "v": 2} for s in ("setenil", "malaga")]
    reg = [{"kind": "unit", "space": "setenil", "ctype": "morisco.reg.1", "v": 1}]
    gv = _gv(mor, reg)
    assert _elig(gv, "muslim") == {"setenil": 2}                                        # not in a home key, not the regular
    b = de._TmBoard(NS(game_variables=gv), 3)
    assert de._tm_remove_militia(gv["tm_markers"], "muslim", "setenil", 1, b) == 1 and _have(gv, "setenil", "morisco") == 2


# ── 18.5, home: WINTER-8 and WINTER-9 ────────────────────────────────────────

C, A = "castile|inf|R", "aragon|inf|R"


def test_the_great_captain_takes_castilians_to_any_aragonese_key():
    gv = _gv(_u("calatrava", "castile", 6), _u("zaragoza", "aragon", 3), _lead("calatrava", "gran_capitan"))
    s = next(x for x in WH.options(gv, 3, "spain")["stacks"] if x["ref"] == "calatrava|castile")
    assert {"zaragoza", "valencia"} <= set(s["nearest"]) and s["needs_leader"]["zaragoza"] == "crown"
    plan = {"units": {"calatrava|castile": {C: {"zaragoza": 6}}}}
    with pytest.raises(WH.Refused, match="only with"):                    # only as part of his formation
        WH.apply(OFake(gv), "spain", copy.deepcopy(plan))
    port = OFake(gv)
    WH.apply(port, "spain", dict(plan, leaders={"gran_capitan": "zaragoza"}))
    assert (_have(port._gv, "zaragoza", "castile"), _have(port._gv, "zaragoza", "aragon")) == (6, 3)
    assert any(m.get("id") == "gran_capitan" and m["space"] == "zaragoza" for m in port._gv["tm_markers"])


def test_the_visitors_are_one_formation_of_their_leader():
    gv = _gv(_u("zaragoza", "castile", 14), _u("zaragoza", "aragon", 5), _lead("zaragoza", "gran_capitan"))
    s = next(x for x in WH.options(gv, 3, "spain")["stacks"] if x["ref"] == "zaragoza|castile")
    assert s["status"] == "may" and s["stay"] == 12                                      # his rating; the Aragonese do not count
    gv = _gv(_u("zaragoza", "castile", 3), _u("zaragoza", "aragon", 5))
    s = next(x for x in WH.options(gv, 3, "spain")["stacks"] if x["ref"] == "zaragoza|castile")
    assert s["status"] == "must" and "zaragoza" not in s["nearest"]                      # with no leader they leave, as before


def test_he_who_opens_the_key_stays_in_it():
    gv = _gv(_u("zaragoza", "castile", 6), _lead("zaragoza", "gran_capitan"))
    plan = {"units": {"zaragoza|castile": {C: {"stay": 6}}}, "leaders": {"gran_capitan": "seville"}}
    with pytest.raises(WH.Refused, match="only with"):
        WH.apply(OFake(gv), "spain", copy.deepcopy(plan))
    WH.apply(OFake(gv), "spain", dict(plan, leaders={}))


def test_no_leader_opens_no_key():
    gv = _gv(_u("calatrava", "castile", 6), _lead("calatrava", "duke_alba"))
    s = next(x for x in WH.options(gv, 3, "spain")["stacks"] if x["ref"] == "calatrava|castile")
    assert "zaragoza" not in s["nearest"] + s["home"] and "opened" not in s


def test_the_nasrid_and_the_anjou_leaders_open_theirs():
    gv = _gv(_u("sohail", "north_africa", 3), _lead("sohail", "el_zagal"), ctrl={"sohail": "nasrid"})
    s = next(x for x in WH.options(gv, 3, "muslim")["stacks"] if x["ref"] == "sohail|north_africa")
    assert "granada" in s["opened"] and s["needs_leader"]["granada"] == "nasrid"
    gv = _gv(_u("bayonne", "catalonia", 3), _lead("bayonne", "anjou"))
    s = next(x for x in WH.options(gv, 3, "france")["stacks"] if x["ref"] == "bayonne|catalonia")
    assert {"bordeaux", "lyon"} <= set(s["opened"]) and s["needs_leader"]["lyon"] == "anjou"


# ── no card adds units where there is Unrest or Plague ───────────────────────

@pytest.mark.parametrize("typ", ["unrest", "plague"])
def test_no_home_card_offers_a_space_in_unrest_or_with_plague(typ):
    gv = _ev_gv()
    assert "lisbon" in EV.home_spaces(gv, 1, "portugal", "portugal")
    gv["tm_markers"] += _status("lisbon", typ)
    assert "lisbon" not in EV.home_spaces(gv, 1, "portugal", "portugal")
    assert "lisbon" not in [s for s, _q in EV._merc_spaces(gv, 1, "portugal")]
    for nid, ans in (("TM-003", {"option": "b"}), ("TM-096", None)):
        port = FakeHands(copy.deepcopy(gv))
        p = _play(port, nid, "portugal")
        p = EV.answer(port, "portugal", ans) if ans else p
        assert "oporto" in str(p["form"]) and "lisbon" not in str(p["form"]), nid


def test_an_uprising_is_no_unrest_for_the_nasrids():
    gv = _gv(_status("sohail", "moriscos_up", "piece"))
    assert EV.calm(gv, ["sohail"], "morisco") == ["sohail"] and EV.calm(gv, ["sohail"], "castile") == []
    assert EV.calm(gv, ["sohail"], "nasrid") == []          # but no card places a Nasrid unit there (the ruling of 27 Dec 2026)


def test_a_home_card_with_no_calm_space_goes_on_without_the_units():
    gv = _ev_gv()
    for s in EV.home_spaces(gv, 1, "portugal", "portugal"):
        gv["tm_markers"] += _status(s, "unrest")
    port = FakeHands(gv)
    _play(port, "TM-003", "portugal")
    p = EV.answer(port, "portugal", {"option": "a"})
    assert all(not f["options"] and f["min"] == 0 for f in p["form"]["fields"])
    assert EV.answer(port, "portugal", {}) is None
    assert any(m.get("kind") == "nao" and m.get("space") == "built_naos" for m in port._gv["tm_markers"])


# ── POWERS-B-10: the Treaty of Barcelona ─────────────────────────────────────

def test_the_treaty_of_barcelona_leaves_catalonia_its_roussillon():
    gv = _gv(ctrl={"perpignan": "catalonia", "ceret": "france"})
    port = Turn2(gv, {})
    EV.on_play(port, "TM-118", "TM-118", "portugal")
    b = E.board(port._gv, 2)
    assert b.controller("perpignan") == "catalonia" and b.player_of(b.controller("ceret")) == "spain"


# ── Italian Renaissance ──────────────────────────────────────────────────────

def test_the_renaissance_needs_three_houses_that_can_go_down():
    gv = _ev_gv()
    hs = [h for h, _n in EV.HOUSES if h != "navarre"]
    for h in hs:
        EV.shift_noble(gv, h, -9)
    for h in hs[:2]:
        EV.shift_noble(gv, h, 1)
    port = FakeHands(copy.deepcopy(gv))
    assert _play(port, "TM-080", "spain") is None                                       # two: neither choice nor VP
    assert not ((port._gv.get("tm_vp") or {}).get("store") or {}).get("france")
    EV.shift_noble(gv, hs[2], 1)
    port = FakeHands(gv)
    p = _play(port, "TM-080", "spain")
    assert {o["value"] for o in _field_of(p, "houses")["options"]} == set(hs[:3])
    EV.answer(port, "france", {"shift": "yes", "houses": hs[:3]})
    assert all(EV.noble_level(port._gv, h) == -1 for h in hs[:3])


# ── MOVE-28, the Great Captain, the resources: the owner says where ──────────

def _shift(gv, sid, powers):
    out = EV.displace(gv, 1, sid, powers)
    port = FakeHands(gv)
    EV.pump(port)
    return out, port, port._gv.get("tm_event")


def test_the_owner_of_displaced_units_chooses_a_home_key():
    gv = _gv(_u("zahara", "castile", 3), _lead("zahara", "duke_alba"), ctrl={"zahara": "nasrid"})
    _o, port, p = _shift(gv, "zahara", ["castile"])
    f, = p["form"]["fields"]
    here = f["options"][0]["value"]
    assert p["asks"] == "spain" and _have(port._gv, here, "castile") >= 3
    vals = [o["value"] for o in f["options"]]
    assert {"valladolid", "segovia"} <= set(vals) and len(vals) == len(set(vals))
    n = _have(port._gv, "segovia", "castile")
    with pytest.raises(EV.Refused):
        EV.answer(port, "spain", {"p0": ["lisbon"]})
    assert EV.answer(port, "spain", {"p0": ["segovia"]}) is None
    assert _have(port._gv, "segovia", "castile") == n + 3 and _have(port._gv, "zahara", "castile") == 0
    assert any(m.get("id") == "duke_alba" and m["space"] == "segovia" for m in port._gv["tm_markers"])
    assert not port._gv.get(PL.ASKS) and not port._gv.get("tm_event_queue")


def test_left_where_they_are_nothing_moves():
    gv = _gv(_u("zahara", "castile", 3), ctrl={"zahara": "nasrid"})
    _o, port, p = _shift(gv, "zahara", ["castile"])
    before = copy.deepcopy(port._gv["tm_markers"])
    EV.answer(port, "spain", {"p0": [p["form"]["fields"][0]["options"][0]["value"]]})
    assert port._gv["tm_markers"] == before


def test_pieces_gone_elsewhere_are_not_asked_about():
    gv = _gv(_u("zahara", "castile", 3), ctrl={"zahara": "nasrid"})
    EV.displace(gv, 1, "zahara", ["castile"])
    to = gv[PL.ASKS][0]["to"]
    gv["tm_markers"] = [m for m in gv["tm_markers"] if not (m.get("kind") == "unit" and m.get("space") == to)]
    port = FakeHands(gv)
    EV.pump(port)
    assert not port._gv.get("tm_event") and not port._gv.get(PL.ASKS)


def test_a_player_answers_all_his_groups_in_one_form():
    gv = _gv(_u("zahara", "castile", 2), _u("sohail", "castile", 2), _u("zahara", "portugal", 1), ctrl={"zahara": "nasrid"})
    EV.displace(gv, 1, "zahara", ["castile", "portugal"])
    EV.displace(gv, 1, "sohail", ["castile"])
    port = FakeHands(gv)
    EV.pump(port)
    first = port._gv["tm_event"]
    n = {"spain": 2, "portugal": 1}
    assert len(first["form"]["fields"]) == n[first["asks"]]
    ans = lambda p: {f["key"]: [f["options"][0]["value"]] for f in p["form"]["fields"]}
    second = EV.answer(port, first["asks"], ans(first))
    assert {first["asks"], second["asks"]} == {"spain", "portugal"} and EV.answer(port, second["asks"], ans(second)) is None


def test_the_spaces_of_a_resource_are_offered_only_when_there_are_several():
    gv = _gv()
    PL.ask(gv, "portugal", "portugal", None, "lisbon", ["lisbon"], {"portugal|inf|R": 1}, why="resource")
    assert not gv.get(PL.ASKS) and not gv.get("tm_event_queue")
    PL.ask(gv, "portugal", "portugal", None, "lisbon", ["lisbon", "oporto"], {"portugal|inf|R": 1}, why="resource")
    assert gv[PL.ASKS][0]["options"] == ["lisbon", "oporto"] and len(gv["tm_event_queue"]) == 1


def test_no_event_has_a_home_card_chosen():
    """6.1: "Home Cards can never be taken from a power's hand when ... a specific card is chosen (Event card play)"."""
    class Hand(FakeHands):
        def hand_cards(self, f):
            return [{"id": 1, "nid": "TM-003", "name": "Overseas Kingdom", "home": True}, {"id": 2, "nid": "TM-096", "name": "x", "home": False}]

        def discard_card(self, f, i):
            self.gone = i
    port = Hand(_ev_gv())
    port.headline_now = True
    p = EV.on_play(port, "TM-072", "TM-072", "portugal", headline=True)
    minor = _field_of(p, "minor")["options"][0]["value"]
    with pytest.raises(EV.Refused):
        EV.answer(port, "portugal", {"discard": [1], "minor": [minor]})
    EV.answer(port, "portugal", {"discard": [2], "minor": [minor]})
    assert port.gone == 2
