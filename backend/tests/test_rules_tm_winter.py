"""TM Winter (18): the rules' decisions, without the database
(castle/games/tm/winter.py)."""
from app.castle.games.tm import winter as W


def test_resolved_minors_go_back_to_their_start_but_never_for_their_aggressor():
    mins = {"venice": {"resolved": True, "init": {"france": 2, "muslim": 1}, "infl": {"france": 0, "muslim": 3},
                       "banned": ["muslim"]},
            "genoa": {"resolved": False, "infl": {"portugal": 1}},
            "naples": {"resolved": True, "infl": {"spain": 2}}}
    assert W.reset_resolved_minors(mins) == ["venice", "naples"]
    assert mins["venice"]["infl"] == {"france": 2, "muslim": 0} and not mins["venice"]["resolved"]
    assert mins["genoa"] == {"resolved": False, "infl": {"portugal": 1}}          # untouched
    assert mins["naples"]["infl"] == {"spain": 2} and mins["naples"]["resolved"] is False


def test_the_arabic_seal_turns_to_its_normal_side():
    ms = [{"kind": "control", "space": "malaga", "power": "spain", "special": True},
          {"kind": "control", "space": "ronda", "power": "spain"},
          {"kind": "unit", "space": "malaga", "special": True}]
    assert W.clear_nasrid_home_seals(ms) == ["malaga"]
    assert "special" not in ms[0] and ms[2]["special"] is True                  # only control markers
    assert W.clear_nasrid_home_seals(ms) == []


def test_alliances_between_majors_end_wars_and_minors_stay():
    ms = [{"kind": "piece", "type": "allied", "space": "dip.portugal.france"},
          {"kind": "piece", "type": "allied", "space": "dip.spain.france", "face": "back"},     # a war
          {"kind": "piece", "type": "allied", "space": "dip.spain.venice"},                    # with a minor
          {"kind": "unit", "space": "x"}]
    kept, removed = W.end_major_alliances(ms)
    assert removed == 1 and kept == ms[1:]


def _board(extra, **gv):
    import copy
    from app.castle.deck_engine import _tm_board_def
    return dict({"tm_board": True, "tm_markers": list(extra) + copy.deepcopy(_tm_board_def()["initial"])}, **gv)


def test_upkeep_orders_plague_moriscos_and_markers_off():
    from app.castle.deck_engine import _TM_ORDER_SPACES
    s = "melilla"                                   # an order space in play from turn 1 (not Berber)
    assert s in _TM_ORDER_SPACES
    from app.castle.deck_engine import _tm_board_def
    d = _tm_board_def()
    taken = {m.get("space") for m in d["initial"]}
    empty = next(x for x, sp in sorted(d["spaces"].items()) if x not in taken and not sp.get("berber"))
    dice = iter([6, 5, 1, 2])
    gv = _board([{"kind": "control", "space": s, "power": "castile"},
                 {"kind": "unit", "space": s, "ctype": "castile.order.1", "v": 1},
                 {"kind": "status", "type": "plague", "space": empty},
                 {"kind": "unit", "space": empty, "ctype": "castile.inf.1", "face": "R", "v": 3},
                 {"kind": "piece", "type": "loan_spain", "space": "x"},
                 {"kind": "piece", "type": "admin_france", "space": "y"}],
                tm_vp={"corsairs": 4})
    info, ms = W.upkeep(gv, 3, lambda n: [next(dice) for _ in range(n)])
    assert info["orders"]["dice"] == [6] and info["orders"]["after"] == 3 and gv["tm_vp"]["corsairs"] == 3
    rows = info["plague"][0]["rolls"]
    assert rows[0]["dice"] == [5, 1, 2] and rows[0]["lost"] == 1 and info["back_turn"] == 5
    assert not any(m.get("type") == "plague" for m in ms)
    assert info["removed"] == {"loans": 1, "admin": 1}
    assert not any(str(m.get("type", "")).startswith(("loan_", "admin_")) for m in ms)


def test_upkeep_with_nothing_to_do_says_only_the_turn():
    info, ms = W.upkeep(_board([]), 2, lambda n: [1] * n)
    assert info == {"turn": 2}


# ── 8.1: leaders back from the Turn Track ─────────────────────────────────────

def _tt_board(ids, drop=()):
    import copy
    from app.castle.deck_engine import _tm_board_def
    from app.castle.games.tm import engagement as E
    ms = [copy.deepcopy(m) for m in _tm_board_def()["initial"]
          if not (m.get("kind") == "leader" and m.get("id") in ids) and m.get("space") not in drop]
    ms += [{"kind": "leader", "space": "turn_track", "id": i} for i in ids]
    gv = {"tm_board": True, "tm_markers": ms}
    return gv, ms, E.board(gv, 2)


def test_leaders_on_the_turn_track_come_back_home():
    """An army leader to a controlled home key; a naval leader to a friendly home port, where its fleet is."""
    gv, ms, b = _tt_board(["el_zagal", "ferdinand_aragon", "a_leon", "bernat", "kemal_reis"])
    ch = {c["leader"]: c["space"] for c in W.turn_track_leaders(ms, b)}
    assert ch == {"El Zagal": "Granada", "Ferdinand": "Zaragoza", "Lion of the Seas": "Lisbon",
                  "Bernat": "Denia", "Kemal Reis": "Melilla"}
    assert not any(m.get("space") == "turn_track" for m in ms)


def test_a_leader_with_no_home_space_waits_on_the_turn_track():
    from app.castle.deck_engine import _tm_board_def
    from app.castle.games.tm import engagement as E
    gv, ms, _b = _tt_board(["el_zagal"])
    nasrid = [sid for sid, sp in _tm_board_def()["spaces"].items() if "nasrid" in (sp.get("home"), sp.get("home2"))]
    for sid in nasrid:                                   # Castile holds every Nasrid home space
        ms[:] = [m for m in ms if not (m.get("kind") == "control" and m.get("space") == sid)]
        ms.append({"kind": "control", "space": sid, "power": "castile"})
    ch = W.turn_track_leaders(ms, E.board(gv, 2))
    assert ch == [{"leader": "El Zagal", "change": "back from the Turn Track", "space": None}]
    assert {"kind": "leader", "space": "turn_track", "id": "el_zagal"} in ms


def test_a_new_leader_with_nowhere_to_enter_is_not_lost():
    """8.1: 'leave the leader on the Turn Track and try again next turn' (it used to vanish)."""
    from app.castle.deck_engine import _TM_LEADER_TABLE
    turn, row = next((t, r) for t, rows in sorted(_TM_LEADER_TABLE.items()) for r in rows if r[0] == "add")
    _action, lid, new_id, power = row
    from app.castle.deck_engine import _tm_board_def
    from app.castle.games.tm import engagement as E
    gv, ms, _b = _tt_board([])
    for sid, sp in _tm_board_def()["spaces"].items():
        if power in (sp.get("home"), sp.get("home2")):
            ms[:] = [m for m in ms if not (m.get("kind") == "control" and m.get("space") == sid)]
            ms.append({"kind": "control", "space": sid, "power": "france" if power != "france" else "castile"})
    W.table_leaders(ms, turn, False, E.board(gv, turn))
    assert {"kind": "leader", "space": "turn_track", "id": new_id or lid} in ms


def test_the_turn_change_brings_the_turn_track_leaders_back(new_game, db, monkeypatch):
    """Through the real turn advance: the Turn Track is emptied into the pool except TM's
    leaders, whom the new turn's Card Draw Phase puts back on the map (8.1)."""
    import copy
    from app.castle import deck_engine, models as cm
    from app.castle.deck_engine import _tm_board_def
    g = new_game("tm")
    game = db.get(cm.CastleGame, g["id"])
    ms = [copy.deepcopy(m) for m in _tm_board_def()["initial"] if not (m.get("kind") == "leader" and m.get("id") == "el_zagal")]
    ms += [{"kind": "leader", "space": "turn_track", "id": "el_zagal"},
           {"kind": "unit", "space": "turn_track", "ctype": "spain.ns", "v": 1, "face": "S"}]
    gv = dict(game.game_variables or {}, tm_board=True, tm_markers=ms)
    deck_engine._tm_save_gv(db, game, gv)
    db.commit()
    monkeypatch.setattr(deck_engine, "_tm_winter_upkeep", lambda *a, **k: None)
    monkeypatch.setattr(deck_engine, "_tm_victory_phase", lambda *a, **k: None)
    deck_engine._advance_turn(db, game, None, "test", game.current_turn)
    db.commit()
    after = db.get(cm.CastleGame, g["id"]).game_variables["tm_markers"]
    assert not any(m.get("space") == "turn_track" for m in after)                  # the squadron back to the pool
    assert {"kind": "leader", "space": "granada", "id": "el_zagal"} in after       # El Zagal home


def _nasrid_non_keys():
    from app.castle.deck_engine import _tm_board_def
    d = _tm_board_def()
    taken = {m.get("space") for m in d["initial"] if m.get("kind") == "unit"}
    return [s for s, sp in sorted(d["spaces"].items())
            if sp.get("home") == "nasrid" and not sp.get("home2") and sp.get("type") != "key" and s not in taken]


def _militia_in(ms, sid):
    return sum(int(m.get("v") or 1) for m in ms if m.get("kind") == "unit" and m.get("space") == sid
               and m.get("ctype") == "morisco.reg.2-1")


def test_moriscos_in_winter_place_their_militia_from_the_pool():
    a, b = _nasrid_non_keys()[:2]
    gv = _board([{"kind": "control", "space": a, "power": "nasrid"},
                 {"kind": "unit", "space": a, "ctype": "morisco.reg.1", "v": 1},
                 {"kind": "control", "space": b, "power": "nasrid"},
                 {"kind": "piece", "type": "moriscos_up", "space": b}])
    info, ms = W.upkeep(gv, 3, lambda n: [5] * n)
    rows = {r["what"]: r for r in info["morisco"]}
    assert rows["regular"]["militia"] == 2 and _militia_in(ms, a) == 2
    assert rows["uprising"]["die"] == 5 and rows["uprising"]["militia"] == 1 and _militia_in(ms, b) == 1
    assert not any(m.get("kind") == "control" and m.get("space") in (a, b) and m.get("power") == "nasrid" for m in ms)
    assert not any(m.get("type") == "moriscos_up" for m in ms)


def test_moriscos_in_winter_place_no_militia_when_the_pool_is_empty():
    a, c = _nasrid_non_keys()[0], _nasrid_non_keys()[2]
    full = [{"kind": "unit", "space": c, "ctype": "morisco.reg.2-1", "v": 2, "face": "M"} for _ in range(4)]
    gv = _board([{"kind": "control", "space": a, "power": "nasrid"},
                 {"kind": "unit", "space": a, "ctype": "morisco.reg.1", "v": 1}] + full)
    info, ms = W.upkeep(gv, 3, lambda n: [5] * n)
    assert info["morisco"][0]["militia"] == 0 and _militia_in(ms, a) == 0 and _militia_in(ms, c) == 8


def test_militia_rolled_to_disband_that_left_before_the_choice_are_not_owed(new_game, admin_api, db):
    """18.5: the audit of 16 Dec 2026 rolled four French militia to disband among five, two of
    them became ineligible (an 18.1 event answered late put a leader with them) before the
    player chose, and no answer could reach four. The order is kept now; as a safety net for
    a moderator's correction, the number owed is what is still there."""
    import copy as _copy
    from app.castle import deck_engine as de, models as cm
    g = new_game("tm")
    gid = g["id"]
    cat = de._tm_board_def()["catalog"]
    ms = [m for m in _copy.deepcopy(de._tm_board_def()["initial"])            # no French or Catalan militia but these
          if not (m.get("kind") == "unit" and m.get("face") == "M" and (cat.get(m.get("ctype")) or {}).get("power") in ("france", "catalonia"))]
    ms += [{"kind": "unit", "space": s, "ctype": "france.inf.1", "v": 1, "face": "M"} for s in ("lerida", "lerida", "bourges")]
    pend = {"key": "disband:france", "label": "Disbanding militia (18.5)", "player": "france", "dice": [1, 1, 5, 1, 1],
            "lost": 4, "eligible": {"lerida": 2, "bayonne": 2, "bourges": 1}, "left": [], "colonies": []}
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {
        "tm_board": True, "tm_markers": ms, "tm_resources": {"turn": 1, "done": {}, "pending": {"disband:france": pend}}}})
    game = db.query(cm.CastleGame).get(gid)
    it = next(i for i in de.tm_resources_items(game) if i["key"] == "disband:france")
    assert it["pending"]["lost"] == 3 and it["pending"]["rolled_lost"] == 4
    import pytest
    with pytest.raises(ValueError):
        de.tm_resources_assign(db, game, "disband:france", {"lerida": 2, "bourges": 2}, 1, "t")
    de.tm_resources_assign(db, game, "disband:france", {"lerida": 2, "bourges": 1}, 1, "t")
    db.commit()
    left = admin_api("GET", f"/games/{gid}").json()["game_variables"]["tm_markers"]
    assert not [m for m in left if m.get("kind") == "unit" and m.get("face") == "M" and m.get("space") in ("lerida", "bourges")
                and m.get("ctype", "").startswith("france.")]


def test_militia_dice_wait_for_the_winters_required_events(new_game, admin_api, player_api, db, monkeypatch):
    """18.1 before 18.5: the audit of 16 Dec 2026 rolled the French militia to disband while
    the Treaty of Etaples still waited for France's answer; the event then put Casanove in
    Bayonne, and two militia rolled for could no longer disband. The Plague and militia dice,
    and the moves home, now wait for the required events."""
    import copy as _copy
    from app.castle import deck_engine as de, models as cm
    g = new_game("tm")
    gid = g["id"]
    cat = de._tm_board_def()["catalog"]
    ms = [m for m in _copy.deepcopy(de._tm_board_def()["initial"])
          if not (m.get("kind") == "unit" and m.get("face") == "M" and (cat.get(m.get("ctype")) or {}).get("power") in ("france", "catalonia"))]
    ms += [{"kind": "unit", "space": "bourges", "ctype": "france.inf.1", "v": 1, "face": "M"} for _ in range(2)]
    ev = {"nid": "TM-030", "name": "Treaty of Etaples 1492", "player": "france", "step": "ask"}
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_board": True, "tm_markers": ms}})
    game = db.get(cm.CastleGame, gid)
    for p in game.players:
        p.passed_current_turn = True
    db.flush()

    def forced(db_, game_, turn, uid, uname):       # 18.1 executes the card itself: the Winter never begins with it open (audit 4, CORA-4)
        de._tm_save_gv(db_, game_, dict(game_.game_variables, tm_event=ev))
        return False
    monkeypatch.setattr(de, "_tm_process_forced_cards", forced)
    assert de._tm_winter_start(db, game, None, "test")
    db.flush()
    it = next(i for i in de.tm_resources_items(game) if i["key"] == "disband:france")
    assert not it.get("done") and not it.get("pending")                    # no dice yet
    with __import__("pytest").raises(ValueError, match="18.1"):
        de.tm_resources_roll(db, game, "disband:france", {}, None, "t")
    assert not de.tm_winter_resume(db, game)                                # the event still open
    db.commit()
    p4 = player_api("p4")                                                   # France: no move home before the event
    r = p4("POST", f"/games/{gid}/tm/move", params={"faction": "france"}, ok=False,
           json={"from": "bourges", "to": "orleans", "picks": [{"cls": "france|inf|M", "n": 1}]})
    assert r.status_code == 400 and "18.1" in r.text, r.text
    game = db.get(cm.CastleGame, gid)
    gv = dict(game.game_variables)
    gv.pop("tm_event")
    de._tm_save_gv(db, game, gv)
    assert de.tm_winter_resume(db, game)                                    # answered: the dice now
    it = next(i for i in de.tm_resources_items(game) if i["key"] == "disband:france")
    assert it.get("done") or it.get("pending")
    assert not de.tm_winter_resume(db, game)                                # once
    db.commit()
    if it.get("pending"):                                                   # a choice owed: no move home before it
        r = p4("POST", f"/games/{gid}/tm/move", params={"faction": "france"}, ok=False,
               json={"from": "bourges", "to": "orleans", "picks": [{"cls": "france|inf|M", "n": 1}]})
        assert r.status_code == 400 and "Disbanding" in r.text, r.text


def test_lent_squadrons_go_back_to_their_owners_ports_in_the_winter(new_game, admin_api, db):
    """18.4 then 18.7: "These fleets will return to a port controlled by their owning power in
    the following 18.7 step, not to a port controlled by the power to which they have been
    on loan." The audit of 17 Dec 2026 left a Spanish squadron lent to France in Bayonne: the
    loans ended only at the Winter's close, after the fleets had gone home."""
    import copy as _copy
    from app.castle import deck_engine as de, models as cm
    from app.castle.games.tm import winter_fleet as WF
    g = new_game("tm")
    gid = g["id"]
    ms = _copy.deepcopy(de._tm_board_def()["initial"])
    ms.append({"kind": "unit", "space": "bayonne", "ctype": "spain.ns", "v": 1, "face": "S", "lent_to": "france"})
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_board": True, "tm_markers": ms}})
    game = db.get(cm.CastleGame, gid)
    for p in game.players:
        p.passed_current_turn = True
    db.flush()
    assert de._tm_winter_start(db, game, None, "test")
    db.flush()
    gv = game.game_variables
    assert not any(m.get("lent_to") for m in gv["tm_markers"])             # 18.4, before 18.7
    fl = [f for f in WF.options(gv, 1, "spain")["fleets"] if f["space"] == "bayonne"]
    assert fl and not fl[0]["stay"] and "bayonne" not in fl[0]["options"]   # to a Spanish port
