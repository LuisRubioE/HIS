"""TM: an active minor power's units belong to the major power it is allied to (the
printed rulebook 9.2, 21.2, 21.3, 21.7), and what each allied player does on his own
(9.2, 13.3, 15). The audit of 25 Dec 2026, causes 1 and 2 of its section 3."""
import copy
from types import SimpleNamespace

import pytest

from app.castle import deck_engine as de
from app.castle.games.tm import actions as AC
from app.castle.games.tm import assault as A
from app.castle.games.tm import battle as B
from app.castle.games.tm import diplomacy as DIP
from app.castle.games.tm import engagement as E
from app.castle.games.tm import events as EV
from app.castle.games.tm import movecheck as C
from app.castle.games.tm import naval as N
from app.castle.games.tm import papal_front as PF
from app.castle.games.tm import piracy as P
from app.castle.games.tm import sieges as SG
from tests.test_rules_tm_engagement import D, Fake, _board, _walk

REG = {"navarre": "navarre.reg.2-1", "genoa": "genoa.reg.2-1", "venice": "venice.reg.2-1", "papacy": "papacy.reg.2-1",
       "france": "france.inf.1", "aragon": "aragon.inf.1", "nasrid": "nasrid.inf.1", "independent": "independent.reg.2-1",
       "guanche": "guanche.reg.1", "morisco": "morisco.reg.2-1"}


def _gv(*markers, wars=(), allied=(), peace=(), minors=None, control=None, **units):
    """The set-up's control markers and these units; wars, allied and peace: pairs of the chart."""
    gv = _board(**{p: [(s, n, REG.get(p)) for s, n in at] for p, at in units.items()})
    pairs = [(a, b, "back") for a, b in wars] + [(a, b, "front") for a, b in allied]
    slots = {DIP._slot(*p[:2]) for p in [*pairs, *peace]}
    gv["tm_markers"] = [m for m in gv["tm_markers"] if not (m.get("type") == "allied" and m.get("space") in slots)]
    gv["tm_markers"] += [{"kind": "piece", "type": "allied", "face": f, "space": DIP._slot(a, b)} for a, b, f in pairs]
    gv["tm_markers"] += list(markers)
    gv["tm_minors"] = {m: {"control": c} for m, c in (minors or {}).items()}
    for sid, power in (control or {}).items():
        de._tm_set_control(gv["tm_markers"], D, sid, power)
    return gv


def _ship(loc, power, face="S"):
    return {"kind": "unit", "space": loc, "ctype": f"{power}.ns", "v": 1, "face": face}


def _picks(gv, sid, *powers):
    return E.picks_of(gv, sid, list(powers))


# ── the decision, in one place: major_of, at_war, friendly ───────────────────

def test_an_active_minor_shares_the_wars_of_its_ally_both_ways():
    gv = _gv(wars=[("spain", "france")], minors={"genoa": "france", "naples": "spain"})
    assert E.major_of(gv, "genoa") == "france" and E.major_of(gv, "venice") == "venice"
    for a, b in (("aragon", "genoa"), ("castile", "genoa"), ("naples", "france"), ("naples", "genoa")):
        assert E.at_war(gv, a, b) and E.at_war(gv, b, a), (a, b)
        assert not E.friendly(gv, a, b)
    assert not E.at_war(gv, "portugal", "genoa")                          # Portugal is not in that war
    assert not E.at_war(gv, "genoa", "france") and E.friendly(gv, "genoa", "france")
    assert DIP.relation(gv, "spain", "genoa") is None                     # the chart itself is read as it stands


def test_an_inactive_minor_has_only_its_own_wars_and_no_friends():
    gv = _gv(wars=[("spain", "france"), ("spain", "genoa")], peace=[("spain", "portugal")])
    assert E.at_war(gv, "castile", "genoa") and not E.at_war(gv, "france", "genoa")
    assert not E.friendly(gv, "genoa", "venice") and not E.at_war(gv, "genoa", "venice")
    # 21.2 step 5: activated, its At War markers come off; one left on the chart counts for nothing
    gv["tm_minors"] = {"genoa": {"control": "portugal"}}
    assert DIP.relation(gv, "spain", "genoa") == "war" and not E.at_war(gv, "castile", "genoa")


def test_the_sides_of_one_player_never_fight_and_the_locked_wars_stay():
    gv = _gv(minors={"navarre": "spain", "naples": "spain", "genoa": "nasrid", "venice": "north_africa", "florence": "portugal"})
    for a, b in (("castile", "aragon"), ("castile", "navarre"), ("navarre", "naples"), ("genoa", "venice"), ("nasrid", "venice")):
        assert not E.at_war(gv, a, b) and E.friendly(gv, a, b), (a, b)
    assert E.at_war(gv, "castile", "beltranejos") and E.at_war(gv, "naples", "beltranejos")      # 9.4, Spain's minor too
    assert not E.at_war(gv, "independent", "castile") and not E.friendly(gv, "independent", "castile")   # 2.2


def test_a_minor_is_friendly_to_its_allys_allies():
    gv = _gv(allied=[("portugal", "france")], minors={"genoa": "france"})
    assert E.friendly(gv, "portugal", "genoa") and E.friendly(gv, "genoa", "portugal")
    assert not E.friendly(gv, "castile", "genoa")


def test_the_papacys_wars_are_its_own():
    """21.7: "always tracked independently"; Spain's Genoa is in Spain's war with it."""
    gv = _gv(wars=[("spain", "papacy"), ("portugal", "france")], minors={"genoa": "spain"})
    gv["papacy_ally"] = "france"
    assert E.at_war(gv, "castile", "papacy") and E.at_war(gv, "genoa", "papacy")
    assert not E.at_war(gv, "portugal", "papacy")                         # the war with France is not one with the Papacy
    assert PF.front(gv, "genoa", "france", "rome") and not PF.front(gv, "genoa", "france", "genoa")


def test_control_goes_to_a_power_with_a_marker():
    gv = _gv(minors={"venice": "portugal", "genoa": "nasrid"})
    assert [E.control_power(gv, q) for q in ("venice", "genoa", "morisco", "aragon")] == ["portugal", "nasrid", "nasrid", "aragon"]
    assert E.control_power(gv, "papacy") == "papacy"
    assert E.control_power(dict(gv, papacy_ally="france"), "papacy") == "france"
    assert E.control_power(dict(gv, tm_papal_muslim=True), "papacy") == "papacy"


# ── MINORS-1, DIPLO-2, MOVE-1: land ──────────────────────────────────────────

def test_an_enemys_ally_is_attacked_and_attacks():
    gv = _gv(wars=[("spain", "france")], minors={"genoa": "france"}, aragon=[("lucca", 4)], genoa=[("genoa", 1)],
             control={"genoa": "france", "lucca": "spain"})
    picks = _picks(gv, "lucca", "aragon")
    assert not C.check(gv, 1, "lucca", "genoa", picks)["hard"]
    assert set(E.defenders_in(gv, "genoa", ["aragon"])) == {"genoa"}
    assert E.needs_sequence(gv, 1, "lucca", "genoa", picks)
    back = _picks(gv, "genoa", "genoa")
    assert not C.check(gv, 1, "genoa", "lucca", back)["hard"] and E.mover_player(gv, back) == "france"
    # at peace, it is refused as before
    peace = _gv(peace=[("spain", "france")], minors={"genoa": "france"}, aragon=[("lucca", 4)], genoa=[("genoa", 1)],
                control={"genoa": "france", "lucca": "spain"})
    assert C.check(peace, 1, "lucca", "genoa", picks)["hard"]


def test_an_allied_minor_intercepts_for_its_ally():
    gv = _gv(wars=[("spain", "france")], minors={"navarre": "france"}, aragon=[("zaragoza", 2)], navarre=[("tudela", 2)],
             control={"tudela": "france"})
    cands = E.intercept_candidates(gv, 1, "zaragoza", "vitoria", ["aragon"], "spain")
    assert [(c["player"], c["space"], c["powers"]) for c in cands] == [("france", "tudela", ["navarre"])]


def test_the_ally_of_an_enemy_standing_there_intercepts_too():
    """MOVE-23, 13.1: "Adjacent units from a power with units in the space are also considered as enemy units"."""
    gv = _gv(allied=[("spain", "portugal")], wars=[("north_africa", "portugal")], control={"talavera": "portugal"},
             portugal=[("talavera", 1)], castile=[("talavera", 1), ("trujillo", 4)], north_africa=[("calatrava", 3)])
    assert set(E.defenders_in(gv, "talavera", ["north_africa"])) == {"portugal", "castile"}
    cands = E.intercept_candidates(gv, 1, "calatrava", "talavera", ["north_africa"], "muslim")
    assert [(c["player"], c["space"]) for c in cands] == [("spain", "trujillo")]
    # with no Castilian there, it is not Castile's fight
    gv["tm_markers"] = [m for m in gv["tm_markers"] if not (m.get("space") == "talavera" and m.get("ctype") == "castile.inf.1")]
    assert not E.intercept_candidates(gv, 1, "calatrava", "talavera", ["north_africa"], "muslim")


def test_avoid_battle_one_attempt_for_each_major_power_with_its_minors():
    """MOVE-27, 13.3 and 9.2."""
    gv = _gv(minors={"navarre": "france", "naples": "spain"})
    g = E.avoid_groups(gv, "tudela", ["navarre", "france"])
    assert g == [{"player": "france", "powers": ["france", "navarre"]}]
    assert [x["powers"] for x in E.avoid_groups(gv, "baza", ["nasrid", "north_africa"])] == [["nasrid"], ["north_africa"]]
    assert [x["powers"] for x in E.avoid_groups(gv, "baza", ["nasrid", "morisco"])] == [["nasrid", "morisco"]]
    led = dict(gv, tm_markers=gv["tm_markers"] + [{"kind": "leader", "space": "baza", "id": "boabdil"}])
    assert len(E.avoid_groups(led, "baza", ["nasrid", "north_africa"])) == 1      # a Nasrid leader commands both (5.1)
    assert [x["powers"] for x in E.avoid_groups(gv, "gaeta", ["aragon", "castile", "naples"])] == [["aragon", "naples"], ["castile"]]


def test_two_powers_of_a_player_avoid_battle_apart():
    gv = _gv(castile=[("zahara", 2)], nasrid=[("setenil", 1)], north_africa=[("setenil", 1)], wars=[("spain", "nasrid"),
             ("spain", "north_africa")], control={"zahara": "spain"})
    port = Fake(gv, dice=[1] * 40)
    asked = []

    def avoid(st):
        asked.append(st["pending"].get("powers") or st["avoiders"][st["ai"]]["powers"])
        return "decline", {}
    _walk(port, E.start(port, "zahara", "setenil", _picks(gv, "zahara", "castile"), by="t"), {"avoid": avoid})
    assert asked == [["nasrid"], ["north_africa"]] or asked == [["north_africa"], ["nasrid"]]


# ── NAVAL-1: at sea ──────────────────────────────────────────────────────────

def test_at_sea_a_minors_ships_are_their_allys():
    gv = _gv(_ship("tyrrhenian", "naples"), _ship("lion", "france"), wars=[("spain", "france")], minors={"naples": "spain"})
    assert N.naval_war(gv, "france", "naples") and N.enemies_at(gv, "tyrrhenian", ["france"], "france") == ["naples"]
    assert N.needs_sequence(gv, 1, "lion", "tyrrhenian", [{"cls": "france|ns|S", "n": 1}])
    assert N.player_powers_at(gv, "tyrrhenian", "spain") == ["naples"]


def test_a_minors_ships_and_its_allys_are_one_stack_to_fight():
    gv = _gv(_ship("lion", "france"), _ship("barbary", "spain"), _ship("barbary", "naples"),
             wars=[("spain", "france")], minors={"naples": "spain"})
    port = Fake(gv, dice=[1] * 40)
    st = N.start(port, "lion", "barbary", [{"cls": "france|ns|S", "n": 1}], by="t")
    from tests.test_rules_tm_naval import _walk as walk
    walk(port, st, {})
    assert len(port.logged("tm_naval_combat")) == 1                       # not one combat for each of them
    assert len(port.logged("tm_naval_roll")[0]["defender"]["dice"]) == 4  # two squadrons


def test_an_allied_minors_port_shelters_its_allys_ships_and_not_others():
    gv = _gv(_ship("lion", "france"), _ship("lion", "spain"), minors={"genoa": "france"}, control={"genoa": "france"})
    assert not C.check(gv, 1, "lion", "genoa", [{"cls": "france|ns|S", "n": 1}])["hard"]
    assert C.check(gv, 1, "lion", "genoa", [{"cls": "spain|ns|S", "n": 1}])["hard"]


# ── PIRACY-13 ────────────────────────────────────────────────────────────────

def test_piracy_counts_the_allied_minors_ships_for_both_sides():
    gv = _gv(_ship("lion", "genoa"), wars=[("spain", "france")], minors={"genoa": "france"}, control={"genoa": "france"})
    req = {r["code"]: r["ok"] for r in P.requirements(gv, 1, "lion", "france", "spain", False)}
    assert req["ships"] and req["war"]
    pirate = _gv(_ship("lion", "spain"), _ship("genoa", "genoa"), wars=[("spain", "france")], minors={"genoa": "france"},
                 control={"genoa": "france"})
    alike = _gv(_ship("lion", "spain"), _ship("genoa", "france"), wars=[("spain", "france")], minors={"genoa": "france"},
                control={"genoa": "france"})
    assert P.defence_dice(pirate, 1, "lion", "spain", "france", False) == P.defence_dice(alike, 1, "lion", "spain", "france", False)
    assert P.defence_dice(pirate, 1, "lion", "spain", "france", False)["ships"] == 1
    assert P.award_caps(pirate, 1, "lion", "spain", "france", 0, False)["ship"] == 1
    alone = dict(pirate, tm_minors={})                                    # inactive: nobody's
    assert P.award_caps(alone, 1, "lion", "spain", "france", 0, False)["ship"] == 0


# ── BATTLE-1, 16, 21: the field battle ───────────────────────────────────────

@pytest.mark.parametrize("sid,holder,units,expect", [
    ("loja", "spain", {"castile": [("loja", 2)]}, True),                  # a Spanish marker, not Castile's
    ("vitoria", None, {"aragon": [("vitoria", 2)]}, True),                # Castile's, held by Aragonese
    ("nice", "france", {"genoa": [("nice", 2)]}, True),                   # France's, held by its Genoese
    ("nice", "portugal", {"genoa": [("nice", 2)]}, False),                # not the defender's
])
def test_the_strategic_die_is_the_defending_players(monkeypatch, sid, holder, units, expect):
    gv = _gv(minors={"genoa": "france"}, control={sid: holder} if holder else None, **units)
    frm = E.neighbours(sid)[0]
    monkeypatch.setattr(E, "defenders_in", lambda g, *a: E.land_at(g, sid))         # whoever is there defends
    st = B.init(Fake(gv), {"id": 1, "mover": "muslim", "powers": ["nasrid"], "from": frm, "to": sid, "turn": 1, "picks": []})
    assert st["battle"]["strategic"] is expect


def test_the_odd_loss_between_two_powers_of_a_player_is_a_die():
    """BATTLE-21, 9.2: "roll randomly to see who suffers any odd loss"."""
    gv = _gv(castile=[("loja", 3)], aragon=[("loja", 2)])
    for die, want in ((1, {"aragon": 1, "castile": 2}), (2, {"aragon": 2, "castile": 1})):
        assert B.loss_quota(gv, "loja", ["castile", "aragon"], 3, False, True, lambda n, why: [die]) == want
    no_die = lambda n, why: pytest.fail("no odd loss: no die")
    assert B.loss_quota(gv, "loja", ["castile", "aragon"], 4, False, True, no_die) == {"aragon": 2, "castile": 2}
    assert B.loss_quota(gv, "loja", ["castile", "aragon"], 5, False, True, no_die) == {"aragon": 2, "castile": 3}   # "until eliminated"
    assert B.loss_quota(gv, "loja", ["castile"], 3, False, True, no_die) is False
    q = {"aragon": 1, "castile": 2}
    pick = lambda c, a: [{"cls": "castile|inf|R", "n": c}, {"cls": "aragon|inf|R", "n": a}]
    assert B.why_illegal(gv, "loja", ["castile", "aragon"], 3, False, pick(2, 1), True, q) is None
    assert "die" in B.why_illegal(gv, "loja", ["castile", "aragon"], 3, False, pick(1, 2), True, q)
    # a battle saved before: the even split, either way round
    assert B.why_illegal(gv, "loja", ["castile", "aragon"], 3, False, pick(1, 2), True, True) is None


def test_a_minors_losses_make_up_the_quota_of_either_power():
    gv = _gv(castile=[("loja", 1)], aragon=[("loja", 1)], navarre=[("loja", 2)], minors={"navarre": "spain"})
    q = {"castile": 1, "aragon": 1}
    assert B.why_illegal(gv, "loja", ["castile", "aragon", "navarre"], 2, False, [{"cls": "navarre|reg|", "n": 2}], True, q) is None


def _queue(gv, powers, n, dice, first_cav=True):
    port = Fake(gv, dice=dice)
    st = {"id": 1, "to": "loja", "battle": {"att": {"powers": ["nasrid"]}, "def": {"powers": powers}}}
    B._queue_losses(port, st, "def", n, first_cav, "b_capture")
    return st["loss_queue"]


def test_one_cavalry_first_for_the_side_not_one_for_each_ally():
    """BATTLE-16 (b), 14 step 8: "the first casualty it must take is a cavalry unit"."""
    gv = _gv(castile=[("loja", 2)], france=[("loja", 2)])
    gv["tm_markers"] += [{"kind": "unit", "space": "loja", "ctype": "castile.cav.2-1", "v": 1},
                         {"kind": "unit", "space": "loja", "ctype": "france.cav.2-1", "v": 1}]
    q = _queue(gv, ["castile", "france"], 2, dice=[2])
    assert sorted((x["n"], x["first_cav"]) for x in q) == [(1, False), (1, True)]
    # only Castile has cavalry: a lone loss is hers, whoever the die for the odd loss named
    gv["tm_markers"] = [m for m in gv["tm_markers"] if m.get("ctype") != "france.cav.2-1"]
    for die in (1, 2):
        q = _queue(gv, ["castile", "france"], 1, dice=[die])
        assert [(x["player"], x["n"], x["first_cav"]) for x in q] == [("spain", 1, True)]


def test_arquebusiers_take_the_charge_and_its_obligation_away():
    """BATTLE-16 (a): no dice from the charge, no cavalry first."""
    b = {"charge": {"att": True, "def": False}, "cards": {"att": [], "def": ["TM-042"]}}
    assert not B._charged(b, "att") and B._charged(dict(b, cards={"att": [], "def": []}), "att")


# ── BATTLE-5, 14: the assault ────────────────────────────────────────────────

def test_an_assault_by_an_allied_minor_gives_the_space_to_its_ally():
    gv = _gv(minors={"venice": "portugal"}, portugal=[("avila", 1)], venice=[("avila", 3)])
    for powers in (["portugal", "venice"], ["venice"]):
        g = SG.record(gv, "avila", "portugal", powers, None, [], 1, 0)
        st = {"to": "avila", "turn": 1, "mover": "portugal", "picks": _picks(gv, "avila", *powers),
              "battle": {"att": {"player": "portugal", "powers": powers}, "def": {"players": [], "powers": []}}}
        new, rep = A._take(g, st)
        assert E.board(new, 1).controller("avila") == "portugal" and rep["control"] == "Portugal"
        done, ev = SG.check(new, 1)
        assert "avila" not in done["tm_sieges"] and ev[0]["result"] == "taken"


def test_the_blockade_counts_the_allied_minors_squadrons_once():
    gv = _gv(_ship("tyrrhenian", "venice"), _ship("tyrrhenian", "venice"), _ship("tyrrhenian", "france"), _ship("tyrrhenian", "spain"),
             minors={"venice": "france"})
    assert A.squadrons(gv, "tyrrhenian", "france") == 3 and A.squadrons(gv, "tyrrhenian", "venice") == 3
    assert A.squadrons(gv, "tyrrhenian", "france", "venice") == 3 and A.squadrons(gv, "tyrrhenian", "castile", "aragon") == 1
    inactive = dict(gv, tm_minors={})
    assert A.squadrons(inactive, "tyrrhenian", "france") == 1 and A.squadrons(inactive, "tyrrhenian", "venice") == 2


# ── BATTLE-12: two allied besiegers ──────────────────────────────────────────

def _two(portugal, france, castile, **kw):
    gv = _gv(allied=[("portugal", "france")], wars=[("spain", "france"), ("spain", "portugal")],
             portugal=[("avila", portugal)], france=[("avila", france)], castile=[("avila", castile)], **kw)
    return SG.record(gv, "avila", "portugal", ["portugal"], "spain", ["castile"], 1, 1)


def _row(gv, player, power, code, impulse=3):
    return {r["code"]: r["ok"] for r in A.requirements(gv, 1, "avila", player, [power], _picks(gv, "avila", power), impulse)}[code]


def test_each_allied_besieger_counts_and_assaults_on_its_own():
    gv = SG.record(_two(4, 4, 3), "avila", "france", ["france"], "spain", ["castile"], 1, 2)
    s = gv["tm_sieges"]["avila"]
    assert s["besieger"] == "portugal" and [x["besieger"] for x in s["allies"]] == ["france"]
    assert SG.check(gv, 1) == (gv, [])
    assert _row(gv, "france", "france", "siege") and _row(gv, "portugal", "portugal", "siege") and not _row(gv, "spain", "castile", "siege")
    # each from its own impulse, one assault each
    assert not _row(gv, "france", "france", "previous", impulse=2) and _row(gv, "portugal", "portugal", "previous", impulse=2)
    gv = SG.put(gv, "avila", "france", dict(SG.siege_of(gv, "avila", "france"), assaults=[3], assault_turn=1))
    assert not _row(gv, "france", "france", "once") and _row(gv, "portugal", "portugal", "once")
    assert SG.inside_powers(gv, "avila", SG.outside_powers(gv["tm_sieges"]["avila"])) == ["castile"]


def test_two_allied_stacks_do_not_add_up_to_hold_a_siege():
    """The audit's case: 2 and 2 around 3."""
    new, ev = SG.check(_two(2, 2, 3), 1)
    assert "avila" not in new["tm_sieges"]
    assert sorted((e["besieger"], e["result"]) for e in ev) == [("france", "broken"), ("portugal", "broken")]


def test_the_ally_who_outnumbers_them_stays_when_the_other_breaks():
    gv = SG.record(_two(2, 4, 3), "avila", "france", ["france"], "spain", ["castile"], 1, 2)
    new, ev = SG.check(gv, 1)
    assert [(e["besieger"], e["result"]) for e in ev] == [("portugal", "broken")]
    assert new["tm_sieges"]["avila"]["besieger"] == "france" and "allies" not in new["tm_sieges"]["avila"]
    assert E._besieged(new, "avila", "castile")


def test_a_siege_saved_with_both_powers_becomes_two():
    gv = _two(4, 4, 3)
    gv["tm_sieges"]["avila"]["powers"] = ["portugal", "france"]           # as check() joined them before
    new, ev = SG.check(gv, 1)
    s = new["tm_sieges"]["avila"]
    assert ev == [] and s["powers"] == ["portugal"] and s["allies"][0]["powers"] == ["france"]
    assert s["allies"][0]["since_impulse"] == 1
    assert SG.check(new, 1)[0]["tm_sieges"] == new["tm_sieges"]


def test_a_minor_and_its_ally_still_besiege_as_one():
    gv = _gv(minors={"genoa": "portugal"}, portugal=[("avila", 2)], genoa=[("avila", 2)], castile=[("avila", 3)])
    gv = SG.record(gv, "avila", "portugal", ["portugal"], "spain", ["castile"], 1, 1)
    new, ev = SG.check(gv, 1)
    assert ev == [] and new["tm_sieges"]["avila"]["powers"] == ["portugal", "genoa"] and "allies" not in new["tm_sieges"]["avila"]


def test_an_ally_who_enters_a_besieged_space_lays_his_own_siege():
    gv = _two(2, 0, 1)
    frm = next(s for s in E.neighbours("avila", passes=False))
    de._tm_set_control(gv["tm_markers"], D, frm, "france")
    gv["tm_markers"] += [{"kind": "unit", "space": frm, "ctype": "france.inf.1", "v": 1, "face": "R"} for _ in range(3)]
    port = Fake(gv, dice=[1] * 40)
    st = _walk(port, E.start(port, frm, "avila", _picks(gv, frm, "france"), by="t"), {})
    assert st["step"] == "done"
    s = port._gv["tm_sieges"]["avila"]
    assert s["besieger"] == "portugal" and [x["besieger"] for x in s["allies"]] == ["france"]
    assert port.logged("tm_siege_start")[0]["besieger"] == "france"
    # begun by hand too, once; an enemy of the besiegers may not
    with pytest.raises(E.Refused, match="already"):
        SG.begin(port._gv, 1, "avila", "france")


def test_an_immediate_assault_is_from_ones_own_siege():
    gv = SG.record(_two(4, 4, 3), "avila", "france", ["france"], "spain", ["castile"], 1, 5)
    assert A.immediate_problem(gv, 1, "avila", "TM-052", 5, "france")["ok"]
    assert not A.immediate_problem(gv, 1, "avila", "TM-052", 5, "portugal")["ok"]


# ── MOVE-2, MOVE-5, MINORS-10: control and unrest (12.2, 12.4) ───────────────

def _values(gv, player, action):
    return [o["value"] for o in AC.choices(gv, 1, player, action)]


def test_an_allied_minors_units_control_spaces_for_their_ally():
    gv = _gv(minors={"genoa": "france"}, genoa=[("nice", 2)], control={"genoa": "france"})
    assert "nice" in _values(gv, "france", "control") and "nice" not in _values(gv, "spain", "control")
    assert "nice" not in _values(dict(gv, tm_minors={}), "france", "control")


def test_and_they_remove_unrest():
    gv = _gv({"kind": "status", "type": "unrest", "space": "tudela"}, minors={"navarre": "france"}, navarre=[("tudela", 2)],
             control={"tudela": "france"})
    assert _values(gv, "france", "unrest") == ["tudela"]


def test_adjacent_independents_do_not_bar_the_way_but_the_guanches_do():
    """MOVE-5, 2.2."""
    ships = [_ship(z, "spain") for z in ("barbary", "balearic", "lion", "tyrrhenian") if z in D["seas"]]    # the line home (12.1)
    base = dict(aragon=[("genoa", 2)], control={"genoa": "spain", "lucca": "independent"})
    assert "lucca" in _values(_gv(*ships, **base), "spain", "control")
    near = next(s for s in E.neighbours("lucca", passes=False) if s != "genoa")
    assert "lucca" in _values(_gv(*ships, independent=[(near, 2)], **base), "spain", "control")
    assert "lucca" not in _values(_gv(*ships, guanche=[(near, 1)], **base), "spain", "control")
    # an enemy's allied minor does bar it, and one at peace does not
    war = _gv(*ships, wars=[("spain", "france")], minors={"florence": "france", "venice": "france"}, venice=[(near, 1)], **base)
    assert "lucca" not in _values(war, "spain", "control")


def test_the_muslims_papal_units_take_spaces_with_papal_markers():
    """21.7: "Papal units can control spaces using their own control markers"."""
    gv = _gv(papacy=[("siena", 2)], control={"rome": "papacy"})
    gv["tm_papal_muslim"] = True
    assert "siena" in _values(gv, "muslim", "control") and "siena" not in _values(gv, "spain", "control")
    assert E.control_power(gv, "papacy") == "papacy"
    assert "siena" not in _values(dict(gv, tm_papal_muslim=False), "muslim", "control")


# ── WINTER-15 ────────────────────────────────────────────────────────────────

def test_the_plague_counts_allied_minors_and_moriscos():
    gv = _gv({"kind": "status", "type": "plague", "space": "pamplona"}, {"kind": "status", "type": "plague", "space": "setenil"},
             minors={"navarre": "france"}, navarre=[("pamplona", 2)], morisco=[("setenil", 1)], castile=[("setenil", 1)])
    for m in gv["tm_markers"]:
        if str(m.get("ctype")).startswith("morisco"):
            m.pop("face")                                                 # one kind of face, militia
    b = de._TmBoard(SimpleNamespace(game_variables=gv), 1)
    assert de._tm_plague_exposure(b, "france") == {"pamplona": {"units": 2, "leaders": [], "auto": True, "face": None}}
    assert de._tm_plague_exposure(b, "muslim")["setenil"]["units"] == 1 and de._tm_plague_exposure(b, "spain")["setenil"]["units"] == 1
    ms = copy.deepcopy(gv["tm_markers"])
    assert de._tm_remove_militia(ms, "france", "pamplona", 1, b, face=None, allies=True) == 1
    assert de._tm_remove_militia(ms, "muslim", "setenil", 1, b, face="M", allies=True) == 1
    left = {q: E.n_units(f["units"]) for s in ("pamplona", "setenil") for q, f in E.land_at({"tm_markers": ms}, s).items()}
    assert left == {"navarre": 1, "castile": 1}
    # the disbanding of 18.5 is of his own powers' militia and the Moriscos' (the owner's ruling of 25 Dec 2026)
    ms = copy.deepcopy(gv["tm_markers"])
    assert de._tm_remove_militia(ms, "muslim", "setenil", 1, b) == 1


# ── the other readers of a war ───────────────────────────────────────────────

def test_when_two_powers_go_to_war_the_minors_units_part_with_their_ally():
    gv = _gv(minors={"genoa": "france"}, wars=[("spain", "france")], aragon=[("genoa", 1)], genoa=[("genoa", 2)],
             control={"genoa": "france"})
    out = EV.separate_at_war(gv, 1, "spain", "france")
    assert out and set(E.land_at(gv, "genoa")) == {"genoa"}


def test_a_player_deploys_only_his_own_minors():
    from app.castle.games.tm import spring as S
    gv = _gv(allied=[("portugal", "france")], minors={"navarre": "portugal"}, navarre=[("lisbon", 2)], france=[("lisbon", 1)])
    game = SimpleNamespace(game_variables=gv, current_turn=1)
    got = lambda p: {E._power(m) for m in S._formation_candidates(game, p, "lisbon")}
    assert got("portugal") == {"navarre"} and got("france") == {"france"}


def test_the_papal_squadron_defends_its_ally_but_its_wars_are_not_his():
    """21.7: controlled by the ally "just like any minor power naval unit"; its war with Islam stays its own."""
    from tests.test_rules_tm_piracy import PFake
    gv = _gv(_ship("tyrrhenian", "north_africa", "C"), _ship("tyrrhenian", "papacy"), peace=[("north_africa", "france"), ("nasrid", "france")])
    gv["papacy_ally"] = "france"
    assert P._of(gv, ["france"]) == ["france", "papacy"] and P._of(dict(gv, papacy_ally="none"), ["france"]) == ["france"]
    # the Muslim at peace with France: the target's ships in the zone roll two dice each (peacetime), the Papal one too
    port = PFake(gv, dice=[1] * 40)
    st = {"id": 1, "turn": 1, "to": "tyrrhenian", "mover": "muslim", "target": "france", "kind": "piracy", "step": "p_roll"}
    P._roll(port, st)
    assert port.logged("tm_piracy_defence")[0]["from"]["in_zone"] == 2


def test_papal_units_do_not_avoid_battle_out_of_the_papal_spaces():
    gv = _gv(papacy=[("rome", 1)], france=[("rome", 1)])
    gv["papacy_ally"] = "france"
    assert E.avoid_groups(gv, "rome", ["papacy", "france"]) == [{"player": "france", "powers": ["france", "papacy"]}]
    assert E._papal_bound(gv, "siena") and not E._papal_bound(gv, "ancona") and not E._papal_bound(dict(gv, tm_papal_muslim=True), "siena")
    from app.castle.games.tm import minors as MN
    assert MN.papacy_ally(gv) == "france" and B._papal_stay_home(gv, "siena", _picks(gv, "rome", "papacy"))
    assert not B._papal_stay_home(gv, "siena", _picks(gv, "rome", "france"))
