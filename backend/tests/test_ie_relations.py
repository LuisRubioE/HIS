"""IE-3: friend, enemy and neutral, pair by pair (castle/games/ie/relations.py;
docs/CASTLE_IE_REGLAS_DISENO.md, principle P5; rulebook 4.9.4, 8.1, 13.1.1,
13.4, 13.5, 15.3, 21.2, 21.5): players; minors with and without an ally or a
diplomacy marker; Italy; the United States and the Confederacy; rebels and wars
of liberation; truces; occupied spaces."""
import copy
import itertools

from app.castle.games.ie import control as C
from app.castle.games.ie import relations as R

INITIAL = C._real_dict()["initialMarkers"]
F, E, N, S = R.FRIEND, R.ENEMY, R.NEUTRAL, R.SELF


def _ms(*add, alliance=None):
    out = [copy.deepcopy(m) for m in INITIAL]
    for p, box in (alliance or {}).items():
        next(m for m in out if m["type"] == f"{p}_alliance")["space"] = f"alliance.{box}"
    return out + [dict({"kind": "piece"}, **a) for a in add]


# the board of every table below: GE allied with Hanover, diplomacy with Saxony; FR allied
# with Belgium; RU allied with Serbia (independent); UK diplomacy with Netherlands.
BASE = (
    {"type": "germany_dipl", "space": "hanover", "face": 1},
    {"type": "germany_dipl", "space": "saxony"},
    {"type": "france_dipl", "space": "belgium", "face": 1},
    {"type": "imp", "space": "serbia"},
    {"type": "russia_dipl", "space": "serbia", "face": 1},
    {"type": "uk_dipl", "space": "netherlands"},
    {"type": "germany_dipl", "space": "bavaria", "face": 1},
)
WHO = ("germany", "uk", "france", "austria", "russia", "ottoman", "hanover", "bavaria", "saxony", "belgium",
       "netherlands", "serbia", "italy", "usa", "csa", "rebels")


def _table(rel):
    return {(a, b): rel.relation(a, b) for a in WHO for b in WHO}


def _check(tab, friends=(), enemies=()):
    fr = {frozenset(p) for p in friends}
    en = {frozenset(p) for p in enemies}
    for (a, b), r in tab.items():
        want = S if a == b else F if frozenset((a, b)) in fr else E if frozenset((a, b)) in en else N
        assert r == want, (a, b, r, want)


def _rebel_pairs(extra=()):
    return [("rebels", p) for p in WHO if p != "rebels" and p not in extra]


def test_peace_table():
    rel = R.relations({"ie_markers": _ms(*BASE, alliance={"germany": "ta_committed", "austria": "ta_aligned"})})
    assert rel.state == "peace"
    _check(_table(rel),
           friends=[("germany", "hanover"), ("germany", "bavaria"), ("hanover", "bavaria"),
                    ("france", "belgium"), ("russia", "serbia")],
           enemies=_rebel_pairs())
    # an alliance on the track is not friendship in peace (4.9.4 is for war and the GW)
    assert rel.relation("germany", "austria") == N
    assert rel.alliance("germany") == ("ta", "committed") and rel.alliance("uk") == (None, None)
    assert rel.allied_minors("germany") == {"hanover", "bavaria"}
    assert rel.dipl == {"saxony": "germany", "netherlands": "uk", "belgium": "uk",       # and the setup's
                        "romania": "russia", "sardinia": "france"}


def test_war_table():
    """GE (with Hanover and Bavaria) against FR (with Belgium); AU, GE's partner on the
    track, has not joined: neutral to both sides; the rest keep their peace relations."""
    gv = {"ie_markers": _ms(*BASE, alliance={"germany": "ta_committed", "austria": "ta_aligned"}),
          "ie_seq": {"v": 1, "war": {"attacker": "germany", "n": 3, "defender": "france"}}}
    rel = R.relations(gv)
    assert rel.state == "war" and not rel.unsided
    assert rel.belligerent("hanover") and rel.belligerent("belgium") and not rel.belligerent("austria")
    ge, fr = {"germany", "hanover", "bavaria"}, {"france", "belgium"}
    _check(_table(rel),
           friends=[p for p in itertools.combinations(sorted(ge), 2)] + [("france", "belgium"),
                                                                       ("russia", "serbia")],
           enemies=[(a, b) for a in ge for b in fr] + _rebel_pairs())
    # sides written out by phase IE-5, AU joining
    gv["ie_seq"]["war"] = {"attacker": "germany", "sides": {"attacker": ["germany", "austria"], "defender": ["france"]}}
    rel = R.relations(gv)
    assert rel.relation("austria", "hanover") == F and rel.relation("austria", "belgium") == E
    assert rel.relation("uk", "france") == N and rel.relation("uk", "netherlands") == N


def test_a_war_without_its_sides_is_no_war_yet():
    """IE-1 writes {attacker, n} only: until IE-5 writes the sides, nothing is assumed."""
    rel = R.relations({"ie_markers": INITIAL, "ie_seq": {"v": 1, "war": {"attacker": "germany", "n": 1}}})
    assert rel.unsided and rel.wars == [] and rel.state == "peace"


def test_great_war_table():
    """The GW (8.1.2): TA against TE as the track stands, aligned and committed alike;
    the Neutral box stays out (8.1.1). Italy, unified, with its own marker. Rebels hostile
    to everyone (21.5)."""
    ms = _ms(*BASE, alliance={"germany": "ta_committed", "austria": "ta_aligned", "ottoman": "ta_aligned",
                              "france": "te_committed", "russia": "te_aligned"})
    next(m for m in ms if m["type"] == "italy_unified")["face"] = 1
    ms.append({"kind": "piece", "type": "italy_alliance", "space": "alliance.te_aligned"})
    rel = R.relations({"ie_markers": ms, "great_war": True})
    assert rel.state == "gw"
    ta = {"germany", "austria", "ottoman", "hanover", "bavaria"}
    te = {"france", "russia", "belgium", "serbia", "italy"}
    _check(_table(rel),
           friends=list(itertools.combinations(sorted(ta), 2)) + list(itertools.combinations(sorted(te), 2)),
           enemies=[(a, b) for a in ta for b in te] + _rebel_pairs())
    assert rel.relation("uk", "germany") == N and rel.at_peace("uk")
    # the moderator's or IE-7's sides win over the track
    rel = R.relations({"ie_markers": ms, "great_war": True,
                       "ie_seq": {"v": 1, "gw": {"sides": {"ta": ["germany"], "te": ["uk"]}}}})
    assert rel.relation("uk", "germany") == E and rel.relation("france", "germany") == N


def test_the_table_is_symmetric_everywhere():
    for gv in ({"ie_markers": _ms(*BASE)},
               {"ie_markers": _ms(*BASE), "ie_seq": {"v": 1, "war": {"attacker": "russia", "defender": "ottoman"}}},
               {"ie_markers": _ms(*BASE, alliance={"uk": "te_aligned", "germany": "ta_aligned"}), "great_war": True}):
        tab = _table(R.relations(gv))
        for (a, b), r in tab.items():
            assert r == tab[(b, a)], (a, b)


def test_liberation_rebels_and_21_2():
    """13.1.1 and 21.2: in RU's war of liberation for Bulgaria, the rebels there are RU's
    friends; the rebels elsewhere are everyone's enemies. A space holding only the rebels
    being liberated counts as occupied by RU."""
    ms = _ms({"type": "woi", "space": "bulgaria"}, {"type": "m_bulgaria_army_1", "space": "bulgaria"},
             {"type": "m_sepoy_army", "space": "india"})
    gv = {"ie_markers": ms, "ie_seq": {"v": 1, "war": {"attacker": "russia", "defender": "ottoman",
                                                        "aim": "liberation", "targets": ["bulgaria"]}}}
    rel = R.relations(gv)
    assert rel.relation("russia", "rebels", space="bulgaria") == F
    assert rel.relation("russia", "rebels", space="india") == E
    assert rel.relation("ottoman", "rebels", space="bulgaria") == E
    assert rel.relation("russia", "rebels") == E
    assert rel.space_relation("russia", "bulgaria") == F            # 21.2: occupied for RU
    assert rel.space_relation("ottoman", "bulgaria") == N           # nobody controls it (4.7)
    assert rel.rebel_unit({"power": "bulgaria"}, "bulgaria")
    # a war of conquest: no friendly rebels
    gv["ie_seq"]["war"]["aim"] = "conquest"
    assert R.relations(gv).relation("russia", "rebels", space="bulgaria") == E


def test_american_civil_war():
    ms = _ms({"type": "m_csa_control", "space": "the_south"})
    assert R.relations({"ie_markers": ms}).relation("usa", "csa") == E
    assert R.relations({"ie_markers": INITIAL}).relation("usa", "csa") == N


def test_spaces_in_war_4_9_4_and_15_3():
    ms = _ms(*BASE, {"type": "germany_occupied", "space": "champagne"}, {"type": "france_occupied", "space": "hanover"})
    rel = R.relations({"ie_markers": ms, "ie_seq": {"v": 1, "war": {"attacker": "germany", "defender": "france"}}})
    assert rel.space_relation("germany", "champagne") == S and rel.friendly_space("germany", "champagne")
    assert rel.enemy_space("france", "champagne")
    assert rel.space_relation("germany", "hanover") == E           # occupied by FR
    assert rel.space_relation("germany", "bavaria") == F           # an allied minor in the war
    assert rel.space_relation("germany", "vienna") == N            # AU not in the war
    assert rel.space_relation("germany", "morocco") == N           # uncontrolled: neither
    assert rel.space_relation("uk", "champagne") == N and rel.space_relation("uk", "london") == S
    assert not rel.enemy_space("uk", "paris")
    # peace: only own spaces, and the allied minors'
    rel = R.relations({"ie_markers": ms})
    assert rel.space_relation("germany", "bavaria") == F and rel.space_relation("germany", "saxony") == N
    assert rel.space_relation("germany", "vienna") == N


def test_units_and_enemy_units():
    ms = _ms(*BASE, {"type": "france_sq", "space": "north_atlantic"}, {"type": "uk_sq", "space": "north_atlantic"})
    rel = R.relations({"ie_markers": ms, "ie_seq": {"v": 1, "war": {"attacker": "germany", "defender": "france"}}})
    assert [u["power"] for u in rel.enemy_units("germany", "north_atlantic")] == ["france"]
    assert rel.enemy_units("uk", "north_atlantic") == []
    assert R.relations({"ie_markers": ms}).enemy_units("germany", "north_atlantic") == []


def test_war_barred_8_1_2_13_4_13_5():
    ms = _ms(*BASE, {"type": "france_truce", "space": "pd.russia.events"},
             alliance={"germany": "ta_committed", "austria": "ta_aligned"})
    rel = R.relations({"ie_markers": ms})
    assert rel.truce("russia", "france") and rel.truce("france", "russia") and not rel.truce("france", "uk")
    assert [r for r, _ in rel.war_barred("germany", "austria")] == ["8.1.2"]
    assert [r for r, _ in rel.war_barred("germany", "hanover")] == ["13.4"]          # its own ally
    assert [r for r, _ in rel.war_barred("germany", "saxony")] == ["13.4"]           # its diplomacy
    assert [r for r, _ in rel.war_barred("austria", "hanover")] == ["8.1.2"]         # an alliance member's ally
    assert [r for r, _ in rel.war_barred("austria", "saxony")] == ["8.1.2"]
    assert [r for r, _ in rel.war_barred("russia", "france")] == ["13.5"]
    assert [r for r, _ in rel.war_barred("russia", "belgium")] == ["13.5"]           # FR's minor ally
    assert rel.war_barred("uk", "germany") == [] and rel.war_barred("austria", "france") == []
    assert rel.war_barred("uk", "saxony") == []                    # 8.1.1: a neutral may attack anyone
