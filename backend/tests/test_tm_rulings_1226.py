"""TM: the owner's rulings of 26 Dec 2026 (ten blocks of questions; docs/CASTLE_FASE2_DISENO.md, section 78).
Each test names its ruling."""
import copy

import pytest

from app.castle import deck_engine as de
from app.castle import models as cm
from app.castle.games.tm import actions as ACT
from app.castle.games.tm import assault as A
from app.castle.games.tm import deals as TD
from app.castle.games.tm import diplomacy as DIP
from app.castle.games.tm import engagement as E
from app.castle.games.tm import events as EV
from app.castle.games.tm import impulses as IMP
from app.castle.games.tm import ov_war as OV
from app.castle.games.tm import rome as RM
from app.castle.games.tm import sieges as SG
from app.castle.games.tm import winter_fleet as WF
from tests.test_rules_tm_assault import _besieged
from tests.test_rules_tm_engagement import D, Fake, _board, _find_two_sides, _walk, in_battle
from tests.test_rules_tm_events import FakeCols, FakeEv, FakeHands, _field_of, _gv, _n, _own, _play
from tests.test_tm_audit2_c import ROWS, Table, _retrieve, table  # noqa: F401 (the fixture)


def _u(space, ctype, n=1, **kw):
    return [dict({"kind": "unit", "space": space, "ctype": ctype, "v": 1}, **kw) for _ in range(n)]


def _status(gv, sid, t="unrest"):
    gv["tm_markers"].append({"kind": "status", "type": t, "space": sid})


# ── block 2: the cards ────────────────────────────────────────────────────────

@pytest.mark.parametrize("must", [(), (1,), (1, 2)])
def test_2_2_a_mandatory_event_is_never_discarded(must):
    """TM-123: of the two cards taken, a Mandatory Event stays and the other goes; with two (or none), he chooses."""
    class P(FakeHands):
        def hand_cards(self, f):
            return [{"id": i, "nid": f"X{i}", "name": f"card {i}", "mandatory": i in must} for i in (1, 2)] if f == "france" else \
                [{"id": 1 if f == "spain" else 2, "nid": "X", "name": "x"}]

        def steal(self, *a, **k): return 1
    port = P(_gv())
    ids = iter([1, 2])
    old, EV._steal_id = EV._steal_id, lambda *a: next(ids)
    try:
        p = _play(port, "TM-123", "france")
    finally:
        EV._steal_id = old
    only = p["form"]["fields"][0]["hand"]["only"]
    assert only == ([1] if must == (1,) else [1, 2]) and sorted(p["data"]["ids"]) == [1, 2]


def test_2_3_no_player_discards_from_his_hand_by_himself(table):
    t = table()
    t.ready("spain", 1, {"spain": ["TM-083", "TM-055"]})
    i = t.inst("TM-055")
    r = t.call("spain", "POST", f"/cards/{i.id}/discard-hand", 403, {})
    assert "moderator" in r["detail"] and t.state_of("TM-055") == "in_hand"


@pytest.mark.parametrize("play", [True, False])
def test_2_4_the_card_tanto_monta_takes_back_as_a_headline(table, play):
    """Played in the same segment, or held; the segment goes on after it."""
    t = table()
    t.headlines(("spain", "TM-005", "TM-055"), ("france", "TM-081", "TM-093"), turn=3)
    t.card("TM-108", None, "discarded")
    _retrieve(t, headline=True)
    t.answer("spain", card=[str(t.inst("TM-108").id)])
    assert EV.pending(t.gv) is None and (t.phase().extra_state or {}).get("waiting") == "spain"
    assert t.why("spain", "TM-108", "ops") is None and t.why("spain", "TM-055", "ops")      # that card and no other
    if play:
        t.play("spain", "TM-108", "ops")
        assert t.left("spain") == int(ROWS["TM-108"]["ops_value"])
        assert t.why("spain", "TM-055", "ops")
    t.call("spain", "POST", "/tm/headlines/end-impulse", 200)
    assert not (t.phase().extra_state or {}).get("waiting") and t.phase().current_rank == 2
    assert t.state_of("TM-108") == ("discarded" if play else "in_hand")


def test_1_1_the_italian_prince_is_no_headline(table):
    """TM-124: "An Action Phase only event"."""
    t = table()
    t.headlines(("spain", "TM-124", "TM-055"), ("france", "TM-081", "TM-093"), turn=3)
    t.headline("spain")                         # one submitted before the rule: nothing happens
    assert EV.pending(t.gv) is None
    assert EV.event_problem(t.gv, 3, "TM-124", "spain", headline=True) and not EV.event_problem(t.gv, 3, "TM-124", "spain")


# ── block 3: unrest ───────────────────────────────────────────────────────────

def test_3_1_a_space_in_unrest_gives_its_holder_nothing():
    gv = _gv()
    _own(gv, "ceuta", "north_africa")
    b = lambda: de._TmBoard(type("G", (), {"game_variables": gv})(), 3)
    assert b().benefits("muslim", "ceuta") and not b().benefits("spain", "ceuta")
    _status(gv, "ceuta")
    assert b().held_by("muslim", "ceuta") and not b().benefits("muslim", "ceuta")


# ── block 4: wars and leaders ─────────────────────────────────────────────────

def test_4_1_rome_parts_the_allies_now_at_war():
    gv = _gv()
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("space") != "rome"]
    _own(gv, "rome", "north_africa")
    DIP._set_relation(gv, "france", "north_africa", "allied")
    gv["tm_markers"] += _u("rome", "north_africa.inf.1", 2, face="R") + _u("rome", "france.inf.1", 1, face="R")
    out, logs = RM.watch(gv, 4)
    data = next(d for k, d in logs if k == "tm_rome_muslim")
    assert data["displaced"] and not any(m.get("space") == "rome" and m.get("ctype") == "france.inf.1" for m in out["tm_markers"])
    assert DIP.relation(out, "france", "north_africa") == "war" and "again" not in data


def test_4_2_a_spanish_leader_in_zahara_is_captured():
    gv = _gv(castile=[("zahara", 2, "castile.inf.1")])
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("id") != "mendoza"] + [{"kind": "leader", "id": "mendoza", "space": "zahara"}]
    port = FakeEv(gv)
    _play(port, "TM-022", "muslim")
    assert next(m for m in port._gv["tm_markers"] if m.get("id") == "mendoza")["space"] == "dungeon.muslim"


def test_4_4_a_peace_displaces_the_besiegers_even_with_a_retreat():
    gv, to = _besieged(n_out=3)
    assert SG.retreat_spaces(gv, 1, to, ["portugal"])                    # 15.3 would have offered him one
    DIP._set_relation(gv, "portugal", "castile", None)
    DIP._set_relation(gv, "portugal", "spain", None)
    gv["peace_alcacovas"] = True
    out, ev = SG.peace(gv, 1, "portugal", "spain")
    e = next(x for x in ev if x["result"] == "peace")
    assert e["displaced"] and "to" not in e and not any(
        m.get("space") == to and m.get("ctype") == "portugal.inf.1" for m in out["tm_markers"])


# ── block 5: the Papacy ───────────────────────────────────────────────────────

def test_5_1_rome_taken_again_has_its_checks_and_no_vp():
    gv = _gv()
    _own(gv, "rome", "north_africa")
    gv["tm_rome_muslim_turn"], gv["tm_rome_muslim_held"] = 2, False
    out, logs = RM.watch(gv, 5)
    data = next(d for k, d in logs if k == "tm_rome_muslim")
    assert data["again"] and out["tm_rome_muslim_turn"] == 2 and out["tm_rome_muslim_held"]
    assert [q["nid"] for q in out["tm_event_queue"]] == [EV.ROME_CHECKS]
    assert not RM.watch(out, 5)[1]                                       # once


def test_5_3_rome_is_ceded_only_to_an_enemy_of_the_papacy():
    gv = _gv()
    _own(gv, "rome", "aragon")
    assert "at war with the Papacy" in TD.yield_problem(gv, 3, "rome", "spain", "france")
    DIP._set_relation(gv, "france", "papacy", "war")
    assert TD.yield_problem(gv, 3, "rome", "spain", "france") is None


# ── block 6: rolls ────────────────────────────────────────────────────────────

def test_6_2_the_alhambra_takes_three_ordinary_dice_and_the_siege_masters_still_hit_on_3():
    from tests.test_tm_audit2_d import _gv as gv_d, _u as u_d
    for units, siege_left in ((5, 3), (2, 2)):                           # the ordinary dice first, then the others
        gv = gv_d(u_d("malaga", "castile", units), ctrl={"malaga": "nasrid"}, war=[("nasrid", "spain")])
        gv = SG.record(gv, "malaga", "spain", ["castile"], "muslim", [], 1, 0)
        port = Fake(gv, dice=[6] * units + [1] + [6, 6, 6] + [4] * (units - 3 if units > 3 else 0) + [3] * siege_left,
                    hands={"muslim": ["TM-001"], "spain": ["TM-052"]})
        port.impulses = lambda p: 1
        st = _walk(port, A.start(port, "malaga", E.picks_of(gv, "malaga", ["castile"]), "spain"), {}, stop=("a_after",))
        st = E.answer(port, "spain", "card", {"nid": "TM-052"})
        E.answer(port, "muslim", "card", {"nid": "TM-001"})
        d = port.logged("tm_assault_alhambra")[0]
        assert len(d["dice"]) == max(0, units - 3) and d["siege"] == [3] * siege_left and d["hits"] == siege_left
        assert d["before"] == units + 3


def test_6_3_allied_majors_make_one_stack():
    gv = _gv(portugal=[("lisbon", 3, "portugal.inf.1")])
    gv["tm_markers"] = [m for m in gv["tm_markers"] if not (m.get("kind") == "unit" and m.get("space") == "lisbon")]
    gv["tm_markers"] += _u("lisbon", "portugal.inf.1", 3, face="R") + _u("lisbon", "france.inf.1", 2, face="R")
    DIP._set_relation(gv, "portugal", "france", None)
    assert not [s for s in EV.famine_stacks(gv, "spain") if s["space"] == "lisbon"]
    DIP._set_relation(gv, "portugal", "france", "allied")
    s, = [s for s in EV.famine_stacks(gv, "spain") if s["space"] == "lisbon"]
    assert s["n"] == 5 and s["lose"] == 2 and set(s["sides"]) == {"portugal", "france"}
    s, = [s for s in EV.famine_stacks(gv, "france") if s["space"] == "lisbon"]
    assert s["lose"] == 1 and s["side"] == "france"


def test_6_4_la_gomera_is_independent_after_the_rebellion():
    gv = _gv()
    _own(gv, "la_gomera", "castile")
    port = FakeHands(gv)
    _play(port, "TM-104", "france")
    assert not any(m.get("kind") == "control" and m.get("space") == "la_gomera" for m in port._gv["tm_markers"])


# ── block 7: resources ────────────────────────────────────────────────────────

def test_7_2_a_settlement_taken_by_a_card_waits_for_its_next_resource():
    from tests.test_rules_tm_events import _cols
    port = FakeCols(_cols(_gv(), explored=("ocean_1",)))
    _play(port, "TM-093", "portugal")
    EV.answer(port, "portugal", {"colony": "cape_verde"})
    assert port.refills == [False]


class Fleet:
    """The port of the Winter fleet, with the loot of one Nao."""
    def __init__(self, gv, faces, loot):
        self._gv, self.faces, self.loot, self.home, self.hand, self.gone, self.shown = gv, list(faces), loot, [], [], [], []

    def gv(self): return copy.deepcopy(self._gv)
    def save_gv(self, gv): self._gv = copy.deepcopy(gv)
    def turn(self): return 4
    def log(self, *a): pass
    def roll(self, n, why=""): return [self.faces.pop(0) for _ in range(n)]
    def loot_ids(self, p, c): return list(self.loot.get(c, []))
    def loot_home(self, p, c, now=True): self.home += self.loot.pop(c, []); assert not now
    def loot_to_hand(self, p, c): self.hand += self.loot[c]; return self.loot.pop(c)
    def payables(self, f): return [{"id": i, "nid": f"R{i}", "name": "resource"} for i in self.hand]
    def discard_payable(self, f, i): self.hand.remove(i); self.gone.append(i)
    def reveal_resource(self, f, i): self.shown.append(i)


@pytest.mark.parametrize("damaged", [True, False])
def test_7_3_a_damaged_nao_delivers_the_resource_its_owner_chooses(damaged):
    from app.castle.games.tm import moves as mv
    from app.castle.games.tm import ocean_piracy as OP
    nid = next(x["id"] for x in mv.raw()["naos"] if x["power"] == "portugal" and x["id"] not in WF.EXPLORERS)
    gv = {"tm_board": True, "tm_markers": [m for m in copy.deepcopy(D["initial"]) if ".ns" not in str(m.get("ctype"))
                                           and not (m.get("kind") == "leader" and D["leaders"][m["id"]].get("naval"))]
          + [dict({"kind": "nao", "id": nid, "space": "ocean_1"}, **({"damaged": True} if damaged else {}))], OP.LOOT_KEY: {nid: 1}}
    port = Fleet(gv, [6, 6], {1: [501, 502]})
    rep = WF.apply(port, "portugal", {"naos": {nid: "built"}}, {})
    assert rep["naos"][0]["resources"] == (1 if damaged else 2)
    if not damaged:
        assert port.home == [501, 502] and not port._gv.get("tm_event_queue")
        return
    assert port.home == [] and port._gv["tm_event_queue"][0]["nid"] == EV.CARGO_NID
    EV.pump(port)
    p = EV.pending(port._gv)
    assert p["asks"] == "portugal" and "501" not in str(p["form"]["fields"][0]["options"])
    EV.answer(port, "portugal", {"keep": [502]})
    assert port.gone == [501] and port.shown == [502] and EV.pending(port._gv) is None


# ── block 8: France's extension; the uprising; returned leaders ───────────────

def test_8_1_one_extension_treaties_or_a_resource():
    st = {"turn": 4, "n": 3, "current": "muslim", "log": [
        {"n": 3, "player": "france", "kind": "ops", "cp": 4, "spent": [{"action": "influence", "cp": 4}]}]}      # its card spent (27 Dec 2026)
    assert IMP.treaty_problem(st, 4) is None and IMP.may_play(st, 4, "france", (), resource=True) is None
    one = IMP.note_treaty(st, 4, "Senlis")
    assert "already extended" in IMP.may_play(one, 4, "france", (), resource=True)
    assert IMP.treaty_problem(one, 4) is None                            # the second treaty in the same extension
    both = IMP.note_treaty(one, 4, "Barcelona")
    assert both["log"][0]["special_ext"]["names"] == ["Senlis", "Barcelona"]
    res, warn = IMP.extend(st, 4, "france", "2 CP", 2)
    assert not warn and "one extension" in IMP.treaty_problem(res, 4)


def test_8_1_signed_before_the_card_it_is_that_impulse_s_extension():
    st = {"turn": 4, "n": 2, "current": "france", "log": [{"n": 2, "player": "spain", "kind": "ops", "cp": 4, "done": True}]}
    assert "after the card" in IMP.treaty_problem(st, 4)                  # refused since 27 Dec 2026
    st[IMP.TREATY_BEFORE] = 2                                            # signed so in a game of before
    st, _w = IMP.note(st, 4, "france", "ops", set(), card="x", cp=4)
    assert "already extended" in IMP.may_play(st, 4, "france", (), resource=True)
    st["log"][-1]["done"] = True
    for q in ("muslim", "portugal", "spain"):
        st, _w = IMP.note(st, 4, q, "ops", set(), card="x", cp=1)
        st["log"][-1]["done"] = True
    st, _w = IMP.note(st, 4, "france", "ops", set(), card="y", cp=4)     # the next one is another
    st, _n = IMP.give_up(st, 4, "france")
    assert IMP.may_play(st, 4, "france", (), resource=True) is None


def test_8_1_over_the_network(table):
    t = table()
    t.ready("france", 4, {"france": ["TM-083"], "spain": ["TM-081"]})
    t.set(tm_markers=[m for m in t.gv["tm_markers"] if m.get("space") not in ("war_burgundy", "war_brittany")])
    t.play("france", "TM-083", "ops")
    t.call("france", "POST", "/tm/senlis", 400, {})                      # its CP first, or given up (27 Dec 2026)
    t.call("france", "POST", "/tm/impulse/give-up", 200, {"cp": t.left("france")})
    t.call("france", "POST", "/tm/senlis", 200, {})
    assert t.impulse()["special_ext"]["kind"] == "treaty" and not t.left("france")


def test_8_2_the_nasrid_recruits_not_where_the_uprising_is():
    gv = _gv()
    for s in ("zahara", "sohail", "granada"):
        _own(gv, s, "nasrid")
    before = EV.home_spaces(gv, 4, "nasrid", "muslim")
    assert {"zahara", "granada"} <= set(before)
    gv["tm_markers"].append({"kind": "piece", "type": "moriscos_up", "space": "zahara"})
    assert "zahara" in E.uprising_spaces(gv)
    assert "zahara" not in EV.home_spaces(gv, 4, "nasrid", "muslim") and "granada" in EV.home_spaces(gv, 4, "nasrid", "muslim")
    assert ("zahara", "nasrid") not in ACT._home_spaces0(gv, 4, "muslim") and ("granada", "nasrid") in ACT._home_spaces0(gv, 4, "muslim")


# ── block 9: orders, windows, secrets ─────────────────────────────────────────

def test_9_1_the_player_says_which_of_his_powers():
    gv = _gv()
    port = FakeHands(gv)
    _play(port, "TM-096", "spain")
    p = EV.answer(port, "spain", {"u0": "reg|avila", "u1": "cav|avila"})
    assert {o["value"] for o in _field_of(p, "q0")["options"]} == {"castile", "aragon"}
    a, c = _n(port, "avila", "aragon"), _n(port, "avila", "castile")
    assert EV.answer(port, "spain", {"q0": "aragon", "q1": "castile"}) is None
    assert (_n(port, "avila", "aragon"), _n(port, "avila", "castile")) == (a + 1, c + 1)


def _with_witchcraft(t, holder, nid, **groups):
    t.card("TM-062", holder)
    t.call(holder, "POST", "/tm/response-config", 200, {"mode": "pause", "targets": {nid: "any"}})
    if groups:
        cfg = copy.deepcopy(t.gv.get("tm_window_cfg") or {})
        cfg[holder] = groups
        t.set(tm_window_cfg=cfg)


def _crown(t):
    t.ready("spain", 4, {"spain": ["TM-005", "TM-055"], "france": ["TM-008"], "muslim": ["TM-083"]})
    t.card("TM-108", None, "discarded")
    _with_witchcraft(t, "muslim", "TM-008")
    _retrieve(t)
    t.answer("spain", card=[str(t.inst("TM-108").id)])
    assert EV.asks(EV.pending(t.gv)) == "france"
    t.answer("france", crown="yes")


@pytest.mark.parametrize("use", [True, False])
def test_9_2_witchcraft_answers_the_power_of_the_crown(table, use):
    t = table()
    _crown(t)
    w = t.gv["pending_witchcraft"]
    assert w["card_natural_id"] == "TM-008" and EV.pending(t.gv)         # nothing done yet
    t.call("muslim", "POST", "/events/witchcraft-response", 200, {"use": use, "faction": "muslim"})
    assert not t.gv.get("pending_witchcraft") and EV.pending(t.gv) is None
    assert t.state_of("TM-008") == "discarded"
    assert t.state_of("TM-108") == ("in_hand" if use else "discarded")   # cancelled, the retrieval happens
    assert t.state_of("TM-062") == ("discarded" if use else "in_hand")


@pytest.mark.parametrize("use", [True, False])
def test_9_2_witchcraft_answers_arquebusiers_in_the_ottoman_venetian_war(table, use):
    t = table()
    t.ready("spain", 4, {"spain": ["TM-129", "TM-042"], "france": ["TM-083"]})
    _with_witchcraft(t, "france", "TM-083", cancel="held")
    t.play("spain", "TM-129")
    t.answer("spain", go="yes")
    p = EV.pending(t.gv)
    assert (p.get("data") or {}).get("step") == "ov_arq" and EV.asks(p) == "spain"
    t.answer("spain", arq="yes")
    assert t.gv["pending_witchcraft"]["card_natural_id"] == "TM-042" and t.gv["tm_ov_war"]
    t.call("france", "POST", "/events/witchcraft-response", 200, {"use": use, "faction": "france"})
    assert not t.gv.get("pending_witchcraft") and t.state_of("TM-042") == "discarded"
    assert bool(t.logs("tm_naval_card")) == (not use)
    p = EV.pending(t.gv)                                                 # the round was fought
    assert p is None or (p.get("data") or {}).get("step") != "ov_arq"
    assert t.gv["tm_ov_war"]["fought"][0] == 4


def test_9_3_the_owner_orders_his_land_interceptions():
    frm, to, a, b = _find_two_sides()
    gv = _board(portugal=[(frm, 2, None)], castile=[(a, 2, None), (b, 2, None)])
    port = Fake(gv, dice=[1, 1, 6, 6])
    st = E.start(port, frm, to, E.picks_of(gv, frm, ["portugal"]), by="t")
    st = _walk(port, st, {}, stop=("intercept",))
    first = st["pending"]["space"]
    other, = st["pending"]["others"]
    st = E.answer(port, "spain", "first", {"space": other})
    assert st["pending"]["space"] == other and st["pending"]["others"] == [first]
    with pytest.raises(E.Refused, match="13.2"):
        E.answer(port, "spain", "first", {"space": frm})


def test_9_4_the_ransom_card_is_named_to_two(table):
    t = table()
    g = t.game()
    de._log(t.db, g.id, 1, None, "x", "tm_ransom_paid", {"type": "card", "card": "Witchcraft", "faction": "portugal",
                                                         "captor": "spain", "leader": "João II", "space": "Lisbon"})
    t.db.commit()

    def seen(f):
        rows = t.call(f, "GET", "/log")
        rows = rows if isinstance(rows, list) else rows.get("entries") or rows.get("items")
        return next(r for r in rows if r["action_type"] == "tm_ransom_paid")["action_data"].get("card")
    assert seen("portugal") == seen("spain") == seen("moderator") == "Witchcraft"
    assert seen("france") is None and seen("muslim") is None


# ── over the network: the Winter's Naos, the returned leaders ─────────────────

def _aboard(t, player, nid_nao, *cards, damaged=False):
    """These resources aboard this Nao in Ocean Zone 1, its player's dice good."""
    from app.castle.games.tm import ocean_piracy as OP
    for c in cards:
        i = t.card(c, player, "stored_loot")
        i.loot_container = 1
    t.db.commit()
    ms = [m for m in t.gv["tm_markers"] if m.get("kind") != "nao" and not str(m.get("ctype") or "").endswith(".ns")
          and not (m.get("kind") == "leader" and (D["leaders"].get(m.get("id")) or {}).get("naval"))]
    nao = dict({"kind": "nao", "id": nid_nao, "space": "ocean_1"}, **({"damaged": True} if damaged else {}))
    t.set(tm_markers=ms + [nao], **{OP.LOOT_KEY: {nid_nao: 1}})


def _portuguese_nao():
    from app.castle.games.tm import moves as mv
    return next(x["id"] for x in mv.raw()["naos"] if x["power"] == "portugal" and x["id"] not in WF.EXPLORERS)


def _resource(name, deck="naval", skip=()):
    return next(k for k, r in ROWS.items() if r.get("deck_type") == deck and str(r.get("name")).startswith(name) and k not in skip)


def test_the_vp_a_nao_brings_home_in_the_winter_stays(table, monkeypatch):
    """Found on the way: the fleet's own save wiped the VP, the units or the +1 Card marker of the resource (18.8)."""
    t = table()
    t.ready("portugal", 4)
    nid, vp = _portuguese_nao(), _resource("+")
    draw = _resource("Draw", "naval") if any(str(r.get("name")).lower().startswith("draw card") and r.get("deck_type") == "naval" for r in ROWS.values()) else None
    _aboard(t, "portugal", nid, vp, *([draw] if draw else []))
    monkeypatch.setattr(WF, "_nav", lambda *a, **k: ([6, 6], "ok"))
    before = len(((t.gv.get("tm_vp") or {}).get("store") or {}).get("portugal") or [])
    de.tm_winter_fleet(t.db, t.game(), "portugal", {"naos": {nid: "built"}}, None, "x")
    t.db.commit()
    assert len(t.gv["tm_vp"]["store"]["portugal"]) == before + 1 and t.state_of(vp) == "removed"
    if draw:
        assert t.state_of(draw) == "discarded" and (t.gv["tm_vp"]["cards"] or {}).get("portugal")       # not drawn now: a +1 Card marker
    assert next(m for m in t.gv["tm_markers"] if m.get("id") == nid)["space"] == "turn_track"


def test_7_3_over_the_network(table, monkeypatch):
    t = table()
    t.ready("portugal", 4)
    nid, a = _portuguese_nao(), _resource("+")
    b = next(k for k, r in ROWS.items() if r.get("deck_type") == "naval" and "CP" in str(r.get("name")) and k != a)
    _aboard(t, "portugal", nid, a, b, damaged=True)
    monkeypatch.setattr(WF, "_nav", lambda *x, **k: ([6, 6], "ok"))
    de.tm_winter_fleet(t.db, t.game(), "portugal", {"naos": {nid: "built"}}, None, "x")
    t.db.commit()
    t.call("spain", "POST", "/message", 201, {"message": "x"})            # any write: CASTLE asks what is queued
    p = EV.pending(t.gv)
    assert p and p["nid"] == EV.CARGO_NID and EV.asks(p) == "portugal"
    seen = str(t.call("spain", "GET", ""))
    assert ROWS[a]["name"] not in str(p) and str(t.inst(a).id) not in str(p["form"]["fields"][0]["options"]) and seen
    t.answer("portugal", keep=[t.inst(b).id])
    assert EV.pending(t.gv) is None and t.state_of(a) == "discarded" and t.state_of(b) == "in_hand"


def test_8_4_the_owner_says_where_his_returned_leader_goes():
    gv = _gv()
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("id") != "mendoza"] + [{"kind": "leader", "id": "mendoza", "space": "dungeon.muslim"}]
    opts = TD.leader_spaces(gv, 1, "castile")
    assert len(opts) > 1
    book = {}
    TD._check_one(gv, 1, "muslim", "spain", {"kind": "leader", "id": "mendoza"}, book)
    assert next(m for m in gv["tm_markers"] if m.get("id") == "mendoza")["space"] == opts[0]
    q, = [x for x in gv["tm_event_queue"] if x["nid"] == "12.5/place"]
    assert q["player"] == "spain"


@pytest.mark.parametrize("who,deck", [("muslim", "caravan"), ("france", "naval")])
def test_7_1_an_untyped_resource_is_a_caravan_for_the_muslim(who, deck):
    drawn = []
    old, EV._draw = EV._draw, lambda port, p, d="main", *a, **k: drawn.append(d) or "x"
    try:
        port = FakeHands(_gv(), dice=[6, 6, 6])
        p = _play(port, "TM-081", who)
        n = _field_of(p, "n") if p and any(f["key"] == "n" for f in p["form"]["fields"]) else p["form"]["fields"][0]
        EV.answer(port, who, {n["key"]: n["options"][-1]["value"]})
    finally:
        EV._draw = old
    assert [d for d in drawn if d != "main"] == [deck]
