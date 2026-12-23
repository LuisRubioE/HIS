"""IE-5, the war's loose ends (games/ie/war_loose.py; docs/CASTLE_IE_REGLAS_DISENO.md, IE-5): the
free battle buttons in a war's maneuver (the war's battle action, or refused), K-3 (a broken
LoC at the start of a war impulse, 5.6.2), the reserves deployed in a war going home at the
demobilization (17.0), the war budget and initiative markers (14.3), a belligerent's peacetime
moves in its war's maneuver (15.2, H-19) and a negotiated peace's terms (15.5, H-32). Each
automatic part only with "war" in ie_auto; a game without the sequence, or with no war in its
maneuver, is untouched."""
import copy

from app.castle import models as cm
from app.castle.games.ie import war_loose as LOOSE

from .test_ie_war_moves import (POWERS, _act, _at, _edit, _gv, _journal, _markers, _move, _pl, _set,  # noqa: F401
                                _war, _war_game, _players)
from tests.seeding import IE_WARN  # noqa: E402

IE_RULES = IE_WARN      # written for the "warn" start (tests/conftest.py, new_game)

NON_AUTO = ["end", "move"]           # a game that had the sequence before IE-5: no "war" in ie_auto


def _land(api, gid, f, att, dfn, ok=True):
    return api("POST", f"/games/{gid}/ie/land-battle", params={"faction": f}, json={"att": att, "dfn": dfn}, ok=ok)


def _naval(api, gid, f, space, against=(), ok=True):
    return api("POST", f"/games/{gid}/ie/naval-battle", params={"faction": f},
               json={"space": space, "against": list(against)}, ok=ok)


def _westphalia(db, gid):
    _edit(db, gid, add=[{"type": "germany_army_3", "space": "westphalia"}])


def _answer_all(admin_api, db, gid, limit=30):
    """Every choice the war's peace opens, answered with its default (the moderator may)."""
    for _ in range(limit):
        st = _gv(db, gid)["ie_seq"]
        ch = next((p for p in st.get("pending") or [] if p.get("what") == "choice"), None)
        if ch is None:
            return
        who = ch["who"] if ch["who"] in POWERS else "germany"
        _act(admin_api, gid, who, "end_choice", id=ch["id"], picks=list(ch.get("default") or []))
    raise AssertionError("the peace's choices did not end")


# ── 1. the free battle buttons (15.2.6, 15.2.1) ──────────────────────────────

def test_a_belligerents_free_land_battle_is_the_wars_battle_action(new_game, admin_api, db):
    gid = _war_game(new_game, admin_api, db, rules={"war": "enforce"})
    _westphalia(db, gid)
    r = _land(_pl("germany"), gid, "germany", "westphalia", "alsace_lorraine").json()
    assert r["att"] == "westphalia" and r["war_action"]["budget"] == 4
    w = _war(db, gid)
    assert w["budget"]["germany"] == 4 and w["impulse"]["battle"]["dfn"] == "alsace_lorraine"
    assert _gv(db, gid)["ie_battle"]["att"] == "westphalia"
    assert _journal(db, gid, "ie_war_battle")[-1].action_data["step"] == "start"
    # called off before the dice: the war impulse is not spent (5b's own hook)
    _pl("germany")("POST", f"/games/{gid}/ie/land-battle/cancel", params={"faction": "germany"})
    assert _war(db, gid)["budget"]["germany"] == 5


def test_out_of_turn_a_free_land_battle_is_refused_in_enforce_noted_in_warn_never_the_moderator(new_game, admin_api,
                                                                                               db):
    gid = _war_game(new_game, admin_api, db, rules={"war": "enforce"})
    _westphalia(db, gid)
    r = _land(_pl("france"), gid, "france", "alsace_lorraine", "westphalia", ok=False)
    assert r.status_code == 400 and "Germany's war impulse" in r.json()["detail"] and "15.2.6" in r.json()["detail"]
    assert not _gv(db, gid).get("ie_battle")
    # the moderator is never refused: the free battle, as before (no war CP)
    _land(admin_api, gid, "france", "alsace_lorraine", "westphalia")
    assert _gv(db, gid)["ie_battle"]["attacker"] == "france" and _war(db, gid)["budget"]["france"] == 5
    # "warn": the war's battle action, with the warning noted
    gid = _war_game(new_game, admin_api, db)
    _westphalia(db, gid)
    r = _land(_pl("france"), gid, "france", "alsace_lorraine", "westphalia").json()
    assert any("Germany's war impulse" in w for w in r["war_action"]["warnings"])
    assert _war(db, gid)["budget"]["france"] == 4


def test_outside_a_maneuver_the_free_battles_are_as_before(new_game, admin_api, db):
    gid = _war_game(new_game, admin_api, db, rules={"war": "enforce"})
    _westphalia(db, gid)
    st = copy.deepcopy(_gv(db, gid)["ie_seq"])
    st["war"] = {"attacker": "germany", "n": st["war"]["n"]}            # IE-1's war, played by hand
    _set(db, gid, ie_seq=st)
    r = _land(_pl("germany"), gid, "germany", "westphalia", "alsace_lorraine").json()
    assert r["att"] == "westphalia" and "war_action" not in r
    assert _gv(db, gid)["ie_seq"]["war"] == st["war"]


def test_a_game_without_the_sequence_keeps_its_free_battles(new_game, admin_api, db):
    gid = new_game("ie")["id"]
    db.expire_all()
    g = db.get(cm.CastleGame, gid)
    g.game_variables = {k: v for k, v in g.game_variables.items() if k != "ie_seq"}
    db.commit()
    _edit(db, gid, add=[{"type": "germany_army_3", "space": "westphalia"}])
    r = _land(_pl("germany"), gid, "germany", "westphalia", "alsace_lorraine").json()
    assert r["att"] == "westphalia" and "war_action" not in r and "ie_seq" not in _gv(db, gid)


def test_a_free_naval_battle_comes_from_a_war_naval_move(new_game, admin_api, db):
    """Without "war" in ie_auto the battle a naval move stopped for is started from the map: the
    free button is then accepted; one with no naval move behind it is refused (enforce)."""
    gid = _war_game(new_game, admin_api, db, attacker="uk", defender="france", auto=NON_AUTO,
                    rules={"war": "enforce"})
    _edit(db, gid, add=[{"type": "france_sq", "space": "north_atlantic"}])
    r = _naval(_pl("uk"), gid, "uk", "london", ["france"], ok=False)
    assert r.status_code == 400 and "15.2.1" in r.json()["detail"] and "London" in r.json()["detail"]
    # against a power that is no enemy in this war
    r = _naval(_pl("uk"), gid, "uk", "london", ["austria"], ok=False)
    assert r.status_code == 400
    out = _move(_pl("uk"), gid, "uk", "war_naval", "london", "north_atlantic", ["uk_sq"]).json()
    assert "start it from the map" in out["text"]
    _naval(_pl("uk"), gid, "uk", "north_atlantic", ["france"])
    assert _gv(db, gid)["ie_naval"]["space"] == "north_atlantic"


def test_the_opening_battles_and_the_moderator_are_never_refused(new_game, admin_api, db):
    gid = _war_game(new_game, admin_api, db, attacker="uk", defender="france", auto=NON_AUTO,
                    rules={"war": "enforce"})
    # 15.1: opposing ships already in the same box when the maneuver began
    _edit(db, gid, add=[{"type": "france_sq", "space": "north_atlantic"}, {"type": "uk_sq", "space": "north_atlantic"}])
    _naval(_pl("france"), gid, "france", "north_atlantic", ["uk"])
    assert _gv(db, gid)["ie_naval"]["attacker"] == "france"


# ── 2. K-3: a broken LoC at the start of a war impulse (5.6.2) ───────────────

def _cut_off(db, gid):
    """A German army alone in Burgundy, among French spaces: no LoC."""
    _edit(db, gid, add=[{"type": "germany_army_3", "space": "burgundy"}])


def test_a_stack_with_no_loc_loses_a_step_at_the_start_of_its_war_impulse(new_game, admin_api, db):
    gid = _war_game(new_game, admin_api, db)
    _cut_off(db, gid)
    _act(_pl("germany"), gid, "germany", "war_jno")              # France's war impulse begins: nothing cut off
    assert not _journal(db, gid, "ie_war_loc")
    army = lambda: next(m for m in _markers(db, gid) if m["type"] == "germany_army_3")  # noqa: E731
    assert not army().get("face")
    _act(_pl("france"), gid, "france", "war_jno")                # Germany's war impulse begins: K-3
    assert army()["face"] == 1 and army()["space"] == "burgundy"
    line = _journal(db, gid, "ie_war_loc")[-1].action_data
    assert line["faction"] == "germany" and "Burgundy" in line["text"] and "K-3" in line["text"]
    # the same impulse is not checked twice; the next one eliminates the reduced army
    _act(_pl("germany"), gid, "germany", "war_jno")
    assert len(_journal(db, gid, "ie_war_loc")) == 1
    _act(_pl("france"), gid, "france", "war_jno")
    assert _at(db, gid, "germany_army_3") == []
    assert len(_journal(db, gid, "ie_war_loc")) == 2


def test_without_war_in_ie_auto_k3_is_a_line_for_the_table(new_game, admin_api, db):
    gid = _war_game(new_game, admin_api, db, auto=NON_AUTO)
    _cut_off(db, gid)
    _act(_pl("germany"), gid, "germany", "war_jno")
    before = copy.deepcopy(_markers(db, gid))
    _act(_pl("france"), gid, "france", "war_jno")
    after = _markers(db, gid)
    assert after == before                                       # nothing moves by itself
    line = _journal(db, gid, "ie_war_loc")[-1].action_data
    assert "the table takes it" in line["text"]


# ── 3. the reserves deployed go home at the demobilization (17.0) ────────────

def test_deployed_reserves_are_marked_and_go_home_at_the_peace(new_game, admin_api, db):
    gid = _war_game(new_game, admin_api, db)
    _move(_pl("germany"), gid, "germany", "war_deploy", "pd.germany.reserve", "berlin", ["germany_army_6"])
    m = next(m for m in _markers(db, gid) if m["type"] == "germany_army_6")
    assert m["space"] == "berlin" and m["reserve"] is True
    _act(_pl("france"), gid, "france", "war_end", how="surrender")
    _answer_all(admin_api, db, gid)
    assert _war(db, gid)["stage"] == "over"
    m = next(m for m in _markers(db, gid) if m["type"] == "germany_army_6")
    assert m["space"] == "pd.germany.reserve" and "reserve" not in m


# ── 4. the war budget and initiative markers (14.3) ──────────────────────────

def test_the_budget_and_initiative_markers_follow_the_war(new_game, admin_api, db):
    gid = _war_game(new_game, admin_api, db)
    # a German war budget counter the table put on its display: taken over, never doubled
    _edit(db, gid, add=[{"type": "germany_wb", "space": "pd.germany.stability.2"}])
    _act(_pl("germany"), gid, "germany", "war_jno")
    ms = _markers(db, gid)
    wb = [m for m in ms if m["type"] == "germany_wb"]
    assert len(wb) == 1 and wb[0]["space"] == "pd.germany.stability.4" and wb[0]["ie_war"]
    assert [m["space"] for m in ms if m["type"] == "france_wb"] == ["pd.france.industry.5"]
    assert _at(db, gid, "germany_initiative") == ["initiative.1"] and _at(db, gid, "france_initiative") == ["initiative.2"]
    # the war over: the counters come off
    _act(_pl("france"), gid, "france", "war_end", how="surrender")
    for t in ("germany_wb", "france_wb", "germany_initiative", "france_initiative"):
        assert _at(db, gid, t) == [], t


def test_the_markers_pure_function_leaves_the_great_war_board_alone():
    war = {"stage": "maneuver", "n": 1, "initiative": ["germany", "italy", "france"],
           "budget": {"germany": 0, "france": 12, "italy": 2}}
    cells = {"pd.france.industry.7", "pd.france.tkeys.12", "initiative.1", "initiative.2", "initiative.3"}
    ms = [{"type": "germany_wb", "space": "gw.war_budget.3"}]
    out = LOOSE.markers_for(ms, war, cells)
    assert {"type": "germany_wb", "space": "gw.war_budget.3"} in out          # the table's, on the GW board
    assert [m["space"] for m in out if m["type"] == "france_wb"] == ["pd.france.tkeys.12"]
    assert [m["space"] for m in out if m["type"] == "france_initiative"] == ["initiative.3"]   # Italy is 2nd
    assert not [m for m in out if m["type"] == "italy_wb"]
    assert LOOSE.markers_for(out, dict(war, stage="ended"), cells) == ms


def test_without_war_in_ie_auto_the_markers_stay_where_the_table_put_them(new_game, admin_api, db):
    gid = _war_game(new_game, admin_api, db, auto=NON_AUTO)
    before = [m for m in _markers(db, gid)]
    _act(_pl("germany"), gid, "germany", "war_jno")
    assert not [m for m in _markers(db, gid) if m["type"].endswith(("_wb", "_initiative"))]
    assert [m for m in _markers(db, gid) if m["type"] != "germany_jno"] == \
        [m for m in before if m["type"] != "germany_jno"]


# ── 5. a belligerent's peacetime moves in its war's maneuver (15.2, H-19) ───

def _panel(api, gid, f, place):
    return api("GET", f"/games/{gid}/ie/place/actions", params={"faction": f, "place": place}).json()


def test_a_belligerents_peacetime_moves_are_refused_with_the_reason(new_game, admin_api, db):
    gid = _war_game(new_game, admin_api, db, rules={"war": "enforce"})
    p = _panel(_pl("germany"), gid, "germany", "berlin")
    mv = p["move"]
    assert mv["on"] and not mv["units"] and not mv["modes"] and "H-19" in mv["war_only"]["why"]
    # a power out of the war, and the moderator, as before
    assert "war_only" not in _panel(_pl("austria"), gid, "austria", "vienna")["move"]
    assert "war_only" not in _panel(admin_api, gid, "germany", "berlin")["move"]
    r = _act(_pl("germany"), gid, "germany", "redeploy", ok=False,
             **{"from": "berlin", "to": "prussia", "picks": ["germany_army_1"]})
    assert r.status_code == 400 and r.json()["detail"] == mv["war_only"]["why"]       # P1: the panel's reason
    # "warn": the POST notes it (the panel still sends the belligerent to the War slot)
    gid = _war_game(new_game, admin_api, db)
    out = _act(_pl("germany"), gid, "germany", "redeploy",
               **{"from": "berlin", "to": "prussia", "picks": ["germany_army_1"]}).json()
    assert any("H-19" in w for w in out["warnings"])


# ── 6. a negotiated peace's terms (15.5, H-32) ───────────────────────────────

def test_a_negotiated_peace_records_its_terms_and_the_peace_gives_them(new_game, admin_api, db):
    gid = _war_game(new_game, admin_api, db, rules={"war": "enforce"})
    ge, fr = _pl("germany"), _pl("france")
    r = _act(ge, gid, "germany", "war_end", ok=False, how="negotiated", winner="attacker", options=3)
    assert r.status_code == 400 and "0 to 2" in r.json()["detail"]
    r = _act(ge, gid, "germany", "war_end", ok=False, how="negotiated", options=1)
    assert r.status_code == 400 and "Name the side" in r.json()["detail"]
    out = _act(ge, gid, "germany", "war_end", how="negotiated", winner="attacker", options=1,
               terms="Alsace-Lorraine to Germany").json()
    assert out["offer"]["deal"] == {"winner": "attacker", "options": 1, "terms": "Alsace-Lorraine to Germany"}
    v = fr("GET", f"/games/{gid}/ie/war/panel", params={"faction": "france"}).json()
    assert v["negotiate"]["theirs"]["by"] == "germany" and v["negotiate"]["accept"]["ok"]
    assert "Alsace-Lorraine to Germany" in v["negotiate"]["text"]
    assert _pl("austria")("GET", f"/games/{gid}/ie/war/panel", params={"faction": "austria"}).json().get("negotiate") is None
    # different terms are a counter-offer, not an acceptance
    out = _act(fr, gid, "france", "war_end", how="negotiated", winner=None, options=0, terms="status quo").json()
    assert out["offer"]["by"] == "france" and _war(db, gid)["stage"] == "maneuver"
    # Germany accepts France's terms as made
    _act(ge, gid, "germany", "war_end", how="negotiated")
    res = _war(db, gid)["result"]
    assert res["how"] == "negotiated" and res["winner"] is None and res["options"] == 0 and res["terms"] == "status quo"


def test_a_negotiated_peace_with_options_opens_the_treaty(new_game, admin_api, db):
    gid = _war_game(new_game, admin_api, db)
    _act(_pl("germany"), gid, "germany", "war_end", how="negotiated", winner="attacker", options=1, terms="a colony")
    _act(_pl("france"), gid, "france", "war_end", how="negotiated")
    w = _gv(db, gid)["ie_seq"].get("war") or {}
    vic = (w.get("peace") or {}).get("victory") or {}
    assert vic.get("type") == "negotiated" and vic.get("winner") == "attacker" and vic.get("options") == 1
    assert vic.get("terms") == "a colony"
    texts = [j.action_data.get("text") or "" for j in _journal(db, gid, "ie_war_step")]
    assert any("binding" in t and "a colony" in t for t in texts)
