"""Castles of Sand: the boards, the pieces and the 1110 markers (castle/games/cos/board.py)."""
import collections
import os

from app.castle import models as cm
from app.castle.games.cos import board as COSB
from app.castle.games.cos.relations import MINORS

_STATIC = os.path.join(os.path.dirname(COSB._DEF_PATH), "..", "img")


def test_the_definition_has_the_boards_the_locations_and_the_pictures():
    d = COSB.definition()
    pictured = {k for k, b in d["boards"].items() if not b.get("virtual")}
    assert pictured == {"map", "trade", "jerusalem", "antioch", "artoquids", "fatimids", "byzantium", "seljuk"}
    assert set(d["boards"]) - pictured == {f"nobles-{p}" for p in pictured - {"map", "trade"}} | \
        {f"nobles-{m}" for m in MINORS} | {"nobles-minors", "nobles-holy"}
    assert (d["boards"]["map"]["w"], d["boards"]["map"]["h"]) == (2016, 3168)
    locs = d["locations"]
    assert len(locs) == 242 and len({l["id"] for l in locs}) == 242
    names = {l["name"] for l in locs}
    assert {"Constantinople", "Iconium", "Antioch", "Mardin", "Jerusalem", "Fustat", "Laodicea on the Lycus"} <= names
    assert all(0 <= l["x"] <= 2016 and 0 <= l["y"] <= 3168 for l in locs)
    # every picture the catalogue names is in the static folder
    for b in d["boards"].values():
        if b.get("virtual"):
            continue
        for f in list(b["image"].values()) + ([b["situation"]] if b.get("situation") else []):
            assert os.path.exists(os.path.join(_STATIC, f)), f
    for pid, pc in d["pieces"].items():
        assert pc.get("draw") or pc["f"], pid
        for f in pc.get("f", []):
            assert os.path.exists(os.path.join(_STATIC, "cos", "p", f)), f
    grouped = [p for g in d["groups"] for p in g["p"]]
    old = {k for k, pc in d["pieces"].items() if pc.get("old")}         # no longer offered (30 Dec 2026); a game may have them
    assert old == {"trade-disrupted-tile", "depletion-tile-1", "depleted-tile-1"}
    assert sorted(grouped) == sorted(set(d["pieces"]) - old)


def test_where_names_the_nearest_location():
    ic = COSB.location("iconium")
    assert COSB.where("map", ic["x"] + 10, ic["y"] - 8) == "Iconium"
    assert COSB.where("map", 5, 5) == "the map"
    assert COSB.where("byzantium", 100, 100) == "the Empire of Byzantium board"
    assert COSB.where("trade", 100, 100) == "the Agreement Board"


def _game(new_game, db):
    g = new_game("cos")
    return g, db.get(cm.CastleGame, g["id"])


# the TTS set-up (setup_1110_tts.json, from the 17 Dec 2026 save) plus the
# three fervor markers the server places itself, and the 138 counters of the nobles
# (setup_1110_nobles.json: their units, stack markers and econ)
N_1110 = 1031 + 138


def test_a_new_game_has_the_1110_markers(new_game, db):
    g, game = _game(new_game, db)
    gv = game.game_variables
    st = gv["cos_board"]
    assert st["seq"] == len(st["pieces"]) == N_1110
    assert sorted(m["id"] for m in st["pieces"]) == list(range(1, N_1110 + 1))
    on = collections.Counter(m["b"] for m in st["pieces"] if not m["b"].startswith("nobles-"))
    assert N_1110 - sum(on.values()) == 138                     # the nobles', in tests/test_cos_noble_cards.py
    assert on == {"map": 684, "trade": 98, "byzantium": 49, "seljuk": 44,
                  "fatimids": 44, "artoquids": 39, "antioch": 37, "jerusalem": 36}
    d = COSB.definition()
    for m in st["pieces"]:
        assert m["p"] in d["pieces"], m
        b = d["boards"][m["b"]]
        assert 0 <= m["x"] <= b["w"] and 0 <= m["y"] <= b["h"], m
    n = collections.Counter(m["p"] for m in st["pieces"])
    # one counter once; militia as many as the module has; at most 8 of each
    # stack marker (Daniel Hartsig, 18 Dec 2026)
    kind = {p: grp["id"] for grp in d["groups"] for p in grp["p"]}
    assert all(v == 1 for p, v in n.items() if kind[p] in ("a1", "b1", "b2", "c1"))
    # the module has more of a few counters than the sheets (Daniel Hartsig, 31 Dec 2026: "TTS is correct"):
    # six Byzantine heavy infantry of Anatolia, two of them in the reserve
    heavy = [m for m in st["pieces"] if m["p"] in ("b1-122", "b1-123", "b1-124", "b1-125", "b1-122-5", "b1-122-6")]
    assert len(heavy) == 6 and sum(m["b"] == "map" for m in heavy) == 2
    assert all(COSB.cap(m["p"]) == 1 for m in heavy)
    import json
    with open(COSB._CAPS_PATH, encoding="utf-8") as f:
        caps = json.load(f)
    # the board's caps agree with the set-up: a militia's cap is its TTS count
    assert COSB.cap("militia-anatolia-orthadox") == 24 and COSB.cap("b1-077") == 1
    assert all(v <= caps["militia"][p] for p, v in n.items() if kind[p] == "militia")
    assert n["militia-anatolia-orthadox"] == caps["militia"]["militia-anatolia-orthadox"] == 24
    assert all(v <= 9 for p, v in n.items() if kind[p] == "stacks") and n["byz-1"] == 9 and n["byz-10"] == 8
    near = lambda m, at, r=12: m["b"] == "map" and abs(m["x"] - at[0]) < r and abs(m["y"] - at[1]) < r
    # the module's year and Baghdad markers; the server's fervor markers
    assert any(near(m, COSB._YEAR_1110) for m in st["pieces"] if m["p"] == "turn-token")
    assert any(near(m, COSB._BAGHDAD_CENTRAL) for m in st["pieces"] if m["p"] == "baghdad-policy-token")
    assert n["baghdad-policy-token"] == 1
    assert n["fervor-christian"] == n["fervor-sunni"] == n["fervor-shia"] == 1
    fervor = {m["p"]: (m["x"], m["y"]) for m in st["pieces"] if m["p"].startswith("fervor-")}
    assert fervor["fervor-sunni"] == (COSB._FERVOR_BOX_X[1], COSB._FERVOR_ROW_Y["sunni"])
    # Italian Quarters as the module has them: Gibelet and Arsuf are not on the 2026 map
    assert (n["iq-pisa"], n["iq-genoa"], n["iq-venice"]) == (2, 5, 6)
    acre = [m for m in st["pieces"] if m["p"].startswith("iq-") and COSB.where("map", m["x"], m["y"]) == "Acre"]
    assert sorted(m["p"] for m in acre) == ["iq-genoa", "iq-venice"]
    assert len({(m["x"], m["y"]) for m in acre}) == 2                      # side by side, both visible
    # Damascus besieges Baalbek (1 breach); the Holy Warriors aim at Beirut, then Sidon
    where = collections.defaultdict(list)
    for m in st["pieces"]:
        if m["b"] == "map":
            where[m["p"]].append(COSB.where("map", m["x"], m["y"]))
    assert where["breach-tile-1"] == ["Baalbek"] and "Baalbek" in where["invested"]
    assert sorted(where["holy-war-crusade-1-secondary"]) == ["Beirut", "Sidon"]
    # stack markers on the control blocks of the map, nobles on their locations
    assert "Antioch" in where["ant-1"] and "Constantinople" in where["byz-1"]
    # the faction boards: the VP markers on the boxes the boards mark for 1110
    vp = [(m["x"], m["y"]) for m in st["pieces"] if m["b"] == "byzantium" and m["p"] == "ctl-byzantium"]
    for box in ((100.7, 157.9), (158.0, 201.4), (158.0, 244.3), (100.9, 287.3), (100.9, 327.8)):
        assert any(abs(x - box[0]) < 8 and abs(y - box[1]) < 8 for x, y in vp), box
    # the Agreement Board: the agreements' flags and the bonus markers
    trade = collections.Counter(m["p"] for m in st["pieces"] if m["b"] == "trade")
    assert trade["plus-1-tile"] == 21 and trade["ctl-fatimids"] == 16
    # the minors' flags are in the catalogue (24 Dec 2026): 51 on the boards, and none
    # changes the owner printed under it
    assert sum(v for p, v in n.items() if p[4:] in MINORS and p != "ctl-danishmends") == 51
    from app.castle.games.cos import control as COSC
    ctl = COSC.control(gv)
    assert ctl["tripoli"]["owner"] == "tripoli" and all(c["owner"] == c["printed"] for c in ctl.values() if c["owner"])
    # the treasuries of the v20261201 faction boards and Scenarios guide
    assert gv["cos"]["treasury"] == {"byzantium": 80, "fatimids": 80, "seljuk": 20,
                                     "antioch": 20, "jerusalem": 20, "artoquids": 20}
    # the Command Points printed on each faction board for 1110
    assert gv["cos"]["cp"] == {"byzantium": 5, "seljuk": 12, "antioch": 11, "artoquids": 10, "jerusalem": 12, "fatimids": 2}
    todo = gv["cos"]["setup_todo"]
    assert gv["cos"]["setup_done"] == [] and len(todo) == 10
    assert any("King of Norway" in t for t in todo) and todo[0].startswith("Byzantium: 12 depletion, 8 devastation and 4 unrest")
    assert any(t.startswith("Available mercenaries by theater") and "Sinai: one each of Sudanese" in t for t in todo)
    assert any("5 on each embassy" in t for t in todo) and not any("Kara" in t for t in todo)
    assert not any(t.startswith("Nobles:") for t in todo)        # on their boards since 30 Dec 2026
    logs = db.query(cm.CastleActionLog).filter_by(game_id=game.id, action_type="cos_board_1110").order_by(cm.CastleActionLog.id).all()
    assert len(logs) == 1


def test_the_tts_set_up_without_the_module_pieces():
    """Without the module's pieces the server places its own markers."""
    gv = {}
    COSB.tts_1110.cache_clear()
    orig = COSB._TTS_PATH
    import json, tempfile
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump({"pieces": []}, f)
    try:
        COSB._TTS_PATH = f.name
        rep = COSB.set_up_1110(gv)
    finally:
        COSB._TTS_PATH = orig
        COSB.tts_1110.cache_clear()
        os.unlink(f.name)
    n = collections.Counter(m["p"] for m in gv["cos_board"]["pieces"])
    assert n["turn-token"] == 2 and n["baghdad-policy-token"] == 1 and n["breach-tile-1"] == 1
    assert (n["iq-pisa"], n["iq-genoa"], n["iq-venice"]) == (2, 5, 6) and rep["placed"] == 22
    where = {m["p"]: COSB.where("map", m["x"], m["y"]) for m in gv["cos_board"]["pieces"]}
    assert (where["holy-war-crusade-1"], where["holy-war-crusade-1-secondary"]) == ("Beirut", "Sidon")
    assert rep["missing_places"] == []            # the v20261201 guide's places are all on the map


def _free_a1() -> str:
    """A unit counter the 1110 set-up leaves off the boards (each counter is there once)."""
    on = {m["p"] for m in COSB.tts_1110()}
    return next(p for g in COSB.definition()["groups"] if g["id"] == "a1" for p in g["p"] if p not in on)


def test_pieces_are_placed_moved_flipped_and_taken_off(new_game, db, player_api):
    g, game = _game(new_game, db)
    free = _free_a1()
    api = player_api("p1")                                                    # Jerusalem
    ic = COSB.location("iconium")
    r = api("POST", f"/games/{g['id']}/cos/board", params={"faction": "jerusalem"}, json={"ops": [
        {"op": "add", "p": free, "b": "map", "x": ic["x"], "y": ic["y"]},
        {"op": "add", "p": "fort-tile", "b": "byzantium", "x": 100, "y": 50},
    ]}).json()
    assert r["refused"] == []
    a, fort = r["board"]["pieces"][-2:]
    assert (a["id"], fort["id"]) == (N_1110 + 1, N_1110 + 2) and a["p"] == free and fort["b"] == "byzantium"
    db.expire_all()
    log = db.query(cm.CastleActionLog).filter_by(game_id=game.id, action_type="cos_board").one()
    assert log.action_data["lines"] == [f"placed {free.upper()} in Iconium", "placed Fort Tile in the Empire of Byzantium board"]

    # another player moves one and flips the other; a piece far off the board stops at its edge
    r = player_api("p5")("POST", f"/games/{g['id']}/cos/board", json={"ops": [
        {"op": "move", "id": a["id"], "x": 99999, "y": -5},
        {"op": "flip", "id": fort["id"]},
        {"op": "flip", "id": a["id"]},                       # a unit chit has one side
        {"op": "remove", "id": 99999},
    ]}).json()
    assert r["refused"] == [f"{free.upper()} has one side", "That piece is no longer there"]
    moved = next(m for m in r["board"]["pieces"] if m["id"] == a["id"])
    assert (moved["x"], moved["y"]) == (2016, 0)
    assert next(m for m in r["board"]["pieces"] if m["id"] == fort["id"])["f"] == 1

    r = api("POST", f"/games/{g['id']}/cos/board", json={"ops": [{"op": "remove", "id": a["id"]}]}).json()
    assert a["id"] not in {m["id"] for m in r["board"]["pieces"]}
    db.expire_all()
    assert len(db.get(cm.CastleGame, g["id"]).game_variables["cos_board"]["pieces"]) == N_1110 + 1


def test_bad_operations_are_refused(new_game, db, player_api):
    g, game = _game(new_game, db)
    api = player_api("p2")
    r = api("POST", f"/games/{g['id']}/cos/board", json={"ops": [
        {"op": "add", "p": "no-such-piece", "x": 1, "y": 1},
        {"op": "add", "p": "econ-1", "b": "moon", "x": 1, "y": 1},
        {"op": "add", "p": "econ-1", "x": "a", "y": 1},
        {"op": "explode", "id": 1},
    ]}).json()
    assert len(r["refused"]) == 4 and len(r["board"]["pieces"]) == N_1110
    assert api("POST", f"/games/{g['id']}/cos/board", json={"ops": []}, ok=False).status_code == 400
    # only the game's players change its board
    assert player_api("p7")("POST", f"/games/{g['id']}/cos/board", ok=False,
                            json={"ops": [{"op": "remove", "id": 1}]}).status_code == 403
    # and only through the operations: a whole-variables save leaves it alone
    api("PATCH", f"/games/{g['id']}/variables", json={"game_variables": {"cos_board": {"seq": 0, "pieces": []}}})
    db.expire_all()
    assert len(db.get(cm.CastleGame, g["id"]).game_variables["cos_board"]["pieces"]) == N_1110


def test_the_board_route_is_for_castles_of_sand_only(new_game, player_api):
    g = new_game("tm")
    r = player_api("p1")("POST", f"/games/{g['id']}/cos/board", ok=False, json={"ops": [{"op": "remove", "id": 1}]})
    assert r.status_code == 400


def test_the_treasury(new_game, db, player_api):
    g, game = _game(new_game, db)
    api = player_api("p5")
    r = api("POST", f"/games/{g['id']}/cos/treasury", params={"faction": "byzantium"},
            json={"power": "byzantium", "value": 85}).json()
    assert r["treasury"]["byzantium"] == 85
    db.expire_all()
    log = db.query(cm.CastleActionLog).filter_by(game_id=game.id, action_type="cos_treasury").one()
    assert (log.action_data["before"], log.action_data["after"]) == (80, 85)
    assert api("POST", f"/games/{g['id']}/cos/treasury", ok=False, json={"power": "mongols", "value": 1}).status_code == 400
    assert api("POST", f"/games/{g['id']}/cos/treasury", ok=False, json={"power": "seljuk", "value": -1}).status_code == 422


def test_the_set_up_list_is_ticked_off_for_all(new_game, db, player_api):
    g, game = _game(new_game, db)
    gid = g["id"]
    y = lambda name, ok=True, **b: player_api(name)("POST", f"/games/{gid}/cos/year", json=b, ok=ok)
    r = y("p2", action="setup", n=0).json()
    assert r["cos"]["setup_done"] == [0] and r["lines"] == ["Set up: Byzantium"]
    y("p5", action="setup", n=3)
    r = y("p2", action="setup", n=0).json()                                  # unticked
    assert r["cos"]["setup_done"] == [3] and r["lines"] == ["Not set up: Byzantium"]
    assert y("p2", ok=False, action="setup", n=99).status_code == 400
    assert player_api("p7")("POST", f"/games/{gid}/cos/year", json={"action": "setup", "n": 1}, ok=False).status_code == 403
    db.expire_all()
    assert db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="cos_setup_item").count() == 3


def test_a_counter_is_on_the_boards_once_and_a_stack_marker_9_times():
    """Daniel Hartsig, 18 and 24 Dec 2026: nobles and units are not unlimited; a stack
    marker number has 9 copies, the last for its noble."""
    gv = {}
    st, lines, bad = COSB.apply_ops(gv, [{"op": "add", "p": "a1-020", "b": "map", "x": 500, "y": 500},
                                      {"op": "add", "p": "a1-020", "b": "map", "x": 520, "y": 500},
                                      {"op": "add", "p": "a1-021", "b": "map", "x": 540, "y": 500}])
    assert [m["p"] for m in st["pieces"]] == ["a1-020", "a1-021"] and len(bad) == 1 and "already" in bad[0]
    ops = [{"op": "add", "p": "byz-1", "b": "map", "x": 600 + k, "y": 600} for k in range(10)]
    st, _, bad = COSB.apply_ops({COSB.KEY: st}, ops)
    assert sum(m["p"] == "byz-1" for m in st["pieces"]) == 9 and len(bad) == 1
    # 20 depletion, devastation and unrest a player; the religions up to their WIN box
    from app.castle.games.cos import vp as V
    assert COSB.cap("unrest") == COSB.cap("devastation") == COSB.cap("depletion") == 6 * 20
    win = {f: V.TRACKS[f]["religious"][-1][0] for f in ("jerusalem", "byzantium", "fatimids", "seljuk")}
    assert [COSB.cap(f"rel-{r}") for r in ("latin", "orthodox", "shia", "sunni", "armenian", "minor")] == [
        win["jerusalem"], win["byzantium"], win["fatimids"], win["seljuk"], 35, None]
    # taken off, it may be placed again; econ has no cap
    one = next(m for m in st["pieces"] if m["p"] == "a1-020")
    st, _, bad = COSB.apply_ops({COSB.KEY: st}, [{"op": "remove", "id": one["id"]},
                                           {"op": "add", "p": "a1-020", "b": "map", "x": 500, "y": 500}]
                             + [{"op": "add", "p": "econ-1", "b": "map", "x": 700, "y": 700}] * 30)
    assert not bad
