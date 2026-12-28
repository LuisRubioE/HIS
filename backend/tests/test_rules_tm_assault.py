"""TM assault (castle/games/tm/assault.py; Phase 2, PR 4b step 2; the printed
rulebook 15.1, 12.1, 12.5 and the card texts). Each requirement on its own,
then the sequence, on the real map with fixed dice."""
import pytest

from app.castle.games.tm import assault as A
from app.castle.games.tm import engagement as E
from app.castle.games.tm import sieges as SG
from tests.test_rules_tm_engagement import D, Fake, _board, _find, _walk


def _besieged(n_out=4, n_in=1, impulse=0, turn=1, kind="fortified", **extra):
    frm, to, side, other = _find(kind)
    gv = _board(portugal=[(to, n_out, None)], castile=[(to, n_in, None)] if n_in else [], **extra)
    gv = SG.record(gv, to, "portugal", ["portugal"], "spain" if n_in else None, ["castile"] if n_in else [], turn, impulse)
    return gv, to


def _req(gv, sid, impulse=1, turn=1, picks=None):
    picks = picks if picks is not None else E.picks_of(gv, sid, ["portugal"])
    return {r["code"]: r for r in A.requirements(gv, turn, sid, "portugal", ["portugal"], picks, impulse)}


def test_without_a_siege_by_this_power_there_is_no_assault():
    gv, to = _besieged()
    gv["tm_sieges"] = {}
    r = _req(gv, to)
    assert not r["siege"]["ok"] and r["siege"]["refuse"]


def test_not_in_the_impulse_the_siege_began():
    gv, to = _besieged(impulse=2)
    assert not _req(gv, to, impulse=2)["previous"]["ok"]           # no card played since
    assert _req(gv, to, impulse=3)["previous"]["ok"]
    assert _req(gv, to, impulse=0, turn=2)["previous"]["ok"]        # a new turn


def test_one_assault_per_space_per_impulse():
    gv, to = _besieged()
    gv["tm_sieges"][to].update(assaults=[3], assault_turn=1)
    assert not _req(gv, to, impulse=3)["once"]["ok"] and _req(gv, to, impulse=4)["once"]["ok"]


def test_the_naval_blockade_corsairs_ignored():
    for sid, s in sorted(D["spaces"].items()):
        if s.get("type") in ("fortified", "key") and s.get("ports") and sid != "algiers":   # 20.2: Algiers cannot be controlled before the Regency
            break
    gv = _board(portugal=[(sid, 3, None)])
    from app.castle import deck_engine as de
    de._tm_set_control(gv["tm_markers"], de._tm_board_def(), sid, "castile")
    gv = SG.record(gv, sid, "portugal", ["portugal"], None, [], 1, 0)
    zone = s["ports"][0]
    assert _req(gv, sid)["blockade"]["ok"]
    gv["tm_markers"].append({"kind": "unit", "space": zone, "ctype": "spain.ns", "v": 1, "face": "C"})   # a corsair
    assert _req(gv, sid)["blockade"]["ok"]
    gv["tm_markers"].append({"kind": "unit", "space": zone, "ctype": "spain.ns", "v": 1, "face": "S"})
    assert not _req(gv, sid)["blockade"]["ok"]


def test_the_gulf_blockades_seville_only_with_jerez():
    """16.8: "to meet naval blockade requirements from the Gulf of Cadiz the attacker must also
    control Jerez (or be allied to a power that is granting access)" (the audit's BATTLE-23)."""
    from app.castle import deck_engine as de
    ship = lambda sid, pw: {"kind": "unit", "space": sid, "ctype": f"{pw}.ns", "v": 1, "face": "S"}

    def port(jerez, **gv_extra):
        gv = _board(portugal=[("seville", 3, None)], castile=[("seville", 1, None)])
        gv["tm_markers"] = [m for m in gv["tm_markers"] if not str(m.get("ctype") or "").endswith((".ns", ".nsw"))] \
            + [ship("seville", "spain"), ship("cadiz", "portugal"), ship("cadiz", "portugal")]
        de._tm_set_control(gv["tm_markers"], de._tm_board_def(), "seville", "castile")
        de._tm_set_control(gv["tm_markers"], de._tm_board_def(), "jerez", jerez)
        gv.update(gv_extra)
        gv = SG.record(gv, "seville", "portugal", ["portugal"], "spain", ["castile"], 1, 0)
        return _req(gv, "seville")["blockade_port"]
    assert port("portugal")["ok"]
    assert E.friendly(_board(), "portugal", "france")
    shut = port("france")
    assert not shut["ok"] and shut["hard"] and "Jerez" in shut["text"]
    yes = {"tm_passage": {"turn": 1, "requests": [{"id": 1, "asker": "portugal", "passage": "jerez", "holders": ["france"],
                                                   "answers": {"france": True}, "status": "granted"}]}}
    assert port("france", **yes)["ok"]                      # Portugal's ally in 1470, and it lets it through
    assert port("nasrid", **yes)["ok"]                      # whoever holds Jerez may say yes (28 Dec 2026)
    assert not port("nasrid")["ok"]


def test_a_single_formation():
    gv, to = _besieged(n_out=6)
    assert not _req(gv, to)["formation"]["ok"]                        # no leader: at most 4
    assert _req(gv, to, picks=[{"cls": "portugal|inf|R", "n": 4}])["formation"]["ok"]


def test_the_line_of_communication():
    gv, to = _besieged()
    # cut every way in: every neighbour of the space in unrest
    cut = _board(portugal=[(to, 4, None)], castile=[(to, 1, None)])
    cut = SG.record(cut, to, "portugal", ["portugal"], "spain", ["castile"], 1, 0)
    for s in E.neighbours(to):
        cut["tm_markers"].append({"kind": "status", "space": s, "type": "unrest"})
    assert not A.has_loc(cut, 1, ["portugal"], to)
    # a Portuguese home key next to it gives one
    from app.castle import deck_engine as de
    lis = next(s for s, x in D["spaces"].items() if x.get("home") == "portugal" and x.get("type") == "key")
    assert A.has_loc(_board(), 1, ["portugal"], lis)


def test_the_dice_with_and_without_defenders():
    f = {"reg": 3, "mil": 2, "cav": 4, "art": 1, "br": 1, "leaders": []}
    assert A.attacker_dice(f, True, []) == 3 + 1 + 1                  # ceil(5/2) + artillery + leader; cavalry ignored
    assert A.attacker_dice(f, False, []) == 5 + 2 + 1                 # all the infantry + 2 per artillery
    assert A.attacker_dice(f, True, ["TM-042"]) == 5 + 2              # Arquebusiers
    n, src = A.defender_dice({"reg": 2, "mil": 1, "cav": 1, "art": 0, "br": 0, "leaders": []}, [])
    assert (n, src) == (3 + 1, 2 + 1)                                 # infantry + 1; 4s from regulars and the defender die
    n, src = A.defender_dice({"reg": 2, "mil": 1, "cav": 0, "art": 0, "br": 0, "leaders": []}, ["TM-044"])
    assert n == 4 + 3                                                 # Fierce Defense: one more per unit contributing


def _start(gv, to, dice, hands=None):
    port = Fake(gv, dice=dice, hands=hands or {})
    port.impulses = lambda p: 1
    st = A.start(port, to, E.picks_of(gv, to, ["portugal"]), "portugal")
    return port, st


def test_a_successful_assault_takes_the_space_and_captures_the_leaders_inside():
    gv, to = _besieged(n_out=4, n_in=1)
    lid = next(i for i, l in D["leaders"].items() if l.get("power") == "castile" and not l.get("naval") and i not in A.SPECIAL_LEADERS)
    gv["tm_markers"].append({"kind": "leader", "space": to, "id": lid})
    br = int(D["leaders"][lid].get("battle") or 0)
    port, st = _start(gv, to, dice=[6, 6] + [1] * (1 + br + 1))       # attacker ceil(4/2)=2 dice: 2 hits
    st = _walk(port, st, {}, stop=("battle",))
    res = port.logged("tm_assault_result")[0]
    assert res["success"] and res["control"] == "Portugal"
    assert E.board(port._gv, 1).controller(to) == "portugal"
    assert next(m for m in port._gv["tm_markers"] if m.get("id") == lid)["space"] == "dungeon.portugal"
    assert st["step"] == "done"


def test_a_failed_assault_keeps_the_siege():
    gv, to = _besieged(n_out=4, n_in=1)
    port, st = _start(gv, to, dice=[1, 1] + [1, 1])
    st = _walk(port, st, {}, stop=("battle",))
    assert not port.logged("tm_assault_result")[0]["success"] and E.board(port._gv, 1).controller(to) == "castile"
    assert to in port._gv["tm_sieges"]


def test_torrential_rains_prohibits_it():
    gv, to = _besieged()
    port, st = _start(gv, to, dice=[], hands={"spain": ["TM-059"]})
    st = E.answer(port, "spain", "card", {"nid": "TM-059"})
    assert st["step"] == "done" and not port.logged("tm_assault_roll")


def test_master_of_siege_artillery_adds_dice_hitting_on_three():
    gv, to = _besieged(n_out=4, n_in=2)
    port, st = _start(gv, to, dice=[1, 1] + [1, 1, 1] + [3, 4, 1], hands={"france": ["TM-052"]})
    st = _walk(port, st, {"a_after": lambda s: ("card", {"nid": "TM-052"}) if s["waiting"][0] == "france" else ("pass", {})},
               stop=("battle",))
    assert port.logged("tm_assault_siege_master")[0]["added"] == 2


def test_the_route(new_game, admin_api, player_api, db):
    import copy
    from app.castle import models as cm
    from tests.conftest import FACTIONS, tm_headlines_over
    gv, to = _besieged(n_out=3, n_in=0, impulse=0)
    gv["tm_markers"] = copy.deepcopy(D["initial"]) + [m for m in gv["tm_markers"] if m.get("kind") == "unit"]
    g = new_game("tm")
    gid = g["id"]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {k: v for k, v in gv.items() if k != "tm_window_cfg"}})
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_rules": {"engagement": True, "enforce": False}}})   # not about enforcement
    portugal = player_api(f"p{FACTIONS['tm'].index('portugal') + 1}")
    r = portugal("POST", f"/games/{gid}/tm/assault", json={"space": to, "picks": [{"cls": "portugal|inf|R", "n": 3}]},
                 params={"faction": "portugal"}).json()
    start = db.query(cm.CastleActionLog).filter_by(game_id=gid, action_type="tm_assault_start").one().action_data
    assert any("same impulse" in w for w in start["warnings"])          # siege laid this impulse: a warning, not a refusal
    spain = player_api(f"p{FACTIONS['tm'].index('spain') + 1}")
    wrong = spain("POST", f"/games/{gid}/tm/assault", json={"space": to, "picks": [{"cls": "portugal|inf|R", "n": 3}]},
                  params={"faction": "spain"}, ok=False)
    assert wrong.status_code in (403, 409)


def test_a_line_of_communication_by_sea_needs_a_friendly_ship():
    from app.castle import deck_engine as de
    base = _board()
    b = E.board(base, 1)
    pick = None
    for t, s in sorted(D["spaces"].items()):
        if s.get("type") not in ("fortified", "key") or b.controller(t) != "castile" or not s.get("ports"):
            continue
        for z in s["ports"]:
            ports = [p for p, x in D["spaces"].items() if z in (x.get("ports") or []) and b.controller(p) == "portugal"
                     and x.get("home") == "portugal" and x.get("type") in ("key", "fortified", "strategic")]
            if ports:
                pick = (t, z)
                break
        if pick:
            break
    assert pick, "no such place"
    t, z = pick
    gv = _board()
    for s in E.neighbours(t):
        gv["tm_markers"].append({"kind": "status", "space": s, "type": "unrest"})
    # (a Portuguese home port on the same Sea Zone may itself be next to the target: then it is in unrest too)
    assert not A.has_loc(gv, 1, ["portugal"], t)                    # cut by land, no ship at sea
    gv["tm_markers"].append({"kind": "unit", "space": z, "ctype": "portugal.ns", "v": 1, "face": "S"})
    assert A.has_loc(gv, 1, ["portugal"], t)


def test_enemy_units_on_the_path_cut_it():
    base = _board()
    b = E.board(base, 1)
    pick = None
    for x, sp in sorted(D["spaces"].items()):
        if b.controller(x) != "castile":
            continue
        # every friendly way in: Portugal's spaces and its allies' (the Beltranejos): 12.1
        ways = [y for y in E.neighbours(x) if b.controller(y) == "portugal" or E.friendly(base, "portugal", b.controller(y))]
        if ways and A.has_loc(base, 1, ["portugal"], x):
            pick = (x, ways)
            break
    assert pick, "no such place"
    x, ways = pick
    gv = _board()
    for y in ways:                                    # enemies in every friendly space next to it
        gv["tm_markers"].append({"kind": "unit", "space": y, "ctype": "castile.inf.1", "v": 1, "face": "R"})
    assert not A.has_loc(gv, 1, ["portugal"], x)


# ── immediate assaults: Master of Siege Artillery (second option), Sabotaged Port Entrance ──

def _immediate(gv, to, by, card, dice, hands, picks=None, impulse=1):
    port = Fake(gv, dice=dice, hands=hands)
    port.impulses = lambda p: impulse
    st = A.start(port, to, picks if picks is not None else [], by, card=card)
    return port, st


def _port_siege(n_out=3, n_in=1):
    for sid, s in sorted(D["spaces"].items()):
        if s.get("type") == "fortified" and s.get("ports"):
            break
    gv = _board(portugal=[(sid, n_out, None)], castile=[(sid, n_in, None)] if n_in else [])
    from app.castle import deck_engine as de
    de._tm_set_control(gv["tm_markers"], de._tm_board_def(), sid, "castile")
    gv = SG.record(gv, sid, "portugal", ["portugal"], "spain" if n_in else None, ["castile"] if n_in else [], 1, 1)
    return gv, sid, s["ports"][0]


def test_master_of_siege_artillery_allows_an_assault_in_the_impulse_of_the_siege_with_one_more_die():
    gv, to = _besieged(n_out=4, n_in=1, impulse=1)
    port, st = _immediate(gv, to, "portugal", "TM-052", dice=[1, 1, 1] + [1, 1], hands={"portugal": ["TM-052"]})
    start = port.logged("tm_assault_start")[0]
    assert not any("same impulse" in w for w in start["warnings"])            # waived by the card
    assert start["card"] == "TM-052" and start["waived"] and port.hands["portugal"] == []
    st = _walk(port, st, {}, stop=("battle",))
    assert len(port.logged("tm_assault_roll")[0]["attacker"]["dice"]) == 2 + 1   # ceil(4/2) and the card's die


def test_the_card_may_be_played_by_another_player_for_the_besieger():
    gv, to = _besieged(n_out=4, n_in=1, impulse=1)
    port, st = _immediate(gv, to, "france", "TM-052", dice=[1, 1, 1] + [1, 1], hands={"france": ["TM-052"]})
    start = port.logged("tm_assault_start")[0]
    assert start["player"] == "portugal" and start["by"] == "france"
    assert st["battle"]["att"]["player"] == "portugal" and port.hands["france"] == []
    assert "TM-052" not in port.hands.get("portugal", [])


def test_master_of_siege_artillery_on_an_older_siege_only_warns():
    gv, to = _besieged(n_out=4, n_in=1, impulse=0)
    port, st = _immediate(gv, to, "portugal", "TM-052", dice=[1, 1, 1] + [1, 1], hands={"portugal": ["TM-052"]}, impulse=3)
    assert any("besieged this same impulse" in w for w in port.logged("tm_assault_start")[0]["warnings"])


def test_sabotaged_port_entrance_ignores_the_blockade_and_the_impulse():
    gv, sid, zone = _port_siege()
    gv["tm_markers"].append({"kind": "unit", "space": zone, "ctype": "spain.ns", "v": 1, "face": "S"})
    assert not _req(gv, sid)["blockade"]["ok"]
    port, st = _immediate(gv, sid, "spain", "TM-055", dice=[1, 1] + [1, 1], hands={"spain": ["TM-055"]})
    start = port.logged("tm_assault_start")[0]
    assert start["player"] == "portugal" and start["by"] == "spain"
    assert not any("blockade" in w.lower() or "adjacent Sea Zone" in w or "same impulse" in w for w in start["warnings"])
    assert st["battle"].get("immediate") == "TM-055"
    st = _walk(port, st, {}, stop=("battle",))
    assert len(port.logged("tm_assault_roll")[0]["attacker"]["dice"]) == 2        # no extra die with this card


def test_sabotaged_port_entrance_only_on_a_port_and_only_from_the_hand():
    gv, to = _besieged(n_out=4, n_in=1, impulse=1)
    assert not D["spaces"][to].get("ports")                                   # an inland fortification
    with pytest.raises(E.Refused, match="port"):
        _immediate(gv, to, "portugal", "TM-055", dice=[], hands={"portugal": ["TM-055"]})
    gv, sid, zone = _port_siege()
    with pytest.raises(E.Refused, match="hold"):
        _immediate(gv, sid, "portugal", "TM-055", dice=[], hands={})
    gv["tm_sieges"] = {}
    with pytest.raises(E.Refused, match="siege"):
        _immediate(gv, sid, "portugal", "TM-055", dice=[], hands={"portugal": ["TM-055"]})


def test_an_immediate_assault_through_the_route_needs_the_card(new_game, admin_api, player_api, db):
    import copy
    from tests.conftest import FACTIONS, tm_headlines_over
    gv, to = _besieged(n_out=3, n_in=0, impulse=0)
    gv["tm_markers"] = copy.deepcopy(D["initial"]) + [m for m in gv["tm_markers"] if m.get("kind") == "unit"]
    g = new_game("tm")
    gid = g["id"]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {k: v for k, v in gv.items() if k != "tm_window_cfg"}})
    tm_headlines_over(db, gid)                            # a Response card: in the Action Phase (6.1)
    france = player_api(f"p{FACTIONS['tm'].index('france') + 1}")
    r = france("POST", f"/games/{gid}/tm/assault", json={"space": to, "card": "TM-052"}, params={"faction": "france"}, ok=False)
    assert r.status_code == 400 and "hold" in r.json()["detail"]


# ── a siege standing on the map but never recorded (staging report, 30 November 2026) ──

def _toledo(*units):
    from tests.test_rules_tm_engagement import _board
    gv = _board()
    gv["tm_markers"] = [m for m in gv["tm_markers"] if not (m.get("space") == "toledo" and m.get("kind") == "unit")] \
        + [dict(u, kind="unit", space="toledo") for u in units]
    return gv


def test_a_siege_standing_on_the_map_is_begun_by_its_player():
    """Aragonese units entered Toledo (the Beltranejos') before the one Spain ruling
    put them at war: no siege was recorded, so no assault. Its player begins it."""
    from app.castle.games.tm import assault as A
    from app.castle.games.tm import engagement as E
    from app.castle.games.tm import sieges as SG
    gv = _toledo({"ctype": "aragon.inf.2", "v": 2}, {"ctype": "aragon.cav.2-1", "v": 1})
    assert "toledo" not in SG.sieges(gv)
    with pytest.raises(E.Refused, match="no units"):
        SG.begin(gv, 1, "toledo", "portugal")
    new, res = SG.begin(gv, 1, "toledo", "spain")
    assert SG.sieges(new)["toledo"]["besieger"] == "spain" and res["detected"]
    req = {r["code"]: r for r in A.requirements(new, 1, "toledo", "spain", ["aragon"], [], 1)}
    assert req["siege"]["ok"] and req["previous"]["ok"]                 # from an earlier impulse: assault at once
    with pytest.raises(E.Refused, match="already"):
        SG.begin(new, 1, "toledo", "spain")
    assert SG.check(new, 1)[0]["tm_sieges"]["toledo"]                   # the recount keeps it


def test_no_siege_begun_without_outnumbering_or_against_a_friend():
    from app.castle.games.tm import engagement as E
    from app.castle.games.tm import sieges as SG
    gv = _toledo({"ctype": "aragon.inf.1", "v": 1}, {"ctype": "beltranejos.inf.2", "v": 2})
    if any(m.get("ctype") == "beltranejos.inf.2" for m in gv["tm_markers"]) and \
            __import__("app.castle.deck_engine", fromlist=["x"])._tm_board_def()["catalog"].get("beltranejos.inf.2"):
        with pytest.raises(E.Refused, match="outnumber"):
            SG.begin(gv, 1, "toledo", "spain")
    gv = _toledo({"ctype": "aragon.inf.2", "v": 2})
    de = __import__("app.castle.deck_engine", fromlist=["x"])
    de._tm_set_control(gv["tm_markers"], de._tm_board_def(), "toledo", "castile")
    with pytest.raises(E.Refused, match="not held by an enemy"):
        SG.begin(gv, 1, "toledo", "spain")


def test_sack_draws_the_resource_and_the_cards():
    """Sack (56): a naval resource, a card from the deck on 5-6, a card from the previous
    owner's hand on 5-6 in a key; drawn by the server now, unnamed."""
    from app.castle.games.tm import assault as A
    from tests.test_rules_tm_engagement import Fake, _board

    class SackPort(Fake):
        def __init__(self, gv, dice):
            super().__init__(gv, dice=dice)
            self.drawn, self.stolen = [], []

        def draw_to_hand(self, f, deck):
            self.drawn.append((f, deck))
            return True

        def steal_card(self, a, b):
            self.stolen.append((a, b))
            return True

        def window_closed(self, st):
            return st
    key = next(s for s, sp in __import__("app.castle.deck_engine", fromlist=["x"])._tm_board_def()["spaces"].items()
               if sp.get("type") == "key")
    port = SackPort(_board(), dice=[6, 5])
    st = {"id": 1, "kind": "assault", "step": "a_sack", "to": key, "turn": 1, "waiting": ["spain"], "pending": {},
          "battle": {"att": {"player": "spain", "powers": ["castile"]}, "def": {"players": [], "powers": []},
                     "cards": {"att": [], "def": []}, "prev_owner": "portugal"}}
    A._card(port, st, "spain", "TM-056", {})
    out = port.logged("tm_assault_sack")[0]
    assert port.drawn == [("spain", "naval"), ("spain", "main")] and port.stolen == [("portugal", "spain")]
    assert out["resource_given"] and out["deck_card_given"] and out["hand_card_given"]
    port = SackPort(_board(), dice=[2, 1])
    st["step"] = "a_sack"
    A._card(port, st, "spain", "TM-056", {})
    assert port.drawn == [("spain", "naval")] and port.stolen == []


def test_the_database_draws_to_a_hand(new_game, db):
    from app.castle import models as cm
    from app.castle.games.tm.engagement_db import DbPort
    g = new_game("tm")
    game = db.query(cm.CastleGame).get(g["id"])
    spain = next(p for p in game.players if p.faction == "spain")
    count = lambda deck: db.query(cm.CastleGameCardInstance).filter_by(game_id=game.id, held_by_player_id=spain.id,
                                                                       state="in_hand", deck_type=deck).count()
    before = {d: count(d) for d in ("naval", "main")}
    port = DbPort(db, game, None, "t")
    for d in ("naval", "main"):
        left = db.query(cm.CastleGameCardInstance).filter_by(game_id=game.id, deck_type=d, state="in_deck").count()
        assert port.draw_to_hand("spain", d) == bool(left)
        assert count(d) == before[d] + (1 if left else 0)


def test_treachery_waives_everything_and_takes_the_space_if_still_outnumbered():
    """TM-095: an assault with no requirement; the attackers miss, but outnumber those inside:
    the defenders are eliminated and the space taken."""
    gv, to = _besieged(n_out=4, n_in=1, impulse=0)
    port, st = _immediate(gv, to, "portugal", "TM-095", dice=[1, 1, 1] + [1, 1], hands={"portugal": ["TM-095"]}, impulse=1)
    start = port.logged("tm_assault_start")[0]
    assert not start["warnings"] and start["card"] == "TM-095"
    st = _walk(port, st, {}, stop=("battle",))
    assert port.logged("tm_assault_treachery") and port.logged("tm_assault_result")[0]["success"]
    from app.castle.games.tm import engagement as E2
    assert E2.player_of(E2.board(port._gv, 1).controller(to)) == "portugal"


def test_a_player_with_the_rules_enforced_is_refused_what_the_rulebook_leaves_no_doubt_about():
    """15.1 (audit, 14 Dec 2026): the previous impulse, once an impulse, a single formation and
    the naval blockade refuse a player's assault when the rules are enforced; the moderator
    (enforce False) still assaults, with the warning; the line of communication only warns."""
    gv, to = _besieged(n_out=3, n_in=0, impulse=1)
    port = Fake(gv, dice=[6, 6, 6], hands={})
    port.impulses = lambda p: 1                      # the impulse the siege was laid
    with pytest.raises(E.Refused) as e:
        A.start(port, to, E.picks_of(gv, to, ["portugal"]), "portugal", enforce=True)
    assert "same impulse" in str(e.value)
    st = A.start(port, to, E.picks_of(gv, to, ["portugal"]), "portugal")
    assert any("same impulse" in w for w in st.get("warnings") or port.logged("tm_assault_start")[0]["warnings"])
    reqs = {r["code"]: r for r in A.requirements(gv, 1, to, "portugal", ["portugal"], E.picks_of(gv, to, ["portugal"]), 1)}
    assert reqs["previous"]["hard"] and reqs["formation"]["hard"] and not reqs["loc"].get("hard")
    # the Guanches assault without a siege laid in an earlier impulse (15.1, 21.8)
    assert {r["code"]: r for r in A.requirements(gv, 1, to, "portugal", ["guanche"], [], 1)}["previous"]["ok"]
