"""The card mechanics common to every game (castle/games/common/cards.py).

The scripted games only reach the plain piles; the exceptions (removed, in
play, Maximilian, foreign wars, PIP dispositions, Ruler Falls Ill, Court
Intrigues) are checked here against the logic as it stood inline in
deck_engine before PR 9, kept below verbatim as the reference, over every
combination of the inputs that matter."""
import itertools

import pytest

from app.castle.games.common import cards as C

_ACTION = {"discard": "discarded", "remove": "removed", "sometimes": "in_play", "active_discard": "in_play"}


def _old_destination(gt, play_type, card_type, deck_type, after, nid, home, turn, faction, disp, target):
    is_resource = (card_type in ("treasure", "naval", "caravan") or deck_type in ("treasures", "naval", "caravan"))
    if play_type == "event":
        new_state = _ACTION.get(after, "discarded")
    elif is_resource:
        new_state = _ACTION.get(after, "discarded")
    else:
        new_state = "discarded"
    if gt == "tm" and nid == "TM-013":
        new_state = "discarded" if turn <= 4 else "removed"
    if gt == "tm" and nid in {"TM-024"} and play_type == "event":
        new_state = "in_play"
    if home and new_state == "discarded" and gt in ("vq", "ie"):
        new_state = "hc_discarded"
    if gt == "pip" and disp in ("discarded", "removed", "in_play"):
        new_state = disp
    if gt == "pip" and nid == "PIP-037" and play_type == "event":
        if not target or target == faction:
            raise ValueError("Ruler Falls Ill needs another power as its target")
        new_state = "in_play"
    return new_state


def test_the_destination_is_the_old_one_everywhere():
    n = 0
    for gt, pt, ct, dt, after, nid, home, turn, disp, target in itertools.product(
            ("tm", "pip", "ie", "vq"), ("event", "ops"), ("event", "naval", "treasure", "home", "mandatory"),
            ("main", "naval", "treasures", "caravan"), (None, "discard", "remove", "sometimes", "active_discard", "x"),
            ("TM-013", "TM-024", "PIP-037", "Z-1"), (False, True), (2, 4, 5), (None, "removed", "in_play", "bogus"),
            (None, "hre", "papacy")):
        args = dict(card_type=ct, deck_type=dt, after_event_action=after, natural_id=nid, home=home, turn=turn,
                    faction="papacy", pip_disposition=disp, pip_target=target)
        try:
            want = _old_destination(gt, pt, ct, dt, after, nid, home, turn, "papacy", disp, target)
        except ValueError as e:
            with pytest.raises(ValueError, match=str(e)):
                C.destination(gt, pt, **args)
            continue
        assert C.destination(gt, pt, **args) == want, (gt, pt, args)
        n += 1
    assert n > 10000


def test_owners_cp_and_discards():
    assert C.keeps_holder("hc_discarded", False) and C.keeps_holder("discarded", True)
    assert not C.keeps_holder("removed", False)
    assert C.ops_used("ops", mandatory=False, forced_dual=False, ops_value=3) == 3
    assert C.ops_used("event", mandatory=True, forced_dual=False, ops_value=2) == 2
    assert C.ops_used("event", mandatory=False, forced_dual=False, ops_value=2) is None
    assert C.discard_destination("vq", True) == "hc_discarded" and C.discard_destination("tm", True) == "discarded"
    assert C.discard_problem(in_hand=True, mine=True, natural_id="VQ-006") == "VQ-006 Selim II cannot be discarded"
    assert C.counts_against_admin(deck_type="main", home=False, mandatory=False)
    assert not C.counts_against_admin(deck_type="ng", home=False, mandatory=False)


def test_the_checks_and_their_order():
    assert C.play_problem(game_active=False, in_hand=False, mine=False, play_type="x") == "Game is not active"
    assert C.play_problem(game_active=True, in_hand=False, mine=False, play_type="x") == "Card is not in hand"
    assert C.play_problem(game_active=True, in_hand=True, mine=False, play_type="x") == "Card does not belong to this player"
    assert C.play_problem(game_active=True, in_hand=True, mine=True, play_type="x").startswith("play_type")
    kw = dict(name="X", aligned_faction="hre", card_type="cp")
    assert "must be played as an event" in C.play_type_problem("ops", mandatory=True, forced_dual=True, **kw)
    assert "aligned to hre" in C.play_type_problem("ops", mandatory=False, forced_dual=True, **kw)
    assert "ops-only" in C.play_type_problem("event", mandatory=False, forced_dual=False, **kw)


def test_passing_over_the_admin_limit():
    assert C.pass_over_admin("tm", admin=None, kept=9, court_intrigues_on_me=False, holds_card_worth_2=False) == (None, 0)
    assert C.pass_over_admin("tm", admin=2, kept=2, court_intrigues_on_me=False, holds_card_worth_2=False) == (None, 0)
    why, _ = C.pass_over_admin("tm", admin=1, kept=3, court_intrigues_on_me=False, holds_card_worth_2=False)
    assert why.endswith("Play 2 more before passing (11.0).")            # TM: nothing is discarded to pass
    why, _ = C.pass_over_admin("vq", admin=1, kept=3, court_intrigues_on_me=False, holds_card_worth_2=False)
    assert why.endswith("Discard 2 before passing.")
    why, _ = C.pass_over_admin("pip", admin=1, kept=3, court_intrigues_on_me=False, holds_card_worth_2=False)
    assert "Play 2 more before passing" in why
    assert C.pass_over_admin("pip", admin=1, kept=3, court_intrigues_on_me=True, holds_card_worth_2=False) == (None, 2)
    why, ex = C.pass_over_admin("pip", admin=1, kept=3, court_intrigues_on_me=True, holds_card_worth_2=True)
    assert why.startswith("Court Intrigues") and ex == 0


def test_the_catalogue_export_needs_a_session_and_imports_back_unchanged(client, users, db):
    """GET /api/castle/cards/export (signed-in users only, the owner's decision of 21
    December 2026; it was public): the CSV in the import's columns; importing it back
    changes nothing (PIP: TM and IE are not imported, their cards are in the code)."""
    import csv
    import io
    from app.castle import models as cm
    db.add(cm.CastleCard(game_type_code="pip", card_natural_id="PIP-EXP1", name="Export, \"quoted\"",
                         description="Line one\nLine two", card_type="event", deck_type="main", ops_value=3,
                         ops_value_headline=4, after_event_action="remove", available_from_turn=2))
    db.commit()
    assert client.get("/api/castle/cards/export", params={"game_type": "pip"}).status_code == 401
    assert client.get("/api/castle/cards/export", params={"game_type": "pip", "format": "json"}).status_code == 401
    h = {"Authorization": f"Bearer {users['p1']['token']}"}                # any signed-in user
    r = client.get("/api/castle/cards/export", params={"game_type": "pip"}, headers=h)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    rows = {x["card_natural_id"]: x for x in csv.DictReader(io.StringIO(r.text))}
    assert rows["PIP-EXP1"]["description"] == "Line one\nLine two" and rows["PIP-EXP1"]["ops_value_headline"] == "4"
    js = client.get("/api/castle/cards/export", params={"game_type": "pip", "format": "json"}, headers=h).json()
    assert any(x["card_natural_id"] == "PIP-EXP1" and x["type"] == "event" for x in js)
    before = client.get("/api/castle/cards/export", params={"game_type": "pip"}, headers=h).text
    res = client.post("/api/castle/admin/cards/import", data={"game_type_code": "pip"},
                      files={"file": ("pip.csv", before.encode(), "text/csv")},
                      headers={"Authorization": f"Bearer {users['admin']['token']}"})
    assert res.status_code == 200, res.text
    assert res.json()["added"] == 0 and not res.json()["errors"]
    assert client.get("/api/castle/cards/export", params={"game_type": "pip"}, headers=h).text == before
