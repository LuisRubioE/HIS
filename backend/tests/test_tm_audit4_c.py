"""TM: the fourth audit of December 2026, the war on land: a beaten garrison of two owners (14.1), the
units lost beyond a loss for want of counters (5.3), Mercenary Militias (TM-061), the relief force (15.2),
the Guanches' captives (21.8), sieges of an independent key and the immediate assaults (TM-052, TM-055)."""
import copy

import pytest

from app.castle import deck_engine as de, models as cm
from app.castle.games.tm import battle as B
from app.castle.games.tm import engagement as E
from app.castle.games.tm import sieges as SG
from tests.test_tm_audit2_f import card, dice
from tests.test_tm_audit3_a import CAV, LEAD, MIL, R, T
from tests.test_tm_audit3_c import FULL, D, inf
from tests.test_tm_audit_move import _gv, _lead, _status, _u

M = lambda p, n=1: R(p, n, "inf|M")
OK = lambda r: (r.status_code, r.text) if r.status_code != 200 else None


@pytest.fixture
def tab(new_game, admin_api, player_api, db):
    return lambda gv, **kw: T(new_game, admin_api, player_api, db, gv, **kw)


def give(t, who, nid, name, kind="response"):
    for i in t.db.query(cm.CastleGameCardInstance).filter_by(game_id=t.gid):
        if i.card.card_natural_id == nid:
            t.db.delete(i)
    t.db.commit()
    card(t, nid, name, holder=who, card_type=kind)


def on_to(t, *stop, **answers):
    """The sequence on, each question answered in the simplest way (or as answers says), to one of these steps."""
    for _ in range(80):
        st = t.st
        if not st or st["step"] in stop:
            return st
        r = t.answer()
        assert not OK(r), (st["step"], OK(r))
    raise AssertionError("no end")


def tight(gv, power, *keep):
    """The board with every small counter of the power in use: its other stacks cannot be changed (5.3)."""
    full = dict(FULL, portugal=(10, 4), france=(12, 6), aragon=(8, 4), north_africa=(12, 6))
    n1, n2 = full[power]
    home = [s for s in sorted(D["spaces"]) if s not in keep and D["spaces"][s].get("home") == power]
    spaces = list(dict.fromkeys(home + [s for s in sorted(D["spaces"]) if s not in keep]))
    gv["tm_markers"] += [m for s in spaces[:n1] for m in inf(s, power, 1)] + [m for s in spaces[n1:n1 + n2] for m in inf(s, power, 2)]
    return gv


# ── CORC-1, CORC-A1: a beaten garrison of two owners, and a space open to the first alone (14.1) ─────────────

def _two_owners(tab, monkeypatch, portugal, castile, *more):
    dice(monkeypatch, then=3)
    gv = _gv(_u("granada", "portugal", portugal), _u("granada", "castile", castile), *more, _u("alhama", "nasrid", 10), _lead("alhama", "muley_hacen"),
             ctrl={"granada": "portugal", "almeria": "france", "guadix": "nasrid", "loja": "nasrid", "alhama": "nasrid"},
             war=[("nasrid", "spain"), ("nasrid", "portugal")], allied=[("portugal", "spain"), ("portugal", "france")])
    t = tab(gv, who="muslim")
    assert not OK(t.move("muslim", "alhama", "granada", R("nasrid", 8), LEAD("muley_hacen")))
    dice(monkeypatch, 6, 6, 6, then=3)
    on_to(t, "b_retreat_ask")
    return t


@pytest.mark.parametrize("inside", [0, 3])
def test_corc1_the_second_owner_names_the_only_space_though_it_is_closed_to_them(tab, monkeypatch, inside):
    t = _two_owners(tab, monkeypatch, 4, 6)
    assert not OK(t.post("portugal", "/tm/engagement", action="retreat", data={"to": "almeria", "inside": [R("portugal", 1)], "leaders": []}))
    p = t.st["pending"]
    assert t.st["waiting"] == ["spain"] and p["destinations"] == ["almeria"] and p["shut"] == {"almeria": ["castile"]} and p["inside_max"] == 3
    had = next(x["n"] for x in p["avail"] if x.get("cls"))
    assert had > 3                                    # not all of them fit inside
    r = t.post("spain", "/tm/engagement", action="retreat", data={"to": "almeria", "inside": [R("castile", inside)] if inside else [], "leaders": []})
    assert not OK(r) and (t.st or {}).get("step") != "b_retreat_ask"
    assert t.units("almeria", "portugal") >= 1 and not t.units("almeria", "castile")
    assert t.units("granada", "castile") == inside and t.units("granada", "portugal") == 1      # the others are eliminated
    assert "Castile" in t.log("tm_battle_retreat")[-1]["shut_out"]


def test_corc1_a_space_open_to_part_of_them_is_still_asked_for(tab, monkeypatch):
    """The refusal stays where there is another space to choose."""
    near = E.neighbours("alhama")
    gv = _gv(_u("alhama", "nasrid", 3), _u("alhama", "north_africa", 3), _u("alhama", "castile", 7),
             ctrl={**{s: "castile" for s in near}, "loja": "nasrid"}, war=[("spain", "nasrid")], allied=[("spain", "north_africa")], muley_hacen_zahara=True)
    from tests.test_tm_rulings_1227_r1 import _lost
    port, st = _lost(gv, "alhama", ["nasrid", "north_africa"])
    other = next(s for s in st["pending"]["destinations"] if s != "loja")
    with pytest.raises(E.Refused, match="closed to the units"):
        B.answer(port, copy.deepcopy(st), "muslim", "retreat", {"to": other, "inside": []})


def test_corca1_with_no_place_left_the_last_owner_is_told_the_space_is_closed(tab, monkeypatch):
    t = _two_owners(tab, monkeypatch, 8, 4, _lead("granada", "ferdinand"))
    assert not OK(t.post("portugal", "/tm/engagement", action="retreat", data={"to": "almeria", "inside": [R("portugal", 4)], "leaders": []}))
    p = t.st["pending"]
    assert t.st["waiting"] == ["spain"] and p["inside_max"] == 0 and p["leaders_in"] and p["destinations"] == ["almeria"]
    assert p["shut"] == {"almeria": ["castile"]}
    assert not OK(t.post("spain", "/tm/engagement", action="retreat", data={"to": "almeria", "inside": [], "leaders": ["ferdinand"]}))
    assert next(m["space"] for m in t.gv["tm_markers"] if m.get("id") == "ferdinand") == "granada" and not t.units("granada", "castile")
