"""TM: what the play bench of 24 Dec 2026 found through the API (tm_play, A1 to A9 and
B1 to B13), one case for each correction."""
import copy
from types import SimpleNamespace as NS

import pytest

from app.castle import deck_engine as de
from app.castle import models as cm
from app.castle.games.tm import actions as A
from app.castle.games.tm import deals as TD
from app.castle.games.tm import diplomacy as DIP
from app.castle.games.tm import engagement as E
from app.castle.games.tm import events as EV
from app.castle.games.tm import exploration as X
from app.castle.games.tm import impulses as I
from app.castle.games.tm import movecheck as C
from app.castle.games.tm import piracy as P
from app.castle.games.tm import spring as SP
from app.castle.games.tm import weddings as WD
from app.castle.games.tm import winter_home as WH
from app.castle.games.tm.events_db import EventPort
from tests.conftest import FACTIONS, tm_headlines_over
from tests.test_rules_tm_engagement import D, _board
from tests.test_rules_tm_events import FakeHands, _field_of, _play
from tests.test_rules_tm_movecheck import _road, _unit
from tests.test_rules_tm_piracy import _go, _ship


def _api(player_api, f):
    return player_api(f"p{FACTIONS['tm'].index(f) + 1}")


def _game(new_game, admin_api, db, *add, drop=(), **gv):
    """A TM game in the Action Phase, the pieces of drop off the map and add on it."""
    gid = new_game("tm")["id"]
    ms = [m for m in admin_api("GET", f"/games/{gid}").json()["game_variables"]["tm_markers"]
          if not (m.get("space") in drop and m.get("kind") in ("unit", "leader", "nao"))]
    admin_api("PATCH", f"/games/{gid}/variables",
              json={"game_variables": dict({"tm_markers": ms + list(add), "tm_board": True}, **gv)})
    tm_headlines_over(db, gid)
    db.expire_all()
    return gid


def _get(db, gid):
    db.expire_all()
    return db.get(cm.CastleGame, gid)


def _seat(game, f):
    return next(p for p in game.players if p.faction == f)


def _impulse(db, gid, f, cp, kind="ops", card=None):
    game = _get(db, gid)
    de.tm_impulse_note(db, game, _seat(game, f), kind, card, "t", cp=cp)
    db.commit()


def _imp(player, kind="ops", cp=3, card="C", turn=1, **grants):
    return {"turn": turn, "n": 1, "current": "spain", "passes": 0,
            "log": [{"n": 1, "player": player, "kind": kind, "card": card, "cp": cp, "grants": grants}]}


def _empty_hands(db, gid, keep=()):
    for i in db.query(cm.CastleGameCardInstance).filter_by(game_id=gid, state="in_hand"):
        i.state, i.held_by_player_id = "discarded", None
    db.commit()


def _n(gv, sid, power):
    f = E.land_at(gv, sid).get(power)
    return E.n_units(f["units"]) if f else 0


# ── A1: the last card's CP or event come before the automatic pass ───────────

def test_a1_the_last_card_is_used_before_its_player_passes(new_game, admin_api, player_api, db):
    gid = _game(new_game, admin_api, db)
    _empty_hands(db, gid)
    game = _get(db, gid)
    for f in ("muslim", "portugal", "france"):
        _seat(game, f).passed_current_turn = True
    card = next(i for i in db.query(cm.CastleGameCardInstance).filter_by(game_id=gid, deck_type="main")
                if not de._is_home(i.card) and not de._is_mandatory(i.card) and (i.card.ops_value or 0) >= 2
                and i.card.card_type not in ("response", "combat"))
    card.state, card.held_by_player_id = "in_hand", _seat(game, "spain").id
    game.game_variables = dict(game.game_variables, tm_impulse=dict(I.fresh(1, set()), current="spain"))
    db.commit()
    spain = _api(player_api, "spain")
    spain("POST", f"/games/{gid}/cards/{card.id}/play", params={"faction": "spain"}, json={"play_type": "ops"})
    game = _get(db, gid)
    assert not _seat(game, "spain").passed_current_turn
    assert game.game_variables.get("tm_winter_started_turn") != 1
    assert I.cp_left(game.game_variables["tm_impulse"], 1, "spain") >= 2
    spain("POST", f"/games/{gid}/tm/impulse/done", params={"faction": "spain"})
    game = _get(db, gid)
    assert _seat(game, "spain").passed_current_turn                       # the end of the impulse passes the empty hand
    kinds = [r.action_type for r in db.query(cm.CastleActionLog).filter_by(game_id=gid).order_by(cm.CastleActionLog.id)]
    assert kinds.index("tm_impulse_done") < kinds.index("player_passed")


def test_a1_with_others_still_in_the_game_the_next_one_is_up(new_game, admin_api, player_api, db):
    gid = _game(new_game, admin_api, db)
    game = _get(db, gid)
    for i in db.query(cm.CastleGameCardInstance).filter_by(game_id=gid, state="in_hand", held_by_player_id=_seat(game, "muslim").id):
        i.state, i.held_by_player_id = "discarded", None
    db.commit()
    _impulse(db, gid, "muslim", 2)
    assert not _seat(_get(db, gid), "muslim").passed_current_turn
    r = _api(player_api, "muslim")("POST", f"/games/{gid}/tm/impulse/done", params={"faction": "muslim"}).json()
    assert r["next"] == "portugal" and _seat(_get(db, gid), "muslim").passed_current_turn


# ── A2: Muley Hacen Seizes Zahara is a war for the rest of the game ──────────

def test_a2_zahara_is_a_war_that_no_deal_ends():
    gv = _board()
    assert DIP.relation(gv, "spain", "nasrid") is None
    gv["muley_hacen_zahara"] = True                      # the event's flag alone: games where it already happened too
    assert DIP.relation(gv, "spain", "nasrid") == "war" and DIP.relation(gv, "nasrid", "spain") == "war"
    assert E.at_war(gv, "castile", "nasrid") and not E.at_war(gv, "portugal", "nasrid")
    for kind in ("peace", "alliance"):
        with pytest.raises(TD.Refused, match="never ends"):
            TD.check(gv, 2, "spain", "muslim", [{"kind": kind, "a": "spain", "b": "nasrid"}])


# ── A3: the Nasrid surrender, a form of the Muslim's ─────────────────────────

def _surrendered(held=("almeria",)):
    gv = _board(nasrid=[("almeria", 3, "nasrid.inf.1"), ("guadix", 2, "nasrid.inf.1")])
    gv.update(nasrids_surrender=True, tm_nasrid_evacuation={"turn": 3, "morisco_keys": list(held), "form": True})
    return gv


def test_a3_the_muslim_evacuates_and_places_the_moriscos():
    port = FakeHands(_surrendered())
    p = EV.surrender_due(port)
    assert p["asks"] == "muslim" and EV.surrender_hold(port.gv())
    units = [o["value"] for o in _field_of(p, "units")["options"]]
    assert len(units) == 5 and _field_of(p, "units")["max"] == 4
    p = EV.answer(port, "muslim", {"key": "fez", "units": units[:4]})
    gv = port.gv()
    assert _n(gv, "fez", "nasrid") == 4 and _n(gv, "almeria", "nasrid") + _n(gv, "guadix", "nasrid") == 0
    assert next(m for m in gv["tm_markers"] if m.get("id") == "boabdil")["space"] == "fez"
    assert "tm_nasrid_evacuation" not in gv and EV.surrender_hold(gv)            # the Moriscos still to place
    others = [o["value"] for o in _field_of(p, "reg")["options"] if o["value"] != "almeria"]
    ups = {f["key"]: [o["value"] for o in f["options"]][:f["min"]] for f in p["form"]["fields"] if f["key"] == "up"}
    if others:
        with pytest.raises(EV.Refused, match="22.1"):
            EV.answer(port, "muslim", dict({"reg": [others[0]]}, **ups))
    EV.answer(port, "muslim", dict({"reg": ["almeria"]}, **ups))
    assert _n(port.gv(), "almeria", "morisco") == 2 and EV.surrender_hold(port.gv()) is None


def test_a3_asked_after_the_deal_and_nobody_goes_on_before_the_answer(new_game, admin_api, player_api, db):
    gid = _game(new_game, admin_api, db, nasrids_surrender=True, tm_winter_started_turn=1,
                tm_nasrid_evacuation={"turn": 1, "morisco_keys": [], "form": True})
    game = _get(db, gid)
    de._advance_turn(db, game, None, "t", 1)
    db.commit()
    gv = _get(db, gid).game_variables
    assert EV.pending(gv)["nid"] == EV.SURRENDER
    from app.castle.routers.gameplay import _tm_dipl_actor
    from fastapi import HTTPException
    user = NS(id=_seat(_get(db, gid), "spain").user_id, is_admin=False, display_name="t")
    with pytest.raises(HTTPException) as e:
        _tm_dipl_actor(db, gid, "spain", user)
    assert e.value.status_code == 409 and "22.1" in e.value.detail
    say = lambda who: who("POST", f"/games/{gid}/tm/event", params={"faction": "muslim"}, ok=False,
                          json={"answers": {"key": "fez", "units": []}})
    assert say(_api(player_api, "spain")).status_code in (400, 403)
    ok = say(admin_api)                                                           # the moderator may answer for the Muslim
    assert ok.status_code == 200, ok.text
    assert EV.surrender_hold(_get(db, gid).game_variables) is None


def test_a3_no_key_held_no_moriscos_and_the_old_notice_stays_for_games_in_it():
    port = FakeHands(_surrendered(held=()))
    EV.surrender_due(port)
    assert not EV.answer(port, "muslim", {"key": "fez", "units": []}) and EV.surrender_hold(port.gv()) is None
    old = _surrendered()
    old["tm_nasrid_evacuation"].pop("form")
    port = FakeHands(old)
    assert EV.surrender_due(port) is None and port.gv()["tm_nasrid_evacuation"]["morisco_keys"] == ["almeria"]


# ── A4: the Guanches are the event's player's for that impulse ───────────────

G = [{"cls": "guanche|reg|", "n": 2}]


def _guanches(n=2, bencomo=False, **grants):
    gv = _board(guanche=[("acentejo", n, "guanche.reg.1")])
    gv["tm_markers"] = [m for m in gv["tm_markers"] if not (m.get("kind") == "leader" and m.get("id") == "bencomo")] + \
        ([{"kind": "leader", "id": "bencomo", "space": "acentejo"}] if bencomo else [])
    gv["tm_impulse"] = _imp("france", kind="event", cp=5, **(grants or {"guanche_ok": True}))
    return gv


def _g_picks(gv, n):
    units, _l = E.picked(gv, "acentejo", [])
    cls = next(SP._cls(m) for m in gv["tm_markers"] if m.get("ctype") == "guanche.reg.1")
    return [{"cls": cls, "n": n}]


def test_a4_the_guanches_are_moved_by_the_player_of_the_event():
    gv = _guanches()
    assert E.mover_player(gv, _g_picks(gv, 2)) == "france"
    gv["tm_impulse"] = I.close(gv["tm_impulse"], 1, "france")
    assert E.mover_player(gv, _g_picks(gv, 2)) is None                           # only during that impulse
    assert E.power_player(gv, "guanche") is None


def test_a4_the_rules_of_their_moves():
    gv = _guanches(3, bencomo=True)
    to = next(s for s in E.neighbours("acentejo") if D["spaces"][s].get("zone") == "Canarias")
    chk = lambda picks, dest=to: " ".join(C.check(gv, 1, "acentejo", dest, picks)["hard"])
    ben = [{"item": {"kind": "leader", "id": "bencomo"}}]
    assert "21.8" not in chk(_g_picks(gv, 3) + ben)
    assert "never moves alone" in chk(ben)
    assert "at least two units" in chk(_g_picks(gv, 1))
    assert "larger part" in chk(_g_picks(gv, 2))                                 # Bencomo would keep one of three
    assert "never leave" in chk(_g_picks(gv, 3) + ben, "lisbon")


def test_bencomo_keeps_5_of_his_7_cp_for_the_guanches():
    """TM-111: "take 5 CP to move, assault, or add Guanches units. Finally take 2 CP for use on any desired actions"."""
    st = I.grant(_imp("france", kind="event", cp=7), 1, "france", "Bencomo", guanche_ok=True, guanche_cp=5, guanche_keep=5)
    no = lambda s, a, cp, pw=None: I.guanche_refusal(s, 1, "france", a, cp, pw)
    assert no(st, "militia", 2) is None and "Guanche" in no(st, "regular", 3)
    assert no(st, "guanche", 5) is None and no(st, "assault", 5, ["guanche"]) is None and no(st, "assault", 5, ["france"])
    st, _e, _w = I.spend(st, 1, "france", "militia", cp=2)
    assert no(st, "control", 1) and no(st, "move_clear", 1, ["guanche"]) is None and no(st, "naval_move", 0) is None
    st, e, _w = I.spend(st, 1, "france", "move_clear", cp=1, guanche=True)
    assert e["guanche"] and no(st, "control", 1)                                   # the 2 free CP are gone all the same
    st, _w = I.extend(st, 1, "france", "a resource", 2)
    assert no(st, "control", 2) is None and no(st, "control", 3)                    # a resource's CP are free
    old = I.grant(_imp("france", kind="event", cp=7), 1, "france", "Bencomo", guanche_ok=True, guanche_cp=5)
    assert no(old, "regular", 3) is None                                          # an impulse opened before the ruling


def test_bencomo_through_the_page(new_game, admin_api, player_api, db):
    gid = _game(new_game, admin_api, db, *[{"kind": "unit", "space": "acentejo", "ctype": "guanche.reg.1", "v": 1}] * 2, drop=("acentejo",))
    _impulse(db, gid, "france", 7, kind="event")
    game = db.query(cm.CastleGame).get(gid)
    gv = copy.deepcopy(game.game_variables)
    gv["tm_impulse"] = I.grant(gv["tm_impulse"], game.current_turn, "france", "Bencomo", guanche_ok=True, guanche_cp=5, guanche_keep=5)
    game.game_variables = gv
    db.commit()
    row = lambda k: next(a for a in A.menu(gv, game.current_turn, "france")["actions"] if a["key"] == k)
    assert not row("militia").get("why_not") and not row("guanche").get("why_not")
    note = lambda a, cp: _api(player_api, "france")("POST", f"/games/{gid}/tm/cp", params={"faction": "france"}, ok=False,
                                                    json={"action": a, "cp": cp})
    r = note("other", 3)
    assert r.status_code == 400 and "Guanche" in r.text
    assert note("other", 2).status_code == 200
    assert note("other", 1).status_code == 400
    assert note("guanche", 1).status_code == 200


def test_a4_the_route_moves_them_and_clears_the_marker(new_game, admin_api, player_api, db):
    to = next(s for s in E.neighbours("acentejo") if D["spaces"][s].get("zone") == "Canarias")
    gid = _game(new_game, admin_api, db, *[{"kind": "unit", "space": "acentejo", "ctype": "guanche.reg.1", "v": 1}] * 2,
                {"kind": "control", "space": to, "power": "castile", "shape": "square"}, drop=("acentejo", to))
    _impulse(db, gid, "france", 5, kind="event")
    game = _get(db, gid)
    picks = _g_picks(game.game_variables, 2)
    move = lambda: _api(player_api, "france")("POST", f"/games/{gid}/tm/move", params={"faction": "france"}, ok=False,
                                              json={"from": "acentejo", "to": to, "picks": picks})
    assert move().status_code in (400, 403)                                      # no event, not France's pieces
    game = _get(db, gid)
    game.game_variables = dict(game.game_variables, tm_impulse=I.grant(game.game_variables["tm_impulse"], 1, "france", "x", guanche_ok=True))
    db.commit()
    r = move()
    assert r.status_code == 200, r.text
    gv = _get(db, gid).game_variables
    assert _n(gv, to, "guanche") == 2
    assert not any(m.get("kind") == "control" and m.get("space") == to for m in gv["tm_markers"])


def test_a4_island_peoples_pride_pays_only_for_guanches():
    st = _imp("france", kind="event", cp=5, guanche_ok=True, guanche_only=True, only_label="Island People's Pride")
    assert "21.8" in I.home_refusal(st, 1, "france", "move_clear", ["france"])
    assert I.home_refusal(st, 1, "france", "move_clear", ["guanche"]) is None


# ── A5, A6, A9: the Spring Deployment ────────────────────────────────────────

def _spring(turn=2, **gv):
    return NS(game_type_code="tm", current_turn=turn, game_variables=dict({"tm_board": True, "tm_markers": copy.deepcopy(D["initial"])}, **gv))


def test_a5_the_limited_major_powers_deploy():
    assert SP.deploy_powers(_spring(), "portugal") == ["portugal", "beltranejos"]
    assert SP.deploy_powers(_spring(), "france") == ["france", "catalonia"]
    assert "plasencia" in SP.home_keys_with_troops(_spring(), "beltranejos")
    assert SP.deploy_powers(_spring(peace_alcacovas=True), "portugal") == ["portugal"]
    assert SP.deploy_powers(_spring(beltranejos_surrender=True, catalans_surrender=True), "france") == ["france"]


def test_a6_a_squadron_in_seville_closes_the_gulf_only_with_jerez():
    g = _spring(turn=1)
    g.game_variables["tm_markers"] = [m for m in g.game_variables["tm_markers"] if m.get("ctype") != "spain.ns"] + \
        [{"kind": "unit", "space": "seville", "ctype": "spain.ns", "v": 1, "face": "S"}]
    de._tm_set_control(g.game_variables["tm_markers"], D, "jerez", "beltranejos")
    assert "ceuta" in SP.destinations(g, "portugal", "lisbon", 3)
    de._tm_set_control(g.game_variables["tm_markers"], D, "jerez", "castile")
    assert "ceuta" not in SP.destinations(g, "portugal", "lisbon", 3)


def test_a9_paris_counts_as_a_french_key():
    g = _spring()
    de._tm_set_control(g.game_variables["tm_markers"], D, "paris", "france")
    g.game_variables["tm_markers"].append(_unit("paris", "france.inf.1"))
    assert "paris" in SP.home_keys_with_troops(g, "france")
    assert "paris" in de.tm_replacement_options(g)["france"]["france"]["spaces"]


# ── A7: the leaders of the Beltranejos and Catalonia are ransomed ────────────

def test_a7_their_captive_leaders_have_an_owner():
    lid = {p: next(k for k, L in D["leaders"].items() if L.get("power") == p) for p in ("beltranejos", "catalonia")}
    gv = _board()
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("id") not in lid.values()] + \
        [{"kind": "leader", "id": x, "space": "dungeon.spain"} for x in lid.values()]
    own = {c["id"]: (c["owner"], c["status"]) for c in DIP.captives(gv)}
    assert own[lid["beltranejos"]] == ("portugal", "open") and own[lid["catalonia"]] == ("france", "open")


# ── A8: only the beaten units stay ───────────────────────────────────────────

def test_a8_fresh_units_leave_a_space_where_beaten_ones_stand():
    a, x = _road()
    gv = _board(castile=[(a, 5, None)])
    gv["tm_impulse"] = I.mark_lost(_imp("spain"), 1, a, ["castile"], 2)
    beaten = lambda n: any("lost a field battle" in w for w in C.check(gv, 1, a, x, [{"cls": "castile|inf|R", "n": n}])["warnings"])
    assert not beaten(3) and beaten(4)


# ── B1: the Beltranejos after the Peace of Alcacovas ─────────────────────────

def test_b1_only_the_home_card_as_an_event_moves_them():
    gv = _board()
    gv["tm_impulse"] = _imp("portugal")
    say = lambda action="move_clear": I.beltranejos_refusal(gv, 1, "portugal", action, ["beltranejos"])
    assert say() is None
    gv["peace_alcacovas"] = True
    assert "20.4" in say() and "20.4" in say("assault")
    assert I.beltranejos_refusal(gv, 1, "portugal", "move_clear", ["portugal"]) is None


def test_b1_the_home_card_no_longer_gives_cp(new_game, admin_api, db):
    gid = _game(new_game, admin_api, db)
    game = _get(db, gid)
    game.game_variables = dict(game.game_variables, tm_impulse=dict(I.fresh(1, set()), current="portugal"))
    card = NS(card_natural_id="TM-004", name="x", card_type="home", is_home_card=True, home_card_faction="beltranejos", ops_value=3,
              mandatory_event=False, available_from_turn=1, deck_type="main")
    before = de.tm_play_problem(db, game, _seat(game, "portugal"), card, "main", "ops")
    assert "20.4" not in (before or "")
    game.game_variables = dict(game.game_variables, peace_alcacovas=True)
    assert "20.4" in de.tm_play_problem(db, game, _seat(game, "portugal"), card, "main", "ops")


# ── B2: the Ottomans of Otranto winter there ─────────────────────────────────

def test_b2_the_ottomans_of_otranto_may_stay():
    gv = _board(ottoman=[("otranto", 4, "ottoman.reg.1")])
    gv["tm_markers"].insert(0, {"kind": "control", "space": "otranto", "power": "north_africa", "shape": "square"})
    gv["otranto_seized"] = True
    s = next(s for s in WH.options(gv, 3, "muslim")["stacks"] if s["ref"] == "otranto|ottoman")
    assert s["status"] == "may" and s["stay"] == 4


# ── B3: the Berber Sultanate is not in play before Turn 4 ────────────────────

def test_b3_no_berber_space_before_turn_4():
    gv = _board()
    for t, there in ((3, False), (4, True)):
        assert ("oran" in dict(A._home_spaces(gv, t, "muslim"))) is there
        assert ("oran" in EV.home_spaces(gv, t, "north_africa", "muslim")) is there


# ── B4: John of Asturias in Turn 4 (the table of 19.3) ───────────────────────

def test_b4_john_dies_on_a_1_only_in_turn_4():
    assert WD.DEATH["john"] == {4: (1, 1), 5: (1, 4), 6: (1, 5)}


# ── B6, B7: piracy ───────────────────────────────────────────────────────────

def test_b6_a_sea_zone_only_once_during_the_event():
    gv = _board()
    gv["tm_markers"].append(_ship("portuguese"))
    gv["tm_impulse"] = _imp("spain", kind="event", cp=6, piracy_no_markers=True)
    port, _st = _go(gv, "portuguese", "portugal", "spain", dice=[1, 1], event=True)
    assert I.grants_of(port.gv()["tm_impulse"], 1, "spain")["piracy_zones"] == ["portuguese"]
    port._gv.pop("tm_engagement", None)
    with pytest.raises(E.Refused, match="once during the event"):
        P.start(port, "portuguese", "portugal", "spain", event=True)
    assert "event_once" not in [r["code"] for r in P.requirements(port.gv(), 1, "portuguese", "spain", "portugal", False)]
    assert I.piracy_zone(_imp("spain"), 1, "spain", "portuguese") == _imp("spain")   # without the event's grant, nothing


def _hand_of(db, gid, f, cards, resources, homes=0):
    """A hand of plain cards, resources and Home cards, nothing else."""
    game = _get(db, gid)
    pl = _seat(game, f)
    _empty_hands(db, gid)
    main = db.query(cm.CastleGameCardInstance).filter_by(game_id=gid, deck_type="main").all()
    plain = [i for i in main if not de._is_home(i.card) and i.card.card_natural_id != "TM-130"][:cards]
    home = [i for i in main if de._is_home(i.card)][:homes]
    assert len(plain) == cards and len(home) == homes
    res = []
    for k in range(resources):
        c = cm.CastleCard(game_type_code="tm", card_natural_id=f"TM-PLA{k}", name=f"res {k}", deck_type="naval", ops_value=1)
        db.add(c)
        db.flush()
        res.append(cm.CastleGameCardInstance(game_id=gid, card_id=c.id, deck_type="naval", state="in_deck", draw_order=k))
        db.add(res[-1])
    db.flush()
    for i in plain + home + res:
        i.state, i.held_by_player_id = "in_hand", pl.id
    db.commit()
    return {i.id for i in plain}, {i.id for i in res}


@pytest.mark.parametrize("cards,resources,takes", [(3, 2, "card"), (2, 2, "resource"), (1, 4, "resource"), (0, 1, "resource"),
                                                   (1, 0, "card"), (0, 0, None)])
def test_b7_a_random_draw_from_a_mixed_hand(new_game, admin_api, db, cards, resources, takes):
    gid = _game(new_game, admin_api, db)
    plain, res = _hand_of(db, gid, "spain", cards, resources, homes=1)
    port = EventPort(db, _get(db, gid), None, "t")
    assert port.hand_size("spain") == cards + resources                            # never the Home card (6.1)
    got = port.steal_card("spain", "portugal")
    assert (got in plain) if takes == "card" else (got in res) if takes else got is False


def test_b7_a_resource_drawn_by_an_event_is_kept_or_given_back(new_game, admin_api, db):
    gid = _game(new_game, admin_api, db)
    _plain, res = _hand_of(db, gid, "spain", 0, 1)
    port = EventPort(db, _get(db, gid), None, "t")
    got = port.steal_card("spain", "france")
    port.give_card("france", "spain", got)
    inst = db.get(cm.CastleGameCardInstance, got)
    assert inst.held_by_player_id == _seat(port.game, "spain").id and inst.state == "in_hand"
    port.discard_payable("spain", got)
    assert inst.state == "discarded"


# ── B8: a squadron captured with none of the captor's counters left ─────────

def test_b8_a_captured_squadron_never_vanishes():
    sea = next(iter(D["seas"]))
    pool = D["catalog"]["spain.ns"]["count"]
    gv = _board()
    gv["tm_vp"] = {"store": {p: [] for p in EV.PLAYERS}, "flags": {}}
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("ctype") not in ("spain.ns", "france.ns")] + \
        [_ship(sea, "france")] + [_ship(sea, "spain") for _ in range(pool)]
    port = FakeHands(gv)
    p = _play(port, "TM-049", "spain")
    t = next(o["value"] for o in _field_of(p, "target")["options"] if o["value"].startswith("ns|"))
    EV.answer(port, "spain", {"target": t})
    ms = port.gv()["tm_markers"]
    m = next(m for m in ms if m.get("boarded") == "spain")
    assert (m["ctype"], m["lent_to"], m["orig"]) == ("france.ns", "spain", "france.ns")
    assert E.player_of(E._power(m)) == "spain" and SP.fits_pool(ms, "spain|ns|S")
    assert TD.end_loans(ms) == 0 and m["lent_to"] == "spain"                       # no loan: the Winter does not give it back
    assert [c["captor"] for c in TD.captured_ships(port.gv())] == ["spain"]
    nxt = SP._remake(ms, SP._cls(m), [(sea, 0), ("valencia", 1)])                  # it moves with its mark
    assert next(x for x in nxt if x["space"] == "valencia" and x.get("lent_to"))["boarded"] == "spain"


# ── B9, B11, B12: the Naos ───────────────────────────────────────────────────

NAO = lambda i, z: {"kind": "nao", "id": i, "space": z}
PICK = lambda i: [{"item": {"kind": "nao", "id": i}}]


def _naos(*naos):
    gv = _board()
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("kind") != "nao"] + [NAO(*n) for n in naos]
    return gv


def test_b9_vasco_da_gama_makes_no_navigation_check_on_his_first_attempt_at_zone_4():
    frm = next(z for z in ("ocean_2", "ocean_3") if X.arrows(z, "ocean_4") or X.border(z, "ocean_4"))
    gv = _naos(("vasco_da_gama", frm))
    assert X.arrows(frm, "ocean_4")                                                # a Check for anybody else
    dice = lambda why: [1, 2]                                                      # sunk on any Check, no exploration
    gv2, _left, rep = X.voyage(gv, 5, "portugal", frm, "ocean_4", PICK("vasco_da_gama"), dice, {})
    assert rep["navigation"] == [] and gv2[X.GAMA_4]
    gv3 = dict(gv2, tm_markers=gv["tm_markers"])
    _g, _left, rep = X.voyage(gv3, 5, "portugal", frm, "ocean_4", PICK("vasco_da_gama"), dice, {})
    assert rep["navigation"]                                                       # only once


def test_b11_an_attempt_that_failed_waits_for_a_new_naval_move():
    st = _imp("portugal")
    marks = lambda n: ["ocean_1", "ocean_1>ocean_2"] + I.nao_marks(n, "ocean_1")
    arrive = I.nao_marks("nao_p01", "ocean_1") + ["ocean_1>ocean_2"]
    st, _w = I.spend(st, 1, "portugal", "naval_move", 1, fleet="portugal", start=marks("nao_p01"), arrive=arrive)[:2]
    assert I.cp_left(st, 1, "portugal") == 2
    last = st["log"][0]["spent"][-1]
    assert not I._joins_naval_move(last, "portugal", marks("nao_p01"))             # the same Nao again
    assert not I._joins_naval_move(last, "portugal", marks("nao_p11"))             # another one of the stack, the same way
    assert I._joins_naval_move(last, "portugal", ["ocean_A"] + I.nao_marks("nao_p11", "ocean_A"))


def test_b12_the_built_naos_box_is_next_to_zone_1_only():
    assert X.adjacent_problem("built_naos", "ocean_1", 3) is None
    for z in ("ocean_2", "ocean_3", "ocean_5"):
        assert "16.1" in X.adjacent_problem("built_naos", z, 5)
    assert "16.1" in X.adjacent_problem("built_naos", "ocean_2", 2)                # by Zone 1 on Turn 2 too (25 Dec 2026)


def test_b12_refused_to_a_player_not_to_the_moderator(new_game, admin_api, player_api, db):
    gid = _game(new_game, admin_api, db, NAO("nao_p11", "built_naos"))
    _impulse(db, gid, "portugal", 3)
    body = {"from": "built_naos", "to": "ocean_3", "picks": PICK("nao_p11")}
    r = _api(player_api, "portugal")("POST", f"/games/{gid}/tm/move", json=body, params={"faction": "portugal"}, ok=False)
    assert r.status_code == 400 and "16.1" in r.json()["detail"]
    assert admin_api("POST", f"/games/{gid}/tm/move", json=body).status_code == 200


# ── B10: a settlement is a Naval Move of the player's own impulse ────────────

def test_b10_founding_costs_a_naval_move_in_ones_own_impulse(new_game, admin_api, player_api, db):
    gid = _game(new_game, admin_api, db, NAO("nao_p01", "ocean_1"))
    go = lambda: _api(player_api, "portugal")("POST", f"/games/{gid}/tm/found-settlement", params={"faction": "portugal"},
                                              json={"nao": "nao_p01", "colony": "cape_verde"}, ok=False)
    _impulse(db, gid, "muslim", 2)
    assert go().status_code == 400
    _impulse(db, gid, "portugal", 2)
    r = go()
    assert r.status_code == 200, r.text
    assert I.cp_left(_get(db, gid).game_variables["tm_impulse"], 1, "portugal") == 1


# ── B13: a foreign war once an impulse ───────────────────────────────────────

def test_b13_a_foreign_war_is_not_fought_twice_in_an_impulse(new_game, admin_api, player_api, db):
    war = [_unit("war_burgundy", "france.inf.1")] * 2 + [_unit("war_burgundy", "independent.reg.2-1", v=2)] * 3
    gid = _game(new_game, admin_api, db, *war, drop=("war_burgundy",))
    _impulse(db, gid, "france", 4)
    fight = lambda: _api(player_api, "france")("POST", f"/games/{gid}/tm/foreign-war", params={"faction": "france"},
                                               json={"box": "war_burgundy"}, ok=False)
    r = fight()
    assert r.status_code == 200, r.text
    game = _get(db, gid)
    assert I.foreign_war_fought(game.game_variables["tm_impulse"], 1, "france", "war_burgundy")
    game.game_variables = {k: v for k, v in game.game_variables.items() if k != "tm_engagement"}
    db.commit()
    r = fight()
    assert r.status_code == 400 and "20.9" in r.json()["detail"]
