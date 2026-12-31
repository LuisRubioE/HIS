"""The Great War without hands: what gw_col, gw_build, gw_order, gw_join, gw_out and gw_trench do by themselves or
ask a player for (rules 25.2.2, 25.7.1, 27.5, 27.6, 28.1, 28.2, 29.1 to 29.3, 30.1, 32.1, 32.4, 32.5, 33.2)."""
import copy

import pytest

from app.castle import models as cm
from app.castle.games.ie import battle as B
from app.castle.games.ie import control as C
from app.castle.games.ie import events as EV
from app.castle.games.ie import gw as G
from app.castle.games.ie import gw_ask as ASK
from app.castle.games.ie import gw_col as COL
from app.castle.games.ie import gw_db as GWDB
from app.castle.games.ie import gw_join as JOIN
from app.castle.games.ie import gw_order as ORDER
from app.castle.games.ie import gw_trench as TR
from app.castle.games.ie import sequence as S
from app.castle.games.ie import war_moves as WM
from app.castle.games.ie.relations import relations
from tests.test_ie_events import SEAT
from tests.test_ie_events_gw import War, war  # noqa: F401
from tests.test_ie_gw import _gv
from tests.test_ie_land_battle import _rig

TA, TE = ("germany", "austria"), ("uk", "france", "russia")


def _push(war, fn, rule="—", name="test", who=None, **data):
    g = war.db.get(cm.CastleGame, war.gid)
    ASK.push(war.db, g, fn, rule, name, who=who, **data)
    EV.run(war.db, g, None, "test")
    war.db.commit()


def _all(war, pick=None):
    """Every open question answered: pick(choice) or its default."""
    for _ in range(120):
        cs = war.choices()
        if not cs:
            return
        c = cs[0]
        p = (pick(c) if pick else None) or c.get("default") or [c["options"][0]["id"]]
        war.act(c["who"], "end_choice", id=c["id"], picks=[p] if isinstance(p, str) else p)
    raise AssertionError(war.choices())


def _first(c):
    """The first option that does something."""
    return next(o["id"] for o in c["options"] if o["id"] != "no")


def _clear(war, *spaces, group=("army", "ec", "ef", "naval")):
    b = C.real()
    war.board(lambda ms: [m for m in ms if not (m["space"] in spaces and b.group(m) in group)])


def _said(war):
    return " | ".join(x for x in war.lines() if x)


def _all_lines(war):
    war.db.expire_all()
    return " | ".join(str((e.action_data or {}).get("text")) for e in war.db.query(cm.CastleActionLog).filter_by(game_id=war.gid).order_by(cm.CastleActionLog.id))


# ── 29.1: the blockade ───────────────────────────────────────────────────────

def test_a_blockade_lowers_the_top_of_the_industry_track_never_below_three(war, monkeypatch):
    monkeypatch.setattr(COL, "is_blockaded", lambda rel, p: p == "germany")
    ms = [m for m in copy.deepcopy(war.ms) if m["type"] != "germany_industry"] + [
        {"kind": "piece", "type": "germany_industry", "space": "pd.germany.industry.7"}]
    gw, ind = {}, lambda: next(m["space"] for m in ms if m["type"] == "germany_industry")
    line = COL.blockade(ms, gw, war.rel(), ["germany", "uk"])[0]
    assert gw["ind_max"] == {"germany": 6} and ind().endswith(".6") and "7 → 6" in line
    ms[-1]["space"] = "pd.germany.industry.4"                       # below the new top: it stays
    COL.blockade(ms, gw, war.rel(), ["germany"])
    assert gw["ind_max"]["germany"] == 5 and ind().endswith(".4")
    for _ in range(4):
        line = COL.blockade(ms, gw, war.rel(), ["germany"])[0]
    assert gw["ind_max"]["germany"] == 3 and ind().endswith(".3") and "never below 3" in line


def test_enemy_ships_in_the_north_atlantic_cost_the_us_one_stability_wherever_its_counter_is(war):
    gw = copy.deepcopy(_gv(war.db, war.gid)["ie_seq"])
    gw["gw"]["sides"]["te"].append("usa")
    war.gv(ie_seq=gw)
    war.put("germany_sq", "north_atlantic")
    ms = [m for m in copy.deepcopy(war.ms) if m["type"] != "usa_stability"]
    text = COL.us_blockade(ms, relations(dict(_gv(war.db, war.gid), ie_markers=ms), ms))
    assert "3 → 2" in text and [m["space"] for m in ms if m["type"] == "usa_stability"] == ["gw.stability.2"]
    ms = [m for m in ms if m["space"] != "north_atlantic"]
    assert COL.us_blockade(ms, relations(dict(_gv(war.db, war.gid), ie_markers=ms), ms)) is None


# ── 29.2: the Colonial War ───────────────────────────────────────────────────

def test_the_colonial_war_rolls_with_its_modifiers_and_the_losers_choose(war):
    """Both continents' rolls with EFs, armies and ships; a win by 4 or more costs two; the loser picks what."""
    v = EV.View(war.db, war.db.get(cm.CastleGame, war.gid))
    f = COL.forces(v, "africa")
    assert set(f) == {"ta", "te"} and all(isinstance(x["mod"], int) for x in f.values())
    here = [s for s in COL.on_map(v, "africa")]
    war.board(lambda ms: [m for m in ms if not (m["space"] in here and C.real().group(m) in ("army", "ef", "ec"))])
    war.put("france_ef", "sudan")
    war.put("uk_army_1", "nigeria")
    f = COL.forces(EV.View(war.db, war.db.get(cm.CastleGame, war.gid)), "africa")
    assert f["te"]["mod"] == 2 + (2 if "naval" in f["te"]["why"] else 0) and "EF +1" in f["te"]["why"]
    war.dice = [6, 1, 3, 3]                              # Africa: the Alliance 6, the Entente 1
    _push(war, "gw_colonial", "29.2", "The Colonial War")
    seen = []

    def pick(c):
        seen.append((c["who"], c["msg"]))
        return None
    _all(war, pick)
    text = _said(war)
    assert "The Colonial War in Africa (29.2)" in text and "The Colonial War in Asia (29.2)" in text
    assert "by hand" not in text
    assert any("your alliance" in m for _w, m in seen) or "to lose" in text or "eliminated" in text


def _colonial(war, monkeypatch, dice, mod=0):
    """The Entente wins by 4 or more wherever the dice say; both sides have units and spaces to choose from."""
    monkeypatch.setattr(COL, "forces", lambda v, cont: {a: {"mod": 0, "why": ""} for a in ("ta", "te")})
    monkeypatch.setattr(COL, "controls", lambda v, cont: None)
    monkeypatch.setattr(COL, "_losses", lambda v, cont, a: [
        {"id": f"{p}{k}|{cont}|0", "label": f"unit {k} of {p}", "power": p} for p in (TA if a == "ta" else TE) for k in (1, 2)])
    monkeypatch.setattr(COL, "_lose", lambda key: lambda v: f"{key} is lost")
    monkeypatch.setattr(COL, "_reaches", lambda v, cont, a: {s: list(TA if a == "ta" else TE) for s in
                                                             (("nigeria", "sudan") if cont == "africa" else ("persia", "siam"))})
    monkeypatch.setattr(COL, "_take", lambda s, p: lambda v: f"{p} takes {s}")
    war.dice = list(dice)
    _push(war, "gw_colonial", "29.2", "The Colonial War", led=True)


def test_the_colonial_war_is_answered_by_the_leader_of_each_alliance(war, monkeypatch):
    """31 Dec 2026: two losses and two spaces in each continent are eight questions, not one for each ally."""
    _colonial(war, monkeypatch, [1, 6, 6, 1])                     # Africa: the Entente by 5; Asia: the Alliance by 5
    asked = []

    def pick(c):
        asked.append(c["who"])
        return None
    _all(war, pick)
    assert asked == ["germany"] * 2 + ["uk"] * 4 + ["germany"] * 2
    text = _said(war)
    assert "Germany chooses for its alliance: unit 1 of germany" in text and "They do not agree" not in text
    assert "uk takes nigeria" in text


def test_an_ally_may_ask_for_a_say_in_the_colonial_war(war, monkeypatch):
    say = lambda p, on, **k: war.act(p, "gw_say", on=on, **k)      # noqa: E731
    menu = lambda p: [o for o in war.api(SEAT[p])("GET", f"/games/{war.gid}/ie/gw/panel", params={"faction": p}).json()["options"] if o["kind"] == "gw_say"]      # noqa: E731
    assert not menu("germany") and menu("austria")[0]["args"] == {"on": True} and menu("austria")[0]["ok"]
    assert say("ottoman", True, ok=None).status_code == 400        # neutral
    say("france", True)                                            # ahead of it
    assert menu("france")[0]["args"] == {"on": False}
    _colonial(war, monkeypatch, [1, 6, 2, 3, 3])
    assert [c["who"] for c in war.choices()] == ["germany"]
    say("austria", True)                                           # while the question is open: it is put again to both
    assert [c["who"] for c in war.choices()] == ["germany", "austria"]
    say("austria", False)
    assert [c["who"] for c in war.choices()] == ["germany"]
    say("austria", True)
    by = lambda who: next(c for c in war.choices() if c["who"] == who)      # noqa: E731
    war.act("austria", "end_choice", id=by("austria")["id"], picks=["austria1|africa|0"])
    assert [c["who"] for c in war.choices()] == ["germany"]
    war.act("germany", "end_choice", id=by("germany")["id"], picks=["germany1|africa|0"])
    assert "They do not agree" in _said(war) and "austria1|africa|0 is lost" in _said(war)
    asked = []
    _all(war, lambda c: asked.append(c["who"]))
    assert set(asked) == {"germany", "austria", "uk", "france"} and "russia" not in asked


def test_a_colonial_war_begun_before_the_ruling_asks_them_all(war, monkeypatch):
    _colonial(war, monkeypatch, [1, 6, 3, 3, 1, 1])
    gv = _gv(war.db, war.gid)["ie_event"]
    assert gv["stack"][-1]["led"] is True
    g = war.db.get(cm.CastleGame, war.gid)
    _all(war)
    war.dice = [1, 6, 3, 3, 1, 1]
    ASK.push(war.db, g, "gw_colonial", "29.2", "The Colonial War")
    EV.run(war.db, g, None, "test")
    war.db.commit()
    assert [c["who"] for c in war.choices()] == list(TA)
    _all(war)


def test_the_bonus_cp_need_an_agreement(war, monkeypatch):
    monkeypatch.setattr(COL, "controls", lambda v, cont: "te" if cont == "africa" else None)
    monkeypatch.setattr(COL, "is_blockaded", lambda rel, p: False)
    war.dice = [3, 3, 3, 3]
    monkeypatch.setattr(COL, "forces", lambda v, cont: {a: {"mod": 0 if a == "te" else 3, "why": ""} for a in ("ta", "te")})
    _push(war, "gw_colonial", "29.2", "The Colonial War")
    _all(war, lambda c: "no" if any(o["id"] == "no" and o["label"] == "Refuse" for o in c["options"]) else None)
    assert "No agreement: the 1 bonus CP are lost" in _said(war) and not war.gw.get("bonus_cp")


def test_the_bonus_cp_go_where_the_alliance_agrees(war, monkeypatch):
    monkeypatch.setattr(COL, "controls", lambda v, cont: "te")
    monkeypatch.setattr(COL, "is_blockaded", lambda rel, p: False)
    monkeypatch.setattr(COL, "forces", lambda v, cont: {a: {"mod": 0, "why": ""} for a in ("ta", "te")})
    war.dice = [1, 1, 1, 1]
    _push(war, "gw_colonial", "29.2", "The Colonial War")
    _all(war)
    assert sum(war.gw["bonus_cp"].values()) == 3 and set(war.gw["bonus_cp"]) <= set(TE)


# ── 27.5: the Great War's actions ────────────────────────────────────────────

def test_a_draft_places_two_reduced_armies_and_costs_manpower(war):
    war.turn("germany")
    was, n = int(war.track("germany_manpower")), sum(m["type"].startswith("germany_army") for m in war.ms if "." not in m["space"])
    war.act("germany", "gw_action", what="draft")
    _all(war, _first)
    armies = [m for m in war.ms if m["type"].startswith("germany_army") and "." not in m["space"]]
    assert len(armies) == n + 2 and int(war.track("germany_manpower")) == was - 1
    assert "by hand" not in _all_lines(war)


def test_a_draft_with_no_manpower_is_refused(war):
    war.turn("germany")
    war.board(lambda ms: [dict(m, space="pd.germany.manpower.0") if m["type"] == "germany_manpower" else m for m in ms])
    r = war.act("germany", "gw_action", ok=None, what="draft")
    assert r.status_code == 400


def test_an_elite_corps_goes_with_an_army(war):
    war.turn("germany")
    n = sum(m["type"] == "germany_ec" for m in war.ms)
    r = war.act("germany", "gw_action", ok=None, what="ec")
    if r.status_code == 400:
        pytest.skip("no EC left in the pool")
    _all(war, _first)
    got = [m for m in war.ms if m["type"] == "germany_ec"]
    assert len(got) == n + 1
    assert any(C.real().pieces[m["type"]]["group"] == "army" for m in war.at(got[-1]["space"]))


# ── 25.7.1: the bonus impulses ───────────────────────────────────────────────

def test_the_order_has_a_bonus_impulse_for_each_player_an_alliance_lacks():
    sides = {"ta": ["germany", "austria"], "te": ["uk", "france", "russia"]}
    sl = ORDER.slots(sides, ["germany", "uk", "austria", "france", "russia"], "ta")
    assert [ORDER.is_bonus(x) for x in sl].count(True) == 1 and ORDER.order_of(sl) == ["germany", "uk", "austria", "france", "russia"]
    assert sl[4].startswith("bonus_ta")
    out = ORDER.out(sl, "france", "te")                  # 30.1: its place is a bonus impulse of its alliance, or the two cancel
    assert "france" not in out and ORDER.order_of(out) == ["germany", "uk", "austria", "russia"]


def test_any_player_of_the_alliance_takes_its_bonus_impulse_and_others_do_not(war):
    sl = war.gw.get("slots")
    assert sl and any(ORDER.is_bonus(x) for x in sl)
    token = next(x for x in sl if ORDER.is_bonus(x))
    war.turn(token)
    assert set(war.waiting()["who"] if war.waiting() else GWDB.waiting(war.db, war.db.get(cm.CastleGame, war.gid))["who"]) == set(TA)
    assert war.act("uk", "war_pass", ok=None).status_code == 400
    war.act("austria", "war_pass")
    assert war.war["turn_of"] == token                   # Germany may still take it
    war.act("germany", "war_pass")
    assert war.war["turn_of"] != token and not war.war["passed"]


# ── 28.1, 28.2: trench battles and forts ─────────────────────────────────────

def _west(war, turn=2, face="deadlock", fort=None, **gv):
    """Germany and France in Champagne, a trench battle; France holds it."""
    _clear(war, "champagne", "belgium", "burgundy", "paris", "picardy", "alsace_lorraine")
    war.board(lambda ms: [m for m in ms if not (m["type"].startswith(("germany_army_1", "germany_army_2", "france_army_3", "france_army_5")))
                          and not (m["type"] == "fort" and m["space"] == "champagne")])
    war.put("germany_army_1", "champagne")
    war.put("germany_army_2", "champagne")
    war.put("france_army_3", "champagne")
    war.put("france_army_5", "champagne")
    if face:
        war.put("trench_battle", "champagne", G.TRENCH_STATES.index(face))
    if fort is not None:
        war.put("fort", "champagne", fort)
    war.board(lambda ms: [dict(m, space=m["space"].rsplit(".", 1)[0] + ".6") if m["type"] in ("france_stability", "germany_stability") else m
                          for m in ms])
    war.later(turn)
    war.gv(**gv)
    war.turn("germany")


def _fight(war, dice, answers=None):
    """The battle fought to its end with these dice (attacker, defender), the answers given or the defaults."""
    with pytest.MonkeyPatch.context() as mp:
        _rig(mp, list(dice) + [3] * 20)
        _to_the_end(war, answers)


def _to_the_end(war, answers):
    api = lambda p: war.api(SEAT[p])  # noqa: E731
    for p in ("germany", "france"):
        b = _gv(war.db, war.gid)["ie_battle"]
        who = b["attacker"] if b["step"] == "att" else b["main_defender"]
        api(who)("POST", f"/games/{war.gid}/ie/land-battle/declare", params={"faction": who}, json={"support": {}, "extra": 0})
    for _ in range(12):
        war.db.expire_all()
        b = _gv(war.db, war.gid).get("ie_battle")
        if not b:
            return
        v = war.admin("GET", f"/games/{war.gid}/ie/land-battle").json()["battle"]
        war.admin("POST", f"/games/{war.gid}/ie/land-battle/answer", params={"faction": v["answering"]},
                  json=(answers or {}).get(v["step"], {}))
    raise AssertionError("the battle did not end")


def test_a_trench_battle_is_fought_within_its_space_and_its_state_shifts(war):
    _west(war)
    info = war.api("p1")("GET", f"/games/{war.gid}/ie/war/place", params={"faction": "germany", "place": "champagne"}).json()
    assert any(b["to"] == "champagne" and b["ok"] for b in info["battles"])
    war.act("germany", "war_battle", **{"from": "champagne", "to": "champagne"})
    v = war.admin("GET", f"/games/{war.gid}/ie/land-battle").json()["battle"]
    assert {u["type"] for u in v["att_force"]} == {"germany_army_1", "germany_army_2"}
    assert {u["type"] for u in v["def_force"]} == {"france_army_3", "france_army_5"}
    _fight(war, [6, 2])
    last = _gv(war.db, war.gid)["ie_last_battle"]
    assert last["trench"]                                                # 28.1: the attacker's extra loss
    m = war.at("champagne", "trench_battle")
    assert last["result"]["victor"] == "att" and any(x["type"].startswith("france_army") for x in war.at("champagne"))
    assert G.TRENCH_STATES[m[0].get("face") or 0] == "attacker"
    assert "by hand" not in _all_lines(war)


def test_only_the_units_in_a_trench_battle_attack_there(war):
    _west(war)
    _clear(war, "belgium")
    war.board(lambda ms: [m for m in ms if m["type"] != "germany_army_4"])
    war.put("germany_army_4", "belgium")
    r = war.act("germany", "war_battle", ok=None, **{"from": "belgium", "to": "champagne"})
    assert r.status_code == 400 and "28.1.2" in r.text


def test_the_side_with_the_advantage_drives_the_other_out_and_the_battle_is_over(war):
    _west(war, face="attacker")
    war.act("germany", "war_battle", **{"from": "champagne", "to": "champagne"})
    _fight(war, [6, 1])
    assert _gv(war.db, war.gid)["ie_last_battle"]["result"]["victor"] == "att"
    assert not war.at("champagne", "trench_battle") and war.at("champagne", "germany_occupied")
    assert not [m for m in war.at("champagne") if m["type"].startswith("france_army")]


def test_a_trench_battle_a_side_has_left_is_over_and_the_other_occupies(war):
    _west(war)
    _clear(war, "champagne")
    war.board(lambda ms: [m for m in ms if m["type"] != "germany_army_1"] + [{"kind": "piece", "type": "germany_army_1", "space": "champagne"}])
    ms = copy.deepcopy(war.ms)
    out = TR.sweep(_gv(war.db, war.gid), ms)
    assert any("28.1.5" in x for x in out)
    assert any(m["type"] == "germany_occupied" and m["space"] == "champagne" for m in ms)
    # a fort holds the space for its side (28.2)
    ms = copy.deepcopy(war.ms) + [{"kind": "piece", "type": "fort", "space": "champagne"}]
    assert TR.sweep(_gv(war.db, war.gid), ms) == []


def test_leaving_a_trench_battle_the_first_space_is_not_the_enemys(war):
    _west(war)
    _clear(war, "burgundy", "paris")
    war.board(lambda ms: [m for m in ms if not (m["space"] in ("burgundy", "belgium") and m["type"] in ("fort", "germany_occupied"))]
              + [{"kind": "piece", "type": "germany_occupied", "space": "belgium"}])
    g = war.db.get(cm.CastleGame, war.gid)
    w = WM.WarWorld(g.game_variables, "germany", 1, None, war.war)
    assert "28.1.5" in (TR.exit_problem(w, "champagne", "burgundy") or "")
    assert TR.exit_problem(w, "champagne", "belgium") is None
    dests, refused = w.march_reach("champagne")
    assert "belgium" in dests and "burgundy" in refused


def test_a_fort_drops_a_level_after_a_battle_and_level_one_falls(war):
    _west(war, face=None, fort=1)
    gv, ms = _gv(war.db, war.gid), copy.deepcopy(war.ms)
    assert "drops to level 1" in TR.drop_fort(gv, ms, "champagne") and B.fort_level(ms, "champagne") == 1
    assert "falls" in TR.drop_fort(gv, ms, "champagne") and B.fort_level(ms, "champagne") == 0
    assert TR.drop_fort(dict(gv, **{S.AUTO_KEY: []}), copy.deepcopy(war.ms), "champagne") is None


def test_before_gw_turn_one_the_fort_may_be_removed_to_cancel_the_retreat(war):
    _west(war, turn=0, face=None, fort=1)
    war.board(lambda ms: [dict(m, space="belgium") if m["type"].startswith("germany_army_") and m["space"] == "champagne" else m for m in ms])
    war.board(lambda ms: ms + [{"kind": "piece", "type": "germany_army_4", "space": "belgium"}]
              if not any(m["type"] == "germany_army_4" and m["space"] == "belgium" for m in ms) else ms)
    war.act("germany", "war_battle", **{"from": "belgium", "to": "champagne"})
    _fight(war, [6, 1], {"retreat": {"fort": True}})
    b = _gv(war.db, war.gid)["ie_last_battle"]["result"]
    assert b["victor"] == "att"
    assert any(m["type"].startswith("france_army") for m in war.at("champagne"))
    assert not war.at("champagne", "fort") and not war.at("champagne", "germany_occupied")
    assert "cancel the retreat" in _all_lines(war)


def test_a_power_with_no_manpower_fights_at_minus_one(war):
    war.board(lambda ms: [dict(m, space="pd.germany.manpower.0") if m["type"] == "germany_manpower" else m for m in ms])
    gv = _gv(war.db, war.gid)
    assert TR.exhausted(gv, "germany") and not TR.exhausted(gv, "france")
    assert not TR.exhausted(dict(gv, **{S.AUTO_KEY: []}), "germany")
    _west(war)
    war.act("germany", "war_battle", **{"from": "champagne", "to": "champagne"})
    v = war.admin("GET", f"/games/{war.gid}/ie/land-battle").json()["battle"]
    assert [TR.EXHAUSTED, -1] in [list(x) for x in v["modifiers"]["att"]]


# ── 32.1: the US through North America ───────────────────────────────────────

def _us(war, side="ta"):
    gv = _gv(war.db, war.gid)
    sq = copy.deepcopy(gv["ie_seq"])
    sq["gw"]["sides"][side].append("usa")
    sq["war"]["sides"]["attacker" if side == "ta" else "defender"].append("usa")
    sq["war"]["initiative"].append("usa")
    sq["war"]["budget"]["usa"] = 4
    war.gv(ie_seq=sq)
    war.put("m_usa_army_1", "the_south")
    war.put("m_usa_sq", "the_south")


def test_the_us_takes_canada_before_it_leaves_north_america(war):
    _us(war)
    war.turn("usa")
    g = war.db.get(cm.CastleGame, war.gid)
    w = WM.WarWorld(g.game_variables, "usa", 1, None, war.war)
    assert "canada" in TR.us_enemies_near(w)
    go = {"from": "the_south", "to": "north_atlantic", "picks": ["m_usa_sq", "m_usa_army_1"]}
    assert "32.1" in TR.us_problem(w, "usa", "war_naval", go)
    assert TR.us_problem(w, "usa", "war_naval", dict(go, picks=["m_usa_sq"])) is None          # its ships go where they like
    assert "never invaded" in TR.us_problem(w, "uk", "war_battle", {"from": "canada", "to": "the_south"})
    _clear(war, "canada")
    war.drop("fort", "canada")
    war.put("m_usa_army_2", "canada")
    war.db.expire_all()
    w = WM.WarWorld(_gv(war.db, war.gid), "usa", 1, None, war.war)
    assert "canada" not in TR.us_enemies_near(w)
    # 15.3: "does not need to contain a land unit to remain occupied"
    sq = copy.deepcopy(_gv(war.db, war.gid)["ie_seq"])
    sq["gw"]["us_held"] = TR.us_occupied(w)
    assert sq["gw"]["us_held"] == ["canada"]
    war.gv(ie_seq=sq)
    war.drop("m_usa_army_2", "canada")
    near = lambda: TR.us_enemies_near(WM.WarWorld(_gv(war.db, war.gid), "usa", 1, None, war.war))  # noqa: E731
    assert "canada" not in near()
    war.put("uk_army_1", "canada")                                     # the last side alone there occupies it
    assert "canada" in near()


def test_the_us_occupation_is_kept_by_the_action_that_makes_it(war):
    _us(war)
    _clear(war, "canada")
    war.drop("fort", "canada")
    war.put("m_usa_army_2", "canada")
    war.turn("germany")
    war.refit("germany")
    assert war.gw["us_held"] == ["canada"] and "Canada occupied by the US" in _all_lines(war)


# ── who leaves and who joins ─────────────────────────────────────────────────

def test_a_power_that_surrenders_leaves_the_board_and_its_place_in_the_order(war):
    """30.1: its units and markers go, its place becomes a bonus impulse, its allied minors go to an ally."""
    war.admin("POST", f"/games/{war.gid}/ie/action", params={"faction": "austria"}, json={"kind": "gw_surrender", "args": {"power": "austria"}})
    _all(war)
    b = C.real()
    assert "austria" in war.gw["surrendered"]
    assert not [m for m in war.ms if m["space"] in b.spaces and b.pieces.get(m["type"], {}).get("power") == "austria"
                and b.group(m) in ("army", "ec", "ef", "naval")]
    assert "austria" not in ORDER.order_of(war.gw["slots"])
    assert "the table" not in _all_lines(war)


def test_an_empty_alliance_declares_war_on_a_player(war):
    """25.2.2: nobody in the Entente: the Alliance picks who joins it."""
    war.board(lambda ms: [dict(m, space="alliance.neutral") if m["type"] in ("uk_alliance", "france_alliance", "russia_alliance") else m
                          for m in ms])
    _push(war, "gw_empty", "25.2.2", "An alliance without players")
    c = war.choices()[0]
    assert c["who"] in TA and {o["id"] for o in c["options"]} == {"uk", "france", "russia", "ottoman"}
    _all(war, lambda c: "russia" if any(o["id"] == "russia" for o in c["options"]) else None)
    assert war.at("alliance.te_committed", "russia_alliance")


def test_no_player_in_either_alliance_rolls_the_pair(war):
    war.board(lambda ms: [dict(m, space="alliance.neutral") if m["type"].endswith("_alliance") else m for m in ms])
    war.dice = [6]
    _push(war, "gw_empty", "25.2.2", "An alliance without players")
    assert war.at("alliance.ta_committed", "germany_alliance") and war.at("alliance.te_committed", "austria_alliance")


def test_a_neutral_player_that_joins_redeploys_and_deploys_free(war):
    gw = war.gw
    assert "ottoman" in gw["neutral"]
    sq = copy.deepcopy(_gv(war.db, war.gid)["ie_seq"])
    JOIN.enters(sq["gw"], sq["war"], war.ms, "ottoman", "ta")
    war.gv(ie_seq=sq)
    assert "ottoman" in war.gw["sides"]["ta"] and "ottoman" in ORDER.order_of(war.gw["slots"])
    assert not any(ORDER.is_bonus(x) for x in war.gw["slots"])           # 3 against 3: no bonus impulse is left
    _push(war, "gw_joined", "29.3", "A neutral player joins", who="ottoman", power="ottoman", side="ta")
    who = {c["who"] for c in war.choices()}
    assert who <= {"ottoman"}
    _all(war)
    assert war.at("alliance.ta_aligned", "ottoman_alliance") and "by hand" not in _said(war)


def test_a_neutral_player_that_stays_may_give_a_cp(war, monkeypatch):
    monkeypatch.setattr(JOIN, "giving", lambda v, p: ["germany"])
    _push(war, "gw_stays", "29.3", "A neutral player stays out", who="ottoman", power="ottoman")
    _all(war, lambda c: "germany" if any(o["id"] == "germany" for o in c["options"]) else "done")
    assert war.gw["bonus_cp"] == {"germany": 1}


def test_war_on_a_neutral_minor_brings_it_in_on_the_other_side(war):
    g = war.db.get(cm.CastleGame, war.gid)
    can = JOIN.attackable(EV.View(war.db, g), "germany")
    assert can and "france" not in can and "ottoman" not in can          # 32.3: never a neutral player
    war.turn("germany")
    war.act("germany", "gw_declare", target=can[0])
    _all(war)
    assert war.rel().relation("germany", can[0]) == "enemy" or "stays out" in _said(war), can[0]


def test_units_that_share_a_space_with_rebels_displace_at_the_outbreak(war):
    """32.5: the Great War has no space shared with rebels."""
    b = C.real()
    sid = next(m["space"] for m in war.ms if m["type"].startswith("austria_army") and m["space"] in b.spaces)
    war.put("rebel_army", sid) if "rebel_army" in b.pieces else war.put(next(t for t, pc in b.pieces.items() if pc.get("power") == "rebels"
                                                                              and pc.get("group") == "army"), sid)
    _push(war, "gw_rebels", "32.5", "Rebels")
    _all(war)
    assert "32.5" in _said(war)
    assert not [m for m in war.at(sid) if str(m["type"]).startswith("austria_army")]


def test_the_uk_s_rapid_deployment(war):
    """33.2: a naval movement action, asked of the UK alone, that it may let go."""
    _push(war, "gw_rapid", "33.2", "Rapid Deployment", who="uk")
    assert {c["who"] for c in war.choices()} <= {"uk"}
    _all(war)
    assert "by hand" not in _said(war)


def _ships(war, *at):
    b = C.real()
    war.board(lambda ms: [m for m in ms if b.group(m) != "naval"])
    for t, s in at:
        war.put(t, s)


def test_rapid_deployment_may_reach_enemy_ships_and_four_ships_fit_in_a_port(war):
    """33.2 "one free naval movement action"; 15.1: they fight as the maneuver begins; 5.5.4: 4 naval units in a port."""
    from app.castle.games.ie import gw_out as OUT
    _ships(war, ("uk_sq", "north_atlantic"), ("germany_sq", "baltic"))
    row = OUT._moves(EV.View(war.db, war.db.get(cm.CastleGame, war.gid)), [], False)[0]
    assert "baltic" in row["to"] and "baltic" not in row["ports"]
    port = next(s for s in row["ports"])
    war.db.expire_all()
    for n, fits in ((3, True), (4, False)):
        _ships(war, ("uk_sq", "north_atlantic"), *[("france_sq", port)] * n)
        rows = OUT._moves(EV.View(war.db, war.db.get(cm.CastleGame, war.gid)), [], False)
        assert (port in rows[0]["to"]) is fits
    _ships(war, ("uk_sq", "north_atlantic"), ("germany_sq", "baltic"))
    _push(war, "gw_rapid", "33.2", "Rapid Deployment", who="uk")
    _all(war, lambda c: next((o["id"] for o in c["options"] if o["id"].startswith("north_atlantic|") or o["id"] == "baltic"), None))
    assert war.war.get("opening") == ["baltic"] or _gv(war.db, war.gid).get("ie_naval")


def test_opposing_ships_in_a_box_fight_as_a_great_war_turn_s_maneuver_begins(war):
    from app.castle.games.ie import war_extra as EXTRA
    _ships(war, ("uk_sq", "baltic"), ("germany_sq", "baltic"))
    g = war.db.get(cm.CastleGame, war.gid)
    assert EXTRA.gw_opening(war.db, g, None, "test") == ["baltic"]
    GWDB.run(war.db, g, None, "test")
    war.db.commit()
    nb = _gv(war.db, war.gid)["ie_naval"]
    assert nb["space"] == "baltic" and nb["opening"] and "fight first (15.1)" in _all_lines(war)
    assert war.gw["stage"] == "maneuver" and not war.war.get("opening")


def test_the_crisis_leaves_choices_only_where_there_are_some():
    gw = {"sides": {"ta": ["germany"], "te": ["uk"]}, "neutral": ["ottoman"], "crisis": {"gw": True}}
    assert not JOIN.crisis_asks(gw)
    assert JOIN.crisis_asks(dict(gw, crisis={"gw": True, "ask": ["balkan"]}))
    assert JOIN.crisis_asks(dict(gw, crisis={"gw": True, "border": True}))
    assert not JOIN.crisis_asks(dict(gw, crisis={"gw": False, "ask": ["balkan"]}))


# ── what stays as it was, and what stays secret ──────────────────────────────

def test_a_game_without_the_switch_keeps_the_table_s_way(war):
    """No "gw" in ie_auto: no slots offered, no procedure, the notes by hand and today's battles."""
    _west(war, fort=1)
    gv = dict(_gv(war.db, war.gid))
    gv[S.AUTO_KEY] = [x for x in gv[S.AUTO_KEY] if x != "gw"]
    war.gv(**{S.AUTO_KEY: gv[S.AUTO_KEY]})
    gv = _gv(war.db, war.gid)
    assert TR.marked(gv) == set() and TR.sweep(gv, copy.deepcopy(gv["ie_markers"])) == []
    w = WM.WarWorld(gv, "germany", 1, None, war.war)
    assert not TR.inside(w, "champagne") and TR.us_problem(w, "uk", "war_battle", {"from": "canada", "to": "the_south"}) is None
    r = war.act("germany", "war_battle", ok=None, **{"from": "champagne", "to": "champagne"})
    assert r.status_code == 400 and "only against rebels" in r.text


def test_only_its_player_answers_a_choice_and_it_tells_nothing_of_the_hands(war):
    """The questions of the Great War name counters and spaces of the board, never a card held."""
    war.hold("germany", "IE-302")
    war.turn("germany")
    war.act("germany", "gw_action", what="draft")
    c = war.choices()[0]
    assert c["who"] == "germany" and "IE-302" not in str(c) and "Submarines" not in str(c)
    r = war.act("uk", "end_choice", ok=None, id=c["id"], picks=[c["options"][0]["id"]])
    assert r.status_code in (400, 403)
    panel = war.api(SEAT["uk"])("GET", f"/games/{war.gid}/ie/gw/panel", params={"faction": "uk"}).json()
    assert "IE-302" not in str(panel) and c["id"] not in str(panel["choices"])
    war.admin("POST", f"/games/{war.gid}/ie/action", params={"faction": "germany"},
              json={"kind": "end_choice", "args": {"id": c["id"], "picks": ["no"]}})       # the moderator answers for anyone
    assert not war.choices()


def test_a_trench_marker_the_moderator_sets_stays_until_both_sides_are_there(war):
    _clear(war, "champagne", group=("army", "ec", "ef", "fort"))
    g = lambda: war.db.get(cm.CastleGame, war.gid)
    hand = lambda: _gv(war.db, war.gid)["ie_seq"]["gw"].get("trench_hand")
    war.db.expire_all()
    war.admin("POST", f"/games/{war.gid}/ie/action", {"kind": "gw_trench", "args": {"space": "champagne", "state": "deadlock"}},
              params={"faction": "germany"})
    war.db.expire_all()
    assert war.at("champagne", "trench_battle") and hand() == ["champagne"]
    war.put("germany_army_1", "champagne")
    war.put("france_army_3", "champagne")
    war.db.expire_all()
    assert GWDB._trench_sweep(war.db, g()) == [] and hand() == []
    war.db.commit()
    war.board(lambda ms: [m for m in ms if not (m["space"] == "champagne" and m["type"].startswith("france"))])
    war.db.expire_all()
    assert any("28.1.5" in x for x in GWDB._trench_sweep(war.db, g()))
    war.db.commit()
    assert not war.at("champagne", "trench_battle")
