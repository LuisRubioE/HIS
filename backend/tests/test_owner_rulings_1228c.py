"""The owner's answers of 28 December 2026 to the last questions of the fourth audit: a finished game
is final for its moderator too, a table without a moderator is an administrator's matter, "The Prince"
as a Headline and the resource the Wako pirates take (docs/CASTLE_FASE2_DISENO.md, section 89)."""
import pytest

from app.castle import models as cm
from app.castle.games.tm import events as EV
from tests.conftest import FACTIONS
from tests.test_rules_tm_cards_complete import _wako_cols
from tests.test_rules_tm_events import FakeCols, _gv, _play
from tests.test_tm_audit2_c import table  # noqa: F401 (the fixture)
from tests.test_tm_audit2_e import give  # noqa: F401 (the fixture)


# ── a finished game: nothing but the chat ────────────────────────────────────

def _over(db, gid):
    db.expire_all()
    db.get(cm.CastleGame, gid).status = "completed"
    db.commit()


@pytest.mark.parametrize("code", ["tm", "ie", "vq", "pip", "cos"])
def test_a_finished_game_changes_no_more(new_game, admin_api, player_api, db, code):
    gid = new_game(code)["id"]
    f = FACTIONS[code][0]
    p1 = player_api("p1")
    before = dict(db.get(cm.CastleGame, gid).game_variables or {})
    _over(db, gid)
    mod = {"faction": "moderator"}
    for who, method, path, kw in [
            (admin_api, "PATCH", "variables", {"json": {"game_variables": {"x": 1}}, "params": mod}),
            (admin_api, "POST", "dice", {"json": {"sides": 6, "count": 1}}),
            (admin_api, "POST", "advance-turn", {"params": mod}),
            (admin_api, "POST", "moderator/confirm-end", {}),
            (admin_api, "PATCH", "variables", {"json": {"game_variables": {"x": 1}}, "params": {"faction": f}}),   # acting for a player
            (p1, "POST", "dice", {"json": {"sides": 6, "count": 1}, "params": {"faction": f}}),
            (p1, "PATCH", "rename", {"json": {"name": "mine"}}),
            (p1, "DELETE", "", {})]:
        r = who(method, f"/games/{gid}/{path}".rstrip("/"), ok=False, **kw)
        assert r.status_code == 409 and "only the chat stays open" in r.json()["detail"], (method, path, r.text)
    db.expire_all()
    assert dict(db.get(cm.CastleGame, gid).game_variables or {}) == before
    admin_api("POST", f"/games/{gid}/message", json={"message": "gg"}, params=mod)
    p1("POST", f"/games/{gid}/message", json={"message": "gg"}, params={"faction": f})
    p1("GET", f"/games/{gid}")


def test_the_name_and_the_bin_of_a_finished_game_are_an_administrators(new_game, admin_api, player_api, db):
    """Its moderator and its creator, no administrators, cannot; an administrator can."""
    g = new_game("tm")
    gid = g["id"]
    game = db.get(cm.CastleGame, gid)
    p1 = db.query(cm.CastleGamePlayer).filter_by(game_id=gid, faction=FACTIONS["tm"][0]).one().user_id
    game.created_by_id = p1
    db.query(cm.CastleGamePlayer).filter_by(game_id=gid, faction="moderator").one().user_id = p1
    db.commit()
    player_api("p1")("PATCH", f"/games/{gid}/rename", json={"name": "Still open"})
    _over(db, gid)
    assert player_api("p1")("PATCH", f"/games/{gid}/rename", json={"name": "No"}, ok=False).status_code == 409
    assert player_api("p1")("DELETE", f"/games/{gid}", ok=False).status_code == 409
    admin_api("PATCH", f"/games/{gid}/rename", json={"name": "Archived"})
    assert admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"x": 1}}, ok=False).status_code == 409
    admin_api("DELETE", f"/games/{gid}", ok=False)
    db.expire_all()
    assert db.get(cm.CastleGame, gid).deleted_at is not None and db.get(cm.CastleGame, gid).name == "Archived"


# ── a table without a moderator whose creator is gone ────────────────────────

def test_only_the_creator_or_an_administrator_appoints_a_moderator(new_game, admin_api, player_api, db):
    gid = new_game("tm", moderator=False)["id"]
    outside = max(u for (u,) in db.query(cm.CastleGamePlayer.user_id))      # somebody with an account
    first = player_api("p1")                                                  # the first in impulse order
    r = first("POST", f"/games/{gid}/moderator", json={"new_user_id": outside}, ok=False)
    assert r.status_code == 403 and "administrator" in r.json()["detail"]


# ── TM-124 as a Headline: taken, and nothing happens ─────────────────────────

def test_the_prince_as_a_headline_is_taken_and_does_nothing(table):
    t = table()
    t.headlines(("spain", "TM-124", "TM-055"), ("france", "TM-081", "TM-093"), turn=3)
    infl = dict(t.gv.get("tm_minors") or {})
    t.headline("spain")
    assert EV.pending(t.gv) is None and not t.left("spain")
    assert t.phase().current_rank == 2 and t.state_of("TM-124") == "discarded"
    assert dict(t.gv.get("tm_minors") or {}) == infl


# ── TM-119: the resource of the settlement, or one of the reserve ────────────

def _two_successes(gv=None):
    port = FakeCols(_wako_cols(gv or _gv()), dice=[6, 1, 5, 6, 2, 2, 1])
    _play(port, "TM-119", "muslim")
    return port, EV.answer(port, "muslim", {"target": "ocean_4|portugal"})


def _values(p):
    return {o["value"] for o in p["form"]["fields"][0]["options"]}


def test_the_wako_take_a_settlements_resource_and_may_then_eliminate_it():
    port, p = _two_successes()
    assert _values(p) == {"take:calicut", "draw:", "elim:malindi"}
    p = EV.answer(port, "muslim", {"award": "take:calicut"})
    assert ("colony_take", {"name": "calicut", "state": "in_hand", "to": "muslim"}) in port.journal
    assert not port.drawn and port._gv["colonies"]["calicut"]["owner"] == "portugal"
    assert _values(p) == {"draw:", "elim:calicut", "elim:malindi"}          # "a settlement that lost its resource in the piracy"
    assert EV.answer(port, "muslim", {"award": "elim:calicut"}) is None
    assert port._gv["colonies"]["calicut"]["owner"] == "none"


def test_a_choice_of_before_the_ruling_is_still_answered():
    """A game saved with the old options on the table."""
    port, p = _two_successes()
    f = port._gv["tm_event"]["form"]["fields"][0]
    f["options"] = [o for o in f["options"] if not o["value"].startswith("take:")]
    assert "take:calicut" in _values(EV.answer(port, "muslim", {"award": "draw:"}))
    assert port.drawn == [("muslim", "naval")]
