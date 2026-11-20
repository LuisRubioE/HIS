"""PIP minor powers' diplomatic status, resolved on the server
(castle/games/pip/minors.py; Phase 2, PR 3). Until now the page decided it
(castle-app.js _pipMinorDoResolve). The page's own code, run with the same
dice on 4 000 random states, gave the same control, resolved flag and religion
and, word for word, the same journal text; 300 of those states stay here as a
permanent check."""
import json
import os

from app.castle import models as cm
from app.castle.games.pip import minors as M


def _dice(*xs):
    it = iter(xs)
    return lambda n: [next(it) for _ in range(n)]


def test_same_as_the_old_page():
    data = json.load(open(os.path.join(os.path.dirname(__file__), "data_pip_minors_old_page.json")))
    for c in data:
        new, _ = M.apply(c["gv"], c["key"], c["resolver"], {k: v for k, v in c["adj"].items() if v}, _dice(*c["dice"]))
        got = new["pip_minors"][c["key"]]
        assert {k: got[k] for k in ("infl", "resolved", "control")} == c["minor"]
        assert M.religion_state(new) == c["religion"]


def test_everyone_rolls_and_ties_go_to_the_activate_side_first():
    # Hungary: act HRE, Papacy, Byzantium; deact Seljuk, Normandy. Seljuk 2, Papacy 1 to start.
    r = M.resolve({}, "hungary", None, {}, _dice(4, 6, 6, 6, 5))      # rolled in the powers' order
    assert r["rollers"] == ["seljuk", "byzantium", "hre", "normandy", "papacy"]
    assert r["totals"] == {"seljuk": 6, "byzantium": 6, "hre": 6, "normandy": 6, "papacy": 6}
    assert r["tie"] and r["winner"] == "hre" and r["activates"]


def test_a_resolver_alone_at_the_top_wins_without_dice():
    r = M.resolve({}, "kievan_rus", "byzantium", {}, _dice())          # Byzantium 3, the rest less
    assert r["outright"] and r["winner"] == "byzantium" and r["dice"] == []


def test_poland_gives_one_to_whoever_controls_hungary():
    gv = {"pip_minors": {"hungary": {"control": "papacy"}}}
    r = M.resolve(gv, "poland", None, {}, _dice(1, 1, 1, 1, 1))
    assert r["hungary_bonus"] == "papacy" and r["eff"]["papacy"] == 1


def test_a_deactivation_leaves_no_controller_and_keeps_the_religion():
    gv = {"pip_minors": {"venice": {"control": "byzantium"}}, "pip_religion": {"schism": True, "minors": {"venice": "orthodox"}}}
    new, j = M.apply(gv, "venice", None, {}, _dice(6, 1, 1, 6, 1))     # Seljuk 6 and Normandy 6+2 → Normandy deactivates
    assert j["winner"] == "normandy" and not j["activates"]
    assert new["pip_minors"]["venice"]["control"] is None and new["pip_minors"]["venice"]["resolved"]
    assert M.religion_state(new)["minors"]["venice"] == "orthodox" and j["religion"] is None


def test_a_new_controller_brings_its_religion():
    gv = {"pip_religion": {"schism": True}}
    new, j = M.apply(gv, "kievan_rus", "byzantium", {}, _dice())
    assert new["pip_minors"]["kievan_rus"]["control"] == "byzantium" and j["religion"] == "orthodox"
    assert M.religion_state(new)["minors"]["kievan_rus"] == "orthodox"
    new, j = M.apply({}, "fatimids", None, {}, _dice(6, 1, 1, 1, 1))  # the Fatimids stay Muslim
    assert j["winner"] == "seljuk" and j["religion"] is None and M.religion_state(new)["minors"]["fatimids"] == "muslim"


def test_what_is_refused():
    assert M.problem({}, "england", None, {}) == "Not a minor power"
    assert M.problem({}, "venice", "france", {}) == "The resolver is one of the five powers, or nobody"
    assert M.problem({}, "venice", None, {"hre": 1.5}).startswith("Modifiers")
    assert M.problem({"pip_minors": {"venice": {"resolved": True}}}, "venice", None, {}) == "Already resolved this turn"
    assert M.problem({}, "venice", "hre", {"papacy": -1}) is None


def test_the_route_resolves_deals_the_home_card_and_writes_the_journal(new_game, admin_api, db, monkeypatch):
    from app.castle import deck_engine
    seen = []
    real = deck_engine.pip_sync_minor_home_card

    def spy(db_, game, minor_key, *a, **k):
        # the home card follows the control already saved
        seen.append((minor_key, ((game.game_variables or {}).get("pip_minors") or {}).get(minor_key, {}).get("control")))
        return real(db_, game, minor_key, *a, **k)
    monkeypatch.setattr(deck_engine, "pip_sync_minor_home_card", spy)
    g = new_game("pip")
    gid = g["id"]
    r = admin_api("POST", f"/games/{gid}/pip/minors/resolve", json={"minor": "kievan_rus", "resolver": "byzantium"}).json()
    assert r["outright"] and r["control"] == "byzantium"
    assert seen == [("kievan_rus", "byzantium")]
    db.expire_all()
    game = db.get(cm.CastleGame, gid)
    assert game.game_variables["pip_minors"]["kievan_rus"]["control"] == "byzantium"
    assert db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="pip_minor_resolved").count() == 1
    again = admin_api("POST", f"/games/{gid}/pip/minors/resolve", json={"minor": "kievan_rus"}, ok=False)
    assert again.status_code == 400 and "Already resolved" in again.text
    assert len(seen) == 1
