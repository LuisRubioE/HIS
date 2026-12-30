"""TM: the hand tools a player could still call on the server (draws, gifts,
random discards, cards out of the discard, settlements and loot) are the
moderator's only: CASTLE does them by the rules (the owner's decision of 13 Dec
2026). Other games keep them."""
from tests.conftest import FACTIONS


def _p(player_api, code, faction):
    return player_api(f"p{FACTIONS[code].index(faction) + 1}")


TM_ROUTES = [
    ("POST", "/draw", {"deck_type": "main"}),
    ("POST", "/cards/random-discard", {"deck_type": "main"}),
    ("POST", "/tm/draw-cp-resource", None),
    ("POST", "/tm/colonies/tlemcen/refill", None),
    ("POST", "/tm/colonies/ocean/1/random-to-hand", None),
]


def test_a_tm_player_may_not_use_the_hand_tools(new_game, player_api):
    gid = new_game("tm")["id"]
    spain = _p(player_api, "tm", "spain")
    for method, path, body in TM_ROUTES:
        r = spain(method, f"/games/{gid}{path}", json=body, params={"faction": "spain"}, ok=False)
        assert r.status_code == 403 and "only the moderator" in r.json()["detail"], (path, r.status_code, r.text[:200])
    r = spain("POST", f"/games/{gid}/cards/give", json={"to_faction": "france", "random": True, "from_faction": "spain"},
              ok=False)
    assert r.status_code == 403
    r = spain("POST", f"/games/{gid}/stored-loot/1/take-to-hand", params={"faction": "spain"}, ok=False)
    assert r.status_code == 403


def test_the_moderator_still_may(new_game, admin_api):
    gid = new_game("tm")["id"]
    r = admin_api("POST", f"/games/{gid}/draw", json={"deck_type": "main"}, params={"faction": "spain"}, ok=False)
    assert r.status_code != 403, r.text[:200]


def test_a_site_admin_without_the_moderator_seat_may_not(new_game, admin_api, player_api):
    gid = new_game("tm", moderator=False)["id"]
    r = admin_api("POST", f"/games/{gid}/draw", json={"deck_type": "main"}, params={"faction": "spain"}, ok=False)
    assert r.status_code == 403 and "only the moderator" in r.json()["detail"]


def test_other_games_keep_them(new_game, player_api):
    gid = new_game("vq")["id"]            # IE closes them too where everything is automatic (test_ie_closed.py)
    r = _p(player_api, "vq", "france")("POST", f"/games/{gid}/cards/random-discard", json={"deck_type": "main"},
                                       params={"faction": "france"}, ok=False)
    assert r.status_code != 403, r.text[:200]
