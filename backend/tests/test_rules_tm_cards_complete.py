"""TM cards completed before closing free editing: the conditions and the
choices the server used to leave to the players."""
from types import SimpleNamespace

from app.castle import deck_engine as de
from app.castle.games.tm import events as EV
from tests.test_rules_tm_events import FakeHands, _gv, _play


def _board_with(gv, control):
    for sid, pw in control.items():
        de._tm_set_control(gv["tm_markers"], de._tm_board_def(), sid, pw)
    return de._TmBoard(SimpleNamespace(game_variables=gv), 1)


def test_alcacovas_needs_a_beltranejos_key_or_two_strategic_spaces():
    gv = _gv()
    assert "1 key or 2 strategic" in de.tm_alcacovas_unmet(_board_with(gv, {}))
    assert de.tm_alcacovas_unmet(_board_with(_gv(), {"toledo": "castile"})) is None             # a key
    assert de.tm_alcacovas_unmet(_board_with(_gv(), {"jerez": "castile"})) is not None          # one strategic
    assert de.tm_alcacovas_unmet(_board_with(_gv(), {"jerez": "castile", "trujillo": "castile"})) is None
    assert de.tm_alcacovas_unmet(_board_with(_gv(), {"burgos": "castile"})) is not None         # fortified: no


def test_isabella_dies_draws_a_card_for_its_player():
    port = FakeHands(_gv())
    _play(port, "TM-038", "spain")
    assert port.drawn == [("spain", "main")]
    port = FakeHands(_gv())
    EV.forced(port, "TM-038", "Isabella Dies")
    assert port.drawn == []


def test_the_registry_marks_match_the_work():
    assert EV.REGISTRY["TM-106"]["level"] == "auto" and EV.REGISTRY["TM-084"]["level"] == "auto"
    assert all(EV.REGISTRY[n]["level"] == "auto" for n in ("TM-025", "TM-030", "TM-072", "TM-093", "TM-098"))


def test_alcacovas_is_not_signed_without_the_condition(new_game, db):
    import copy
    from app.castle import models as cm
    from tests.test_rules_tm_engagement import D
    gid = new_game("tm")["id"]
    game = db.get(cm.CastleGame, gid)
    game.game_variables = dict(game.game_variables or {}, tm_board=True, tm_markers=copy.deepcopy(D["initial"]))
    db.commit()
    de._tm_maybe_flip_toggle_for_card(db, game, "TM-106", 1, None, "t", "Peace of Alcaçovas")
    assert not game.game_variables.get("peace_alcacovas")
    log = db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="tm_event").order_by(cm.CastleActionLog.id).all()
    assert any("not playable" in (r.action_data or {}).get("note", "") for r in log)
    gv = dict(game.game_variables)
    gv["tm_markers"] = list(gv["tm_markers"])
    de._tm_set_control(gv["tm_markers"], de._tm_board_def(), "toledo", "castile")
    game.game_variables = gv
    db.commit()
    de._tm_maybe_flip_toggle_for_card(db, game, "TM-106", 1, None, "t", "Peace of Alcaçovas")
    assert game.game_variables.get("peace_alcacovas")


def _wako_cols(gv):
    gv["colonies"] = {"calicut": {"owner": "portugal", "ocean": "ocean_4", "resource_id": 7},
                      "malindi": {"owner": "portugal", "ocean": "ocean_4", "resource_id": None},
                      "x6": {"owner": "spain", "ocean": "ocean_6", "resource_id": 3}}
    return gv


def test_wako_pirates_roll_six_dice_and_take_their_awards():
    from tests.test_rules_tm_events import FakeCols
    # defence: 2 dice (no fortress, no escort): one hit → 5 pirate dice, two successes
    port = FakeCols(_wako_cols(_gv()), dice=[6, 1, 5, 6, 2, 2, 1])
    p = _play(port, "TM-119", "muslim")
    assert port._gv["tm_vp"]["store"]["muslim"] and p["asks"] == "muslim"
    assert {o["value"] for o in p["form"]["fields"][0]["options"]} == {"ocean_4|portugal", "ocean_6|spain"}
    p = EV.answer(port, "muslim", {"target": "ocean_4|portugal"})
    assert "1 hit" in port.logged("tm_event")[-1]["note"] and "2 successes" in port.logged("tm_event")[-1]["note"]
    # the owner's ruling of 28 Dec 2026: the target's resource there or one of the reserve, the Muslim's choice
    assert {o["value"] for o in p["form"]["fields"][0]["options"]} == {"take:calicut", "draw:", "elim:malindi"}
    p = EV.answer(port, "muslim", {"award": "draw:"})
    assert ("muslim", "naval") in port.drawn and port._gv["colonies"]["calicut"]["resource_id"]
    assert not any(j[0] == "colony_take" for j in port.journal)
    assert EV.answer(port, "muslim", {"award": "elim:malindi"}) is None
    assert port._gv["colonies"]["malindi"]["owner"] == "none"
    assert not any(m.get("type") == "piracy" for m in port._gv["tm_markers"])


def test_wako_pirates_with_no_target_give_the_vp_only():
    port = FakeHands(_gv())
    assert _play(port, "TM-119", "muslim") is None
    assert port._gv["tm_vp"]["store"]["muslim"] and "no piracy" in port.logged("tm_event")[-1]["note"]


def test_slave_trade_puts_the_first_resource_where_the_player_says():
    from tests.test_rules_tm_events import FakeCols

    class Port(FakeCols):
        refilled, on_nao = [], []

        def colony_refill(self, name):
            self.refilled.append(name)
            return True

        def resource_to_nao(self, faction, nid):
            self.on_nao.append((faction, nid))
            return True

    gv = _gv()
    gv["colonies"] = {"madeira": {"owner": "portugal", "ocean": "ocean_1", "resource_id": None},
                      "cape_verde": {"owner": "portugal", "ocean": "ocean_1", "resource_id": 4},
                      "x": {"owner": "spain", "ocean": "ocean_2", "resource_id": None}}
    gv["tm_markers"].append({"kind": "nao", "id": "nao_p01", "space": "ocean_2"})
    port = Port(gv)
    _play(port, "TM-108", "portugal")
    p = EV.answer(port, "portugal", {"option": "res"})
    assert {o["value"] for o in p["form"]["fields"][0]["options"]} == {"nao:nao_p01", "col:madeira"}
    EV.answer(port, "portugal", {"spot": "col:madeira"})
    assert port.refilled == ["madeira"] and port.drawn == [("portugal", "naval")] * 2
    port = Port(gv)
    _play(port, "TM-108", "portugal")
    EV.answer(port, "portugal", {"option": "res"})
    EV.answer(port, "portugal", {"spot": "nao:nao_p01"})
    assert port.on_nao == [("portugal", "nao_p01")]


def test_a_resource_onto_a_nao_through_the_database(new_game, db):
    from app.castle import models as cm
    from app.castle.games.tm import ocean_piracy as OP
    from app.castle.games.tm.events_db import EventPort
    gid = new_game("tm")["id"]
    for i in range(3):
        card = cm.CastleCard(game_type_code="tm", card_natural_id=f"TM-NRN{i}", name=f"res {i}", deck_type="naval")
        db.add(card)
        db.flush()
        db.add(cm.CastleGameCardInstance(game_id=gid, card_id=card.id, deck_type="naval", state="in_deck", draw_order=i))
    game = db.get(cm.CastleGame, gid)
    game.game_variables = dict(game.game_variables or {}, tm_markers=[{"kind": "nao", "id": "nao_p01", "space": "ocean_2", "damaged": True}])
    db.commit()
    port = EventPort(db, game, 1, "t")
    assert port.resource_to_nao("portugal", "nao_p01")
    assert not port.resource_to_nao("portugal", "nao_p01")                     # damaged: room for one
    c = game.game_variables[OP.LOOT_KEY]["nao_p01"]
    assert len(port.loot_ids("portugal", c)) == 1


def _mil(gv, sid, power, n):
    for _ in range(n):
        gv["tm_markers"].append(EV.unit_marker(power, "mil", sid))


def _militia(gv, sid, power):
    from app.castle.games.tm import engagement as E
    f = E.land_at(gv, sid).get(power)
    return sum(int(m.get("v") or 0) for m in f["units"] if m.get("face") == "M") if f else 0


def test_nobles_return_home_outside_a_battle():
    gv = _gv()
    _mil(gv, "toledo", "castile", 3)
    _mil(gv, "burgos", "castile", 3)
    before_t, before_b = _militia(gv, "toledo", "castile"), _militia(gv, "burgos", "castile")
    port = FakeHands(gv)
    p = _play(port, "TM-053", "france")
    assert "toledo|castile" in {o["value"] for o in p["form"]["fields"][0]["options"]}
    try:
        EV.answer(port, "france", {"first": "toledo|castile", "second": "toledo|castile"})
        assert False
    except EV.Refused:
        pass
    EV.answer(port, "france", {"first": "toledo|castile", "second": "burgos|castile"})
    import math
    assert _militia(port._gv, "toledo", "castile") == before_t - math.ceil(before_t / 2)
    assert _militia(port._gv, "burgos", "castile") == before_b - 2


def test_mercenary_militias_outside_a_battle():
    gv = _gv()
    port = FakeHands(gv)
    p = _play(port, "TM-061", "spain")
    opts = {o["value"] for o in p["form"]["fields"][0]["options"]}
    assert "cordoba|castile" in opts and not any(v.endswith("|france") for v in opts)
    before = _militia(port._gv, "cordoba", "castile")
    EV.answer(port, "spain", {"where": "cordoba|castile"})
    assert _militia(port._gv, "cordoba", "castile") == before + 4


def test_castile_recruits_militia_in_alhama_after_the_event():
    from app.castle.games.tm import actions as A
    gv = _gv()
    de._tm_set_control(gv["tm_markers"], de._tm_board_def(), "alhama", "castile")
    vals = lambda a: {o["value"] for o in A.choices(gv, 1, "spain", a)}
    assert "alhama" not in vals("militia")                                    # not without the event
    gv["alhama_event"] = True
    assert "alhama" in vals("militia") and "alhama" not in vals("regular")    # militia only
    gv2, _rep = A.execute(gv, 1, "spain", "militia", "alhama")
    assert any(m.get("space") == "alhama" and m.get("ctype") == "castile.inf.1" and m.get("face") == "M" for m in gv2["tm_markers"])
    assert "alhama" not in {o["value"] for o in A.choices(gv, 1, "france", "militia")}


def test_tordesillas(new_game, db):
    from app.castle import models as cm
    from app.castle.games.tm import ocean_piracy as OP
    gid = new_game("tm")["id"]
    game = db.get(cm.CastleGame, gid)
    game.game_variables = dict(game.game_variables or {}, tm_markers=[{"kind": "piece", "type": "war_at_sea", "space": "dip.x"}])
    db.commit()
    assert not de.tm_tordesillas(db, game, 4, 4, None, "t")                          # no Peace of Alcaçovas
    assert not game.game_variables.get("treaty_tordesillas")
    game.game_variables = dict(game.game_variables, peace_alcacovas=True)
    db.commit()
    assert de.tm_tordesillas(db, game, 4, 4, None, "t")
    gv = game.game_variables
    assert gv["treaty_tordesillas"] and gv["beltranejos_surrender"]
    assert not any(m.get("type") == "war_at_sea" for m in gv["tm_markers"])
    assert [x["vp"] for x in gv["tm_vp"]["store"]["portugal"] if x["type"] == "vp_tordesillas"] == [2]
    assert OP.piracy_cp(gv, "spain", "portugal") == 3 and OP.piracy_cp(gv, "spain", "france") is None
    de.tm_tordesillas(db, game, 4, 4, None, "t")                                    # the VP only once
    assert len([x for x in game.game_variables["tm_vp"]["store"]["portugal"] if x["type"] == "vp_tordesillas"]) == 1


def test_nobles_and_mercenaries_in_a_battle_are_checked_against_their_texts():
    """In a battle's window (battle.check_resp, the owner, 22 Dec 2026): before, the units were
    applied as the player stated them."""
    import math
    from app.castle.games.tm import battle as B, engagement as E
    gv = _gv()
    _mil(gv, "toledo", "castile", 3)
    _mil(gv, "burgos", "castile", 3)
    port = FakeHands(gv)
    st = {"step": "b_resp", "to": "toledo",
          "battle": {"att": {"player": "france", "powers": ["france"]}, "def": {"players": ["spain"], "powers": ["castile"]}}}
    t = _militia(gv, "toledo", "castile")

    def refused(player, nid, data):
        try:
            B.check_resp(port, st, player, nid, data)
        except E.Refused:
            return True
        return False

    # Nobles Return Home: half rounded up of one stack, up to two of another, militia only, nothing added
    ok = B.check_resp(port, st, "portugal", "TM-053", {"remove": [{"space": "toledo", "cls": "castile|inf|M", "n": math.ceil(t / 2)}]})
    assert ok["add"] == []
    assert refused("portugal", "TM-053", {"remove": [{"space": "toledo", "cls": "castile|inf|M", "n": t}]})
    assert refused("portugal", "TM-053", {"remove": [{"space": "toledo", "cls": "castile|inf|M", "n": math.ceil(t / 2)}],
                                          "add": [{"space": "toledo", "power": "portugal", "n": 2}]})
    # Mercenary Militias, second option: only a side of the field battle, the opponent's militia there, five at most
    sw = {"option": "switch", "remove": [{"space": "toledo", "cls": "castile|inf|M", "n": 2}],
          "add": [{"space": "toledo", "power": "france", "n": 2}]}
    assert B.check_resp(port, st, "france", "TM-061", sw)["option"] == "switch"
    assert refused("portugal", "TM-061", sw)                                   # not in this battle
    assert refused("france", "TM-061", dict(sw, add=[{"space": "toledo", "power": "france", "n": 3}]))   # not as many
    assert refused("france", "TM-061", dict(sw, remove=[{"space": "burgos", "cls": "castile|inf|M", "n": 2}]))
    assert refused("france", "TM-061", dict(sw, remove=[{"space": "toledo", "cls": "castile|inf|M", "n": 6}],
                                            add=[{"space": "toledo", "power": "france", "n": 6}]))
    assault = dict(st, step="a_resp")
    try:
        B.check_resp(port, assault, "france", "TM-061", sw)
        assert False, "switching is for a field battle only"
    except E.Refused:
        pass
    # first option: 4 militia of his power in a space he controls or with his units out of a siege
    ok = B.check_resp(port, st, "spain", "TM-061", {"option": "add", "add": [{"space": "cordoba", "power": "castile", "n": 9}]})
    assert ok["add"][0]["n"] == 4
    assert refused("spain", "TM-061", {"option": "add", "add": [{"space": "cordoba", "power": "france", "n": 4}]})
