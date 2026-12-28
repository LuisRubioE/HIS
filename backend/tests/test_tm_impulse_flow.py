"""TM: ending an impulse, passing for one impulse or for good, and whom the table
waits for (the table's requests of 14 Dec 2026; 11.0)."""
from app.castle import deck_engine as de
from app.castle import models as cm
from app.castle.games.tm import impulses as I
from tests.conftest import FACTIONS, tm_headlines_over


def test_everyone_passed_counts_the_passes_in_a_row():
    st = I.fresh(1, set())
    for p, k in (("muslim", "ops"), ("portugal", "pass"), ("spain", "pass"), ("france", "pass")):
        st, _ = I.note(st, 1, p, k, set())
    assert not I.everyone_passed(st, 1, I.ORDER, set())          # the Muslim played a card
    st, _ = I.note(st, 1, "muslim", "pass", set())
    assert I.everyone_passed(st, 1, I.ORDER, set())
    st, _ = I.note(st, 1, "portugal", "ops", set())
    assert not I.everyone_passed(st, 1, I.ORDER, set())
    st, _ = I.note(st, 1, "spain", "pass", set())
    assert I.everyone_passed(st, 1, ["spain", "portugal"], set()) is False
    assert I.everyone_passed(st, 1, ["spain"], set())
    assert I.everyone_passed(st, 1, ["spain", "muslim"], {"muslim"})   # passed for good earlier


def test_an_impulse_is_ended_once_by_its_player():
    st, _ = I.note(I.fresh(1, set()), 1, "muslim", "ops", set(), card="C", cp=3)
    assert I.open_impulse(st, 1)["player"] == "muslim" and I.cp_left(st, 1, "muslim") == 3
    try:
        I.close(st, 1, "spain")
        raise AssertionError("Spain has no impulse")
    except ValueError:
        pass
    st = I.close(st, 1, "muslim")
    assert I.open_impulse(st, 1) is None
    try:
        I.close(st, 1, "muslim")
        raise AssertionError("ended twice")
    except ValueError as e:
        assert "already" in str(e)


def _game(new_game, db):
    g = new_game("tm")
    game = db.get(cm.CastleGame, g["id"])
    ps = {p.faction: p for p in game.players}
    # one plain card each (a Home card or a Mandatory Event in hand forbids passing)
    for i in db.query(cm.CastleGameCardInstance).filter_by(game_id=game.id, state="in_hand"):
        i.state, i.held_by_player_id = "discarded", None
    db.flush()
    plain = [i for i in db.query(cm.CastleGameCardInstance).filter_by(game_id=game.id, deck_type="main")
             if not de._is_home(i.card) and not de._is_mandatory(i.card)]
    for k, f in enumerate(I.ORDER):
        if de._admin_limit(game, f):          # Louis XI, admin 0, may not pass with a card in hand
            plain[k].state, plain[k].held_by_player_id = "in_hand", ps[f].id
    db.commit()
    tm_headlines_over(db, game.id)
    return game, ps


def _api(player_api, f):
    return player_api(f"p{FACTIONS['tm'].index(f) + 1}")


def test_a_pass_for_one_impulse_and_the_phase_ending(new_game, player_api, db):
    game, ps = _game(new_game, db)
    gid = game.id
    _api(player_api, "muslim")("POST", f"/games/{gid}/end-turn", params={"faction": "muslim", "once": True})
    db.expire_all()
    game = db.get(cm.CastleGame, gid)
    ps = {p.faction: p for p in game.players}
    assert not ps["muslim"].passed_current_turn                   # not skipped later
    assert game.game_variables["tm_impulse"]["current"] == "portugal"
    w = _api(player_api, "spain")("GET", f"/games/{gid}/tm/waiting").json()
    assert w["who"] == ["portugal"] and w["phase"] == "Action Phase"
    _api(player_api, "portugal")("POST", f"/games/{gid}/end-turn", params={"faction": "portugal"})      # for good
    _api(player_api, "spain")("POST", f"/games/{gid}/end-turn", params={"faction": "spain", "once": True})
    db.expire_all()
    assert db.get(cm.CastleGame, gid).game_variables["tm_impulse"]["current"] == "france"
    _api(player_api, "france")("POST", f"/games/{gid}/end-turn", params={"faction": "france", "once": True})
    db.expire_all()
    game = db.get(cm.CastleGame, gid)
    assert all(p.passed_current_turn for p in game.players if p.faction in I.ORDER)   # four passes in a row (11.0)
    assert db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="tm_action_phase_over").count() == 1
    rows = [r.action_data for r in db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="player_passed")
            .order_by(cm.CastleActionLog.id)]
    assert [bool(r.get("once")) for r in rows] == [True, False, True, False]   # France, no card: for good


def test_ending_an_impulse_says_who_is_next(new_game, player_api, db):
    game, ps = _game(new_game, db)
    gid = game.id
    de.tm_impulse_note(db, game, ps["muslim"], "ops", None, "t", cp=2)
    db.commit()
    w = _api(player_api, "spain")("GET", f"/games/{gid}/tm/waiting").json()
    assert w["who"] == ["muslim"] and "2 CP left" in w["what"]
    bad = _api(player_api, "spain")("POST", f"/games/{gid}/tm/impulse/done", params={"faction": "spain"}, ok=False)
    assert bad.status_code == 400
    r = _api(player_api, "muslim")("POST", f"/games/{gid}/tm/impulse/done", params={"faction": "muslim"}).json()
    assert r["next"] == "portugal"
    row = db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="tm_impulse_done").one()
    assert row.action_data == {"faction": "muslim", "next": "portugal", "cp_left": 2}
    w = _api(player_api, "spain")("GET", f"/games/{gid}/tm/waiting").json()
    assert w["who"] == ["portugal"]
    # its CP are gone: no action with them until its next impulse (the audit, 14 Dec 2026)
    late = _api(player_api, "muslim")("POST", f"/games/{gid}/tm/actions", params={"faction": "muslim"}, ok=False,
                                      json={"action": "militia", "choice": "agadir"})
    assert late.status_code == 400 and "11.1" in late.text, late.text


# ── the order of the impulses enforced, and a pass decided ahead (14 Dec 2026) ──

def _hand(db, game, p):
    return [i for i in db.query(cm.CastleGameCardInstance).filter_by(game_id=game.id, state="in_hand", held_by_player_id=p.id)]


def test_a_card_is_played_only_in_its_players_impulse(new_game, player_api, db):
    game, ps = _game(new_game, db)
    gid = game.id
    card = _hand(db, game, ps["spain"])[0]
    bad = _api(player_api, "spain")("POST", f"/games/{gid}/cards/{card.id}/play", params={"faction": "spain"},
                                    json={"play_type": "ops"}, ok=False)
    assert bad.status_code == 400 and "Muslim" in bad.json()["detail"] and "11.0" in bad.json()["detail"]
    # the moderator may still do anything
    assert de.tm_play_problem(db, game, ps["spain"], card.card, card.deck_type, "ops")
    # a Response card keeps its own timing: this one's event is played from the siege list, not from the hand
    resp = cm.CastleCard(game_type_code="tm", card_natural_id="TM-055", name="Sabotaged Port Entrance", card_type="response")
    assert "from the siege list" in de.tm_play_problem(db, game, ps["spain"], resp, "main", "event")
    # ...for its event: out of his impulse, not for CP (audit, 14 Dec 2026)
    why = de.tm_play_problem(db, game, ps["spain"], resp, "main", "ops")
    assert why and "not for CP" in why
    assert de.tm_play_problem(db, game, ps["muslim"], resp, "main", "ops") is None     # in his own impulse he may


def test_one_card_an_impulse_and_a_resource_only_in_ones_own(new_game, db):
    game, ps = _game(new_game, db)
    st, _ = I.note(I.fresh(1, set()), 1, "muslim", "ops", set(), card="C", cp=2)
    assert "one card an impulse" in I.may_play(st, 1, "muslim", set())
    assert "The Muslim player's impulse is still under way" in I.may_play(st, 1, "portugal", set())
    assert "Spend the CP of your card first (2 left)" in I.may_play(st, 1, "muslim", set(), resource=True)      # 27 Dec 2026
    st, _ = I.give_up(st, 1, "muslim")
    assert I.may_play(st, 1, "muslim", set(), resource=True) is None
    assert I.may_play(st, 1, "portugal", set(), resource=True)
    assert "passed for the rest" in I.may_play(I.fresh(1, {"spain"}), 1, "spain", {"spain"})
    st = I.close(st, 1, "muslim")
    assert I.may_play(st, 1, "portugal", set()) is None
    assert "It is Portugal's impulse" in I.may_play(st, 1, "spain", set())
    assert I.may_play(st, 1, "muslim", set(), resource=True)                # ended: nothing left to extend
    assert "its CP are gone" in (I.may_spend(st, 1, "muslim", "move", 1) or "")


def test_no_card_outside_the_action_phase(new_game, db):
    game, ps = _game(new_game, db)
    card = _hand(db, game, ps["muslim"])[0]
    assert de.tm_play_problem(db, game, ps["muslim"], card.card, card.deck_type, "ops") is None
    gv = dict(game.game_variables or {})
    gv["tm_winter_started_turn"] = game.current_turn or 1
    game.game_variables = gv
    db.flush()
    import app.castle.deck_engine as d
    orig = d._tm_in_action_phase
    d._tm_in_action_phase = lambda db, g: False
    try:
        assert "Action Phase" in de.tm_play_problem(db, game, ps["muslim"], card.card, card.deck_type, "ops")
    finally:
        d._tm_in_action_phase = orig


def test_a_pass_decided_ahead_is_made_unannounced_when_the_impulse_comes(new_game, player_api, db):
    game, ps = _game(new_game, db)
    gid = game.id
    r = _api(player_api, "spain")("POST", f"/games/{gid}/end-turn", params={"faction": "spain", "once": True}).json()
    assert r["planned"] == "once"
    db.expire_all()
    game = db.get(cm.CastleGame, gid)
    assert game.game_variables["tm_pass_plan"] == {"spain": "once"}
    assert db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="player_passed").count() == 0
    # nobody else sees it
    seen = _api(player_api, "france")("GET", f"/games/{gid}").json()
    assert "tm_pass_plan" not in (seen.get("game_variables") or {})
    assert _api(player_api, "spain")("GET", f"/games/{gid}/tm/waiting", params={"faction": "spain"}).json()["my_pass_plan"] == "once"
    assert "my_pass_plan" not in _api(player_api, "france")("GET", f"/games/{gid}/tm/waiting", params={"faction": "spain"}, ok=False).json() \
        or _api(player_api, "france")("GET", f"/games/{gid}/tm/waiting", params={"faction": "spain"}, ok=False).json().get("my_pass_plan") is None
    # France plans for good, then cancels
    _api(player_api, "france")("POST", f"/games/{gid}/end-turn", params={"faction": "france"})
    _api(player_api, "france")("DELETE", f"/games/{gid}/tm/pass-plan", params={"faction": "france"})
    # the Muslim passes, Portugal plays and ends its impulse: Spain's planned pass is made at once
    _api(player_api, "muslim")("POST", f"/games/{gid}/end-turn", params={"faction": "muslim", "once": True})
    db.expire_all()
    game = db.get(cm.CastleGame, gid)
    ps = {p.faction: p for p in game.players}
    de.tm_impulse_note(db, game, ps["portugal"], "ops", None, "t", cp=1)
    db.commit()
    _api(player_api, "portugal")("POST", f"/games/{gid}/tm/impulse/done", params={"faction": "portugal"})
    db.expire_all()
    game = db.get(cm.CastleGame, gid)
    assert game.game_variables["tm_impulse"]["current"] == "france"
    assert not game.game_variables.get("tm_pass_plan")
    rows = [r.action_data for r in db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="player_passed").order_by(cm.CastleActionLog.id)]
    assert rows[-1] == {"faction": "spain", "once": True, "planned": True}
    assert not next(p for p in game.players if p.faction == "spain").passed_current_turn


def test_passing_in_ones_own_open_impulse_ends_it_and_plans_the_pass(new_game, player_api, db):
    game, ps = _game(new_game, db)
    gid = game.id
    de.tm_impulse_note(db, game, ps["muslim"], "ops", None, "t", cp=2)
    db.commit()
    r = _api(player_api, "muslim")("POST", f"/games/{gid}/end-turn", params={"faction": "muslim"}).json()
    assert r["planned"] == "good"
    db.expire_all()
    game = db.get(cm.CastleGame, gid)
    assert game.game_variables["tm_impulse"]["current"] == "portugal"
    assert db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="tm_impulse_done").count() == 1
    # Portugal, Spain and France pass for one impulse: the Muslim's planned pass closes the phase
    for f in ("portugal", "spain", "france"):
        _api(player_api, f)("POST", f"/games/{gid}/end-turn", params={"faction": f, "once": True})
    db.expire_all()
    game = db.get(cm.CastleGame, gid)
    assert next(p for p in game.players if p.faction == "muslim").passed_current_turn
    assert not game.game_variables.get("tm_pass_plan")


# ── a moment before an impulse for Strategic Foresight / Holy Inquisition (14 Dec 2026) ──

def test_a_moment_before_the_impulse_for_whoever_wants_it(new_game, player_api, db):
    game, ps = _game(new_game, db)
    gid = game.id
    _api(player_api, "france")("POST", f"/games/{gid}/tm/window-config", params={"faction": "france"},
                               json={"settings": {"impulse_start": "ask"}})
    db.expire_all()
    game = db.get(cm.CastleGame, gid)
    ps = {p.faction: p for p in game.players}
    de.tm_impulse_note(db, game, ps["muslim"], "ops", None, "t", cp=1)
    db.commit()
    _api(player_api, "muslim")("POST", f"/games/{gid}/tm/impulse/done", params={"faction": "muslim"})
    w = _api(player_api, "spain")("GET", f"/games/{gid}/tm/waiting").json()
    assert w.get("gate") and w["who"] == [] and "Portugal's impulse" in w["what"]
    seen = _api(player_api, "spain")("GET", f"/games/{gid}").json()
    assert "tm_impulse_gate" not in (seen.get("game_variables") or {})          # whom it waits for is private
    cfg = _api(player_api, "france")("GET", f"/games/{gid}/tm/window-config", params={"faction": "france"}).json()
    assert cfg["gate"]["next"] == "portugal"
    assert _api(player_api, "spain")("GET", f"/games/{gid}/tm/window-config", params={"faction": "spain"}).json()["gate"] is None
    card = _hand(db, game, ps["portugal"])[0]
    bad = _api(player_api, "portugal")("POST", f"/games/{gid}/cards/{card.id}/play", params={"faction": "portugal"},
                                       json={"play_type": "ops"}, ok=False)
    assert bad.status_code == 400 and "A moment before your impulse" in bad.json()["detail"]
    # Portugal decides its pass meanwhile: made once France lets the impulse begin
    assert _api(player_api, "portugal")("POST", f"/games/{gid}/end-turn",
                                        params={"faction": "portugal", "once": True}).json()["planned"] == "once"
    _api(player_api, "france")("POST", f"/games/{gid}/tm/impulse-gate", params={"faction": "france"}, json={"action": "pass"})
    db.expire_all()
    game = db.get(cm.CastleGame, gid)
    assert game.game_variables["tm_impulse"]["current"] in ("spain", "portugal")
    rows = [r.action_data for r in db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="player_passed").order_by(cm.CastleActionLog.id)]
    assert rows and rows[-1]["faction"] == "portugal" and rows[-1].get("planned")


def test_nobody_asked_no_moment(new_game, player_api, db):
    game, ps = _game(new_game, db)
    gid = game.id
    de.tm_impulse_note(db, game, ps["muslim"], "ops", None, "t", cp=1)
    db.commit()
    _api(player_api, "muslim")("POST", f"/games/{gid}/tm/impulse/done", params={"faction": "muslim"})
    w = _api(player_api, "spain")("GET", f"/games/{gid}/tm/waiting").json()
    assert not w.get("gate") and w["who"] == ["portugal"]


def test_the_alhambra_fits_only_the_muslim_and_never_warns():
    from app.castle.games.tm import windows as W
    assert "TM-001" in W.fits("a_alhambra", "muslim") and "TM-001" not in W.fits("a_alhambra", "spain")
    assert W.config({}, "muslim")["alhambra"] == "held" and "alhambra" not in W.groups_for("spain")
    assert not W.alerts({}, "muslim", ["TM-001"])
    ft = W.group_from_turn({"TM-058": 1, "TM-060": 2, "TM-062": 3, "TM-048": 1})
    assert ft["impulse_start"] == 1 and ft["cancel"] == 1
    fh = W.from_hand("spain", 2, {"TM-061": 3, "TM-062": 3})
    assert [c["nid"] for c in fh] == ["TM-062"] and not fh[0]["now"]       # Witchcraft: its own setting
    assert W.group_from_turn({})["mercenary"] == 3
    assert "crown" in W.groups_for("france") and "crown" not in W.groups_for("spain")
    assert not W.alerts({}, "france", ["TM-008"])                            # a Home card: no warning


def test_the_power_of_the_crown_is_asked_by_default_and_may_be_turned_off():
    from app.castle.games.tm import windows as W
    st = {"step": "t_crown", "mover": "spain", "to": None, "picks": [], "turn": 2}
    assert W.wants({}, st, "france", lambda f, c: True)                     # held by default
    assert not W.wants({}, st, "spain", lambda f, c: True)                  # France's only
    gv = {W.PRIVATE_KEY: {"france": {"crown": "never"}}}
    assert not W.wants(gv, st, "france", lambda f, c: True)


def test_the_moment_before_an_impulse_for_mercenary_militias_and_boarding(new_game, db):
    """The owner's request of 14 Dec 2026: the cards played "at any moment" pause, for whoever
    wants it, before each impulse begins; held: only when the card could be played now."""
    from app.castle.games.tm import windows as W
    game, ps = _game(new_game, db)
    gv = dict(game.game_variables or {})
    gv[W.PRIVATE_KEY] = {"france": {"mercenary": "ask"}, "spain": {"boarding": "held"}}
    gv["tm_impulse"] = {"turn": game.current_turn or 1, "n": 1, "current": "portugal", "passes": 0,
                        "log": [{"n": 1, "player": "muslim", "kind": "ops", "card": "C", "cp": 2, "done": True}]}
    game.game_variables = gv
    db.commit()
    play = de.tm_gate_playable(db, game, gv, "portugal")
    assert not play("france", "TM-061")                  # Turn 1: Mercenary Militias not yet in play
    de.tm_open_gate(db, game)
    db.refresh(game)
    g = de.tm_gate(game.game_variables, game.current_turn or 1)
    assert g and g["waiting"] == ["france"]              # ask: always; Spain (held) has no card nor ship to board


def test_a_moment_after_each_action_for_the_any_moment_cards(new_game, player_api, db):
    """The owner's ruling of 14 Dec 2026: with no filter, Mercenary Militias (any moment) pauses
    after every single action of the player whose impulse it is; that player waits until the
    others let it go on; one moment per action."""
    from app.castle.games.tm import windows as W
    game, ps = _game(new_game, db)
    gid, turn = game.id, game.current_turn or 1
    gv = dict(game.game_variables or {})
    gv[W.PRIVATE_KEY] = {"france": {"mercenary": "ask"}}
    st, _ = I.note(I.fresh(turn, set()), turn, "muslim", "ops", set(), card="C", cp=3)
    st, _, _ = I.spend(st, turn, "muslim", "militia", note="x")
    gv["tm_impulse"] = st
    game.game_variables = gv
    db.commit()
    de.tm_open_action_moment(db, game)
    db.commit()
    db.refresh(game)
    g = de.tm_gate(game.game_variables, turn)
    assert g and g["kind"] == "action" and g["next"] == "muslim" and g["waiting"] == ["france"]
    mus, fr = _api(player_api, "muslim"), _api(player_api, "france")
    r = mus("POST", f"/games/{gid}/tm/cp", params={"faction": "muslim"}, json={"action": "militia"}, ok=False)
    assert r.status_code == 409 and "moment" in r.json()["detail"]
    w = _api(player_api, "spain")("GET", f"/games/{gid}/tm/waiting").json()
    assert w["gate"] and "last action" in w["what"]
    fr("POST", f"/games/{gid}/tm/impulse-gate", params={"faction": "france"}, json={"action": "pass"})
    db.expire_all()
    game = db.get(cm.CastleGame, gid)
    assert de.tm_gate(game.game_variables, turn) is None
    de.tm_open_action_moment(db, game)                       # the same action: no second moment
    db.commit()
    assert de.tm_gate(db.get(cm.CastleGame, gid).game_variables, turn) is None
    assert mus("POST", f"/games/{gid}/tm/cp", params={"faction": "muslim"}, json={"action": "militia"}).status_code == 200
    db.expire_all()
    g = de.tm_gate(db.get(cm.CastleGame, gid).game_variables, turn)
    assert g and g["kind"] == "action"                       # the next action: a new moment



def test_espionage_is_played_in_the_headline_phase(new_game, player_api, db):
    """The moderator's ruling of 17 Dec 2026: Turn 1 opens the Headlines at once (no "ready"
    step); the holder plays Espionage before the reveal; the target's choice goes back to his
    hand, he waits for the pick, then chooses again; the others keep theirs."""
    gid = new_game("tm")["id"]
    game = db.get(cm.CastleGame, gid)
    ps = {p.faction: p for p in game.players}
    card = db.query(cm.CastleCard).filter_by(game_type_code="tm", card_natural_id="TM-074").first()
    if not card:
        card = cm.CastleCard(game_type_code="tm", card_natural_id="TM-074", name="Espionage",
                             card_type="event", deck_type="main", ops_value=2)
        db.add(card)
        db.flush()
    esp = cm.CastleGameCardInstance(game_id=gid, card_id=card.id, deck_type="main", state="in_hand",
                                    held_by_player_id=ps["muslim"].id)
    db.add(esp)
    db.commit()
    muslim, france, spain = (_api(player_api, f) for f in ("muslim", "france", "spain"))
    assert spain("GET", f"/games/{gid}/tm/headlines").json()["status"] == "pending"     # no "ready" step

    def two(f):
        db.expire_all()
        cs = [i for i in db.query(cm.CastleGameCardInstance).filter_by(game_id=gid, state="in_hand",
                                                                        held_by_player_id=ps[f].id)
              if i.deck_type == "main" and i.id != esp.id]
        # a dealt card the slots take (the Muslim's pick can leave one they refuse first in line)
        from app.castle.games.tm.headlines import HEADLINE_ALLOWED_TYPES as HA, SUPPORT_ALLOWED_TYPES as SA
        h = next(i for i in cs if (i.card.card_type or "") in HA)
        s = next(i for i in cs if i.id != h.id and (i.card.card_type or "") in SA)
        return h.id, s.id

    fh, fs = two("france")
    france("POST", f"/games/{gid}/tm/headlines/submit", params={"faction": "france"},
           json={"headline_card_instance_id": fh, "support_card_instance_id": fs})
    sh, ss = two("spain")
    spain("POST", f"/games/{gid}/tm/headlines/submit", params={"faction": "spain"},
          json={"headline_card_instance_id": sh, "support_card_instance_id": ss})
    assert "can_play" not in france("GET", f"/games/{gid}/tm/espionage", params={"faction": "france"}).json()
    v = muslim("GET", f"/games/{gid}/tm/espionage", params={"faction": "muslim"}).json()
    assert "france" in v["can_play"]["opponents"]
    muslim("POST", f"/games/{gid}/tm/espionage/play", params={"faction": "muslim"}, json={"target": "france"})
    db.expire_all()
    assert db.get(cm.CastleGameCardInstance, fh).state == "in_hand"                  # France's choice went back
    assert db.get(cm.CastleGameCardInstance, sh).state == "headlines_committed"      # Spain's stays
    w = spain("GET", f"/games/{gid}/tm/waiting").json()
    assert w["phase"] == "Headlines" and w["who"] == ["muslim"] and "Espionage" in w["what"]
    r = france("POST", f"/games/{gid}/tm/headlines/submit", params={"faction": "france"},
               json={"headline_card_instance_id": fh, "support_card_instance_id": fs}, ok=False)
    assert r.status_code == 400 and "Espionage first" in r.json()["detail"]
    hand = muslim("GET", f"/games/{gid}/tm/espionage", params={"faction": "muslim"}).json()["hand"]
    take = next(c["id"] for c in hand if not c["home"])
    muslim("POST", f"/games/{gid}/tm/espionage/pick", params={"faction": "muslim"}, json={"card_id": take})
    db.expire_all()
    assert db.get(cm.CastleGameCardInstance, esp.id).held_by_player_id == ps["france"].id
    assert db.get(cm.CastleGameCardInstance, take).held_by_player_id == ps["muslim"].id
    fh, fs = two("france")
    france("POST", f"/games/{gid}/tm/headlines/submit", params={"faction": "france"},
           json={"headline_card_instance_id": fh, "support_card_instance_id": fs})


def test_before_the_headlines_are_revealed_only_espionage(new_game, player_api, admin_api, db):
    """The moderator's ruling of 17 Dec 2026: in the Diplomacy Phase and in the Headline
    Phase until the cards are revealed no card is played but Espionage; not even a
    Response card (they wait for the Action Phase or an executing Headline's CP). The
    moderator may skip the Headlines, a player may not; then the cards are played."""
    g = new_game("tm")
    gid = g["id"]
    game = db.get(cm.CastleGame, gid)
    ps = {p.faction: p for p in game.players}
    card = next(i for i in db.query(cm.CastleGameCardInstance).filter_by(game_id=gid, deck_type="main")
                if not de._is_home(i.card) and not de._is_mandatory(i.card))
    why = de.tm_play_problem(db, game, ps["muslim"], card.card, card.deck_type, "ops")
    assert why and "only Espionage" in why
    resp = cm.CastleCard(game_type_code="tm", card_natural_id="TM-048", name="Ambush", card_type="response",
                         deck_type="main", ops_value=2)
    db.add(resp)
    db.flush()
    assert "only Espionage" in de.tm_play_problem(db, game, ps["muslim"], resp, "main", "event")
    db.rollback()
    r = _api(player_api, "spain")("POST", f"/games/{gid}/tm/headlines/skip", ok=False)
    assert r.status_code == 403
    r = admin_api("POST", f"/games/{gid}/tm/headlines/skip")
    assert r.json()["status"] == "skipped"
    db.expire_all()
    game = db.get(cm.CastleGame, gid)
    assert not de._tm_before_headlines_revealed(db, game)
    assert db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="headlines_phase_skipped").count() == 1
