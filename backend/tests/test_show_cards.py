"""Showing a hand: it reaches the faction chosen, and only the two players and
the moderator learn who saw it (staging/production, VQ tournament, Nov 2026:
the recipient was readable by everyone in the journal's data)."""
from tests.conftest import FACTIONS


def _show_entry(api, gid):
    return [e for e in api("GET", f"/games/{gid}/log").json() if e["action_type"] == "show_cards"][-1]["action_data"]


def test_the_hand_reaches_the_faction_chosen_and_only_the_right_people_know(new_game, player_api, admin_api):
    g = new_game("vq")
    gid = g["id"]
    f = FACTIONS["vq"]
    sender, recipient, other = f[0], f[1], f[2]
    p = {fac: player_api(f"p{i + 1}") for i, fac in enumerate(f)}
    r = p[sender]("POST", f"/games/{gid}/show-hand", params={"faction": sender}, json={"to_faction": recipient})
    assert r.json()["shown_to"] == recipient
    # the recipient sees the cards, nobody else does
    assert p[recipient]("GET", f"/games/{gid}/shown-to-me", params={"faction": recipient}).json()
    assert not p[other]("GET", f"/games/{gid}/shown-to-me", params={"faction": other}).json()
    # the journal names the recipient to the sender, the recipient and the moderator
    for who in (p[sender], p[recipient], admin_api):
        d = _show_entry(who, gid)
        assert d["to_faction"] == recipient
    # and to nobody else: neither the faction nor the user id
    d = _show_entry(p[other], gid)
    assert "to_faction" not in d and "to_user_id" not in d
    assert d["from_faction"] == sender and d["count"] >= 1
