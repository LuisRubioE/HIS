"""IE-1 through the API: a new game plays with the sequence (design 6.1), an older
one without it until its moderator switches it on (6.2); the impulses in order,
the pass for one impulse and the consecutive pass that closes the Action Phase,
the mandatory card, the Home Card choice, the ledger, the menu that offers only
what the server accepts (P1), "enforce" for players and never for the moderator,
the waiting bar (castle/waits.py), and the sequence out of a page's PATCH."""
from app.castle import models as cm
from app.castle.games.ie import sequence as S
from tests.seeding import IE_WARN  # noqa: E402

IE_RULES = IE_WARN      # written for the "warn" start (tests/conftest.py, new_game)

POWERS = list(S.ORDER)
SEAT = {f: f"p{i + 1}" for i, f in enumerate(POWERS)}


_PLAYER_API = {}


def _finish_diplomacy(admin_api, gid):
    """Each power, as the current proposer, ends its round (the panel's order)."""
    for _ in range(20):
        d = admin_api("GET", f"/games/{gid}/diplomacy").json()
        if d.get("status") != "active":
            return
        _PLAYER_API["f"](SEAT[d["current_proposer_faction"]])("POST", f"/games/{gid}/diplomacy/end-round")


import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _players(player_api):
    _PLAYER_API["f"] = player_api


def _seq(admin_api, gid):
    return admin_api("GET", f"/games/{gid}/ie/seq").json()


def _hand(api, gid, f):
    return [c for c in api("GET", f"/games/{gid}/hand", params={"faction": f}).json() if c["state"] == "in_hand"]


def _action_game(new_game, admin_api):
    g = new_game("ie")
    gid = g["id"]
    _finish_diplomacy(admin_api, gid)
    return gid


def _act(api, gid, f, kind, ok=True, **args):
    return api("POST", f"/games/{gid}/ie/action", params={"faction": f}, json={"kind": kind, "args": args}, ok=ok)


def _choose_homes(admin_api, gid):
    for f in POWERS:
        m = admin_api("GET", f"/games/{gid}/ie/impulse/menu", params={"faction": f}).json()
        o = next((o for o in m["options"] if o["kind"] == "home_card"), None)
        if o:
            _act(admin_api, gid, f, "home_card", **o["args"])


def test_a_new_game_has_the_sequence_and_the_diplomacy_opens_the_action_phase(new_game, admin_api):
    g = new_game("ie")
    gid = g["id"]
    s = _seq(admin_api, gid)
    assert s["on"] and s["seq"]["phase"] == "diplomacy" and s["rules"]["order"] == "warn"
    assert s["rules"]["saved_card"] == "extra"                 # IE-R20
    _finish_diplomacy(admin_api, gid)
    s = _seq(admin_api, gid)
    assert s["seq"]["phase"] == "action" and s["seq"]["impulse"]["active"] == "germany"
    assert s["waiting"]["who"] == ["germany"]


def test_impulses_in_order_and_a_warning_out_of_it(new_game, admin_api, player_api, db):
    gid = _action_game(new_game, admin_api)
    ge, uk = player_api(SEAT["germany"]), player_api(SEAT["uk"])
    c = [x for x in _hand(ge, gid, "germany") if not x["card"]["is_home_card"]][0]
    ge("POST", f"/games/{gid}/cards/{c['id']}/play", params={"faction": "germany"}, json={"play_type": "ops"})
    s = _seq(admin_api, gid)["seq"]
    assert s["impulse"]["open"] and s["impulse"]["card"]["instance_id"] == c["id"]
    assert s["impulse"]["cp"]["total"] == c["card"]["ops_value"]
    _act(ge, gid, "germany", "spend", action="redeploy", cp=1, note="to Berlin")
    _act(ge, gid, "germany", "end_impulse")
    assert _seq(admin_api, gid)["seq"]["impulse"]["active"] == "uk"
    # France plays in the UK's impulse: accepted in "warn", noted in the journal
    fr = player_api(SEAT["france"])
    c2 = [x for x in _hand(fr, gid, "france") if not x["card"]["is_home_card"]][0]
    fr("POST", f"/games/{gid}/cards/{c2['id']}/play", params={"faction": "france"}, json={"play_type": "ops"})
    log = db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="ie_seq_warning").order_by(cm.CastleActionLog.id).all()
    assert any("not yours" in (r.action_data or {}).get("warning", "") for r in log)


def test_enforce_refuses_a_player_but_not_the_moderator(new_game, admin_api, player_api):
    gid = _action_game(new_game, admin_api)
    admin_api("POST", f"/games/{gid}/ie/seq/switch", json={"rules": {"order": "enforce"}})
    uk = player_api(SEAT["uk"])
    c = _hand(uk, gid, "uk")[0]
    r = uk("POST", f"/games/{gid}/cards/{c['id']}/play", params={"faction": "uk"}, json={"play_type": "ops"}, ok=False)
    assert r.status_code == 400 and "Germany's impulse" in r.json()["detail"]
    r = uk("POST", f"/games/{gid}/end-turn", params={"faction": "uk", "once": True}, ok=False)
    assert r.status_code == 400
    # the moderator acting for the UK does it, and the journal says so (P9)
    admin_api("POST", f"/games/{gid}/cards/{c['id']}/play", params={"faction": "uk"}, json={"play_type": "ops"})
    assert _seq(admin_api, gid)["seq"]["impulse"]["active"] == "uk"


def test_only_the_moderator_switches_and_a_player_cannot_patch_the_sequence(new_game, admin_api, player_api, db):
    gid = _action_game(new_game, admin_api)
    ge = player_api(SEAT["germany"])
    r = ge("POST", f"/games/{gid}/ie/seq/switch", json={"rules": {"order": "off"}}, ok=False)
    assert r.status_code == 403
    before = _seq(admin_api, gid)["seq"]
    ge("PATCH", f"/games/{gid}/variables", json={"game_variables": {"ie_seq": {"v": 1, "phase": "end"},
                                                                    "ie_rules": {"order": "off"}}})
    assert _seq(admin_api, gid)["seq"] == before and _seq(admin_api, gid)["rules"]["order"] == "warn"


def test_consecutive_passes_close_the_action_phase(new_game, admin_api):
    gid = _action_game(new_game, admin_api)
    _choose_homes(admin_api, gid)
    # down to what may be kept, each power plays its cards in its impulses
    for _ in range(60):
        s = _seq(admin_api, gid)["seq"]
        if s["phase"] != "action":
            break
        f = s["impulse"]["active"]
        m = admin_api("GET", f"/games/{gid}/ie/impulse/menu", params={"faction": f}).json()
        once = next(o for o in m["options"] if o["kind"] == "pass" and not o["args"]["for_good"])
        if once["ok"]:
            _act(admin_api, gid, f, "pass", for_good=False)
            continue
        play = next(o for o in m["options"] if o["kind"] == "play" and o["ok"])
        _act(admin_api, gid, f, "play", **play["args"])
        _act(admin_api, gid, f, "end_impulse")
    s = _seq(admin_api, gid)
    assert s["seq"]["phase"] == "end"
    g = admin_api("GET", f"/games/{gid}").json()
    assert all(p["passed_current_turn"] for p in g["players"] if p["faction"] != "moderator")
    assert s["waiting"]["what"].startswith("Each power chooses its Militarism")


def test_a_pass_for_one_impulse_keeps_the_player_in(new_game, admin_api, db):
    gid = _action_game(new_game, admin_api)
    game = db.get(cm.CastleGame, gid)
    ge = next(p for p in game.players if p.faction == "germany")
    hand = db.query(cm.CastleGameCardInstance).filter_by(game_id=gid, state="in_hand", held_by_player_id=ge.id).all()
    for i in sorted((i for i in hand if i.deck_type == "main"), key=lambda i: (i.card.card_type == "home", i.id))[1:]:  # one card, no home card
        i.state, i.held_by_player_id = "discarded", None
    db.commit()
    admin_api("POST", f"/games/{gid}/end-turn", params={"faction": "germany", "once": True})
    g = admin_api("GET", f"/games/{gid}").json()
    assert not next(p for p in g["players"] if p["faction"] == "germany")["passed_current_turn"]
    s = _seq(admin_api, gid)["seq"]
    assert s["log"][-1] == {"n": 1, "player": "germany", "kind": "pass"} and s["impulse"]["active"] == "uk"
    assert s["impulse"]["passed_in_row"] == ["germany"]


def test_a_mandatory_card_gives_event_then_cp_and_a_discarded_one_fires(new_game, admin_api, db):
    gid = _action_game(new_game, admin_api)
    _choose_homes(admin_api, gid)
    game = db.get(cm.CastleGame, gid)
    mand = cm.CastleCard(game_type_code="ie", card_natural_id=f"IE-M{gid}", name="A mandatory event",
                         card_type="mandatory", deck_type="main", ops_value=2, mandatory_event=True,
                         available_from_turn=99)        # never dealt in other games
    mand2 = cm.CastleCard(game_type_code="ie", card_natural_id=f"IE-N{gid}", name="Another mandatory event",
                          card_type="mandatory", deck_type="main", ops_value=3, mandatory_event=True,
                          available_from_turn=99)
    db.add_all([mand, mand2])
    db.flush()
    ge = next(p for p in game.players if p.faction == "germany")
    ru = next(p for p in game.players if p.faction == "russia")
    i1 = cm.CastleGameCardInstance(game_id=gid, card_id=mand.id, deck_type="main", state="in_hand", held_by_player_id=ge.id)
    i2 = cm.CastleGameCardInstance(game_id=gid, card_id=mand2.id, deck_type="main", state="in_hand", held_by_player_id=ru.id)
    db.add_all([i1, i2])
    db.commit()
    m = admin_api("GET", f"/games/{gid}/ie/impulse/menu", params={"faction": "germany"}).json()
    uses = [o["args"]["use"] for o in m["options"] if o["kind"] == "play" and o["args"]["instance_id"] == i1.id]
    assert uses == ["event"]                                     # never for CP alone (9.1.4)
    _act(admin_api, gid, "germany", "play", instance_id=i1.id, use="event")
    s = _seq(admin_api, gid)
    assert s["seq"]["impulse"]["card"]["use"] == "mandatory" and s["cp_left"] == 2
    # Russia discards its mandatory card: it fires, Russia resolves it, the table waits for it
    _PLAYER_API["f"](SEAT["russia"])("POST", f"/games/{gid}/cards/{i2.id}/discard-hand", params={"faction": "russia"})
    s = _seq(admin_api, gid)
    assert s["seq"]["pending"][0]["who"] == "russia" and s["waiting"]["who"] == ["russia"]
    _act(admin_api, gid, "russia", "event_resolved", card=f"IE-N{gid}")
    # (IE-6: Metternich's Legacy, Austria's choice of turn 1, may still be open beside it)
    assert [p for p in _seq(admin_api, gid)["seq"]["pending"] if p["what"] == "event"] == []


def test_the_home_card_is_chosen_before_the_action_phase(new_game, admin_api, db):
    g = new_game("ie")
    gid = g["id"]
    game = db.get(cm.CastleGame, gid)
    ge = next(p for p in game.players if p.faction == "germany")
    second = cm.CastleCard(game_type_code="ie", card_natural_id=f"IE-H{gid}", name="Germany's other home card",
                           card_type="home", deck_type="main", ops_value=3, is_home_card=True, home_card_faction="germany",
                           available_from_turn=99)
    db.add(second)
    db.flush()
    inst = cm.CastleGameCardInstance(game_id=gid, card_id=second.id, deck_type="main", state="in_hand",
                                     held_by_player_id=ge.id)
    db.add(inst)
    db.commit()
    _finish_diplomacy(admin_api, gid)
    s = _seq(admin_api, gid)
    assert s["home_pending"] == ["germany"] and s["waiting"]["who"] == ["germany"]
    m = admin_api("GET", f"/games/{gid}/ie/impulse/menu", params={"faction": "germany"}).json()
    play = next(o for o in m["options"] if o["kind"] == "play")
    assert any("Home Card" in w for w in play["warn"])
    _act(admin_api, gid, "germany", "home_card", instance_id=inst.id)
    s = _seq(admin_api, gid)
    assert s["home_pending"] == [] and s["waiting"]["who"] == ["germany"]
    assert "IE-H" not in str(s)                                   # who chose, never which (P13)


def test_the_menu_offers_only_what_the_server_accepts(new_game, admin_api, player_api):
    """P1: every option offered is accepted; every one refused is refused with its reason."""
    gid = _action_game(new_game, admin_api)
    admin_api("POST", f"/games/{gid}/ie/seq/switch", json={"rules": {"order": "enforce", "cp": "enforce"}})
    checked = 0
    for f in POWERS[:3]:
        api = player_api(SEAT[f])
        m = api("GET", f"/games/{gid}/ie/impulse/menu", params={"faction": f}).json()
        for o in m["options"]:
            if o["ok"] or o["kind"] in ("home_card",):
                continue
            r = _act(api, gid, f, o["kind"], ok=False, **o["args"])
            assert r.status_code == 400 and r.json()["detail"] == o["why"], (o, r.text)
            checked += 1
    assert checked > 10
    ge = player_api(SEAT["germany"])
    m = ge("GET", f"/games/{gid}/ie/impulse/menu", params={"faction": "germany"}).json()
    o = next(o for o in m["options"] if o["kind"] == "play" and o["ok"] and o["args"]["use"] == "cp")
    _act(ge, gid, "germany", o["kind"], **o["args"])
    m = ge("GET", f"/games/{gid}/ie/impulse/menu", params={"faction": "germany"}).json()
    ok = [o for o in m["options"] if o["ok"]]
    assert {o["kind"] for o in ok} >= {"end_impulse", "spend", "chain", "industrialize"}
    o = next(o for o in ok if o["kind"] == "spend" and o["args"]["action"] == "rebel_battle")
    _act(ge, gid, "germany", "spend", **o["args"])
    _act(ge, gid, "germany", "end_impulse")


def test_chain_and_industrialization_follow_the_cards(new_game, admin_api, db):
    gid = _action_game(new_game, admin_api)
    _choose_homes(admin_api, gid)
    c = [x for x in _hand(admin_api, gid, "germany") if not x["card"]["is_home_card"]]
    _act(admin_api, gid, "germany", "play", instance_id=c[0]["id"], use="cp")
    _act(admin_api, gid, "germany", "chain")
    _act(admin_api, gid, "germany", "end_impulse")
    g = admin_api("GET", f"/games/{gid}").json()
    ge = next(p for p in g["players"] if p["faction"] == "germany")
    assert ge["extra_state"]["chain_count"] == 1 and ge["extra_state"]["chain_cp"] == c[0]["card"]["ops_value"]
    c2 = [x for x in _hand(admin_api, gid, "uk") if not x["card"]["is_home_card"]]
    _act(admin_api, gid, "uk", "play", instance_id=c2[0]["id"], use="cp")
    _act(admin_api, gid, "uk", "industrialize")
    g = admin_api("GET", f"/games/{gid}").json()
    uk = next(p for p in g["players"] if p["faction"] == "uk")
    assert uk["extra_state"]["industrialization"] == c2[0]["card"]["ops_value"]


def test_an_older_game_is_untouched_until_the_moderator_switches_it_on(new_game, admin_api, db):
    gid = new_game("ie")["id"]
    game = db.get(cm.CastleGame, gid)
    gv = dict(game.game_variables)
    gv.pop("ie_seq")
    gv.pop("ie_rules")
    game.game_variables = gv
    db.commit()
    assert _seq(admin_api, gid) == {"on": False, "rules": S.DEFAULT_RULES}
    assert admin_api("GET", f"/games/{gid}/ie/impulse/menu", params={"faction": "uk"}).json() == {"on": False}
    _finish_diplomacy(admin_api, gid)
    c = _hand(admin_api, gid, "uk")[0]
    admin_api("POST", f"/games/{gid}/cards/{c['id']}/play", params={"faction": "uk"}, json={"play_type": "ops"})
    db.expire_all()
    assert "ie_seq" not in db.get(cm.CastleGame, gid).game_variables
    assert not db.query(cm.CastleActionLog).filter(cm.CastleActionLog.game_id == gid,
                                                   cm.CastleActionLog.action_type.like("ie_seq%"),
                                                   cm.CastleActionLog.action_type != "ie_seq_switch").count()   # conftest's, before
    from app.castle import waits
    assert waits.waiting_now(db, db.get(cm.CastleGame, gid)) is None
    # switched on at the start of the Action Phase: the first impulse is Germany's
    admin_api("POST", f"/games/{gid}/ie/seq/switch", json={"on": True})
    s = _seq(admin_api, gid)
    assert s["seq"]["phase"] == "action" and s["seq"]["impulse"]["active"] == "germany"
    admin_api("POST", f"/games/{gid}/ie/seq/switch", json={"on": False})
    assert _seq(admin_api, gid)["on"] is False


def test_the_clocks_wait_for_the_active_power(new_game, admin_api, db):
    gid = _action_game(new_game, admin_api)
    _choose_homes(admin_api, gid)
    rows = db.query(cm.CastleWait).filter_by(game_id=gid).all()
    assert any(r.faction == "germany" and r.ended_at is None for r in rows)


def test_ir20_counts_deals_the_hand_minus_the_cards_kept(new_game, admin_api, db):
    from app.castle.games.ie import sequence_db as D
    gid = new_game("ie")["id"]
    game = db.get(cm.CastleGame, gid)
    uk = next(p for p in game.players if p.faction == "uk")
    held = D.kept(db, game)["uk"]
    assert D.deal_count(db, game, uk, 5) == 5                              # "extra", the default
    gv = dict(game.game_variables)
    gv["ie_rules"] = dict(gv["ie_rules"], saved_card="counts")
    game.game_variables = gv
    assert D.deal_count(db, game, uk, 5) == max(0, 5 - held)
    db.rollback()


def test_switched_on_after_a_round_it_keeps_what_the_turn_already_holds(new_game, admin_api, player_api, db):
    """A table on turn 3 without the sequence, every power's first card played (30 Dec 2026): Germany's impulse
    comes next, and the CP Chain and the Industrialization of the round are not lost."""
    gid = _action_game(new_game, admin_api)
    _choose_homes(admin_api, gid)
    admin_api("POST", f"/games/{gid}/ie/seq/switch", json={"on": False})
    cp, played = {}, {}
    for f in POWERS:
        api = player_api(SEAT[f])
        c = next(x for x in _hand(api, gid, f) if not x["card"]["is_home_card"] and x["card"]["ops_value"])
        api("POST", f"/games/{gid}/cards/{c['id']}/play", params={"faction": f}, json={"play_type": "ops"})
        cp[f], played[f] = c["card"]["ops_value"], c["card"]["card_natural_id"]
        if f in ("germany", "russia"):
            api("POST", f"/games/{gid}/ie/chain/add", params={"faction": f}, json={"faction": f, "cp": cp[f]})
        if f in ("uk", "france"):
            api("POST", f"/games/{gid}/ie/industrialization", params={"faction": f}, json={"faction": f, "delta": cp[f]})
    player_api(SEAT["russia"])("POST", f"/games/{gid}/ie/chain/clear", params={"faction": "russia"}, json={"faction": "russia"})
    player_api(SEAT["france"])("POST", f"/games/{gid}/ie/industrialization", params={"faction": "france"},
                               json={"faction": "france", "delta": -cp["france"]})
    hands = {f: len(_hand(admin_api, gid, f)) for f in POWERS}
    admin_api("POST", f"/games/{gid}/ie/seq/switch", json={"on": True})
    s = _seq(admin_api, gid)["seq"]
    assert s["phase"] == "action" and s["impulse"]["active"] == "germany" and not s["impulse"]["open"]
    db.expire_all()
    st = db.get(cm.CastleGame, gid).game_variables["ie_seq"]
    assert {f: [(c["nid"], c["cp"]) for c in v] for f, v in st["chains"].items()} == {"germany": [(played["germany"], cp["germany"])]}
    assert list(st["industrialized"]) == ["uk"] and len(st["log"]) == 6
    assert hands == {f: len(_hand(admin_api, gid, f)) for f in POWERS}
    # Germany plays its next card with the CP chained before the switch
    ge = player_api(SEAT["germany"])
    c = next(x for x in _hand(ge, gid, "germany") if not x["card"]["is_home_card"] and x["card"]["ops_value"])
    _act(ge, gid, "germany", "play", instance_id=c["id"], use="cp")
    _act(ge, gid, "germany", "use_chain")
    assert _seq(admin_api, gid)["seq"]["impulse"]["cp"]["total"] == c["card"]["ops_value"] + cp["germany"]
    _act(ge, gid, "germany", "end_impulse")
    assert _seq(admin_api, gid)["seq"]["impulse"]["active"] == "uk"
