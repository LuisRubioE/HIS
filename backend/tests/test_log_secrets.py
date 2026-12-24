"""GET /log: the name of a card given or drawn face down goes only to who may know it."""
from app.castle import deck_engine as de
from app.castle import models as cm
from tests.conftest import FACTIONS


def _log(api, gid, t):
    return [e["action_data"] for e in api("GET", f"/games/{gid}/log").json() if e["action_type"] == t]


def test_a_card_given_is_named_only_to_who_gave_it_and_who_got_it(new_game, admin_api, player_api, db):
    gid = new_game("tm")["id"]
    g = db.get(cm.CastleGame, gid)
    by = {p.faction: p for p in g.players}
    inst = (db.query(cm.CastleGameCardInstance).join(cm.CastleCard)
            .filter(cm.CastleGameCardInstance.game_id == gid, cm.CastleGameCardInstance.state == "in_deck",
                    cm.CastleCard.is_home_card == False).first())        # noqa: E712
    inst.state, inst.held_by_player_id = "in_hand", by["spain"].id
    db.commit()
    de.give_card(db, g, by["spain"], by["france"], inst, 1, "test")
    de._log(db, gid, 1, 1, "test", "colony_refill", {"colony": "goa", "faction": "portugal", "card_name": "3 CP", "auto": True})
    db.commit()
    name = inst.card.name
    for faction, given, resource in (("spain", True, False), ("france", True, False), ("portugal", False, True),
                                     ("muslim", False, False)):
        api = player_api(f"p{FACTIONS['tm'].index(faction) + 1}")
        [d] = _log(api, gid, "give_card")
        assert (d.get("card_name") == name) == given and ("card_name" in d) == given, faction
        assert d["from_faction"] == "spain" and d["to_faction"] == "france"
        assert ("card_name" in _log(api, gid, "colony_refill")[-1]) == resource, faction
    assert _log(admin_api, gid, "give_card")                   # there for everybody, its name aside
