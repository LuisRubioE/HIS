"""TM 9.1 Negotiation and 9.2 Alliances: the binding terms of a deal (games/tm/deals.py)."""
import copy

import pytest

from app.castle import models as cm
from app.castle.deck_engine import _tm_board_def
from app.castle.games.tm import deals as TD
from app.castle.games.tm import diplomacy as DIP

D = _tm_board_def()


def _gv(**rel):
    """The board at the start (Portugal and France allied, Spain and France at war), and other relations."""
    gv = {"tm_board": True, "tm_markers": copy.deepcopy(D["initial"])}
    for k, r in rel.items():
        a, b = k.split("__")
        DIP._set_relation(gv, a, b, r)
    return gv


def _captive(gv, lid, captor):
    for m in gv["tm_markers"]:
        if m.get("kind") == "leader" and m.get("id") == lid:
            m["space"] = f"dungeon.{captor}"
    return gv


class Port:
    def __init__(self, gv, turn=2):
        self._gv, self._t, self.given = gv, turn, []

    def gv(self):
        return copy.deepcopy(self._gv)

    def save_gv(self, gv):
        self._gv = gv

    def turn(self):
        return self._t

    def random_give(self, frm, to, resources, n):
        self.given.append((frm, to, resources, n))
        return n

    def log(self, kind, data):
        pass


def test_peace_then_alliance_in_one_deal():
    gv = _gv(portugal__france=None)
    with pytest.raises(TD.Refused):                       # at war: the peace first (9.2)
        TD.check(gv, 2, "spain", "france", [{"kind": "alliance", "a": "spain", "b": "france"}])
    port = Port(gv)
    rep = TD.apply(port, "spain", "france", [{"kind": "peace", "a": "spain", "b": "france"},
                                             {"kind": "alliance", "a": "france", "b": "spain"}])
    assert DIP.relation(port._gv, "spain", "france") == "allied" and len(rep["terms"]) == 2


def test_a_term_binds_the_two_players_of_the_deal():
    gv = _gv()
    with pytest.raises(TD.Refused):
        TD.check(gv, 2, "portugal", "france", [{"kind": "peace", "a": "spain", "b": "france"}])
    with pytest.raises(TD.Refused):                       # a deal with oneself binds nobody
        TD.check(gv, 2, "france", "france", [{"kind": "cards", "from": "france", "to": "france", "n": 1}])


def test_france_never_allied_with_portugal_and_spain_in_one_turn():
    gv = _gv(portugal__france=None)
    port = Port(gv)
    TD.apply(port, "portugal", "france", [{"kind": "alliance", "a": "portugal", "b": "france"}])
    with pytest.raises(TD.Refused):
        TD.check(port._gv, 2, "spain", "france", [{"kind": "peace", "a": "spain", "b": "france"},
                                                  {"kind": "alliance", "a": "spain", "b": "france"}])
    TD.check(port._gv, 2, "spain", "france", [{"kind": "peace", "a": "spain", "b": "france"}])


def test_an_alliance_with_the_muslim_deactivates_the_papacy():
    gv = _gv()
    gv["papacy_ally"] = "france"
    port = Port(gv)
    rep = TD.apply(port, "muslim", "france", [{"kind": "alliance", "a": "north_africa", "b": "france"}])
    assert port._gv["papacy_ally"] == "none" and "Papacy" in rep["notes"][0]


def test_cards_go_one_way_two_at_most():
    port = Port(_gv())
    TD.apply(port, "spain", "france", [{"kind": "cards", "from": "spain", "to": "france", "n": 1},
                                       {"kind": "resources", "from": "france", "to": "spain", "n": 2}])
    assert port.given == [("spain", "france", False, 1), ("france", "spain", True, 2)]
    for bad in ({"kind": "cards", "from": "spain", "to": "france", "n": 2},        # three in all
                {"kind": "cards", "from": "france", "to": "spain", "n": 1},        # the other way
                {"kind": "resources", "from": "france", "to": "spain", "n": 1}):
        with pytest.raises(TD.Refused):
            TD.check(port._gv, 2, "spain", "france", [bad])
    TD.check(port._gv, 2, "spain", "france", [{"kind": "cards", "from": "spain", "to": "france", "n": 1}])


def test_a_captured_leader_returned_and_no_roll_for_another():
    gv = _captive(_captive(_gv(), "joao_ii", "spain"), "ferdinand", "portugal")
    port = Port(gv)
    TD.apply(port, "portugal", "spain", [{"kind": "leader", "id": "joao_ii"}, {"kind": "no_roll", "id": "ferdinand"}])
    where = next(m for m in port._gv["tm_markers"] if m.get("id") == "joao_ii")["space"]
    assert D["spaces"][where]["type"] == "key" and D["spaces"][where].get("home") == "portugal"
    assert TD.no_roll(port._gv, 2) == ["ferdinand"]
    with pytest.raises(TD.Refused):                       # France holds no one of these two
        TD.check(port._gv, 2, "portugal", "france", [{"kind": "no_roll", "id": "ferdinand"}])


def test_influence_ceded_up_to_two_levels_not_on_an_ally():
    port = Port(_gv())
    TD.apply(port, "spain", "france", [{"kind": "influence", "from": "spain", "to": "france", "minor": "naples", "n": 2}])
    assert port._gv["tm_minors"]["naples"]["infl"]["spain"] == 1 and port._gv["tm_minors"]["naples"]["infl"]["france"] == 2
    with pytest.raises(TD.Refused):                       # two levels a turn
        TD.check(port._gv, 2, "spain", "france", [{"kind": "influence", "from": "spain", "to": "france", "minor": "naples", "n": 1}])
    gv = _gv()
    gv["tm_minors"] = {"genoa": {"control": "portugal"}}
    with pytest.raises(TD.Refused):
        TD.check(gv, 2, "portugal", "france", [{"kind": "influence", "from": "portugal", "to": "france", "minor": "genoa", "n": 1}])


def test_the_book_is_turned_over_each_turn():
    port = Port(_gv())
    TD.apply(port, "spain", "france", [{"kind": "cards", "from": "spain", "to": "france", "n": 2}])
    TD.check(port._gv, 3, "spain", "france", [{"kind": "cards", "from": "spain", "to": "france", "n": 2}])


# ── through the API ─────────────────────────────────────────────────────────

def _negotiated(player_api, gid, who=("p2", "p3", "p4")):
    """Every player but one says Ready: the announcements may begin (games/tm/negotiation.py)."""
    for u, f in zip(("p1", "p2", "p3", "p4"), ("muslim", "portugal", "spain", "france")):
        if u in who:
            player_api(u)("POST", f"/games/{gid}/diplomacy/ready", json={"faction": f})


def test_a_deal_proposed_and_confirmed_through_the_api(new_game, player_api, db):
    g = new_game("tm")
    gid = g["id"]
    game = db.get(cm.CastleGame, gid)
    gv = _gv(portugal__france=None)
    game.game_variables = dict(game.game_variables or {}, **gv)
    game.current_turn = 2
    db.commit()
    p3, p4 = player_api("p3"), player_api("p4")            # Spain, France
    base = f"/games/{gid}/diplomacy"
    _negotiated(player_api, gid)
    player_api("p1")("POST", f"{base}/end-round")           # the Muslim and Portugal have nothing to say
    player_api("p2")("POST", f"{base}/end-round")
    o = p3("GET", f"{base}/tm-deal-options", params={"to": "france"}).json()
    assert ["spain", "france"] in o["peace"]
    bad = p3("POST", f"{base}/propose", ok=False, json={"from_faction": "spain", "to_faction": "france",
                                                         "terms": [{"kind": "alliance", "a": "spain", "b": "france"}]})
    assert bad.status_code == 400 and "peace first" in bad.text
    ph = p3("POST", f"{base}/propose", json={"from_faction": "spain", "to_faction": "france", "text": "friends",
                                            "terms": [{"kind": "peace", "a": "spain", "b": "france"},
                                                      {"kind": "alliance", "a": "spain", "b": "france"}]}).json()
    pid = ph["proposals"][-1]["id"]
    assert "Binding: peace between Spain and France" in ph["proposals"][-1]["text"]
    p3("POST", f"{base}/end-round")
    p4("POST", f"{base}/proposals/{pid}/respond", json={"accept": True})
    db.expire_all()
    gv2 = db.get(cm.CastleGame, gid).game_variables
    assert DIP.relation(gv2, "spain", "france") == "allied"
    line = db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="tm_deal_carried_out").one()
    assert line.action_data["proposal_id"] == pid and len(line.action_data["terms"]) == 2


def test_cards_drawn_at_random_never_a_home_card_nor_the_papal_bull(new_game, db):
    from app.castle.games.tm.deals_db import DealPort
    g = new_game("tm")
    game = db.get(cm.CastleGame, g["id"])
    seats = {p.faction: p for p in game.players}
    ids = {}
    for nid, home, deck in ((f"TM-H{game.id}", True, "main"), ("TM-130", False, "main"),
                            (f"TM-P{game.id}", False, "main"), (f"TM-N{game.id}", False, "naval")):
        card = db.query(cm.CastleCard).filter_by(game_type_code="tm", card_natural_id=nid).first()
        if card is None:
            card = cm.CastleCard(game_type_code="tm", card_natural_id=nid, name=nid, deck_type=deck, is_home_card=home)
            db.add(card)
            db.flush()
        inst = cm.CastleGameCardInstance(game_id=game.id, card_id=card.id, deck_type=deck, state="in_hand",
                                         held_by_player_id=seats["spain"].id)
        db.add(inst)
        db.flush()
        ids[nid] = inst.id
    db.query(cm.CastleGameCardInstance).filter(cm.CastleGameCardInstance.game_id == game.id,
                                               cm.CastleGameCardInstance.held_by_player_id == seats["spain"].id,
                                               ~cm.CastleGameCardInstance.id.in_(list(ids.values()))).delete(synchronize_session=False)
    port = DealPort(db, game, 1, "t")
    assert port.random_give("spain", "france", False, 2) == 1             # only the plain card may go
    assert port.random_give("spain", "france", True, 1) == 1
    db.flush()
    moved = {nid for nid, i in ids.items() if db.get(cm.CastleGameCardInstance, i).held_by_player_id == seats["france"].id}
    assert moved == {f"TM-P{game.id}", f"TM-N{game.id}"}


# ── batch 2: loans, spaces, militia, captured ships ─────────────────────────

def _at(gv, sid, **kw):
    return [m for m in gv["tm_markers"] if m.get("space") == sid and all(m.get(k) == v for k, v in kw.items())]


def test_squadrons_lent_to_an_ally_go_to_its_nearest_port_and_come_back_in_winter():
    from app.castle.games.tm import winter as W
    gv = _gv(portugal__france=None, spain__france="allied")
    assert len(TD.lendable(gv, "spain", "denia")) >= 1
    port = Port(gv)
    rep = TD.apply(port, "spain", "france", [{"kind": "loan", "from": "spain", "to": "france", "space": "denia", "n": 1}])
    g = port._gv
    lent = [m for m in g["tm_markers"] if m.get("lent_to")]
    assert len(lent) == 1 and lent[0]["lent_to"] == "france" and lent[0]["ctype"] == "spain.ns"   # its own counter
    dest = lent[0]["space"]
    assert DIP._board(g, 2).controller(dest) == "france" and not _at(g, dest, kind="piece", type="loan_france")
    from app.castle.games.tm import naval as N, spring as SP
    assert N._ns(lent[0]) == "france" and SP._cls(lent[0]) == "france|ns|S|spain.ns"
    assert "lent to France" in rep["terms"][0] and dest == TD.loan_port(gv, 2, "denia", "france")
    assert sum(int(m.get("v") or 1) for m in TD.lendable(g, "spain", "denia")) == \
        sum(int(m.get("v") or 1) for m in TD.lendable(gv, "spain", "denia")) - 1      # the rest stays Spanish
    with pytest.raises(TD.Refused):                       # one way only in a turn
        TD.check(g, 2, "spain", "france", [{"kind": "loan", "from": "france", "to": "spain", "space": "bordeaux", "n": 1}])
    ms = copy.deepcopy(g["tm_markers"])
    assert TD.end_loans(ms) == 1
    back = next(m for m in ms if m.get("space") == dest and m.get("ctype") == "spain.ns")
    assert "lent_to" not in back



def test_a_loan_needs_the_alliance_and_never_portugal_and_spain_after_alcacovas():
    gv = _gv(portugal__france=None)
    with pytest.raises(TD.Refused, match="not allied"):
        TD.check(gv, 2, "spain", "france", [{"kind": "loan", "from": "spain", "to": "france", "space": "denia", "n": 1}])
    TD.check(gv, 2, "spain", "france", [{"kind": "peace", "a": "spain", "b": "france"},
                                        {"kind": "alliance", "a": "spain", "b": "france"},
                                        {"kind": "loan", "from": "spain", "to": "france", "space": "denia", "n": 1}])
    with pytest.raises(TD.Refused):                       # more than are there
        TD.check(gv, 2, "spain", "france", [{"kind": "peace", "a": "spain", "b": "france"},
                                            {"kind": "alliance", "a": "spain", "b": "france"},
                                            {"kind": "loan", "from": "spain", "to": "france", "space": "denia", "n": 9}])
    gv = _gv(portugal__spain="allied")
    gv["peace_alcacovas"] = True
    with pytest.raises(TD.Refused, match="Alcaçovas"):
        TD.check(gv, 2, "spain", "portugal", [{"kind": "loan", "from": "spain", "to": "portugal", "space": "denia", "n": 1}])


def test_a_loan_between_the_powers_of_one_player_is_announced_alone():
    gv = _gv()
    sq = TD.lendable(gv, "north_africa")
    assert sq and all(de_face(m) == "S" for m in sq)        # the corsairs are never lent
    sid = sq[0]["space"]
    t = TD.check(gv, 2, "muslim", "muslim", [{"kind": "loan", "from": "north_africa", "to": "nasrid", "space": sid, "n": 1}])
    assert DIP._board(gv, 2).controller(t[0]["dest"]) == "nasrid"
    with pytest.raises(TD.Refused):                       # anything else needs two players
        TD.check(gv, 2, "spain", "spain", [{"kind": "loan", "from": "spain", "to": "france", "space": "denia", "n": 1}])


def de_face(m):
    from app.castle import deck_engine as de
    return de._tm_face(m)


def test_a_space_yielded_under_9_1_and_its_units_displaced():
    gv = _gv(portugal__france=None)
    assert TD.yield_problem(gv, 2, "seville", "spain", "france")      # Castile: only with Portugal (b)
    assert TD.yield_problem(gv, 2, "seville", "spain", "portugal") is None
    port = Port(gv)
    had = _at(gv, "denia", kind="unit")
    rep = TD.apply(port, "spain", "france", [{"kind": "space", "id": "denia", "from": "spain", "to": "france"}])
    g = port._gv
    assert DIP._board(g, 2).controller("denia") == "france"
    assert not [m for m in _at(g, "denia", kind="unit") if (D["catalog"].get(m["ctype"]) or {}).get("power") != "france"]
    assert not had or "displaced from Denia" in " ".join(rep["notes"])


def test_militia_traded_one_way_three_at_most_to_a_home_space():
    gv = _gv(portugal__france=None)
    DIP._set_relation(gv, "spain", "france", None)
    homes = [s for s in TD.militia_homes(gv, 2, "spain") if D["spaces"][s]["type"] == "key"]
    have = TD.militia_spaces(gv, "france")
    src = next(s for s, n in have.items() if n >= 1)
    port = Port(gv)
    before = sum(TD.militia_spaces(gv, "spain").values())
    TD.apply(port, "france", "spain", [{"kind": "militia", "from": "france", "to": "spain",
                                        "take": {src: 1}, "place": {homes[0]: 1}}])
    g = port._gv
    assert TD.militia_spaces(g, "france").get(src, 0) == have[src] - 1
    assert sum(TD.militia_spaces(g, "spain").values()) == before + 1
    for bad in ({"from": "spain", "to": "france", "take": {"seville": 1}, "place": {"bordeaux": 1}},   # the other way
                {"from": "france", "to": "spain", "take": {src: 3}, "place": {homes[0]: 3}},          # four in all
                {"from": "france", "to": "spain", "take": {src: 1}, "place": {"bordeaux": 1}}):       # not Spain's
        with pytest.raises(TD.Refused):
            TD.check(g, 2, "france", "spain", [dict(bad, kind="militia")])
    with pytest.raises(TD.Refused, match="at war"):
        TD.check(_gv(), 2, "france", "spain", [{"kind": "militia", "from": "france", "to": "spain",
                                                "take": {src: 1}, "place": {homes[0]: 1}}])


def test_captured_squadrons_and_naos_returned():
    gv = _gv()
    sq = next(m for m in gv["tm_markers"] if m.get("ctype") == "spain.ns")
    sq.update(ctype="north_africa.ns", boarded="muslim", orig="spain.ns")
    gv["tm_markers"].append({"kind": "nao", "id": "nao_p01", "space": "ocean_1", "boarded": "spain"})
    o = TD.options(gv, 2, "muslim", "spain")
    ref = f"ns:{sq['space']}:spain.ns"
    assert [x["ref"] for x in o["ships"]] == [ref]
    with pytest.raises(TD.Refused):                       # not between these two
        TD.check(gv, 2, "muslim", "portugal", [{"kind": "ship", "ref": ref}])
    port = Port(gv)
    TD.apply(port, "muslim", "spain", [{"kind": "ship", "ref": ref}])
    back = [m for m in port._gv["tm_markers"] if m.get("space") == sq["space"] and m.get("ctype") == "spain.ns"]
    assert back and not any(m.get("boarded") for m in back)
    nao_ref = next(x["ref"] for x in TD.captured_ships(gv) if x["ref"].startswith("nao:"))
    port2 = Port(gv)
    TD.apply(port2, "spain", "portugal", [{"kind": "ship", "ref": nao_ref}])
    assert not any(m.get("boarded") for m in port2._gv["tm_markers"] if m.get("kind") == "nao")


def test_a_loan_announced_with_oneself_is_carried_out_at_once(new_game, player_api, db):
    g = new_game("tm")
    gid = g["id"]
    game = db.get(cm.CastleGame, gid)
    game.game_variables = dict(game.game_variables or {}, **_gv())
    game.current_turn = 2
    db.commit()
    sid = TD.lendable(_gv(), "north_africa")[0]["space"]
    p1 = player_api("p1")                                   # the Muslim
    _negotiated(player_api, gid)
    ph = p1("POST", f"/games/{gid}/diplomacy/propose",
            json={"from_faction": "muslim", "to_faction": "muslim",
                  "terms": [{"kind": "loan", "from": "north_africa", "to": "nasrid", "space": sid, "n": 1}]}).json()
    assert ph["proposals"][-1]["status"] == "accepted"
    db.expire_all()
    gv2 = db.get(cm.CastleGame, gid).game_variables
    assert [m for m in gv2["tm_markers"] if m.get("lent_to") == "nasrid" and m.get("ctype") == "north_africa.ns"]
    assert db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="tm_deal_carried_out").count() == 1


def test_the_moderator_carries_out_a_deal_told_only_in_words(new_game, player_api, admin_api, db):
    """2 Jan 2027: a table agreed it in words, so the moderator adds it with what changes hands."""
    g = new_game("tm")
    gid = g["id"]
    game = db.get(cm.CastleGame, gid)
    game.game_variables = dict(game.game_variables or {}, **_gv(), tm_minors={"naples": {"infl": {"spain": 3}}})
    game.current_turn = 2
    db.commit()
    url = f"/games/{gid}/diplomacy"
    infl = lambda who: db.get(cm.CastleGame, gid).game_variables["tm_minors"]["naples"]["infl"].get(who) or 0
    n, had = infl("spain"), infl("france")
    term = {"kind": "influence", "from": "spain", "to": "france", "minor": "naples", "n": 1}
    o = admin_api("GET", f"{url}/tm-deal-options?frm=spain&to=france").json()
    assert any(x["from"] == "spain" and x["minor"] == "naples" for x in o["cede"])
    assert player_api("p1")("GET", f"{url}/tm-deal-options?frm=spain&to=france", ok=False).status_code == 403
    assert admin_api("GET", f"{url}/tm-deal-options?frm=france&to=france", ok=False).status_code == 400
    body = {"from_faction": "spain", "to_faction": "france"}
    assert admin_api("POST", f"{url}/mod-add", json=body, ok=False).status_code == 400                        # neither words nor terms
    assert admin_api("POST", f"{url}/mod-add", json=dict(body, terms=[dict(term, n=3)]), ok=False).status_code == 400
    ph = admin_api("POST", f"{url}/mod-add", json=dict(body, text="as agreed", terms=[term])).json()
    last = ph["proposals"][-1]
    assert last["status"] == "accepted" and last["text"].startswith("as agreed | Binding: 1 level of influence")
    db.expire_all()
    assert (infl("spain"), infl("france")) == (n - 1, had + 1)
    assert db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="tm_deal_carried_out").count() == 1


def test_a_lent_squadron_moved_keeps_its_counter_and_its_mark():
    """Re-making the stacks (a move) never mixes a lent squadron with the receiver's own, nor drops the mark."""
    from app.castle.games.tm import spring as SP
    gv = _gv(portugal__france=None, spain__france="allied")
    port = Port(gv)
    TD.apply(port, "spain", "france", [{"kind": "loan", "from": "spain", "to": "france", "space": "denia", "n": 1}])
    ms = port._gv["tm_markers"]
    m = next(x for x in ms if x.get("lent_to"))
    cls = SP._cls(m)
    nxt = SP._remake(ms, cls, [(m["space"], 0), ("lion", 1)])
    moved = [x for x in nxt if x.get("space") == "lion" and x.get("lent_to") == "france"]
    assert len(moved) == 1 and moved[0]["ctype"] == "spain.ns"
    assert SP._remake(ms, cls, [(m["space"], 2)]) is None          # none comes from Spain's pool


def test_a_french_admiral_leads_french_and_lent_portuguese_squadrons_as_one_fleet():
    """9.2: a lent squadron moves, fights and intercepts as the receiver's: one stack with its own
    squadrons and naval leader, the dice added together."""
    from app.castle.games.tm import movecheck as C, moves as mv, naval as N, spring as SP
    gv = _gv()                                              # Portugal and France allied at the start
    port = Port(gv)
    TD.apply(port, "portugal", "france", [{"kind": "loan", "from": "portugal", "to": "france", "space": "lisbon", "n": 2}])
    g = port._gv
    sid = next(m["space"] for m in g["tm_markers"] if m.get("lent_to") == "france")
    g["tm_markers"] += [{"kind": "unit", "space": sid, "ctype": "france.ns", "v": 1, "face": "S"},
                        {"kind": "leader", "id": "casanove", "space": sid}]
    sea = D["spaces"][sid]["ports"][0]
    assert N.ships(g, sid) == {"france": {"S": 3, "C": 0}}
    picks = N.picks_at(g, sid, ["france"], "france")
    assert {"cls": "france|ns|S|portugal.ns", "n": 2} in picks and {"item": {"kind": "leader", "id": "casanove"}} in picks
    rep = C.check(g, 2, sid, sea, picks)
    assert rep["warnings"] == [], rep
    g2, _r = mv.apply(g, sid, sea, picks, 2)
    there = [m for m in g2["tm_markers"] if m.get("space") == sea]
    assert sum(1 for m in there if m.get("lent_to") == "france" and m["ctype"] == "portugal.ns") == 2
    assert any(m.get("id") == "casanove" for m in there)
    assert N.side_dice(g2, sea, ["france"], "france") == 2 * 3 + 2          # 3 squadrons and Casanove
