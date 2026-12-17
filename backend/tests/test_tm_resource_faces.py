"""TM: the resources face up only to their owner (the moderator, 15 Dec 2026).
The map and the Power Boards draw a player's own resources (on his settlements
and in his Warehouse) face up and everybody else's face down; the moderator
sees them all face down. A player may not read a rival's by naming its faction."""
from tests.conftest import FACTIONS


def _p(player_api, faction):
    return player_api(f"p{FACTIONS['tm'].index(faction) + 1}")


_n = {"k": 0}


def _deck(db, gid):
    """Two naval resources in the deck: the test seed has none."""
    from app.castle import models as cm
    for i, name in enumerate(("+1 VP", "3 CP")):
        _n["k"] += 1
        card = cm.CastleCard(game_type_code="tm", card_natural_id=f"TM-NRF{_n['k']}", name=name, deck_type="naval",
                             ops_value=3 if "CP" in name else 0)
        db.add(card)
        db.flush()
        db.add(cm.CastleGameCardInstance(game_id=gid, card_id=card.id, deck_type="naval", state="in_deck", draw_order=i))
    db.commit()


def _settle(admin_api, gid, colony, owner):
    admin_api("POST", f"/games/{gid}/tm/colonies/{colony}/owner", json={"owner": owner}, params={"faction": "moderator"})
    cols = {c["name"]: c for c in admin_api("GET", f"/games/{gid}/tm/colonies", params={"faction": "moderator"}).json()}
    if not cols[colony]["has_resource"]:
        admin_api("POST", f"/games/{gid}/tm/colonies/{colony}/refill", params={"faction": "moderator"})
        cols = {c["name"]: c for c in admin_api("GET", f"/games/{gid}/tm/colonies", params={"faction": "moderator"}).json()}
    assert cols[colony]["has_resource"], cols[colony]
    return cols[colony]


def test_settlement_faces_only_to_their_owner(new_game, admin_api, player_api, db):
    gid = new_game("tm")["id"]
    _deck(db, gid)
    col = _settle(admin_api, gid, "cape_verde", "portugal")
    portugal, spain = _p(player_api, "portugal"), _p(player_api, "spain")
    mine = portugal("GET", f"/games/{gid}/tm/colonies/faces").json()
    assert mine["settlements"]["cape_verde"]["name"] == col["resource_card_name"]
    assert "cape_verde" not in spain("GET", f"/games/{gid}/tm/colonies/faces").json()["settlements"]
    assert admin_api("GET", f"/games/{gid}/tm/colonies/faces").json()["settlements"] == {}


def test_a_player_may_not_read_a_rivals_by_naming_it(new_game, admin_api, player_api, db):
    gid = new_game("tm")["id"]
    _deck(db, gid)
    _settle(admin_api, gid, "cape_verde", "portugal")
    spain = _p(player_api, "spain")
    cols = {c["name"]: c for c in spain("GET", f"/games/{gid}/tm/colonies", params={"faction": "portugal"}).json()}
    assert cols["cape_verde"]["has_resource"] and cols["cape_verde"]["resource_card_name"] is None
    own = {c["name"]: c for c in _p(player_api, "portugal")("GET", f"/games/{gid}/tm/colonies", params={"faction": "portugal"}).json()}
    assert own["cape_verde"]["resource_card_name"]


def test_the_warehouse_face_up_to_its_owner_only(new_game, admin_api, player_api, db):
    gid = new_game("tm")["id"]
    _deck(db, gid)
    col = _settle(admin_api, gid, "cape_verde", "portugal")
    admin_api("POST", f"/games/{gid}/tm/colonies/cape_verde/take-to-hand", params={"faction": "portugal"})
    mine = _p(player_api, "portugal")("GET", f"/games/{gid}/tm/colonies/faces").json()["warehouses"]["portugal"]
    assert col["resource_card_name"] in [r.get("name") for r in mine] and not any(r["hidden"] for r in mine)
    for viewer in (_p(player_api, "spain"), admin_api):
        theirs = viewer("GET", f"/games/{gid}/tm/colonies/faces").json()["warehouses"]["portugal"]
        assert len(theirs) == len(mine) and all(r["hidden"] and "name" not in r for r in theirs)


def test_a_naos_loot_travels_with_it_face_up_to_its_player_only(new_game, admin_api, player_api, db):
    """The pirate's loot is drawn on the Nao that took it, so it moves with it
    (the moderator, 17 Dec 2026): its player reads it, everybody else sees it face down."""
    from sqlalchemy.orm.attributes import flag_modified
    from app.castle import models as cm
    gid = new_game("tm")["id"]
    _deck(db, gid)
    game = db.get(cm.CastleGame, gid)
    pl = next(p for p in game.players if p.faction == "portugal")
    inst = (db.query(cm.CastleGameCardInstance)
            .filter(cm.CastleGameCardInstance.game_id == gid, cm.CastleGameCardInstance.deck_type == "naval",
                    cm.CastleGameCardInstance.state == "in_deck").first())
    inst.state, inst.held_by_player_id, inst.loot_container = "stored_loot", pl.id, 1
    gv = dict(game.game_variables or {})
    gv["tm_markers"] = list(gv.get("tm_markers") or []) + [{"kind": "nao", "id": "nao_p01", "space": "ocean_2"}]
    gv["tm_nao_loot"] = {"nao_p01": 1}
    game.game_variables = gv
    flag_modified(game, "game_variables")
    db.commit()
    mine = _p(player_api, "portugal")("GET", f"/games/{gid}/tm/colonies/faces").json()["naos"]
    assert [r["name"] for r in mine["nao_p01"]] == [inst.card.name]
    for viewer in (_p(player_api, "spain"), admin_api):
        theirs = viewer("GET", f"/games/{gid}/tm/colonies/faces").json()["naos"]["nao_p01"]
        assert len(theirs) == 1 and theirs[0]["hidden"] and "name" not in theirs[0]
