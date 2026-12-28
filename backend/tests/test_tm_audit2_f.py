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
    assert r.status_code == 403 and "Only the moderator" in r.text, r.text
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
    dice(monkeypatch, 1, 1, 6, 6, 6, 1, 6)                                             # nobody asks for them: CASTLE rolls (26 Dec 2026)
    t.call("spain", "GET", "/tm/resources")
    assert t.ships("lisbon", "portugal") == 1 and "plague:portugal" in t.gv["tm_resources"]["done"]
    assert any(m.get("type") == "plague" for m in t.gv["tm_markers"])            # RULD-2: not before every player's losses
    assert t.call("spain", "POST", "/tm/resources/assign", {"key": "plague:spain", "assign": {}}).status_code == 400
    assert t.call("moderator", "POST", "/tm/resources/by-hand", {"key": "plague:spain"}).status_code == 200
    assert not any(m.get("type") == "plague" for m in t.gv["tm_markers"])


def test_ruld5_the_owner_chooses_between_two_powers_in_one_space(table, monkeypatch):
    t = table(_reg("villena", "castile", 1, "M") + _reg("villena", "aragon", 1, "M"), clear=("villena",), **winter())
    key = "disband:spain"
    from app.castle.rng import GameRng                                              # one die of Spain's is a 1, none of the others'
    monkeypatch.setattr(GameRng, "dice", lambda self, n, sides=6, *, why="": ([1] if key in why else [6]) + [6] * (n - 1))
    it = next(x for x in t.call("spain", "GET", "/tm/resources").json()["items"] if x["key"] == key)
    assert {c["key"] for c in it["choices"]} >= {"villena|castile", "villena|aragon"} and it["pending"]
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
    t.put({"tm_engagement": None, "tm_plague": {"from": "cadiz", "to": "alboran", "picks": SQ("spain", 1), "hits": 1,
                                                 "player": "spain", "turn": 1}})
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
    assert t.at(old) is None and not t.gv.get("tm_quarantine") and de._tm_is_key(t.at(new))      # Paris too (20.7)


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


# ── EV4-4, TAB-2, RULD-6, REGB-8, RULA-10: 18.7 ──────────────────────────────

from app.castle.games.tm import winter_fleet as WF


class FPort:
    """The port of winter_fleet, over a plain gv, with its dice given."""
    def __init__(self, gv, *faces, turn=3):
        self._gv, self.faces, self._turn, self.home = gv, list(faces), turn, []

    def gv(self):
        return self._gv

    def save_gv(self, gv):
        self._gv = gv

    def turn(self):
        return self._turn

    def roll(self, n, why=""):
        return [self.faces.pop(0) for _ in range(n)]

    def loot_home(self, player, cont, now=True):
        self.home.append(cont)
        return 1

    def loot_ids(self, player, cont):
        return [cont]

    def discard_loot(self, ids):
        pass


def _sea_gv(*markers, clear=(), **gv):
    ms = [m for m in copy.deepcopy(D["initial"]) if ".ns" not in str(m.get("ctype")) and m.get("space") not in clear
          and not (m.get("kind") == "leader" and (D["leaders"].get(m["id"]) or {}).get("naval"))]
    return dict({"tm_board": True, "tm_markers": ms + list(markers)}, **gv)


NAO = lambda nid, space, **kw: dict({"kind": "nao", "id": nid, "space": space}, **kw)


def _nao_of(power, n=0):
    from app.castle.games.tm import moves as mv
    return [x["id"] for x in mv.raw()["naos"] if x["power"] == power and x["id"] not in WF.EXPLORERS][n]


def test_ev4_4_the_experienced_pilot_makes_no_navigation_check_in_the_winter(table):
    a, b = _nao_of("portugal"), _nao_of("portugal", 1)
    gv = _sea_gv(NAO(a, "ocean_1"), NAO(b, "ocean_2", damaged=True), SHIP("ocean_1", "portugal"))
    plan = {"naos": {a: "stay", b: "built"}, "escorts": {"ocean_1|portugal.ns|1": "home:lisbon"}}
    p = FPort(copy.deepcopy(gv))                                         # no die to roll
    rep = WF.apply(p, "portugal", copy.deepcopy(plan), {"pilot": True})
    at = {m["id"]: m["space"] for m in p._gv["tm_markers"] if m.get("kind") == "nao"}
    assert at == {a: "ocean_1", b: "built_naos"} and rep["escorts"][0]["to"] == "Lisbon"
    assert not any("dice" in r for r in rep["naos"] + rep["escorts"])
    with pytest.raises(IndexError):
        WF.apply(FPort(gv), "portugal", plan, {})                        # anybody else rolls
    t = table(turn=3, tm_pilot={"turn": 3, "by": "spain", "for": "portugal"})
    assert de.tm_fleet_flags(t.db, t.game, "portugal")["pilot"] and not de.tm_fleet_flags(t.db, t.game, "spain")["pilot"]


def test_ruld6_a_nao_in_a_settlement_may_return_to_the_built_naos_box():
    from app.castle.games.tm import ocean_piracy as OP
    a = _nao_of("portugal")
    gv = _sea_gv(NAO(a, "cape_verde"), colonies={"cape_verde": {"owner": "portugal"}}, **{OP.LOOT_KEY: {a: 7}})
    assert WF.options(gv, 3, "portugal")["naos"][0]["ashore"] is True
    p = FPort(copy.deepcopy(gv))
    WF.apply(p, "portugal", {})                                          # it keeps there unless told otherwise
    assert any(m.get("id") == a and m["space"] == "cape_verde" for m in p._gv["tm_markers"])
    p = FPort(copy.deepcopy(gv), 4, 4)
    rep = WF.apply(p, "portugal", {"naos": {a: "built"}})
    assert rep["naos"][0]["mods"] == 2 and p.home == [7] and not p._gv[OP.LOOT_KEY]
    assert any(m.get("id") == a and m["space"] == "turn_track" for m in p._gv["tm_markers"])
    with pytest.raises(WF.Refused):
        WF.apply(FPort(copy.deepcopy(gv)), "portugal", {"naos": {a: "stay"}})


def test_regb8_the_naval_leader_goes_with_the_ships_that_empty_his_port():
    gv = _sea_gv(SHIP("barcelona", "france"), SHIP("barcelona", "france"), LEAD("casanove", "barcelona"), _control("barcelona", "catalonia"),
                 clear=("barcelona",))
    opt = WF.options(gv, 2, "france")
    assert [x["id"] for x in opt["leaders"]] == ["casanove"] and set(opt["leaders"][0]["options"]) == set(opt["fleets"][0]["options"])
    to = opt["fleets"][0]["options"][-1]
    p = FPort(gv, turn=2)
    WF.apply(p, "france", {"fleets": {opt["fleets"][0]["ref"]: {to: 2}}})
    assert next(m["space"] for m in p._gv["tm_markers"] if m.get("id") == "casanove") == to
    # some of his player's ships stay: so does he
    stays = _sea_gv(SHIP("marseille", "france"), LEAD("casanove", "marseille"))
    assert WF.options(stays, 2, "france")["leaders"] == []


def test_rula10_no_escort_leaves_or_reaches_seville_without_jerez(table):
    from app.castle.games.tm import actions as A, spring as SP
    sea = [SHIP("seville"), {"kind": "control", "space": "ocean_1", "power": "spain", "shape": "hex"}]
    cut = [_control("jerez", "beltranejos")]
    for extra, ok in (([_control("jerez", "castile")], True), (cut, False)):
        t = table(sea + extra, turn=3, clear=NO_SHIPS + ("jerez",))
        o = SP.naval_options(t.game, "spain")
        assert ("seville" in o["out"], "seville" in o["ports"]) == (ok, ok)
        assert any(c["value"].startswith("seville|") for c in A.send_escort_choices(t.gv, 3, "spain")) is ok
        assert ("seville" in WF._home_ports(t.gv, 3, "spain")) is ok


# ── RULA-8, RULC-6, REGB-A2: naval leaders alone; leaders in the Winter ──────

def test_rula8_the_spring_escort_does_not_leave_the_naval_leader_alone(table):
    from app.castle.games.tm import spring as SP
    hexa = {"kind": "control", "space": "ocean_1", "power": "spain", "shape": "hex"}
    t = table([SHIP("denia"), LEAD("bernat", "denia"), hexa], turn=3, clear=NO_SHIPS)
    assert "denia" not in SP.naval_options(t.game, "spain")["out"]
    t = table([SHIP("denia"), SHIP("denia"), LEAD("bernat", "denia"), hexa], turn=3, clear=NO_SHIPS)
    assert "denia" in SP.naval_options(t.game, "spain")["out"]


def test_rulc6_the_last_ships_do_not_intercept_without_their_naval_leader():
    gv = _sea_gv(SHIP("lisbon", "portugal"), SHIP("lisbon", "portugal"), LEAD("a_leon", "lisbon"))
    assert N.left_alone(gv, 1, "lisbon", {"portugal": 2}) and not N.left_alone(gv, 1, "lisbon", {"portugal": 1})
    assert not N.left_alone(gv, 1, "lisbon", {"portugal": 2}, ["a_leon"])
    st = {"id": 1, "turn": 1, "kind": "naval", "step": "n_intercept", "to": "portuguese", "from": "cadiz", "mover": "spain",
          "waiting": ["portugal"], "cands": [{"player": "portugal", "space": "lisbon"}], "ci": 0,
          "pending": {"space": "lisbon", "avail": SQ("portugal", 2) + [{"item": {"kind": "leader", "id": "a_leon"}}]}}
    with pytest.raises(E.Refused, match="stay alone"):
        N.answer(FPort(dict(gv, tm_engagement=st), 6, 6, turn=1), st, "portugal", "intercept", {"picks": SQ("portugal", 2)})


def test_regb_a2_in_the_winter_a_leader_goes_home_or_with_his_units(table):
    t = table([LEAD("mendoza", "baza"), LEAD("bernat", "denia")] + [SHIP("denia")] * 2, turn=2, clear=NO_SHIPS + ("baza",),
              **dict(winter(), tm_winter_started_turn=2, forced_events_applied_turn=2, tm_resources={"turn": 2, "done": {
                  "plague:spain": {"by_hand": True}, "disband:spain": {"by_hand": True}}, "pending": {}, "started": True}))
    one = lambda lid: [{"item": {"kind": "leader", "id": lid}}]
    assert t.move("spain", "baza", "marrakech", one("mendoza")).status_code == 400
    assert t.move("spain", "denia", "palermo", one("bernat")).status_code == 400
    r = t.move("spain", "baza", "valladolid", one("mendoza"))
    assert r.status_code == 200, r.text
    gv = t.gv
    t.put({"tm_resources": dict(gv["tm_resources"], done=dict(gv["tm_resources"]["done"], **{"home:spain": {"by_hand": True}}))})
    assert t.move("spain", "valladolid", "segovia", one("mendoza")).status_code == 400
    assert t.move("moderator", "valladolid", "segovia", one("mendoza")).status_code == 200


# ── REGB-4, REGB-5: the Plague dice of every ship that leaves (13.1) ─────────

HEX = lambda zone, power: {"kind": "control", "space": zone, "power": power, "shape": "hex"}


def _logs(t, kind):
    t.db.expire_all()
    return [e.action_data for e in t.db.query(cm.CastleActionLog).filter_by(game_id=t.gid, action_type=kind).order_by(cm.CastleActionLog.id)]


def _two_stacks(table):
    t = table([SHIP("cadiz")] * 2 + [SHIP("barcelona")] * 4 + [SHIP("cantabrian")] + [SHIP("portuguese", "portugal")] * 3
              + [PLAGUE("barcelona"), _control("barcelona", "aragon")], clear=NO_SHIPS + ("barcelona",))
    impulse(t, "spain")
    assert t.move("spain", "cadiz", "portuguese", SQ("spain", 2)).json()["engagement"]["step"] == "n_gather"
    return t


def test_regb4_a_stack_added_to_a_naval_move_rolls_for_the_plague(table, monkeypatch):
    t = _two_stacks(table)
    dice(monkeypatch, 5, 1, 1, 3)
    r = t.move("spain", "barcelona", "lion", SQ("spain", 4))
    assert r.status_code == 200, r.text
    assert _logs(t, "tm_plague_leave")[0]["hits"] == 3 and t.ships("barcelona", "spain") == 1
    assert [x["picks"][0]["n"] for x in t.gv["tm_engagement"]["stacks"]] == [2, 1]


def test_regb4_a_mixed_stack_waits_for_its_losses_and_then_joins(table, monkeypatch):
    t = table([SHIP("algiers", "north_africa"), SHIP("algiers", "north_africa", "C"), SHIP("algiers", "north_africa", "C"), PLAGUE("algiers"),
               SHIP("melilla", "north_africa"), SHIP("melilla", "north_africa")] + [SHIP("alboran", "spain"), SHIP("bejaia", "north_africa"), _control("algiers", "north_africa"),
               _control("melilla", "north_africa")], clear=NO_SHIPS + ("algiers", "melilla"))
    from app.castle.games.tm import diplomacy as DIP
    gv = copy.deepcopy(t.gv)
    DIP._set_relation(gv, "north_africa", "spain", "war")
    t.put(dict(gv, tm_sea_wars=None))
    impulse(t, "muslim")
    r = t.move("muslim", "melilla", "alboran", SQ("north_africa"))
    assert r.status_code == 200 and (E.state(t.gv) or {}).get("step") == "n_gather", r.text
    dice(monkeypatch, 1, 6, 6)
    pk = SQ("north_africa") + SQ("north_africa", 2, "C")
    r = t.move("muslim", "algiers", "barbary", pk)
    assert r.status_code == 200 and r.json()["plague"]["hits"] == 1, r.text
    assert t.call("muslim", "POST", "/tm/engagement", {"action": "resolve", "data": {}}).status_code == 409
    r = t.call("muslim", "POST", "/tm/plague", {"losses": SQ("north_africa", 1, "C")})
    assert r.status_code == 200, r.text
    st = t.gv["tm_engagement"]
    assert not t.gv.get("tm_plague") and E.by_class(st["stacks"][1]["picks"]) == {"north_africa|ns|S": 1, "north_africa|ns|C": 1}
    assert IMP.budget(t.gv["tm_impulse"], 1, "muslim")["used"] == 1


@pytest.mark.parametrize("die,left", [(3, 0), (4, 1)])
def test_regb5_a_paid_escort_rolls_when_it_leaves_a_plague_port(table, monkeypatch, die, left):
    t = table([SHIP("barcelona"), PLAGUE("barcelona"), HEX("ocean_1", "spain"), _control("barcelona", "aragon")], clear=NO_SHIPS + ("barcelona",))
    impulse(t, "spain")
    dice(monkeypatch, die)
    r = t.call("spain", "POST", "/tm/actions", {"action": "send_escort", "choice": "barcelona|spain|ocean_1"})
    assert r.status_code == 200, r.text
    assert t.ships("ocean_1", "spain") == left and t.ships("barcelona", "spain") == 0
    assert _logs(t, "tm_plague_leave")[0]["hits"] == 1 - left
    assert t.call("spain", "POST", "/tm/actions/undo").status_code == 400        # a die was seen


# ── REGB-7, REGB-9 ───────────────────────────────────────────────────────────

def test_regb7_the_moderator_closes_a_battle_at_the_outbreak_of_war_for_good(table):
    t = table([SHIP("lion", "france"), SHIP("lion", "portugal")], clear=NO_SHIPS)
    from app.castle.games.tm import diplomacy as DIP
    gv = copy.deepcopy(t.gv)
    DIP._set_relation(gv, "portugal", "france", "war")
    t.put(gv)
    from app.castle.derived import refresh
    refresh(t.db, t.game)
    t.db.commit()
    assert E.state(t.gv)["outbreak"]
    r = t.call("moderator", "POST", "/tm/engagement", {"action": "close"})
    assert r.status_code == 200, r.text
    assert E.state(t.gv) is None and not t.gv.get(N.SEA_WARS)


def test_regb9_the_ships_of_the_movers_other_power_already_there_prevent_the_interception():
    from app.castle.games.tm import diplomacy as DIP
    gv = _sea_gv(SHIP("ceuta", "portugal"), SHIP("alboran", "nasrid"), SHIP("alboran", "north_africa"), _control("ceuta", "portugal"), clear=("ceuta",))
    DIP._set_relation(gv, "portugal", "north_africa", "war")
    who = lambda g: {c["player"] for c in N.intercept_candidates(g, 2, "alboran", ["north_africa"], "muslim")}
    assert "portugal" in who(gv)                                         # the Nasrids are at peace with them
    DIP._set_relation(gv, "portugal", "nasrid", "war")
    assert "portugal" not in who(gv)


# ── RULC-3: a naval leader alone when the enemy enters (13.1) ────────────────

def test_rulc3_a_naval_leader_alone_goes_to_the_turn_track_when_the_enemy_enters(table):
    from app.castle.games.tm import diplomacy as DIP
    t = table([LEAD("bernat", "palos")] + _reg("faro", "portugal", 3) + [_control("faro", "portugal")], clear=NO_SHIPS + ("palos", "faro"))
    gv = copy.deepcopy(t.gv)
    DIP._set_relation(gv, "portugal", "spain", "war")
    t.put(dict(gv, tm_sea_wars=None))
    impulse(t, "portugal")
    r = t.move("portugal", "faro", "palos", [{"cls": "portugal|inf|R", "n": 3}])
    assert r.status_code == 200 and t.at("bernat") == "turn_track", r.text
    assert _logs(t, "tm_naval_leader_alone")[0]["place"] == "Palos"
    # with a ship of his, or at peace, he stays
    ms = _reg("palos", "portugal", 3) + [LEAD("bernat", "palos")]

    def war(ms):
        g = {"tm_board": True, "tm_markers": list(ms)}
        DIP._set_relation(g, "portugal", "spain", "war")
        return g
    assert len(N.caught_alone(war(ms))) == 1 and not N.caught_alone(war(ms + [SHIP("palos")]))
    assert not N.caught_alone({"tm_board": True, "tm_markers": ms})


# ── RULA-6: the owner chooses where his leaders enter (8.1) ──────────────────

def test_rula6_the_owner_chooses_among_the_best_home_spaces(table):
    from app.castle.derived import refresh
    keys = ("seville", "valladolid", "segovia")
    t = table([_control(k, "castile") for k in keys] + _reg("seville", "castile", 3), turn=3, clear=keys)
    t.put({"tm_markers": [m for m in t.gv["tm_markers"] if m.get("id") != "gran_capitan"]})
    de._tm_card_draw_upkeep(t.db, t.game, 3, None, "x")
    refresh(t.db, t.game)
    t.db.commit()
    now = t.at("gran_capitan")
    assert D["spaces"][now]["type"] == "key"
    p = t.gv["tm_event"]
    f = p["form"]["fields"][next(i for i, x in enumerate(p["data"]["place"]) if x["leaders"] == ["gran_capitan"])]
    assert p["player"] == "spain" and f["options"][0]["value"] == now and "valladolid" in {o["value"] for o in f["options"]} - {now}
    ans = {x["key"]: ["valladolid"] if x is f else [x["options"][0]["value"]] for x in p["form"]["fields"]}
    r = t.call("spain", "POST", "/tm/event", {"action": "answer", "answers": ans})
    assert r.status_code == 200, r.text
    assert t.at("gran_capitan") == "valladolid"


# ── RULD-4: the card taken by piracy waits for a future impulse (16.4) ───────

def test_ruld4_the_card_taken_by_piracy_is_not_played_in_the_same_impulse(table):
    from app.castle.games.tm import piracy as P
    from app.castle.games.tm.engagement_db import DbPort
    from app.castle.schemas import _scrub_game_variables
    t = table([SHIP("alboran", "north_africa", "C")], clear=NO_SHIPS)
    impulse(t, "muslim")
    t.db.query(cm.CastleGameCardInstance).filter_by(game_id=t.gid).delete()                    # only this card in the hands
    cid = card(t, "TM-045", "Arquebusiers", holder="spain", card_type="combat")
    port = DbPort(t.db, t.game, None, "x")
    st = {"id": 1, "kind": "piracy", "step": "p_awards", "to": "alboran", "mover": "muslim", "target": "spain", "turn": 1, "waiting": [], "pending": None}
    port.save_gv(dict(port.gv(), tm_engagement=st))
    P._award(port, st, {"card": 1}, None)
    t.db.commit()
    assert E.stolen(t.gv, 1) == [cid] and "tm_stolen_cards" not in _scrub_game_variables(t.gv)
    assert not DbPort(t.db, t.game, None, "x").holds("muslim", "TM-045")
    r = t.call("muslim", "POST", f"/cards/{cid}/play", {"play_type": "ops"})
    assert r.status_code == 400 and "16.4" in r.text, r.text
    me = next(p for p in t.game.players if p.faction == "muslim")
    assert "16.4" in de.tm_hand_options(t.db, t.game, me, [t.db.get(cm.CastleGameCardInstance, cid)])[cid]["event"]
    impulse(t, "spain")                                                  # a future impulse
    assert DbPort(t.db, t.game, None, "x").holds("muslim", "TM-045")


# ── EV6-12, PAGE-7 ───────────────────────────────────────────────────────────

def test_ev6_12_a_voyage_founds_nothing_without_a_settlement_counter(table):
    from app.castle.games.tm import events as EV, founding as FD
    from app.castle.games.tm import moves as mv
    from app.castle.games.tm.events_db import EventPort
    full = [x["id"] for x in mv.raw()["settlements"] if str(x.get("ocean")) != "5" and (de.TM_COLONIES.get(x["id"]) or {}).get("type") != "caravan"]
    cols = {n: {"owner": "portugal", "ocean": "1"} for n in full[:FD.COUNTERS["portugal"]]}
    free = {"goa": {"owner": None, "ocean": "ocean_5"}}
    begin, finish = EV._voyage_begin("TM-126")
    nao = NAO(_nao_of("portugal"), "built_naos")
    t = table([nao], turn=4, colonies=dict(cols, **free))
    assert FD.counters_left(t.gv, 4, "portugal") == 0
    assert begin(EventPort(t.db, t.game, None, "x"), "portugal") is None
    assert "no settlement counter left" in _logs(t, "tm_event")[-1]["note"]
    p = {"form": {"fields": [EV._pick("nao", "", [nao["id"]]), EV._pick("spot", "", ["goa"])]}}
    assert finish(EventPort(t.db, t.game, None, "x"), "portugal", p, {"nao": nao["id"], "spot": "goa"}) is None
    assert t.gv["colonies"]["goa"]["owner"] is None
    cols.popitem()
    t.put({"colonies": dict(cols, **free)})
    assert begin(EventPort(t.db, t.game, None, "x"), "portugal")["fields"]


def test_page7_the_resources_step_waits_for_the_ships_step_by_its_own_number():
    from pathlib import Path
    js = (Path(__file__).resolve().parents[2] / "frontend/castle/static/js/castle-app.js").read_text(encoding="utf-8")
    fleet, res = js.index("you({ id: 'fleet'"), js.index("mixed({ id: 'res'")
    assert "S.push" not in js[fleet:res] and js[fleet:res].count("({ id:") == 1        # the step just before: S.length is its number
    assert "every player has finished step ${S.length}" in js[res:res + 300]
