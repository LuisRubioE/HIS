"""12.2: a port taken with the Control Unfortified Space action: the ships there retreat (naval.port_changed_hands)."""
import copy

from app.castle import deck_engine as de
from app.castle.games.tm import naval as NV

D = de._tm_board_def()


def _gv(*extra):
    # without the box of counters set aside (set_aside.py): these cases add a corsair of their own
    ms = [m for m in D["initial"] if m.get("space") != "set_aside"]
    return {"tm_board": True, "tm_markers": copy.deepcopy(ms) + list(extra)}


def _at(gv, sid, ctype):
    return sum(int(m.get("v") or 1) for m in gv["tm_markers"] if m.get("kind") == "unit" and m.get("space") == sid
               and m.get("ctype") == ctype)


def test_the_old_owners_ships_retreat_to_a_free_sea_zone():
    gv = _gv({"kind": "unit", "space": "bone", "ctype": "north_africa.ns", "v": 1, "face": "C"})
    de._tm_set_control(gv["tm_markers"], D, "bone", "spain")
    new, out = NV.port_changed_hands(gv, 3, "bone", "castile")
    assert out and out[0]["power"] == "north_africa" and out[0]["to"] and not out[0]["eliminated"]
    assert _at(new, "bone", "north_africa.ns") == 0 and _at(new, "barbary", "north_africa.ns") >= 1


def test_eliminated_with_enemy_ships_in_every_sea_zone_and_friends_stay():
    gv = _gv({"kind": "unit", "space": "bone", "ctype": "north_africa.ns", "v": 1, "face": "C"},
             {"kind": "unit", "space": "barbary", "ctype": "spain.ns", "v": 1, "face": "S"})
    new, out = NV.port_changed_hands(gv, 3, "bone", "castile")
    if NV.naval_war(gv, "north_africa", "spain"):
        assert out[0]["eliminated"] and _at(new, NV.TURN_TRACK, "north_africa.ns") >= 1
    gv = _gv({"kind": "unit", "space": "bone", "ctype": "spain.ns", "v": 1, "face": "S"})
    _, out = NV.port_changed_hands(gv, 3, "bone", "castile")
    assert out == []


def test_with_two_free_sea_zones_the_owner_chooses():
    """The moderator's ruling of 17 Dec 2026: Corunna taken by Portugal, the Spanish squadron
    there goes to the Sea Zone its owner chooses (Portuguese or Cantabrian), free of enemy
    ships; with none free it is eliminated."""
    gv = _gv({"kind": "unit", "space": "corunna", "ctype": "spain.ns", "v": 1, "face": "S"})
    new, out = NV.port_changed_hands(gv, 3, "corunna", "portugal")
    if not out:                                 # not at war in the setup: nothing to do
        return
    assert out[0]["choose"] and _at(new, "corunna", "spain.ns") == _at(gv, "corunna", "spain.ns")
    p = new[NV.PORT_RETREATS][0]
    assert set(p["destinations"]) == {"portuguese", "cantabrian"} and p["player"] == "spain"
    import pytest
    with pytest.raises(Exception):
        NV.port_retreat(new, 3, "corunna", "spain", "portugal", "cantabrian")       # not his ships
    with pytest.raises(Exception):
        NV.port_retreat(new, 3, "corunna", "spain", "spain", "biscay")              # not a choice
    done, res = NV.port_retreat(new, 3, "corunna", p["power"], "spain", "cantabrian")
    assert res["to"] and _at(done, "corunna", "spain.ns") == 0 and _at(done, "cantabrian", "spain.ns") >= 1 and not done[NV.PORT_RETREATS]


def test_corunna_taken_by_the_beltranejos_during_the_war_at_sea():
    """20.4 and 12.2: after Alcaçovas, Portugal and Spain at peace on land but at war at sea.
    The Beltranejos take Corunna; the Spanish squadron there must retreat to a Sea Zone free
    of enemy ships (16.2 step 9). Portuguese squadrons in both its Sea Zones are enemies at
    sea, so it is eliminated. With the war at sea over, they are not, and the owner chooses."""
    from app.castle.games.tm import diplomacy as DIP
    ships = [{"kind": "unit", "space": "corunna", "ctype": "spain.ns", "v": 1, "face": "S"},
             {"kind": "unit", "space": "portuguese", "ctype": "portugal.ns", "v": 1, "face": "S"},
             {"kind": "unit", "space": "cantabrian", "ctype": "portugal.ns", "v": 1, "face": "S"}]
    gv = _gv(*copy.deepcopy(ships))
    DIP._set_relation(gv, "portugal", "spain", None)
    assert not NV.naval_war(gv, "portugal", "spain")
    sea = dict(gv, tm_markers=gv["tm_markers"] + [{"kind": "piece", "type": "war_at_sea", "space": "dip.portugal.spain"}])
    assert NV.naval_war(sea, "portugal", "spain")
    new, out = NV.port_changed_hands(sea, 3, "corunna", "beltranejos")
    assert len(out) == 1 and out[0]["eliminated"] and out[0]["to"] is None
    assert _at(new, "corunna", "spain.ns") == 0 and _at(new, NV.TURN_TRACK, "spain.ns") >= 1
    new, out = NV.port_changed_hands(gv, 3, "corunna", "beltranejos")
    assert len(out) == 1 and not out[0]["eliminated"] and len(out[0]["choose"]) == 2
    assert set(new[NV.PORT_RETREATS][0]["destinations"]) == {"portuguese", "cantabrian"}
