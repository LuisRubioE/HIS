"""TM: the second audit of December 2026: naval moves and combat, piracy, the Winter, the leaders
that enter and the Plague (16, 18, 8.1, 13.1)."""
import copy

import pytest

from app.castle import deck_engine as de, models as cm
from app.castle.games.tm import engagement as E
from app.castle.games.tm import impulses as IMP
from app.castle.games.tm import naval as N
from tests.conftest import tm_headlines_over

D = de._tm_board_def()
SHIP = lambda space, power="spain", face="S": {"kind": "unit", "space": space, "ctype": f"{power}.ns", "v": 1, "face": face}
LEAD = lambda lid, space: {"kind": "leader", "id": lid, "space": space}
SQ = lambda power, n=1, face="S": [{"cls": f"{power}|ns|{face}", "n": n}]
SEATS = {"muslim": "p1", "portugal": "p2", "spain": "p3", "france": "p4"}


class Table:
    """A game on the TM map through its routes, with the rules enforced."""
    def __init__(self, new_game, admin_api, player_api, db, markers=(), turn=1, clear=(), **gv):
        self.gid, self.db, self.admin, self.api = new_game("tm")["id"], db, admin_api, player_api
        ms = [m for m in copy.deepcopy(D["initial"]) if m.get("space") not in clear and m.get("kind") != "leader"
              or m.get("kind") == "leader" and m.get("id") not in {x.get("id") for x in markers}] + copy.deepcopy(list(markers))
        self.put(dict({"tm_board": True, "tm_markers": ms}, **gv), turn)

    @property
    def game(self):
        self.db.expire_all()
        return self.db.get(cm.CastleGame, self.gid)

    @property
    def gv(self):
        return self.game.game_variables or {}

    def put(self, gv, turn=None):
        g = self.game
        g.current_turn = turn or g.current_turn
        de._tm_save_gv(self.db, g, dict(g.game_variables or {}, **gv))
        self.db.commit()

    def call(self, who, method, path, json=None, **params):
        api = self.admin if who == "moderator" else self.api(SEATS[who])
        kw = {"params": dict(params, **({} if who == "moderator" else {"faction": who}))}
        return api(method, f"/games/{self.gid}{path}", ok=False, **kw, **({"json": json} if json is not None else {}))

    def move(self, who, frm, to, picks, **params):
        return self.call(who, "POST", "/tm/move", {"from": frm, "to": to, "picks": picks}, **params)

    def ships(self, space, power):
        return sum(int(m.get("v") or 1) for m in self.gv["tm_markers"] if m.get("space") == space and m.get("ctype") == f"{power}.ns")

    def at(self, lid):
        return next((m.get("space") for m in self.gv["tm_markers"] if m.get("kind") == "leader" and m.get("id") == lid), None)


@pytest.fixture
def table(new_game, admin_api, player_api, db):
    return lambda *a, **kw: Table(new_game, admin_api, player_api, db, *a, **kw)


def dice(monkeypatch, *faces, then=3):
    """The dice of the server, in order; after them, `then`."""
    from app.castle.rng import GameRng
    left = list(faces)
    monkeypatch.setattr(GameRng, "die", lambda self, sides=6, *, why="": left.pop(0) if left else then)
    monkeypatch.setattr(GameRng, "dice", lambda self, n, sides=6, *, why="": [left.pop(0) if left else then for _ in range(n)])


def card(t, nid, name, holder=None, state="in_deck", **kw):
    """A card of the game, in a hand or a pile; the test database has no catalogue. Its instance's id."""
    c = t.db.query(cm.CastleCard).filter_by(game_type_code="tm", card_natural_id=nid).first()
    if c is None:
        c = cm.CastleCard(**dict({"game_type_code": "tm", "card_natural_id": nid, "name": name, "card_type": "event", "deck_type": "main",
                                  "ops_value": 3, "after_event_action": "discard"}, **kw))
        t.db.add(c)
        t.db.flush()
    who = next((p for p in t.game.players if p.faction == holder), None)
    i = cm.CastleGameCardInstance(game_id=t.gid, card_id=c.id, deck_type=c.deck_type, state="in_hand" if who else state,
                                  held_by_player_id=who.id if who else None)
    t.db.add(i)
    t.db.commit()
    return i.id


def winter(**st):
    return {"tm_winter_started_turn": 1, "forced_events_applied_turn": 1,
            "tm_resources": dict({"turn": 1, "done": {}, "pending": {}, "started": True}, **st)}


# ── REGB-1, REGB-A1: the Winter's Algiers Regency step ───────────────────────

def _algiers(table, *more):
    return table([SHIP("algiers", "north_africa", "C") for _ in range(3)] + [LEAD("barbarossa", "algiers"),
                 {"kind": "control", "space": "algiers", "power": "north_africa"}] + list(more),
                 clear=("algiers",), algiers_regency=True, **winter(algiers=True, await_events=True))


def test_regb1_the_six_cp_of_the_winters_algiers_regency_move_ships(table):
    t = _algiers(table)
    pk = SQ("north_africa", 2, "C") + [{"item": {"kind": "leader", "id": "barbarossa"}}]
    import json
    r = t.call("muslim", "GET", "/tm/move-targets", **{"from": "algiers", "picks": json.dumps(pk)})
    assert {x["to"] for x in r.json()["targets"]} & {"alboran", "barbary"}, r.text
    zone = next(x["to"] for x in r.json()["targets"])
    r = t.move("muslim", "algiers", zone, pk)
    assert r.status_code == 200, r.text
    assert t.ships(zone, "north_africa") == 2 and t.at("barbarossa") == zone
    assert IMP.budget(t.gv["tm_impulse"], 1, "muslim") == {"total": 6, "used": 1, "left": 5}
    menu = {a["key"]: a for a in t.call("muslim", "GET", "/tm/actions").json()["actions"]}
    assert not menu["naval_move"].get("why_not") and menu["regular"]["why_not"]
    # another stack of the same Naval Move costs nothing (16.1); no land unit moves, nor another player's ships
    assert t.move("muslim", "algiers", zone, SQ("north_africa", 1, "C")).status_code == 200
    assert IMP.budget(t.gv["tm_impulse"], 1, "muslim")["left"] == 5
    assert t.move("muslim", "agadir", "marrakech", [{"cls": "north_africa|inf|R", "n": 1}]).status_code == 400
    assert t.move("spain", "corunna", "cantabrian", SQ("spain")).status_code == 400


def test_regb1_piracy_spends_them_too_and_the_step_closes_them(table):
    t = _algiers(table, SHIP("alboran", "north_africa", "C"))
    r = t.call("muslim", "POST", "/tm/piracy", {"zone": "alboran", "target": "spain"})
    assert r.status_code == 200, r.text
    assert IMP.budget(t.gv["tm_impulse"], 1, "muslim")["left"] == 4
    r = t.call("muslim", "POST", "/tm/resources/roll", {"key": "algiers:muslim"})
    if E.state(t.gv):
        assert r.status_code == 400
        assert t.call("moderator", "POST", "/tm/engagement", {"action": "close"}).status_code == 200
        r = t.call("muslim", "POST", "/tm/resources/roll", {"key": "algiers:muslim"})
    assert r.status_code == 200, r.text
    assert IMP.winter_player(t.gv["tm_impulse"], 1) is None
    r = t.move("muslim", "algiers", "barbary", SQ("north_africa", 1, "C"))
    assert r.status_code == 400 and "18.7" in r.text


def test_regb1_a_game_already_in_that_step_gets_the_cp_less_its_piracy(table):
    t = _algiers(table)
    t.put({"tm_algiers_zones": {"turn": 1, "zones": ["alboran"]}})
    assert "tm_impulse" not in t.gv or IMP.winter_player(t.gv["tm_impulse"], 1) is None
    assert t.move("muslim", "algiers", "barbary", SQ("north_africa", 1, "C")).status_code == 200
    assert IMP.budget(t.gv["tm_impulse"], 1, "muslim") == {"total": 4, "used": 1, "left": 3}


def test_regb_a1_nobody_goes_home_before_the_algiers_regency_is_played(table):
    t = _algiers(table)
    for key in ("home:spain", "fleet:spain"):
        r = t.call("spain", "POST", "/tm/resources/roll", {"key": key, "opts": {"plan": {}}})
        assert r.status_code == 400 and "Algiers Regency" in r.text, r.text
    assert "tm_winter_orders_done" not in t.gv and not t.gv["tm_resources"]["done"]
    assert t.call("muslim", "POST", "/tm/resources/roll", {"key": "algiers:muslim"}).status_code == 200
    assert not t.gv["tm_resources"].get("await_events")                    # the Plague and militia dice, now
    r = t.call("spain", "POST", "/tm/resources/roll", {"key": "home:spain", "opts": {"plan": {}}})
    assert "Algiers" not in r.text


# ── SEC-5, REGB-10, SEC-8: nothing of the Winter before the Winter ───────────

def _pass_all(t):
    g = t.game
    for p in g.players:
        p.passed_current_turn = True
    t.db.commit()
    t.call("moderator", "GET", "/tm/resources")


def test_sec5_a_player_does_not_apply_the_required_events_in_the_action_phase(table):
    t = table(turn=5)
    card(t, "TM-033", "Algiers Regency", mandatory_event=True)
    tm_headlines_over(t.db, t.gid)
    r = t.call("france", "POST", "/tm/apply-forced-events")
    assert r.status_code == 400 and "18.1" in r.text
    assert not t.gv.get("algiers_regency") and "forced_events_applied_turn" not in t.gv


def test_regb10_applied_early_by_the_moderator_the_algiers_step_still_comes(table):
    t = table(turn=5)
    card(t, "TM-033", "Algiers Regency", mandatory_event=True)
    tm_headlines_over(t.db, t.gid)
    assert t.call("moderator", "POST", "/tm/apply-forced-events").status_code == 200
    assert t.gv.get("algiers_regency") and t.gv["forced_events_applied_turn"] == 5
    _pass_all(t)
    assert t.gv["tm_winter_started_turn"] == 5 and t.gv["tm_resources"]["algiers"] is True
    assert IMP.winter_player(t.gv["tm_impulse"], 5) == "muslim"


def test_sec8_by_hand_only_once_the_winter_has_begun(table):
    t = table([{"kind": "unit", "space": "braga", "ctype": "portugal.inf.1", "v": 1, "face": "M"}])
    tm_headlines_over(t.db, t.gid)
    key = {"key": "disband:portugal"}
    r = t.call("portugal", "POST", "/tm/resources/by-hand", key)
    assert r.status_code == 400 and "Winter has not begun" in r.text, r.text
    assert t.call("moderator", "POST", "/tm/resources/by-hand", key).status_code == 200


# ── REGB-6: the visitors' one formation, whoever comes with them (18.5, exceptions 4 and 5) ─

def _reg(space, power, n=1, face="R"):
    return [{"kind": "unit", "space": space, "ctype": f"{power}.inf.1", "v": 1, "face": face} for _ in range(n)]


def _control(sid, power):
    return {"kind": "control", "space": sid, "power": power}


@pytest.mark.parametrize("host", [False, True])
@pytest.mark.parametrize("player,guest,own,frm,host_from,key", [
    ("france", "france", "catalonia", "palamos", "narbonne", "barcelona"),
    ("portugal", "portugal", "beltranejos", "evora", "evora", "plasencia")])
def test_regb6_a_unit_of_the_host_does_not_open_the_key_to_the_visitors(player, guest, own, frm, host_from, key, host):
    from tests.test_rules_tm_engagement import _board
    from tests.test_rules_tm_ocean_piracy import OFake
    from app.castle.games.tm import winter_home as WH
    gv = _board()
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("kind") != "leader"
                        and not (m.get("kind") == "unit" and m.get("space") in (frm, host_from, key))]
    gv["tm_markers"] += _reg(frm, guest, 9) + (_reg(host_from, own) if host else [])
    st = {s["ref"]: s for s in WH.options(gv, 2, player)["stacks"]}
    assert key in st[f"{frm}|{guest}"]["nearest"] + st[f"{frm}|{guest}"]["home"], st[f"{frm}|{guest}"]
    by_default = sum(r.get(key, 0) for r in st[f"{frm}|{guest}"]["default"].values())
    assert by_default <= 4
    units = {f"{frm}|{guest}": {f"{guest}|inf|R": {key: 9}}}
    if host:
        units[f"{host_from}|{own}"] = {f"{own}|inf|R": {key: 1}}
    with pytest.raises(WH.Refused, match="at most 4"):
        WH.apply(OFake(gv), player, {"units": units})
    WH.apply(OFake(gv), player, {})                                            # its own plan is legal


def test_sim3_the_step_by_hand_refuses_the_excess_of_a_space_where_they_may_stay(table):
    t = table(_reg("perpignan", "france", 7) + [_control("perpignan", "france")], clear=("perpignan", "narbonne", "vic"), **winter())
    roll = lambda: t.call("france", "POST", "/tm/resources/roll", {"key": "home:france"})
    r = roll()
    assert r.status_code == 400 and "first: 3 in Perpignan (" in r.text, r.text


def test_page2_the_owner_chooses_what_attrition_takes(table):
    """The page's plan: units and what is lost, for a stack of two kinds with no open path home."""
    t = table(_reg("beja", "castile", 2) + _reg("beja", "castile", 2, "M"), clear=("beja",), **winter(done={"disband:spain": {"by_hand": True}}))
    it = next(x for x in t.call("spain", "GET", "/tm/resources").json()["items"] if x["key"] == "home:spain")
    s = next(x for x in it["home"]["stacks"] if x["ref"] == "beja|castile")
    dest = next(x for x in s["home"] + s["nearest"] if not s["safe"][x])
    assert s["cheapest"] == ["castile|inf|M", "castile|inf|R"]
    units = {c: {dest: n} for c, n in s["classes"].items()}
    lose = {f"beja|castile>{dest}": {"castile|inf|R": 2}}
    r = t.call("spain", "POST", "/tm/resources/roll", {"key": "home:spain", "opts": {"plan": {"units": {s["ref"]: units}, "lose": lose}}})
    assert r.status_code == 200, r.text
    att = next(a for a in r.json()["home"]["attrition"] if a["from"] == "Beja")
    assert att["units"] == {"Castile regulars": 2} and att["lost"] == 2, att


# ── RULD-A2: a class given twice ─────────────────────────────────────────────

def test_ruld_a2_a_class_given_twice_adds_up(table):
    from app.castle.games.tm import plague as PL
    pk = [{"cls": "portugal|inf|R", "n": 2}, {"cls": "portugal|inf|M", "n": 1}]
    twice = [{"cls": "portugal|inf|M", "n": 1}] * 2
    with pytest.raises(E.Refused):
        PL.check_losses(pk, twice, 2)
    assert not E._within(pk, twice) and E._within(pk, [{"cls": "portugal|inf|R", "n": 1}] * 2)
    pend = {"from": "lisbon", "to": "coimbra", "picks": pk, "hits": 2, "leaders_out": [], "player": "portugal", "turn": 1}
    t = table(_reg("lisbon", "portugal", 2) + _reg("lisbon", "portugal", 1, "M"), clear=("lisbon",), tm_plague=pend)
    r = t.call("portugal", "POST", "/tm/plague", {"losses": twice})
    assert r.status_code == 400 and t.gv["tm_plague"], r.text
    ok = [{"cls": "portugal|inf|R", "n": 1}] * 2
    PL.check_losses(pk, ok, 2)
    left = PL.apply(dict(t.gv), "lisbon", pk, ok, [])[1]
    assert left == [{"cls": "portugal|inf|M", "n": 1}]
    from app.castle.games.tm import piracy as P
    av = [{"space": "alboran", "cls": "spain|ns|S", "n": 1}, {"space": "cadiz", "cls": "spain|ns|S", "n": 1}]
    assert not P.among(av, [dict(av[0])] * 2, 2) and P.among(av, av, 2)


# ── RULD-1, RULD-2, RULD-5: the Plague and the militia of 18.5 ───────────────

PLAGUE = lambda sid: {"kind": "status", "type": "plague", "space": sid}


def _classes(t, sid):
    from app.castle.games.tm.spring import _cls
    out = {}
    for m in t.gv["tm_markers"]:
        if m.get("space") == sid and m.get("kind") == "unit":
            out[_cls(m)] = out.get(_cls(m), 0) + int(m.get("v") or 1)
    return out


def test_ruld1_the_owner_chooses_the_units_lost_and_they_go(table, monkeypatch):
    t = table(_reg("lisbon", "portugal", 2) + _reg("lisbon", "portugal", 2, "M") + [PLAGUE("lisbon")], clear=("lisbon",), **winter())
    dice(monkeypatch, 1, 1, 5, 6)
    key = "plague:portugal"
    r = t.call("portugal", "POST", "/tm/resources/roll", {"key": key})
    assert r.status_code == 200 and t.gv["tm_resources"]["pending"][key]["manual"] == {"lisbon": 2}
    it = next(x for x in t.call("portugal", "GET", "/tm/resources").json()["items"] if x["key"] == key)
    assert it["exposure"]["lisbon"]["classes"] == {"portugal|inf|R": 2, "portugal|inf|M": 2}
    go = lambda **a: t.call("portugal", "POST", "/tm/resources/assign", {"key": key, "assign": a})
    for bad in ({}, {"lisbon": {"portugal|inf|M": 1}}, {"lisbon": {"portugal|inf|M": 3}}, {"lisbon": {"spain|ns|S": 2}}):
        assert go(**bad).status_code == 400
    r = go(lisbon={"portugal|inf|M": 1, "portugal|inf|R": 1})
    assert r.status_code == 200, r.text
    assert _classes(t, "lisbon") == {"portugal|inf|R": 1, "portugal|inf|M": 1}
    assert not any(m.get("type") == "plague" for m in t.gv["tm_markers"])       # RULD-2: the markers go now


def test_ruld1_squadrons_alone_leave_nothing_to_choose_and_the_moderator_may_do_it_on_the_map(table, monkeypatch):
    t = table([SHIP("lisbon", "portugal")] * 3 + _reg("tangier", "castile") + _reg("tangier", "castile", 1, "M")
              + [PLAGUE("lisbon"), PLAGUE("tangier")], clear=("lisbon", "tangier"), **winter())
    dice(monkeypatch, 1, 1, 6)
    assert t.call("portugal", "POST", "/tm/resources/roll", {"key": "plague:portugal"}).status_code == 200
    assert t.ships("lisbon", "portugal") == 1 and "plague:portugal" in t.gv["tm_resources"]["done"]
    dice(monkeypatch, 1, 6)
    t.call("spain", "POST", "/tm/resources/roll", {"key": "plague:spain"})
    assert any(m.get("type") == "plague" for m in t.gv["tm_markers"])            # RULD-2: not before every player's losses
    assert t.call("spain", "POST", "/tm/resources/assign", {"key": "plague:spain", "assign": {}}).status_code == 400
    assert t.call("moderator", "POST", "/tm/resources/assign", {"key": "plague:spain", "assign": {}}).status_code == 200
    assert not any(m.get("type") == "plague" for m in t.gv["tm_markers"])


def test_ruld5_the_owner_chooses_between_two_powers_in_one_space(table, monkeypatch):
    t = table(_reg("villena", "castile", 1, "M") + _reg("villena", "aragon", 1, "M"), clear=("villena",), **winter())
    key = "disband:spain"
    it = next(x for x in t.call("spain", "GET", "/tm/resources").json()["items"] if x["key"] == key)
    assert {c["key"] for c in it["choices"]} >= {"villena|castile", "villena|aragon"}
    n = it["count"]
    dice(monkeypatch, 1, then=6)
    assert t.call("spain", "POST", "/tm/resources/roll", {"key": key}).status_code == 200 and n >= 2
    r = t.call("spain", "POST", "/tm/resources/assign", {"key": key, "assign": {"villena|castile": 1}})
    assert r.status_code == 200, r.text
    assert _classes(t, "villena") == {"aragon|inf|M": 1}


def test_ruld5_the_militia_a_leader_keeps_are_not_a_choice():
    from types import SimpleNamespace as NS
    b = de._TmBoard(NS(game_variables={"tm_board": True, "tm_markers": _reg("talavera", "castile", 2, "M") + _reg("talavera", "aragon", 3, "M")
                                       + [LEAD("duke_alba", "talavera")]}), 1)
    row, led = de._tm_militia_there(b, "spain")["talavera"]
    top = de._tm_militia_shield(b.gv, led, row)                             # he commands only Castilians
    assert top == 2 and de._tm_militia_choices(b, "spain") == [
        {"key": "talavera", "space": "talavera", "power": "aragon", "power_name": "Aragon", "n": 3}]


# ── REGB-2, REGB-3: no other action while a sequence is open (11.1) ──────────

def impulse(t, player, cp=5, turn=None):
    """An impulse of the player's, open, with that many CP."""
    tm_headlines_over(t.db, t.gid)
    n = turn or t.game.current_turn or 1
    t.put({"tm_impulse": IMP.note(t.gv.get("tm_impulse"), n, player, "ops", set(), card="A card", cp=cp)[0]})


NO_SHIPS = tuple({m["space"] for m in D["initial"] if ".ns" in str(m.get("ctype"))})


def test_regb2_and_3_no_escort_leaves_a_naval_move_declared_or_a_battle(table):
    t = table([SHIP("cadiz")] * 2 + [SHIP("cantabrian")] * 2 + [SHIP("portuguese", "portugal")] * 3
              + [{"kind": "control", "space": "ocean_1", "power": "spain", "shape": "hex"}], clear=NO_SHIPS)
    impulse(t, "spain")
    assert t.move("spain", "cadiz", "portuguese", SQ("spain", 2)).json()["engagement"]["step"] == "n_gather"
    act = lambda: t.call("spain", "POST", "/tm/actions", {"action": "send_escort", "choice": "cadiz|spain|ocean_1"})
    r = act()
    assert r.status_code == 409 and t.ships("cadiz", "spain") == 2, r.text
    st = dict(t.gv["tm_engagement"], step="n_retreat")
    t.put({"tm_engagement": st})
    assert act().status_code == 409
    t.put({"tm_engagement": None, "tm_plague": {"player": "spain", "turn": 1}})
    assert act().status_code == 409


# ── RULD-3: the Death Table closes the Marriage phase ────────────────────────

def test_ruld3_a_player_does_not_roll_the_death_table_early(table):
    t = table(turn=4)
    r = t.call("spain", "POST", "/tm/weddings", {"action": "death"})
    assert r.status_code == 409 and "19.3" in r.text and not (t.gv.get("tm_weddings") or {}).get("deathTurns")
    assert t.call("moderator", "POST", "/tm/weddings", {"action": "death"}).status_code == 200


# ── EV1-1, EV2-6, EV1-9: the new king's leader enters all the same ───────────

@pytest.mark.parametrize("old,where,power,ruler,new", [
    ("louis_xi", "dungeon.spain", "france", "charles_viii", "charles_viii"),
    ("charles_viii", None, "france", "louis_xii", "louis_xii"),
    ("joao_ii", "turn_track", "portugal", "manuel_i", "manuel_i"),
    ("alfonso_v", "dungeon.spain", "portugal", "joao_ii", "braganza")])
def test_ev1_1_the_successor_of_a_king_off_the_map_is_a_new_arrival(table, old, where, power, ruler, new):
    t = table([LEAD(old, where)] if where else [])
    if not where:
        t.put({"tm_quarantine": [{"id": old, "back": 3, "power": power}],
               "tm_markers": [m for m in t.gv["tm_markers"] if m.get("id") != old]})
    assert t.at(new) is None
    de._apply_ruler_succession(t.db, t.game, 1, None, "x", faction=power, new_ruler=ruler, reason="test")
    t.db.commit()
    home = D["spaces"][t.at(new)]
    assert t.at(old) is None and not t.gv.get("tm_quarantine") and home["type"] == "key"


def test_ev1_1_a_king_on_the_map_is_replaced_where_he_stands_and_with_no_home_the_new_one_waits(table, monkeypatch):
    t = table([LEAD("louis_xi", "narbonne")])
    de._apply_ruler_succession(t.db, t.game, 1, None, "x", faction="france", new_ruler="charles_viii", reason="test")
    assert t.at("charles_viii") == "narbonne"
    t.put({"tm_markers": [dict(m, space="dungeon.spain") if m.get("id") == "charles_viii" else m for m in t.gv["tm_markers"]]})
    monkeypatch.setattr(de, "_tm_leader_home", lambda b, p: None)
    de._apply_ruler_succession(t.db, t.game, 1, None, "x", faction="france", new_ruler="louis_xii", reason="test")
    assert t.at("louis_xii") == "turn_track"


def test_ev1_9_a_dead_king_already_in_quarantine_does_not_come_back_his_successor_enters(table):
    from app.castle.games.tm import winter as W
    t = table(rulers={"france": "louis_xii", "portugal": "ferdinand_ii"})
    ms = [m for m in t.gv["tm_markers"] if m.get("id") not in ("charles_viii", "louis_xi", "louis_xii")]
    q = [{"id": "charles_viii", "back": 3, "power": "france"}]
    left, ch = W.quarantine_returns(ms, q, 3, de._TmBoard(t.game, 3))
    assert left == [] and [m["id"] for m in ms if m.get("id") in ("charles_viii", "louis_xii")] == ["louis_xii"]
    assert ch[0]["change"] == "enters"
