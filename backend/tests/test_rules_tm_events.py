"""TM card events, batch 1 (castle/games/tm/events.py): each event on the real
map with only the pieces it needs; the flow (a form, the answer, the queue, by
hand); and one card played for real through the database."""
import copy

import pytest

from app.castle import deck_engine as de
from app.castle.games.tm import engagement as E
from app.castle.games.tm import events as EV
from tests.test_rules_tm_engagement import D, Fake, _board


class FakeEv(Fake):
    def __init__(self, gv, dice=()):
        super().__init__(gv, dice=dice)
        self.drawn, self.cps = [], []

    def draw_to_hand(self, faction, deck):
        self.drawn.append((faction, deck))
        return True

    def event_cp(self, faction, cp):
        self.cps.append((faction, cp))


def _gv(**where):
    gv = _board(**where)
    gv["tm_vp"] = {"store": {p: [] for p in EV.PLAYERS}, "flags": {}}
    return gv


def _vp(port, player):
    return [x["type"] for x in port._gv["tm_vp"]["store"].get(player, [])]


def _own(gv, sid, power):
    de._tm_set_control(gv["tm_markers"], de._tm_board_def(), sid, power)


def _play(port, nid, player="france"):
    return EV.on_play(port, nid, nid, player)


def test_every_handler_is_marked_and_the_card_schema_carries_the_mark():
    from app.castle.schemas import CastleCardOut
    assert set(EV.HANDLERS) <= set(EV.REGISTRY)
    assert all(v["level"] in ("auto", "partial") and v["does"] for v in EV.REGISTRY.values())
    assert all(v["manual"] for v in EV.REGISTRY.values() if v["level"] == "partial")
    base = dict(id=1, name="x", deck_type="main", ops_value=3, is_home_card=False, available_from_turn=1,
                after_event_action="discard", mandatory_event=False)
    assert CastleCardOut(game_type_code="tm", card_natural_id="TM-085", **base).model_dump()["automation"]["level"] == "auto"
    assert CastleCardOut(game_type_code="tm", card_natural_id="TM-063", **base).model_dump()["automation"] is None
    assert CastleCardOut(game_type_code="ie", card_natural_id="TM-085", **base).model_dump()["automation"] is None


@pytest.mark.parametrize("n,dice,vp,card", [(5, [], "vp_master_3", False), (4, [], "vp_master_2", False),
                                            (3, [4], "vp_master_1", False), (3, [3], None, True), (2, [], None, False)])
def test_portugal_owner_of_the_atlantic(n, dice, vp, card):
    gv = _gv()
    for s in EV.ATLANTIC:
        _own(gv, s, "north_africa")
    for s in EV.ATLANTIC[:n]:
        _own(gv, s, "portugal")
    port = FakeEv(gv, dice=dice)
    assert _play(port, "TM-014", "spain") is None
    assert _vp(port, "portugal") == ([vp] if vp else [])
    assert (port.drawn == [("portugal", "main")]) == card


def test_a_port_in_unrest_does_not_count():
    gv = _gv()
    for s in EV.ATLANTIC:
        _own(gv, s, "north_africa")
    for s in EV.ATLANTIC[:5]:
        _own(gv, s, "portugal")
    gv["tm_markers"].append({"kind": "status", "type": "unrest", "space": EV.ATLANTIC[0]})
    assert len(EV.atlantic_ports(gv, 1)) == 4


def test_the_foreign_wars_begin_with_their_independents():
    port = FakeEv(_gv())
    _play(port, "TM-016")
    on = lambda box, pw: sum(m["v"] for m in port._gv["tm_markers"] if m.get("space") == box and m["ctype"].startswith(pw))
    assert on("war_burgundy", "independent") == 7
    _play(port, "TM-017")
    assert on("war_brittany", "independent") == 5
    gv = _gv()
    gv["colonies"] = {f"c{i}": {"owner": "portugal"} for i in range(6)}
    port = FakeEv(gv)
    _play(port, "TM-024", "portugal")
    assert on("tribal_insurrection", "tribal") == 6
    port = FakeEv(_gv())
    _play(port, "TM-024", "portugal")
    assert on("tribal_insurrection", "tribal") == 4                       # at least four


def _level(port, h):
    return EV.noble_level(port._gv, h)


def test_consolidating_royal_power():
    port = FakeEv(_gv())
    p = _play(port, "TM-070")
    assert p["form"]["title"] == "Consolidation of Power"
    before = {h: _level(port, h) for h in ("bourbon", "orleans", "anjou")}
    with pytest.raises(EV.Refused):
        EV.answer(port, "france", {"mode": "one", "houses": ["bourbon", "orleans"]})
    with pytest.raises(EV.Refused):
        EV.answer(port, "spain", {"mode": "one", "houses": ["bourbon"]})       # France's choice
    assert EV.answer(port, "france", {"mode": "three", "houses": ["bourbon", "orleans", "anjou"]}) is None
    assert {h: _level(port, h) for h in before} == {h: v + 1 for h, v in before.items()}
    assert port.cps == [("france", 4)]
    # the first time at 5: the house's VP, taken off the track
    gv = port.gv()
    for m in gv["tm_markers"]:
        if m.get("type") == "noble_bourbon":
            m["space"] = "noble.bourbon.4"
    port = FakeEv(gv)
    _play(port, "TM-070", "spain")
    with pytest.raises(EV.Refused):
        EV.answer(port, "spain", {"mode": "one", "houses": ["bourbon"]})       # 11.0: the player the card names
    EV.answer(port, "france", {"mode": "one", "houses": ["bourbon"]})
    assert _level(port, "bourbon") == 5 and "noble_vp_bourbon" in _vp(port, "france")
    assert not any(m.get("type") == "noble_vp_bourbon" for m in port._gv["tm_markers"])
    assert port.cps == [("spain", 3)]


def test_consolidating_with_every_house_loyal_gives_two_vp():
    gv = _gv()
    for m in gv["tm_markers"]:
        if str(m.get("type", "")).startswith("noble_") and not m["type"].startswith("noble_vp_"):
            h = m["type"][6:]
            m["space"] = f"noble.{h}.5"
    for h, _n in EV.HOUSES:
        if not any(m.get("type") == "noble_" + h for m in gv["tm_markers"]):
            gv["tm_markers"].append({"kind": "piece", "type": "noble_" + h, "space": f"noble.{h}.5"})
    port = FakeEv(gv)
    assert _play(port, "TM-070") is None
    assert _vp(port, "france") == ["vp_consolidation"]


def test_intrigues_at_the_french_court():
    gv = _gv()
    port = FakeEv(gv)
    _play(port, "TM-077", "spain")
    with pytest.raises(EV.Refused):
        EV.answer(port, "spain", {"mode": "two", "houses": ["bourbon"]})
    lv = _level(port, "orleans")
    EV.answer(port, "spain", {"mode": "two", "houses": ["orleans", "anjou"]})
    assert _level(port, "orleans") == max(-1, lv - 2) and port.cps == [("spain", 2)]


def test_peasant_revolts_only_in_unoccupied_spaces():
    gv = _gv(castile=[("toledo", 1, None)])
    port = FakeEv(gv)
    p = _play(port, "TM-085", "muslim")
    opts = {o["value"] for o in p["form"]["fields"][0]["options"]}
    assert "toledo" not in opts
    with pytest.raises(EV.Refused):
        EV.answer(port, "muslim", {"spaces": ["toledo", "madrid", "avila", "segovia", "cuenca"]})
    five = sorted(opts)[:5]
    EV.answer(port, "muslim", {"spaces": five})
    assert sorted(m["space"] for m in port._gv["tm_markers"] if m.get("type") == "unrest") == five


def test_catalan_presses_unrest_and_the_remences_vp():
    port = FakeEv(_gv())
    _play(port, "TM-102")
    EV.answer(port, "france", {"spaces": ["vic", "tarragona"]})
    assert {m["space"] for m in port._gv["tm_markers"] if m.get("type") == "unrest"} == {"vic", "tarragona"}
    assert _vp(port, "france") == ["vp_remences"]
    with pytest.raises(EV.Refused):
        _play(port, "TM-102")
        EV.answer(port, "france", {"spaces": ["toledo"]})


def test_poisoned_wine_sends_a_leader_to_the_turn_track():
    gv = _gv()
    gv["tm_markers"].append({"kind": "leader", "id": "louis_xi", "space": "orleans"})
    port = FakeEv(gv)
    _play(port, "TM-086", "spain")
    EV.answer(port, "spain", {"leader": "louis_xi"})
    assert next(m for m in port._gv["tm_markers"] if m.get("id") == "louis_xi")["space"] == "turn_track"


def test_the_universities():
    port = FakeEv(_gv())
    _play(port, "TM-088", "spain")
    EV.answer(port, "spain", {"mode": "dev"})
    assert port._gv["tm_vp"]["flags"]["spain"]["university"] and port.cps == [("spain", 3)]
    _play(port, "TM-088", "spain")                                            # now developed: 3 VP
    assert _vp(port, "spain") == ["vp_univ_s3"] and not EV.pending(port._gv)
    port = FakeEv(_gv())
    _play(port, "TM-088", "muslim")
    EV.answer(port, "muslim", {"mode": "vp"})
    assert _vp(port, "muslim") == ["vp_univ_m1"] and port.cps == [("muslim", 4)]


def test_sagres_and_maritime_technology():
    port = FakeEv(_gv())
    _play(port, "TM-091", "portugal")
    assert _vp(port, "portugal") == ["vp_henry"] and port.cps == []
    port = FakeEv(_gv())
    _play(port, "TM-091", "spain")
    assert port.cps == [("spain", 5)]
    _play(port, "TM-105", "france")
    EV.answer(port, "france", {"player": "spain"})
    assert port._gv["tm_vp"]["flags"]["spain"]["tech"]


def test_black_plague_next_to_the_first_by_road():
    port = FakeEv(_gv())
    _play(port, "TM-117")
    first = "toledo"
    road = E.neighbours(first, passes=False)
    far = next(s for s in sorted(D["spaces"]) if s != first and s not in road and D["spaces"][s].get("type"))
    with pytest.raises(EV.Refused):
        EV.answer(port, "france", {"first": first, "next": [road[0], far]})
    EV.answer(port, "france", {"first": first, "next": road[:2]})
    assert sorted(m["space"] for m in port._gv["tm_markers"] if m.get("type") == "plague") == sorted([first] + road[:2])


def test_events_queue_behind_the_one_waiting_and_can_be_done_by_hand():
    gv = _gv()
    gv["tm_markers"].append({"kind": "leader", "id": "louis_xi", "space": "orleans"})
    port = FakeEv(gv)
    _play(port, "TM-105", "france")
    _play(port, "TM-086", "spain")
    assert EV.pending(port._gv)["nid"] == "TM-105" and len(port._gv["tm_event_queue"]) == 1
    nxt = EV.skip(port, "france")
    assert nxt["nid"] == "TM-086" and nxt["player"] == "spain"               # the queued one asks now
    assert port.logged("tm_event_by_hand")[0]["nid"] == "TM-105"
    assert not port._gv.get("tm_event_queue")


def test_a_card_played_for_real(new_game, admin_api, db):
    """TM-105 played as an event through deck_engine.play_card: the form waits
    on the game, the route answers it, Spain has the marker."""
    from app.castle import models as cm
    g = new_game("tm")
    gid = g["id"]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_markers": copy.deepcopy(D["initial"]), "tm_board": True}})
    card = cm.CastleCard(game_type_code="tm", card_natural_id="TM-105", name="Marine technology", deck_type="main",
                         card_type="event", ops_value=3, after_event_action="discard")
    db.add(card)
    db.flush()
    game = db.query(cm.CastleGame).get(gid)
    pl = next(p for p in game.players if p.faction == "france")
    inst = cm.CastleGameCardInstance(game_id=gid, card_id=card.id, deck_type="main", state="in_hand", held_by_player_id=pl.id)
    db.add(inst)
    db.flush()
    de.play_card(db, game, pl, inst, "event", 1, "t")
    db.commit()
    gv = admin_api("GET", f"/games/{gid}").json()["game_variables"]
    assert gv["tm_event"]["nid"] == "TM-105"
    r = admin_api("POST", f"/games/{gid}/tm/event", json={"answers": {"player": "spain"}})
    assert r.status_code == 200, r.text
    gv = admin_api("GET", f"/games/{gid}").json()["game_variables"]
    assert not gv.get("tm_event") and gv["tm_vp"]["flags"]["spain"]["tech"]
    hand = admin_api("GET", f"/cards", params={"game_type": "tm"}).json()
    assert next(c for c in hand if c["card_natural_id"] == "TM-105")["automation"]["level"] == "auto"


def test_a_new_king_replaces_the_old_leader(new_game, admin_api, db):
    from app.castle import models as cm
    g = new_game("tm")
    gid = g["id"]
    ms = copy.deepcopy(D["initial"])
    ms = [m for m in ms if m.get("id") not in ("louis_xi", "charles_viii")] + [{"kind": "leader", "id": "louis_xi", "space": "lyon"}]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_markers": ms, "tm_board": True}})
    game = db.query(cm.CastleGame).get(gid)
    de._apply_ruler_succession(db, game, 1, 1, "t", faction="france", new_ruler="charles_viii", reason="test", source_card="TM-018")
    db.commit()
    ms = admin_api("GET", f"/games/{gid}").json()["game_variables"]["tm_markers"]
    assert {m["id"]: m["space"] for m in ms if m.get("kind") == "leader" and m["id"] in ("louis_xi", "charles_viii")} == {"charles_viii": "lyon"}


def test_joao_ii_brings_braganza_where_afonso_was(new_game, admin_api, db):
    """TM-020 as printed: Afonso V dies and the Braganza leader takes his space; João II stays where he is."""
    from app.castle import models as cm
    g = new_game("tm")
    gid = g["id"]
    ms = [m for m in copy.deepcopy(D["initial"]) if m.get("id") not in ("alfonso_v", "joao_ii", "braganza")]
    ms += [{"kind": "leader", "id": "alfonso_v", "space": "plasencia"}, {"kind": "leader", "id": "joao_ii", "space": "lisbon"}]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_markers": ms, "tm_board": True}})
    game = db.query(cm.CastleGame).get(gid)
    de._apply_ruler_succession(db, game, 2, 1, "t", faction="portugal", new_ruler="joao_ii", reason="test", source_card="TM-020")
    db.commit()
    ms = admin_api("GET", f"/games/{gid}").json()["game_variables"]["tm_markers"]
    assert {m["id"]: m["space"] for m in ms if m.get("kind") == "leader" and m["id"] in ("alfonso_v", "joao_ii", "braganza")} == \
        {"braganza": "plasencia", "joao_ii": "lisbon"}


# ── batch 2: diplomacy and the new Popes ────────────────────────────────────

def _infl(port, m, q):
    return EV._mstate(port._gv, m)["infl"][q]


def test_genoa_influence_and_the_optional_check():
    port = FakeEv(_gv(), dice=[6, 1, 1, 1])
    before = _infl(port, "genoa", "france")
    p = _play(port, "TM-078", "france")
    assert _infl(port, "genoa", "france") == before + 1 and p["form"]["fields"][0]["key"] == "check"
    EV.answer(port, "france", {"check": "yes"})
    j = port.logged("tm_minor_resolved")[0]
    assert j["minor"] == "genoa" and j["mode"] == "event" and j["resolver"] == "france"
    assert port.logged("tm_event")[0]["name"] == "TM-078"                    # the card's name rides along


def test_navarre_two_levels_for_spain_with_julius_ii():
    gv = _gv()
    gv["current_pope"] = "julius_ii"
    port = FakeEv(gv)
    b = _infl(port, "navarre", "spain")
    _play(port, "TM-122", "spain")
    assert _infl(port, "navarre", "spain") == b + 2
    EV.answer(port, "spain", {"check": "no"})
    assert not port.logged("tm_minor_resolved") and not EV.pending(port._gv)


def test_diplomatic_offensive_both_options():
    port = FakeEv(_gv(), dice=[5, 5, 5, 5])
    _play(port, "TM-073", "muslim")
    p = EV.answer(port, "muslim", {"option": "infl"})
    b = _infl(port, "venice", "muslim")
    EV.answer(port, "muslim", {"minor": "venice", "check": []})
    assert _infl(port, "venice", "muslim") == b + 2
    gv = port.gv()
    gv["tm_minors"]["naples"] = {"control": "spain"}
    port = FakeEv(gv)
    _play(port, "TM-073", "france")
    p = EV.answer(port, "france", {"option": "deact"})
    assert [o["value"] for o in p["form"]["fields"][0]["options"]] == ["naples"]
    EV.answer(port, "france", {"minor": "naples"})
    assert port._gv["tm_minors"]["naples"]["control"] is None


def test_lorenzo_the_medici_option_on_turn_1():
    gv = _gv()
    gv["tm_minors"] = {"florence": {"control": "france", "infl": {"france": 4}}}
    port = FakeEv(gv)
    _play(port, "TM-082", "spain")
    EV.answer(port, "spain", {"option": "medici"})
    assert port._gv["tm_minors"]["florence"]["control"] is None
    assert _infl(port, "florence", "france") == EV.MN.INFL_START["florence"]["france"]
    assert _vp(port, "france") == ["vp_lorenzo"]


def test_roman_curia_puts_the_markers_back():
    gv = _gv()
    gv["papacy_ally"] = "spain"
    port = FakeEv(gv)
    _play(port, "TM-089", "france")
    EV.answer(port, "france", {"option": "deact", "check": "no"})
    assert port._gv["papacy_ally"] == "none"
    assert EV._mstate(port._gv, "papacy")["infl"] == EV._mstate(port._gv, "papacy")["init"]
    port = FakeEv(_gv())
    _play(port, "TM-089", "spain")
    EV.answer(port, "spain", {"option": "infl", "check": "no"})
    assert _infl(port, "papacy", "spain") == EV.MN.INFL_START["papacy"].get("spain", 0)   # +1, then back to its box


def test_venetian_intrigue_won_moves_two_markers_back():
    gv = _gv()
    gv["tm_minors"] = {"venice": {"infl": {"france": 5, "muslim": 0, "spain": 0, "portugal": 0}}}
    port = FakeEv(gv, dice=[6])                                                # France alone at the top: wins outright, no dice
    _play(port, "TM-109", "france")
    p = EV.answer(port, "france", {"check": "yes"})
    assert p["form"]["fields"][0]["key"] == "markers" and p["form"]["fields"][0]["min"] == 2
    opts = [o["value"] for o in p["form"]["fields"][0]["options"]]
    a, b = opts[0], opts[1]
    before = [_infl(port, *v.split("|")) for v in (a, b)]
    EV.answer(port, "france", {"markers": [a, b]})
    assert [_infl(port, *v.split("|")) for v in (a, b)] == [x - 1 for x in before]


def test_diplomatic_miscue_four_levels():
    gv = _gv()
    gv["tm_minors"] = {"naples": {"infl": {"spain": 3, "portugal": 1, "muslim": 0, "france": 0}}}
    port = FakeEv(gv)
    _play(port, "TM-128", "france")
    EV.answer(port, "france", {"option": "reduce"})
    with pytest.raises(EV.Refused):
        EV.answer(port, "france", {"l1": "naples|portugal", "l2": "naples|portugal"})   # Portugal has one level only
    EV.answer(port, "france", {"l1": "naples|spain", "l2": "naples|spain", "l3": "naples|spain", "l4": "naples|portugal"})
    assert _infl(port, "naples", "spain") == 0 and _infl(port, "naples", "portugal") == 0


def test_a_new_pope_played_in_the_action_phase():
    gv = _gv()
    gv["papacy_ally"] = "france"
    rome_ctrl = E.board(gv, 1).controller("rome")
    _own(gv, "rome", "spain")
    port = FakeEv(gv, dice=[6, 1, 1, 1])                                       # Spain 6 + Innocent VIII's 3: wins
    p = _play(port, "TM-027", "portugal")
    j = port.logged("tm_minor_resolved")[0]
    assert j["mode"] == "pope" and j["adj"] == {"spain": 3, "portugal": 1} and j["winner"] == "spain"
    assert port._gv["papacy_ally"] == "spain" and port._gv["current_pope"] == "innocent_viii"
    first = port.logged("tm_event")[0]
    assert first["deactivated"][0]["previous_ally"] == "france" and "Rome" in first["returned"]
    assert port.drawn == [("spain", "main")]
    assert p["asks"] == "spain" and p["player"] == "portugal"
    with pytest.raises(EV.Refused):
        EV.answer(port, "portugal", {})                                           # the winner moves the markers
    opts = [o["value"] for o in p["form"]["fields"][0]["options"]]
    up = next(v for v in opts if v.endswith("|1"))
    m, q, _ = up.split("|")
    b = _infl(port, m, q)
    EV.answer(port, "spain", {"m1": up, "m2": []})
    assert _infl(port, m, q) == b + 1 and not EV.pending(port._gv)


def test_a_new_pope_in_the_winter_draws_no_card():
    port = FakeEv(_gv(), dice=[1, 1, 6, 1])                                    # Portugal 6 + 1 + Sixtus's 1
    p = EV.forced(port, "TM-015", "Sixtus IV, Pope")
    assert port.drawn == [] and p["asks"] == "portugal" and p["player"] is None
    EV.skip(port, "portugal")
    assert not EV.pending(port._gv)


# ── batch 3: cards, resources and conditional VP ────────────────────────────

class FakeHands(FakeEv):
    def __init__(self, gv, dice=()):
        super().__init__(gv, dice=dice)
        self.stolen = []

    def steal_card(self, frm, to):
        self.stolen.append((frm, to))
        return True


def test_spice_trade_by_each_player():
    gv = _gv()
    for s in ("agadir", "tangier"):
        _own(gv, s, "north_africa")
    port = FakeHands(gv)
    _play(port, "TM-036", "muslim")
    assert _vp(port, "muslim") == ["vp_spice_1"]
    EV.answer(port, "muslim", {"to": "france"})
    assert port.drawn == [("france", "main")]
    gv = _gv()
    gv["tm_minors"] = {"genoa": {"control": "spain"}}
    port = FakeHands(gv)
    _play(port, "TM-036", "spain")
    EV.answer(port, "spain", {"who": "muslim"})
    assert _vp(port, "muslim") == ["vp_spice_1"] and port.drawn == [("spain", "main")]
    gv = _gv()
    for s in ("anfa", "agadir"):
        _own(gv, s, "portugal")
    gv["colonies"] = {"x": {"owner": "portugal", "ocean": "ocean_3"}}
    port = FakeHands(gv)
    assert _play(port, "TM-036", "portugal") is None and _vp(port, "portugal") == ["vp_spice_2"]


def test_kingdom_tribute_three_cards():
    port = FakeHands(_gv())
    _play(port, "TM-081", "france")
    p = EV.answer(port, "france", {"n": "3"})
    assert port.drawn == [("france", "main")] * 3 + [("france", "naval")]
    assert port._gv["tm_vp"]["cards"]["france"][-1]["sign"] == -1
    asked = []
    while p:                                                                     # each other player puts his unrest marker
        asked.append(p["asks"])
        p = EV.answer(port, p["asks"], {"space": _opt0(p, "space")})
    assert asked == ["muslim", "portugal", "spain"]
    assert len([m for m in port._gv["tm_markers"] if m.get("type") == "unrest"]) >= 3


def test_boabdil_captured_freed_and_placed():
    gv = _gv()
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("id") != "boabdil"] + [{"kind": "leader", "id": "boabdil", "space": "malaga"}]
    _own(gv, "granada", "nasrid")
    port = FakeHands(gv)
    p = _play(port, "TM-112", "france")
    assert port.stolen == [("muslim", "spain")] and p["asks"] == "spain"
    assert next(m for m in port._gv["tm_markers"] if m.get("id") == "boabdil")["space"] == "dungeon.spain"
    p = EV.answer(port, "spain", {"free": "free"})
    assert _vp(port, "spain") == ["vp_boabdil"] and p["asks"] == "muslim"
    key = p["form"]["fields"][0]["options"][0]["value"]
    EV.answer(port, "muslim", {"key": key})
    assert next(m for m in port._gv["tm_markers"] if m.get("id") == "boabdil")["space"] == key


def test_portuguese_commercial_settlements():
    gv = _gv()
    gv["colonies"] = {"a": {"owner": "portugal", "ocean": "ocean_1"}, "b": {"owner": "portugal", "ocean": "ocean_2"},
                      "c": {"owner": "portugal", "ocean": "ocean_2"}}
    port = FakeHands(gv, dice=[5, 6, 2])                                        # zone 1: one die; zone 2: two
    _play(port, "TM-116", "spain")
    assert _vp(port, "portugal") == ["vp_settlements_p"] and port.drawn == [("portugal", "naval")]
    assert port.cps == [("spain", 5)]


def test_conditions_that_fail_do_nothing():
    port = FakeHands(_gv())
    _play(port, "TM-107", "portugal")                                         # the Beltranejos have not surrendered
    assert "not playable" in port.logged("tm_event")[0]["note"] and not _vp(port, "portugal")
    _play(port, "TM-110", "spain")
    assert "not playable" in port.logged("tm_event")[1]["note"]


def test_baza_guadix_almeria():
    gv = _gv()
    _own(gv, "baza", "castile")
    _own(gv, "guadix", "castile")
    _own(gv, "almeria", "nasrid")
    port = FakeHands(gv)
    _play(port, "TM-110", "spain")
    b = E.board(port._gv, 1)
    assert b.player_of(b.controller("almeria")) == "spain" and port.cps == [("spain", 4)]


def test_jews_expelled_and_slave_trade():
    port = FakeHands(_gv())
    _play(port, "TM-123", "muslim")
    assert port.stolen == [("spain", "muslim"), ("portugal", "muslim")] and _vp(port, "france") == ["vp_jews"]
    assert port.drawn == [("muslim", "main")] and port.cps == [("muslim", 2)]
    port = FakeHands(_gv(), dice=[2])
    _play(port, "TM-108", "spain")
    p = EV.answer(port, "spain", {"option": "die"})
    EV.answer(port, "spain", {"low": "cp"})
    assert port.cps == [("spain", 2)]


# ── batch 4: units and leaders on the map ───────────────────────────────────

def _n(port, sid, power):
    f = E.land_at(port._gv, sid).get(power)
    return E.n_units(f["units"]) if f else 0


def test_ottomans_seize_otranto():
    port = FakeHands(_gv(), dice=[1, 1, 1, 1])
    _play(port, "TM-023", "spain")
    assert _n(port, "otranto", "ottoman") == 4 and E.board(port._gv, 1).controller("otranto") == "north_africa"
    from app.castle import tm_vp
    assert _vp(port, "muslim") == [] and port._gv["otranto_seized"]          # 2 VP while he holds it, from the map
    assert "otranto" in tm_vp.compute(port._gv, 1)["muslim"]["spaces"]
    _own(port._gv, "otranto", "spain")
    assert "otranto" not in tm_vp.compute(port._gv, 1)["muslim"]["spaces"]   # lost: the 2 VP go
    assert port.logged("tm_minor_resolved")[0]["minor"] == "naples"


def test_cisneros_only_after_isabella():
    port = FakeHands(_gv())
    _play(port, "TM-037", "spain")
    assert "not playable" in port.logged("tm_event")[0]["note"]
    gv = _gv()
    gv["rulers"] = {"spain": "cardinal_cisneros"}
    port = FakeHands(gv)
    _play(port, "TM-037", "spain")
    assert _n(port, "oran", "castile") == 2 and _n(port, "bejaia", "castile") == 2
    from app.castle.games.tm import diplomacy as DIP
    assert DIP.relation(port._gv, "spain", "north_africa") == "war"


def test_abencerrajes_turns_militia_into_regulars_for_the_muslim():
    gv = _gv(north_africa=[("fez", 3, "north_africa.inf.1")])
    for m in gv["tm_markers"]:
        if m.get("space") == "fez" and m.get("ctype") == "north_africa.inf.1":
            m["face"] = "M"
    port = FakeHands(gv)
    p = _play(port, "TM-066", "muslim")
    st = next(o["value"] for o in p["form"]["fields"][0]["options"] if o["value"].startswith("fez|"))
    EV.answer(port, "muslim", {"stack": st, "n": p["form"]["fields"][1]["options"][-1]["value"]})      # all there are
    picks = {x["cls"]: x["n"] for x in E.picks_of(port._gv, "fez", ["north_africa"]) if x.get("cls")}
    assert picks.get("north_africa|inf|M", 0) == 0 and picks.get("north_africa|inf|R", 0) >= 3


def test_great_drowsiness_and_la_gomera():
    gv = _gv(guanche=[("acentejo", 3, "guanche.reg.1")], castile=[("la_gomera", 2, None)])
    port = FakeHands(gv)
    p = _play(port, "TM-103", "spain")
    picks = [o["value"] for o in p["form"]["fields"][0]["options"] if o["value"].startswith("acentejo|")][:2]
    EV.answer(port, "spain", {"units": picks})
    assert _n(port, "acentejo", "guanche") == 1 and port.cps == [("spain", 3)]
    port = FakeHands(_gv(castile=[("la_gomera", 2, None)]), dice=[5, 2])
    _play(port, "TM-104", "portugal")
    assert _n(port, "la_gomera", "castile") == 0 and _n(port, "la_gomera", "guanche") == 2          # the survivor displaced
    assert any(u.startswith("displaced") for u in port.logged("tm_event")[0]["units"])


def test_bencomo_and_borgia():
    gv = _gv()
    gv["tm_markers"] = [m for m in gv["tm_markers"] if not (m.get("space") == "acentejo" and m.get("kind") == "unit")]
    port = FakeHands(gv)
    _play(port, "TM-111", "spain")
    assert any(m.get("id") == "bencomo" and m.get("space") == "acentejo" for m in port._gv["tm_markers"])
    assert _n(port, "acentejo", "guanche") == 3 and port.cps == [("spain", 7)]
    gv = _gv()
    _own(gv, "naples", "france")
    port = FakeHands(gv)
    p = _play(port, "TM-120", "france")
    assert "naples" in [o["value"] for o in p["form"]["fields"][0]["options"]]
    EV.answer(port, "france", {"space": "naples"})
    assert _n(port, "naples", "france") == 4 and any(m.get("id") == "borgia" and m.get("space") == "naples" for m in port._gv["tm_markers"])


# ── batch 5: the Home cards ─────────────────────────────────────────────────

def _opt0(p, key):
    return next(o["value"] for o in _field_of(p, key)["options"])


def _field_of(p, key):
    return next(f for f in p["form"]["fields"] if f["key"] == key)


def test_alhambra_units_and_vp():
    gv = _gv()
    _own(gv, "granada", "nasrid")
    port = FakeHands(gv)
    _play(port, "TM-001", "muslim")
    p = EV.answer(port, "muslim", {"option": "units"})
    ans = {f"u{i}": [_opt0(p, f"u{i}")] for i in range(4)}
    EV.answer(port, "muslim", ans)
    s = ans["u0"][0].split("|")[1]
    assert _n(port, s, "nasrid") >= 1
    _play(port, "TM-001", "muslim")
    EV.answer(port, "muslim", {"option": "vp"})
    assert _vp(port, "muslim") == ["vp_alhambra"]


def test_sultanate_of_fez_units_influence_and_check():
    port = FakeHands(_gv(), dice=[3, 3, 3, 3])
    _play(port, "TM-002", "muslim")
    p = EV.answer(port, "muslim", {"option": "units"})
    b = _infl(port, "naples", "muslim")
    ans = {f"u{i}": [_opt0(p, f"u{i}")] for i in range(4)}
    ans.update(minor="naples", check="genoa")
    EV.answer(port, "muslim", ans)
    assert _infl(port, "naples", "muslim") == b + 1 and port.logged("tm_minor_resolved")[0]["minor"] == "genoa"


def test_overseas_kingdom_both_options():
    port = FakeHands(_gv())
    _play(port, "TM-003", "portugal")
    p = EV.answer(port, "portugal", {"option": "a"})
    assert all("in " in o["label"] for o in _field_of(p, "u2")["options"])
    EV.answer(port, "portugal", {f"u{i}": [_opt0(p, f"u{i}")] for i in range(3)})
    assert any(m.get("kind") == "nao" and m.get("space") == "built_naos" for m in port._gv["tm_markers"])
    port = FakeHands(_gv())
    _play(port, "TM-003", "portugal")
    p = EV.answer(port, "portugal", {"option": "b"})
    s = _opt0(p, "s1")
    with pytest.raises(EV.Refused):
        EV.answer(port, "portugal", {"mix": "mil", "s1": s})
    EV.answer(port, "portugal", {"mix": "cav", "s1": s})
    assert port.cps == [("portugal", 2)]


def test_joanna_rolls_and_the_six():
    gv = _gv(beltranejos=[("toro", 1, "beltranejos.inf.1")])
    port = FakeHands(gv, dice=[6] * 20)
    _play(port, "TM-004", "portugal")
    EV.answer(port, "portugal", {"option": "a"})
    p = EV.answer(port, "portugal", {"group": "a"})
    if p:                                                                     # a 6 asks: regular or cavalry
        EV.answer(port, "portugal", {f"u{i}": [next(o["value"] for o in _field_of(p, f"u{i}")["options"] if o["value"].startswith("cav|"))]
                                     for i in range(len(p["data"]["six"]))})
    assert port.cps == [("portugal", 4)]


def test_tanto_monta_moves_ferdinand():
    port = FakeHands(_gv())
    if not any(m.get("id") in ("ferdinand", "ferdinand_aragon") for m in port._gv["tm_markers"]):
        port._gv["tm_markers"].append({"kind": "leader", "id": "ferdinand", "space": "zaragoza"})
    _play(port, "TM-005", "spain")
    p = EV.answer(port, "spain", {"option": "move"})
    s = _opt0(p, "space")
    EV.answer(port, "spain", {"space": s})
    assert next(m for m in port._gv["tm_markers"] if m.get("id") in ("ferdinand", "ferdinand_aragon"))["space"] == s
    assert port.cps == [("spain", 5)]


def test_crown_of_aragon_one_of_each_but_regulars():
    port = FakeHands(_gv())
    _play(port, "TM-007", "spain")
    p = EV.answer(port, "spain", {"option": "units"})
    cav = [o["value"] for o in _field_of(p, "u0")["options"] if o["value"].startswith("cav|")][0]
    reg = [o["value"] for o in _field_of(p, "u0")["options"] if o["value"].startswith("reg|")][0]
    with pytest.raises(EV.Refused):
        EV.answer(port, "spain", {"u0": cav, "u1": cav, "u2": reg, "u3": reg})
    EV.answer(port, "spain", {"u0": cav, "u1": reg, "u2": reg, "u3": reg})


def test_power_of_the_crown_and_council():
    port = FakeHands(_gv())
    _play(port, "TM-008", "france")
    p = EV.answer(port, "france", {"option": "units"})
    lv = EV.noble_level(port._gv, "orleans")
    EV.answer(port, "france", {"house": "orleans", **{f"u{i}": [_opt0(p, f"u{i}")] for i in range(3)}})
    assert EV.noble_level(port._gv, "orleans") == lv + 1
    gv = _gv()
    _own(gv, "barcelona", "catalonia")
    port = FakeHands(gv)
    _play(port, "TM-009", "france")
    EV.answer(port, "france", {"option": "a"})
    assert port.drawn == [("france", "main")] and port.cps == [("france", 3)]


def test_tlemcen_and_the_bull():
    port = FakeHands(_gv())
    _play(port, "TM-012", "muslim")
    p = EV.answer(port, "muslim", {"option": "units"})
    p = EV.answer(port, "muslim", {"mix": "mil"})
    s = _opt0(p, "u0").split("|")[1]
    EV.answer(port, "muslim", {f"u{i}": f"mil|{s}" for i in range(3)})
    assert _n(port, s, "north_africa") >= 3
    port = FakeHands(_gv())
    _play(port, "TM-130", "spain")
    assert port.cps == [("spain", 4)]


# ── batch 6: Ferrante, Famine, Supply Shortage, City States Rebel, Moriscos ──

class FakeCards(FakeHands):
    def __init__(self, gv, dice=()):
        super().__init__(gv, dice=dice)
        self.removed = []

    def remove_card(self, nid, reason):
        self.removed.append(nid)


def test_famine_the_player_picks_two_or_one():
    gv = _gv(castile=[("toledo", 5, None)], portugal=[("lisbon", 6, "portugal.inf.1")])
    port = FakeHands(gv)
    p = _play(port, "TM-076", "portugal")
    st = p["data"]["stacks"]
    loses = {(s["space"], s["side"]): s["lose"] for s in st}
    assert loses[("toledo", "spain")] == 2 and loses[("lisbon", "portugal")] == 1
    ans = {}
    for i, s in enumerate(st):
        ans[f"s{i}"] = [o["value"] for o in _field_of(p, f"s{i}")["options"]][:s["lose"]]
    before = {k: _n(port, k[0], "castile" if k[1] == "spain" else "portugal") for k in loses}
    EV.answer(port, "portugal", ans)
    assert _n(port, "toledo", "castile") == before[("toledo", "spain")] - 2


def test_supply_shortage_owner_chooses():
    gv = _gv(castile=[("toledo", 2, None), ("toledo", 1, "castile.cav.2-1")])
    port = FakeHands(gv)
    p = _play(port, "TM-094", "france")
    t = next(o["value"] for o in _field_of(p, "target")["options"] if o["value"] == "toledo|spain")
    p = EV.answer(port, "france", {"target": t})
    assert p["asks"] == "spain" and _field_of(p, "units")["min"] == 2
    with pytest.raises(EV.Refused):
        EV.answer(port, "france", {"units": []})
    EV.answer(port, "spain", {"units": [o["value"] for o in _field_of(p, "units")["options"]][:2]})
    assert _n(port, "toledo", "castile") == 1


def test_city_states_rebel_wipes_out_and_hands_back():
    gv = _gv(portugal=[("toledo", 1, "portugal.inf.1")])
    _own(gv, "toledo", "portugal")
    port = FakeHands(gv, dice=[6, 1, 1, 1, 1, 1])
    p = _play(port, "TM-069", "france")
    assert "toledo" in [o["value"] for o in _field_of(p, "space")["options"]]
    p = EV.answer(port, "france", {"space": "toledo"})
    home = D["spaces"]["toledo"]["home"]                                     # the space's home power takes it back
    assert {o["value"] for o in _field_of(p, "home")["options"]} == {home, D["spaces"]["toledo"]["home2"]}
    EV.answer(port, "france", {"home": home})                               # two home powers: the player chooses
    assert _n(port, "toledo", "portugal") == 0 and E.board(port._gv, 1).controller("toledo") == home
    assert _n(port, "toledo", home) == 1


def test_death_of_ferrante():
    gv = _gv(naples=[("bari", 2, "naples.reg.2-1")])
    port = FakeCards(gv)
    _play(port, "TM-034", "spain")
    g = port._gv
    b = E.board(g, 1)
    assert g["naples_dissolved"] and b.controller("bari") == "independent" and _n(port, "bari", "naples") == 0
    assert b.player_of(b.controller("atella")) == "spain" and b.controller("gaeta") == "france"
    assert _n(port, "atella", "aragon") == 4 and _n(port, "l_aquila", "france") == 2
    assert _n(port, "naples", "independent") == 2
    from app.castle.games.tm import diplomacy as DIP, minors as MN
    assert DIP.relation(g, "spain", "france") == "war" and port.removed == ["TM-118"]
    assert MN.problem(g, "naples", "all", None, None, {}, de._tm_board_def()["powers"])


def test_guanches_fight_as_militia_unless_with_bencomo():
    from app.castle.games.tm import battle as B
    gv = _gv(guanche=[("acentejo", 2, "guanche.reg.1")])
    assert B.forces(gv, "acentejo", ["guanche"])["mil"] == 2
    gv["tm_markers"].append({"kind": "leader", "id": "bencomo", "space": "acentejo"})
    assert B.forces(gv, "acentejo", ["guanche"])["reg"] == 2


def test_morisco_uprising():
    gv = _gv()
    _own(gv, "loja", "castile")
    port = FakeHands(gv)
    p = _play(port, "TM-125", "muslim")
    assert port.drawn == [("muslim", "caravan")]
    if p:
        sel = [o["value"] for o in _field_of(p, "reg")["options"]][:2]
        EV.answer(port, "muslim", {"reg": sel, "up": []})
        assert all(_n(port, s, "morisco") == (1 if len(sel) == 2 else 2) for s in sel)


# ── batch 7: trade, Seed of an Empire, reinforcements by CP ─────────────────

def test_mediterranean_trade_control():
    gv = _gv()
    gv["tm_minors"] = {"genoa": {"control": "spain"}}
    port = FakeHands(gv, dice=[6, 6])
    _play(port, "TM-021", "muslim")
    ev = port.logged("tm_event")[0]
    assert ev["trade"]["roller"] == "spain" and ev["trade"]["won"] == 2 and port.drawn[:2] == [("spain", "naval")] * 2
    assert ("muslim", "naval") in port.drawn and port.stolen == [("france", "muslim")]
    port = FakeHands(_gv(), dice=[1, 1])                                         # Genoa inactive: Portugal rolls
    _play(port, "TM-021", "spain")
    assert port.logged("tm_event")[0]["trade"]["roller"] == "portugal" and not port.stolen


def test_trade_rivalry_with_england():
    gv = _gv()
    gv["tm_markers"].append({"kind": "mesta", "space": "avila"})
    port = FakeHands(gv, dice=[6, 5])
    _play(port, "TM-029", "portugal")
    ev = port.logged("tm_event")[0]
    assert ev["trade"]["table"] == "mesta" and ev["trade"]["total"] >= 11 and port.stolen == [("france", "portugal")]


def test_unexpected_reinforcements_budget():
    port = FakeHands(_gv())
    p = _play(port, "TM-096", "france")
    reg = next(o["value"] for o in _field_of(p, "u0")["options"] if o["value"].startswith("reg|paris"))
    cav = next(o["value"] for o in _field_of(p, "u0")["options"] if o["value"].startswith("cav|paris"))
    with pytest.raises(EV.Refused, match="7 CP"):
        EV.answer(port, "france", {"u0": reg, "u1": cav, "u2": reg})                         # 2 + 3 + 2 > 5
    b = _n(port, "paris", "france")
    EV.answer(port, "france", {"u0": reg, "u1": cav})
    assert _n(port, "paris", "france") == b + 2


def test_north_african_aid_and_seed_of_an_empire():
    gv = _gv()
    port = FakeHands(gv)
    p = _play(port, "TM-113", "spain")
    assert p["asks"] == "muslim"
    opt = next((o["value"] for o in _field_of(p, "u0")["options"] if o["value"].startswith("reg|")), None)
    EV.answer(port, "muslim", {"u0": [opt] if opt else []})
    assert port.cps == [("spain", 2)]
    port = FakeHands(_gv())
    port.turn = lambda: 3                       # a Nao only from Turn 3 (16.1)
    p = _play(port, "TM-006", "spain")
    opts = [o["value"] for o in _field_of(p, "u0")["options"]]
    reg = next(v for v in opts if v.startswith("reg|"))
    cav = next(v for v in opts if v.startswith("cav|"))
    mil = next(v for v in opts if v.startswith("mil|"))
    with pytest.raises(EV.Refused):
        EV.answer(port, "spain", {"u0": cav, "u1": cav, "u2": reg, "u3": reg, "u4": reg})
    EV.answer(port, "spain", {"u0": cav, "u1": mil, "u2": reg, "u3": reg, "u4": "nao|built_naos"})
    assert any(m.get("kind") == "nao" and m.get("space") == "built_naos" for m in port._gv["tm_markers"])


def test_sea_dog_war_preparations_canaries():
    gv = _gv()
    gv["tm_markers"].append({"kind": "unit", "space": "turn_track", "ctype": "france.ns", "v": 1})
    port = FakeHands(gv)
    _play(port, "TM-092", "france")
    assert not any(m.get("space") == "turn_track" for m in port._gv["tm_markers"]) and port.cps == [("france", 2)]
    port = FakeHands(_gv())
    assert _play(port, "TM-097", "france") is None and not port.drawn      # its panels play it (War Segment, Spring)
    gv = _gv()
    _own(gv, "lanzarote", "castile")
    port = FakeHands(gv)
    p = _play(port, "TM-101", "spain")
    reg = next(o["value"] for o in _field_of(p, "u0")["options"] if o["value"] == "reg|lanzarote")
    p = EV.answer(port, "spain", {"u0": reg, "u1": reg, "u2": reg})      # Castile's or Aragon's, the player says (26 Dec 2026)
    EV.answer(port, "spain", {f["key"]: "castile" for f in p["form"]["fields"]})
    assert _n(port, "lanzarote", "castile") >= 3 and port.cps == []


def test_alhama_and_ransom():
    gv = _gv(nasrid=[("alhama", 3, "nasrid.inf.1")])
    port = FakeHands(gv)
    _play(port, "TM-100", "spain")
    assert _n(port, "alhama", "nasrid") == 0 and _n(port, "alhama", "castile") == 4 and port._gv["alhama_event"]   # 2 lost, 1 displaced
    gv = _gv()
    gv["tm_markers"].append({"kind": "leader", "id": "louis_xi", "space": "dungeon.spain"})
    port = FakeHands(gv)
    p = _play(port, "TM-087", "portugal")
    p = EV.answer(port, "portugal", {"leaders": ["louis_xi"]})
    assert p["asks"] == "france"
    sid = _opt0(p, "l0")
    EV.answer(port, "france", {"l0": sid})
    assert next(m for m in port._gv["tm_markers"] if m.get("id") == "louis_xi")["space"] == sid and port.cps == [("portugal", 3)]


# ── batch 8: settlements ────────────────────────────────────────────────────

class FakeCols(FakeHands):
    def colony_take(self, name, state, faction, why):
        self._gv["colonies"][name]["resource_id"] = None
        self.journal.append(("colony_take", {"name": name, "state": state, "to": faction}))

    def colony_owner(self, name, owner, refill=True):
        self._gv["colonies"][name]["owner"] = owner
        self.refills = getattr(self, "refills", []) + [refill]


def _cols(gv, explored=()):
    gv["colonies"] = {"cape_verde": {"owner": "spain", "ocean": "ocean_1", "resource_id": 7},
                      "elmina": {"owner": "spain", "ocean": "ocean_1", "resource_id": None},
                      "x2": {"owner": "france", "ocean": "ocean_2", "resource_id": 9}}
    from app.castle.games.tm import weddings as W
    for z in explored:
        gv["tm_markers"].append({"kind": "control", "space": z, "power": W.EXPLORER_POWER["portugal"], "shape": "hex"})
    return gv


def test_settlement_surrenders_and_without_declaration():
    port = FakeCols(_cols(_gv(), explored=("ocean_1",)))
    p = _play(port, "TM-093", "portugal")
    assert {o["value"] for o in _field_of(p, "colony")["options"]} == {"cape_verde", "elmina"}     # zone 2 not explored
    EV.answer(port, "portugal", {"colony": "cape_verde"})
    assert port._gv["colonies"]["cape_verde"]["owner"] == "portugal"
    assert ("colony_take", {"name": "cape_verde", "state": "in_hand", "to": "portugal"}) in port.journal
    port = FakeCols(_cols(_gv()))
    p = _play(port, "TM-098", "portugal")                                             # nothing explored: only the war
    assert [f["key"] for f in p["form"]["fields"]] == ["war"]
    port = FakeCols(_cols(_gv(), explored=("ocean_1",)))
    ids = [x["id"] for x in EV.mv.raw()["settlements"] if x["id"] not in ("cape_verde", "elmina")][:12]
    port._gv["colonies"].update({n: {"owner": "portugal", "ocean": "ocean_8", "resource_id": None} for n in ids})
    p = _play(port, "TM-093", "portugal")
    assert [f["key"] for f in p["form"]["fields"]] == ["colony"]                       # CASTLE counts his 12 counters
    EV.answer(port, "portugal", {"colony": "cape_verde"})                             # no counter left: removed
    assert port._gv["colonies"]["cape_verde"]["owner"] == "none"
    assert ("colony_take", {"name": "cape_verde", "state": "in_hand", "to": "portugal"}) in port.journal
    assert "removed" in port.logged("tm_event")[-1]["note"]


def test_natural_disasters():
    port = FakeCols(_cols(_gv()), dice=[5, 1, 1])
    p = _play(port, "TM-115", "france")
    with pytest.raises(EV.Refused):
        EV.answer(port, "france", {"cols": ["cape_verde", "elmina"]})                   # same zone
    p = EV.answer(port, "france", {"cols": ["cape_verde", "x2"]})
    assert port._gv["colonies"]["cape_verde"]["owner"] == "none" and _vp(port, "france") == ["vp_disaster_1"]
    EV.answer(port, "france", {"cols": ["elmina"]})                                    # one 5: one more
    assert port._gv["colonies"]["elmina"]["owner"] == "none"


def test_settlement_surrenders_for_real(new_game, admin_api, db):
    """Through the database: the resource goes to the taker's hand, the settlement changes owner."""
    from app.castle import models as cm
    from app.castle.games.tm import weddings as W
    from app.castle.games.tm.events_db import EventPort
    g = new_game("tm")
    gid = g["id"]
    ms = copy.deepcopy(D["initial"]) + [{"kind": "control", "space": "ocean_1", "power": W.EXPLORER_POWER["portugal"], "shape": "hex"}]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_markers": ms, "tm_board": True}})
    for i in range(3):
        card = cm.CastleCard(game_type_code="tm", card_natural_id=f"TM-NRZ{i}", name=f"res {i}", deck_type="naval")
        db.add(card)
        db.flush()
        db.add(cm.CastleGameCardInstance(game_id=gid, card_id=card.id, deck_type="naval", state="in_deck", draw_order=i))
    db.commit()
    admin_api("POST", f"/games/{gid}/tm/colonies/cape_verde/owner", json={"owner": "spain"})
    game = db.query(cm.CastleGame).get(gid)
    rid = game.game_variables["colonies"]["cape_verde"]["resource_id"]
    assert rid
    port = EventPort(db, game, 1, "t")
    EV.on_play(port, "TM-093", "Settlement Surrenders", "portugal")
    EV.answer(port, "portugal", {"colony": "cape_verde"})
    db.commit()
    game = db.query(cm.CastleGame).get(gid)
    assert game.game_variables["colonies"]["cape_verde"]["owner"] == "portugal"
    inst = db.query(cm.CastleGameCardInstance).get(rid)
    pl = next(p for p in game.players if p.faction == "portugal")
    assert inst.state == "in_hand" and inst.held_by_player_id == pl.id


# ── batch 9: voyages, Etaples, Albuquerque, diplomacy, raids ────────────────

def test_overseas_voyages_places_the_special_naos():
    from app.castle.games.tm import weddings as W
    gv = _gv()
    gv["tm_markers"].append({"kind": "control", "space": "ocean_1", "power": W.EXPLORER_POWER["spain"], "shape": "hex"})
    gv["tm_markers"].append({"kind": "control", "space": "ocean_2", "power": W.EXPLORER_POWER["portugal"], "shape": "hex"})
    port = FakeHands(gv)
    _play(port, "TM-028", "france")
    where = {m["id"]: m["space"] for m in port._gv["tm_markers"] if m.get("kind") == "nao"}
    assert where["columbus"] == "ocean_1" and where["vasco_da_gama"] == "ocean_2"     # zone 3 unexplored: the nearest explored


def test_columbus_discovers_the_new_world():
    gv = _gv()
    gv["tm_markers"].append({"kind": "nao", "id": "nao_s01", "space": "built_naos"})
    gv["colonies"] = {"hispaniola": {"owner": "none", "ocean": "ocean_7", "resource_id": None}}
    gv["tm_vp"]["store"]["spain"] = [{"type": "vp_voyages_1", "label": "x", "vp": 1}]
    port = FakeCols(gv, dice=[1, 1])
    p = _play(port, "TM-121", "france")
    assert p["asks"] == "spain"
    EV.answer(port, "spain", {"nao": "nao_s01", "spot": "hispaniola"})
    assert _vp(port, "spain") == ["vp_voyages_s"] and port._gv["colonies"]["hispaniola"]["owner"] == "spain"
    assert next(m for m in port._gv["tm_markers"] if m.get("id") == "nao_s01")["space"] == "turn_track"
    # the settlement's own resource goes onto it; the card's "draw a naval resource" is one more for the
    # card's player (the owner's ruling of 4 Dec 2026)
    assert port.cps == [("france", 4)] and port.drawn == [("france", "naval")]
    assert port._gv["tm_founded"]["voyage"] == {"ocean_7": "spain"}
    from app.castle.games.tm import weddings as W
    assert W.explored_by(port._gv, "ocean_7", "spain")


def test_etaples_brings_the_garrison_home():
    gv = _gv()
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("space") != "england_garrison"] + [
        {"kind": "unit", "space": "england_garrison", "ctype": "france.inf.1", "v": 1, "face": "R"},
        {"kind": "leader", "space": "england_garrison", "id": "casanove"}]
    port = FakeHands(gv)
    p = _play(port, "TM-030", "spain")
    assert port._gv["tm_vp"]["flags"]["france"]["etaples"]
    if p:                                                        # several French home ports: France picks one
        assert p["asks"] == "france" and next(m for m in port._gv["tm_markers"] if m.get("ctype") == "france.inf.1"
                                              and m.get("face") == "R" and m.get("space") == "paris")
        where = _field_of(p, "port")["options"][-1]["value"]
        EV.answer(port, "france", {"port": where})
        assert next(m for m in port._gv["tm_markers"] if m.get("id") == "casanove")["space"] == where
    assert not any(m.get("space") == "england_garrison" for m in port._gv["tm_markers"])


def test_diplomatic_movements_and_raids():
    gv = _gv()
    gv["tm_minors"] = {"navarre": {"control": "spain"}}
    port = FakeHands(gv)
    _play(port, "TM-072", "france")
    EV.answer(port, "france", {"minor": "navarre"})
    assert port._gv["tm_minors"]["navarre"]["control"] == "france"
    gv = _gv()                                                             # France's second card: too late
    gv["tm_impulse"] = {"turn": 1, "n": 2, "current": "france", "passes": 0,
                        "log": [{"player": "france", "kind": "ops", "cp": 3}, {"player": "france", "kind": "event", "cp": 0}]}
    port = FakeHands(gv)
    assert _play(port, "TM-072", "france") is None and "not playable" in port.logged("tm_event")[-1]["note"]
    port = FakeHands(gv)
    port.headline_now = False
    assert EV.on_play(port, "TM-072", "Diplomatic Movements", "france", headline=True)   # as a headline it may
    port = FakeHands(_gv())
    assert _play(port, "TM-084", "muslim") is None and not port.stolen      # no Nasrid cavalry in reach
    assert "not playable" in port.logged("tm_event")[-1]["note"]
    gv = _gv()
    gv["tm_markers"].append(EV.unit_marker("nasrid", "cav", "granada"))  # Granada, Loja (Nasrid), Córdoba (Castile)
    assert EV.raids_source(gv, 1) == ("granada", "cordoba")
    port = FakeHands(gv)
    p = _play(port, "TM-084", "muslim")
    assert port.stolen == [("spain", "muslim")]
    if p:
        s = _opt0(p, "space")
        EV.answer(port, "muslim", {"space": s})
        assert E.board(port._gv, 1).controller(s) == "nasrid"


# ── batch 10: the impulse cards ─────────────────────────────────────────────

def _imp(gv, current):
    gv["tm_impulse"] = {"turn": 1, "n": 3, "current": current, "log": [], "passes": 0}
    return gv


def test_holy_inquisition_skips_the_christian_impulse():
    port = FakeHands(_imp(_gv(), "spain"))
    _play(port, "TM-060", "muslim")
    st = port._gv["tm_impulse"]
    assert st["current"] == "france" and st["log"][-1]["kind"] == "skipped" and st["log"][-1]["player"] == "spain"
    port = FakeHands(_imp(_gv(), "muslim"))
    _play(port, "TM-060", "spain")
    assert port._gv["tm_impulse"]["current"] == "muslim"                       # not a Christian player: nothing


def test_strategic_anticipation_adds_an_impulse_before_the_opponent():
    port = FakeHands(_imp(_gv(), "spain"))
    _play(port, "TM-058", "france")
    st = port._gv["tm_impulse"]
    assert st["current"] == "spain" and st["log"][-1] == {"n": 4, "player": "france", "kind": "anticipation",
                                                           "card": "Strategic Anticipation", "cp": 3}


def test_treachery_played_as_an_event_starts_the_assault():
    from tests.test_rules_tm_assault import _besieged
    from tests.test_rules_tm_engagement import _walk
    gv, to = _besieged(n_out=4, n_in=1, impulse=0)
    gv["tm_vp"] = {"store": {p: [] for p in EV.PLAYERS}, "flags": {}}
    port = FakeHands(gv, dice=[1, 1, 1, 1, 1])
    port.impulses = lambda p: 1
    p = _play(port, "TM-095", "portugal")
    assert to in [o["value"] for o in _field_of(p, "space")["options"]]
    EV.answer(port, "portugal", {"space": to})
    st = port._gv["tm_engagement"]
    assert st["kind"] == "assault" and st["battle"]["immediate"] == "TM-095"
    _walk(port, E.state(port._gv), {}, stop=("battle",))
    assert port.logged("tm_assault_result")[0]["success"]


# ── batch 11: Maximilian, Algiers Regency, Boarding and Capture ─────────────

def test_maximilian_reinforces_milan_metz_and_the_wars():
    gv = _gv(independent=[("milan", 3, "independent.reg.2-1"), ("war_burgundy", 2, "independent.reg.2-1")])
    port = FakeHands(gv)
    _play(port, "TM-013", "spain")
    assert _n(port, "milan", "independent") == 8 and _n(port, "metz", "independent") == 4
    assert _n(port, "war_burgundy", "independent") == 7
    assert any(m.get("id") == "maximilian" and m.get("space") == "war_burgundy" for m in port._gv["tm_markers"])
    assert port._gv["maximilian_played"]


def test_algiers_regency_in_the_action_phase():
    gv = _gv()
    gv["tm_markers"].append({"kind": "leader", "id": "kemal_reis", "space": "tunis"})
    port = FakeHands(gv)
    _play(port, "TM-033", "muslim")
    b = E.board(port._gv, 1)
    assert b.controller("algiers") == "north_africa" and _n(port, "algiers", "ottoman") == 4
    assert any(m.get("id") == "barbarossa" and m.get("space") == "algiers" for m in port._gv["tm_markers"])
    assert not any(m.get("id") == "kemal_reis" for m in port._gv["tm_markers"]) and port.cps == [("muslim", 9)]


def test_boarding_a_squadron():
    gv = _gv()
    sea = next(iter(D["seas"]))
    gv["tm_markers"] += [{"kind": "unit", "space": sea, "ctype": "france.ns", "v": 1, "face": "S"},
                         {"kind": "unit", "space": sea, "ctype": "spain.ns", "v": 1, "face": "S"}]
    port = FakeHands(gv)
    p = _play(port, "TM-049", "france")
    t = next(o["value"] for o in _field_of(p, "target")["options"] if o["value"].startswith("ns|"))
    EV.answer(port, "france", {"target": t})
    m = next(m for m in port._gv["tm_markers"] if m.get("boarded"))
    # its own counter with the marker, France's to command (audit, 26 Dec 2026: EV3-20)
    assert (m["ctype"], m["lent_to"], m["boarded"]) == ("spain.ns", "france", "france")


# ── batch 12: the cards that were left ──────────────────────────────────────

def test_armagnac_rebels():
    port = FakeHands(_gv())
    p = _play(port, "TM-068", "spain")
    near = [o["value"] for o in _field_of(p, "spaces")["options"]][:2]
    lv = EV.noble_level(port._gv, "armagnac")
    EV.answer(port, "spain", {"spaces": near, "houses": ["bourbon", "orleans"]})
    assert {m["space"] for m in port._gv["tm_markers"] if m.get("type") == "unrest"} >= {"auch", *near}
    assert EV.noble_level(port._gv, "armagnac") == max(-1, lv - 3)


def test_the_desert_and_the_renaissance():
    inland = next(s for s, x in D["spaces"].items() if x.get("home") == "north_africa" and not x.get("ports"))
    port = FakeHands(_gv(portugal=[(inland, 4, "portugal.inf.1")]))
    _play(port, "TM-071", "spain")
    p = EV.answer(port, "spain", {"option": "formation"})
    EV.answer(port, "spain", {"units": [o["value"] for o in _field_of(p, "units")["options"]][:3]})
    assert _n(port, inland, "portugal") == 1 and port.cps == [("spain", 2)]
    gv = _gv()
    for h in ("bourbon", "orleans", "anjou"):
        while EV.noble_level(gv, h) < 1:
            EV.shift_noble(gv, h, 1)
    port = FakeHands(gv)
    p = _play(port, "TM-080", "spain")
    assert p["asks"] == "france" and port.drawn == [("spain", "main")]
    EV.answer(port, "france", {"shift": "yes", "houses": ["bourbon", "orleans", "anjou"]})
    assert _vp(port, "france") == ["vp_renaissance"] and port.cps == [("spain", 2)]


# ── completing the partials: free wars, the discard pile ────────────────────

class FakePile(FakeHands):
    def __init__(self, gv, pile, dice=()):
        super().__init__(gv, dice=dice)
        self.pile, self.taken = pile, []

    def discard_pile(self, faction):
        return self.pile

    def retrieve(self, i, faction):
        self.taken.append((i, faction))
        return "a card"


def test_free_war_only_where_9_4_allows_it():
    gv = _gv()
    opts = EV.war_targets(gv, 3, "muslim")
    assert opts and all("|" in o["value"] for o in opts)
    from app.castle.games.tm import diplomacy as DIP
    port = FakeHands(gv)
    _play(port, "TM-002", "muslim")
    p = EV.answer(port, "muslim", {"option": "war"})
    v = next((o["value"] for o in _field_of(p, "war")["options"] if not o["value"].endswith("|spain")), None)
    if v:
        EV.answer(port, "muslim", {"war": v})
        by, tgt = v.split("|")
        assert DIP.relation(port._gv, by, tgt) == "war" and port.cps == [("muslim", 4)]
        assert port.logged("tm_dow")[0]["free"] == "Sultanate of Fez"


def test_tanto_monta_retrieves_from_the_discard_pile():
    pile = [{"id": 1, "nid": "TM-117", "name": "The Plague", "mandatory": False, "mine_this_turn": False},
            {"id": 2, "nid": "TM-085", "name": "Peasant Revolts", "mandatory": False, "mine_this_turn": False},
            {"id": 3, "nid": "TM-014", "name": "Master of the Atlantic", "mandatory": True, "mine_this_turn": False},
            {"id": 4, "nid": "TM-070", "name": "Consolidation", "mandatory": False, "mine_this_turn": True}]
    port = FakePile(_gv(), pile)
    _play(port, "TM-005", "spain")
    p = EV.answer(port, "spain", {"option": "retrieve"})
    assert [o["value"] for o in _field_of(p, "card")["options"]] == ["2"]
    EV.answer(port, "spain", {"card": "2"})
    assert port.taken == [(2, "spain")]
    gv = _gv()
    gv["rulers"] = {"spain": "ferdinand_ii"}
    gv["tm_markers"].append({"kind": "leader", "id": "ferdinand", "space": "avila"})
    port = FakePile(gv, pile)
    p = _play(port, "TM-005", "spain")
    assert [o["value"] for o in _field_of(p, "option")["options"]] == ["move"]               # Isabella dead
    port._gv["tm_event"]["form"]["fields"][0]["options"].append({"value": "retrieve", "label": "a form of before"})
    assert EV.answer(port, "spain", {"option": "retrieve"}) is None and not port.taken


def test_armagnac_offers_france_the_war_on_spain():
    port = FakeHands(_gv())
    p = _play(port, "TM-068", "spain")
    near = [o["value"] for o in _field_of(p, "spaces")["options"]][:2]
    p = EV.answer(port, "spain", {"spaces": near, "houses": ["bourbon", "orleans"]})
    if p:
        assert p["asks"] == "france" and all(o["value"].split("|")[1] in ("spain", "castile", "aragon") for o in _field_of(p, "war")["options"])
        EV.answer(port, "france", {"war": []})


def test_displacement_to_the_nearest_fortified_space_of_the_power():
    port = FakeHands(_gv(north_africa=[("oran", 2, "north_africa.inf.1")]))
    port._gv["rulers"] = {"spain": "cardinal_cisneros"}
    _play(port, "TM-037", "spain")
    assert _n(port, "oran", "north_africa") == 0                               # displaced before the Orders arrive
    moved = [u for u in port.logged("tm_event")[0]["units"] if u.startswith("displaced")]
    assert moved and "nowhere" not in moved[0]
    name = moved[0].rsplit(" to ", 1)[1]
    to = next(s for s, x in D["spaces"].items() if x.get("name") == name)
    b = E.board(port._gv, 1)
    assert b.player_of(b.controller(to)) == "muslim" and E.fortified(port._gv, to)


def test_borgia_leaves_at_the_end_of_the_turn(new_game, admin_api, db):
    from app.castle import models as cm
    g = new_game("tm")
    gid = g["id"]
    ms = copy.deepcopy(D["initial"]) + [{"kind": "leader", "id": "borgia", "space": "naples"}]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_markers": ms, "tm_board": True}})
    game = db.query(cm.CastleGame).get(gid)
    de._tm_borgia_leaves(db, game, 2, 1, "t")
    db.commit()
    ms = admin_api("GET", f"/games/{gid}").json()["game_variables"]["tm_markers"]
    assert not any(m.get("id") == "borgia" for m in ms)


# ── 9.4 step 4 after a free declaration of war on a minor (TM-124, TM-079) ────

def _venice_spaces():
    return {s for s, sp in de._tm_board_def()["spaces"].items() if sp.get("home") == "venice"}


def test_the_prince_on_a_minor_rolls_its_status_and_the_winner_intervenes():
    """Spain declares on Venice: France (2) and the Muslim (1) roll, Spain does not; the winner
    makes Venice its ally, at war with Spain, and Venice's spaces pass to it."""
    from app.castle.games.tm import diplomacy as DIP
    from app.castle.games.tm import minors as MN
    port = FakeEv(_gv(), dice=[3, 5])                   # France 3+2=5, the Muslim 5+1=6
    _play(port, "TM-124", "spain")
    p = EV.answer(port, "spain", {"minor": ["genoa"], "war": ["spain|venice"]})
    assert p["asks"] == "muslim" and p["data"]["step"] == "intervene"
    r = port.logged("tm_minor_dow_resolved")[0]
    assert [x["faction"] for x in r["rolls"]] == ["france", "muslim"] and r["winner"] == "muslim"
    p = EV.answer(port, "muslim", {"choice": ["intervene"]})             # the war first, then the influence (26 Dec 2026)
    assert p["asks"] == "spain" and EV.answer(port, "spain", {"minor": ["genoa"]}) is None
    gv = port._gv
    st = MN.minor_state(gv, "venice", de._tm_board_def()["powers"])
    assert st["control"] == "north_africa" and st["resolved"] and "spain" in st["banned"]
    # 21.2 step 5: no At War marker stays in the column of a minor with an ally; the war is its ally's
    assert DIP.relation(gv, "spain", "venice") is None and DIP.relation(gv, "north_africa", "spain") == "war"
    b = E.board(gv, 1)
    assert all(b.controller(s) == "north_africa" for s in _venice_spaces() if s in port.logged("tm_minor_intervention")[0]["spaces"]
               or de._tm_board_def()["spaces"][s]["name"] in port.logged("tm_minor_intervention")[0]["spaces"])
    assert port.logged("tm_minor_intervention")[0]["spaces"]
    assert port.cps == [("spain", 3)]


def test_a_tie_goes_to_the_higher_on_the_list():
    port = FakeEv(_gv(), dice=[4, 5])                   # France 4+2=6, the Muslim 5+1=6: France is listed first
    _play(port, "TM-124", "spain")
    p = EV.answer(port, "spain", {"minor": ["genoa"], "war": ["spain|venice"]})
    assert p["asks"] == "france"


def test_holy_war_on_a_minor_and_isolation():
    """The Muslim on Naples: Spain (3) and Portugal (1) roll; Portugal wins and leaves it alone."""
    from app.castle.games.tm import minors as MN
    port = FakeEv(_gv(), dice=[1, 6])                   # Spain 1+3=4, Portugal 6+1=7
    _play(port, "TM-079", "muslim")
    p = EV.answer(port, "muslim", {"war": ["north_africa|naples"]})
    assert p["asks"] == "portugal"
    with pytest.raises(EV.Refused):
        EV.answer(port, "spain", {"choice": ["intervene"]})          # not Spain's to answer
    EV.answer(port, "portugal", {"choice": ["isolate"]})
    st = MN.minor_state(port._gv, "naples", de._tm_board_def()["powers"])
    assert st["control"] is None and st["resolved"]
    assert port.logged("tm_minor_intervention")[0]["intervene"] is False


def test_a_war_on_a_major_asks_nothing_more():
    port = FakeEv(_gv())
    _play(port, "TM-124", "spain")
    opts = [o["value"] for o in next(f for f in port._gv["tm_event"]["form"]["fields"] if f["key"] == "war")["options"]]
    major = next((v for v in opts if v.split("|")[1] not in EV.DIP.MINORS), None)
    if major is None:
        pytest.skip("no major Spain may declare war on in this board")
    p = EV.answer(port, "spain", {"war": [major]})
    assert p["asks"] == "spain" and EV.answer(port, "spain", {"minor": ["genoa"]}) is None
    assert not port.logged("tm_minor_dow_resolved")



# ── the five Popes: 21.7's succession completed ─────────────────────────────

def _papal_strength(port):
    homes = set(EV._papal_spaces())
    return sum(int(m.get("v") or 1) for m in port._gv["tm_markers"] if m.get("space") in homes and m.get("ctype") == "papacy.reg.2-1")


def test_succession_displaces_christians_rewards_the_return_of_rome_and_restores_the_papal_force():
    from app.castle.games.tm import diplomacy as DIP
    gv = _gv(castile=[("rome", 2, "castile.inf.1")])
    _own(gv, "rome", "spain")
    DIP._set_relation(gv, "spain", "papacy", "war")
    port = FakeEv(gv, dice=[1, 1, 1, 6])                                       # the Muslim wins the check
    _play(port, "TM-027", "portugal")
    ev = port.logged("tm_event")[0]
    assert ev["displaced"] and not any(m.get("space") == "rome" and m.get("ctype") == "castile.inf.1" for m in port._gv["tm_markers"])
    assert ev["papal_vp"] == {"spain": 1} and ev["wars_ended"] == ["spain"]
    assert DIP.relation(port._gv, "spain", "papacy") is None
    assert [x["type"] for x in port._gv["tm_vp"]["store"]["spain"]] == ["vp_papal_return"]
    assert _papal_strength(port) == 5 and any(m.get("ctype") == "papacy.ns" and m.get("space") == "rome" for m in port._gv["tm_markers"])
    assert E.board(port._gv, 1).controller("rome") == "papacy"
    # once a game: Spain at war again, holding Rome again, gets nothing the second time
    gv2 = port._gv
    gv2.pop("tm_event", None)
    _own(gv2, "rome", "spain")
    DIP._set_relation(gv2, "spain", "papacy", "war")
    port2 = FakeEv(gv2, dice=[1, 1, 1, 6])
    _play(port2, "TM-015", "portugal")
    assert port2.logged("tm_event")[0]["papal_vp"] == {}


def test_a_christian_winner_allied_with_a_muslim_power_keeps_the_papacy_inactive():
    from app.castle.games.tm import diplomacy as DIP
    gv = _gv()
    DIP._set_relation(gv, "spain", "north_africa", "allied")
    port = FakeEv(gv, dice=[6, 1, 1, 1])                                       # Spain 6 + Innocent VIII's 3
    _play(port, "TM-027", "portugal")
    j = port.logged("tm_minor_resolved")[0]
    assert j["winner"] == "spain" and j["muslim_ally"] and port._gv.get("papacy_ally") in (None, "none")
    assert port.drawn == [("spain", "main")]                                   # the winner's benefits stand


def test_alexander_vi_takes_borgia_to_rome_for_the_papacys_new_ally():
    gv = _gv()
    gv["tm_markers"] += [{"kind": "leader", "id": "borgia", "space": "florence"},
                         {"kind": "unit", "space": "florence", "ctype": "papacy.reg.2-1", "v": 1}]
    gv["tm_borgia_by"] = "france"
    port = FakeEv(gv, dice=[6, 1, 1, 1])                                       # Spain 6 + 1: the Papacy is Spain's
    _play(port, "TM-032", "portugal")
    assert port._gv["papacy_ally"] == "spain" and port._gv["tm_borgia_by"] == "spain"
    assert any(m.get("id") == "borgia" and m.get("space") == "rome" for m in port._gv["tm_markers"])
    assert not any(m.get("space") == "florence" and m.get("ctype") == "papacy.reg.2-1" for m in port._gv["tm_markers"])


def test_alexander_vi_won_by_the_muslim_leaves_borgia_where_he_is():
    gv = _gv()
    gv["tm_markers"].append({"kind": "leader", "id": "borgia", "space": "florence"})
    gv["tm_borgia_by"] = "france"
    port = FakeEv(gv, dice=[1, 1, 1, 6])
    _play(port, "TM-032", "portugal")
    assert any(m.get("id") == "borgia" and m.get("space") == "florence" for m in port._gv["tm_markers"])
    assert port._gv["tm_borgia_by"] == "france"


def test_roman_curia_check_won_gives_two_influence_moves():
    port = FakeEv(_gv(), dice=[6, 1, 1, 1])                 # Spain wins the check
    _play(port, "TM-089", "spain")
    p = EV.answer(port, "spain", {"option": "infl", "check": "yes"})
    assert p and p["nid"] == "TM-089" and p["data"]["step"] == "moves" and EV.asks(p) == "spain"
    before = _infl(port, "venice", "spain")
    EV.answer(port, "spain", {"m1": "venice|spain|1", "m2": []})
    assert _infl(port, "venice", "spain") == before + 1
    assert EV.pending(port._gv) is None


def test_the_winter_forces_algiers_cisneros_and_isabellas_death():
    """18.1: forced in the Winter, these do what the card says (no card drawn, no impulse)."""
    assert {"TM-033", "TM-037", "TM-038"} <= EV.FORCED_EVENTS
    port = FakeEv(_gv())
    EV.forced(port, "TM-033", "Algiers Regency")
    gv = port._gv
    assert gv.get("algiers_regency")
    assert sum(int(m.get("v") or 1) for m in gv["tm_markers"] if m.get("space") == "algiers"
               and m.get("ctype") == "ottoman.reg.1") >= 4
    assert any(m.get("kind") == "leader" and m.get("id") == "barbarossa" for m in gv["tm_markers"])
    gv = _gv()
    gv["rulers"] = {"spain": "cardinal_cisneros"}
    port = FakeEv(gv)
    EV.forced(port, "TM-037", "Cardinal Cisneros Regent")
    assert port._gv.get("cisneros_regent")
    assert sum(1 for m in port._gv["tm_markers"] if m.get("space") == "oran" and m.get("ctype") == "castile.order.1")


def test_court_intrigue_in_two_steps_shows_only_what_fits():
    port = FakeEv(_gv())
    p = _play(port, "TM-077", "spain")
    assert [f["key"] for f in p["form"]["fields"]] == ["mode"]
    p = EV.answer(port, "spain", {"mode": "five"})
    f = p["form"]["fields"][0]
    assert f["key"] == "houses" and f["min"] == f["max"] == 5
    with pytest.raises(EV.Refused):
        EV.answer(port, "spain", {"houses": ["bourbon", "orleans"]})
    lv = _level(port, "orleans")
    assert EV.answer(port, "spain", {"houses": [o["value"] for o in f["options"][:5]]}) is None
    assert port.cps == [("spain", 2)]


def test_the_plague_offers_only_the_road_neighbours_of_the_first():
    port = FakeEv(_gv())
    p = _play(port, "TM-117")
    assert [f["key"] for f in p["form"]["fields"]] == ["first"]
    p = EV.answer(port, "france", {"first": "toledo"})
    f = p["form"]["fields"][0]
    road = set(E.neighbours("toledo", passes=False))
    assert f["min"] == f["max"] == 2 and {o["value"] for o in f["options"]} <= road
    EV.answer(port, "france", {"next": [o["value"] for o in f["options"][:2]]})
    assert len([m for m in port._gv["tm_markers"] if m.get("type") == "plague"]) == 3


def test_no_nao_for_castile_before_turn_3():
    # 16.1, Franck's report of 14 Dec 2026: Seed of an Empire offered Castile a Nao on Turn 1
    port = FakeEv(_gv())
    p = _play(port, "TM-006", "spain")
    if p and p.get("form"):
        vals = {o["value"] for f in p["form"]["fields"] for o in f["options"]}
        assert "nao|built_naos" not in vals
    p = _play(FakeEv(_gv()), "TM-096", "spain")
    if p and p.get("form"):
        assert "nao|built_naos" not in {o["value"] for f in p["form"]["fields"] for o in f["options"]}


def test_joanna_each_six_offers_only_its_own_space():
    """The audit (14 Dec 2026): with several 6s every field listed every space, and
    a unit chosen for another space was refused: the event waited for ever."""
    gv = _gv(beltranejos=[("toro", 1, "beltranejos.inf.1"), ("burgos", 1, "beltranejos.inf.1"), ("toledo", 1, "beltranejos.inf.1")])
    port = FakeHands(gv, dice=[6] * 20)
    _play(port, "TM-004", "portugal")
    EV.answer(port, "portugal", {"option": "a"})
    p = EV.answer(port, "portugal", {"group": "a"})
    six = p["data"]["six"]
    assert len(six) >= 2
    for i, s in enumerate(six):
        vals = [o["value"] for o in _field_of(p, f"u{i}")["options"]]
        assert vals == [f"reg|{s}", f"cav|{s}"], vals
    EV.answer(port, "portugal", {f"u{i}": [f"cav|{s}"] for i, s in enumerate(six)})
    assert not EV.pending(port._gv)


def test_an_event_that_takes_a_port_sends_out_the_ships_inside():
    """12.2 for events: TM-037 took Béjaïa from North Africa with its squadron still in
    the port (the audit of 17 Dec 2026). The event's save sends it to a Sea Zone."""
    from types import SimpleNamespace
    from app.castle.games.tm.events_db import EventPort
    gv = _board()
    gv["tm_markers"].append({"kind": "unit", "space": "bejaia", "ctype": "north_africa.ns", "v": 1, "face": "S"})
    gv["rulers"] = {"spain": "ferdinand_ii"}
    port = EventPort.__new__(EventPort)
    port.game = SimpleNamespace(game_variables=gv, current_turn=3)
    port._ports_before = port._port_control(gv)
    assert port._ports_before["bejaia"] == "north_africa"
    g2 = copy.deepcopy(gv)
    de._tm_set_control(g2["tm_markers"], de._tm_board_def(), "bejaia", "castile")
    from app.castle.games.tm import diplomacy as DIP
    DIP._set_relation(g2, "spain", "north_africa", "war")
    g3, gone = port._ports_taken(g2)
    assert gone and gone[0]["power"] == "north_africa"
    left = [m for m in g3["tm_markers"] if m.get("kind") == "unit" and m.get("space") == "bejaia" and m.get("ctype") == "north_africa.ns"]
    assert not left or g3.get("tm_port_retreats")       # out to a Sea Zone, or its owner chooses which


def test_a_foreign_war_asks_its_power_for_the_units_and_leader_off_the_map():
    """The French player's report of 17 Dec 2026 (20.9 and the printed card): War in Brittany,
    played by Portugal, asks France for 5 to 8 units and a leader if desired, from any space
    not under siege; they go onto the card."""
    gv = _gv(france=[("paris", 4, "france.inf.1"), ("lyon", 3, "france.inf.1"), ("dijon", 2, "france.inf.1")])
    gv["tm_markers"].append({"kind": "leader", "space": "lyon", "id": "tremoille"})
    gv["tm_sieges"] = {"dijon": {"defender": "france", "attacker": "spain"}}
    port = FakeEv(gv)
    p = _play(port, "TM-017", "portugal")
    assert p and p["asks"] == "france" and p["data"]["box"] == "war_brittany"
    f = EV._field(p, "units")
    assert (f["min"], f["max"]) == (5, 7) and not any(o["value"].startswith("dijon|") for o in f["options"])
    assert [o["value"] for o in EV._field(p, "leader")["options"]] == ["lyon|tremoille"]
    with pytest.raises(EV.Refused):
        EV.answer(port, "portugal", {"units": [o["value"] for o in f["options"][:5]]})     # France answers
    with pytest.raises(EV.Refused):
        EV.answer(port, "france", {"units": [o["value"] for o in f["options"][:4]]})       # fewer than 5
    pick = [o["value"] for o in f["options"] if o["value"].startswith("paris|")] + \
           [o["value"] for o in f["options"] if o["value"].startswith("lyon|")][:2]
    assert EV.answer(port, "france", {"units": pick, "leader": ["lyon|tremoille"]}) is None
    on = lambda sid: sum(m["v"] for m in port._gv["tm_markers"] if m.get("space") == sid and m.get("kind") == "unit"
                         and m["ctype"].startswith("france"))
    assert (on("war_brittany"), on("paris"), on("lyon"), on("dijon")) == (6, 0, 1, 2)
    assert any(m.get("id") == "tremoille" and m["space"] == "war_brittany" for m in port._gv["tm_markers"])
    assert not EV.fw_deploy_due(port._gv, "war_brittany")


def test_a_war_begun_without_its_deployment_offers_it_once():
    """A game whose War in Brittany began before CASTLE asked (17 Dec 2026): France may send its
    units afterwards, once; with French units already on the card (Burgundy's set-up), never."""
    gv = _gv(france=[("paris", 6, "france.inf.1")])
    gv["tm_markers"] += [{"kind": "unit", "space": "war_brittany", "ctype": "independent.reg.2-1", "v": 5}]
    port = FakeEv(gv)
    assert EV.fw_deploy_due(port._gv, "war_brittany")
    p = EV.fw_deploy_late(port, "war_brittany", "france")
    assert p["asks"] == "france" and EV._field(p, "units")["min"] == 5
    EV.answer(port, "france", {"units": [o["value"] for o in EV._field(p, "units")["options"][:5]]})
    assert not EV.fw_deploy_due(port._gv, "war_brittany")
    with pytest.raises(EV.Refused):
        EV.fw_deploy_late(port, "war_brittany", "france")
    gv = _gv(france=[("paris", 6, "france.inf.1"), ("war_burgundy", 2, "france.inf.1")])
    gv["tm_markers"] += [{"kind": "unit", "space": "war_burgundy", "ctype": "independent.reg.2-1", "v": 7}]
    assert not EV.fw_deploy_due(gv, "war_burgundy")
