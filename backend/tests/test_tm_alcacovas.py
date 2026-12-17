"""The Peace of Alcaçovas (20.4): every immediate effect on the server (games/tm/alcacovas.py)."""
import copy
from types import SimpleNamespace

from app.castle import deck_engine as de
from app.castle import models as cm
from app.castle.games.tm import alcacovas as ALC
from app.castle.games.tm import deals as DL
from app.castle.games.tm import diplomacy as DIP
from app.castle.games.tm import events as EV
from app.castle.games.tm import spring as SP
from app.castle.games.tm import weddings as WED

D = de._tm_board_def()


def _gv(**extra):
    return dict({"tm_board": True, "tm_markers": copy.deepcopy(D["initial"])}, **extra)


def _ctrl(gv, sid, turn=3):
    return de._TmBoard(SimpleNamespace(game_variables=gv), turn).controller(sid)


def _units(gv, sid, power):
    return [m for m in gv["tm_markers"] if m.get("kind") == "unit" and m.get("space") == sid
            and str(m.get("ctype", "")).startswith(power + ".")]


def _store(gv, player):
    return [x.get("type") for x in ((gv.get("tm_vp") or {}).get("store") or {}).get(player) or []]


def test_the_war_ends_and_the_war_at_sea_begins():
    gv, rep = ALC.sign(_gv(), 3)
    assert DIP.relation(gv, "portugal", "spain") != "war"
    assert any(m.get("type") == "war_at_sea" for m in gv["tm_markers"]) and rep["war_at_sea"]
    assert gv["peace_alcacovas"] and gv["alcacovas_turn"] == 3


def test_portugal_and_the_beltranejos_part_ways():
    gv = _gv()
    assert _units(gv, "trujillo", "portugal")                 # the set-up's Portuguese cavalry in Trujillo
    gv, rep = ALC.sign(gv, 3)
    assert not _units(gv, "trujillo", "portugal")
    assert any("Trujillo" not in x and "to " in x for x in rep["displaced"])
    assert not SP._friendly(SimpleNamespace(game_variables=gv), "portugal", "beltranejos")
    assert SP._friendly(SimpleNamespace(game_variables=_gv()), "portugal", "beltranejos")


def test_portugal_leaves_the_canaries():
    gv = _gv()
    de._tm_set_control(gv["tm_markers"], D, "lanzarote", "portugal")
    gv["tm_markers"].append({"kind": "unit", "space": "lanzarote", "ctype": "portugal.inf.1", "v": 1, "face": "R"})
    gv, rep = ALC.sign(gv, 3)
    assert _ctrl(gv, "lanzarote") in ("castile", "spain") and rep["canaries"] == ["Lanzarote"]
    assert not _units(gv, "lanzarote", "portugal")


def test_the_home_spaces_go_back_with_the_bonus_vp():
    gv = _gv()
    for s in ("faro", "sagres"):                               # Spain holds two Portuguese spaces
        de._tm_set_control(gv["tm_markers"], D, s, "castile")
    gv["tm_markers"].append({"kind": "unit", "space": "faro", "ctype": "castile.inf.1", "v": 1, "face": "R"})
    gv, rep = ALC.sign(gv, 3)
    assert _ctrl(gv, "faro") == "portugal" and _ctrl(gv, "sagres") == "portugal"
    assert not _units(gv, "faro", "castile")
    counted = sum(D["spaces"][s]["type"] in ALC.COUNTED for s in ("faro", "sagres"))
    assert rep["bonus"] == {"to": "spain", "vp": counted}
    assert _store(gv, "spain").count("vp_alcacovas_1") == counted


def test_portugal_three_vp_once_and_the_wedding():
    gv, rep = ALC.sign(_gv(), 3)
    assert _store(gv, "portugal").count("vp_alcacovas_3") == 1 and rep["vp"] == 3
    w = WED.wed_state(gv)
    if rep["wedding"] is True:
        assert w["married"].get("isabella") == "afonso"
    else:                                                     # Isabella of Asturias not in the game yet on this turn
        assert isinstance(rep["wedding"], str)


def test_no_war_between_them_this_turn_and_the_next():
    gv, _ = ALC.sign(_gv(), 3)
    for t, barred in ((3, True), (4, True), (5, False)):
        port = SimpleNamespace(gv=gv, turn=t, tordesillas_played=lambda: False)
        o = next(o for o in DIP.dow_options(port, "portugal") if o["by"] == "portugal" and o["target"] == "spain")
        assert (o["cost"] is None) == barred, (t, o)
        assert ("Alcaçovas" in (o["why_not"] or "")) == barred


def test_no_alliance_while_the_war_at_sea_lasts_and_it_expires():
    gv, _ = ALC.sign(_gv(), 3)
    import pytest
    with pytest.raises(DL.Refused, match="war at sea"):
        DL._check_one(copy.deepcopy(gv), 3, "portugal", "spain", {"kind": "alliance", "a": "portugal", "b": "spain"},
                      DL._book(gv, 3))
    assert ALC.expire(gv, 4) is None
    later = ALC.expire(gv, 5)
    assert later is not None and not any(m.get("type") == "war_at_sea" for m in later["tm_markers"])


def test_signed_by_the_card_spain_gives_a_card_as_reparations(new_game, admin_api, db):
    gid = new_game("tm")["id"]
    game = db.get(cm.CastleGame, gid)
    gv = _gv()
    de._tm_set_control(gv["tm_markers"], D, "toledo", "castile")
    game.game_variables = dict(game.game_variables or {}, **gv)
    db.commit()
    de._tm_maybe_flip_toggle_for_card(db, game, "TM-106", 1, None, "t", "Peace of Alcaçovas")
    db.commit()
    db.expire_all()
    game = db.get(cm.CastleGame, gid)
    assert game.game_variables.get("peace_alcacovas") and game.game_variables.get("alcacovas_turn") is not None
    assert db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="tm_alcacovas_signed").count() == 1
    p = EV.pending(game.game_variables)
    spain = next(x for x in game.players if x.faction == "spain")
    portugal = next(x for x in game.players if x.faction == "portugal")
    hand = [c for c in db.query(cm.CastleGameCardInstance).filter_by(game_id=gid, state="in_hand", held_by_player_id=spain.id)
            if not de._is_home(c.card)]
    if not hand:
        assert p is None                                     # Portugal drew instead
        return
    assert p and p["nid"] == EV.ALC_LATER and EV.asks(p) == "spain"
    cid = hand[0].id
    r = admin_api("POST", f"/games/{gid}/tm/event", json={"action": "answer", "answers": {"card": [cid]}}, ok=False)
    assert r.status_code == 200, r.text
    db.expire_all()
    assert db.get(cm.CastleGameCardInstance, cid).held_by_player_id == portugal.id
    # signed once: a second activation does nothing more
    de.tm_peace_signed_cleanup(db, db.get(cm.CastleGame, gid))
    assert db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="tm_alcacovas_signed").count() == 1


def test_signed_by_agreement_is_the_peace_term_of_a_deal_from_turn_3():
    """20.4: "the only way Spain and Portugal can end the war they are in at the start of
    the game". Before Turn 3 their peace is refused; from Turn 3 it is the Peace of
    Alcaçovas, and no alliance in the same deal (the war at sea)."""
    import pytest
    peace = [{"kind": "peace", "a": "portugal", "b": "spain"}]
    with pytest.raises(DL.Refused, match="Alcaçovas"):
        DL.check(_gv(), 2, "portugal", "spain", peace)
    assert DL.check(_gv(), 3, "portugal", "spain", peace)
    with pytest.raises(DL.Refused, match="war at sea"):
        DL.check(_gv(), 3, "portugal", "spain", peace + [{"kind": "alliance", "a": "portugal", "b": "spain"}])

    class Port:
        def __init__(self):
            self._gv, self.signed = _gv(), []

        def gv(self):
            return copy.deepcopy(self._gv)

        def save_gv(self, gv):
            self._gv = gv

        def turn(self):
            return 3

        def sign_alcacovas(self, frm):
            self.signed.append(frm)

        def random_give(self, *a):
            return 0
    port = Port()
    rep = DL.apply(port, "spain", "portugal", peace)
    assert port.signed == ["spain"] and "Alcaçovas" in rep["terms"][0]
    # after Alcaçovas (or once it is broken) a new war between them ends as any other (20.4)
    gv, _ = ALC.sign(_gv(), 3)
    gv["peace_alcacovas"] = False
    DIP._set_relation(gv, "portugal", "spain", "war")
    port._gv, port.signed = gv, []
    rep = DL.apply(port, "spain", "portugal", peace)
    assert port.signed == [] and rep["terms"][0] == "peace between Portugal and Spain"


def test_the_deal_signs_it_on_the_server(new_game, db):
    from app.castle.games.tm.deals_db import DealPort
    gid = new_game("tm")["id"]
    game = db.get(cm.CastleGame, gid)
    game.game_variables = dict(game.game_variables or {}, **_gv())
    game.current_turn = 3
    db.commit()
    DL.apply(DealPort(db, game, None, "t"), "portugal", "spain", [{"kind": "peace", "a": "portugal", "b": "spain"}])
    db.commit()
    db.expire_all()
    gv = db.get(cm.CastleGame, gid).game_variables
    assert gv.get("peace_alcacovas") and gv.get("alcacovas_turn") == 3
    assert any(m.get("type") == "war_at_sea" for m in gv["tm_markers"])
    assert "vp_alcacovas_3" in _store(gv, "portugal")
    assert db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="tm_alcacovas_signed").count() == 1
    card = (db.query(cm.CastleGameCardInstance).join(cm.CastleCard, cm.CastleCard.id == cm.CastleGameCardInstance.card_id)
            .filter(cm.CastleGameCardInstance.game_id == gid, cm.CastleCard.card_natural_id == "TM-106").first())
    assert card is None or card.state == "removed"


def test_tordesillas_holds_until_a_war_breaks_it_for_good():
    """20.4: the treaty lasts "as long as Portugal and Spain do not go to war"; once broken,
    no settlement limits, piracy 2 CP and a declaration of war 4 CP, even after a new peace."""
    from app.castle.games.tm import founding as FD
    from app.castle.games.tm import ocean_piracy as OP
    gv, _ = ALC.sign(_gv(), 3)
    gv["treaty_tordesillas"] = True
    assert ALC.tordesillas_in_force(gv) and FD._tordesillas(gv) and OP.piracy_cp(gv, "spain", "portugal") == 3

    def cost(g, t=6):
        port = SimpleNamespace(gv=g, turn=t, tordesillas_played=lambda: ALC.tordesillas_in_force(g))
        return DIP._cost(port, "portugal", "spain")
    assert cost(gv) == 6
    gv["peace_alcacovas"] = False                        # a war broke it (deck_engine.tm_watch_treaties)
    assert not ALC.tordesillas_in_force(gv) and not FD._tordesillas(gv) and OP.piracy_cp(gv, "spain", "portugal") is None
    assert cost(gv) == 4
    gv2, _ = ALC.sign(_gv(), 3)                          # Alcaçovas signed then broken, no Tordesillas: still 4
    gv2["peace_alcacovas"] = False
    assert cost(gv2) == 4


def test_the_toggle_is_the_moderators_alone(new_game, admin_api, player_api, db):
    from tests.seeding import FACTIONS
    gid = new_game("tm")["id"]
    game = db.get(cm.CastleGame, gid)
    game.game_variables = dict(game.game_variables or {}, **_gv())
    game.current_turn = 3
    db.commit()
    who = lambda f: player_api(f"p{FACTIONS['tm'].index(f) + 1}")
    url = f"/games/{gid}/tm/toggle/peace_alcacovas"
    for f in ("france", "spain", "portugal"):
        r = who(f)("POST", url, params={"faction": f}, json={"value": True}, ok=False)
        assert r.status_code == 403, (f, r.text)
    assert "deal" in r.text
    r = who("spain")("POST", f"/games/{gid}/tm/toggle/treaty_barcelona", params={"faction": "spain"}, json={"value": True}, ok=False)
    assert r.status_code == 403
