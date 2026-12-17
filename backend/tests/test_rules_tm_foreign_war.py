"""TM Fight Foreign War (castle/games/tm/foreign_war.py; 20.9 of the printed
rulebook): a field battle on the war card with no defender's extra dice and no
retreat; the war is over when no independent unit is left (units home, the War
Winner VP)."""
import pytest

from app.castle.games.tm import battle as B
from app.castle.games.tm import engagement as E
from app.castle.games.tm import foreign_war as F
from tests.test_rules_tm_engagement import Fake, _board, _walk

IND = "independent.reg.2-1"


def _units(port, sid, power):
    f = E.land_at(port._gv, sid).get(power)
    return E.n_units(f["units"]) if f else 0


def _gv(**where):
    return _board(**where)


def _fight(gv, box, player, dice, home=None):
    port = Fake(gv, dice=dice)
    st = F.start(port, box, player, home=home)
    st = _walk(port, st, {}, stop=("battle",))
    return port, st


def _vp(port, player):
    return [x for x in ((port._gv.get("tm_vp") or {}).get("store") or {}).get(player) or [] if isinstance(x, dict)]


def test_won_no_extra_defender_dice_the_units_go_to_paris_and_france_takes_the_vp():
    gv = _gv(france=[("war_burgundy", 3, "france.inf.1")], independent=[("war_burgundy", 2, IND)])
    port, st = _fight(gv, "war_burgundy", "france", dice=[6, 6, 1, 1, 1])   # France 3 dice; independents 2, not 3
    r = port.logged("tm_battle_roll")[0]
    assert len(r["attacker"]["dice"]) == 3 and len(r["defender"]["dice"]) == 2
    assert st["step"] == "done"
    assert _units(port, "war_burgundy", "independent") == 0 and _units(port, "war_burgundy", "france") == 0
    assert _units(port, "paris", "france") == 3
    end = port.logged("tm_foreign_war_end")[0]
    assert end["won"] and end["vp"] == 1 and end["home"]
    assert [x["type"] for x in _vp(port, "france")].count("vp_burgundy_war") == 1


def test_not_won_nobody_retreats_and_the_war_goes_on():
    gv = _gv(france=[("war_burgundy", 3, "france.inf.1")], independent=[("war_burgundy", 3, IND)])
    port, st = _fight(gv, "war_burgundy", "france", dice=[1, 1, 1, 6, 1, 1])  # France misses; one hit on France
    assert st["step"] == "done" and not port.logged("tm_battle_retreat")
    assert _units(port, "war_burgundy", "france") == 2 and _units(port, "war_burgundy", "independent") == 3
    end = port.logged("tm_foreign_war_end")[0]
    assert not end["won"] and end["independents"] == 3 and not _vp(port, "france")
    # another action (1 CP) fights again
    port.dice = [6, 6, 1, 1, 1]                                            # France's 2 dice: 2 hits; none back
    st = _walk(port, F.start(port, "war_burgundy", "france"), {}, stop=("battle",))
    end = port.logged("tm_foreign_war_end")[1]
    assert not end["won"] and end["independents"] == 1 and _units(port, "war_burgundy", "france") == 2


def test_a_beaten_power_keeps_its_leader_on_the_card():
    gv = _gv(france=[("war_burgundy", 1, "france.inf.1")], independent=[("war_burgundy", 3, IND)])
    gv["tm_markers"].append({"kind": "leader", "space": "war_burgundy", "id": "louis_xi"})
    port, st = _fight(gv, "war_burgundy", "france", dice=[1, 1, 6, 6, 1])   # France 1 + Louis XI's 1; two hits
    assert _units(port, "war_burgundy", "france") == 0
    assert any(m.get("id") == "louis_xi" and m.get("space") == "war_burgundy" for m in port._gv["tm_markers"])
    assert not port.logged("tm_battle_capture") and not port.logged("tm_foreign_war_end")[0]["won"]


def test_tribal_insurgents_fight_as_militia_and_portugal_goes_home_to_the_key_it_names():
    gv = _gv(portugal=[("tribal_insurrection", 2, "portugal.inf.1")], tribal=[("tribal_insurrection", 2, "tribal.reg.2-1")])
    for m in gv["tm_markers"]:
        if m.get("ctype") == "tribal.reg.2-1":
            m["v"] = 1
    port, st = _fight(gv, "tribal_insurrection", "portugal", dice=[6, 6, 4, 4], home="oporto")
    r = port.logged("tm_battle_roll")[0]
    assert r["defender"]["hits"] == 0                                       # militia: a 4 never hits
    assert _units(port, "oporto", "portugal") == 2
    assert [x["type"] for x in _vp(port, "portugal")] == ["vp_tribal"]


def test_brittany_the_bretons_lose_first_then_a_castilian_militia():
    gv = _gv(france=[("war_brittany", 4, "france.inf.1")], independent=[("war_brittany", 2, IND)],
             castile=[("war_brittany", 2, "castile.inf.1")])
    for m in gv["tm_markers"]:
        if m.get("ctype") == "castile.inf.1" and m.get("space") == "war_brittany":
            m["face"] = "M"
    assert F.alternate_split(gv, "war_brittany", ["castile", "independent"], 3) == {"independent": 2, "castile": 1}
    port, st = _fight(gv, "war_brittany", "france", dice=[6, 6, 6, 1, 1, 1, 1, 1])
    assert _units(port, "war_brittany", "independent") == 0 and _units(port, "war_brittany", "castile") == 1
    end = port.logged("tm_foreign_war_end")[0]
    assert end["won"] and end["others"]                                    # the militia left: the moderator moves it
    assert _units(port, "paris", "france") == 4


def test_refusals():
    gv = _gv(france=[("war_burgundy", 2, "france.inf.1")], independent=[("war_burgundy", 2, IND)])
    with pytest.raises(E.Refused):
        F.start(Fake(gv), "war_burgundy", "portugal")                      # not Portugal's war
    with pytest.raises(E.Refused):
        F.start(Fake(gv), "ottoman_venetian_war", "spain")                 # by hand for now
    with pytest.raises(E.Refused):
        F.start(Fake(_gv(france=[("war_burgundy", 2, "france.inf.1")])), "war_burgundy", "france")   # already over
    with pytest.raises(E.Refused):
        F.start(Fake(gv), "war_burgundy", "france", home="lyon")           # France goes to Paris


def test_the_defender_bonus_switch():
    f = {"reg": 2, "mil": 0, "cav": 0, "art": 0, "br": 0, "leaders": [], "total": 2}
    assert B.side_dice(f, "def", True, False, [], [], "france")["n"] == 4
    assert B.side_dice(f, "def", True, False, [], [], "france", bonus=False)["n"] == 2


def test_a_war_won_sends_its_card_to_its_pile():
    """The moderator, 17 Dec 2026: the card stays on the table while the war lasts and
    leaves it by itself when the war is won; the journal says where it went."""
    class P(Fake):
        over = []

        def war_card_over(self, nid):
            self.over.append(nid)
            return "discarded"
    gv = _gv(france=[("war_burgundy", 3, "france.inf.1")], independent=[("war_burgundy", 2, IND)])
    port = P(gv, dice=[6, 6, 1, 1, 1])
    _walk(port, F.start(port, "war_burgundy", "france"), {}, stop=("battle",))
    assert port.over == ["TM-016"] and port.logged("tm_foreign_war_end")[0]["card"] == "discarded"
    # a war that goes on keeps its card on the table
    gv = _gv(france=[("war_burgundy", 3, "france.inf.1")], independent=[("war_burgundy", 3, IND)])
    port = P(gv, dice=[1, 1, 1, 6, 1, 1])
    port.over = []
    _walk(port, F.start(port, "war_burgundy", "france"), {}, stop=("battle",))
    assert port.over == [] and "card" not in port.logged("tm_foreign_war_end")[0]


def test_the_war_card_goes_to_discard_then_removed_and_only_the_moderator_moves_it(new_game, admin_api, player_api, db):
    """TM-016 (two-phase): discarded the first time its war is won, removed the second.
    A player may not resolve a card on the table; the moderator may, and may put a card
    discarded by mistake back on the table (its resolution undone)."""
    from app.castle import models as cm
    from app.castle.games.tm.engagement_db import DbPort
    from tests.conftest import FACTIONS
    gid = new_game("tm")["id"]
    game = db.get(cm.CastleGame, gid)
    card = db.query(cm.CastleCard).filter_by(game_type_code="tm", card_natural_id="TM-016").first()
    if card is None:
        card = cm.CastleCard(game_type_code="tm", card_natural_id="TM-016", name="War against Burgundy",
                             card_type="mandatory", deck_type="main", ops_value=2, after_event_action="sometimes")
        db.add(card)
        db.flush()
    inst = db.query(cm.CastleGameCardInstance).filter_by(game_id=gid, card_id=card.id).first()
    if inst is None:
        inst = cm.CastleGameCardInstance(game_id=gid, card_id=card.id, deck_type="main", state="in_play")
        db.add(inst)
    inst.state, inst.held_by_player_id = "in_play", None
    db.commit()
    france = player_api(f"p{FACTIONS['tm'].index('france') + 1}")
    r = france("POST", f"/games/{gid}/active-events/{inst.id}/resolve", json={"action": "discard"}, ok=False)
    assert r.status_code == 403
    port = DbPort(db, game, None, "CASTLE")
    assert port.war_card_over("TM-016") == "discarded"
    db.commit()
    # discarded by mistake: the moderator puts it back on the table, and the count is undone
    admin_api("POST", f"/games/{gid}/admin/move-card", json={"instance_id": inst.id, "target_state": "in_play"})
    db.expire_all()
    game = db.get(cm.CastleGame, gid)
    assert db.get(cm.CastleGameCardInstance, inst.id).state == "in_play"
    port = DbPort(db, game, None, "CASTLE")
    assert port.war_card_over("TM-016") == "discarded"           # still its first resolution
    db.commit()
    inst = db.get(cm.CastleGameCardInstance, inst.id)
    inst.state = "in_play"                                       # drawn and played again
    db.commit()
    assert DbPort(db, db.get(cm.CastleGame, gid), None, "CASTLE").war_card_over("TM-016") == "removed"
    assert port.war_card_over("TM-016") is None                  # no longer on the table
