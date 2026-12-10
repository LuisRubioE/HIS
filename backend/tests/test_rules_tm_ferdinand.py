"""TM: Ferdinand's counter (20.5, 5.1). One counter, two sides: the two-colour one
(Aragon and Castile) from the start, the red one (the Crown of Aragon alone) once
Isabella Dies, Crown of Castile Split is played. The owner's ruling, 24 November 2026."""
from app.castle import deck_engine as de
from app.castle.games.tm import movecheck as C
from tests.test_rules_tm_engagement import D, _board


def test_the_game_starts_with_the_two_colour_side_in_zaragoza():
    here = [m.get("id") for m in D["initial"] if m.get("kind") == "leader" and m.get("space") == "zaragoza"]
    assert "ferdinand" in here and "ferdinand_aragon" not in here


def test_the_red_side_commands_aragonese_units_only():
    gv = _board()
    gv["tm_markers"] += [{"kind": "unit", "space": "zaragoza", "ctype": "castile.inf.1", "v": 1, "face": "R"},
                         {"kind": "unit", "space": "zaragoza", "ctype": "aragon.inf.1", "v": 1, "face": "R"}]
    for side, ok in (("ferdinand", True), ("ferdinand_aragon", False)):
        g = dict(gv, tm_markers=gv["tm_markers"] + [{"kind": "leader", "space": "zaragoza", "id": side}])
        units = [m for m in g["tm_markers"] if m.get("kind") == "unit" and m.get("space") == "zaragoza"]
        leaders = [m for m in g["tm_markers"] if m.get("kind") == "leader" and m.get("space") == "zaragoza"]
        assert (C.formation_problem(units, leaders) is None) is ok


def test_isabella_dies_flips_the_counter_wherever_it_is(new_game, db):
    from app.castle import models as cm
    g = new_game("tm")
    game = db.query(cm.CastleGame).get(g["id"])
    gv = dict(game.game_variables or {})
    gv["tm_markers"] = [m for m in (gv.get("tm_markers") or D["initial"]) if m.get("id") != "ferdinand"] + \
        [{"kind": "leader", "space": "toledo", "id": "ferdinand"}]
    gv["tm_board"] = True
    game.game_variables = gv
    db.commit()
    de._apply_ruler_succession(db, game, 5, None, "system", faction="spain", new_ruler="ferdinand_ii",
                               reason="mandatory_card", source_card="TM-038")
    db.commit()
    ms = game.game_variables["tm_markers"]
    assert {"kind": "leader", "space": "toledo", "id": "ferdinand_aragon"} in ms
    assert not any(m.get("id") == "ferdinand" for m in ms)
    assert db.query(cm.CastleActionLog).filter_by(game_id=game.id, action_type="tm_ferdinand_flipped").count() == 1
    # again (another path of the same card): nothing more to flip
    assert de.tm_ferdinand_sync(db, game) is None
    # Cardinal Cisneros Regent: back to the two-colour side (the owner's ruling)
    de._apply_ruler_succession(db, game, 6, None, "system", faction="spain", new_ruler="cardinal_cisneros",
                               reason="mandatory_card", source_card="TM-037")
    db.commit()
    assert {"kind": "leader", "space": "toledo", "id": "ferdinand"} in game.game_variables["tm_markers"]


def test_a_game_set_up_with_the_red_side_is_corrected_at_its_next_write(new_game, admin_api, db):
    """The games started before the fix put the red side in Zaragoza: any write puts it right."""
    import copy
    from app.castle import models as cm
    g = new_game("tm")
    ms = [dict(m, id="ferdinand_aragon") if m.get("id") == "ferdinand" else m for m in copy.deepcopy(D["initial"])]
    admin_api("PATCH", f"/games/{g['id']}/variables", json={"game_variables": {"tm_markers": ms, "tm_board": True}})
    gv = admin_api("GET", f"/games/{g['id']}").json()["game_variables"]
    here = [m.get("id") for m in gv["tm_markers"] if m.get("kind") == "leader" and m.get("space") == "zaragoza"]
    assert "ferdinand" in here and "ferdinand_aragon" not in here
    assert db.query(cm.CastleActionLog).filter_by(game_id=g["id"], action_type="tm_ferdinand_flipped").count() == 1


def test_a_captive_ferdinand_keeps_his_id_until_he_is_back_on_the_map(new_game, db):
    """The Diplomacy captive list holds the id: a counter in a dungeon is not renamed."""
    from app.castle import models as cm
    g = new_game("tm")
    game = db.query(cm.CastleGame).get(g["id"])
    gv = dict(game.game_variables or {})
    gv["tm_markers"] = [m for m in (gv.get("tm_markers") or D["initial"]) if m.get("id") not in de.TM_FERDINAND_SIDES] + \
        [{"kind": "leader", "space": "dungeon.france", "id": "ferdinand_aragon"}]
    gv["tm_board"] = True
    game.game_variables = gv
    db.commit()
    assert de.tm_ferdinand_sync(db, game) is None
    gv = dict(game.game_variables)
    gv["tm_markers"] = [dict(m, space="zaragoza") if m.get("id") == "ferdinand_aragon" else m for m in gv["tm_markers"]]
    game.game_variables = gv
    db.commit()
    assert de.tm_ferdinand_sync(db, game) == "ferdinand"                 # back on the map: put right
