"""IE-3: lines of communication, supply sources and displacement
(castle/games/ie/loc.py; docs/CASTLE_IE_REGLAS_DISENO.md 5.4; catalogue K-1,
K-2, K-3, D-14, D-15, F-2; rulebook 5.6 to 5.7, 12.5.1, 17.1, 20.4, 21.1), on
small boards drawn by hand and on the printed board. The readings under a switch
(IE-R10, IE-R28, IE-R29 and the others in loc.READINGS) are tested both ways."""
import copy

import pytest

from app.castle.games.ie import control as C
from app.castle.games.ie import loc as L
from app.castle.games.ie import relations as R

INITIAL = C._real_dict()["initialMarkers"]
POWERS = C._real_dict()["powers"]


def _board(spaces, edges=(), seas=(), sea_edges=()):
    sp = []
    for sid, kw in spaces.items():
        d = {"id": sid, "name": sid.title(), "type": "key", "home": "minor"}
        d.update(kw)
        sp.append(d)
    return C.Board({"spaces": sp, "edges": [{"a": a, "b": b} for a, b in edges],
                    "seas": [{"id": z, "name": z.title()} for z in seas],
                    "seaEdges": [{"a": a, "b": b} for a, b in sea_edges], "powers": POWERS})


def _m(t, space, face=None, **kw):
    m = {"kind": "piece", "type": t, "space": space}
    if face is not None:
        m["face"] = face
    m.update(kw)
    return m


def _rel(board, markers, war=None, **gv):
    g = dict(gv, ie_markers=markers)
    if war:
        g["ie_seq"] = {"v": 1, "war": war}
    return R.relations(g, board=board)


# ── a line of German spaces, cut by a minor ──────────────────────────────────
#   g1 — g2 — g3 — m1 — g4          g3 — u1 — u2 (uncontrolled)
#                  (Hanover)        g3 — g5      f1 — f2 (French), f1 — m1
LINE = _board({"g1": {"home": "germany", "type": "capital"}, "g2": {"home": "germany"},
               "g3": {"home": "germany", "type": "territory"}, "g4": {"home": "germany"},
               "g5": {"home": "germany"}, "nb": {"home": "germany", "type": "navalbase"},
               "m1": {"owner": "hanover"}, "u1": {}, "u2": {},
               "f1": {"home": "france", "type": "capital"}, "f2": {"home": "france"}},
              edges=[("g1", "g2"), ("g2", "g3"), ("g3", "m1"), ("m1", "g4"), ("g3", "u1"), ("u1", "u2"),
                     ("g3", "g5"), ("f1", "f2"), ("f1", "m1"), ("g2", "nb")])


def test_sources_need_a_second_home_key_5_6():
    L1 = L.loc(_rel(LINE, []), "germany")
    assert L1.sources == {"g1", "g2", "g5"}                   # g4 alone beyond Hanover is not one
    assert L1.network == {"g1", "g2", "g3", "g5", "nb"}
    assert L1.has_loc("g3") and not L1.has_loc("g4")
    assert L.broken(_rel(LINE, [_m("germany_army_1", "g4"), _m("germany_army_2", "g2")]), "germany") == [
        {"power": "germany", "space": "g4", "armies": [0], "ecs": []}]
    # the French: two keys that trace to each other
    assert L.loc(_rel(LINE, []), "france").sources == {"f1", "f2"}


def test_a_lone_home_key_is_no_source_ir28():
    ms = [_m("germany_infl", "f2", 1)]                         # FR down to Paris
    rel = _rel(LINE, ms)
    assert L.loc(rel, "france").sources == set()
    assert L.loc(rel, "france", lone_source=True).sources == {"f1"}
    ok, why = L.influence_ok(rel, "france", "u1")
    assert not ok and "no supply source" in why


def test_allied_minor_spaces_carry_influence_but_not_armies_at_peace_12_5_1():
    ms = [_m("germany_dipl", "m1", 1), _m("germany_army_1", "g4")]
    rel = _rel(LINE, ms)
    inf = L.loc(rel, "germany", "influence")
    assert "m1" in inf.network and "g4" in inf.sources         # g4 now traces to g1 through Hanover
    assert not L.loc(rel, "germany").has_loc("g4")              # armies: never through allies at peace (4.9.1)
    assert [b["space"] for b in L.broken(rel, "germany")] == ["g4"]
    # only a diplomacy marker: not an ally
    assert "m1" not in L.loc(_rel(LINE, [_m("germany_dipl", "m1")]), "germany", "influence").network


def test_influence_needs_an_adjacent_space_of_the_loc_f2():
    rel = _rel(LINE, [])
    assert L.influence_ok(rel, "germany", "u1") == (True, "LoC by land to U1")
    ok, why = L.influence_ok(rel, "germany", "u2")
    assert not ok and why.startswith("No LoC to U2")
    assert L.influence_ok(rel, "germany", "nowhere")[0] is False
    assert L.influence_spaces(rel, "germany") == ["u1"]
    assert L.influence_spaces(rel, "france") == []              # Hanover between, and not uncontrolled


def test_war_traces_through_friendly_spaces_4_9_4():
    ms = [_m("germany_dipl", "m1", 1), _m("germany_army_1", "g4")]
    war = {"attacker": "germany", "defender": "france"}
    rel = _rel(LINE, ms, war)
    assert L.loc(rel, "germany").has_loc("g4")                  # Hanover fights on GE's side: friendly
    assert L.broken(rel, "germany") == []
    # occupied by the enemy: cut (15.3)
    rel = _rel(LINE, ms + [_m("france_occupied", "m1")], war)
    assert not L.loc(rel, "germany").has_loc("g4")
    assert L.loc(rel, "france").network >= {"f1", "f2", "m1"}   # FR traces through the space it occupies
    # a neutral power's space is never traced through
    rel = _rel(LINE, [_m("germany_army_1", "g4")], {"attacker": "germany", "defender": "france"})
    assert not L.loc(rel, "germany").has_loc("g4")              # Hanover not allied: neutral


def test_rebels_cut_a_loc_and_displace_at_peace_21_1_d15():
    ms = [_m("germany_army_1", "g5"), _m("germany_ec", "g5"), _m("germany_ef", "g5"), _m("m_mahdi_army", "g3"),
          _m("germany_army_2", "g1")]
    rel = _rel(LINE, ms)
    assert R.relations({"ie_markers": ms}, board=LINE).ctl.controller("g3") is None
    L1 = L.loc(rel, "germany")
    assert L1.sources == {"g1", "g2"} and not L1.has_loc("g5")
    plans = L.peace_displacements(rel)
    assert plans == [{"power": "germany", "space": "g5",
                      "land": {"units": [0, 1], "to": ["g2"], "distance": 2, "auto": "g2"}}]
    out, lines = L.apply(ms, plans[0], board=LINE)
    assert [m["space"] for m in out] == ["g2", "g2", "g5", "g3", "g1"]   # the EF stays (no LoC to check)
    assert lines == ["Germany land units displaced from G5 to G2 (5.7)"] and ms[0]["space"] == "g5"
    # at war a broken LoC does not displace (K-3 instead)
    rel = _rel(LINE, ms, {"attacker": "germany", "defender": "france"})
    assert L.peace_displacements(rel) == [] and [b["space"] for b in L.broken(rel, "germany")] == ["g5"]


def test_the_start_space_reading():
    """An army pacifying an uncontrolled space with its influence (12.11) keeps its LoC
    through its neighbours ("free"); "strict" tests its own space too."""
    ms = [_m("germany_infl", "u1"), _m("germany_army_1", "u1")]
    rel = _rel(LINE, ms)
    assert L.broken(rel, "germany") == []
    assert [b["space"] for b in L.broken(rel, "germany", start_space="strict")] == ["u1"]


def test_displacement_5_7_closest_choices_and_naval_bases():
    ms = [_m("germany_army_1", "g3"), _m("germany_ef", "g3")]
    rel = _rel(LINE, ms)
    d = L.land_destinations(rel, "germany", "g3")
    assert d == {"to": ["g2", "g5"], "distance": 1}            # a tie: the owner chooses
    plan = L.displacement(rel, "germany", "g3")
    assert plan["land"] == {"units": [0, 1], "to": ["g2", "g5"], "distance": 1, "auto": None}
    with pytest.raises(ValueError):
        L.apply(ms, plan, {"land": "g4"}, board=LINE)
    out, _ = L.apply(ms, plan, {"land": "g5"}, board=LINE)
    assert {m["space"] for m in out} == {"g5"}
    # no choice made: nothing moves, and the journal says so (P3)
    out, lines = L.apply(ms, plan, board=LINE)
    assert out == ms and "left for the moderator" in lines[0]
    # an EF alone may go to a naval base; an army never (3.2.8)
    assert L.land_destinations(rel, "germany", "g1", armies=False) == {"to": ["g2"], "distance": 1}
    assert "nb" not in L.land_destinations(rel, "germany", "g2", armies=True)["to"]
    assert L.land_destinations(rel, "germany", "g2", armies=False)["to"] == ["g1", "g3", "nb"]
    # nowhere with a LoC: nothing to offer
    assert L.land_destinations(_rel(LINE, [_m("germany_infl", "f2", 1)]), "france", "f1") == {"to": [], "distance": None}


def test_displacement_at_war_goes_to_friendly_controlled_spaces():
    ms = [_m("germany_dipl", "m1", 1), _m("france_army_1", "u1")]
    rel = _rel(LINE, ms, {"attacker": "france", "defender": "germany"})
    assert L.land_destinations(rel, "germany", "g4")["to"] == ["m1"]      # an ally's space, at war
    assert L.land_destinations(_rel(LINE, ms), "germany", "g4")["to"] == ["g3"]   # own only, at peace


# ── the sea ──────────────────────────────────────────────────────────────────
#  london (A) — scotland      india (C), bengal (C)      A — B — C       a (A, B): two boxes
SEA = _board({"london": {"home": "uk", "type": "capital", "ports": ["A"]}, "scotland": {"home": "uk"},
              "india": {"home": "uk", "ports": ["C"]}, "bengal": {"home": "uk", "ports": ["C"]},
              "gib": {"home": "uk", "type": "navalbase", "ports": ["A", "B"]},
              "t1": {"ports": ["B"]}, "t2": {"ports": ["C"]}, "t3": {}, "x": {"owner": "egypt", "ports": ["A"]},
              "paris": {"home": "france", "type": "capital", "ports": ["A"]}, "brest": {"home": "france"}},
             edges=[("london", "scotland"), ("india", "t3"), ("paris", "brest")],
             seas=["A", "B", "C"], sea_edges=[("A", "B"), ("B", "C")])


def test_naval_boxes_carry_the_loc_and_colonial_sources_ir28():
    rel = _rel(SEA, [_m("uk_army_1", "india")])
    uk = L.loc(rel, "uk")
    assert uk.sources == {"london", "scotland", "india", "bengal"} and {"A", "B", "C"} <= uk.network
    assert L.loc(rel, "uk", colonial_sources=False).sources == {"london", "scotland"}
    # Britain lost: India and Bengal still trace to each other (colonial home keys are keys)
    lost = [_m("france_infl", "london", 1), _m("france_infl", "scotland", 1), _m("uk_army_1", "india")]
    rel = _rel(SEA, lost)
    assert L.loc(rel, "uk").sources == {"india", "bengal"} and L.broken(rel, "uk") == []
    assert L.loc(rel, "uk", colonial_sources=False).sources == set()
    assert [b["space"] for b in L.broken(rel, "uk", colonial_sources=False)] == ["india"]


def test_influence_by_sea_ir10():
    rel = _rel(SEA, [])
    assert L.influence_ok(rel, "france", "t1") == (True, "LoC by sea to T1 (port on the B, IE-R10)")
    assert L.influence_ok(rel, "france", "t1", influence_by_sea=False)[0] is False
    assert L.influence_ok(rel, "uk", "t3") == (True, "LoC by land to T3")
    assert L.influence_ok(rel, "france", "t3")[0] is False      # no port, no land neighbour of FR's
    # a game's own switch
    gv = {"ie_markers": [], "ie_rules": {"loc": {"influence_by_sea": False, "start_space": "bogus"}}}
    assert L.readings(gv)["influence_by_sea"] is False and L.readings(gv)["start_space"] == "free"
    assert L.influence_ok(R.relations(gv, board=SEA), "france", "t1")[0] is False


def test_enemy_ships_close_a_box_at_war():
    ms = [_m("france_sq", "B"), _m("uk_army_1", "india")]
    war = {"attacker": "uk", "defender": "france"}
    uk = L.loc(_rel(SEA, ms, war), "uk")
    assert "B" not in uk.network and "C" in uk.network         # India and Bengal still trace to each other
    assert uk.sources == {"london", "scotland", "india", "bengal"}
    assert L.loc(_rel(SEA, ms), "uk").network >= {"A", "B", "C"}          # at peace, never closed
    # a neutral's ships do not close it
    assert "B" in L.loc(_rel(SEA, [_m("russia_sq", "B")], war), "uk").network
    # nor its own side's
    assert "B" in L.loc(_rel(SEA, [_m("uk_sq", "B")], war), "uk").network


def test_naval_displacement_and_ports_20_4_ir29():
    rel = _rel(SEA, [])
    assert L.naval_destinations(rel, "uk", "gib") == {"to": ["A", "B"]}
    plan = L.displacement(_rel(SEA, [_m("uk_sq", "gib"), _m("uk_dn", "london")]), "uk", "gib")
    assert plan["naval"] == {"units": [0], "to": ["A", "B"], "auto": None} and plan["land"] is None
    assert L.displacement(_rel(SEA, [_m("uk_sq", "london")]), "uk", "london")["naval"]["auto"] == "A"
    # 20.4: back to the nearest friendly port, adjacent to the box if possible
    ms = [_m("uk_infl", "t2"), _m("uk_dipl", "x", 1)]
    rel = _rel(SEA, ms)
    assert L.port_destinations(rel, "uk", "A") == {"to": ["gib", "london"], "adjacent": True}
    assert L.port_destinations(rel, "france", "C") == {"to": ["paris"], "adjacent": False}
    assert L.port_destinations(rel, "france", "B")["to"] == ["paris"]
    assert L.port_destinations(rel, "uk", "london") == {"to": ["london"], "adjacent": True}
    # an uncontrolled port with the UK's influence counts; an allied minor's only with the reading
    lost = [_m("france_infl", s, 1) for s in ("london", "gib", "india", "bengal")] + [_m("uk_infl", "t2"),
                                                                                    _m("uk_dipl", "x", 1)]
    rel = _rel(SEA, lost)
    assert L.port_destinations(rel, "uk", "A") == {"to": ["t2"], "adjacent": False}
    assert L.port_destinations(rel, "uk", "A", port_minor_allies=True) == {"to": ["x"], "adjacent": True}
    # no port at all: eliminated
    assert L.port_destinations(rel, "russia", "A") == {"to": [], "adjacent": False}


def test_blockade_17_1():
    war = {"attacker": "uk", "defender": "france"}
    assert not L.loc(_rel(SEA, [], war), "france").blockaded()
    assert L.loc(_rel(SEA, [_m("uk_sq", "A")], war), "france").blockaded()
    assert not L.loc(_rel(SEA, [_m("uk_sq", "A")]), "france").blockaded()     # at peace boxes are open


# ── the Dardanelles and Suez ─────────────────────────────────────────────────
STRAITS = _board({"istanbul": {"home": "ottoman", "type": "capital", "ports": ["black_sea"]},
                  "dardanelles": {"home": "ottoman", "type": "special", "ports": ["east_med"]},
                  "ankara": {"home": "ottoman"},
                  "r1": {"home": "russia", "ports": ["black_sea"]}, "r2": {"home": "russia"},
                  "u1": {"home": "uk", "ports": ["east_med"]}, "u2": {"home": "uk"},
                  "egypt": {"home": "ottoman", "ports": ["east_med", "indian"], "suezPort": "indian"},
                  "t1": {"ports": ["east_med"]}, "t2": {"ports": ["indian"]}},
                 edges=[("istanbul", "dardanelles"), ("istanbul", "ankara"), ("r1", "r2"), ("u1", "u2")],
                 seas=["black_sea", "east_med", "indian"],
                 sea_edges=[("east_med", "black_sea"), ("east_med", "indian")])


def test_the_dardanelles_3_4_1():
    rel = _rel(STRAITS, [])
    assert C.Control([], STRAITS).owner("dardanelles") == "ottoman"
    assert L.influence_ok(rel, "russia", "t1")[0] is False      # through the OT's Dardanelles
    assert L.influence_ok(rel, "russia", "t1", dardanelles="open")[0] is True
    assert L.influence_ok(rel, "ottoman", "t1")[0] is True
    took = _rel(STRAITS, [_m("russia_infl", "istanbul", 1)])
    assert C.Control([_m("russia_infl", "istanbul", 1)], STRAITS).owner("dardanelles") == "russia"
    assert L.influence_ok(took, "russia", "t1")[0] is True


def test_suez_3_4_3():
    rel = _rel(STRAITS, [])
    assert L.influence_ok(rel, "uk", "t2")[0] is False           # not built
    built = [_m("suez", "event.suez", 1)]
    assert L.influence_ok(_rel(STRAITS, built), "uk", "t2")[0] is True
    # at war, an enemy holding Egypt closes it (holder); "open" keeps it
    war = {"attacker": "uk", "defender": "ottoman"}
    assert L.influence_ok(_rel(STRAITS, built, war), "uk", "t2")[0] is False
    assert L.influence_ok(_rel(STRAITS, built, war), "uk", "t2", suez="open")[0] is True
    # Egypt a port on the Indian Ocean only once built
    assert C.Control([], STRAITS).board.ports("egypt", False) == ["east_med"]


# ── minors (5.6.1) ───────────────────────────────────────────────────────────

def test_minor_sources_5_6_1():
    """A minor's every home key is a source; it may also trace to its ally's sources."""
    b = _board({"m1": {"owner": "serbia"}, "m2": {"owner": "serbia", "type": "territory"},
                "m3": {"owner": "serbia", "type": "territory"}, "r1": {"home": "russia"}, "r2": {"home": "russia"}},
               edges=[("m1", "m2"), ("m2", "r1"), ("r1", "r2"), ("m3", "r2")])
    ms = [_m("m_serbia_army_1", "m3")]
    assert L.loc(_rel(b, ms), "serbia").sources == {"m1"}      # one key is enough for a minor
    assert [x["space"] for x in L.broken(_rel(b, ms), "serbia")] == ["m3"]
    ms2 = ms + [_m("russia_dipl", "m1", 1)]
    assert L.loc(_rel(b, ms2), "serbia").sources == {"m1", "r1", "r2"}      # its ally's sources too
    assert L.broken(_rel(b, ms2), "serbia") == []
    assert L.peace_displacements(_rel(b, ms)) == [
        {"power": "serbia", "space": "m3", "land": {"units": [0], "to": ["m2"], "distance": 3, "auto": "m2"}}]


# ── the printed board ────────────────────────────────────────────────────────

def test_the_printed_board_is_connected():
    b = C.real()
    d = L._distances(b, "london", suez_built=False)
    assert set(b.spaces) | set(b.seas) <= set(d), sorted(set(b.spaces) - set(d))
    for z in b.seas:
        assert any(z in b.ports(s, True) for s in b.spaces), z


def test_the_printed_setup_has_every_army_in_supply():
    rel = R.relations({"ie_markers": INITIAL})
    for p in C.PLAYERS:
        lp = L.loc(rel, p)
        assert C.CAPITAL[p] in lp.sources, p
        assert L.broken(rel, p) == [], p
        assert not lp.blockaded(), p
    assert L.peace_displacements(rel) == []
    uk = L.loc(rel, "uk")
    assert {"india", "bengal", "canada", "south_africa", "australia", "singapore"} <= uk.sources
    assert "westphalia" not in L.loc(rel, "germany").sources    # cut off by Hanover, no port
    assert "algeria" not in L.loc(rel, "france").sources        # its pacification marker (12.11)


def test_printed_board_influence():
    gv = {"ie_markers": INITIAL}
    assert L.influence_ok(gv, "uk", "afghanistan")[0]           # next to India
    assert L.influence_ok(gv, "russia", "central_asia")[0]      # next to the Urals
    assert not L.influence_ok(gv, "russia", "afghanistan")[0]
    assert L.influence_ok(gv, "germany", "morocco")[0] and not L.influence_ok(gv, "germany", "morocco",
                                                                               influence_by_sea=False)[0]
    # through an allied minor (12.5.1): Russia allied with Persia reaches Afghanistan
    ms = INITIAL + [_m("russia_dipl", "qajar_persia", 1)]
    assert L.influence_ok({"ie_markers": ms}, "russia", "afghanistan") == (True, "LoC by land to Afghanistan")
    assert "afghanistan" in L.influence_spaces({"ie_markers": ms}, "russia")
    assert "west_africa" not in L.influence_spaces(gv, "uk")    # France's influence is there


# ── P11: random boards ───────────────────────────────────────────────────────

def test_properties_on_random_boards():
    """Random control markers, rebels, pacification, occupation and fleets on the printed
    board, at peace, at war and in the GW: nothing raises, the relations are symmetric, a
    source is a home key its power controls, a displacement goes to a space of the power's
    (or a friend's, at war) with a LoC, and what peace displaces is a broken LoC."""
    import random
    rnd = random.Random(11)
    b = C.real()
    spaces = sorted(b.spaces)
    who = list(C.PLAYERS) + ["hanover", "serbia", "egypt", "rebels"]
    for n in range(60):
        ms = copy.deepcopy(INITIAL)
        for _ in range(rnd.randint(0, 25)):
            ms.append(_m(f"{rnd.choice(C.PLAYERS)}_infl", rnd.choice(spaces), rnd.choice((0, 1))))
        for _ in range(rnd.randint(0, 3)):
            ms.append(_m(rnd.choice(("woi", "m_mahdi_army", "pacification")), rnd.choice(spaces)))
        for _ in range(rnd.randint(0, 4)):
            ms.append(_m(f"{rnd.choice(C.PLAYERS)}_occupied", rnd.choice(spaces)))
        for _ in range(rnd.randint(0, 6)):
            ms.append(_m(f"{rnd.choice(C.PLAYERS)}_sq", rnd.choice(sorted(b.seas))))
        for _ in range(rnd.randint(0, 6)):
            ms.append(_m(f"{rnd.choice(C.PLAYERS)}_army_{rnd.randint(1, 5)}", rnd.choice(spaces)))
        if rnd.random() < 0.3:
            ms.append(_m(f"{rnd.choice(C.PLAYERS)}_dipl", rnd.choice(("hanover", "serbia", "egypt")), 1))
        for p in C.PLAYERS:
            next(m for m in ms if m["type"] == f"{p}_alliance")["space"] = rnd.choice(list(R.TA_BOXES))
        gv = {"ie_markers": ms}
        kind = n % 3
        if kind == 1:
            a, d = rnd.sample(C.PLAYERS, 2)
            gv["ie_seq"] = {"v": 1, "war": {"attacker": a, "defender": d}}
        elif kind == 2:
            gv["great_war"] = True
        rel = R.relations(gv)
        for x in who:
            for y in who:
                assert rel.relation(x, y) == rel.relation(y, x), (n, x, y)
        for p in C.PLAYERS + ("hanover", "serbia"):
            lp = L.loc(rel, p)
            for s in lp.sources:
                assert rel.ctl.controller(s) == p or rel.allies.get(p) == rel.ctl.controller(s), (n, p, s)
            br = {x["space"] for x in L.broken(rel, p)}
            for x in L.peace_displacements(rel, [p]):
                assert x["space"] in br
                for t in x["land"]["to"]:
                    assert rel.ctl.controller(t) == p and lp.has_loc(t), (n, p, t)
                L.apply(ms, x, board=b)
            for sid in rnd.sample(spaces, 3):
                d = L.land_destinations(rel, p, sid)
                for t in d["to"]:
                    assert lp.has_loc(t) and rel.relation(p, rel.ctl.controller(t)) in (R.SELF, R.FRIEND)
            if p in C.PLAYERS:
                for s in L.influence_spaces(rel, p):
                    assert rel.ctl.owner(s) is None
                lp.blockaded()
        C.flashpoints(ms)
        C.flashpoint_moves(ms)
