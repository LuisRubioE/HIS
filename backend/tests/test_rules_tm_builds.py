"""TM: where units are raised besides the home spaces (castle/games/tm/actions.py):
a Foreign War card in progress (20.9), Castile's militia in Brittany (20.9), an
allied minor's regulars and squadrons (21.3), the Papal regulars under Threat to
Rome (21.7); each unit from the force pool, the stack re-made (17.1, 5.3)."""
import pytest

from app.castle.games.tm import actions as A
from tests.test_rules_tm_actions import _gv


def _vals(gv, player, action, turn=3):
    return [o["value"] for o in A.choices(gv, turn, player, action)]


def _bretons(gv, n):
    for _ in range(n):
        gv["tm_markers"].append({"kind": "unit", "space": "war_brittany", "ctype": "independent.reg.2-1", "v": 1})


def _strength(gv, sid, power):
    from app.castle.games.tm import engagement as E
    f = E.land_at(gv, sid).get(power)
    return E.n_units(f["units"]) if f else 0


def _no_control(gv, *sids):
    gv["tm_markers"] = [m for m in gv["tm_markers"] if not (m.get("kind") == "control" and m.get("space") in sids)]


# ── Foreign War cards (20.9) ────────────────────────────────────────────────

def test_france_builds_on_a_foreign_war_in_progress_only():
    gv = _gv()
    assert "war_brittany" not in _vals(gv, "france", "regular")          # no war: no Bretons on the card
    _bretons(gv, 5)
    for act in ("regular", "militia", "cavalry", "artillery"):
        assert "war_brittany" in _vals(gv, "france", act), act
    assert "war_brittany" not in _vals(gv, "portugal", "regular")
    gv2, _r = A.execute(gv, 3, "france", "regular", "war_brittany")
    gv3, _r = A.execute(gv2, 3, "france", "regular", "war_brittany")
    assert _strength(gv3, "war_brittany", "france") == 2
    fr = [m for m in gv3["tm_markers"] if m.get("space") == "war_brittany" and m.get("ctype", "").startswith("france.")]
    assert len(fr) == 1 and fr[0]["ctype"] == "france.inf.2" and fr[0]["face"] == "R"   # 1 + 1 makes a 2 (5.3)


def test_the_cards_limits_when_known(monkeypatch):
    gv = _gv()
    _bretons(gv, 5)
    monkeypatch.setitem(A.FW_LIMITS, "war_brittany", (2, 2))
    homes = [v for v in _vals(gv, "france", "regular") if v != "war_brittany"]
    assert _vals(gv, "france", "regular") == ["war_brittany"]               # under the minimum: the war first
    assert homes == []
    gv2, _r = A.execute(gv, 3, "france", "militia", "war_brittany")
    gv3, _r = A.execute(gv2, 3, "france", "militia", "war_brittany")
    assert "war_brittany" not in _vals(gv3, "france", "regular")            # at the maximum
    assert _vals(gv3, "france", "regular")                                  # the home spaces again
    with pytest.raises(A.Refused):
        A.execute(gv3, 3, "france", "regular", "war_brittany")


def test_portugal_builds_on_tribal_insurrection():
    gv = _gv()
    for _ in range(4):
        gv["tm_markers"].append({"kind": "unit", "space": "tribal_insurrection", "ctype": "tribal.reg.2-1", "v": 1})
    assert "tribal_insurrection" in _vals(gv, "portugal", "regular")
    assert "tribal_insurrection" not in _vals(gv, "france", "regular")
    gv2, _r = A.execute(gv, 3, "portugal", "cavalry", "tribal_insurrection")
    assert _strength(gv2, "tribal_insurrection", "portugal") == 1


def test_castile_militia_in_brittany_two_an_impulse_never_more_than_bretons():
    gv = _gv()
    assert "war_brittany" not in _vals(gv, "spain", "militia")
    _bretons(gv, 3)
    assert "war_brittany" in _vals(gv, "spain", "militia")
    assert "war_brittany" not in _vals(gv, "spain", "regular")              # militia only
    gv, _r = A.execute(gv, 3, "spain", "militia", "war_brittany")
    gv, _r = A.execute(gv, 3, "spain", "militia", "war_brittany")
    assert _strength(gv, "war_brittany", "castile") == 2
    assert "war_brittany" not in _vals(gv, "spain", "militia")              # two this impulse
    gv["tm_impulse"]["log"].append({"n": 2, "player": "spain", "kind": "ops", "card": "y", "cp": 3})
    assert "war_brittany" in _vals(gv, "spain", "militia")                  # a new impulse
    gv, _r = A.execute(gv, 3, "spain", "militia", "war_brittany")
    assert _strength(gv, "war_brittany", "castile") == 3
    assert "war_brittany" not in _vals(gv, "spain", "militia")              # as many as the Bretons


# ── allied minors (21.3) and Threat to Rome (21.7) ──────────────────────────

def test_an_allied_minor_raises_regulars_and_squadrons_from_its_counter_mix():
    gv = _gv()
    assert "venice" not in _vals(gv, "france", "regular")
    gv["tm_minors"] = {"venice": {"control": "france"}}
    assert {"venice", "verona"} <= set(_vals(gv, "france", "regular"))
    assert "venice" not in _vals(gv, "spain", "regular")
    assert "venice" in _vals(gv, "france", "squadron") and "verona" not in _vals(gv, "france", "squadron")
    gv2, _r = A.execute(gv, 3, "france", "regular", "verona")
    assert any(m.get("space") == "verona" and m.get("ctype") == "venice.reg.2-1" for m in gv2["tm_markers"])
    gv3, _r = A.execute(gv, 3, "france", "squadron", "venice")
    assert any(m.get("space") == "venice" and m.get("ctype") == "venice.ns" for m in gv3["tm_markers"])
    for _ in range(4):                                                     # the four Venetian counters in use
        gv["tm_markers"].append({"kind": "unit", "space": "zara", "ctype": "venice.reg.2-1", "v": 2})
    with pytest.raises(A.Refused):
        A.execute(gv, 3, "france", "regular", "verona")


def test_threat_to_rome_lets_a_christian_raise_papal_regulars():
    gv = _gv()
    _no_control(gv, "rome", "ravenna", "ancona")
    assert not A.threat_to_rome(gv, 3)
    assert "rome" not in _vals(gv, "spain", "regular")
    gv["tm_markers"].append({"kind": "unit", "space": "sasari", "ctype": "north_africa.inf.1", "v": 1, "face": "R"})
    assert A.threat_to_rome(gv, 3)
    assert {"rome", "ravenna", "ancona"} <= set(_vals(gv, "spain", "regular"))
    assert "rome" in _vals(gv, "france", "regular") and "rome" not in _vals(gv, "muslim", "regular")
    gv2, _r = A.execute(gv, 3, "spain", "regular", "rome")
    assert any(m.get("space") == "rome" and m.get("ctype") == "papacy.reg.2-1" for m in gv2["tm_markers"])
    borgia = dict(gv, tm_markers=gv["tm_markers"] + [{"kind": "leader", "id": "borgia", "space": "florence"}])
    assert not A.threat_to_rome(borgia, 3)
    allied = dict(gv, papacy_ally="france")
    assert not A.threat_to_rome(allied, 3)
    assert "rome" in _vals(allied, "france", "regular") and "rome" not in _vals(allied, "spain", "regular")


# ── the power that is built ─────────────────────────────────────────────────

def test_after_the_nasrid_surrender_the_old_nasrid_homes_raise_castilians():
    gv = _gv()
    gv["nasrids_surrender"] = True
    _no_control(gv, "baza")
    gv["tm_markers"].append({"kind": "control", "space": "baza", "power": "castile", "shape": "square"})
    assert "baza" in _vals(gv, "spain", "cavalry")
    assert A.cost_for(gv, 3, "spain", "cavalry", "baza") == 3                # not the Nasrids' 2
    gv2, _r = A.execute(gv, 3, "spain", "cavalry", "baza")
    assert any(m.get("space") == "baza" and m.get("ctype") == "castile.cav.2-1" for m in gv2["tm_markers"])


def test_a_refused_squadron_says_where_the_counters_are():
    """17.1: the four French squadron counters; the refusal names where they are."""
    gv = _gv()
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("ctype") != "france.ns"]
    for sid in ("england_garrison", "turn_track", "marseille", "bordeaux"):
        gv["tm_markers"].append({"kind": "unit", "space": sid, "ctype": "france.ns", "v": 1, "face": "S"})
    with pytest.raises(A.Refused) as e:
        A.execute(gv, 3, "france", "squadron", "marseille")
    msg = str(e.value)
    assert "4 of its 4 counters are in use" in msg and "Garrison against England" in msg and "Marseille" in msg
