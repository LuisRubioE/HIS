"""TM cards completed in batch C: the Alhambra's assault reroll (TM-001) and the
Morisco Uprising placed as 20.1 says (TM-125)."""
from app.castle import deck_engine as de
from app.castle.games.tm import assault as A, engagement as E, events as EV, sieges as SG
from tests.test_rules_tm_engagement import Fake, _board, _walk
from tests.test_rules_tm_events import FakeHands, _field_of, _gv, _play


def _baza(n_out=4):
    gv = _board(castile=[("baza", n_out, None)])
    gv["tm_markers"].append({"kind": "unit", "space": "baza", "ctype": "nasrid.inf.1", "v": 1, "face": "R"})
    de._tm_set_control(gv["tm_markers"], de._tm_board_def(), "baza", "nasrid")
    return SG.record(gv, "baza", "spain", ["castile"], "muslim", ["nasrid"], 1, 0)


def _assault(gv, dice, hands):
    port = Fake(gv, dice=dice, hands=hands)
    port.impulses = lambda p: 1
    return port, A.start(port, "baza", E.picks_of(gv, "baza", ["castile"]), "spain")


def test_the_alhambra_makes_the_attacker_reroll_with_three_fewer_dice():
    port, st = _assault(_baza(n_out=8), [5] * 4 + [1] * 12 + [5], {"muslim": ["TM-001"]})
    st = _walk(port, st, {"a_alhambra": lambda s: ("card", {"nid": "TM-001"})},
               stop=("battle",))
    roll = port.logged("tm_assault_roll")[0]
    alh = port.logged("tm_assault_alhambra")[0]
    assert alh["before"] == roll["attacker"]["hits"] and len(alh["dice"]) == len(roll["attacker"]["dice"]) - 3
    assert port.hands["muslim"] == []


def test_the_alhambra_is_only_for_a_nasrid_defender():
    port, st = _assault(_baza(), [1] * 20, {"spain": ["TM-001"]})
    st = _walk(port, st, {}, stop=("a_alhambra", "a_after",))
    assert st["step"] == "a_after" and "TM-001" not in st["pending"]["cards"]      # not the Muslim's: nobody is asked
    import pytest
    with pytest.raises(E.Refused):
        E.answer(port, "spain", "card", {"nid": "TM-001"})


def _spain_holds(gv, *sids):
    for s in sids:
        de._tm_set_control(gv["tm_markers"], de._tm_board_def(), s, "castile")
    gv["tm_markers"] = [m for m in gv["tm_markers"] if not (m.get("kind") in ("unit", "leader") and m.get("space") in sids)]
    return gv


def test_morisco_uprising_regulars_and_markers_where_20_1_says():
    port = FakeHands(_spain_holds(_gv(), "malaga", "setenil", "sohail", "zahara"))
    p = _play(port, "TM-125", "france")
    reg = [o["value"] for o in _field_of(p, "reg")["options"]]
    up = [o["value"] for o in _field_of(p, "up")["options"]]
    assert "malaga" in reg and "malaga" not in up and {"setenil", "sohail", "zahara"} <= set(up)
    import pytest
    with pytest.raises(EV.Refused):
        EV.answer(port, "muslim", {"reg": ["setenil"], "up": ["setenil"]})
    EV.answer(port, "muslim", {"reg": ["malaga", "setenil"], "up": ["sohail", "zahara"]})
    gv = port._gv
    b = E.board(gv, 1)
    assert all(b.controller(s) == "nasrid" for s in ("malaga", "setenil", "sohail", "zahara"))
    regs = [m["space"] for m in gv["tm_markers"] if m.get("ctype") == "morisco.reg.1"]
    ups = [m["space"] for m in gv["tm_markers"] if m.get("type") == "moriscos_up"]
    assert sorted(regs) == ["malaga", "setenil"] and sorted(ups) == ["sohail", "zahara"]
    lost = {m["space"] for m in gv["tm_markers"] if m.get("kind") == "control" and m.get("power") == "nasrid" and m.get("lost")}
    assert lost == {"setenil", "sohail"}            # Nasrid non-key home spaces: not home spaces until the Winter


def test_morisco_regulars_both_in_one_space_and_only_two_of_them():
    gv = _spain_holds(_gv(), "malaga", "setenil")
    gv["tm_markers"].append({"kind": "unit", "space": "albox", "ctype": "morisco.reg.1", "v": 1})
    gv["tm_markers"].append({"kind": "unit", "space": "albox", "ctype": "morisco.reg.1", "v": 1})
    port = FakeHands(gv)
    _play(port, "TM-125", "france")
    EV.answer(port, "muslim", {"reg": ["setenil"], "up": []})
    regs = [m["space"] for m in port._gv["tm_markers"] if m.get("ctype") == "morisco.reg.1"]
    assert regs == ["setenil", "setenil"]


def _fez(n=6, where="asilah"):
    gv = _gv()
    de._tm_set_control(gv["tm_markers"], de._tm_board_def(), where, "portugal")
    gv["tm_markers"] = [m for m in gv["tm_markers"] if not (m.get("kind") in ("unit", "leader") and m.get("space") == where)]
    gv["tm_markers"] += [{"kind": "unit", "space": where, "ctype": "portugal.inf.1", "v": 1, "face": "R"} for _ in range(n)]
    port = FakeHands(gv)
    port.payables = lambda f: [{"id": 7, "name": "A card", "cp": 3, "resource": False}, {"id": 8, "name": "Res", "cp": 5, "resource": True}]
    port.paid = []
    port.discard_payable = lambda f, i: port.paid.append((f, i))
    return port


def _units(port, where="asilah"):
    return sum(int(m.get("v") or 1) for m in port._gv["tm_markers"] if m.get("kind") == "unit" and m.get("space") == where
               and m.get("ctype", "").startswith("portugal."))


def test_the_desert_portugal_pays_3_cp_and_keeps_six():
    port = _fez(n=8)
    _play(port, "TM-071", "muslim")
    p = EV.answer(port, "muslim", {"option": "fez"}) or port._gv["tm_event"]
    assert port._gv["tm_event"]["asks"] == "portugal"
    p = EV.answer(port, "portugal", {"pay": [7]}) or port._gv["tm_event"]
    assert port.paid == [("portugal", 7)]
    lose = _field_of(port._gv["tm_event"], "lose")
    assert lose["min"] == lose["max"] == 2
    EV.answer(port, "portugal", {"lose": [o["value"] for o in lose["options"]][:2]})
    assert _units(port) == 6


def test_the_desert_without_a_discard_all_are_lost_and_5_cp_keeps_all():
    port = _fez(n=5)
    _play(port, "TM-071", "muslim")
    EV.answer(port, "muslim", {"option": "fez"})
    EV.answer(port, "portugal", {"pay": []})
    assert _units(port) == 0
    port = _fez(n=5)
    _play(port, "TM-071", "muslim")
    EV.answer(port, "muslim", {"option": "fez"})
    EV.answer(port, "portugal", {"pay": [8]})
    assert _units(port) == 5 and port.paid == [("portugal", 8)]


def test_payables_lists_cards_and_resources_and_discards_either(new_game, db):
    from app.castle import models as cm
    from app.castle.games.tm.events_db import EventPort
    gid = new_game("tm")["id"]
    game = db.get(cm.CastleGame, gid)
    pl = next(p for p in game.players if p.faction == "portugal")
    made = []
    for i, deck in enumerate(("naval", "main")):
        card = cm.CastleCard(game_type_code="tm", card_natural_id=f"TM-PAY{i}", name=f"pay {i}", deck_type=deck, ops_value=3 + i)
        db.add(card)
        db.flush()
        inst = cm.CastleGameCardInstance(game_id=gid, card_id=card.id, deck_type=deck, state="in_hand", held_by_player_id=pl.id)
        db.add(inst)
        db.flush()
        made.append(inst.id)
    db.commit()
    port = EventPort(db, game, 1, "t")
    got = {c["id"]: c for c in port.payables("portugal")}
    assert got[made[0]]["resource"] and got[made[0]]["cp"] == 3 and not got[made[1]]["resource"] and got[made[1]]["cp"] == 4
    port.discard_payable("portugal", made[0])
    port.discard_payable("portugal", made[1])
    db.expire_all()
    assert all(db.get(cm.CastleGameCardInstance, i).state != "in_hand" for i in made)


def _rebel_port(sid, power, ctype, **gvx):
    gv = _gv()
    de._tm_set_control(gv["tm_markers"], de._tm_board_def(), sid, power)
    gv["tm_markers"] = [m for m in gv["tm_markers"] if not (m.get("kind") in ("unit", "leader") and m.get("space") == sid)]
    gv["tm_markers"].append({"kind": "unit", "space": sid, "ctype": ctype, "v": 1, "face": "R"})
    gv.update(gvx)
    return FakeHands(gv, dice=[6, 1, 1, 1, 1, 1])


def test_city_states_rebel_ragusa_gets_five_independent_regulars():
    port = _rebel_port("ragusa", "france", "france.inf.1")
    _play(port, "TM-069", "spain")
    EV.answer(port, "spain", {"space": "ragusa"})
    ind = sum(int(m.get("v") or 1) for m in port._gv["tm_markers"] if m.get("space") == "ragusa" and m.get("ctype", "").startswith("independent."))
    assert ind == 5 and E.board(port._gv, 1).controller("ragusa") == "ragusa"


def test_city_states_rebel_after_the_nasrid_surrender_a_morisco_regular():
    port = _rebel_port("setenil", "castile", "castile.inf.1", nasrids_surrender=True)
    _play(port, "TM-069", "france")
    EV.answer(port, "france", {"space": "setenil"})
    assert [m["space"] for m in port._gv["tm_markers"] if m.get("ctype") == "morisco.reg.1"] == ["setenil"]
    assert E.board(port._gv, 1).controller("setenil") == "nasrid"


def test_death_of_ferrante_portugal_may_refuse_the_war_over_naples():
    from app.castle.games.tm import diplomacy as DIP
    gv = _gv()
    de._tm_set_control(gv["tm_markers"], de._tm_board_def(), "naples", "portugal")
    gv["tm_markers"] = [m for m in gv["tm_markers"] if not (m.get("kind") in ("unit", "leader") and m.get("space") == "naples")]
    gv["tm_markers"].append({"kind": "unit", "space": "naples", "ctype": "portugal.inf.1", "v": 1, "face": "R"})
    port = FakeHands(gv)
    p = _play(port, "TM-034", "spain")
    assert p["asks"] == "portugal"
    EV.answer(port, "portugal", {"war": "no"})
    g = port._gv
    assert not any(m.get("space") == "naples" and m.get("ctype", "").startswith("portugal.") for m in g["tm_markers"])
    assert sum(int(m.get("v") or 1) for m in g["tm_markers"] if m.get("space") == "naples" and m.get("ctype", "").startswith("independent.")) == 2
    assert DIP.relation(g, "portugal", "france") != "war" or DIP.relation(_gv(), "portugal", "france") == "war"
