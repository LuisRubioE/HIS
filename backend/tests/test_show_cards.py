"""Showing a hand: it reaches the faction chosen; the journal says only that
something was shown, the same for everyone; who saw it is in the shown-cards
panel, for the player who showed it and for the moderator (VQ tournament,
Nov 2026: the recipient used to reach every player through the journal's data,
and the player who showed had no way to check who saw it)."""
from tests.conftest import FACTIONS


def _show_entry(api, gid):
    return [e for e in api("GET", f"/games/{gid}/log").json() if e["action_type"] == "show_cards"][-1]["action_data"]


def test_a_shown_hand_reaches_the_faction_chosen(new_game, player_api, admin_api):
    g = new_game("vq")
    gid = g["id"]
    f = FACTIONS["vq"]
    sender, recipient, other = f[0], f[1], f[2]
    p = {fac: player_api(f"p{i + 1}") for i, fac in enumerate(f)}
    r = p[sender]("POST", f"/games/{gid}/show-hand", params={"faction": sender}, json={"to_faction": recipient})
    assert r.json()["shown_to"] == recipient
    assert p[recipient]("GET", f"/games/{gid}/shown-to-me", params={"faction": recipient}).json()
    assert not p[other]("GET", f"/games/{gid}/shown-to-me", params={"faction": other}).json()

    # The journal is the same for everyone, the moderator included: no recipient in it.
    seen = [_show_entry(who, gid) for who in (p[sender], p[recipient], p[other], admin_api)]
    assert all(d == seen[0] for d in seen)
    assert "to_faction" not in seen[0] and "to_user_id" not in seen[0]
    assert seen[0]["from_faction"] == sender

    # The player who showed it sees to whom, and which cards.
    mine = p[sender]("GET", f"/games/{gid}/shown-cards", params={"faction": sender}).json()
    assert len(mine) == 1 and mine[0]["to_faction"] == recipient and mine[0]["show_type"] == "hand"
    assert mine[0]["cards"] and all(c["name"] for c in mine[0]["cards"])
    # Another player sees only their own shows (none), and not everyone's.
    assert p[other]("GET", f"/games/{gid}/shown-cards", params={"faction": other}).json() == []
    assert p[other]("GET", f"/games/{gid}/shown-cards", ok=False).status_code == 403
    # The moderator sees every show.
    allshows = admin_api("GET", f"/games/{gid}/shown-cards").json()
    assert [(s["from_faction"], s["to_faction"]) for s in allshows] == [(sender, recipient)]
