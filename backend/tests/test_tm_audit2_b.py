"""TM: the second audit (26 Dec 2026), part B: the world after the Nasrid surrender (22.1), the
Naples of the Death of Ferrante (21.7) and the displacements (12.5). One case for each correction."""
import copy

import pytest

from app.castle import deck_engine as de
from app.castle import models as cm
from app.castle.games.tm import actions as A
from app.castle.games.tm import diplomacy as DIP
from app.castle.games.tm import engagement as E
from app.castle.games.tm import events as EV
from app.castle.games.tm import minors as MN
from app.castle.games.tm import winter as W
from tests.test_rules_tm_engagement import D
from tests.test_rules_tm_events import FakeEv, FakeHands, _gv, _own, _play
from tests.test_tm_headlines_tradeoff import _revealed_at_rank_4
from tests.test_tm_play_a import _api, _game, _get, _n


def _unit(space, ctype, face="R", v=1):
    return dict({"kind": "unit", "space": space, "ctype": ctype, "v": v}, **({"face": face} if ".inf." in ctype else {}))


def _at(gv, sid):
    return sorted((m.get("ctype") or m.get("id"), m.get("v")) for m in gv["tm_markers"]
                  if m.get("space") == sid and m.get("kind") in ("unit", "leader"))


# ── 21.7, the Death of Ferrante of Naples ────────────────────────────────────

@pytest.mark.parametrize("ctrl", ["ally", "castile", "aragon", "spain"])
def test_sim1_the_regulars_of_a_spanish_naples_are_aragonese(ctrl):
    gv = _gv()
    if ctrl == "ally":
        gv["tm_minors"] = {"naples": {"control": "aragon"}}
        for s in ("naples", "otranto"):
            _own(gv, s, "aragon")
    else:
        gv["tm_markers"].append({"kind": "control", "space": "naples", "power": ctrl, "shape": "square"})
    port = FakeEv(gv)
    _play(port, "TM-034", "spain")
    assert _at(port._gv, "naples") == [("aragon.inf.1", 1)] * 2
    assert all(m["ctype"] in D["catalog"] for m in port._gv["tm_markers"] if m.get("kind") == "unit")


def _ghosts(db, gid, **ctrl):
    game = _get(db, gid)
    gv = copy.deepcopy(game.game_variables)
    gv["naples_dissolved"] = True
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("space") != "naples"
                        and not str(m.get("ctype") or "").startswith("naples.")]
    for s, p in ctrl.items():
        de._tm_set_control(gv["tm_markers"], de._tm_board_def(), s, p)
    gv["tm_markers"] += [_unit("naples", "spain.inf.1")] * 2
    game.game_variables = gv
    db.commit()


def test_sim1_a_game_in_progress_gets_real_counters_at_its_next_write(new_game, admin_api, db):
    gid = _game(new_game, admin_api, db)
    _ghosts(db, gid, naples="aragon")
    assert admin_api("POST", f"/games/{gid}/message", json={"message": "x"}).status_code < 500
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_note": 1}})
    gv = _get(db, gid).game_variables
    assert not de.tm_ghost_counters(gv) and _n(gv, "naples", "aragon") == 2


def test_sim1_and_when_the_server_starts(new_game, admin_api, db):
    from app.castle import setup_repair as R
    gid, other = _game(new_game, admin_api, db), _game(new_game, admin_api, db)
    _ghosts(db, gid, naples="aragon")
    assert R.backfill_tm_counters(db) == [gid] and other
    assert _n(_get(db, gid).game_variables, "naples", "aragon") == 2
    assert R.backfill_tm_counters(db) == []


def test_sim1_they_leave_a_naples_that_somebody_took(new_game, admin_api, db):
    gid = _game(new_game, admin_api, db, _unit("naples", "france.inf.4", v=4))
    _ghosts(db, gid, naples="france", atella="aragon")
    game = _get(db, gid)
    game.game_variables = dict(game.game_variables, tm_markers=game.game_variables["tm_markers"] + [_unit("naples", "france.inf.4", v=4)])
    before = sum(m["v"] for m in game.game_variables["tm_markers"] if str(m.get("ctype")).startswith("aragon.inf"))
    de.tm_real_counters(db, game)
    db.commit()
    gv = _get(db, gid).game_variables
    assert _n(gv, "naples", "aragon") == 0 and _n(gv, "naples", "france") == 4
    assert sum(m["v"] for m in gv["tm_markers"] if str(m.get("ctype")).startswith("aragon.inf")) == before + 2


def test_regc2_nobody_is_displaced_to_a_space_of_the_kingdom():
    gv = _gv(france=[("cerignola", 3, "france.inf.1")])
    gv["tm_minors"] = {"naples": {"control": "france"}}
    for s, x in D["spaces"].items():
        if x.get("home") == "naples":
            _own(gv, s, "france")
    port = FakeEv(gv)
    _play(port, "TM-034", "spain")
    gv = port._gv
    assert not _n(gv, "atella", "france")
    kingdom = {s for s, x in D["spaces"].items() if x.get("home") == "naples"} - {"naples", "otranto"}
    for a in gv.get("tm_place_asks") or []:
        assert not kingdom & set(a.get("options") or a.get("spaces") or [])


@pytest.mark.parametrize("ctrl,n", [("papacy", 0), (None, 2)])
def test_ev2_16_a_papal_otranto_gets_no_independents(ctrl, n):
    gv = _gv()
    if ctrl:
        gv["tm_markers"].append({"kind": "control", "space": "otranto", "power": ctrl, "shape": "triangle"})
    port = FakeEv(gv)
    _play(port, "TM-034")
    assert len([m for m in port._gv["tm_markers"] if m.get("space") == "otranto" and m.get("ctype") == "independent.reg.2-1"]) == n


# ── 21.7, the dissolved Naples is no minor power ─────────────────────────────

def _dissolved(**extra):
    """Turn 5: the Winter of an older version had unmarked it as resolved."""
    gv = _gv()
    gv.update(naples_dissolved=True, tm_minors={"naples": {"infl": {p: 0 for p in EV.PLAYERS}, "resolved": False,
                                                           "control": None, "dissolved": True}}, **extra)
    return gv


def test_rulb1_a_dissolved_naples_is_nobodys_target():
    gv = _dissolved()
    assert not [o for f in EV.PLAYERS for o in DIP.event_dow_options(gv, 1, f) if o["target"] == "naples"]
    assert not [o for f in EV.PLAYERS for o in DIP.event_dow_options(gv, 5, f) if o["target"] == "naples"]
    port = FakeEv(gv, dice=[6] * 8)
    port._turn = 5
    assert EV.check(port, "naples", "all", None) is None and EV.check(port, "naples", "event", "portugal") is None
    assert "naples" not in EV._checkable(port._gv, MN.MINORS)
    assert not EV._infl_move_opts(port._gv, ("naples",))
    gv["tm_minors"]["naples"]["resolved"] = True
    W.reset_resolved_minors(gv["tm_minors"])
    assert gv["tm_minors"]["naples"]["resolved"]                           # the Winter leaves it alone too


def _values(form):
    return [o["value"] for f in (form or {}).get("form", form or {}).get("fields", []) for o in f.get("options") or []]


@pytest.mark.parametrize("nid,player,first", [
    ("TM-073", "portugal", {"option": "infl"}), ("TM-067", "portugal", {"option": "infl"}), ("TM-079", "muslim", None),
    ("TM-124", "france", None), ("TM-002", "muslim", {"option": "units"}), ("TM-128", "france", {"option": "reduce"})])
def test_ev4_6_no_card_offers_it(nid, player, first):
    gv = _dissolved()
    gv["tm_minors"]["naples"]["infl"]["spain"] = 2                         # as an older version may have left it
    port = FakeEv(gv, dice=[3] * 12)
    p = _play(port, nid, player)
    if first:
        assert _values(p)
        p = EV.answer(port, p.get("asks") or p.get("who") or player, first)
    assert p and _values(p)
    assert not [v for v in _values(p) if "naples" in str(v).split("|")]


def test_rula11_the_fourth_place_moves_only_markers_on_the_table(new_game, admin_api, player_api, db):
    gv = _dissolved(nasrids_surrender=True)
    gv["tm_minors"].update(venice={"banned": ["spain"]}, florence={"resolved": True})
    why = lambda m, p: MN.marker_problem(gv, m, p, D["powers"])
    assert why("naples", "france") and why("venice", "spain") and why("florence", "france") and why("genoa", "muslim")
    assert why("venice", "france") is None and why("genoa", "france") is None
    gid = new_game("tm")["id"]
    _revealed_at_rank_4(db, gid, "muslim")
    game = _get(db, gid)
    game.game_variables = dict(game.game_variables, tm_minors={"venice": {"banned": ["spain"]}})
    db.commit()
    move = lambda who: _api(player_api, "muslim")("POST", f"/games/{gid}/tm/headlines/pick-minor-power", ok=False,
                                                  json={"minor_power": "venice", "player": who, "delta": 1})
    r = move("spain")
    assert r.status_code == 400 and "no influence marker" in r.text        # and the move is not spent
    assert move("france").status_code == 200
