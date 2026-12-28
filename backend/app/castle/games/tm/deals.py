"""TM Negotiation Segment (9.1) and Alliances (9.2): the binding part of a deal.

A proposal on the Diplomacy panel keeps its free text (the non-binding part)
and may carry *terms*, the agreements of 9.1 that change the game state. They
are checked when the deal is announced (each must be possible then) and again
when the other party confirms it: an earlier confirmation may have made one
impossible (9.1 Restrictions), and then the deal can only be declined. A deal
confirmed is carried out at once, all its terms in order.

Terms (a list of dicts, "kind" first):
  peace      {a, b}            two major powers at war end it. Portugal and Spain
                               end the war they begin the game in only with the
                               Peace of Alcaçovas (20.4): from Turn 3 their peace
                               is that peace, signed by agreement, with all its
                               immediate effects (deck_engine.tm_peace_signed_cleanup)
  alliance   {a, b}            for this turn (9.2); not while at war, unless the
                               same deal makes the peace first
  leader     {id, space?}      a captured army leader goes home: a home key of
                               his power if it has one, else a friendly home
                               fortified or strategic space
  no_roll    {id}              no roll for benefits from that captive (9.3)
  cards      {from, to, n}     up to two cards drawn at random from a hand
                               (Home cards and the Papal Bull never)
  resources  {from, to, n}     up to two resources drawn at random
  influence  {from, to, minor, n}  up to two levels a turn, on minors not allied
                               to the player who cedes them
  loan       {from, to, space, n}  naval squadrons (not corsairs) of one major
                               power on the main map lent for this turn (9.2) to
                               an ally, or to another power of the same player (a
                               deal announced with oneself); never Portugal and
                               Spain after Alcaçovas. Each goes to the nearest
                               port the receiver controls (Sea Zones count 1),
                               keeps its own counter with the receiver's Loaned
                               marker on it ("lent_to"), moves and fights as the
                               receiver's, and is its owner's again in Winter (18.4)
  space      {id, from, to}    control of a space yielded, under 9.1 a) to f);
                               the units in it displaced (12.5); between the two
                               powers of one player too, as militia (the owner's
                               ruling of 28 Dec 2026)
  militia    {from, to, take: {space: n}, place: {space: n}}  up to three, between
                               powers not at war; placed in the receiver's home
                               keys or home strategic spaces, controlled, free of
                               Unrest, within the Winter stacking limits
  ship       {ref}             a captured Nao ("nao:<id>") or squadron
                               ("ns:<space>:<its own counter>") back to its owner;
                               two terms make an exchange

Each term binds the two players of the deal, one on each side. Cards and
resources go one way between two players in a turn, at most two; loans and
militia one way too.

The rules work on game_variables; what they need from the game goes through a
port: gv(), save_gv(gv), turn(), random_give(frm, to, resources, n) -> int.
"""
import copy
from typing import List, Optional

from ... import deck_engine as de
from . import diplomacy as DIP
from . import minors as MN

KINDS = ("peace", "alliance", "leader", "no_roll", "cards", "resources", "influence", "loan", "space", "militia", "ship")
MAJORS = DIP.MAJORS
PLAYERS = DIP.ORDER
CHRISTIAN = ("portugal", "spain", "france")
MUSLIM_POWERS = ("nasrid", "north_africa")
KEY = "tm_deals"


class Refused(ValueError):
    pass


def _name(p: str) -> str:
    return DIP.NAMES.get(p, str(p).replace("_", " ").title())


def _book(gv: dict, turn: int) -> dict:
    b = (gv or {}).get(KEY)
    if not isinstance(b, dict) or b.get("turn") != turn:
        b = {"turn": turn, "terms": {}, "given": {}, "ceded": {}, "no_roll": []}
    for k in ("lent", "militia"):
        b.setdefault(k, {})
    return b


def terms_of(gv: dict, turn: int, pid) -> list:
    return list(_book(gv, turn)["terms"].get(str(pid)) or [])


def no_roll(gv: dict, turn: int) -> list:
    return list(_book(gv, turn).get("no_roll") or [])


def _leader(gv: dict, lid: str):
    L = de._tm_board_def()["leaders"].get(lid) or {}
    m = next((m for m in DIP.markers(gv) if m.get("kind") == "leader" and m.get("id") == lid), None)
    sp = str((m or {}).get("space") or "")
    captor = sp.split(".", 1)[1] if sp.startswith("dungeon.") else None
    return L, captor, DIP.player_of(L.get("power") or "")


def leader_spaces(gv: dict, turn: int, power: str) -> list:
    """Where a returned leader may go (9.1): a home key if possible, if not a
    friendly home fortress or strategic space."""
    if power == "nasrid" and (gv or {}).get("nasrids_surrender"):      # 22.1: Boabdil goes to North Africa
        power = "north_africa"
    keys = [k for k in DIP.home_keys(gv, turn, power)
            if DIP._board(gv, turn).controller(k) == power]
    if keys:
        return keys
    d = de._tm_board_def()
    b = DIP._board(gv, turn)
    return [sid for sid, sp in d["spaces"].items() if power in b.homes(sid)
            and de.tm_space_type(gv, sid) in ("fortified", "strategic") and b.in_play(sid) and b.controller(sid) == power]


PS = {"portugal", "spain"}


def _first_war(gv: dict) -> bool:
    """Portugal and Spain still in the war they begin the game in: Alcaçovas never signed."""
    return not DIP.alcacovas_signed(gv)


def describe(gv: dict, t: dict) -> str:
    k = t.get("kind")
    if k == "peace":
        if {t.get("a"), t.get("b")} == PS and _first_war(gv):
            return "the Peace of Alcaçovas between Portugal and Spain (20.4)"
        return f"peace between {_name(t['a'])} and {_name(t['b'])}"
    if k == "alliance":
        return f"alliance of {_name(t['a'])} and {_name(t['b'])} for this turn"
    if k in ("leader", "no_roll"):
        L = de._tm_board_def()["leaders"].get(t.get("id")) or {}
        n = L.get("name", t.get("id"))
        home = f" ({_place(t['space'])})" if t.get("space") else ""      # 9.1: agreed before it is signed
        return f"{n} returned home{home}" if k == "leader" else f"no benefit roll for the captive {n}"
    if k in ("cards", "resources"):
        n, a, b = t["n"], _name(t["from"]), _name(t["to"])      # each said whole, so that each has its translation
        if k == "cards":
            return f"1 card at random from {a} to {b}" if n == 1 else f"{n} cards at random from {a} to {b}"
        return f"1 resource at random from {a} to {b}" if n == 1 else f"{n} resources at random from {a} to {b}"
    if k == "influence":
        return (f"{t['n']} level{'s' if t['n'] != 1 else ''} of influence over {_name(t['minor'])} "
                f"from {_name(t['from'])} to {_name(t['to'])}")
    if k == "loan":
        n = t.get("n", 0)
        where = f", to {_place(t['dest'])}" if t.get("dest") else ""
        return (f"{n} squadron{'s' if n != 1 else ''} of {_name(t['from'])} in {_place(t.get('space') or '')} "
                f"lent to {_name(t['to'])} for this turn{where}")
    if k == "space":
        return f"{_place(t.get('id') or '')} yielded by {_name(t['from'])} to {_name(t['to'])}"
    if k == "militia":
        tk = ", ".join(f"{v} from {_place(s)}" for s, v in sorted((t.get("take") or {}).items()))
        pl = ", ".join(f"{v} to {_place(s)}" for s, v in sorted((t.get("place") or {}).items()))
        n = sum(int(v) for v in (t.get("take") or {}).values())
        return f"{n} militia from {_name(t['from'])} to {_name(t['to'])} ({tk}; {pl})"
    if k == "ship":
        c = t.get("label") or next((x["label"] for x in captured_ships(gv) if x["ref"] == t.get("ref")), t.get("ref"))
        return f"{c} returned"
    return str(k)


def _norm(t) -> dict:
    if not isinstance(t, dict) or t.get("kind") not in KINDS:
        raise Refused("Unknown kind of agreement")
    t = {k: v for k, v in t.items() if v not in (None, "")}
    if "n" in t:
        try:
            t["n"] = int(t["n"])
        except (TypeError, ValueError):
            raise Refused("How many?")
    return t


def _sides(frm: str, to: str, a: str, b: str, what: str):
    if frm == to:
        raise Refused(f"{what}: a deal between two players")
    if {a, b} != {frm, to}:
        raise Refused(f"{what}: it must bind the two players of this deal, one on each side")


def _check_one(gv: dict, turn: int, frm: str, to: str, t: dict, book: dict) -> None:
    """Raises Refused if the term is not possible now; else changes gv/book as it will."""
    k = t["kind"]
    if gv.get("nasrids_surrender") and "nasrid" in (t.get("a"), t.get("b"), t.get("to"),
                                                    t.get("from") if k == "space" else None):
        raise Refused("The Nasrid Kingdom has surrendered: it is out of the game (22.1)")
    if k in ("peace", "alliance"):
        a, b = t.get("a"), t.get("b")
        if a not in MAJORS or b not in MAJORS or a == b:
            raise Refused(f"{k.title()}: two major powers")
        _sides(frm, to, DIP.player_of(a), DIP.player_of(b), describe(gv, t).capitalize())
        rel = DIP.relation(gv, a, b)
        if k == "peace":
            if rel != "war":
                raise Refused(f"{_name(a)} and {_name(b)} are not at war")
            if DIP.cost_raw(a, b) == "WAR" or DIP.permanent_war(gv, a, b):
                raise Refused(f"The war between {_name(a)} and {_name(b)} never ends")
            if {a, b} == PS and _first_war(gv):
                if turn < 3:
                    raise Refused("Portugal and Spain end their war only with the Peace of Alcaçovas, "
                                  "signed by agreement from Turn 3 (20.4)")
                # the war at sea goes on: no alliance between them in this same deal (20.4)
                ms = gv.setdefault("tm_markers", [])
                if not any(isinstance(m, dict) and m.get("type") == "war_at_sea" for m in ms):
                    ms.append({"kind": "piece", "type": "war_at_sea", "space": "dip.portugal.spain", "src": "alcacovas"})
            DIP._set_relation(gv, a, b, None)
            return
        if DIP.permanent_war(gv, a, b):
            raise Refused(f"The war between {_name(a)} and {_name(b)} never ends")
        if rel == "war":
            raise Refused(f"{_name(a)} and {_name(b)} are at war: make the peace first in this deal (9.2)")
        if rel == "allied":
            raise Refused(f"{_name(a)} and {_name(b)} are already allied")
        other = {"portugal": "spain", "spain": "portugal"}
        if {a, b} == {"portugal", "spain"}:
            from .naval import war_at_sea
            if war_at_sea(gv):
                raise Refused("Portugal and Spain may not ally while the war at sea of the Peace of Alcaçovas lasts (20.4)")
        if "france" in (a, b):
            o = b if a == "france" else a
            if o in other and DIP.relation(gv, "france", other[o]) == "allied":
                raise Refused("France may not ally with Portugal and Spain in the same turn (9.2)")
        DIP._set_relation(gv, a, b, "allied")
        return
    if k in ("leader", "no_roll"):
        L, captor, owner = _leader(gv, t.get("id") or "")
        if not L or not captor:
            raise Refused("That leader is not captive")
        if L.get("naval"):
            raise Refused("Only army leaders")
        _sides(frm, to, captor, owner, "A captured leader")
        if k == "no_roll":
            if t["id"] not in book["no_roll"]:
                book["no_roll"].append(t["id"])
            return
        opts = leader_spaces(gv, turn, L.get("power"))
        if t.get("space") and t["space"] not in opts:
            raise Refused(f"{L.get('name')}: a home key of his power, or a friendly home fortress or strategic space")
        where = t.get("space") or (opts[0] if opts else None)      # a space: a proposal of before 26 Dec 2026
        gv.update(DIP._place_leader(gv, t["id"], where))
        from . import placement as PL
        PL.ask(gv, owner, L.get("power"), None, where, opts, leaders=[t["id"]], why="returned")      # his owner chooses
        return
    if k in ("cards", "resources"):
        f, r, n = t.get("from"), t.get("to"), t.get("n", 0)
        if f not in PLAYERS or r not in PLAYERS:
            raise Refused("Between two players")
        _sides(frm, to, f, r, f"{k.title()} given")
        g = book["given"].setdefault(k, {})
        if g.get(f"{r}>{f}"):
            raise Refused(f"{k.title()} go one way only between two players in a turn (9.1)")
        if not 1 <= n or g.get(f"{f}>{r}", 0) + n > 2:
            raise Refused(f"Two {k} at most from one player to another in a turn (9.1)")
        g[f"{f}>{r}"] = g.get(f"{f}>{r}", 0) + n
        return
    if k == "influence":
        f, r, m, n = t.get("from"), t.get("to"), t.get("minor"), t.get("n", 0)
        if f not in PLAYERS or r not in PLAYERS or m not in MN.MINORS:
            raise Refused("Influence: a minor power, between two players")
        _sides(frm, to, f, r, "Influence ceded")
        powers = de._tm_board_def()["powers"]
        st = MN.minor_state(gv, m, powers)
        ally = MN.papacy_ally(gv) if m == "papacy" else DIP.player_of(st.get("control") or "")
        if ally == f:
            raise Refused(f"{_name(m)} is allied to {_name(f)}: no influence on it may be ceded (9.1)")
        if r in (st.get("banned") or []):
            raise Refused(f"{_name(r)} has no influence marker on {_name(m)} any more")
        if not 1 <= n or book["ceded"].get(f, 0) + n > 2:
            raise Refused("Two levels of influence at most a turn (9.1)")
        if st["infl"][f] < n or st["infl"][r] + n > 6:
            raise Refused(f"{_name(f)} has {st['infl'][f]} on {_name(m)}, {_name(r)} {st['infl'][r]}")
        book["ceded"][f] = book["ceded"].get(f, 0) + n
        raw = dict(gv.get("tm_minors") or {})
        entry = dict(raw.get(m) or {})
        infl = dict(st["infl"])
        infl[f] -= n
        infl[r] += n
        entry["infl"] = infl
        raw[m] = entry
        gv["tm_minors"] = raw
        return
    if k == "loan":
        return _loan(gv, turn, frm, to, t, book)
    if k == "space":
        return _yield(gv, turn, frm, to, t)
    if k == "militia":
        return _militia(gv, turn, frm, to, t, book)
    if k == "ship":
        return _ship(gv, frm, to, t)
    raise Refused("Unknown kind of agreement")


# ── the agreements that move pieces on the map ──────────────────────────────

SPANISH_CROWNS = ("castile", "aragon")


def _crowns(power: str) -> tuple:
    """The powers on the map (catalogue and control) of a power of the Diplomacy Chart."""
    return ("castile", "aragon", "spain") if power == "spain" else (power,)


def _ms(gv: dict) -> list:
    return [m for m in (gv.get("tm_markers") or []) if isinstance(m, dict)]


def _cat(m: dict) -> dict:
    return de._tm_board_def()["catalog"].get(m.get("ctype")) or {}


def _place(sid: str) -> str:
    from . import moves as mv
    return mv.place_name(sid)


def _pl(p: str) -> Optional[str]:
    return DIP.player_of(p or "")


def _two_powers(frm: str, to: str, f: str, r: str, what: str, same_player: bool = False) -> None:
    if f not in MAJORS or r not in MAJORS or f == r:
        raise Refused(f"{what}: two major powers")
    if same_player and frm == to and _pl(f) == _pl(r) == frm:
        return
    _sides(frm, to, _pl(f), _pl(r), what)


# 9.2 loans of naval squadrons

def lendable(gv: dict, power: str, space: Optional[str] = None) -> list:
    """The power's squadrons that may be lent: on the main map, not corsairs, not
    captured, not already on loan."""
    from . import movecheck as C
    out = []
    for m in _ms(gv):
        c = _cat(m)
        if m.get("kind") != "unit" or c.get("unit") != "ns" or c.get("power") not in _crowns(power):
            continue
        if de._tm_face(m) != "S" or m.get("boarded") or m.get("lent_to") or C.kind(m.get("space") or "") is None:
            continue
        if space is None or m.get("space") == space:
            out.append(m)
    return out


def loan_port(gv: dict, turn: int, start: str, power: str, lender: Optional[str] = None) -> Optional[str]:
    """9.2: the nearest port the receiving power controls, each Sea Zone crossed
    counting 1 (a tie: the first by name). The straits closed to both powers are not crossed
    (2.4: "also prohibited when lending naval units"), nor Seville's river (16.8)."""
    import heapq
    from . import movecheck as C
    d = de._tm_board_def()
    seas = C._seas()
    b = DIP._board(gv, turn)
    who = [_crowns(p) for p in (lender, power) if p]
    river = lambda s: any(C.river_open(gv, turn, s, q) for q in who)
    coast = {z: sorted(s for s, x in d["spaces"].items() if z in (x.get("ports") or []) and river(s)) for z in seas}
    links = {z: sorted(y for y in seas if y != z and (C.sea_link(z, y) not in (None, "conditional")
                                                      or C.sea_link(z, y) and any(C.strait_open(gv, turn, z, y, q) for q in who)))
             for z in seas}
    ok = lambda s: s in d["spaces"] and (d["spaces"][s].get("ports") or []) and b.in_play(s) \
        and b.controller(s) in _crowns(power)
    dist, q, best = {start: 0}, [(0, start)], None
    while q:
        k, x = heapq.heappop(q)
        if k > dist.get(x, k):
            continue
        if best is not None and k > best[0]:
            break
        if ok(x) and (best is None or (k, x) < best):
            best = (k, x)
        if x in seas:
            nxt = [(y, 0) for y in coast[x]] + [(y, 1) for y in links[x]]
        else:
            nxt = [(z, 1) for z in (d["spaces"].get(x) or {}).get("ports") or [] if z in seas and river(x)] \
                if x == start else []                # never through a port of two seas (Gibraltar)
        for y, w in nxt:
            if k + w < dist.get(y, 10 ** 9):
                dist[y] = k + w
                heapq.heappush(q, (k + w, y))
    return best[1] if best else None


def _loan(gv, turn, frm, to, t, book) -> None:
    f, r, sid, n = t.get("from"), t.get("to"), t.get("space"), t.get("n", 0)
    _two_powers(frm, to, f, r, "A loan of squadrons", same_player=True)
    if {f, r} == {"portugal", "spain"} and gv.get("peace_alcacovas"):
        raise Refused("Portugal and Spain never lend each other squadrons while the Peace of Alcaçovas is in effect (9.2)")
    if _pl(f) != _pl(r):
        if DIP.relation(gv, f, r) != "allied":
            raise Refused(f"{_name(f)} and {_name(r)} are not allied: the loan goes with the alliance (9.2)")
        key, back = f"{_pl(f)}>{_pl(r)}", f"{_pl(r)}>{_pl(f)}"
        if book["lent"].get(back):
            raise Refused("Squadrons are lent one way only between two players in a turn (9.2)")
        book["lent"][key] = book["lent"].get(key, 0) + max(n, 0)
    ships = lendable(gv, f, sid)
    have = sum(int(m.get("v") or 1) for m in ships)
    if n < 1 or n > have:
        raise Refused(f"{_name(f)} has {have} squadron{'s' if have != 1 else ''} to lend in {_place(sid or '')}")
    dest = loan_port(gv, turn, sid, r, f)
    if not dest:
        raise Refused(f"{_name(r)} controls no port the squadrons could reach")
    if f"loan_{r}" not in (de._tm_board_def().get("pieces") or {}):
        raise Refused(f"{_name(r)} has no Loaned markers")
    left = n
    for m in ships:
        if not left:
            break
        v = int(m.get("v") or 1)
        if v > left:                                  # the rest of the stack stays the lender's
            gv["tm_markers"].append(dict(m, v=v - left))
            m["v"] = v = left
        m.update(lent_to=r, space=dest, face="S")     # its own counter, the receiver's Loaned marker on it
        left -= v
    t["dest"] = dest
    from .naval import no_ships_left
    book.setdefault("alone", []).extend(no_ships_left(gv, sid, _pl(f)))        # 5.1; the journal's (apply)


def end_loans(ms: list) -> int:
    """18.4: the Loaned markers come off; the squadrons are their owners' again."""
    n = 0
    for m in ms:
        if m.get("kind") == "unit" and m.get("boarded") and m.get("orig") and not m.get("lent_to") and m.get("space") == "turn_track":
            m["ctype"] = m.pop("orig")                # captured before its own counter was kept (TM-049): eliminated, its owner's again
            m.pop("boarded")
        if m.get("kind") == "unit" and m.get("lent_to") and m.get("ctype") != "tunis.ns":     # 21.8: his while he holds Tunis
            if m.get("boarded") and m.get("space") != "turn_track":
                continue                              # TM-049: captured, not lent: "until eliminated or recaptured"
            for k in ("lent_to", "boarded", "orig"):
                m.pop(k, None)
            n += 1
    return n


# 9.1 a space's control yielded

def yield_problem(gv: dict, turn: int, sid: str, f: str, r: str) -> Optional[str]:
    """Why f may not yield sid to r (9.1 a to f), or None."""
    d = de._tm_board_def()
    sp = d["spaces"].get(sid)
    if not sp:
        return "Not a space of the map"
    b = DIP._board(gv, turn)
    if not b.in_play(sid) or b.controller(sid) not in _crowns(f):
        return f"{_name(f)} does not control {_place(sid)}"
    if r == "portugal" and sp.get("zone") == "Canarias" and gv.get("peace_alcacovas"):
        return (f"Portugal may not hold {_place(sid)}: the Canary Islands are closed to it while the Peace of "
                "Alcaçovas is in effect (20.4)")
    homes = set(b.homes(sid))                     # Castile's too, the Nasrid ones after the surrender (22.1)
    minor = sp.get("home") if sp.get("home") in MN.MINORS else None
    ally = None
    if minor:
        ally = MN.papacy_ally(gv) if minor == "papacy" else \
            _pl(MN.minor_state(gv, minor, d["powers"]).get("control") or "")
        ally = ally if ally in PLAYERS else None
    pair = {_pl(f), _pl(r)}
    from .papal_front import may_control
    if not may_control(gv, _pl(r), sid):
        # the Papacy's own rule rules (point 4 of its addendum): the owner's ruling of 26 Dec 2026
        return f"{_place(sid)} goes only to a power at war with the Papacy (21.7)"
    if r in homes or (r == "spain" and homes & set(SPANISH_CROWNS)):
        return None                                                   # a) back home
    if minor and ally == _pl(r):
        return None                                                   # a) a minor's home to its ally
    if "castile" in homes and pair == {"spain", "portugal"}:
        return None                                                   # b)
    if "aragon" in homes and pair == {"spain", "france"}:
        return None                                                   # c)
    if de.tm_independent_home(gv, sid) and not ally:
        return None                                                   # d)
    if sp.get("zone") == "Navarre" and pair == {"spain", "france"}:
        return None                                                   # e)
    if sp.get("zone") == "Italy" and not ally and pair <= {"spain", "muslim", "france"}:
        return None                                                   # f)
    return f"{_place(sid)} may not go from {_name(f)} to {_name(r)} (9.1 a to f)"


def _control_power(sid: str, r: str) -> str:
    if r != "spain":
        return r
    sp = de._tm_board_def()["spaces"][sid]
    homes = {sp.get("home"), sp.get("home2")}
    if "aragon" in homes or sp.get("zone") in ("Italy", "Sicily", "Sardinia", "Corsica", "Dalmatia"):
        return "aragon"
    return "castile"


def _yield(gv, turn, frm, to, t) -> None:
    f, r, sid = t.get("from"), t.get("to"), t.get("id")
    _two_powers(frm, to, f, r, "A space yielded", same_player=True)
    why = yield_problem(gv, turn, sid or "", f, r)
    if why:
        raise Refused(why)
    de._tm_set_control(gv["tm_markers"], de._tm_board_def(), sid, _control_power(sid, r))


def _vacate(gv, turn, terms: list) -> None:
    """In place, 12.5: the units in the spaces a deal yields are displaced once all of them have changed hands,
    whatever the order of its terms: one about to be yielded is nobody's refuge."""
    from . import events as EV
    from . import engagement as E
    for t in terms:
        if t["kind"] == "space":
            here = sorted({E._power(m) for m in _ms(gv) if m.get("space") == t["id"] and m.get("kind") in ("unit", "leader")
                           and E._power(m) and E.player_of(E._power(m)) != _pl(t["to"])})
            t["displaced"] = EV.displace(gv, turn, t["id"], here) if here else []


# 9.1 militia

def _militia_at(gv: dict, power: str, sid: str) -> dict:
    """{class: units} of the power's militia in a space (the Morisco ones are not the Muslim's to give)."""
    from . import spring as SP
    out = {}
    for m in _ms(gv):
        c = _cat(m)
        if m.get("kind") == "unit" and m.get("space") == sid and c.get("unit") == "inf" \
                and c.get("power") in _crowns(power) and de._tm_face(m) == "M":
            k = SP._cls(m)
            out[k] = out.get(k, 0) + int(m.get("v") or 1)
    return out


def militia_spaces(gv: dict, power: str) -> dict:
    """{space: militia} where the power has some."""
    out = {}
    for m in _ms(gv):
        sid = m.get("space")
        if sid in out or sid not in de._tm_board_def()["spaces"]:
            continue
        n = sum(_militia_at(gv, power, sid).values())
        if n:
            out[sid] = n
    return out


def militia_homes(gv: dict, turn: int, power: str) -> list:
    """Where a power may place militia it receives: its home keys or home strategic
    spaces, controlled by it, free of Unrest (the Winter stacking limits and the pool: _placed)."""
    from . import engagement as E
    d = de._tm_board_def()
    b = DIP._board(gv, turn)
    crowns = [p for p in _crowns(power) if p != "spain"]
    unrest = E.unrest_spaces(gv, crowns)
    return sorted(s for s, sp in d["spaces"].items() if (de._tm_is_key(s) or sp.get("type") == "strategic")       # Paris: 20.7
                  and set(b.homes(s)) & set(crowns) and b.in_play(s)
                  and b.controller(s) in _crowns(power) and s not in unrest)


def _land_units(gv: dict, sid: str, player: str) -> int:
    from . import engagement as E
    return sum(int(m.get("v") or 1) for m in _ms(gv) if m.get("kind") == "unit" and m.get("space") == sid
               and _cat(m).get("unit") not in ("ns", None) and E.player_of(E._power(m)) == player)


def _placed(gv, turn: int, ms: list, r: str, sid: str, k: int) -> list:
    """The counters with k militia more of r's in that space of militia_homes, within the Winter
    stacking limits and r's pool; else Refused."""
    from . import spring as SP
    sp = de._tm_board_def()["spaces"][sid]
    if sp.get("type") == "strategic" and _land_units({"tm_markers": ms}, sid, _pl(r)) + k > 1:
        raise Refused(f"{_place(sid)}: one land unit at most in a strategic space in Winter")
    p = r if r != "spain" else next(h for h in DIP._board(gv, turn).homes(sid) if h in SPANISH_CROWNS)
    cls = f"{p}|inf|M"
    cur = sum(int(m.get("v") or 1) for m in ms if m.get("kind") == "unit" and m.get("space") == sid and SP._cls(m) == cls)
    nxt = SP._remake(ms, cls, [(sid, cur + k)])
    if nxt is None:
        raise Refused(f"{_name(r)} has no militia left in its pool for {_place(sid)}")
    return nxt


def _militia_room(gv, turn: int, r: str, sid: str) -> int:
    """How many of up to three militia (9.1) r could place there now."""
    for k in (3, 2, 1):
        try:
            _placed(gv, turn, _ms(gv), r, sid, k)
            return k
        except Refused:
            pass
    return 0


def _ints(x) -> dict:
    if not isinstance(x, dict):
        raise Refused("Militia: which spaces?")
    try:
        return {str(k): int(v) for k, v in x.items() if int(v)}
    except (TypeError, ValueError):
        raise Refused("Militia: how many?")


def _way(f: str, r: str) -> str:
    """Militia from one player to another in the turn's book; between the powers of one player, from power to power."""
    return f"{f}>{r}" if _pl(f) == _pl(r) else f"{_pl(f)}>{_pl(r)}"


def _militia(gv, turn, frm, to, t, book) -> None:
    from . import winter_home as WH
    f, r = t.get("from"), t.get("to")
    _two_powers(frm, to, f, r, "Militia given", same_player=True)
    if DIP.relation(gv, f, r) == "war":
        raise Refused(f"{_name(f)} and {_name(r)} are at war (9.1)")
    take, place = _ints(t.get("take")), _ints(t.get("place"))
    n = sum(take.values())
    if n != sum(place.values()) or any(v < 0 for v in list(take.values()) + list(place.values())):
        raise Refused("Militia: as many placed as taken")
    key, back = _way(f, r), _way(r, f)
    if book["militia"].get(back):
        raise Refused("Militia go one way only between two players in a turn (9.1)")
    if not 1 <= n or book["militia"].get(key, 0) + n > 3:
        raise Refused("Three militia at most (9.1)")
    book["militia"][key] = book["militia"].get(key, 0) + n
    ms = _ms(gv)
    for sid, k in sorted(take.items()):
        have = _militia_at({"tm_markers": ms}, f, sid)
        if sum(have.values()) < k:
            raise Refused(f"{_name(f)} has {sum(have.values())} militia in {_place(sid)}")
        for cls, v in sorted(have.items()):
            g = min(v, k)
            if g:
                try:
                    ms = WH._remove(ms, sid, cls, g)
                except WH.Refused as e:
                    raise Refused(str(e))
                k -= g
    ok = set(militia_homes(gv, turn, r))
    for sid, k in sorted(place.items()):
        if sid not in ok:
            raise Refused(f"{_place(sid)}: a home key or home strategic space of {_name(r)}, "
                          "controlled by it and free of Unrest (9.1)")
        ms = _placed(gv, turn, ms, r, sid, k)
    gv["tm_markers"] = ms


# 9.1 captured Naos and squadrons

def captured_ships(gv: dict) -> list:
    """[{ref, captor, owner, label}] of the Naos and major powers' squadrons boarded."""
    from . import exploration as XP
    out = []
    for m in _ms(gv):
        if m.get("kind") == "nao" and m.get("boarded"):
            owner = XP._owner(m.get("id"))
            out.append({"ref": f"nao:{m['id']}", "captor": m["boarded"], "owner": owner,
                        "label": f"the Nao {XP.nao_name(m['id'])} of {_name(owner or '')}"})
        elif m.get("kind") == "unit" and m.get("boarded") and m.get("orig"):
            pw = (de._tm_board_def()["catalog"].get(m["orig"]) or {}).get("power")
            owner = _pl(pw)
            if owner:
                ref = f"ns:{m.get('space')}:{m['orig']}"
                if not any(x["ref"] == ref for x in out):
                    out.append({"ref": ref, "captor": m["boarded"], "owner": owner,
                                "label": f"a squadron of {_name(pw)} in {_place(m.get('space') or '')}"})
    return out


def _ship(gv, frm, to, t) -> None:
    ref = str(t.get("ref") or "")
    c = next((x for x in captured_ships(gv) if x["ref"] == ref), None)
    if not c:
        raise Refused("No such captured Nao or squadron")
    _sides(frm, to, c["captor"], c["owner"], "A captured ship")
    t["label"] = c["label"]
    if ref.startswith("nao:"):
        m = next(m for m in _ms(gv) if m.get("kind") == "nao" and m.get("id") == ref[4:] and m.get("boarded"))
        m.pop("boarded", None)
        return
    _k, sid, orig = ref.split(":", 2)
    m = next(m for m in _ms(gv) if m.get("kind") == "unit" and m.get("space") == sid and m.get("orig") == orig and m.get("boarded"))
    m["ctype"] = orig
    m["face"] = "S"
    for k in ("boarded", "orig", "lent_to"):
        m.pop(k, None)


def check(gv: dict, turn: int, frm: str, to: str, terms: list, have=None) -> list:
    """The terms, normalised, if every one is possible now (in order, each on
    the state the ones before it leave); else Refused. have(player, resources):
    how many cards or resources that player could give now (9.1: "Each agreement
    ... must be possible at the time it is declared")."""
    if not isinstance(terms, list) or len(terms) > 12:
        raise Refused("Up to twelve agreements in a deal")
    g = copy.deepcopy(gv or {})
    book = copy.deepcopy(_book(g, turn))
    out = []
    for t in terms:
        t = _norm(t)
        _check_one(g, turn, frm, to, t, book)
        out.append(t)
    for kind in ("cards", "resources") if have else ():
        for f in PLAYERS:
            n = sum(t["n"] for t in out if t["kind"] == kind and t["from"] == f)
            if n and have(f, kind == "resources") < n:
                what = f"{n} card{'' if n == 1 else 's'}" if kind == "cards" else f"{n} resource{'' if n == 1 else 's'}"
                raise Refused(f"{_name(f)} does not have {what} to give (9.1)")
    return out


def store(gv: dict, turn: int, pid, terms: list) -> dict:
    gv = dict(gv or {})
    b = _book(gv, turn)
    b["terms"] = dict(b["terms"], **{str(pid): terms})
    gv[KEY] = b
    return gv


def _papacy_off(gv: dict, turn: int, player: str) -> Optional[str]:
    """9.2: a Christian power allied with the Papacy that allies with the Muslim
    player deactivates it."""
    if MN.papacy_ally(gv) != player:
        return None
    rep = MN.deactivate(gv, "papacy", turn)                # 21.4
    moved = (rep.get("displaced") or []) + (rep.get("returned") or [])
    return f"the Papacy is no longer allied to {_name(player)} (9.2)" + (f"; displaced (12.5): {'; '.join(moved)}" if moved else "")


def apply(port, frm: str, to: str, terms: list) -> dict:
    """Carry out a deal confirmed: checked again, then each term in order."""
    turn = port.turn()
    gv = copy.deepcopy(port.gv())
    terms = check(gv, turn, frm, to, terms, getattr(port, "can_give", None))
    book = _book(gv, turn)
    done, notes, later, ends = [], [], [], []
    alcacovas = papacy_lost = False
    for t in terms:
        if t["kind"] == "peace" and {t["a"], t["b"]} == PS and _first_war(gv):
            alcacovas = True
        _check_one(gv, turn, frm, to, t, book)
        done.append(describe(gv, t))
        if t["kind"] == "alliance":
            pair = {t["a"], t["b"]}
            mus = pair & set(MUSLIM_POWERS)
            chr_ = pair & set(CHRISTIAN)
            if mus and chr_:
                n = _papacy_off(gv, turn, next(iter(chr_)))
                if n:
                    notes.append(n)
                    papacy_lost = True
        if t["kind"] in ("cards", "resources"):
            later.append(t)
    _vacate(gv, turn, terms)
    for t in terms:
        if t["kind"] == "space" and t.get("displaced"):
            notes.append(f"displaced from {_place(t['id'])} (12.5): " + ", ".join(t["displaced"]))
        if t["kind"] == "peace" and not alcacovas:            # no enemy besieges (2.2, 15): as the signing of Alcaçovas does
            from . import sieges as SG
            gv, over = SG.peace(gv, turn, DIP.player_of(t["a"]), DIP.player_of(t["b"]))
            ends += over
    alone = book.pop("alone", [])
    gv[KEY] = book
    port.save_gv(gv)
    for ev in alone:
        port.log("tm_naval_leader_alone", ev)
    for ev in ends:
        port.log("tm_siege_end", ev)
    if alcacovas:
        port.sign_alcacovas(frm)
        notes.append("the Peace of Alcaçovas is signed: its immediate effects are applied (20.4)")
    if papacy_lost:                                       # 21.7 Muslim Alliance: at once
        draw = getattr(port, "draw_to_hand", None)
        if draw and draw("muslim", "main"):
            notes.append("the Muslim player draws a card (21.7)")
    for t in later:
        got = port.random_give(t["from"], t["to"], t["kind"] == "resources", t["n"])
        if got < t["n"]:
            notes.append(f"{_name(t['from'])} had only {got} {t['kind']} to give")
    return {"terms": done, "notes": notes}


def options(gv: dict, turn: int, frm: str, to: str) -> dict:
    """What the page offers for a deal between two players (the server checks it all again)."""
    pw = lambda p: DIP.powers_of(gv, p)
    pairs = [(a, b) for a in pw(frm) for b in pw(to)] if frm != to else []
    caps = []
    for m in DIP.markers(gv):
        if m.get("kind") != "leader":
            continue
        L, captor, owner = _leader(gv, m.get("id"))
        if captor and not L.get("naval") and {captor, owner} == {frm, to} and frm != to:
            caps.append({"id": m["id"], "name": L.get("name", m["id"]), "captor": captor,
                         "spaces": [{"id": s, "name": _place(s)} for s in leader_spaces(gv, turn, L.get("power"))]})
    powers = de._tm_board_def()["powers"]
    infl = {m: MN.minor_state(gv, m, powers)["infl"] for m in MN.MINORS}
    def ok(terms):
        try:
            check(gv, turn, frm, to, terms)
            return True
        except Refused:
            return False
    peace = [p for p in pairs if ok([{"kind": "peace", "a": p[0], "b": p[1]}])]
    mine = pw(frm) if frm == to else pw(frm) + pw(to)
    other = lambda q: [x for x in (pw(frm) if frm == to else (pw(to) if _pl(q) == frm else pw(frm))) if x != q]
    fleets = []
    for q in mine:
        at = {}
        for m in lendable(gv, q):
            at[m["space"]] = at.get(m["space"], 0) + int(m.get("v") or 1)
        fleets += [{"power": q, "space": sid, "name": _place(sid), "n": n, "to": other(q)} for sid, n in sorted(at.items())]
    spaces = []
    if len(mine) > 1:
        d = de._tm_board_def()
        b = DIP._board(gv, turn)
        for sid in sorted(d["spaces"]):
            c = b.controller(sid) if b.in_play(sid) else None
            for q in mine:
                if c in _crowns(q):
                    spaces += [{"id": sid, "name": _place(sid), "from": q, "to": r} for r in other(q)
                               if not yield_problem(gv, turn, sid, q, r)]
    book = _book(gv, turn)["militia"]
    left = lambda f, r: 0 if book.get(_way(r, f)) else 3 - book.get(_way(f, r), 0)      # one way, three at most (9.1)
    homes = {}                                         # where each may place some, and how many
    for q in (mine if len(mine) > 1 else []):
        room = [(s, _militia_room(gv, turn, q, s)) for s in militia_homes(gv, turn, q)]
        homes[q] = [{"space": s, "name": _place(s), "n": n} for s, n in room if n]
    # who may receive each power's: not one at war with it, unless this same deal may make the peace first
    recv = {q: [{"power": r, "n": left(q, r)} for r in other(q) if homes[r] and left(q, r) > 0
                and (DIP.relation(gv, q, r) != "war" or any({q, r} == set(p) for p in peace))] for q in homes}
    militia = {q: [{"space": s, "name": _place(s), "n": n} for s, n in sorted(militia_spaces(gv, q).items())] if recv[q] else []
               for q in homes}
    # 9.1: the levels each may really cede to the other
    cede = []
    for f, r in ((frm, to), (to, frm)) if frm != to else ():
        for m in MN.MINORS:
            n = next((n for n in (2, 1) if ok([{"kind": "influence", "from": f, "to": r, "minor": m, "n": n}])), 0)
            if n:
                cede.append({"from": f, "to": r, "minor": m, "n": n})
    ships = [x for x in captured_ships(gv) if {x["captor"], x["owner"]} == {frm, to} and frm != to]
    return {"peace": peace, "alcacovas": _first_war(gv) and any(set(p) == PS for p in peace), "sides": {frm: pw(frm), to: pw(to)}, "fleets": fleets, "spaces": spaces, "militia": militia, "militia_homes": homes, "militia_to": recv,
            "ships": ships,
            "alliance": [p for p in pairs if ok(([{"kind": "peace", "a": p[0], "b": p[1]}] if p in peace else [])
                                                + [{"kind": "alliance", "a": p[0], "b": p[1]}])],
            "captives": caps, "influence": infl, "cede": cede, "minors": list(MN.MINORS),
            "names": {p: _name(p) for p in list(MAJORS) + list(MN.MINORS) + list(PLAYERS)}}
