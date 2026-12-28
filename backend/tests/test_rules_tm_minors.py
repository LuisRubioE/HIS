"""TM minor powers' diplomatic status (21.6, 21.7), resolved on the server
(castle/games/tm/minors.py; Phase 2, PR 3). Until now the page decided it
(tm-map.js resolveMinor); the space handover was checked against the page's
own on 500 random boards (no difference) before the page was switched over."""
import copy

from app.castle import models as cm
from app.castle.deck_engine import _tm_board_def
from app.castle.games.tm import minors as M


def _dice(*xs):
    calls = []

    def roll(n):
        calls.append(n)
        assert n <= len(xs)
        return list(xs[:n])
    roll.calls = calls
    return roll


def _st(m, gv=None):
    return M.minor_state(gv or {}, m, _tm_board_def()["powers"])


def test_everyone_rolls_and_a_tie_goes_to_the_first_in_the_minors_order():
    # Venice: France 2, Muslim 1 to start; order France, Spain, Muslim, Portugal
    r = M.resolve(_st("venice"), "venice", "all", None, {}, _dice(1, 2, 3, 4))
    assert r["comps"] == ["france", "spain", "muslim", "portugal"]
    assert r["totals"] == {"france": 3, "spain": 2, "muslim": 4, "portugal": 4}
    assert r["tie"] and r["winner"] == "muslim" and r["activates"]


def test_the_deactivate_player_winning_leaves_the_minor_without_an_ally():
    r = M.resolve(_st("venice"), "venice", "all", None, {}, _dice(1, 1, 1, 6))
    assert r["winner"] == "portugal" and not r["activates"]


def test_modifiers_add_to_the_roll():
    r = M.resolve(_st("venice"), "venice", "all", None, {"spain": 3}, _dice(1, 2, 3, 1))
    assert r["totals"]["spain"] == 5 and r["winner"] == "spain"


def test_an_event_alone_at_the_top_wins_outright_without_dice():
    roll = _dice()
    r = M.resolve(_st("naples"), "naples", "event", "spain", {}, roll)     # Spain 3, Portugal 1
    assert r["outright"] and r["winner"] == "spain" and roll.calls == []


def test_an_event_lets_only_those_at_its_level_or_higher_roll():
    st = _st("venice")
    r = M.resolve(st, "venice", "event", "muslim", {}, _dice(2, 5))        # Muslim 1: France 2 and Muslim roll
    assert r["comps"] == ["france", "muslim"] and r["winner"] == "muslim"


def test_an_event_for_the_papacy_lets_everyone_roll():
    r = M.resolve(_st("papacy"), "papacy", "event", "spain", {}, _dice(1, 1, 1, 1))
    assert len(r["comps"]) == 4 and not r["outright"]


def test_apply_makes_the_winner_the_ally_and_hands_over_the_spaces():
    d = _tm_board_def()
    gv = {"tm_board": True, "tm_markers": copy.deepcopy(d["initial"])}
    new, j = M.apply(gv, "venice", "all", None, None, {}, _dice(6, 1, 1, 1), 1)
    e = new["tm_minors"]["venice"]
    assert e["control"] == "france" and e["resolved"] and e["init"] == {"muslim": 1, "portugal": 0, "spain": 0, "france": 2}
    assert j["ally"] == "france" and j["previous_ally"] is None and j["moved"]
    assert gv.get("tm_minors") is None                                     # the given variables are untouched
    from types import SimpleNamespace
    from app.castle import deck_engine as de
    b = de._TmBoard(SimpleNamespace(game_variables=new), 1)
    moved = [s for s, sp in d["spaces"].items() if sp.get("name", s) in j["moved"]]
    assert moved and all(d["spaces"][s].get("home") == "venice" and b.controller(s) == "france" for s in moved)
    assert not any(b.controller(s) == "venice" for s, sp in d["spaces"].items() if sp.get("home") == "venice")
    # the Muslim player makes it the ally of its North African line (Venice)
    new2, j2 = M.apply(gv, "venice", "all", None, None, {}, _dice(1, 1, 6, 1), 1)
    assert new2["tm_minors"]["venice"]["control"] == "north_africa"


def test_losing_the_ally_gives_the_spaces_back_to_the_minor():
    d = _tm_board_def()
    gv = {"tm_board": True, "tm_markers": copy.deepcopy(d["initial"])}
    allied, _ = M.apply(gv, "venice", "all", None, None, {}, _dice(6, 1, 1, 1), 1)
    allied["tm_minors"]["venice"]["resolved"] = False
    back, j = M.apply(allied, "venice", "all", None, None, {}, _dice(1, 1, 1, 6), 1)
    assert back["tm_minors"]["venice"]["control"] is None and j["previous_ally"] == "france"
    assert sorted(j["moved"]) == sorted(_["moved"])


def test_the_papacy_ally_and_a_new_pope():
    gv = {"papacy_ally": "portugal"}
    new, j = M.apply(gv, "papacy", "pope", None, "julius_ii", {}, _dice(1, 6, 1, 1), 2)
    assert new["papacy_ally"] == "france" and new["current_pope"] == "julius_ii"
    assert j["new_pope"] == "julius_ii" and j["ally"] == "france" and j["previous_ally"] == "portugal"
    assert "control" not in new["tm_minors"]["papacy"]


def test_the_roman_curia_sends_the_markers_back_and_leaves_it_unresolved():
    gv = {"tm_minors": {"papacy": {"infl": {"spain": 4, "france": 2}}}}
    new, _ = M.apply(gv, "papacy", "curia", None, None, {}, _dice(1, 1, 1, 6), 3)
    e = new["tm_minors"]["papacy"]
    assert e["infl"] == e["init"] == {"muslim": 0, "portugal": 1, "spain": 0, "france": 0} and not e["resolved"]


def test_whoever_declared_war_keeps_no_marker():
    gv = {"tm_minors": {"genoa": {"infl": {"portugal": 4, "spain": 3}, "banned": ["portugal"]}}}
    st = _st("genoa", gv)
    assert st["infl"]["portugal"] == 0
    new, _ = M.apply(gv, "genoa", "all", None, None, {}, _dice(6, 1, 1, 1), 1)
    assert new["tm_minors"]["genoa"]["banned"] == ["portugal"] and new["tm_minors"]["genoa"]["infl"]["portugal"] == 0


def test_what_is_refused():
    P = _tm_board_def()["powers"]
    assert M.problem({}, "castile", "all", None, None, {}, P) == "Not a minor power"
    assert M.problem({}, "venice", "pope", None, "leo_x", {}, P) == "Only the Papacy has a new Pope or the Roman Curia"
    assert M.problem({}, "venice", "event", None, None, {}, P) == "Say which player's event calls for it"
    assert M.problem({}, "papacy", "pope", None, "nobody", {}, P) == "Pick the new Pope"
    assert M.problem({}, "venice", "all", None, None, {"england": 1}, P).startswith("Modifiers")
    assert M.problem({"tm_minors": {"venice": {"resolved": True}}}, "venice", "all", None, None, {}, P) \
        == "Already resolved this turn"
    assert M.problem({}, "venice", "all", None, None, {"spain": 2}, P) is None


def test_the_route_rolls_saves_and_writes_the_journal(new_game, admin_api, db):
    g = new_game("tm")
    gid = g["id"]
    admin_api("PATCH", f"/games/{gid}/variables",
              json={"game_variables": {"tm_board": True, "tm_markers": copy.deepcopy(_tm_board_def()["initial"])}})
    r = admin_api("POST", f"/games/{gid}/tm/minors/resolve", json={"minor": "florence", "mode": "all"}).json()
    assert len(r["dice"]) == 4 and r["winner"] in M.PLAYERS
    db.expire_all()
    game = db.get(cm.CastleGame, gid)
    e = game.game_variables["tm_minors"]["florence"]
    assert e["resolved"] and e["control"] == (M.control_power("florence", r["winner"]) if r["activates"] else None)
    log = db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="tm_minor_resolved").order_by(cm.CastleActionLog.id).all()
    assert len(log) == 1 and log[0].action_data["dice"] == r["dice"]
    again = admin_api("POST", f"/games/{gid}/tm/minors/resolve", json={"minor": "florence", "mode": "all"}, ok=False)
    assert again.status_code == 400 and "Already resolved" in again.text
    bad = admin_api("POST", f"/games/{gid}/tm/minors/resolve", json={"minor": "venice", "mode": "curia"}, ok=False)
    assert bad.status_code == 400
