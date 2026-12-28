"""IE: what the players of whole games found in the war, the naval battles and the Great War
(December 2026), one test or more a finding. The numbers are the findings' own (W: the war's
list, P: the page's)."""
import copy

import pytest

from app.castle import deck_engine as de
from app.castle import ie_tracks as T
from app.castle import models as cm
from app.castle.games.ie import gw as G
from app.castle.games.ie import gw_db as GWDB
from app.castle.games.ie import relations as R
from app.castle.games.ie import sequence as S
from app.castle.games.ie import victory as V
from app.castle.games.ie import wait_who as WW
from app.castle.games.ie import war_db as WDB
from app.castle.games.ie import war_left as WL
from app.castle.games.ie import war_moves as WM

from . import test_ie_gw as GWT
from .test_ie_war import _ended, _eng, _ms, _occ
from .test_ie_war_leftovers import (_answer, _battle, _catalogue_back, _declare, _gw_players, _rig,  # noqa: F401
                                    _verdun)
from .test_ie_war_moves import (_act, _at, _edit, _gv, _journal, _markers, _move, _pl, _players,  # noqa: F401
                                _resolve_battle, _set, _targets, _t, _war, _war_game)

ENF = {"war": "enforce", "order": "enforce", "move": "enforce"}


def _seq(db, gid, fn):
    """fn changes a copy of ie_seq; stored."""
    st = copy.deepcopy(_gv(db, gid)["ie_seq"])
    fn(st)
    _set(db, gid, ie_seq=st)


def _side(db, gid, attacker=("germany",), defender=("france", "uk"), **war):
    def fn(st):
        st["war"].update(sides={"attacker": list(attacker), "defender": list(defender)}, **war)
    _seq(db, gid, fn)


def _naval(api, gid, f, ok=True, **a):
    return api("POST", f"/games/{gid}/ie/naval-battle/answer", params={"faction": f}, json=a, ok=ok)


def _nb(db, gid):
    return _gv(db, gid).get("ie_naval")


# ── W1: a war that ends in a land battle goes on to its peace (15.5, 16.0) ───

def test_a_war_that_ends_in_a_battle_goes_on_to_its_peace(new_game, admin_api, db, monkeypatch):
    gid = _war_game(new_game, admin_api, db, attacker="germany", defender="france", rules=ENF)
    _edit(db, gid, add=[{"type": "germany_army_3", "space": "picardy"}, {"type": "germany_army_4", "space": "picardy"}],
          drop=lambda m: m["space"] == "paris" and m["type"] == "france_ec")
    _seq(db, gid, lambda st: st["war"].update(primary={"attacker": "germany", "defender": "france"}, cards={}, asked={}))
    _rig(monkeypatch, [6, 1, 1, 1, 1, 1, 1, 1])
    _act(_pl("germany"), gid, "germany", "war_battle", **{"from": "picardy", "to": "paris"})
    _resolve_battle(admin_api, gid, db)
    assert _gv(db, gid)["ie_last_battle"]["result"]["victor"] == "att"
    assert _war(db, gid)["stage"] in ("peace", "over")                  # never stuck at "ended"


def test_the_impulse_does_not_end_while_its_war_is_under_way(new_game, admin_api, db):
    gid = _war_game(new_game, admin_api, db, rules=ENF)
    r = _act(_pl("germany"), gid, "germany", "end_impulse", ok=False)
    assert r.status_code == 400 and "war is under way" in r.json()["detail"]
    admin_api("POST", f"/games/{gid}/ie/seq/switch", json={"rules": {"order": "warn"}})
    _act(_pl("germany"), gid, "germany", "end_impulse")                 # "warn": as before, noted


# ── W2: the Great War's turn is ended by its Winter Step only (27.7) ─────────

def test_in_the_great_war_an_empty_hand_is_no_pass_and_no_player_advances_the_turn(new_game, admin_api, db):
    gid = GWT._to_maneuver(new_game, admin_api, db)
    g = db.get(cm.CastleGame, gid)
    uk = next(p for p in g.players if p.faction == "uk")
    db.query(cm.CastleGameCardInstance).filter_by(game_id=gid, held_by_player_id=uk.id, state="in_hand",
                                                  deck_type="main").update({"state": "discarded"})
    db.query(cm.CastleGameCardInstance).filter_by(game_id=gid, held_by_player_id=uk.id, state="in_hand",
                                                  deck_type="gw").update({"state": "discarded"})
    uk.passed_current_turn = False
    db.flush()
    de._auto_pass_if_hand_empty(db, g, uk, g.current_turn, None, "t")
    assert not uk.passed_current_turn
    for p in g.players:
        p.passed_current_turn = True
    db.commit()
    r = _pl("uk")("POST", f"/games/{gid}/advance-turn", ok=False)
    assert r.status_code == 400 and "Winter Step" in r.json()["detail"]
    assert (_gv(db, gid).get("war_turn") or 0) == 0


# ── W3, W4: a trench space attacked (28.1.1, 28.1.4) ─────────────────────────

def _champagne(db, gid):
    """The defenders of the Verdun example all at full strength: some of them survive."""
    _edit(db, gid, add=[{"type": "france_army_7", "space": "champagne"}])


def _fight(db, gid, monkeypatch, dice=(5, 2)):
    _rig(monkeypatch, list(dice))
    ge, fr = _pl("germany"), _pl("france")
    _act(ge, gid, "germany", "war_battle", **{"from": "belgium", "to": "champagne"})
    _declare(ge, gid, "germany", extra=3)
    _declare(fr, gid, "france")
    for _ in range(8):
        b = _gv(db, gid).get("ie_battle")
        if not b:
            return
        who = "germany" if b["step"] in ("recoil", "loss_att", "advance") else "france"
        assert b["step"] != "retreat", "no retreat in a trench battle's first success"
        _answer(_pl(who), gid, who)
    raise AssertionError("the battle did not end")


def test_a_trench_space_won_the_defender_stays_with_its_fort_and_a_marker(new_game, admin_api, db, monkeypatch):
    gid = _verdun(new_game, admin_api, db)
    _champagne(db, gid)
    _edit(db, gid, add=[{"type": "fort", "space": "champagne", "face": 1}, {"type": "france_stability", "space": "pd.france.stability.6"}],
          drop=lambda m: m["type"] == "france_stability" or (m["type"] == "fort" and m["space"] == "champagne"))
    _fight(db, gid, monkeypatch, dice=(6, 1))
    assert _gv(db, gid)["ie_last_battle"]["result"]["decisive"]
    here = [m for m in _markers(db, gid) if m["space"] == "champagne"]
    types = [m["type"] for m in here]
    assert any(t.startswith("france_army") for t in types) and any(t.startswith("germany_army") for t in types)
    assert "fort" in types and "germany_occupied" not in types
    assert next(m for m in here if m["type"] == "fort")["face"] == 0      # 28.2: one level less after the battle
    assert [m["face"] for m in here if m["type"] == "trench_battle"] == [G.TRENCH_STATES.index("attacker")]
    w = _war(db, gid)
    assert not (w.get("impulse") or {}).get("extra")                    # 28.1.4: no 18.8
    text = _journal(db, gid, "ie_war_battle")[-1].action_data["text"]
    assert "28.1.1" in text and "28.1.4" in text
    line = _journal(db, gid, "ie_gw_trench")[-1].action_data["text"]    # W4: nothing to apply twice
    assert "CASTLE adds the attacker's extra loss" in line and "by hand" not in line


def test_the_trench_states_shift_and_the_loser_retreats_when_the_winner_had_the_advantage():
    ms = [{"kind": "piece", "type": "germany_army_1", "space": "belgium"},
          {"kind": "piece", "type": "france_army_3", "space": "champagne"}]
    gv = {"great_war": True, "war_turn": 2, S.AUTO_KEY: list(S.AUTO), "ie_markers": ms,
          "ie_seq": dict(S.fresh(1, "action"), war={"kind": "gw", "stage": "maneuver"},
                         gw={"sides": {"ta": ["germany"], "te": ["france"]}})}
    st = {"att": "belgium", "dfn": "champagne", "attacker": "germany", "def_powers": ["france"], "step": "retreat"}
    mark = lambda s: {"kind": "piece", "type": "trench_battle", "space": "champagne", "face": G.TRENCH_STATES.index(s)}  # noqa: E731
    after = lambda s: WL.trench_won(dict(gv, ie_markers=ms + ([mark(s)] if s else [])), st)  # noqa: E731
    assert after(None)["trench_hold"] == "attacker" and after(None)["step"] == "advance"
    assert after("defender")["trench_hold"] == "deadlock" and after("deadlock")["trench_hold"] == "attacker"
    assert after("attacker") is st                                      # the advantage already: a normal retreat
    # France attacks the Germans in its own Champagne: the Defender's side of the marker, its fort stands
    fr = dict(st, att="paris", attacker="france", def_powers=["germany"])
    ms2 = ms + [{"kind": "piece", "type": "germany_army_2", "space": "champagne"}]
    out = WL.trench_won(dict(gv, ie_markers=ms2 + [mark("defender")]), fr)
    assert out["keep_fort"] and out["step"] == "retreat"
    # the main defense force eliminated: a normal victory (28.1.4)
    assert "trench_hold" not in WL.trench_won(dict(gv, ie_markers=ms[:1]), st)
    # without "gw" in ie_auto nothing changes
    assert WL.trench_won(dict(gv, **{S.AUTO_KEY: []}), st) is st


def test_both_sides_in_one_space_are_told_apart():
    ms = [{"kind": "piece", "type": t, "space": "champagne"} for t in ("germany_army_1", "france_army_3", "fort")]
    gv = {"great_war": True, "war_turn": 2, "ie_markers": ms,
          "ie_seq": dict(S.fresh(1, "action"), war={"kind": "gw", "stage": "maneuver"},
                         gw={"sides": {"ta": ["germany"], "te": ["france"]}})}
    assert WL.mixed(gv, "france", "paris", "champagne") == {"not_def": ["france"], "own_fort": True}
    assert WL.mixed(gv, "germany", "belgium", "champagne") == {"not_def": ["germany"]}
    st = {"att": "paris", "dfn": "champagne", "not_def": ["france"]}
    assert [u["type"] for u in de._ie_force(T.board(), ms, st, "def")] == ["germany_army_1"]


# ── W5: stability in the Great War (30.0) ────────────────────────────────────

def _stab(db, gid, p):
    return int(next(m for m in _markers(db, gid) if m["type"] == f"{p}_stability")["space"].rsplit(".", 1)[1])


def _baseline(db, gid):
    """The example's keys lost so far (Picardy, Alsace-Lorraine) were counted already."""
    def fn(st):
        g = db.get(cm.CastleGame, gid)
        st["gw"]["keys_lost"] = GWDB._keys_lost(g, st["gw"]["keys"])
    _seq(db, gid, fn)


@pytest.mark.parametrize("auto", [None, ["end", "move"]])
def test_a_key_lost_and_retaken_changes_the_stability(new_game, admin_api, db, auto):
    gid = _verdun(new_game, admin_api, db)
    if auto is not None:
        _set(db, gid, ie_auto=auto)
    g = db.get(cm.CastleGame, gid)
    before = _stab(db, gid, "france")
    g = db.get(cm.CastleGame, gid)
    gw = copy.deepcopy(GWDB.state(g))
    assert "brittany" in gw["keys"]["france"] and "champagne" in gw["keys"]["france"]
    _edit(db, gid, add=[{"type": "germany_occupied", "space": "brittany"}])
    g = db.get(cm.CastleGame, gid)
    gw["keys_lost"] = {p: [k for k in v if k != "brittany"] for p, v in GWDB._keys_lost(g, gw["keys"]).items()}
    lines = GWDB._key_stability(db, g, gw)
    db.commit()
    assert len(lines) == 1 and "Brittany lost" in lines[0] and "30.0" in lines[0]
    if auto is None:
        assert _stab(db, gid, "france") == before - 1
        _edit(db, gid, drop=lambda m: m["type"] == "germany_occupied" and m["space"] == "brittany")
        lines = GWDB._key_stability(db, db.get(cm.CastleGame, gid), gw)
        db.commit()
        assert "recaptured" in lines[0] and _stab(db, gid, "france") == before
    else:
        assert "by hand" in lines[0] and _stab(db, gid, "france") == before


def test_a_decisive_defeat_of_two_armies_costs_the_lead_power_a_stability(new_game, admin_api, db, monkeypatch):
    gid = _verdun(new_game, admin_api, db)
    _champagne(db, gid)
    _baseline(db, gid)
    before = _stab(db, gid, "france")
    _fight(db, gid, monkeypatch)
    assert _stab(db, gid, "france") == before - 1
    g = db.get(cm.CastleGame, gid)
    one = {"result": {"decisive": True, "victor": "att"}, "strength": {"att": 3, "def": 1}, "main_defender": "france",
           "attacker": "germany"}
    assert GWDB.battle_stability(db, g, one) == []                       # one army: no loss
    n = {"result": None, "dn": {"france": 1}}
    lines = GWDB.battle_stability(db, g, n, naval=True)                  # no dreadnought on the map now: one lost
    assert "a dreadnought lost" in lines[0]
    db.commit()


def test_a_great_war_under_way_starts_from_the_keys_it_finds(new_game, admin_api, db):
    gid = _verdun(new_game, admin_api, db)
    gw = copy.deepcopy(GWDB.state(db.get(cm.CastleGame, gid)))
    gw.pop("keys")
    gw.pop("keys_lost")
    assert GWDB._key_stability(db, db.get(cm.CastleGame, gid), gw) == [] and gw["keys_lost"]["france"]


# ── W6, W7: the end of the Great War (31.0, 2.2.2) ───────────────────────────

def test_an_alliance_with_one_power_left_and_no_neutral_is_defeated():
    gw = {"sides": {"ta": ["germany", "austria"], "te": ["uk", "france", "russia"]}, "surrendered": ["austria"],
          "neutral": []}
    assert GWDB._defeated(gw) == "ta"
    assert GWDB._defeated(dict(gw, neutral=["ottoman"])) is None
    assert GWDB._defeated(dict(gw, surrendered=["france"])) is None
    assert GWDB._defeated(dict(gw, sides={"ta": ["germany"], "te": ["uk", "france"]}, surrendered=[])) is None


def test_without_neutrals_the_alliance_wins_as_a_team():
    sides = {"uk": "te", "france": "te", "russia": "te", "germany": "ta"}
    r = V.gw_alliance_winner({"uk": 6, "france": 9, "russia": 4, "germany": 12}, sides, "te", 5, ["france"])
    assert r["winners"] == ["uk", "russia"] and r["by"] == "team" and r["bonus"] == -1


# ── W8, P2: the player that aids an attacked minor is the primary belligerent ─

def test_the_aiding_player_is_the_primary_belligerent(new_game, admin_api, db):
    war = {"attacker": "germany", "defender": "denmark", "sides": {"attacker": ["germany"], "defender": ["denmark", "uk"]},
           "primary": {"attacker": "germany", "defender": "uk"}}
    assert WM.primaries(war) == ("germany", "uk")
    assert WM.primaries({"attacker": "germany", "defender": "france"}) == ("germany", "france")
    gid = _war_game(new_game, admin_api, db, defender="uk", rules=ENF)
    _side(db, gid, defender=("denmark", "uk"))
    _seq(db, gid, lambda st: st["war"].update(defender="denmark", primary=war["primary"]))
    _act(_pl("uk"), gid, "uk", "war_end", how="white")
    assert _war(db, gid)["offer"] == {"how": "white", "by": "uk"}


# ── W9, P1: only friendly armies support (18.3, 4.9.4) ───────────────────────

@pytest.mark.parametrize("mode", ["enforce", "warn"])
def test_support_comes_from_the_sides_own_armies(new_game, admin_api, db, mode):
    gid = _war_game(new_game, admin_api, db, rules={"war": mode})
    _edit(db, gid, add=[{"type": "germany_army_3", "space": "alsace_lorraine"}],
          drop=lambda m: m["type"] in ("france_army_2", "france_army_3"))
    ge = _pl("germany")
    _act(ge, gid, "germany", "war_battle", **{"from": "alsace_lorraine", "to": "champagne"})
    b = _battle(admin_api, gid)
    ours = {a["type"] for o in b["support"]["att"] for a in o["armies"]}
    theirs = {a["type"] for o in b["support"]["def"] for a in o["armies"]}
    assert "france_army_1" in theirs
    if mode == "enforce":
        assert "france_army_1" not in ours and "m_belgium_army" not in ours | theirs
        _declare(ge, gid, "germany", ok=False, support={"paris": ["france_army_1"]})
    else:
        o = next(o for o in b["support"]["att"] if o["space"] == "paris")
        assert o["not_friendly"] == ["france_army_1"]
        _declare(ge, gid, "germany", support={"paris": ["france_army_1"]})
        w = [e.action_data for e in db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="ie_seq_warning").order_by(cm.CastleActionLog.id)]
        assert any("only friendly armies" in str(x) for x in w)


# ── W10: a minor's own army in rebellion is an enemy at war (21.2) ───────────

def test_a_minors_army_in_rebellion_is_an_enemy_of_the_belligerents():
    ms = [m for m in _ms() if m["space"] != "poland"]
    ms += [{"kind": "piece", "type": "m_poland_army_1", "space": "poland"}, {"kind": "piece", "type": "woi", "space": "poland"}]
    war = [R.War((frozenset({"germany"}), frozenset({"france"})), aim="conquest", attacker="germany", targets=frozenset())]
    rel = R.relations({}, markers=ms, wars=war)
    assert [ms[u["i"]]["type"] for u in rel.enemy_units("germany", "poland")] == ["m_poland_army_1"]
    assert rel.enemy_units("russia", "poland") == []                     # a neutral fights it at peace's rules (12.16)


# ── W11: the retreat to an ally's space (18.7, 4.9.4) ────────────────────────

def test_a_beaten_army_retreats_to_an_allys_space(new_game, admin_api, db):
    gid = _war_game(new_game, admin_api, db, rules=ENF)
    _side(db, gid)
    gv = _gv(db, gid)
    st = {"dfn": "picardy", "att": "belgium", "def_powers": ["uk"], "att_powers": ["germany"], "main_defender": "uk"}
    opts = de._ie_retreat_options(gv, T.board(), gv["ie_markers"], st)
    assert "paris" in opts and "belgium" not in opts


# ── W12, W13: the naval battles and the war's allies ─────────────────────────

def test_an_ally_in_the_war_may_intercept_and_its_ports_count(new_game, admin_api, db):
    gid = _war_game(new_game, admin_api, db, rules=ENF)
    _side(db, gid)
    _edit(db, gid, add=[{"type": "germany_sq", "space": "schleswig"}, {"type": "germany_occupied", "space": "schleswig"},
                        {"type": "france_sq", "space": "north_atlantic"}, {"type": "germany_occupied", "space": "picardy"}],
          drop=lambda m: m["type"] == "france_sq" and m["space"] == "brittany")
    _move(_pl("germany"), gid, "germany", "war_naval", "schleswig", "north_atlantic", ["germany_sq"])
    nb = _nb(db, gid)
    assert nb["step"] == "intercept" and nb["waiting"] == "uk"           # London and Scotland are on the box
    _naval(_pl("uk"), gid, "uk", ports=[])
    v = admin_api("GET", f"/games/{gid}/ie/naval-battle").json()["naval"]
    assert v["waiting"] == "france" and v["step"] == "avoid"
    dest = v["choices"]["destinations"]
    assert "london" in dest and "brittany" in dest
    assert "picardy" not in dest                                         # occupied by Germany (19.2)


# ── W14, W15: the treaties (16.1.6, 16.2.5) ──────────────────────────────────

def test_a_knocked_out_ally_gives_only_the_targets_it_holds():
    gv = _ended(_ms(_occ("germany", "belgium")), {"by": "white", "winner": None, "knocked_out": ["france"]},
                defender="belgium", targets=("belgium",))
    eng = _eng(gv)
    ids = lambda: {o["id"] for o in eng.treaty_options("attacker", "france", 1)}  # noqa: E731
    assert "territorial" not in ids()
    eng.w["targets"] = ["belgium", "burgundy"]
    assert next(o for o in eng.treaty_options("attacker", "france", 1) if o["id"] == "territorial")["label"].endswith("Burgundy")


def test_a_colonial_key_is_one_with_no_way_by_land_to_the_capital():
    gv = _ended(_ms({"kind": "piece", "type": "france_infl", "space": "tunisia", "face": 1},
                    {"kind": "piece", "type": "russia_infl", "space": "tripoli", "face": 1}),
                {"how": "capital", "winner": "attacker"})
    eng = _eng(gv)
    ids = {o["id"] for o in eng.treaty_options("attacker", "france", 2)}
    assert "colonial:tunisia" in ids and not {"colonial:burgundy", "colonial:brittany"} & ids
    ru = {o["id"] for o in eng.treaty_options("attacker", "russia", 2)}
    assert "colonial:tripoli" in ru and "colonial:moscow" not in ru
    ge = {o["id"] for o in eng.treaty_options("defender", "germany", 2)}
    assert "colonial:westphalia" not in ge                               # territorial on Germany's track, cut off or not


# ── W16, P3, P15: a war declared by a card's event (14.3) ────────────────────

def test_the_events_card_gives_its_printed_cp_to_the_war(db):
    card = db.query(cm.CastleCard).filter(cm.CastleCard.game_type_code == "ie", cm.CastleCard.ops_value > 1).first()
    nid, n = card.card_natural_id, card.ops_value
    st = S.fresh(1, "action")
    st["impulse"] = {"active": "germany", "open": True, "n": 1, "card": {"nid": nid, "name": "x", "use": "event", "cp": 0},
                     "cp": {"total": 0, "spent": 0, "lines": []}}
    assert WDB._impulse_card(db, st, "germany", None)["cp"] == n
    st["impulse"]["card"].update(use="cp", cp=2)
    assert WDB._impulse_card(db, st, "germany", None)["cp"] == 2


def test_a_declaration_takes_the_cp_left_and_none_from_a_war_event():
    st = S.fresh(1, "action")
    st["impulse"] = {"active": "germany", "open": True, "n": 1, "card": {"nid": "IE-001", "use": "event", "cp": 0},
                     "cp": {"total": 0, "spent": 0, "lines": []}}
    assert WDB.declare_cp(st) == 0 and WDB._declare_cost(st) == 0
    st["impulse"]["card"] = {"nid": "IE-001", "use": "cp", "cp": 3}
    st["impulse"]["cp"] = {"total": 3, "spent": 3, "lines": []}
    assert WDB.declare_cp(st) == 0 and WDB._declare_cost(st) == 1       # the page shows 0; the ledger wants 1
    st["impulse"]["cp"]["spent"] = 1
    assert WDB.declare_cp(st) == WDB._declare_cost(st) == 2


# ── W17, W23: interception on the way, no move on after a battle avoided ─────

def _uk_fleet(new_game, admin_api, db):
    gid = _war_game(new_game, admin_api, db, attacker="uk", defender="germany", rules=ENF)
    _edit(db, gid, add=[{"type": "germany_sq", "space": "schleswig"}, {"type": "germany_occupied", "space": "schleswig"}])
    return gid


def test_a_fleet_stops_where_it_may_be_intercepted_and_then_goes_on(new_game, admin_api, db):
    gid = _uk_fleet(new_game, admin_api, db)
    uk = _pl("uk")
    t = _t(_targets(uk, gid, "uk", "war_naval", "london", ["uk_sq"]), "gibraltar")
    assert not t["ok"] and "19.1" in t["why"] and "move there first" in t["why"]
    _move(uk, gid, "uk", "war_naval", "london", "north_atlantic", ["uk_sq"])
    assert _nb(db, gid)["waiting"] == "germany"
    _naval(_pl("germany"), gid, "germany", ports=[])                     # declines: no battle there
    assert not _nb(db, gid)
    out = _move(uk, gid, "uk", "war_naval", "north_atlantic", "gibraltar", ["uk_sq"]).json()
    assert out["cp"] == 0 and not out.get("warnings")                    # the same move, no second action
    assert "gibraltar" in _at(db, gid, "uk_sq")


def test_with_nobody_in_port_the_fleet_passes_through(new_game, admin_api, db):
    gid = _war_game(new_game, admin_api, db, attacker="uk", defender="germany", rules=ENF)
    _move(_pl("uk"), gid, "uk", "war_naval", "london", "gibraltar", ["uk_sq"])
    assert "gibraltar" in _at(db, gid, "uk_sq")


def test_after_a_battle_avoided_the_attackers_move_no_further(new_game, admin_api, db, monkeypatch):
    gid = _uk_fleet(new_game, admin_api, db)
    _edit(db, gid, add=[{"type": "germany_sq", "space": "north_atlantic"}],
          drop=lambda m: m["type"] == "germany_sq" and m["space"] == "schleswig")
    uk, ge = _pl("uk"), _pl("germany")
    _move(uk, gid, "uk", "war_naval", "london", "north_atlantic", ["uk_sq"])
    assert _nb(db, gid)["step"] == "avoid"
    _rig(monkeypatch, [6])
    _naval(ge, gid, "germany", to="schleswig")
    assert not _nb(db, gid) and _war(db, gid)["impulse"]["halt"] == {"north_atlantic": "avoided"}
    r = _move(uk, gid, "uk", "war_naval", "north_atlantic", "gibraltar", ["uk_sq"], ok=False)
    assert r.status_code == 400 and "19.2" in r.json()["detail"]


# ── W18: Superior Staff Work (33.1) ──────────────────────────────────────────

def test_germany_deploys_once_for_free_in_its_first_impulse(new_game, admin_api, db):
    gid = _war_game(new_game, admin_api, db, rules=ENF)
    _seq(db, gid, lambda st: st["war"].update(ge_free={"used": 0}))
    _edit(db, gid, add=[{"type": "germany_army_7", "space": "pd.germany.reserve"}],
          drop=lambda m: m["type"].startswith("germany_army_") and m["space"] == "pd.germany.reserve")
    ge = _pl("germany")
    out = _move(ge, gid, "germany", "war_deploy", "pd.germany.reserve", "berlin", ["germany_army_7"]).json()
    w = _war(db, gid)
    assert out["cp"] == 0 and "33.1" in out["text"] and w["turn_of"] == "germany" and w["budget"]["germany"] == 5
    _move(ge, gid, "germany", "war_march", "berlin", "hanover", ["germany_army_1"], ok=False)
    _act(ge, gid, "germany", "war_jno")                                  # its impulse's own action: the free one is gone
    w = _war(db, gid)
    assert w["turn_of"] == "france" and "ge_free" not in w


def test_the_free_deployment_opens_with_the_war_and_in_gw_turn_0_only():
    gw = {"order": ["germany", "uk"], "budget": {"germany": 2, "uk": 3}, "sides": {"ta": ["germany"], "te": ["uk"]}}
    assert GWDB._new_war(dict(gw, war_turn=0))["ge_free"] == {"used": 0}
    assert "ge_free" not in GWDB._new_war(dict(gw, war_turn=1))


# ── W19, W20, W22: the Great War's cards and neutrals (26.0, 29.3, 30.1) ─────

def test_a_player_draws_no_gw_card_by_itself(new_game, admin_api, db):
    gid = GWT._to_maneuver(new_game, admin_api, db)
    r = _pl("uk")("POST", f"/games/{gid}/draw", params={"faction": "uk"}, json={"deck_type": "gw"}, ok=False)
    assert r.status_code == 400 and "26.0" in r.json()["detail"]


def test_a_neutral_is_offered_only_an_alliance_it_may_join(new_game, admin_api, db):
    gid = GWT._to_maneuver(new_game, admin_api, db)
    gw = copy.deepcopy(GWDB.state(db.get(cm.CastleGame, gid)))
    sides = {"ta": ["germany", "austria"], "te": ["uk", "france", "russia"]}
    gw.update(sides=sides, neutral=["ottoman"], surrendered=[], winter={"queue": ["ottoman"]})
    assert G.allowed_alliances(GWDB._standing(gw)) == ["ta"]
    gw["surrendered"] = ["germany", "france"]                            # 29.3: the eliminated count no more
    assert G.allowed_alliances(GWDB._standing(gw)) == ["ta"]
    gw["surrendered"] = ["france", "russia"]
    assert G.allowed_alliances(GWDB._standing(gw)) == ["te"]
    g = db.get(cm.CastleGame, gid)
    GWDB._save(db, g, gw)
    GWDB._next_neutral(db, g)
    db.commit()
    ch = next(c for c in GWT._choices(db, gid) if c["kind"] == "gw_neutral")
    assert "join_te" in {o["id"] for o in ch["options"]} and "join_ta" not in {o["id"] for o in ch["options"]}


def test_a_power_that_surrendered_is_dealt_no_card(new_game, admin_api, db, monkeypatch):
    gid = GWT._to_maneuver(new_game, admin_api, db)
    g = db.get(cm.CastleGame, gid)
    dealt = []                                                           # the test catalogue has no GW deck to deal from
    monkeypatch.setattr(de, "draw_card", lambda db, game, p, *a, **k: dealt.append((p.faction, k["deck_type"])))
    monkeypatch.setattr(GWDB, "_hand", lambda *a: [])
    gw = copy.deepcopy(GWDB.state(g))
    gw.update(stage="planning", done=[], surrendered=["france"])
    GWDB._planning(db, g, gw, None, "t")
    db.commit()
    assert ("uk", "gw") in dealt and ("france", "gw") not in dealt


# ── P6: a battle at peace (12.16) ────────────────────────────────────────────

def _peace(new_game, admin_api, db, **rules):
    gid = _war_game(new_game, admin_api, db, rules=dict(ENF, **rules))
    _seq(db, gid, lambda st: st.update(war=None))
    return gid


def _land(api, gid, f, att, dfn, ok=True):
    return api("POST", f"/games/{gid}/ie/land-battle", params={"faction": f}, json={"att": att, "dfn": dfn}, ok=ok)


def test_at_peace_only_rebels_are_attacked_in_ones_own_impulse(new_game, admin_api, db):
    gid = _peace(new_game, admin_api, db)
    _edit(db, gid, add=[{"type": "germany_army_3", "space": "silesia"}, {"type": "m_poland_army_1", "space": "poland"},
                        {"type": "woi", "space": "poland"}, {"type": "austria_army_7", "space": "galicia"}],
          drop=lambda m: m["space"] in ("poland", "saxony") and "_army" in m["type"])
    ge = _pl("germany")
    r = _land(ge, gid, "germany", "silesia", "bohemia", ok=False)
    assert r.status_code == 400 and "12.16" in r.json()["detail"]
    r = _land(_pl("austria"), gid, "austria", "galicia", "poland", ok=False)
    assert r.status_code == 400 and "own impulse" in r.json()["detail"]
    info = ge("GET", f"/games/{gid}/ie/place/actions", params={"faction": "germany", "place": "silesia"})
    assert info.json().get("free_battle", {}).get("land") is None
    _land(ge, gid, "germany", "silesia", "poland")
    assert _gv(db, gid)["ie_battle"]["dfn"] == "poland"


def test_at_peace_no_naval_battle_and_the_warning_mode_lets_it_be(new_game, admin_api, db):
    gid = _peace(new_game, admin_api, db)
    _edit(db, gid, add=[{"type": "germany_sq", "space": "north_atlantic"}, {"type": "uk_sq", "space": "north_atlantic"}])
    body = {"space": "north_atlantic", "against": ["uk"]}
    ge = _pl("germany")
    r = ge("POST", f"/games/{gid}/ie/naval-battle", params={"faction": "germany"}, json=body, ok=False)
    assert r.status_code == 400 and "outside a war" in r.json()["detail"]
    admin_api("POST", f"/games/{gid}/ie/seq/switch", json={"rules": {"war": "warn"}})
    ge("POST", f"/games/{gid}/ie/naval-battle", params={"faction": "germany"}, json=body)
    assert _nb(db, gid)


# ── P22: a fort alone, with support, takes no loss (18.6) ────────────────────

def test_a_fort_alone_with_support_has_no_loss_to_choose():
    ms = [{"kind": "piece", "type": "fort", "space": "champagne"}, {"kind": "piece", "type": "france_army_1", "space": "paris"}]
    st = {"att": "alsace_lorraine", "dfn": "champagne", "step": "loss_def", "losses": {"att": 0, "def": 1},
          "ef_only": {"att": False, "def": False}, "decl": {"def": {"support": [{"space": "paris", "armies": ["france_army_1"]}]}}}
    c = de._ie_battle_choices(ms, st)
    assert c["units"] and not c["suggest"] and de._ie_battle_trivial(ms, st)


# ── P23, P25: words for the players, and the place panel ─────────────────────

def test_the_bar_names_the_place_and_the_step(new_game, admin_api, db):
    gid = _war_game(new_game, admin_api, db)
    _edit(db, gid, add=[{"type": "germany_army_3", "space": "westphalia"}])
    _act(_pl("germany"), gid, "germany", "war_battle", **{"from": "westphalia", "to": "alsace_lorraine"})
    what = WW.battle(db.get(cm.CastleGame, gid), "x")["what"]
    assert what == "The land battle in Alsace-Lorraine: the attacker's declaration (18.1)"


def test_in_a_maneuver_the_place_panel_shuts_the_free_battle(new_game, admin_api, db):
    gid = _war_game(new_game, admin_api, db, rules=ENF)
    from app.castle.games.ie import war_loose as WLO
    from app.castle.games.ie.actions import Ctx
    g = db.get(cm.CastleGame, gid)
    c = Ctx(db, g, next(p for p in g.players if p.faction == "germany"), None, "t", False)
    out = WLO.free_battles(c, "westphalia")
    assert "War slot" in out["land"] and out["naval"]
    assert WLO.free_battles(c._replace(moderator=True), "westphalia") == {"land": None, "naval": None}


# ── W26: landing battles, not in one's own ports ─────────────────────────────

def test_landing_battles_leave_out_the_sides_own_ports(new_game, admin_api, db):
    gid = _war_game(new_game, admin_api, db, attacker="uk", defender="france", rules=ENF)
    _edit(db, gid, add=[{"type": "uk_sq", "space": "north_atlantic"}, {"type": "uk_army_2", "space": "north_atlantic"}])
    p = _pl("uk")("GET", f"/games/{gid}/ie/war/place", params={"faction": "uk", "place": "north_atlantic"}).json()
    to = {b["to"] for b in p["battles"]}
    assert "brittany" in to and not to & {"london", "scotland", "ireland", "gibraltar"}


# ── P23: the dice of the Alliance Resolution name the power ──────────────────

def test_the_alliance_dice_name_the_power():
    from app.castle.games.ie import alliances as AL

    from .test_ie_alliances import _ms as board
    whys = []
    ms = board(inf={"russia": {"neutral": 1, "te": 2}})
    AL.resolve(ms, "russia", lambda why: whys.append(why) or 3)
    assert whys and all(w.startswith("IE 8.6 Alliance Resolution: Russia, ") for w in whys)
