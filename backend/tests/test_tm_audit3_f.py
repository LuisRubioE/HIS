"""TM: the third audit (27 Dec 2026): what the moderator's undo gives back, when Response and Combat
cards may be played, and the CP of cards and resources. Each test names its finding and its rule."""
import copy

import pytest

from app.castle import deck_engine as de, models as cm
from app.castle.games.tm import assault as AS
from app.castle.games.tm import battle as B
from app.castle.games.tm import engagement as E
from app.castle.games.tm import impulses as IMP
from app.castle.games.tm import sieges as SG
from app.castle.games.tm import windows as W
from tests.test_tm_audit2_c import table            # noqa: F401 — the fixture: real cards, through HTTP
from tests.test_tm_audit2_f import dice
from tests.test_tm_audit_move import _gv, _lead, _ship, _u

FOUR = ("muslim", "portugal", "spain", "france")


def raw(t, who, method, path, json=None, **params):
    api = t.admin if who == "moderator" else t.api[who]
    if who != "moderator":
        params.setdefault("faction", who)
    return api(method, f"/games/{t.gid}{path}", json=json, params=params, ok=False)


def last(t):
    t.db.expire_all()
    return t.db.query(cm.CastleCommand.seq).filter_by(game_id=t.gid).order_by(cm.CastleCommand.seq.desc()).first()[0]


def settle(t):
    """A recorded command after the test's own writes: the undo goes back to it, what is derived is worked out."""
    r = t.admin("PATCH", f"/games/{t.gid}/variables", json={"game_variables": {"tm_note": "set up"}}, params={"faction": "moderator"})
    assert r.status_code == 200
    return last(t) + 1


def recruit(t, who="spain", action="regular", code=200):
    menu = {a["key"]: a for a in t.call(who, "GET", "/tm/actions")["actions"]}
    return t.act(who, action, menu[action]["choices"][0]["value"], code)


def undo(t, to):
    r = raw(t, "moderator", "POST", "/moderator/undo", {"to_seq": to})
    assert r.status_code == 200, r.text


def board(t, *groups, cfg="held", per=None, **kw):
    """The map as made here (tests.test_tm_audit_move._gv), and every window asked of who holds its card."""
    gv = {k: v for k, v in _gv(*groups, **kw).items() if k not in ("tm_window_cfg", "tm_rules", "tm_impulse")}
    t.set(**gv, tm_window_cfg={p: dict({g: cfg for g in W.GROUPS}, **((per or {}).get(p) or {})) for p in FOUR})


# ── UNDO: what was undone was neither played nor rolled ──────────────────────

def test_undo1_a_mandatory_event_given_back_is_played_again(table):
    t = table()
    t.ready("muslim", 2, {"muslim": ["TM-022"], "spain": ["TM-093"]})
    k = settle(t)
    t.play("muslim", "TM-022")
    undo(t, k)
    assert t.state_of("TM-022") == "in_hand"
    t.play("muslim", "TM-022")
    assert t.state_of("TM-022") != "in_hand"


def test_undo1_a_redo_counts_it_again(table):
    t = table()
    t.ready("spain", 2, {"spain": ["TM-093", "TM-081"]})
    k = settle(t)
    t.play("spain", "TM-093")
    assert de._tm_event_played_this_turn(t.db, t.game(), "TM-093")
    undo(t, k)
    assert not de._tm_event_played_this_turn(t.db, t.game(), "TM-093")
    undo(t, last(t))                                      # the undo undone: it was played after all
    assert de._tm_event_played_this_turn(t.db, t.game(), "TM-093")


def test_undo2_a_wedding_undone_is_rolled_again(table):
    t = table()
    t.ready("spain", 4)
    t.set(tm_weddings={"dowry": {"isabella": 3}})
    seq = de._log(t.db, t.gid, 4, None, "t", "tm_wedding", {"action": "wedding", "bride": "isabella"}).sequence_number
    de._log(t.db, t.gid, 4, None, "t", "moderator_undo", {"log_from": seq, "log_to": seq})
    t.db.commit()
    de._tm_marriage_phase(t.db, t.game(), 4, None, "CASTLE")
    t.db.commit()
    assert [d for d in t.logs("tm_wedding") if d.get("auto") and d.get("bride") == "isabella" and d.get("action") == "wedding"]


def test_undo3_a_card_taken_back_was_not_played(table):
    t = table()
    t.ready("spain", 2, {"spain": ["TM-108", "TM-093"]})
    t.play("spain", "TM-108", "ops")
    assert ("spain", "TM-108", False) in de.tm_played_this_turn(t.db, t.game())
    t.call("spain", "POST", "/tm/actions/undo")
    assert de.tm_played_this_turn(t.db, t.game()) == []
    from app.castle.games.tm.events_db import EventPort
    t.card("TM-108", None, "discarded")
    pile = {x["nid"]: x for x in EventPort(t.db, t.game(), None, "t").discard_pile("spain")}
    assert pile["TM-108"]["mine_this_turn"] is False
    t.card("TM-108", "spain")
    t.play("spain", "TM-108", "ops")                      # played after all
    assert ("spain", "TM-108", False) in de.tm_played_this_turn(t.db, t.game())


def test_undo4_the_last_turn_reverted_names_a_winner(table):
    t = table()
    t.ready("spain", 7)
    t.game().max_turns = 7
    t.db.commit()
    first = de._tm_victory_phase(t.db, t.game(), 7, None, "t")
    assert first and first["winners"]
    de.tm_revert_victory(t.db, t.game(), None, "t")
    again = de._tm_victory_phase(t.db, t.game(), 7, None, "t")
    assert again and again["winners"]
    # before the last turn, the victory reverted is not declared again for that turn
    de.tm_revert_victory(t.db, t.game(), None, "t")
    t.game().max_turns = 8
    t.db.commit()
    assert de._tm_victory_phase(t.db, t.game(), 7, None, "t") is None


def test_undo6_the_offer_and_the_route_agree(table):
    t = table()
    t.ready("spain", 2, {"spain": ["TM-093", "TM-081"]})
    t.set(**{k: v for k, v in _gv(_u("toledo", "castile", 1)).items() if k in ("tm_board", "tm_markers")})
    settle(t)
    t.play("spain", "TM-093", "ops")
    assert t.call("spain", "GET", "/tm/actions")["undo"]["card"]
    k = last(t) + 1
    recruit(t)
    undo(t, k)                                            # the state after the play again: offered, and it works
    assert t.call("spain", "GET", "/tm/actions")["undo"]["card"]
    de._log(t.db, t.gid, 2, None, "t", "show_cards", {"from_faction": "spain"})
    t.db.commit()
    assert t.call("spain", "GET", "/tm/actions")["undo"] is None
    t.call("spain", "POST", "/tm/actions/undo", 400)


def test_undo6_after_the_moderators_undo_it_is_taken_back(table):
    t = table()
    t.ready("spain", 2, {"spain": ["TM-093", "TM-081"]})
    t.set(**{k: v for k, v in _gv(_u("toledo", "castile", 1)).items() if k in ("tm_board", "tm_markers")})
    settle(t)
    t.play("spain", "TM-093", "ops")
    k = last(t) + 1
    recruit(t)
    undo(t, k)
    t.call("spain", "POST", "/tm/actions/undo")
    assert t.state_of("TM-093") == "in_hand"


def test_fixcp9_a_pass_that_fails_is_told_to_its_player_alone(table):
    t = table()
    t.ready("spain", 4, {"spain": ["TM-093", "TM-081"], "france": ["TM-032", "TM-083"], "portugal": ["TM-043"], "muslim": ["TM-064"]})
    t.set(tm_pass_plan={"france": "good"})
    t.play("spain", "TM-093", "ops")
    t.end("spain")
    assert t.logs("tm_pass_plan_failed") == []
    mine = t.call("france", "GET", "/tm/waiting")["my_plans"]["pass"]
    assert "Alexander VI" in mine["dropped"]
    assert "my_plans" not in t.call("spain", "GET", "/tm/waiting", faction="france")
    # a line of a game older than this: its player's only
    de._log(t.db, t.gid, 4, None, "france", "tm_pass_plan_failed", {"faction": "france", "why": "Must play before passing: X"})
    t.db.commit()
    seen = lambda who: any(e["action_type"] == "tm_pass_plan_failed" for e in raw(t, who, "GET", "/log").json())
    assert seen("france") and not seen("spain") and not seen("moderator")
    t.play("france", "TM-032")                            # the notice goes with his next play
    assert "pass" not in t.call("france", "GET", "/tm/waiting")["my_plans"]
