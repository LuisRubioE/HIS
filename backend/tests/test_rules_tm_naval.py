"""TM naval moves into the enemy (castle/games/tm/naval.py; Phase 2, PR 6a; the
printed rulebook 16.1 and 16.2 and the card texts), on the real map with fixed dice."""
import pytest

from app.castle.games.tm import engagement as E
from app.castle.games.tm import naval as N
from tests.test_rules_tm_engagement import Fake, _board

SP = [{"cls": "spain|ns|S", "n": 1}]


def _ship(loc, power="spain", face="S", v=1):
    return {"kind": "unit", "space": loc, "ctype": f"{power}.ns", "v": v, "face": face}


def _gv(*markers):
    gv = _board()
    gv["tm_markers"] += list(markers)
    return gv


def _n(port, loc, power, face="S"):
    return (N.ships(port._gv, loc).get(power) or {}).get(face, 0)


def _go(gv, frm, to, picks, dice=(), hands=None, answers=None, stop=()):
    port = Fake(gv, dice=list(dice), hands=hands or {})
    st = N.start(port, frm, to, picks, by="t")
    return port, _walk(port, st, answers or {}, stop)


def _walk(port, st, answers, stop=()):
    """Answer each waiting player: the table {(ask or step): (action, data)}; windows pass,
    combat cards 'done', avoid and intercept 'decline'."""
    default = {"n_avoid": ("decline", {}), "n_intercept": ("decline", {}), "combat": ("done", {}),
               "n_retreat": lambda s: ("retreat", {"to": s["pending"]["destinations"][0]}),
               "n_order": lambda s: ("order", {"power": s["pending"]["options"][0]})}
    for _ in range(80):
        if not st or st.get("step") == "done" or st.get("step") in stop or not st.get("waiting"):
            return st
        p = st["waiting"][0]
        key = (st.get("pending") or {}).get("ask") or st["step"]
        v = answers.get(key, default.get(key, ("pass", {})))
        action, data = v(st) if callable(v) else v
        st = E.answer(port, p, action, data)
    raise AssertionError("did not finish")


# ── 16.2 step 8: the losses ──────────────────────────────────────────────────

@pytest.mark.parametrize("sq,cor,hits,loser,expect", [
    (3, 0, 4, True, (2, 0)),            # one squadron for every two hits
    (3, 0, 5, True, (3, 0)),            # an odd hit: one more for the loser
    (3, 0, 5, False, (2, 0)),           # ignored for the winner
    (1, 3, 4, True, (1, 2)),            # the Muslim: once the squadrons are gone, a corsair a hit
    (0, 3, 2, False, (0, 2)),           # corsairs alone: one a hit, winner or not
    (2, 0, 9, True, (2, 0)),            # never more than there is
    (0, 0, 3, True, (0, 0)),
])
def test_losses(sq, cor, hits, loser, expect):
    assert N.losses_for(sq, cor, hits, loser) == expect


# ── when the sequence opens ──────────────────────────────────────────────────

def test_it_opens_against_enemy_ships_or_a_possible_interception():
    gv = _gv(_ship("cadiz"))
    assert not N.needs_sequence(gv, 1, "cadiz", "portuguese", SP)              # nobody about
    gv = _gv(_ship("cadiz"), _ship("portuguese", "portugal"))
    assert N.needs_sequence(gv, 1, "cadiz", "portuguese", SP)                  # enemy ships there
    gv = _gv(_ship("cadiz"), _ship("cantabrian", "portugal"))
    assert N.needs_sequence(gv, 1, "cadiz", "portuguese", SP)                  # next to it: may intercept
    gv = _gv(_ship("cadiz"), _ship("cantabrian", "portugal"), _ship("portuguese"))
    assert not N.needs_sequence(gv, 1, "cadiz", "portuguese", SP)              # ours already there: not "vertical"
    gv = _gv(_ship("cadiz"), _ship("portuguese", "france"))
    assert N.needs_sequence(gv, 1, "cadiz", "portuguese", SP)                  # France: at war with Spain
    gv = _gv(_ship("cadiz"), _ship("portuguese", "north_africa"))
    assert not N.needs_sequence(gv, 1, "cadiz", "portuguese", SP)              # not at war: they share the zone


def test_a_leader_alone_or_a_far_place_is_a_plain_move():
    gv = _gv(_ship("cadiz"), _ship("lion", "portugal"))
    assert not N.needs_sequence(gv, 1, "cadiz", "lion", SP)                    # not adjacent: PR 5 warns, nothing more


# ── the combat ───────────────────────────────────────────────────────────────

def test_a_combat_in_a_sea_zone_the_loser_loses_and_is_gone():
    gv = _gv(_ship("cadiz"), _ship("cadiz"), _ship("portuguese", "portugal"))
    # attacker 2 squadrons: 4 dice, 2 hits; defender 1: 2 dice, none
    port, st = _go(gv, "cadiz", "portuguese", [{"cls": "spain|ns|S", "n": 2}], dice=[5, 6, 1, 1] + [1, 2])
    assert st["step"] == "done"
    res = port.logged("tm_naval_result")[0]
    assert res["winner"] == "att" and res["attacker_hits"] == 2
    assert _n(port, "portuguese", "portugal") == 0 and _n(port, "turn_track", "portugal") == 1
    assert _n(port, "portuguese", "spain") == 2


def test_the_odd_hit_and_the_loser_retreats():
    gv = _gv(_ship("cadiz"), _ship("portuguese", "portugal"), _ship("portuguese", "portugal"))
    # attacker 1 squadron: 2 dice, 1 hit; defender 2: 4 dice, 1 hit; a tie goes to the defender
    port, st = _go(gv, "cadiz", "portuguese", SP, dice=[5, 1] + [6, 1, 1, 1])
    res = port.logged("tm_naval_result")[0]
    assert res["winner"] == "def"
    assert _n(port, "turn_track", "spain") == 1                    # the odd hit against the loser: its one squadron
    assert _n(port, "turn_track", "portugal") == 0                 # the winner ignores the odd hit
    assert st["step"] == "done"


def test_both_wiped_out_the_side_with_more_dice_keeps_one():
    gv = _gv(_ship("cadiz"), _ship("cadiz"), _ship("portuguese", "portugal"))
    # 2 hits each: a tie, the defender wins; each loses one squadron: Portugal is wiped out, Spain is not
    port, st = _go(gv, "cadiz", "portuguese", [{"cls": "spain|ns|S", "n": 2}], dice=[5, 5, 1, 1] + [5, 6])
    assert _n(port, "turn_track", "spain") == 1 and _n(port, "turn_track", "portugal") == 1
    gv = _gv(_ship("cadiz"), _ship("portuguese", "portugal"))
    port, st = _go(gv, "cadiz", "portuguese", SP, dice=[5, 5] + [5, 6])
    assert any("keeps one" in n for n in port.logged("tm_naval_result")[0]["notes"])
    assert _n(port, "portuguese", "portugal") == 1                 # equal dice: the defender keeps one


def test_in_a_port_the_defender_has_one_more_die_and_the_attacker_always_leaves():
    gv = _gv(_ship("cadiz"), _ship("cadiz"), _ship("lisbon", "portugal"))
    port, st = _go(gv, "cadiz", "lisbon", [{"cls": "spain|ns|S", "n": 2}], dice=[5, 5, 5, 5] + [1, 1, 1])
    assert len(port.logged("tm_naval_roll")[0]["defender"]["dice"]) == 3        # 2 + 1 in port
    assert port.logged("tm_naval_result")[0]["winner"] == "att"
    assert _n(port, "lisbon", "spain") == 0                                     # won, and retreated all the same
    assert port.logged("tm_naval_retreat")[0]["to"]


def test_arquebusiers_gives_three_dice():
    gv = _gv(_ship("cadiz"), _ship("portuguese", "portugal"))
    port = Fake(gv, dice=[1] * 5 + [1, 1], hands={"spain": ["TM-042"]})
    st = N.start(port, "cadiz", "portuguese", SP, by="t")
    play = lambda s: ("card", {"nid": "TM-042"}) if "TM-042" in port.hands.get(s["waiting"][0], []) else ("done", {})
    st = _walk(port, st, {"combat": play})
    assert len(port.logged("tm_naval_roll")[0]["attacker"]["dice"]) == 2 + 3


def test_admiralty_after_the_roll_five_dice_for_either_side():
    gv = _gv(_ship("cadiz"), _ship("portuguese", "portugal"))
    port, st = _go(gv, "cadiz", "portuguese", SP, dice=[1, 1] + [1, 1] + [5, 5, 6, 1, 1], hands={"france": ["TM-047"]},
                   answers={"n_after": lambda s: ("card", {"side": "def"}) if s["waiting"][0] == "france" else ("pass", {})})
    res = port.logged("tm_naval_result")[0]
    assert res["defender_hits"] == 3 and res["winner"] == "def"


def test_several_enemies_the_mover_chooses_and_fights_each_once():
    gv = _gv(_ship("cadiz"), _ship("cadiz"), _ship("cadiz"), _ship("portuguese", "portugal"), _ship("portuguese", "france"))
    port, st = _go(gv, "cadiz", "portuguese", [{"cls": "spain|ns|S", "n": 3}],
                   dice=[5, 6, 1, 1, 1, 1] + [1, 1] + [5, 6, 1, 1, 1, 1] + [1, 1],
                   answers={"n_order": ("order", {"power": "france"})})
    combats = port.logged("tm_naval_combat")
    assert [c["defender"] for c in combats] == ["France", "Portugal"]
    assert st["step"] == "done"


# ── interception and avoid battle ────────────────────────────────────────────

def test_an_interception_that_succeeds_brings_a_combat():
    gv = _gv(_ship("cadiz"), _ship("lisbon", "portugal"))
    port, st = _go(gv, "cadiz", "portuguese", SP, dice=[5, 4] + [1, 1] + [1, 1, 1],
                   answers={"n_intercept": ("intercept", {})})
    assert port.logged("tm_naval_intercept")[0]["success"]
    assert port.logged("tm_naval_combat")[0]["defender"] == "Portugal"


def test_sea_fog_makes_it_fail():
    gv = _gv(_ship("cadiz"), _ship("lisbon", "portugal"))
    port, st = _go(gv, "cadiz", "portuguese", SP, dice=[6, 6], hands={"france": ["TM-057"]},
                   answers={"n_intercept": ("intercept", {}),
                            "n_fog_i": lambda s: ("card", {}) if s["waiting"][0] == "france" else ("pass", {})})
    assert st["step"] == "done" and not port.logged("tm_naval_combat")
    assert _n(port, "lisbon", "portugal") == 1


def test_avoid_battle_to_a_port_it_controls():
    gv = _gv(_ship("cadiz"), _ship("portuguese", "portugal"))
    port, st = _go(gv, "cadiz", "portuguese", SP, dice=[5, 4],
                   answers={"n_avoid": lambda s: ("avoid", {"to": "lisbon"})})
    assert port.logged("tm_naval_avoid")[0]["success"] and _n(port, "lisbon", "portugal") == 1
    assert not port.logged("tm_naval_combat") and st["step"] == "done"


def test_a_failed_avoid_battle_and_sea_fog():
    gv = _gv(_ship("cadiz"), _ship("portuguese", "portugal"))
    port, st = _go(gv, "cadiz", "portuguese", SP, dice=[1, 1], hands={"muslim": ["TM-057"]},
                   answers={"n_avoid": lambda s: ("avoid", {"to": "lisbon"}),
                            "n_fog_a": lambda s: ("card", {}) if s["waiting"][0] == "muslim" else ("pass", {})})
    assert _n(port, "lisbon", "portugal") == 1 and not port.logged("tm_naval_combat")


def test_no_avoid_battle_into_a_port_of_another_or_a_zone_with_its_enemies():
    gv = _gv(_ship("portuguese", "portugal"), _ship("cantabrian", "spain"))
    dests = N.avoid_destinations(gv, 1, "portuguese", "portugal")
    assert "lisbon" in dests and "corunna" not in dests and "cantabrian" not in dests


# ── Torrential Rains, War at Sea ─────────────────────────────────────────────

def test_torrential_rains_prohibits_the_naval_move():
    gv = _gv(_ship("cadiz"), _ship("portuguese", "portugal"))
    port, st = _go(gv, "cadiz", "portuguese", SP, hands={"france": ["TM-059"]},
                   answers={"n_rains": lambda s: ("card", {}) if s["waiting"][0] == "france" else ("pass", {})})
    assert st["step"] == "done" and _n(port, "cadiz", "spain") == 1


def test_the_war_at_sea_after_alcacovas(monkeypatch):
    gv = _gv()
    monkeypatch.setattr(E, "at_war", lambda g, a, b: False)
    assert not N.naval_war(gv, "spain", "portugal")
    gv["tm_markers"].append({"kind": "piece", "type": "war_at_sea", "x": 0, "y": 0})
    assert N.naval_war(gv, "spain", "portugal") and not N.naval_war(gv, "spain", "france")


# ── the route ────────────────────────────────────────────────────────────────

def test_the_route_opens_the_naval_sequence(new_game, admin_api, player_api, db):
    import copy
    from tests.conftest import FACTIONS
    from tests.test_rules_tm_engagement import D
    g = new_game("tm")
    gid = g["id"]
    ms = [m for m in copy.deepcopy(D["initial"]) if not (m.get("kind") == "unit" and m.get("space") in ("cadiz", "portuguese"))]
    ms += [_ship("cadiz"), _ship("portuguese", "portugal")]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_markers": ms, "tm_board": True}})
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_rules": {"engagement": True, "enforce": False}}})   # not about enforcement
    spain = player_api(f"p{FACTIONS['tm'].index('spain') + 1}")
    r = spain("POST", f"/games/{gid}/tm/move", json={"from": "cadiz", "to": "portuguese", "picks": SP},
              params={"faction": "spain"}).json()
    assert r["engagement"]["kind"] == "naval"


# ── no side waits for an answer nobody can give ──────────────────────────────

def test_a_minor_that_loses_retreats_at_once(monkeypatch):
    real = E.at_war
    monkeypatch.setattr(E, "at_war", lambda g, a, b: {a, b} == {"spain", "genoa"} or real(g, a, b))
    gv = _gv(_ship("lion"), _ship("lion"), _ship("barbary", "genoa"), _ship("barbary", "genoa"))
    assert len(N.retreat_destinations(gv, 1, "barbary", ["genoa"], "genoa", False)) > 1      # a choice to make
    # 1 hit against Genoa, the loser: one of its two squadrons (the odd hit); the other must retreat
    port, st = _go(gv, "lion", "barbary", [{"cls": "spain|ns|S", "n": 2}], dice=[5, 1, 1, 1] + [1, 1, 1, 1])
    assert port.logged("tm_naval_combat")[0]["defender"] == "Genoa"
    assert port.logged("tm_naval_result")[0]["winner"] == "att"
    assert port.logged("tm_naval_retreat") and st["step"] == "done"                        # nobody was asked


def test_ragusa_defends_its_port_with_two_dice():
    gv = _gv(_ship("central_med"), _ship("ragusa", "ragusa"))
    assert N.needs_sequence(gv, 1, "central_med", "ragusa", SP)
    port, st = _go(gv, "central_med", "ragusa", SP, dice=[1, 1] + [1, 1, 1, 1])
    assert len(port.logged("tm_naval_roll")[0]["defender"]["dice"]) == 2 + 2   # a squadron, and 2 in Ragusa's port
    assert st["step"] == "done"


def test_the_busy_message_says_what_is_open():
    gv = _gv(_ship("cadiz"), _ship("portuguese", "portugal"))
    port = Fake(gv, dice=[])
    N.start(port, "cadiz", "portuguese", SP, by="t")
    with pytest.raises(E.Refused) as e:
        N.start(port, "cadiz", "portuguese", SP, by="t")
    assert "Spain's naval move Gulf of Cadiz → Portuguese Coast" in str(e.value) and "moderator" in str(e.value)


# ── 16.8: Seville, an inland river port ─────────────────────────────────────

def test_seville_reaches_the_gulf_of_cadiz_only_with_jerez():
    from tests.test_rules_tm_movecheck import _set
    gv = _gv(_ship("seville"), _ship("cadiz", "portugal"))
    assert N.adjacent(gv, 1, "seville", ["spain"]) == []                  # Jerez is the Beltranejos' at the start
    assert not N.intercept_candidates(_gv(_ship("seville")), 1, "cadiz", ["portugal"], "portugal")
    _set(gv, "jerez", "castile")
    assert N.adjacent(gv, 1, "seville", ["spain"]) == ["cadiz"]
    gv2 = _gv(_ship("seville"))
    _set(gv2, "jerez", "castile")
    assert [c["space"] for c in N.intercept_candidates(gv2, 1, "cadiz", ["portugal"], "portugal")] == ["seville"]


def test_admiralty_for_the_nasrid_brings_kemal_reis_into_the_combat():
    gv = _gv(_ship("cadiz"), _ship("alboran", "nasrid"), {"kind": "leader", "id": "kemal_reis", "space": "algiers"})
    from app.castle.games.tm import diplomacy as DIP
    DIP._set_relation(gv, "spain", "nasrid", "war")
    port, st = _go(gv, "cadiz", "alboran", SP, dice=[1] * 30, hands={"muslim": ["TM-047"]},
                   answers={"n_adm_before": lambda s: ("card", {"nid": "TM-047"}) if s["waiting"][0] == "muslim" else ("pass", {})})
    k = next(m for m in port.gv()["tm_markers"] if m.get("id") == "kemal_reis")
    assert k["space"] == "alboran" and k["loaned"] == "nasrid" and k["loan"] == "admiralty"
    assert len(port.logged("tm_naval_roll")[0]["defender"]["dice"]) == 2 + 4 + 2
