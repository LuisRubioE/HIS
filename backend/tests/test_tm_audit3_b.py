"""TM: the third external audit, who is an enemy or an ally of which power and in which space, the
treaties and the surrender, and the Spring Deployment. Each case is one finding, on the real map with
only the pieces it needs."""
import copy
from types import SimpleNamespace as NS

import pytest

from app.castle import deck_engine as de
from app.castle.games.tm import actions as A
from app.castle.games.tm import assault as AS
from app.castle.games.tm import deals as TD
from app.castle.games.tm import diplomacy as DIP
from app.castle.games.tm import engagement as E
from app.castle.games.tm import events as EV
from app.castle.games.tm import impulses as IMP
from app.castle.games.tm import movecheck as C
from app.castle.games.tm import naval as N
from app.castle.games.tm import sieges as SG
from app.castle.games.tm import spring as SP
from tests.test_rules_tm_engagement import D
from tests.test_rules_tm_events import FakeEv, _play
from tests.test_tm_audit_move import _gv, _hard, _impulse, _lead, _ship, _u
from tests.test_tm_play_a import _api, _game, _get

NASRID_NON_KEYS = ("loja", "alhama", "baza", "setenil", "guadix", "albox", "sohail")


def _moor(sid, n=1):
    return [{"kind": "unit", "space": sid, "ctype": "morisco.reg.1", "v": 1} for _ in range(n)]


def _values(gv, player, action, turn=5):
    return {o["value"] for o in A.choices(gv, turn, player, action)}


def _siege(sid, besieger, powers, defender=None, inside=()):
    return {sid: {"besieger": besieger, "powers": list(powers), "defender": defender, "def_powers": list(inside),
                  "turn": 1, "since_impulse": 0, "assaults": []}}


def _by_resource(gv, player, turn=5, cp=4):
    """The player's open impulse, extended with a resource."""
    row = {"n": 1, "player": player, "kind": "ops", "card": "C", "cp": 3 + cp, "grants": {},
           "extensions": [{"card": "Gold", "cp": cp}]}
    return dict(gv, tm_impulse={"turn": turn, "n": 1, "current": "spain", "passes": 0, "log": [row]})


# ── who is an enemy where (2.2, 17.2, 17.3) ──────────────────────────────────

def test_oraact_1_nothing_is_built_in_besieged_gibraltar_during_the_truce():
    gv = _gv(_u("gibraltar", "nasrid", 3), ctrl={"gibraltar": "castile"}, tm_sieges=_siege("gibraltar", "muslim", ["nasrid"]))
    assert not E.at_war(gv, "castile", "nasrid") and E.enemy(gv, "castile", "nasrid", "gibraltar")
    assert not E.enemy(gv, "castile", "nasrid", "jerez")
    for action in ("regular", "militia", "cavalry", "squadron"):
        assert "gibraltar" not in _values(gv, "spain", action, 1), action
    with pytest.raises(A.Refused):
        A.execute(gv, 1, "spain", "militia", "gibraltar")
    # the other way round, the corsair too
    gv = _gv(_u("gibraltar", "castile", 3), ctrl={"gibraltar": "nasrid"}, tm_sieges=_siege("gibraltar", "spain", ["castile"]))
    for action in ("regular", "militia", "cavalry", "squadron", "corsair"):
        assert "gibraltar" not in _values(gv, "muslim", action, 1), action
    # with nobody outside it is a home space like the others
    assert "gibraltar" in _values(_gv(ctrl={"gibraltar": "castile"}), "spain", "militia", 1)


def test_oraact_1_the_papacys_enemies_stop_its_recruits_in_rome():
    gv = _gv(_u("rome", "north_africa", 4), papacy_ally="france", peace=[("france", "north_africa")],
             tm_sieges=_siege("rome", "muslim", ["north_africa"], "france"))
    gv["tm_markers"] = [m for m in gv["tm_markers"] if not (m.get("space") == "rome" and "papa" in str(m.get("ctype")))]
    assert not E.at_war(gv, "france", "north_africa")
    assert "rome" not in _values(gv, "france", "regular", 4) and "ravenna" in _values(gv, "france", "regular", 4)


def test_oraact_2_only_the_enemies_of_the_power_that_recruits_count():
    gv = _gv(_u("tangier", "aragon", 1), ctrl={"tangier": "north_africa"}, allied=[("north_africa", "spain")],
             war=[("nasrid", "spain")], muley_hacen_zahara=True)
    assert "tangier" in _values(gv, "muslim", "regular", 6)
    assert "tangier" not in _values(_gv(_u("tangier", "aragon", 1), ctrl={"tangier": "north_africa"},
                                        war=[("north_africa", "spain")]), "muslim", "regular", 6)


# ── the Nasrids and the Moriscos (12.1, 20.1) ────────────────────────────────

def test_fixpow_3_a_nasrid_key_is_always_a_source_of_the_line():
    held = {s: "castile" for s in NASRID_NON_KEYS}
    gv = _gv(_u("loja", "nasrid", 2), ctrl=dict(held, granada="nasrid", malaga="nasrid", almeria="nasrid", zahara="castile",
                                                gibraltar="castile"),
             war=[("nasrid", "spain")], muley_hacen_zahara=True)
    gv["tm_markers"] = [m for m in gv["tm_markers"] if not (m.get("kind") == "unit" and m.get("space") != "loja")]
    assert AS.has_loc(gv, 3, ["nasrid"], "loja") and "loja" in _values(gv, "muslim", "control", 3)
    # a fortress with a Nasrid marker is none: it lost the home property
    gv = _gv(ctrl={**held, **{k: "castile" for k in ("granada", "malaga", "almeria")}}, war=[("nasrid", "spain")])
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("kind") not in ("unit", "leader") and not (
        m.get("kind") == "control" and m.get("space") == "alhama")] + [{"kind": "control", "space": "alhama", "power": "nasrid"}]
    assert not AS.has_loc(gv, 3, ["nasrid"], "loja")


def test_fixpow_4_the_moriscos_take_spaces_whatever_north_africa_is_to_spain():
    for rel in ({}, {"allied": [("north_africa", "spain")]}, {"war": [("north_africa", "spain")]}):
        gv = _gv(_moor("almeria", 1), ctrl=dict({s: "castile" for s in NASRID_NON_KEYS}, almeria="nasrid", granada="castile",
                                                malaga="castile"), nasrids_surrender=True, muley_hacen_zahara=True, **rel)
        gv["tm_markers"] = [m for m in gv["tm_markers"] if not (m.get("kind") == "unit" and m.get("space") != "almeria")]
        assert "albox" not in _values(_impulse(gv, 5, "muslim"), "muslim", "control"), "only with a resource's CP"
        gv = _by_resource(gv, "muslim")
        assert "albox" in _values(gv, "muslim", "control"), rel
        after, rep = A.execute(gv, 5, "muslim", "control", "albox")
        assert rep["morisco"] and E.board(after, 5).player_of(E.board(after, 5).controller("albox")) == "muslim"
        assert "jerez" not in _values(gv, "muslim", "control")
