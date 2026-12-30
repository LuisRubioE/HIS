"""TM: a land move into the enemy (castle/games/tm/engagement.py; Phase 2, PR
4a; the printed rulebook 13.1-13.4). Each case is built on the real map, with
only the pieces it needs, and walked with fixed dice."""
import copy

import pytest

from app.castle.deck_engine import _tm_board_def
from app.castle.games.tm import engagement as E
from app.castle.games.tm.windows import GROUPS


class Fake:
    def __init__(self, gv, dice=(), hands=None):
        self._gv, self.dice, self.hands, self.journal = copy.deepcopy(gv), list(dice), hands or {}, []

    def gv(self): return copy.deepcopy(self._gv)
    def turn(self): return 1
    def players(self): return ["muslim", "portugal", "spain", "france"]
    def save_gv(self, gv): self._gv = copy.deepcopy(gv)
    def log(self, t, d): self.journal.append((t, d))

    def roll(self, n, why):
        out, self.dice = self.dice[:n], self.dice[n:]
        assert len(out) == n, "the test ran out of dice"
        return out

    def holds(self, p, nid): return nid in self.hands.get(p, [])
    def play_out(self, p, nid): self.hands[p].remove(nid); return nid
    def logged(self, t): return [d for k, d in self.journal if k == t]


D = _tm_board_def()
UNIT = {"portugal": "portugal.inf.1", "castile": "castile.inf.1", "north_africa": "north_africa.inf.1"}


def _board(**where):
    """Only control markers from the set-up, plus the units asked: power=[(space, n, unit kind)]."""
    ms = [copy.deepcopy(m) for m in D["initial"] if m.get("kind") not in ("unit", "leader", "nao")]
    for power, places in where.items():
        for sid, n, ct in places:
            for _ in range(n):
                ms.append({"kind": "unit", "space": sid, "ctype": ct or UNIT[power], "v": 1, "face": "R"} if "cav" not in (ct or "")
                          else {"kind": "unit", "space": sid, "ctype": ct, "v": 1})
    # everybody "always ask me" in every window: the owner's first option A,
    # which these cases walk; the private settings have their own tests
    ask = {p: {g: "ask" for g in GROUPS} for p in ("muslim", "portugal", "spain", "france")}
    return {"tm_board": True, "tm_markers": ms, "tm_rules": {"engagement": True}, "tm_window_cfg": ask}


def _ctrl(gv, sid):
    return E.board(gv, 1).controller(sid)


def _find(kind="simple"):
    """(from, to, side): a Castilian space of this kind reached by road from a
    space, with a different neighbour by road for an interceptor."""
    gv = _board()
    for to, sp in sorted(D["spaces"].items()):
        if sp.get("type") != kind or _ctrl(gv, to) != "castile":
            continue
        roads = [s for s in E.neighbours(to, passes=False)]
        if len(roads) >= 3:
            return roads[0], to, roads[1], roads[2]
    raise AssertionError("no such place on the map")


def in_battle(st):
    return st["step"] == "battle" or st["step"].startswith("b_")


DEFAULT = {"intercept": ("decline", {}), "avoid": ("decline", {}), "withdraw": ("stay", {}),
           "charge": ("no_charge", {}), "combat": ("done", {}),
           "retreat": lambda st: ("retreat", {"to": (st["pending"]["destinations"] or [None])[0]})}


def _walk(port, st, answers, stop=()):
    """Answer each waiting player from the table {(step or ask): (action, data)};
    by default pass the windows and decline the rest. Stops at a step in stop."""
    for _ in range(50):
        if not st or st.get("step") in ("done", "battle") + tuple(stop) or not st.get("waiting") \
                or (st.get("step", "").startswith("b_") and "battle" not in stop):
            return st
        p = st["waiting"][0]
        key = (st.get("pending") or {}).get("ask") or st["step"]
        v = answers.get(key, DEFAULT.get(key, ("pass", {})))
        action, data = v(st) if callable(v) else v
        st = E.answer(port, p, action, data)
    raise AssertionError("did not finish")


def test_no_sequence_when_off_or_nobody_can_answer():
    frm, to, side, _x = _find()
    gv = _board(portugal=[(frm, 2, None)])
    picks = E.picks_of(gv, frm, ["portugal"])
    assert not E.needs_sequence(gv, 1, frm, to, picks)                    # nobody there or next to it
    gv2 = _board(portugal=[(frm, 2, None)], castile=[(to, 1, None)])
    assert E.needs_sequence(gv2, 1, frm, to, picks)
    gv2["tm_rules"] = {}
    assert E.needs_sequence(gv2, 1, frm, to, picks)                       # on by default
    gv2["tm_rules"] = {"engagement": False}
    assert not E.needs_sequence(gv2, 1, frm, to, picks)                   # unless the moderator switched it off


def test_a_successful_interception_goes_straight_to_battle():
    frm, to, side, _x = _find()
    gv = _board(portugal=[(frm, 2, None)], castile=[(side, 3, None)])
    port = Fake(gv, dice=[5, 4])                                          # 9: success
    st = E.start(port, frm, to, E.picks_of(gv, frm, ["portugal"]), by="t")
    assert st["step"] == "rains" and st["waiting"] == ["muslim", "spain", "france"]
    st = _walk(port, st, {"intercept": ("intercept", {})})
    assert in_battle(st)
    here = E.land_at(port._gv, to)
    assert E.n_units(here["castile"]["units"]) == 3 and E.n_units(here["portugal"]["units"]) == 2
    assert port.logged("tm_engage_intercept")[0]["success"]


def test_a_failed_interception_and_ambush():
    frm, to, side, _x = _find()
    gv = _board(portugal=[(frm, 2, None)], castile=[(side, 3, None)])
    port = Fake(gv, dice=[1, 2], hands={"france": ["TM-048"]})
    st = E.start(port, frm, to, E.picks_of(gv, frm, ["portugal"]), by="t")
    st = _walk(port, st, {"intercept": ("intercept", {})}, stop=("ambush",))
    # the ambush window is open to every player; France plays it
    assert st["step"] == "ambush" and set(st["waiting"]) == {"muslim", "portugal", "spain", "france"}
    st = E.answer(port, "france", "card", {})
    assert in_battle(st) and port.hands["france"] == []
    assert port.logged("tm_engage_card")[0]["window"] == "ambush"


def test_without_the_card_the_failed_interception_stands():
    frm, to, side, _x = _find()
    gv = _board(portugal=[(frm, 2, None)], castile=[(side, 3, None)])
    port = Fake(gv, dice=[1, 2])
    st = E.start(port, frm, to, E.picks_of(gv, frm, ["portugal"]), by="t")
    st = _walk(port, st, {"intercept": ("intercept", {})}, stop=("ambush",))
    with pytest.raises(E.Refused):
        E.answer(port, "france", "card", {})                              # not in his hand
    st = _walk(port, st, {})
    assert st["step"] == "done"                                           # nobody to fight in the space
    assert E.n_units(E.land_at(port._gv, side)["castile"]["units"]) == 3


def test_avoid_battle_and_cavalry_pursuit():
    frm, to, side, other = _find()
    gv = _board(portugal=[(frm, 2, None), (frm, 1, "portugal.cav.2-1")], castile=[(to, 2, None)])
    port = Fake(gv, dice=[6, 6, 4, 5, 1], hands={"portugal": ["TM-050"]})
    st = E.start(port, frm, to, E.picks_of(gv, frm, ["portugal"]), by="t")
    st = _walk(port, st, {}, stop=("avoid",))
    assert st["step"] == "avoid" and st["waiting"] == ["spain"]
    dests = st["pending"]["destinations"]
    assert dests and frm not in dests
    st = E.answer(port, "spain", "avoid", {"to": dests[0]})
    # it got away; Portugal has cavalry: only Portugal is asked for Cavalry Pursuit
    assert st["step"] == "pursuit" and st["waiting"] == ["portugal"]
    st = E.answer(port, "portugal", "card", {})
    lost = port.logged("tm_engage_losses")
    assert port.logged("tm_engage_pursuit")[0]["hits"] == 2 and lost and lost[0]["auto"]    # one kind of unit: no choice
    assert "castile" not in E.land_at(port._gv, dests[0])                                # 2 hits on its 2 units
    assert st["step"] == "done"


def test_a_leader_alone_is_captured_with_the_first_capture_vp():
    frm, to, side, _x = _find()
    gv = _board(portugal=[(frm, 2, None)])
    lid = next(i for i, l in D["leaders"].items() if l.get("power") == "castile" and not l.get("naval"))
    gv["tm_markers"].append({"kind": "leader", "space": to, "id": lid})
    port = Fake(gv)
    st = E.start(port, frm, to, E.picks_of(gv, frm, ["portugal"]), by="t")
    st = _walk(port, st, {})
    leader = next(m for m in port._gv["tm_markers"] if m.get("kind") == "leader" and m.get("id") == lid)
    assert leader["space"] == "dungeon.portugal"
    assert any(x.get("type") == "vp_captive_p" for x in port._gv["tm_vp"]["store"]["portugal"])


def test_withdrawing_into_a_fortified_space_and_the_siege():
    frm, to, side, _x = _find("fortified")
    gv = _board(portugal=[(frm, 4, None)], castile=[(to, 3, None)])
    port = Fake(gv)
    st = E.start(port, frm, to, E.picks_of(gv, frm, ["portugal"]), by="t")
    st = _walk(port, st, {"withdraw": ("withdraw", {})})
    assert st["step"] == "done" and port._gv["tm_sieges"][to]["besieger"] == "portugal"
    # with fewer units than inside, the mover goes back
    gv = _board(portugal=[(frm, 2, None)], castile=[(to, 3, None)])
    port = Fake(gv)
    st = E.start(port, frm, to, E.picks_of(gv, frm, ["portugal"]), by="t")
    st = _walk(port, st, {"withdraw": ("withdraw", {})}, stop=("after_withdraw",))
    assert st["step"] == "after_withdraw" and st["waiting"] == ["portugal"]
    st = E.answer(port, "portugal", "back", {})
    assert E.n_units(E.land_at(port._gv, frm)["portugal"]["units"]) == 2 and to not in (port._gv.get("tm_sieges") or {})


def test_more_than_four_fight_in_the_field():
    frm, to, side, _x = _find("fortified")
    gv = _board(portugal=[(frm, 6, None)], castile=[(to, 5, None)])
    port = Fake(gv)
    st = _walk(port, E.start(port, frm, to, E.picks_of(gv, frm, ["portugal"]), by="t"), {})
    assert in_battle(st)


def test_torrential_rains_is_for_the_other_players():
    frm, to, side, _x = _find()
    gv = _board(portugal=[(frm, 2, None)], castile=[(to, 2, None)])
    port = Fake(gv, hands={"spain": ["TM-059"]})
    st = E.start(port, frm, to, E.picks_of(gv, frm, ["portugal"]), by="t")
    with pytest.raises(E.Refused):
        E.answer(port, "portugal", "pass", {})                            # the mover is not asked
    st = E.answer(port, "spain", "card", {})
    assert port.logged("tm_engage_card")[0]["window"] == "rains" and st["step"] == "avoid"


def test_one_at_a_time_and_the_moderator_closes_it():
    frm, to, side, _x = _find()
    gv = _board(portugal=[(frm, 2, None)], castile=[(to, 2, None)])
    port = Fake(gv)
    E.start(port, frm, to, E.picks_of(gv, frm, ["portugal"]), by="t")
    with pytest.raises(E.Refused):
        E.start(port, frm, to, E.picks_of(gv, frm, ["portugal"]), by="t")
    with pytest.raises(E.Refused):
        E.answer(port, "spain", "close", {})
    st = E.answer(port, "spain", "close", {}, by_moderator=True)
    assert st["step"] == "done" and E.state(port._gv) is None


def _find_two_sides():
    """A simple Portuguese space with two road neighbours besides the one it is entered from."""
    gv = _board()
    for to, sp in sorted(D["spaces"].items()):
        if sp.get("type") == "simple" and _ctrl(gv, to) == "portugal":
            roads = E.neighbours(to, passes=False)
            if len(roads) >= 3:
                return roads[0], to, roads[1], roads[2]
    raise AssertionError("no such place")


def test_interceptions_go_in_impulse_order_and_stop_at_the_first_power_that_succeeds():
    frm, to, a, b = _find_two_sides()
    gv = _board(portugal=[(frm, 2, None)], north_africa=[(a, 2, None)], castile=[(b, 2, None)])
    cands = E.intercept_candidates(gv, 1, frm, to, ["portugal"], "portugal")
    assert [c["player"] for c in cands] == ["muslim", "spain"]
    port = Fake(gv, dice=[6, 6])
    st = _walk(port, E.start(port, frm, to, E.picks_of(gv, frm, ["portugal"]), by="t"),
               {"intercept": ("intercept", {})})
    tried = port.logged("tm_engage_intercept")
    assert [t["player"] for t in tried] == ["muslim"] and in_battle(st)      # Spain never asked


def test_never_across_a_pass():
    gv = _board()
    for to, sp in sorted(D["spaces"].items()):
        passes = [s for s in E.neighbours(to) if E.edge(s, to) == "pass"]
        roads = E.neighbours(to, passes=False)
        if passes and roads and sp.get("type") == "simple" and _ctrl(gv, to) == "castile":
            gv = _board(portugal=[(roads[0], 2, None)], castile=[(passes[0], 3, None)])
            assert E.intercept_candidates(gv, 1, roads[0], to, ["portugal"], "portugal") == []
            return
    raise AssertionError("no such place")


def test_organized_retreat_makes_a_failed_avoid_succeed():
    frm, to, side, other = _find()
    gv = _board(portugal=[(frm, 2, None)], castile=[(to, 2, None)])
    port = Fake(gv, dice=[1, 1], hands={"france": ["TM-054"]})
    st = _walk(port, E.start(port, frm, to, E.picks_of(gv, frm, ["portugal"]), by="t"), {}, stop=("avoid",))
    dest = st["pending"]["destinations"][0]
    st = E.answer(port, "spain", "avoid", {"to": dest})
    assert st["step"] == "organized"
    st = E.answer(port, "france", "card", {})
    assert E.n_units(E.land_at(port._gv, dest)["castile"]["units"]) == 2 and st["step"] == "done"


def test_the_routes(new_game, admin_api, player_api, db):
    from app.castle import models as cm
    from tests.conftest import FACTIONS
    frm, to = "trujillo", "seville"                       # the 1470 set-up: Portugal and Castile at war
    gv = {"tm_board": True, "tm_markers": copy.deepcopy(D["initial"]), "tm_rules": {"engagement": True}}
    g = new_game("tm")
    gid = g["id"]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": gv})
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_rules": {"engagement": True, "enforce": False}}})   # not about enforcement
    picks = E.picks_of(gv, frm, ["portugal"])
    portugal = player_api(f"p{FACTIONS['tm'].index('portugal') + 1}")
    r = portugal("POST", f"/games/{gid}/tm/move", json={"from": frm, "to": to, "picks": picks},
                 params={"faction": "portugal"}).json()
    # nobody holds Torrential Rains (the test deck has no TM response cards): no pause; Castile decides
    assert r["engagement"]["step"] == "avoid" and r["engagement"]["waiting"] == ["spain"]
    again = portugal("POST", f"/games/{gid}/tm/move", json={"from": frm, "to": to, "picks": picks},
                     params={"faction": "portugal"}, ok=False)
    assert again.status_code == 409
    wrong = portugal("POST", f"/games/{gid}/tm/engagement", json={"action": "decline"}, params={"faction": "portugal"}, ok=False)
    assert wrong.status_code == 400
    # Spain says it wants to be asked before every battle: the window then waits for it, and only it knows
    spain = player_api(f"p{FACTIONS['tm'].index('spain') + 1}")
    spain("POST", f"/games/{gid}/tm/window-config", json={"settings": {"before_battle": "ask"}}, params={"faction": "spain"})
    assert spain("GET", f"/games/{gid}/tm/window-config", params={"faction": "spain"}).json()["settings"]["before_battle"] == "ask"
    # the finer conditions go and come back, cleaned; the modes stay
    out = spain("POST", f"/games/{gid}/tm/window-config", params={"faction": "spain"},
                json={"conditions": {"rains": [{"movers": ["portugal"], "min_units": 3, "junk": 1}, {}]}}).json()
    assert out["conditions"]["rains"] == [{"movers": ["portugal"], "min_units": 3}] and out["settings"]["before_battle"] == "ask"
    got = spain("GET", f"/games/{gid}/tm/window-config", params={"faction": "spain"}).json()
    assert got["conditions"]["rains"] == [{"movers": ["portugal"], "min_units": 3}] and isinstance(got["alerts"], list)
    spain("POST", f"/games/{gid}/tm/window-config", params={"faction": "spain"}, json={"conditions": {"rains": []}})
    # Combat cards management (17 Dec 2026): its own mode and conditions, cleaned; the rest untouched
    got = spain("GET", f"/games/{gid}/tm/window-config", params={"faction": "spain"}).json()
    assert got["combat"]["mode"] == "ask" and got["combat"]["when"] == [] and "side" in got["combat"]["parts"]
    out = spain("POST", f"/games/{gid}/tm/window-config", params={"faction": "spain"},
                json={"combat": {"mode": "held", "when": [{"side": "def", "cards": ["TM-043", "TM-1"]}]}}).json()
    assert out["combat"]["mode"] == "held" and out["combat"]["when"] == [{"side": "def", "cards": ["TM-043"]}]
    assert out["settings"]["before_battle"] == "ask"
    out = spain("POST", f"/games/{gid}/tm/window-config", params={"faction": "spain"},
                json={"settings": {"rains": "held"}}).json()
    assert out["combat"]["mode"] == "held" and out["combat"]["when"] == [{"side": "def", "cards": ["TM-043"]}]
    spain("POST", f"/games/{gid}/tm/window-config", params={"faction": "spain"},
          json={"settings": {"rains": "never"}, "combat": {"mode": "ask", "when": []}})
    r = spain("POST", f"/games/{gid}/tm/engagement", json={"action": "decline"}, params={"faction": "spain"}).json()
    assert r["engagement"]["step"] == "b_resp" and r["engagement"]["waiting"] == [] and r["engagement"]["hidden_wait"]
    game = admin_api("GET", f"/games/{gid}").json()
    assert game["game_variables"]["tm_engagement"]["waiting"] == [] and "tm_window_cfg" not in game["game_variables"]
    assert spain("GET", f"/games/{gid}/tm/engagement/mine", params={"faction": "spain"}).json()["asked"] is True
    assert portugal("GET", f"/games/{gid}/tm/engagement/mine", params={"faction": "portugal"}).json()["asked"] is False
    assert admin_api("GET", f"/games/{gid}/tm/engagement/mine").json()["waiting"] == ["spain"]
    # the bar at the top of the page does not name who the window waits for either (the leak of
    # 22 Dec 2026: "Waiting for France" told the table who held a response card)
    w = portugal("GET", f"/games/{gid}/tm/waiting", params={"faction": "portugal"}).json()
    assert w["phase"] == "Battle" and w["who"] == [] and "who is not shown" in w["what"] and "_hidden_who" not in w
    assert spain("GET", f"/games/{gid}/tm/waiting", params={"faction": "spain"}).json()["who"] == ["spain"]
    assert admin_api("GET", f"/games/{gid}/tm/waiting").json()["who"] == ["spain"]
    # not asked: he may play into the window only a card of it he holds, and the panel offers only those
    m = portugal("GET", f"/games/{gid}/tm/engagement/mine", params={"faction": "portugal"}).json()
    assert m["may_play"] == bool(m["cards"]) and set(m["cards"]) <= {"TM-053", "TM-061"}
    # the asked player too: only what he holds and what is in play this turn (Mercenary Militias from Turn 3)
    m = spain("GET", f"/games/{gid}/tm/engagement/mine", params={"faction": "spain"}).json()
    assert m["asked"] and set(m["cards"]) <= {"TM-053"}
    r = admin_api("POST", f"/games/{gid}/tm/engagement", json={"action": "close"}).json()
    assert r["engagement"]["step"] == "done"
    types = [e.action_type for e in db.query(cm.CastleActionLog).filter_by(game_id=gid).order_by(cm.CastleActionLog.id)]
    assert "tm_engage_start" in types and "tm_engage_enter" in types and "tm_engage_end" in types


def test_staying_to_fight_opens_the_battle_at_once():
    """Found 21 November 2026: after "stay and fight" the sequence stood at
    "battle" waiting for nobody; the battle must open at once."""
    frm, to, side, _x = _find("fortified")
    gv = _board(portugal=[(frm, 4, None)], castile=[(to, 3, None)])
    port = Fake(gv)
    st = _walk(port, E.start(port, frm, to, E.picks_of(gv, frm, ["portugal"]), by="t"), {}, stop=("withdraw_ask",))
    assert st["step"] == "withdraw_ask"
    st = E.answer(port, st["waiting"][0], "stay", {})
    assert st["step"].startswith("b_") and port.logged("tm_battle_start")


# ── the private settings (windows.py) ────────────────────────────────────────

def test_by_default_a_window_asks_nobody():
    """The owner's decision of 11 December 2026: every group starts at never."""
    frm, to, side, _x = _find()
    gv = _board(portugal=[(frm, 2, None)], castile=[(side, 3, None)])
    gv.pop("tm_window_cfg")
    port = Fake(gv, dice=[1, 2], hands={"france": ["TM-048"], "spain": ["TM-059"]})
    st = E.start(port, frm, to, E.picks_of(gv, frm, ["portugal"]), by="t")
    assert st["step"] == "intercept"                                       # Spain holds Torrential Rains, but never
    st = E.answer(port, "spain", "intercept", {})
    assert st["step"] != "ambush" and "france" not in (st.get("waiting") or [])


def test_held_asks_only_those_who_hold_a_card_that_fits():
    frm, to, side, _x = _find()
    gv = _board(portugal=[(frm, 2, None)], castile=[(side, 3, None)])
    gv["tm_window_cfg"] = {p: {g: "held" for g in GROUPS} for p in ("muslim", "portugal", "spain", "france")}
    port = Fake(gv, dice=[1, 2], hands={"france": ["TM-048"]})
    st = E.start(port, frm, to, E.picks_of(gv, frm, ["portugal"]), by="t")
    assert st["step"] == "intercept"                                       # nobody holds Torrential Rains: no pause
    st = E.answer(port, "spain", "intercept", {})
    assert st["step"] == "ambush" and st["waiting"] == ["france"]          # only the holder of Ambush


def _rains_for(gv, frm, to, **cfg):
    gv = copy.deepcopy(gv)
    gv["tm_window_cfg"] = cfg
    port = Fake(gv, hands={"spain": ["TM-059"], "muslim": ["TM-059"], "france": ["TM-059"]})
    st = E.start(port, frm, to, E.picks_of(gv, frm, ["portugal"]), by="t")
    return st["waiting"] if st["step"] == "rains" else []


def test_finer_conditions_on_a_window():
    """The owner's examples: only when it goes into a space of mine or my ally's,
    only when Portugal moves, only into Gibraltar, only a formation of more than N."""
    frm, to, side, _x = _find()
    gv = _board(portugal=[(frm, 2, None)], castile=[(to, 1, None)])
    ask = lambda *rules: {"rains": {"mode": "ask", "when": list(rules)}}
    held = lambda *rules: {"rains": {"mode": "held", "when": list(rules)}}
    assert _rains_for(gv, frm, to, muslim=ask({"movers": ["portugal"]})) == ["muslim"]
    assert _rains_for(gv, frm, to, muslim=ask({"movers": ["france"]})) == []
    assert _rains_for(gv, frm, to, muslim=ask({"to": [to]})) == ["muslim"]
    assert _rains_for(gv, frm, to, muslim=ask({"to": ["gibraltar"]})) == []
    # into a space of mine: Castile's space is Spain's, not the Muslim's (nor France's, not allied here)
    assert _rains_for(gv, frm, to, spain=held({"mine": True}), muslim=held({"mine": True})) == ["spain"]
    # more than N units: the formation has 2
    assert _rains_for(gv, frm, to, france=ask({"min_units": 1})) == ["france"]
    assert _rains_for(gv, frm, to, france=ask({"min_units": 2})) == []
    # the parts of one rule hold together; any rule of the list is enough
    assert _rains_for(gv, frm, to, france=ask({"movers": ["portugal"], "min_units": 5})) == []
    assert _rains_for(gv, frm, to, france=ask({"movers": ["portugal"], "min_units": 5}, {"to": [to]})) == ["france"]
    # never stays never, whatever the conditions
    assert _rains_for(gv, frm, to, spain={"rains": {"mode": "never", "when": [{"mine": True}]}}) == []
    # held still needs the card
    gv2 = copy.deepcopy(gv)
    gv2["tm_window_cfg"] = {"portugal": held({"movers": ["portugal"]})}
    port = Fake(gv2, hands={})
    assert E.start(port, frm, to, E.picks_of(gv2, frm, ["portugal"]), by="t")["step"] != "rains"


def test_the_conditions_are_cleaned_and_alerts_name_the_cards_held_at_never():
    from app.castle.games.tm import windows as W
    assert W.clean_rules([{"movers": ["portugal", "x"], "to": ["gibraltar", 3], "mine": "yes", "min_units": "4"}, {}, "x"]) \
        == [{"movers": ["portugal"], "to": ["gibraltar"], "min_units": 4}]
    assert W.stored("ask", []) == "ask" and W.stored("held", [{"mine": True}]) == {"mode": "held", "when": [{"mine": True}]}
    gv = {"tm_window_cfg": {"spain": {"rains": "held", "ambush": {"mode": "never", "when": [{"mine": True}]}}}}
    assert W.config(gv, "spain")["rains"] == "held" and W.config(gv, "spain")["sack"] == "never"
    assert W.conditions(gv, "spain")["ambush"] == [{"mine": True}]
    al = W.alerts(gv, "spain", ["TM-059", "TM-048", "TM-001"])
    assert {a["group"] for a in al} == {"ambush", "cancel"}                 # Rains is held; Ambush fits two groups at never
    assert all("TM-048" in a["cards"] for a in al)
    assert W.alerts(gv, "spain", ["TM-001"]) == []


def test_always_ask_me_and_never():
    frm, to, side, _x = _find()
    gv = _board(portugal=[(frm, 2, None)], castile=[(to, 2, None)])
    gv["tm_window_cfg"] = {"muslim": {"rains": "ask"}, "spain": {"rains": "never"}}
    port = Fake(gv, hands={"spain": ["TM-059"]})
    st = E.start(port, frm, to, E.picks_of(gv, frm, ["portugal"]), by="t")
    assert st["step"] == "rains" and st["waiting"] == ["muslim"]           # Muslim bluffs; Spain holds it but said never


def test_nobody_sees_who_an_open_window_waits_for():
    from app.castle import schemas
    from app.castle.games.tm import windows as W
    st = {"step": "ambush", "waiting": ["france"], "pending": {"card": "ambush"}}
    out = schemas._scrub_game_variables({"tm_engagement": st, "tm_window_cfg": {"france": {}}})
    assert out["tm_engagement"]["waiting"] == [] and out["tm_engagement"]["hidden_wait"]
    assert "tm_window_cfg" not in out
    assert W.public({"step": "avoid", "waiting": ["spain"]})["waiting"] == ["spain"]   # a player's own decision is public


# ── a side no player answers for (21.1, 21.3) ────────────────────────────────

def _navarre(monkeypatch, gv_extra=None):
    real = E.at_war
    monkeypatch.setattr(E, "at_war", lambda g, a, b: {a, b} == {"castile", "navarre"} or real(g, a, b))
    gv = _board(castile=[("fuenterrabia", 3, None)], navarre=[("pamplona", 1, "navarre.reg.2-1")])
    gv.update(gv_extra or {})
    return gv


def test_an_inactive_minor_is_answered_by_the_server(monkeypatch):
    gv = _navarre(monkeypatch)
    port = Fake(gv, dice=[6] * 3 + [1] * 3 + [1] * 10)
    st = E.start(port, "fuenterrabia", "pamplona", E.picks_of(gv, "fuenterrabia", ["castile"]), by="t")
    st = _walk(port, st, {}, stop=("battle",))
    assert None not in (st.get("waiting") or []) and st["step"] == "done"
    # 21.1: four units or fewer, an inactive minor always withdraws into its fortification
    assert port.logged("tm_engage_withdraw")[0]["withdraw"] and not port.logged("tm_battle_result")


def test_independents_defend_and_never_retreat_from_an_open_space():
    """21.8: entering a space with independent units opens the sequence; they hold an
    unfortified space: not eliminated, the attacker retreats."""
    from tests.test_rules_tm_engagement import _board as _b
    frm, to, side, other = _find()
    gv = _b(castile=[(frm, 3, None)])
    gv["tm_markers"] += [{"kind": "unit", "space": to, "ctype": "independent.reg.5-1", "v": 5}]
    gv["tm_rules"] = {"engagement": True}
    assert E.needs_sequence(gv, 1, frm, to, E.picks_of(gv, frm, ["castile"]))
    assert "independent" in E.defenders_in(gv, to, ["castile"])
    port = Fake(gv, dice=[6, 6, 6] + [1] * 30)                      # the attacker wins: 3 hits of 5, none back
    st = _walk(port, E.start(port, frm, to, E.picks_of(gv, frm, ["castile"]), by="t"), {}, stop=("battle",))
    assert port.logged("tm_battle_independents_hold")
    assert "castile" not in E.land_at(port._gv, to) and "independent" in E.land_at(port._gv, to)


def test_an_allied_minor_is_answered_by_its_ally(monkeypatch):
    gv = _navarre(monkeypatch, {"tm_minors": {"navarre": {"control": "france"}}})
    port = Fake(gv, dice=[6] * 3 + [1] * 3 + [1] * 10)
    st = E.start(port, "fuenterrabia", "pamplona", E.picks_of(gv, "fuenterrabia", ["castile"]), by="t")
    asked = []
    for _ in range(30):
        if st["step"] == "done" or not st.get("waiting"):
            break
        p = st["waiting"][0]
        key = (st.get("pending") or {}).get("ask") or st["step"]
        if key in ("avoid", "withdraw"):
            asked.append((key, p))
        v = DEFAULT.get(key, ("pass", {}))
        action, data = v(st) if callable(v) else v
        st = E.answer(port, p, action, data)
    assert asked and all(p == "france" for _k, p in asked)


def test_aragon_fights_the_beltranejos_and_castile_the_catalans():
    """One Spain (the owner's ruling, 24 November 2026): both Spanish powers are at war with both factions."""
    a, x = None, None
    gv = _board(aragon=[("zaragoza", 2, "aragon.inf.1")], beltranejos=[("tudela", 1, "beltranejos.inf.2")])
    assert E.needs_sequence(gv, 1, "zaragoza", "tudela", E.picks_of(gv, "zaragoza", ["aragon"]))
    assert E.at_war(gv, "castile", "catalonia")


def test_a_formation_that_lost_earlier_in_the_impulse_avoids_battle_without_a_roll():
    """13.3 exception (PR 9c): every unit already lost a field battle in this impulse."""
    from app.castle.games.tm import impulses as I
    frm, to, side, other = _find()
    gv = _board(portugal=[(frm, 2, None)], castile=[(to, 2, None)])
    st0, _ = I.note(None, 1, "portugal", "ops", set(), card="A", cp=3)
    gv["tm_impulse"] = I.mark_lost(st0, 1, to, ["castile"], 2)
    port = Fake(gv, dice=[])                                       # no die may be rolled
    st = _walk(port, E.start(port, frm, to, E.picks_of(gv, frm, ["portugal"]), by="t"), {}, stop=("avoid",))
    dest = st["pending"]["destinations"][0]
    st = E.answer(port, "spain", "avoid", {"to": dest})
    log = port.logged("tm_engage_avoid")[-1]
    assert log["automatic"] and log["success"]
    assert E.n_units(E.land_at(port._gv, dest)["castile"]["units"]) == 2


def test_a_split_the_counters_cannot_make_is_refused_before_the_sequence_opens():
    """5.3: 2 off a single 4-counter, when not even making change elsewhere can do
    it (each 1 alone in a stack of 1, each 2 alone in a stack of 2). Refused to
    the mover when the move starts; before, it failed when the units entered, and
    the player declining the interception could not answer (only the moderator)."""
    frm, to, side, far = _find()
    gv = _board(castile=[(side, 3, None)])
    gv["tm_markers"].append({"kind": "unit", "space": frm, "ctype": "portugal.inf.4", "v": 4, "face": "R"})
    others = [s for s in sorted(D["spaces"]) if s not in (frm, to, side, far)]
    for ct, n in (("portugal.inf.1", 10), ("portugal.inf.2", 4)):
        gv["tm_markers"] += [{"kind": "unit", "space": others.pop(0), "ctype": ct, "v": int(ct[-1]), "face": "R"} for _ in range(n)]
    picks = [dict(p, n=2) if p.get("cls") else p for p in E.picks_of(gv, frm, ["portugal"])]
    port = Fake(gv)
    with pytest.raises(E.Refused) as e:
        E.start(port, frm, to, picks, by="t")
    assert "no counters left to split 2 off 4" in str(e.value)
    assert not E.state(port._gv)                                          # nothing left open
    whole = E.picks_of(gv, frm, ["portugal"])
    st = E.start(Fake(gv), frm, to, whole, by="t")                        # the whole stack goes
    assert st["step"] == "rains"


def _castile(gv, sid, ct, n, face="R"):
    gv["tm_markers"] += [{"kind": "unit", "space": sid, "ctype": ct, "v": int(ct.rsplit(".", 1)[1]), "face": face}
                         for _ in range(n)]


def _totals(gv, cls="castile|inf|R"):
    from app.castle.games.tm import spring as SP
    out = {}
    for m in gv["tm_markers"]:
        if m.get("kind") == "unit" and SP._cls(m) == cls:
            out[m["space"]] = out.get(m["space"], 0) + m["v"]
    return out


def test_a_loss_makes_change_with_the_stacks_elsewhere():
    """5.3: one loss from a single 4-counter, with every 1 and 2 of Castile in
    other stacks: change is made with them (a 2+1+1 becomes a 4), every other
    stack keeps its total. Before, the loss was refused and the battle stuck."""
    gv = _board()
    _castile(gv, "toledo", "castile.inf.4", 1)
    _castile(gv, "burgos", "castile.inf.2", 6)
    _castile(gv, "avila", "castile.inf.1", 14)
    before = _totals(gv)
    gv2, _extra = E.remove_units(gv, "toledo", [{"cls": "castile|inf|R", "n": 1}])
    after = _totals(gv2)
    assert after["toledo"] == 3 and after["burgos"] == before["burgos"] and after["avila"] == before["avila"]
    from collections import Counter
    used = Counter(m["ctype"] for m in gv2["tm_markers"] if (m.get("ctype") or "").startswith("castile.inf"))
    assert all(used[ct] <= n for ct, n in {"castile.inf.1": 14, "castile.inf.2": 6, "castile.inf.4": 3, "castile.inf.6": 2}.items())


def test_a_loss_the_counters_cannot_show_costs_more_units():
    """5.3: "If, after freeing up small denomination units wherever possible across
    the board, a power still has an insufficient number of small denomination units
    to properly 'make change' to satisfy a Combat or Event card result, that power
    loses additional units from the space where the combat or event is occurring
    until a number is reached that can be represented with the available counters."
    Fourteen stacks of 1 hold every 1, so a 6 that loses one cannot be a 5: it is a 4.
    (Until 16 Dec 2026 the loss was made with a counter beyond the pool.)"""
    from app.castle.games.tm import spring as SP
    gv = _board()
    _castile(gv, "toledo", "castile.inf.6", 1)
    ones = [s for s in sorted(D["spaces"]) if s != "toledo"][:14]
    for sid in ones:
        _castile(gv, sid, "castile.inf.1", 1)
    assert SP._remake_anywhere(gv["tm_markers"], "castile|inf|R", "toledo", 5) is None
    gv2, short = E.remove_units(gv, "toledo", [{"cls": "castile|inf|R", "n": 1}])
    assert _totals(gv2)["toledo"] == 4 and short == [{"cls": "castile|inf|R", "n": 1}]
    assert all(_totals(gv2)[s] == 1 for s in ones)
    assert not SP.overdrawn(gv2["tm_markers"])


def test_the_combat_cards_are_asked_by_default_and_an_old_setting_counts_for_nothing():
    """12 Dec 2026: Combat cards are not response cards; both sides are asked by default.
    A "never" stored under the old group name "combat" counts for nothing."""
    from app.castle.games.tm import windows as W
    assert "combat" not in W.GROUPS and "combat" in W.ALWAYS
    gv = {"tm_window_cfg": {"spain": {"combat": "never"}}}
    assert "combat" not in W.config(gv, "spain")
    for step in ("b_catt", "b_cdef", "a_catt", "a_cdef", "n_catt", "n_cdef"):
        assert W.wants(gv, {"step": step}, "spain", lambda p, c: False)
        assert W.wants({}, {"step": step}, "france", lambda p, c: False)
    assert W.alerts({}, "spain", ["TM-042", "TM-043", "TM-044", "TM-045", "TM-046"]) == []


def test_combat_cards_management_modes_and_conditions():
    """The moderator's request of 17 Dec 2026: ask (default), held, never, and conditions
    on the side and on the Combat cards held."""
    from app.castle.games.tm import windows as W
    cfg = lambda v: {"tm_window_cfg": {"spain": {W.COMBAT_GROUP: v}}}
    none = lambda p, c: False
    h043 = lambda p, c: c == "TM-043"
    att, dfn = {"step": "b_catt", "mover": "spain"}, {"step": "b_cdef", "mover": "france"}
    assert not W.wants(cfg("never"), att, "spain", h043)
    assert W.wants(cfg("ask"), att, "spain", none)
    assert not W.wants(cfg("held"), att, "spain", none) and W.wants(cfg("held"), att, "spain", h043)
    # TM-044 is a defender's card: holding it alone does not ask the attacker
    assert not W.wants(cfg("held"), att, "spain", lambda p, c: c == "TM-044")
    assert W.wants(cfg("held"), dfn, "spain", lambda p, c: c == "TM-044")
    # only when I defend
    d = cfg(W.stored("ask", [{"side": "def"}]))
    assert not W.wants(d, att, "spain", none) and W.wants(d, dfn, "spain", none)
    # only when I hold TM-043
    c = cfg(W.stored("ask", [{"cards": ["TM-043", "TM-999"]}]))
    assert W._raw(c, "spain")[W.COMBAT_GROUP]["when"] == [{"cards": ["TM-043"]}]
    assert not W.wants(c, att, "spain", lambda p, x: x == "TM-042") and W.wants(c, att, "spain", h043)
    # any rule is enough: when I defend, or when I hold TM-043
    either = cfg(W.stored("ask", [{"side": "def"}, {"cards": ["TM-043"]}]))
    assert W.wants(either, dfn, "spain", none) and W.wants(either, att, "spain", h043)
    assert not W.wants(either, att, "spain", none)
    # the empty hand still skips the pause whatever the mode
    assert not W.wants(cfg("ask"), att, "spain", none, lambda p: False)
    assert W.combat_entry({}, "spain") == ("ask", [])


def test_no_combat_card_pause_for_an_empty_hand_or_only_the_home_card():
    """12 Dec 2026: the Combat card window skips a player with no card, or only their Home Card."""
    from app.castle.games.tm import windows as W
    hands = {"spain": [], "france": ["TM-903"], "portugal": ["TM-510"]}
    has = lambda p: any(c != "TM-903" for c in hands[p])
    st = {"step": "b_cdef", "waiting": ["spain", "france", "portugal"]}
    assert W.screen({}, st, lambda p, c: False, has) == ["portugal"]       # any other card: asked, combat or not
    assert W.screen({}, st, lambda p, c: False) == ["spain", "france", "portugal"]


def test_the_db_port_tells_an_empty_or_home_only_hand(new_game, db):
    from app.castle import models as cm
    from app.castle.games.tm.engagement_db import DbPort
    g = new_game("tm")
    game = db.query(cm.CastleGame).get(g["id"])
    port = DbPort(db, game, None, "t")
    held = [i for i in port._hand("spain")]
    if not any(not i.card.is_home_card for i in held):
        pytest.skip("no card dealt in this set-up")
    assert port.has_cards("spain")
    for i in held:
        if not i.card.is_home_card:
            i.state, i.held_by_player_id = "discarded", None
    db.flush()
    assert not port.has_cards("spain")


def test_a_player_set_to_never_may_still_play_into_an_open_window():
    """The owner's ruling of 14 Dec 2026: never means CASTLE does not wait for him; if he is
    watching while the window waits for someone else, he may still play his card. He may
    not pass in it (nobody waits for him), and a window nobody else wanted is not opened."""
    frm, to, side, _x = _find()
    gv = _board(portugal=[(frm, 2, None)], castile=[(to, 2, None)])
    gv["tm_window_cfg"] = {"muslim": {"rains": "ask"}, "spain": {"rains": "never"}}
    port = Fake(gv, hands={"spain": ["TM-059"]})
    st = E.start(port, frm, to, E.picks_of(gv, frm, ["portugal"]), by="t")
    assert st["step"] == "rains" and st["waiting"] == ["muslim"]
    with pytest.raises(E.Refused):
        E.answer(port, "spain", "pass", {})
    st = E.answer(port, "spain", "card", {})
    assert port.logged("tm_engage_card")[0]["player"] == "spain" and st["step"] != "rains"
    with pytest.raises(E.Refused):
        E.answer(port, "portugal", "card", {})                             # the mover: not his window


def test_the_avoid_question_offers_the_walls_in_the_same_panel():
    """A table, 30 December: four Catalans in Barcelona, and "Stay and fight" was the way to take refuge."""
    from app.castle.schemas import _scrub_game_variables
    frm = E.neighbours("barcelona", passes=False)[0]

    def asked(n, dice=()):
        gv = _board(castile=[(frm, 6, None)], catalonia=[("barcelona", n, "catalonia.inf.1")])
        port = Fake(gv, dice=list(dice))
        return port, _walk(port, E.start(port, frm, "barcelona", E.picks_of(gv, frm, ["castile"]), by="t"), {}, stop=("avoid",))

    port, st = asked(4)
    assert st["step"] == "avoid" and st["waiting"] == ["france"]
    assert E.refuge(port.gv(), st) == {"units": 4, "now": True}
    assert _scrub_game_variables(port.gv())["tm_engagement"]["refuge"] == {"units": 4, "now": True}
    assert "refuge" not in port.gv()["tm_engagement"]                     # worked out for the page, never stored
    st = E.answer(port, "france", "withdraw", {})
    assert st["step"] == "done" and port._gv["tm_sieges"]["barcelona"]["besieger"] == "spain"
    assert [x["tried"] for x in port.logged("tm_engage_avoid")] == [False] and port.logged("tm_engage_withdraw")[0]["withdraw"]

    port, st = asked(4)
    # his order for the next time says the opposite: what he clicks now is what counts
    from app.castle.games.tm import orders as OR
    port._gv = OR.save(dict(port._gv), "france", {"withdraw": {"v": "withdraw", "scope": "next"}})
    assert in_battle(E.answer(port, "france", "stay", {}))

    # an attempt that fails still leaves the walls (13.1 step 7)
    port, st = asked(4, dice=[1, 2])
    st = _walk(port, E.answer(port, "france", "avoid", {"to": "vic"}), {}, stop=("withdraw_ask",))
    assert st["step"] == "withdraw_ask" and st["waiting"] == ["france"]

    # and so does one in which only some of them leave: those who stay (the owner, 30 December)
    some = [{"cls": "catalonia|inf|R", "n": 2}]
    for dice, here in (([6, 5], 2), ([1, 2], 4)):                           # they go; they do not
        port, st = asked(4, dice=dice)
        st = _walk(port, E.answer(port, "france", "avoid", {"to": "vic", "picks": some}), {}, stop=("withdraw_ask",))
        assert st["step"] == "withdraw_ask" and st["waiting"] == ["france"] and st["pending"]["units"] == here
        assert E.answer(port, "france", "withdraw", {})["step"] == "done" and port._gv["tm_sieges"]["barcelona"]["besieger"] == "spain"
    # six were too many: once two leave, the four left may
    port, st = asked(6, dice=[6, 5])
    st = _walk(port, E.answer(port, "france", "avoid", {"to": "vic", "picks": some}), {}, stop=("withdraw_ask",))
    assert st["step"] == "withdraw_ask" and st["pending"]["units"] == 4

    port, st = asked(5)                                                     # five: too many
    assert E.refuge(port.gv(), st) == {"units": 5, "now": False}
    with pytest.raises(E.Refused):
        E.answer(port, "france", "withdraw", {})


def test_an_open_space_offers_no_walls():
    frm, to, side, _x = _find()
    gv = _board(portugal=[(frm, 2, None)], castile=[(to, 1, None)])
    port = Fake(gv)
    st = _walk(port, E.start(port, frm, to, E.picks_of(gv, frm, ["portugal"]), by="t"), {}, stop=("avoid",))
    assert st["step"] == "avoid" and E.refuge(gv, st) is None
