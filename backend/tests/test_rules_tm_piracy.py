"""TM piracy on the main map (castle/games/tm/piracy.py; Phase 2, PR 6b; the printed
rulebook 16.4), on the real map with fixed dice."""
import pytest

from app.castle.games.tm import engagement as E
from app.castle.games.tm import naval as N
from app.castle.games.tm import piracy as P
from tests.test_rules_tm_engagement import Fake, _board


class PFake(Fake):
    """The engagement fake, with hands of plain cards for the piracy draw."""
    def __init__(self, gv, dice=(), hands=None, cards=None):
        super().__init__(gv, dice=dice, hands=hands)
        self.cards = cards or {}

    def hand_size(self, f):
        return len(self.cards.get(f, []))

    def steal_card(self, a, b):
        if not self.cards.get(a):
            return False
        self.cards.setdefault(b, []).append(self.cards[a].pop(0))
        return True


def _ship(loc, power="spain", face="S"):
    return {"kind": "unit", "space": loc, "ctype": f"{power}.ns", "v": 1, "face": face}


def _gv(*markers, vp=None):
    gv = _board()
    gv["tm_markers"] += list(markers)
    if vp is not None:
        gv["tm_vp"] = vp
    return gv


def _go(gv, zone, target, player, dice=(), cards=None, hands=None, answers=None, event=False):
    port = PFake(gv, dice=list(dice), hands=hands, cards=cards)
    st = P.start(port, zone, target, player, event=event)
    for _ in range(30):
        if not st or st["step"] == "done" or not st.get("waiting"):
            break
        p = st["waiting"][0]
        key = (st.get("pending") or {}).get("ask") or st["step"]
        v = (answers or {}).get(key, ("pass", {}))
        action, data = v(st) if callable(v) else v
        st = E.answer(port, p, action, data)
    return port, st


# ── the pure rules ───────────────────────────────────────────────────────────

@pytest.mark.parametrize("sq,cor,hits,muslim,expect", [
    (2, 0, 2, False, (1, 0)),      # a squadron for every two hits
    (2, 0, 3, False, (2, 0)),      # one hit left: one more squadron
    (3, 0, 1, False, (1, 0)),
    (1, 2, 3, True, (1, 2)),       # the Muslim's corsairs first, one a hit; then the 1 left: a squadron
    (0, 2, 1, True, (0, 1)),
    (1, 0, 6, False, (1, 0)),
])
def test_the_pirates_losses(sq, cor, hits, muslim, expect):
    assert P.pirate_losses(sq, cor, hits, muslim) == expect


def test_the_awards_are_divided_as_equally_as_possible():
    caps = {"ship": 0, "card": 3, "vp": 6, "order": 0}
    assert P.fair({"ship": 0, "card": 1, "vp": 1, "order": 0}, caps, 2) is None
    assert "equally" in P.fair({"ship": 0, "card": 0, "vp": 2, "order": 0}, caps, 2)
    assert P.fair({"ship": 0, "card": 2, "vp": 1, "order": 0}, caps, 3) is None
    caps = {"ship": 0, "card": 1, "vp": 6, "order": 0}
    assert P.fair({"ship": 0, "card": 1, "vp": 2, "order": 0}, caps, 3) is None      # the card is exhausted
    assert P.fair({"ship": 0, "card": 0, "vp": 3, "order": 0}, caps, 3)
    assert P.fair({"ship": 0, "card": 0, "vp": 1, "order": 0}, {"ship": 0, "card": 0, "vp": 1, "order": 0}, 4) is None  # all there is


# ── declaring it ─────────────────────────────────────────────────────────────

def test_ships_and_a_port_of_the_target_are_needed():
    with pytest.raises(E.Refused, match="naval units of yours"):
        P.start(PFake(_gv()), "portuguese", "portugal", "spain")
    with pytest.raises(E.Refused, match="port on that Sea Zone"):
        P.start(PFake(_gv(_ship("portuguese"))), "portuguese", "france", "spain")


def test_the_limits_are_refused_and_the_marker_is_placed():
    """16.4: "Each player may only initiate piracy in a given Sea Zone once per turn", two
    players a zone, three actions a player: refused since the r100b audit (17 Dec 2026),
    which found them only warned about (G3). The events that waive the markers still pass."""
    gv = _gv(_ship("portuguese"), {"kind": "piece", "type": "pirate_s", "space": "portuguese"})
    with pytest.raises(E.Refused, match="once per turn"):
        _go(gv, "portuguese", "portugal", "spain", dice=[1, 1])
    port, st = _go(_gv(_ship("portuguese")), "portuguese", "portugal", "spain", dice=[1, 1])
    assert len([m for m in port._gv["tm_markers"] if m.get("type") == "pirate_s"]) == 1
    gv = _gv(_ship("portuguese"), *[{"kind": "piece", "type": "pirate_s", "space": z} for z in ("cadiz", "alboran", "lion")])
    with pytest.raises(E.Refused, match="three piracy actions"):
        _go(gv, "portuguese", "portugal", "spain", dice=[1, 1])
    port, st = _go(_gv(_ship("portuguese"), {"kind": "piece", "type": "pirate_s", "space": "portuguese"}),
                   "portuguese", "portugal", "spain", dice=[1, 1], event=True)
    assert len([m for m in port._gv["tm_markers"] if m.get("type") == "pirate_s"]) == 1   # by event: no marker, no limit


def test_not_at_war_is_refused_except_corsairs():
    with pytest.raises(E.Refused, match="at war"):
        _go(_gv(_ship("alboran", "north_africa", "S")), "alboran", "spain", "muslim", dice=[1] * 8)
    port, st = _go(_gv(_ship("alboran", "north_africa", "C")), "alboran", "spain", "muslim", dice=[1] * 8)
    assert not any("at war" in w for w in port.logged("tm_piracy_start")[0]["warnings"])


# ── the dice ─────────────────────────────────────────────────────────────────

def test_the_targets_dice_fortresses_not_keys():
    gv = _gv(_ship("cadiz"))
    dd = P.defence_dice(gv, 1, "cadiz", "spain", "portugal", peacetime=False)
    assert dd["fortresses"] == 2                                       # Sagres and Asilah; Lisbon and Ceuta are keys
    gv = _gv(_ship("portuguese"))
    assert P.defence_dice(gv, 1, "portuguese", "spain", "portugal", False)["total"] == 0


def test_the_targets_squadrons_next_to_the_zone_and_the_military_order():
    gv = _gv(_ship("cadiz"), _ship("lisbon", "portugal"), _ship("lisbon", "portugal", "C"))
    assert P.defence_dice(gv, 1, "cadiz", "spain", "portugal", False)["ships"] == 1       # corsairs do not count
    gv = _gv(_ship("alboran", "north_africa", "C"), _ship("alboran", "spain"),
             {"kind": "unit", "space": "cartagena", "ctype": "castile.order.1", "v": 1})
    dd = P.defence_dice(gv, 1, "alboran", "muslim", "spain", peacetime=True)
    assert dd["in_zone"] == 2 and dd["order"] == 1 and dd["fortresses"] == 1               # Cartagena


def test_the_pirates_can_be_sunk():
    gv = _gv(_ship("cadiz"))
    port, st = _go(gv, "cadiz", "portugal", "spain", dice=[5, 6])        # Sagres and Asilah: 2 hits
    assert st["step"] == "done" and (N.ships(port._gv, "turn_track").get("spain") or {}).get("S") == 1
    assert not port.logged("tm_piracy_roll")


# ── the awards ───────────────────────────────────────────────────────────────

def test_the_target_divides_the_hits_and_the_vp_and_card_are_given():
    gv = _gv(_ship("portuguese"), _ship("portuguese"), vp={"store": {"spain": []}, "corsairs": 0})
    choose = ("awards", {"choice": {"card": 1, "vp": 1}})
    port, st = _go(gv, "portuguese", "portugal", "spain", dice=[5, 6], cards={"portugal": ["c1", "c2"]},
                   answers={"p_awards": choose})
    assert port.logged("tm_piracy_roll")[0]["hits"] == 2
    assert port.cards["spain"] == ["c1"]
    assert [x["type"] for x in port._gv["tm_vp"]["store"]["spain"]] == ["vp_piracy_s"]
    assert st["step"] == "done"


def test_an_unequal_division_is_refused():
    gv = _gv(_ship("portuguese"), _ship("portuguese"))
    port = PFake(gv, dice=[5, 6], cards={"portugal": ["c1"]})
    st = P.start(port, "portuguese", "portugal", "spain")
    st = E.answer(port, "muslim", "pass", {}) if "muslim" in st.get("waiting", []) and st["step"] == "p_rains" else st
    while st["step"] == "p_rains":
        st = E.answer(port, st["waiting"][0], "pass", {})
    assert st["step"] == "p_awards"
    with pytest.raises(E.Refused, match="equally"):
        E.answer(port, "portugal", "awards", {"choice": {"vp": 2}})


def test_corsairs_score_on_the_track_up_to_twelve():
    gv = _gv(_ship("alboran", "north_africa", "C"), _ship("alboran", "north_africa", "C"),
             vp={"store": {}, "corsairs": 11})
    port, st = _go(gv, "alboran", "spain", "muslim", dice=[1] + [5, 6],          # Cartagena; then 2 piracy dice
                   answers={"p_awards": lambda s: ("awards", {"choice": {"vp": 1, "card": 0}})})
    # Spain's hand is empty, its ships none: only VP, and only one more fits under 12
    assert port._gv["tm_vp"]["corsairs"] == 12 and st["step"] == "done"


def test_torrential_rains_prohibits_it():
    gv = _gv(_ship("portuguese"))
    port, st = _go(gv, "portuguese", "portugal", "spain", hands={"france": ["TM-059"]},
                   answers={"p_rains": lambda s: ("card", {}) if s["waiting"][0] == "france" else ("pass", {})})
    assert st["step"] == "done" and not port.logged("tm_piracy_defence")


# ── the route ────────────────────────────────────────────────────────────────

def test_the_route(new_game, admin_api, player_api, db):
    import copy
    from tests.conftest import FACTIONS
    from tests.test_rules_tm_engagement import D
    g = new_game("tm")
    gid = g["id"]
    ms = copy.deepcopy(D["initial"]) + [_ship("portuguese")]
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_markers": ms, "tm_board": True}})
    admin_api("PATCH", f"/games/{gid}/variables", json={"game_variables": {"tm_rules": {"engagement": True, "enforce": False}}})   # not about enforcement
    spain = player_api(f"p{FACTIONS['tm'].index('spain') + 1}")
    r = spain("POST", f"/games/{gid}/tm/piracy", json={"zone": "portuguese", "target": "portugal"},
              params={"faction": "spain"}).json()
    assert r["engagement"]["kind"] == "piracy"
    bad = spain("POST", f"/games/{gid}/tm/piracy", json={"zone": "lion", "target": "portugal"},
                params={"faction": "spain"}, ok=False)
    assert bad.status_code in (400, 409)


# ── the target: a major power, Castile and Aragon one Spain (the owner's ruling) ──

def test_the_target_is_a_major_power_spain_being_castile_and_aragon():
    gv = _gv(_ship("barbary", "north_africa", "C"))
    assert P.target_ports(gv, 1, "barbary", "spain", ["north_africa"]) == ["cagliari", "cartagena", "denia", "mallorca", "palermo"]
    gv = _gv(_ship("portuguese"))
    assert P.target_ports(gv, 1, "portuguese", "beltranejos", ["spain"]) == ["tui"]
    assert P.target_ports(gv, 1, "portuguese", "portugal", ["spain"]) == ["lisbon", "oporto"]
    with pytest.raises(E.Refused, match="Target Spain"):
        P.start(PFake(gv), "portuguese", "muslim", "spain")


def test_no_piracy_against_ones_own_powers():
    gv = _gv(_ship("portuguese", "portugal"))
    with pytest.raises(E.Refused, match="another player's power"):
        P.start(PFake(gv), "portuguese", "beltranejos", "portugal")


def test_the_awards_and_the_card_are_the_targets_players():
    gv = _gv(_ship("portuguese"), _ship("portuguese"), vp={"store": {"spain": []}, "corsairs": 0})
    # one port of the Beltranejos on the zone (Tui): one piracy die (16.4 step 4), one award
    port, st = _go(gv, "portuguese", "beltranejos", "spain", dice=[5], cards={"portugal": ["c1", "c2"]},
                   answers={"p_awards": ("awards", {"choice": {"card": 1}})})
    assert port.logged("tm_piracy_roll")[0]["base"] == 1
    assert port.cards["spain"] == ["c1"]                               # from the Portuguese player's hand
    assert st["step"] == "done"
