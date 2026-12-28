"""TM: the audit of the deck, the hand, the resources (6, 8.3, 18.8), the Spring Phase (10)
and the impulses (11). Each case is one finding of the audit, with its rule."""
import copy

import pytest

from app.castle import deck_engine as de
from app.castle import models as cm
from app.castle.games.tm import events as EV
from app.castle.games.tm import impulses as I
from app.castle.games.tm.events_db import EventPort
from tests.test_tm_impulse_flow import _api, _game, _hand
from tests.test_tm_play_b import _fresh, _set, give     # noqa: F401 (a fixture)

CI = cm.CastleGameCardInstance


def _map(db, game, **gv):
    """The game on the map, as at the start of 1470."""
    _set(db, game, tm_board=True, tm_markers=copy.deepcopy(de._tm_board_def()["initial"]), **gv)


# ── CARDS-1: the deck is shuffled, then dealt (6.2, 8) ───────────────────────

def test_the_new_turns_deck_is_shuffled_before_the_deal(new_game, db, monkeypatch):
    game, ps = _game(new_game, db)
    seen, deal = {}, de._auto_draw_for_players

    def spy(db_, game_, *a, **k):
        deck = db_.query(CI).filter_by(game_id=game_.id, state="in_deck", deck_type="main").all()
        seen["orders"] = [i.draw_order for i in deck]
        seen["order"] = [i.id for i in sorted(deck, key=lambda i: i.draw_order or 0)]
        return deal(db_, game_, *a, **k)
    monkeypatch.setattr(de, "_auto_draw_for_players", spy)
    before = {f: {i.id for i in _hand(db, game, p)} for f, p in ps.items()}
    de._advance_turn(db, game, None, "t", game.current_turn)
    assert seen["orders"] and None not in seen["orders"]
    assert sorted(seen["orders"]) == list(range(1, len(seen["orders"]) + 1))
    dealt = {i.id for f, p in ps.items() for i in _hand(db, game, p) if i.deck_type == "main" and not de._is_home(i.card)} \
        - set().union(*before.values())
    assert dealt and dealt == set(seen["order"][:len(dealt)])                # the top of the shuffled deck
    db.rollback()


# ── CARDS-3: Ruler Falls Ill, one card less at the next deal (8.3) ───────────

def test_ruler_falls_ill_is_a_minus_one_card_marker(new_game, db):
    from app.castle import hand_sizes as hs
    game, _ = _game(new_game, db)
    _map(db, game)
    base, cards0 = hs.tm_hand_sizes(game)["portugal"], de._effective_ruler(game, "portugal")["bonus_cards"]
    de._apply_tm090_ruler_falls_ill(db, game, 1, None, "t", target_faction="portugal")
    eff = de._effective_ruler(game, "portugal")
    assert eff["admin"] == 0 and eff["bonus_cards"] == cards0
    assert hs.tm_hand_sizes(game)["portugal"] == base - 1                     # once, not twice
    db.rollback()


@pytest.mark.parametrize("old", (False, True))
def test_ruler_falls_ill_takes_a_card_from_the_next_deal(new_game, db, old):
    sizes = {}
    for ill in (False, True):
        game, ps = _game(new_game, db)
        _map(db, game)
        if ill and old:            # a game under way: played before the marker was placed
            _set(db, game, ruler_modifiers={"portugal": {"ruler_falls_ill": True}})
        elif ill:
            de._apply_tm090_ruler_falls_ill(db, game, 1, None, "t", target_faction="portugal")
        de._advance_turn(db, game, None, "t", 1)
        sizes[ill] = ps["portugal"].cards_next_turn
        assert not (game.game_variables["tm_vp"].get("cards") or {}).get("portugal")      # off once dealt
        assert "ruler_modifiers" not in game.game_variables
        db.rollback()
    assert sizes[True] == sizes[False] - 1


# ── CARDS-4, CARDS-A1, PIRACY-9, PIRACY-10: a random draw from a hand (6.1, 6.3) ──

@pytest.fixture
def resource(db):
    """resource(game, name, cp, player): a naval resource, on top of the pool (player None) or in a
    Warehouse. The test catalogue has none: the cards are for the test only."""
    made = []

    def _make(game, name, cp=0, player=None, deck="naval"):
        card = cm.CastleCard(game_type_code="tm", card_natural_id=f"TM-AUD{len(made)}", name=name, card_type="resource",
                             deck_type=deck, ops_value=cp)
        db.add(card)
        db.flush()
        made.append(card.id)
        i = CI(game_id=game.id, card_id=card.id, deck_type=deck, draw_order=len(made) - 1000,
               state="in_hand" if player else "in_deck", held_by_player_id=player.id if player else None)
        db.add(i)
        db.commit()
        return i
    yield _make
    db.rollback()
    ids = [i for (i,) in db.query(CI.id).filter(CI.card_id.in_(made))]
    db.query(cm.CastleActionLog).filter(cm.CastleActionLog.card_instance_id.in_(ids)).update(
        {"card_instance_id": None}, synchronize_session=False)
    db.query(CI).filter(CI.card_id.in_(made)).delete(synchronize_session=False)
    db.query(cm.CastleCard).filter(cm.CastleCard.id.in_(made)).delete(synchronize_session=False)
    db.commit()


def _clear(db, game, player):
    for i in db.query(CI).filter_by(game_id=game.id, state="in_hand", held_by_player_id=player.id):
        i.state, i.held_by_player_id = "discarded", None
    db.flush()


def _plain(db, game, player, n):
    rows = [i for i in db.query(CI).filter_by(game_id=game.id, deck_type="main", state="discarded")
            if not de._is_home(i.card) and not de._is_mandatory(i.card)][:n]
    for i in rows:
        i.state, i.held_by_player_id = "in_hand", player.id
    db.flush()
    return rows


def test_a_random_draw_compares_cards_with_resources_and_leaves_the_home_cards(new_game, db, resource):
    game, ps = _game(new_game, db)
    pt, port = ps["portugal"], EventPort(db, game, None, "t")
    _clear(db, game, pt)
    home = next(i for i in db.query(CI).filter_by(game_id=game.id, deck_type="main") if de._is_home(i.card))
    home.state, home.held_by_player_id = "in_hand", pt.id
    card = _plain(db, game, pt, 1)[0]
    res = [resource(game, "3 CP", 3, pt)]
    assert port.hand_size("portugal") == 2                                    # the Home card gives no draw
    assert port.random_card("portugal") == res[0].id                          # 1 and 1: from the resources
    card2 = _plain(db, game, pt, 1)[0]
    assert port.random_card("portugal") in (card.id, card2.id)                # 2 cards, 1 resource (the Home card not counted)
    for i in (card, card2):
        i.state, i.held_by_player_id = "discarded", None
    db.flush()
    assert port.steal_card("portugal", "spain") == res[0].id and res[0].held_by_player_id == ps["spain"].id
    assert port.random_card("portugal") is None                               # only the Home card left
    db.rollback()


# ── CARDS-5, CARDS-6: what may be taken back from the discard pile (6.1, 6.2) ──

def test_no_card_played_in_a_headline_a_siege_or_the_spring_is_taken_back(new_game, db):
    game, ps = _game(new_game, db)
    port = EventPort(db, game, None, "t")
    rows = [i for i in db.query(CI).filter_by(game_id=game.id, deck_type="main", state="discarded") if not de._is_home(i.card)][:6]
    mine = lambda f: {c["id"] for c in port.discard_pile(f) if c["mine_this_turn"]}
    assert len(rows) == 6 and not mine("spain")
    a, b, c, d, e, _f = (i.card for i in rows)
    log = lambda t, data: de._log(db, game.id, game.current_turn or 1, None, "t", t, data)
    log("headlines_revealed", {"order": [
        {"rank": 4, "faction": "spain", "support_card_natural_id": a.card_natural_id, "headline_card_natural_id": b.card_natural_id}]})
    log("tm_assault_start", {"player": "france", "by": "spain", "card": c.name})
    log("tm_dow", {"faction": "spain", "paid": [d.name]})
    log("tm_engage_card", {"player": "france", "card": e.name})
    db.flush()
    assert mine("spain") == {i.id for i in rows[:4]} and mine("france") == {rows[4].id}
    # and as an event only once in the turn, whoever played it: not those discarded for their CP
    ev = lambda x: de._tm_event_played_this_turn(db, game, x.card_natural_id)
    assert ev(c) and ev(e) and not ev(a) and not ev(b) and not ev(d)
    log("tm_war_preparations", {"faction": "spain"})
    db.flush()
    assert de._tm_event_played_this_turn(db, game, "TM-097")
    db.rollback()


def _home_in_the_pile(db, game, faction):
    i = next(x for x in db.query(CI).filter_by(game_id=game.id, deck_type="main")
             if de._is_home(x.card) and x.card.home_card_faction == faction)
    i.state = "discarded"
    db.flush()
    return i


def test_a_used_home_card_is_not_in_the_discard_pile(new_game, db):
    game, ps = _game(new_game, db)
    port = EventPort(db, game, None, "t")
    homes = {_home_in_the_pile(db, game, f).id for f in ("spain", "muslim")}
    assert not homes & {c["id"] for c in port.discard_pile("spain")}
    # an event of a game under way that already waits with one: no server error, Spain chooses again
    gone = next(iter(homes))
    form = EV._tanto_take(port, "spain", {"data": {}}, gone)
    assert form["data"]["step"] == "retrieve" and str(gone) not in [o["value"] for o in form["fields"][0]["options"]]
    db.rollback()


# ── CARDS-2: a resource is revealed as it arrives, in any phase (6.3, 18.8) ──

def _rows(db, game, kind):
    return [r.action_data for r in db.query(cm.CastleActionLog).filter_by(game_id=game.id, action_type=kind)
            .order_by(cm.CastleActionLog.id)]


def test_a_resource_drawn_by_an_event_is_revealed(new_game, db, resource):
    game, ps = _game(new_game, db)
    _map(db, game)
    port = EventPort(db, game, None, "t")
    vp = resource(game, "+2 VP")
    assert port.draw_to_hand("muslim", "naval") and vp.state == "removed" and vp.held_by_player_id is None
    assert [v["vp"] for v in game.game_variables["tm_vp"]["store"]["muslim"] if v.get("label") == "Resource: +2 VP"] == [2]
    draw, n = resource(game, "Draw Card"), len(_hand(db, game, ps["muslim"]))
    db.query(CI).filter_by(game_id=game.id, deck_type="main", state="discarded").first().state = "in_deck"
    db.commit()
    assert port.draw_to_hand("muslim", "naval") and draw.state == "discarded"
    assert len(_hand(db, game, ps["muslim"])) == n + 1                       # "draw that card immediately"
    cp = resource(game, "3 CP", 3)
    assert port.draw_to_hand("muslim", "naval") and cp.state == "in_hand"     # CP: kept in the Warehouse, unnamed
    assert [r["card"] for r in _rows(db, game, "tm_resource_revealed")] == ["+2 VP", "Draw Card"]
    # in the Winter the card comes with the next deal (18.8)
    _set(db, game, tm_winter_started_turn=game.current_turn)
    resource(game, "Draw Card")
    n = len(_hand(db, game, ps["muslim"]))
    port.draw_to_hand("muslim", "naval")
    assert len(_hand(db, game, ps["muslim"])) == n
    assert [m["note"] for m in game.game_variables["tm_vp"]["cards"]["muslim"]] == ["Resource: draw a card"]


def test_the_events_that_give_a_resource_keep_what_it_gave(new_game, db, resource):
    """The event's own handler must not write back the state as it was before the reveal."""
    for nid, name in (("TM-099", "Aixa, Palace Intrigue"), ("TM-083", "Missive between Kings"),
                      ("TM-021", "Mediterranean Trade Control")):
        game, ps = _game(new_game, db)
        _map(db, game)
        de.tm_impulse_note(db, game, ps["muslim"], "event", None, "t")
        resource(game, "+2 VP")
        port = EventPort(db, game, None, "t")
        port.roll = lambda n, why: [1] * n              # in TM-021 Portugal's trade rolls first: it may win this very resource
        EV.on_play(port, nid, name, "muslim")
        db.commit()
        got = game.game_variables["tm_vp"]["store"].get("muslim") or []
        assert got, (nid, [(x.action_type, x.action_data) for x in db.query(cm.CastleActionLog).filter_by(game_id=game.id).order_by(cm.CastleActionLog.id)][-8:])
        assert [v["vp"] for v in got if v.get("label") == "Resource: +2 VP"] == [2], nid


def test_a_settlements_resource_is_revealed_when_it_is_taken(new_game, db, resource):
    game, ps = _game(new_game, db)
    i = resource(game, "+1 VP")
    name = next(n for n, c in de.TM_COLONIES.items() if c.get("type") != "caravan")
    cols = dict(game.game_variables.get("colonies") or {})
    cols[name] = dict(cols.get(name) or {}, owner="portugal", resource_id=i.id)
    _map(db, game, colonies=cols)
    port = EventPort(db, game, None, "t")
    EV._capture_settlement(port, name, "spain")
    gv = game.game_variables
    assert gv["colonies"][name]["owner"] == "spain" and gv["colonies"][name]["resource_id"] != i.id and i.state == "removed"
    assert any(v.get("label") == "Resource: +1 VP" for v in gv["tm_vp"]["store"]["spain"])
    db.rollback()


def test_a_resource_left_in_the_hand_by_an_older_game_has_its_effect_when_played(new_game, db, resource, player_api):
    game, ps = _game(new_game, db)
    _map(db, game)
    i = resource(game, "+2 VP", 0, ps["muslim"])
    _plain(db, game, ps["muslim"], 2)
    de.tm_impulse_note(db, game, ps["muslim"], "ops", None, "t", cp=3)
    db.commit()
    _api(player_api, "muslim")("POST", f"/games/{game.id}/cards/{i.id}/play", params={"faction": "muslim"}, json={"play_type": "ops"})
    game, ps = _fresh(db, game.id)
    assert any(v.get("label") == "Resource: +2 VP" for v in game.game_variables["tm_vp"]["store"]["muslim"])
    assert not game.game_variables["tm_impulse"]["log"][-1].get("extensions")          # not an extension of the impulse


# ── CARDS-7, WINTER-12: the unit is lost only if the pool has none (17.1, 18.8) ──

def _units(game, power, space):
    cat = de._tm_board_def()["catalog"]
    return [m for m in game.game_variables["tm_markers"] if m.get("kind") == "unit" and m.get("space") == space
            and (cat.get(m.get("ctype")) or {}).get("power") == power]


def test_a_resources_cavalry_uses_the_other_counters(new_game, db, resource):
    """The Muslim's 1470 set-up has every 1-value North African cavalry counter on the map."""
    game, ps = _game(new_game, db)
    _map(db, game)
    n = lambda: sum(int(m.get("v") or 1) for m in game.game_variables["tm_markers"]
                    if m.get("kind") == "unit" and m.get("ctype", "").startswith("north_africa.cav"))
    before = n()
    resource(game, "1 Cavalry Unit")
    EventPort(db, game, None, "t").draw_to_hand("muslim", "naval")
    assert n() == before + 1 and "lost" not in _rows(db, game, "tm_resource_revealed")[-1]["effect"]
    from app.castle.games.tm.spring import overdrawn
    assert not overdrawn(game.game_variables["tm_markers"])
    db.rollback()


def test_a_replacement_makes_change_and_is_short_only_with_an_empty_pool(new_game, db):
    from app.castle.games.tm import spring as SP
    game, _ = _game(new_game, db)
    _map(db, game)
    cat = de._tm_board_def()["catalog"]
    ones = int(cat["nasrid.inf.1"]["count"])
    ms = [m for m in game.game_variables["tm_markers"]
          if not (m.get("kind") == "unit" and (cat.get(m.get("ctype")) or {}).get("power") == "nasrid")]
    ms += [{"kind": "unit", "space": f"x{k}" if k else "malaga", "ctype": "nasrid.inf.1", "v": 1, "face": "R"} for k in range(ones)]
    _set(db, game, tm_markers=ms, tm_replacements={"turn": 1, "picks": {"muslim": {"nasrid": {"space": "malaga", "kind": "regular"}}}})
    de._tm_place_replacements(db, game, 1, None, "t")
    rep = _rows(db, game, "tm_replacements_placed")[-1]
    assert rep["short"] == [] and sum(m["v"] for m in _units(game, "nasrid", "malaga")) == 2
    # and with every counter of the type on the map: short
    full = [m for m in ms if m.get("ctype") != "nasrid.inf.1"]
    for ct in [k["ct"] for k in SP._kinds("nasrid|inf|R")]:
        v = max(next(k["values"] for k in SP._kinds("nasrid|inf|R") if k["ct"] == ct))
        full += [{"kind": "unit", "space": f"y{ct}{k}", "ctype": ct, "v": v, "face": "R"} for k in range(int(cat[ct]["count"]))]
    _set(db, game, tm_markers=full, tm_replacements={"turn": 1, "picks": {"muslim": {"nasrid": {"space": "malaga", "kind": "regular"}}}})
    de._tm_place_replacements(db, game, 1, None, "t")
    assert _rows(db, game, "tm_replacements_placed")[-1]["placed"] == []
    db.rollback()


# ── SPRING-1: the last card's CP are spent before the phase may end (11.0) ───

def _api_post(player_api, f, path, **kw):
    return _api(player_api, f)("POST", path, params={"faction": f}, **kw)


@pytest.mark.parametrize("planned", (False, True))
def test_the_last_card_of_the_last_player_still_gives_its_cp(new_game, player_api, admin_api, db, planned):
    game, ps = _game(new_game, db)
    _map(db, game)
    gid = game.id
    _clear(db, game, ps["muslim"])
    card = _plain(db, game, ps["muslim"], 1)[0]
    for f in ("portugal", "spain", "france"):
        _clear(db, game, ps[f])
        if not planned:
            ps[f].passed_current_turn = True
        else:
            _plain(db, game, ps[f], 1)       # it passes for good ahead of its impulse, card and all
    db.commit()
    if planned:
        for f in ("portugal", "spain"):
            _api_post(player_api, f, f"/games/{gid}/end-turn")
    db.expire_all()
    _api_post(player_api, "muslim", f"/games/{gid}/cards/{card.id}/play", json={"play_type": "ops"})
    game, ps = _fresh(db, gid)
    assert not ps["muslim"].passed_current_turn and not game.game_variables.get("tm_winter_started_turn")
    _api_post(player_api, "muslim", f"/games/{gid}/tm/actions", json={"action": "militia", "choice": "fez"})
    if planned:
        r = _api_post(player_api, "muslim", f"/games/{gid}/tm/impulse/done")
    else:                                                                      # the moderator ends it for him
        r = admin_api("POST", f"/games/{gid}/tm/impulse/done", params={"faction": "muslim"})
    game, ps = _fresh(db, gid)
    assert ps["muslim"].passed_current_turn                                    # with no card left he must pass, now
    if planned:
        assert r.json()["next"] == "portugal" or ps["portugal"].passed_current_turn
        assert not game.game_variables.get("tm_winter_started_turn")          # France still has its impulse
        assert game.game_variables["tm_impulse"]["current"] == "france"
    else:
        assert game.game_variables["tm_winter_started_turn"] == game.current_turn


# ── SPRING-2: a Response card interrupts, whoever is next (6.1) ──────────────

@pytest.mark.parametrize("who", ("portugal", "france"))
def test_a_response_card_leaves_the_impulse_and_the_next_one_alone(new_game, player_api, db, give, who):
    game, ps = _game(new_game, db)
    _map(db, game)
    gid = game.id
    card, resp = _plain(db, game, ps["muslim"], 1)[0], give(game, ps[who], "TM-053", "Nobles Return Home", "response")
    _plain(db, game, ps["muslim"], 1)
    _plain(db, game, ps[who], 1)
    db.commit()
    _api_post(player_api, "muslim", f"/games/{gid}/cards/{card.id}/play", json={"play_type": "ops"})
    game, ps = _fresh(db, gid)
    left = I.budget(game.game_variables["tm_impulse"], 1, "muslim")["left"]
    # the moment after his action, that player asked to be waited for
    _set(db, game, tm_impulse_gate={"turn": 1, "n": 1, "next": "muslim", "waiting": [who], "kind": "action"})
    _api_post(player_api, who, f"/games/{gid}/cards/{resp.id}/play", json={"play_type": "event"})
    game, ps = _fresh(db, gid)
    st = game.game_variables["tm_impulse"]
    assert st["current"] == "portugal" and st["log"][-1]["kind"] == "response" and st["log"][-1]["player"] == who
    assert I.open_impulse(st, 1)["player"] == "muslim" and I.budget(st, 1, "muslim")["left"] == left
    if EV.pending(game.game_variables):
        gv = {k: v for k, v in game.game_variables.items() if k not in ("tm_event", "tm_impulse_gate")}
        game.game_variables = gv
        db.commit()
    _api_post(player_api, "muslim", f"/games/{gid}/tm/impulse/done")
    game, ps = _fresh(db, gid)
    st = game.game_variables["tm_impulse"]
    assert I.may_play(st, 1, "portugal", set()) is None                         # Portugal keeps its own impulse


def test_a_response_card_with_no_impulse_under_way_is_the_players_own(new_game, db, give):
    game, ps = _game(new_game, db)
    st, _ = I.note(I.fresh(1, set()), 1, "muslim", "ops", set(), cp=2)
    st = I.close(st, 1, "muslim")
    st, w = I.note(st, 1, "portugal", "event", set(), card="Nobles Return Home", out_of_turn=True)
    assert not w and st["n"] == 2 and st["current"] == "spain" and st["log"][-1]["kind"] == "event"
    # for its CP it is an impulse like any other, also where nobody ends his (the moderator, or the rules off)
    st, _ = I.note(st, 1, "spain", "ops", set(), card="Witchcraft", cp=3, out_of_turn=True)
    assert st["n"] == 3 and st["log"][-1]["kind"] == "ops"


# ── SPRING-6: one resource an impulse (11.0, 18.8) ───────────────────────────

def test_an_impulse_is_extended_once(new_game, player_api, admin_api, db, resource):
    game, ps = _game(new_game, db)
    _map(db, game)
    gid, a, b = game.id, resource(game, "3 CP", 3, ps["muslim"]), resource(game, "2 CP", 2, ps["muslim"])
    _plain(db, game, ps["muslim"], 1)
    de.tm_impulse_note(db, game, ps["muslim"], "ops", None, "t", cp=2)
    de.tm_spend_cp(db, game, "muslim", "regular", None, "t", cp=2)                  # a resource comes after them (11.0)
    db.commit()
    play = lambda i, **kw: _api_post(player_api, "muslim", f"/games/{gid}/cards/{i.id}/play", json={"play_type": "ops"}, **kw)
    play(a)
    bad = play(b, ok=False)
    assert bad.status_code == 400 and "already extended" in bad.json()["detail"]
    game, ps = _fresh(db, gid)
    assert I.budget(game.game_variables["tm_impulse"], 1, "muslim")["total"] == 5
    # by hand (the moderator, or a game with the rules off): done, with a warning
    st, w = I.extend(game.game_variables["tm_impulse"], 1, "muslim", "2 CP", 2)
    assert "already extended" in w[0] and I.budget(st, 1, "muslim")["total"] == 7
    # Spain's extension without a resource (11.0) takes its place too
    sp = {"turn": 1, "n": 1, "current": "france", "log": [{"n": 1, "player": "spain", "kind": "ops", "cp": 2, "special_ext": {"kind": "mesta"}}]}
    assert "already extended" in I.may_play(sp, 1, "spain", set(), resource=True)


# ── SPRING-4: the +1 of a repeated action, also on the map (11.0) ────────────

def _stack_at(gv, space):
    from app.castle.games.tm.spring import _cls
    cls = next(_cls(m) for m in gv["tm_markers"] if m.get("kind") == "unit" and m.get("space") == space and _cls(m)
               and _cls(m).startswith("north_africa|inf"))
    return [{"cls": cls, "n": 1}]


def _extended(db, game, cp, spent):
    st, _ = I.note(I.fresh(1, set()), 1, "muslim", "ops", set(), card="TM card 1", cp=I.ACTIONS[spent][1])      # all the card's CP
    st, _, _ = I.spend(st, 1, "muslim", spent)
    st, _ = I.extend(st, 1, "muslim", f"{cp} CP", cp)
    _set(db, game, tm_impulse=st)


def test_a_move_repeated_with_the_resource_costs_one_more(new_game, player_api, db):
    game, ps = _game(new_game, db)
    _map(db, game)
    gid = game.id
    _extended(db, game, 2, "move_clear")
    picks = _stack_at(game.game_variables, "fez")
    go = lambda a, b, **kw: _api_post(player_api, "muslim", f"/games/{gid}/tm/move", json={"from": a, "to": b, "picks": picks}, **kw)
    import json as _j
    t = _api(player_api, "muslim")("GET", f"/games/{gid}/tm/move-targets", params={
        "faction": "muslim", "from": "fez", "picks": _j.dumps(picks)}).json()["targets"]
    assert next(x for x in t if x["to"] == "meknes")["cost"] == 2               # the map says it too
    assert go("fez", "meknes").json()["cost"] == 2
    game, _ = _fresh(db, gid)
    spent = game.game_variables["tm_impulse"]["log"][-1]["spent"]
    assert [s["cp"] for s in spent] == [1, 2] and not _rows(db, game, "tm_impulse_warning")
    bad = go("meknes", "fez", ok=False)                                         # 1 CP left: refused
    assert bad.status_code == 400 and "costs 2 CP" in bad.json()["detail"]


def test_what_the_map_charges_for_each_action():
    from types import SimpleNamespace
    from app.castle.routers.gameplay import _tm_map_cp
    for key in ("move_pass", "naval_transport", "naval_move", "assault", "piracy", "foreign_war"):
        base = I.ACTIONS[key][1]
        st, _ = I.note(I.fresh(1, set()), 1, "muslim", "ops", set(), card="TM card 1", cp=base)
        st, _, _ = I.spend(st, 1, "muslim", key, cp=base)
        g = lambda st: SimpleNamespace(game_variables={"tm_impulse": st}, current_turn=1)
        assert _tm_map_cp(g(st), "muslim", key) == base
        ext, _ = I.extend(st, 1, "muslim", "3 CP", 3)
        assert _tm_map_cp(g(ext), "muslim", key) == base + 1 and _tm_map_cp(g(ext), "muslim", key, base + 1) == base + 2
        assert _tm_map_cp(g(ext), "france", key) == base                       # another player acting in his impulse
        home = dict(ext, log=[dict(ext["log"][0], card="Sultanate of Fez")])
        assert _tm_map_cp(g(home), "muslim", key) == base                      # a Home card: no limitation (SPRING-3)


# ── SPRING-13: the Plague's losses of a Spring deployment, over the routes ───

def test_the_plague_waits_for_its_player_in_the_spring(new_game, player_api, admin_api, db, monkeypatch):
    from app.castle import tm_spring
    from app.castle.games.tm.spring_db import DbPort as SpringPort
    game, _ = _game(new_game, db)
    _map(db, game)
    gid = game.id
    ms = [m for m in game.game_variables["tm_markers"] if not (m.get("space") in ("lisbon", "coimbra") and m.get("kind") in ("unit", "leader"))]
    ms += [{"kind": "unit", "space": "lisbon", "ctype": "portugal.inf.2", "v": 2, "face": "R"},
           {"kind": "unit", "space": "lisbon", "ctype": "portugal.cav.2-1", "v": 2},
           {"kind": "status", "type": "plague", "space": "lisbon"}]
    _set(db, game, tm_markers=ms, tm_spring={"turn": 1, "stage": "troops", "idx": 1, "done": {}, "order": ["muslim", "portugal", "spain", "france"]})
    dice = [1, 5, 2, 6]
    monkeypatch.setattr(SpringPort, "die", lambda self, why: dice.pop(0))
    inf, cav = "portugal|inf|R", "portugal|cav|"
    plans = [{"power": "portugal", "origin": "lisbon", "dest": "coimbra", "units": {inf: 2, cav: 2}, "leaders": []},
             {"power": "beltranejos", "skip": True}]
    r = _api_post(player_api, "portugal", f"/games/{gid}/tm/spring/deploy", json={"plans": plans}).json()
    assert r["plague"][0]["hits"] == 2 and r["current"] == "portugal" and not dice
    assert _api(player_api, "portugal")("GET", f"/games/{gid}/tm/spring", params={"faction": "portugal"}).json()["plague"]
    assert _api_post(player_api, "portugal", f"/games/{gid}/tm/spring/deploy", ok=False, json={"plans": plans}).status_code == 400
    # the moderator may answer for the player, as in the rest of the Spring
    r = admin_api("POST", f"/games/{gid}/tm/spring/deploy", params={"faction": "portugal"},
                  json={"losses": {"portugal": [{"cls": inf, "n": 1}, {"cls": cav, "n": 1}]}}).json()
    game, _ = _fresh(db, gid)
    there = [(m["ctype"][:12], m["v"]) for m in game.game_variables["tm_markers"] if m.get("space") == "coimbra" and m.get("kind") == "unit"]
    assert sorted(there) == [("portugal.cav", 1), ("portugal.inf", 1)] and tm_spring.state(game)["done"]["troops:portugal"]
    assert not any(m.get("space") == "lisbon" and m.get("kind") == "unit" and de._tm_board_def()["catalog"][m["ctype"]]["unit"] != "ns"
                   for m in game.game_variables["tm_markers"])
