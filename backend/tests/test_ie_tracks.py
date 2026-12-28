"""IE key tracks and power projection, worked out by the server from the map
(castle/ie_tracks.py; Phase 2, PR 2). The browser used to move these markers
and the server read them for the hand sizes."""
import collections
import copy
import json
import pathlib

from app.castle import ie_tracks as T
from app.castle import models as cm

HERE = pathlib.Path(__file__).resolve().parent
INITIAL = json.loads((HERE.parents[1] / "frontend/castle/static/data/ie-board.json").read_text())["initialMarkers"]


def _board(remove, add):
    key = lambda m: json.dumps(m, sort_keys=True)
    rc = collections.Counter(key(m) for m in remove)
    out = []
    for m in INITIAL:
        if rc[key(m)] > 0:
            rc[key(m)] -= 1
            continue
        out.append(copy.deepcopy(m))
    return out + copy.deepcopy(add)


def test_the_same_as_the_browser_on_180_random_boards():
    """Boards made and counted by ie-map.js keyCounts / powerProjection in a real
    page (20 November 2026: allied minors' fleets and Tunisia / Tripoli without
    a LoC among them; 7 December 2026, recounted with spaces in rebellion, and 60
    more boards with WoI markers and rebel armies); the server must give the same,
    player by player."""
    boards = json.loads((HERE / "data_ie_tracks_browser.json").read_text())
    assert len(boards) == 180
    for b in boards:
        ms = _board(b["remove"], b["add"])
        for p in T.CAPITAL:
            assert T.key_counts(ms, p) == b["kc"][p], p
            pp = T.power_projection(ms, p)
            assert {k: pp[k] for k in ("value", "raw", "naval")} == b["pp"][p], p


def test_the_printed_setup_needs_no_correction():
    assert T.sync(copy.deepcopy(INITIAL)) == []


def test_a_map_save_moves_the_tracks_and_the_journal_says_so(new_game, admin_api, db):
    g = new_game("ie")
    game = db.get(cm.CastleGame, g["id"])
    ms = copy.deepcopy((game.game_variables or {}).get("ie_markers") or INITIAL)
    before = T.key_counts(ms, "uk")
    # a browser's wrong colonial keys position is put right
    ck = next(m for m in ms if m.get("type") == "uk_ckeys")
    right = ck["space"]
    ck["space"] = "pd.uk.ckeys.0" if right != "pd.uk.ckeys.0" else "pd.uk.ckeys.1"
    admin_api("PATCH", f"/games/{g['id']}/variables", json={"game_variables": {"ie_board": True, "ie_markers": ms}})
    db.expire_all()
    gv = db.get(cm.CastleGame, g["id"]).game_variables
    assert next(m for m in gv["ie_markers"] if m.get("type") == "uk_ckeys")["space"] == right
    line = db.query(cm.CastleActionLog).filter_by(game_id=g["id"], action_type="ie_tracks_from_map").order_by(cm.CastleActionLog.id) \
        .order_by(cm.CastleActionLog.id.desc()).first()
    assert line and any("colonial keys" in c for c in line.action_data["changes"])
    assert T.key_counts(gv["ie_markers"], "uk") == before


def _with(*extra, drop=()):
    ms = [copy.deepcopy(m) for m in INITIAL if (m.get("type"), m.get("space")) not in drop]
    return ms + [dict(m) for m in extra]


def test_the_cap_counts_the_fleets_of_allied_minor_powers():
    """3.3.1: '...cannot be greater than the number of naval units they control
    multiplied by two. This includes naval units belonging to allied minor powers.'"""
    base = T.power_projection(_with(), "uk")
    fleet = {"kind": "piece", "type": "m_netherlands_sq", "space": "north_sea"}
    no_ally = T.power_projection(_with(fleet), "uk")
    assert no_ally["naval"] == base["naval"]                      # not allied: not the UK's
    ally = {"kind": "piece", "type": "uk_dipl", "space": "netherlands", "face": 1}
    allied = T.power_projection(_with(fleet, ally), "uk")
    assert T.allied_minors(_with(ally), "uk") == {"netherlands"}
    assert allied["naval"] == base["naval"] + 1
    dipl = dict(ally, face=0)                                     # a diplomacy marker is not an alliance
    assert T.power_projection(_with(fleet, dipl), "uk")["naval"] == base["naval"]


def test_tunisia_and_tripoli_give_power_projection_only_with_a_land_loc():
    """33.6: 'Tunisia and Tripoli neither count as keys nor for power projection
    unless OT can trace a LoC to the keys by land.' On the opening map OT holds
    both but cannot reach them by land, and they are its only ports on the
    Western Mediterranean: that box gives OT nothing until a land link exists."""
    import collections as _c
    ms = _with()
    assert not (set(T.OT_LAND_LOC) & T.land_reach(ms, "ottoman"))
    assert "west_med" not in T.power_projection(ms, "ottoman")["boxes"]
    # give OT a land link: the shortest path from what it reaches to Tripoli
    adj, reach = T.board()["adj"], T.land_reach(ms, "ottoman")
    prev, q, seen = {}, _c.deque(sorted(reach)), set(reach)
    while q:
        x = q.popleft()
        if x == "tripoli":
            break
        for y in sorted(adj.get(x, ())):
            if y not in seen and y in T.board()["by_id"]:
                seen.add(y); prev[y] = x; q.append(y)
    path, x = [], "tripoli"
    while x not in reach:
        path.append(x); x = prev[x]
    link = [{"kind": "piece", "type": "ottoman_infl", "space": y, "face": 1}
            for y in path if T._ie_control_of(ms, y) != "ottoman"]
    ms2 = _with(*link)
    assert set(T.OT_LAND_LOC) <= T.land_reach(ms2, "ottoman")
    assert "west_med" in T.power_projection(ms2, "ottoman")["boxes"]
    assert T.key_counts(ms2, "ottoman")["t"] == T.key_counts(ms, "ottoman")["t"] + 2 + sum(
        1 for y in path if y not in T.OT_LAND_LOC and T.board()["by_id"][y].get("type") in ("key", "capital", "subcapital")
        and "arab" not in (T.board()["by_id"][y].get("nat") or []) and not T.board()["by_id"][y].get("egyptian"))


def test_connections_missing_from_the_traced_map():
    """20 November 2026, staging: "CASTLE does not see Saxony and Bavaria as
    adjacent". The printed map joins them, and Hanover and Westphalia too; the
    tracer (scripts/ie/ie_connections.py) missed both, now added by hand
    (scripts/ie/data/ie-connection-fixes.json)."""
    adj = T.board()["adj"]
    assert "bavaria" in adj["saxony"] and "saxony" in adj["bavaria"]
    assert "westphalia" in adj["hanover"] and "hanover" in adj["westphalia"]


def test_connections_not_on_the_art_and_their_kinds():
    """20 November 2026: the whole map checked tile by tile with the data drawn
    over the art. Five connections did not exist (traced along other lines, or
    added by hand) and four had the wrong kind; the Urals bracket on the Asia map
    had given the Trans-Siberian Railroad to St Petersburg and Tsaritsyn too."""
    adj = T.board()["adj"]
    for a, b in (("novgorod", "northern_russia"), ("banat", "croatia"), ("bessarabia", "transylvania"),
                 ("cameroon", "central_congo"), ("brittany", "picardy")):
        assert b not in adj.get(a, ()), (a, b)
    path = HERE.parents[1] / "frontend/castle/static/data/ie-board.json"
    kinds = {frozenset((e["a"], e["b"])): e["kind"] for e in json.loads(path.read_text())["edges"]}
    assert kinds[frozenset(("rome", "tuscany"))] == "clear"
    assert kinds[frozenset(("dardanelles", "istanbul"))] == "clear"
    assert kinds[frozenset(("st_petersburg", "urals"))] == "xmap"
    assert kinds[frozenset(("tsaritsyn", "urals"))] == "xmap"
    assert kinds[frozenset(("moscow", "urals"))] == "tsrr"


def test_a_generic_minor_squadron_counts_for_the_ally_of_its_minor():
    """The generic Minor power squadron belongs to the minor it was built for (its port),
    and keeps belonging to it out at sea; then 3.3.1 counts it for that minor's ally."""
    base = T.power_projection(_with(), "uk")
    ally = {"kind": "piece", "type": "uk_dipl", "space": "greece", "face": 1}
    in_port = {"kind": "piece", "type": "m_generic_sq", "space": "greece"}
    at_sea = {"kind": "piece", "type": "m_generic_sq", "space": "east_med", "minor": "greece"}
    untagged_at_sea = {"kind": "piece", "type": "m_generic_sq", "space": "east_med"}
    assert T.power_projection(_with(ally, in_port), "uk")["naval"] == base["naval"] + 1
    assert T.power_projection(_with(ally, at_sea), "uk")["naval"] == base["naval"] + 1
    assert T.power_projection(_with(ally, untagged_at_sea), "uk")["naval"] == base["naval"]
    assert T.power_projection(_with(in_port), "uk")["naval"] == base["naval"]          # Greece not the UK's ally
    pieces = T.board()["pieces"]
    assert T.fleet_power(_with(), in_port, pieces) == "greece" and T.fleet_power(_with(), at_sea, pieces) == "greece"


def test_a_space_in_rebellion_is_no_key():
    """4.7 and 21.1: while a space contains rebels it cannot be controlled. A WoI marker
    (20.8) or an always-rebel army takes the key off its owner's count; a pacification
    marker in a player's space does too, until pacified (12.11). Daniel's report,
    7 December 2026: Russia with two WoI markers on its keys still counted them."""
    ms = copy.deepcopy(INITIAL)
    base = T.key_counts(ms, "russia")["t"]
    assert T.board()["by_id"]["poland"]["type"] == "key" and T.board()["by_id"]["poland"]["home"] == "russia"
    woi = ms + [{"kind": "piece", "type": "woi", "space": "poland", "face": 0}]
    assert T.key_counts(woi, "russia")["t"] == base - 1
    rebels = ms + [{"kind": "piece", "type": "m_zulu_army", "space": "poland"}]
    assert T.key_counts(rebels, "russia")["t"] == base - 1
    pac = ms + [{"kind": "piece", "type": "pacification", "space": "poland", "face": 0}]
    assert T.key_counts(pac, "russia")["t"] == base - 1
    # the marker gone, the key counts again
    assert T.key_counts(ms, "russia")["t"] == base


def test_no_land_connection_through_a_space_in_rebellion():
    ms = copy.deepcopy(INITIAL)
    reach = T.land_reach(ms, "france")
    assert "paris" in reach and len(reach) > 1
    first = next(y for y in sorted(T.board()["adj"]["paris"]) if y in reach and y != "paris")
    cut = ms + [{"kind": "piece", "type": "woi", "space": first, "face": 1}]
    assert first not in T.land_reach(cut, "france")
