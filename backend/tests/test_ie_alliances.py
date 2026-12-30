"""IE: the Alliance Resolution Step (castle/games/ie/alliances.py,
deck_engine.ie_alliance_resolution; the rulebook 8.4, 8.5, 8.6, 8.6.1 and the
example 8.7, replayed with its dice)."""
import copy
import json
import os

import pytest

from app.castle import models as cm
from app.castle.games.ie import alliances as A
from tests.conftest import FACTIONS

IE_RULES = {"order": "warn"}      # a table that may do these things by hand (tests/test_ie_closed.py: the others may not)

BOARD = json.load(open(os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "castle", "static", "data",
                                    "ie-board.json")))
INITIAL = BOARD["initialMarkers"]


def _ms(pos=None, inf=None, extra=()):
    """The printed setup, with alliance boxes {power: box} and MPIT {power: {kind: n}}."""
    ms = [copy.deepcopy(m) for m in INITIAL if m["type"] not in {x["type"] for x in extra}]   # e.g. Italy unified
    for m in ms:
        t = m["type"]
        for p, box in (pos or {}).items():
            if t == f"{p}_alliance":
                m["space"] = f"alliance.{box}"
        for p, d in (inf or {}).items():
            for k, n in d.items():
                if t == f"{p}_mpit_{k}":
                    m["space"], m["face"] = f"mpit.{p}.{n % 10 if n >= 10 else n}", 1 if n >= 10 else 0
    return ms + [dict(m) for m in extra]


def _dice(seq):
    it = iter(seq)
    return lambda why: next(it)


def _box(ms, p):
    return A._one(ms, f"{p}_alliance")["space"].split(".", 1)[1]


# ── 8.7, step by step ────────────────────────────────────────────────────────

def test_the_example_of_the_rulebook():
    ms = _ms(pos={"france": "te_aligned", "austria": "te_aligned"},
             inf={"germany": {"neutral": 1, "ta": 3}, "uk": {"neutral": 1, "te": 2},
                  "russia": {"neutral": 1, "te": 2}, "austria": {"neutral": 1, "te": 1},
                  "france": {"neutral": 0, "te": 1}, "ottoman": {"neutral": 1}})
    assert A.order(ms) == ["germany", "uk", "russia", "austria", "france", "ottoman"]
    # GE: neutrality 4 + 1 = 5, Triple Alliance 2 + 3 = 5: a tie, GE chooses the Triple Alliance
    out = A.resolve(ms, "germany", _dice([2, 4]))
    assert out["ask"] == ["ta", "neutral"]
    out = A.resolve(ms, "germany", _dice([]), choice="ta", rolls=out["rolls"])
    A.apply(ms, "germany", out)
    assert _box(ms, "germany") == "ta_aligned"
    assert A.influence(ms, "germany") == {"te": 0, "ta": 1, "neutral": 0}           # 8.5: reset
    # UK: neutrality 2 + 1 = 3, Triple Entente 4 + 2 = 6
    A.apply(ms, "uk", A.resolve(ms, "uk", _dice([4, 2])))
    assert _box(ms, "uk") == "te_aligned"
    # RU: the Entente has three players: no roll, RU stays
    out = A.resolve(ms, "russia", _dice([]))
    assert out["no_roll"] and out["to"] == "alliance.neutral"
    # AU: neutrality 6 + 1 = 7, Entente 5 + 1 = 6: back to Neutral
    A.apply(ms, "austria", A.resolve(ms, "austria", _dice([5, 6])))
    assert _box(ms, "austria") == "neutral"
    # FR and OT: one kind of influence each, no roll
    out = A.resolve(ms, "france", _dice([]))
    assert out["auto"]
    A.apply(ms, "france", out)
    A.apply(ms, "ottoman", A.resolve(ms, "ottoman", _dice([])))
    assert [_box(ms, p) for p in ("germany", "uk", "france", "austria", "russia", "ottoman")] == \
        ["ta_aligned", "te_aligned", "te_committed", "neutral", "neutral", "neutral"]


# ── 8.6.1, 8.4 and the MPIT ──────────────────────────────────────────────────

def test_double_shift_and_stopping_at_neutral():
    # 8.6.1's example: TA committed, 10 neutral and 1 TA; TA 4 + 1 = 5, neutral 5 + 10 = 15
    ms = _ms(pos={"germany": "ta_committed"}, inf={"germany": {"neutral": 10, "ta": 1}})
    assert A.influence(ms, "germany")["neutral"] == 10                     # the +10 side of the marker
    out = A.resolve(ms, "germany", _dice([4, 5]))
    assert out["double"] and out["to"] == "alliance.neutral"
    ms = _ms(pos={"germany": "ta_aligned"}, inf={"germany": {"neutral": 10, "ta": 1}})
    out = A.resolve(ms, "germany", _dice([4, 5]))
    assert out["to"] == "alliance.neutral" and out["why"] == ["stops at Neutral"]


def test_towards_the_other_alliance_neutral_first():
    ms = _ms(pos={"uk": "te_aligned"}, inf={"uk": {"te": 1, "ta": 11, "neutral": 0}})
    out = A.resolve(ms, "uk", _dice([1, 1]))                               # TE 2, TA 12: two shifts
    assert out["to"] == "alliance.ta_aligned"
    ms = _ms(pos={"uk": "te_aligned"}, inf={"uk": {"te": 1, "ta": 3, "neutral": 0}})
    assert A.resolve(ms, "uk", _dice([1, 1]))["to"] == "alliance.neutral"


def test_three_players_at_most_but_italy():
    full = {"germany": "ta_aligned", "austria": "ta_committed", "ottoman": "ta_aligned"}
    ms = _ms(pos=full, inf={"russia": {"ta": 2, "neutral": 0}})
    out = A.resolve(ms, "russia", _dice([]))                                   # only TA: no roll, but blocked
    assert out["to"] == "alliance.neutral" and "three players" in out["why"][0]
    ms = _ms(pos=full, inf={"russia": {"ta": 2}})                              # and neutrality: nothing can change
    assert A.resolve(ms, "russia", _dice([]))["no_roll"]
    unified = [{"kind": "piece", "type": "italy_unified", "space": "event.italy", "face": 1},
               {"kind": "piece", "type": "italy_alliance", "space": "alliance.neutral"},
               {"kind": "piece", "type": "italy_mpit_ta", "space": "mpit.italy.2"},
               {"kind": "piece", "type": "italy_mpit_te", "space": "mpit.italy.0"},
               {"kind": "piece", "type": "italy_mpit_neutral", "space": "mpit.italy.0"}]
    ms = _ms(pos=full, extra=unified)
    assert "italy" in A.powers(ms)
    assert A.resolve(ms, "italy", _dice([]))["to"] == "alliance.ta_aligned"     # Italy is not counted nor stopped
    ms = _ms(extra=[dict(m) for m in unified[1:]])                             # not unified: Italy does not resolve
    assert "italy" not in A.powers(ms)


def test_italy_rerolls_a_tie():
    unified = [{"kind": "piece", "type": "italy_unified", "space": "event.italy", "face": 1},
               {"kind": "piece", "type": "italy_alliance", "space": "alliance.neutral"},
               {"kind": "piece", "type": "italy_mpit_ta", "space": "mpit.italy.1"},
               {"kind": "piece", "type": "italy_mpit_te", "space": "mpit.italy.1"},
               {"kind": "piece", "type": "italy_mpit_neutral", "space": "mpit.italy.0"}]
    out = A.resolve(_ms(extra=unified), "italy", _dice([3, 3, 2, 5]))         # 4-4, then TE 3 TA 6
    assert out["kind"] == "ta" and out["rolls"]["ta"]["die"] == 5


def test_ties_in_the_order_go_by_turn_order():
    ms = _ms(inf={"ottoman": {"neutral": 1, "te": 1}, "uk": {"neutral": 2}})
    assert A.order(ms)[:2] == ["uk", "ottoman"]
    ms = _ms(inf={"ottoman": {"neutral": 2, "te": 1}})
    assert A.order(ms)[0] == "ottoman"


# ── the database: the pause for a tie, the choice, the turn advance ──────────

def _setup(new_game, admin_api, ms):
    g = new_game("ie")
    gid = g["id"]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"ie_board": True, "ie_markers": ms}})
    return gid


def _all_pass(db, gid):
    """The End Phase (20.9) comes once every power has passed (13 Dec 2026)."""
    for p in db.query(cm.CastleGamePlayer).filter_by(game_id=gid, status="confirmed"):
        if p.faction != "moderator":
            p.passed_current_turn = True
    db.commit()


def _rigged(db, gid, monkeypatch, dice):
    from app.castle import deck_engine as de
    seq = iter(dice)

    class R:
        def die(self, sides=6, *, why=""):
            return next(seq)

        def choice(self, items, *, key=None, why=""):
            return list(items)[0]
    monkeypatch.setattr(de, "rng_for", lambda db, game: R())


def test_a_tie_waits_for_its_player(new_game, admin_api, player_api, db, monkeypatch):
    ms = _ms(inf={"germany": {"neutral": 1, "ta": 3}, "uk": {"neutral": 1, "te": 2}})
    gid = _setup(new_game, admin_api, ms)
    _all_pass(db, gid)
    _rigged(db, gid, monkeypatch, [2, 4, 4, 2])
    ge = player_api(f"p{FACTIONS['ie'].index('germany') + 1}")
    uk = player_api(f"p{FACTIONS['ie'].index('uk') + 1}")
    r = ge("POST", f"/games/{gid}/ie/alliance-resolution", json={"reason": "end_phase"}).json()
    assert r["pending"]["power"] == "germany" and r["pending"]["ask"] == ["ta", "neutral"]
    bad = uk("POST", f"/games/{gid}/ie/alliance-choice", json={"kind": "ta"}, params={"faction": "uk"}, ok=False)
    assert bad.status_code == 400 and "tied power" in bad.json()["detail"]
    busy = uk("POST", f"/games/{gid}/ie/alliance-resolution", json={"reason": "shifting_alliances"}, ok=False)
    assert busy.status_code == 400 and "in progress" in busy.json()["detail"]
    r = ge("POST", f"/games/{gid}/ie/alliance-choice", json={"kind": "ta"}, params={"faction": "germany"}).json()
    assert r["pending"] is None
    gv = admin_api("GET", f"/games/{gid}").json()["game_variables"]
    assert _box(gv["ie_markers"], "germany") == "ta_aligned" and _box(gv["ie_markers"], "uk") == "te_aligned"
    assert "ie_alliance_res" not in gv and gv["ie_alliance_end_turn"] == 1
    again = ge("POST", f"/games/{gid}/ie/alliance-resolution", json={"reason": "end_phase"}, ok=False)
    assert again.status_code == 400 and "already" in again.json()["detail"]
    ok = ge("POST", f"/games/{gid}/ie/alliance-resolution", json={"reason": "alliance_system"}).json()  # an event: again
    assert ok["pending"] is None


def test_the_turn_advance_does_it_ties_by_a_die(new_game, admin_api, player_api, db, monkeypatch):
    from app.castle import deck_engine as de
    ms = _ms(inf={"germany": {"neutral": 1, "ta": 3}})
    gid = _setup(new_game, admin_api, ms)
    _all_pass(db, gid)
    _rigged(db, gid, monkeypatch, [2, 4])
    ge = player_api(f"p{FACTIONS['ie'].index('germany') + 1}")
    ge("POST", f"/games/{gid}/ie/alliance-resolution", json={"reason": "end_phase"})      # left waiting
    game = db.query(cm.CastleGame).get(gid)
    db.refresh(game)
    de._ie_reset_turn_tracks(db, game, game.current_turn or 1, None, "system")
    db.commit()
    db.refresh(game)
    assert "ie_alliance_res" not in game.game_variables
    assert _box(game.game_variables["ie_markers"], "germany") == "ta_aligned"     # the rigged die takes the first
    rows = [r.action_data for r in db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="ie_alliance_resolved").order_by(cm.CastleActionLog.id)]
    assert rows[0]["power"] == "germany" and rows[0]["by_die"]


def test_not_in_the_great_war(new_game, admin_api):
    gid = _setup(new_game, admin_api, _ms())
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"great_war": True}})
    r = admin_api("POST", f"/games/{gid}/ie/alliance-resolution", json={"reason": "end_phase"}, ok=False)
    assert r.status_code == 400 and "Great War" in r.json()["detail"]
