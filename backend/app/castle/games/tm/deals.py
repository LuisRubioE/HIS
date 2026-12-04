"""TM Negotiation Segment (9.1) and Alliances (9.2): the binding part of a deal.

A proposal on the Diplomacy panel keeps its free text (the non-binding part)
and may carry *terms*, the agreements of 9.1 that change the game state. They
are checked when the deal is announced (each must be possible then) and again
when the other party confirms it: an earlier confirmation may have made one
impossible (9.1 Restrictions), and then the deal can only be declined. A deal
confirmed is carried out at once, all its terms in order.

Terms (a list of dicts, "kind" first):
  peace      {a, b}            two major powers at war end it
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

Each term binds the two players of the deal, one on each side. Cards and
resources go one way between two players in a turn, at most two.

Not here yet (the map still does them by hand): loans of naval squadrons, a
space's control yielded, militia, captured Naos and squadrons returned.

The rules work on game_variables; what they need from the game goes through a
port: gv(), save_gv(gv), turn(), random_give(frm, to, resources, n) -> int.
"""
import copy
from types import SimpleNamespace
from typing import List, Optional

from ... import deck_engine as de
from . import diplomacy as DIP
from . import minors as MN

KINDS = ("peace", "alliance", "leader", "no_roll", "cards", "resources", "influence")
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
    keys = [k for k in DIP.home_keys(gv, turn, power)
            if DIP._board(gv, turn).controller(k) == power]
    if keys:
        return keys
    d = de._tm_board_def()
    b = DIP._board(gv, turn)
    return [sid for sid, sp in d["spaces"].items() if power in (sp.get("home"), sp.get("home2"))
            and sp.get("type") in ("fortified", "strategic") and b.in_play(sid) and b.controller(sid) == power]


def describe(gv: dict, t: dict) -> str:
    k = t.get("kind")
    if k == "peace":
        return f"peace between {_name(t['a'])} and {_name(t['b'])}"
    if k == "alliance":
        return f"alliance of {_name(t['a'])} and {_name(t['b'])} for this turn"
    if k in ("leader", "no_roll"):
        L = de._tm_board_def()["leaders"].get(t.get("id")) or {}
        n = L.get("name", t.get("id"))
        return f"{n} returned home" if k == "leader" else f"no benefit roll for the captive {n}"
    if k in ("cards", "resources"):
        what = "card" if k == "cards" else "resource"
        return f"{t['n']} {what}{'s' if t['n'] != 1 else ''} at random from {_name(t['from'])} to {_name(t['to'])}"
    if k == "influence":
        return (f"{t['n']} level{'s' if t['n'] != 1 else ''} of influence over {_name(t['minor'])} "
                f"from {_name(t['from'])} to {_name(t['to'])}")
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
    if k in ("peace", "alliance"):
        a, b = t.get("a"), t.get("b")
        if a not in MAJORS or b not in MAJORS or a == b:
            raise Refused(f"{k.title()}: two major powers")
        _sides(frm, to, DIP.player_of(a), DIP.player_of(b), describe(gv, t).capitalize())
        rel = DIP.relation(gv, a, b)
        if k == "peace":
            if rel != "war":
                raise Refused(f"{_name(a)} and {_name(b)} are not at war")
            if DIP.cost_raw(a, b) == "WAR":
                raise Refused(f"The war between {_name(a)} and {_name(b)} never ends")
            DIP._set_relation(gv, a, b, None)
            return
        if rel == "war":
            raise Refused(f"{_name(a)} and {_name(b)} are at war: make the peace first in this deal (9.2)")
        if rel == "allied":
            raise Refused(f"{_name(a)} and {_name(b)} are already allied")
        other = {"portugal": "spain", "spain": "portugal"}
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
        gv.update(DIP._place_leader(gv, t["id"], t.get("space") or (opts[0] if opts else None)))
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
    raise Refused("Unknown kind of agreement")


def check(gv: dict, turn: int, frm: str, to: str, terms: list) -> list:
    """The terms, normalised, if every one is possible now (in order, each on
    the state the ones before it leave); else Refused."""
    if not isinstance(terms, list) or len(terms) > 12:
        raise Refused("Up to twelve agreements in a deal")
    g = copy.deepcopy(gv or {})
    book = copy.deepcopy(_book(g, turn))
    out = []
    for t in terms:
        t = _norm(t)
        _check_one(g, turn, frm, to, t, book)
        out.append(t)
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
    gv["papacy_ally"] = "none"
    if gv.get("tm_board") and isinstance(gv.get("tm_markers"), list):
        ms = [m for m in gv["tm_markers"] if isinstance(m, dict)]
        board = de._TmBoard(SimpleNamespace(game_variables=gv), turn)
        MN.transfer_spaces(ms, board, de._tm_board_def(), "papacy", MN.MAIN_POWER[player], None)
        gv["tm_markers"] = ms
    return f"the Papacy is no longer allied to {_name(player)} (9.2)"


def apply(port, frm: str, to: str, terms: list) -> dict:
    """Carry out a deal confirmed: checked again, then each term in order."""
    turn = port.turn()
    gv = port.gv()
    terms = check(gv, turn, frm, to, terms)
    book = _book(gv, turn)
    done, notes, later = [], [], []
    for t in terms:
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
        if t["kind"] in ("cards", "resources"):
            later.append(t)
    gv[KEY] = book
    port.save_gv(gv)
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
                         "spaces": leader_spaces(gv, turn, L.get("power"))})
    powers = de._tm_board_def()["powers"]
    infl = {m: MN.minor_state(gv, m, powers)["infl"] for m in MN.MINORS}
    def ok(terms):
        try:
            check(gv, turn, frm, to, terms)
            return True
        except Refused:
            return False
    peace = [p for p in pairs if ok([{"kind": "peace", "a": p[0], "b": p[1]}])]
    return {"peace": peace,
            "alliance": [p for p in pairs if ok(([{"kind": "peace", "a": p[0], "b": p[1]}] if p in peace else [])
                                                + [{"kind": "alliance", "a": p[0], "b": p[1]}])],
            "captives": caps, "influence": infl, "minors": list(MN.MINORS),
            "names": {p: _name(p) for p in list(MAJORS) + list(MN.MINORS) + list(PLAYERS)}}
