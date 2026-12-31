"""Imperial Elegy: what each card's event does, one function a card (events.py runs them).

The texts are the catalogue's (catalog.json). Where a card leaves something open, the reading is
named here and listed in docs/CASTLE_IE_PREGUNTAS_MESA.md. "Choose" is the active player's choice
unless the card names another; a choice with a single answer is made by the server. The moments of the
response and combat cards are in responses.py, the Italian tables in events_italy.py.
"""
from typing import Dict, List, Optional

from . import control as C
from . import effects as EFF
from . import influence as INF
from . import nonplayer as NP
from . import sequence as SEQ
from . import tables as T
from .events import (Ev, View, PLAYERS, after_card_first, cap, handler, pname, set_lasting, lasting, sname)

GERMAN_MINORS = ("bavaria", "saxony", "hanover")
BALKAN_MINORS = ("serbia", "bulgaria", "romania", "greece")          # and Bosnia, once independent
COL_TOP = 4                                                         # the City of Light counter's last face


# ── the cards whose whole event is a switch (effects.py turns it on as the card is played) ───

@handler("IE-041", "IE-080", "IE-085", "IE-091", "IE-093")
def lasting_only(e: Ev) -> None:
    e.say("In force from now on (see the events in force)")


@handler("IE-082")
def wilhelm(e: Ev) -> None:
    e.say("At the end of this turn Otto von Bismarck leaves the game")


# ── readings of the board several cards share ────────────────────────────────

def controlled(v: View, sid: str) -> Optional[str]:
    """The player that controls the space (nobody while rebels are there, 21.1)."""
    c = v.ctl.controller(sid)
    return c if c in PLAYERS else None


def has_pac(v: View, sid: str) -> bool:
    return any(v.group(m) == "pacification" for m in v.at(sid))


def marker_here(v: View, sid: str) -> Optional[str]:
    """The player with an influence or a control marker in the space (the counter itself)."""
    return next((v.power(m) for m in v.at(sid, "influence") if v.power(m) in PLAYERS), None)


def minority(v: View, sid: str) -> bool:
    return bool((v.b.spaces.get(sid) or {}).get("nat"))


def balkan(v: View, sid: str) -> bool:
    return "balkans" in ((v.b.spaces.get(sid) or {}).get("fp") or ())


def qing_space(v: View, sid: str) -> bool:
    return (v.b.spaces.get(sid) or {}).get("owner") == "qing"


def territories(v: View, sid: str) -> bool:
    return v.cont(sid) in ("asia", "africa", "north_america")


def add_face(m: dict, n: int, top: int) -> int:
    f = max(0, min(top, int(m.get("face") or 0) + n))
    if f:
        m["face"] = f
    else:
        m.pop("face", None)
    return f


def lose_step(v: View, m: dict) -> str:
    """One step off an army: reduced, or eliminated (5.1)."""
    from . import end_steps as ES
    nm = ES.uname(v.b, m["type"])
    if int(m.get("face") or 0) == 0:
        m["face"] = 1
        return f"{nm} in {sname(m.get('space'))} is reduced"
    ES.eliminate(v.ms, v.b, [m])
    return f"{nm} in {sname(m.get('space'))} is eliminated"


# ── what a card prints as "Playable if" (sequence_db.card_problems refuses the event) ────────

def _played(v: View, nid: str) -> bool:
    """The card was played for its event earlier in the game (or fired from a discard)."""
    from ... import models as cm
    for (d,) in v.db.query(cm.CastleActionLog.action_data).filter(
            cm.CastleActionLog.game_id == v.game.id, cm.CastleActionLog.action_type == "ie_event"):
        if (d or {}).get("nid") == nid:
            return True
    return False


def _morocco(v: View, p: str) -> bool:
    own = v.ctl.owner("morocco")
    return own in PLAYERS and own != p


def _japan(v: View, p: str) -> bool:
    return NP.in_game(v.ctl, "japan") and v.ctl.owner("japan") == "japan" and v.allies.get("japan") in (None, p)


REQUIRE = {
    "IE-008": (lambda v, p: v.gv.get("dual_monarchy_played"), "Kaiserreich comes after The Dual Monarchy"),
    "IE-021": (lambda v, p: False, "this card works only as an Industrialization card"),
    "IE-031": (lambda v, p: marker_here(v, "afghanistan"), "a player needs influence or control in Afghanistan"),
    "IE-049": (lambda v, p: v.independent("bavaria") and v.allies.get("bavaria") == "austria",
               "Bavaria must be independent and Austria's ally"),
    "IE-068": (lambda v, p: not INF.civil_war(v.ms), "the American Civil War is in effect, or the CSA is independent"),
    "IE-070": (lambda v, p: not v.ctl.italy_unified, "Italy is unified"),
    "IE-071": (lambda v, p: v.ctl.owner("egypt") not in PLAYERS, "a player controls Egypt"),
    "IE-079": (lambda v, p: v.ctl.owner("tunisia") == "ottoman" or (v.ctl.owner("tripoli") == v.ctl.owner("benghazi") == "ottoman"),
               "the Ottoman Empire controls neither Tunisia nor Libya"),
    "IE-081": (lambda v, p: v.ctl.owner("central_asia") == "russia", "Russia must control Central Asia"),
    "IE-087": (lambda v, p: v.spaces(lambda s: v.cont(s) == "africa" and marker_here(v, s)),
               "an African space needs a player's influence or control marker"),
    "IE-096": (_japan, "it comes after the Meiji Restoration, while no other player controls Japan"),
    "IE-102": (_morocco, "another player must control Morocco"),
    "IE-103": (lambda v, p: (C.flashpoints(v.ms).get("balkans") or {}).get("dominator") != "ottoman",
               "the Ottoman Empire controls the Balkans flashpoint"),
    "IE-108": (lambda v, p: EFF.active(v.gv, "dreadnought"), "Dreadnought has not been played"),
    "IE-112": (lambda v, p: _played(v, "IE-095"), "Death of Franz Joseph has not been played"),
}


def requirement(db, game, power: str, nid: str) -> Optional[str]:
    """Why the event may not be played now (the card's own words), or None."""
    r = REQUIRE.get(nid)
    return None if r is None or r[0](View(db, game), power) else r[1]


def no_effect(e: Ev, why: str) -> None:
    e.say(f"No effect: {why}")


# ── mandatory events ─────────────────────────────────────────────────────────

@handler("IE-013", "IE-014")
def colonial_conflict(e: Ev) -> None:
    ok = e.see(lambda v: v.spaces(lambda s: territories(v, s) and controlled(v, s) and not has_pac(v, s)
                                  and not v.ctl.is_home(controlled(v, s), s)))
    s = e.space(e.who, "the space whose hold is in question", ok)
    if not s:
        return no_effect(e, "no space a player controls outside its home, without a pacification marker")
    e.pacification(s, 2 if e.see(lambda v: v.b.spaces[s].get("type") == "navalbase") else 0)


def alliance_event(e: Ev, reason: str) -> None:
    """IE-015 and IE-111: your chit one box, then everybody's resolution (8.6)."""
    from . import alliances as AL
    from . import war as WAR
    from .events import _de

    def boxes(v):
        pos = v.pos(e.who)
        out = []
        for st, side in ((-1, "ta"), (1, "te")):
            if pos is None or not -2 <= pos + st <= 2:
                continue
            if pos == 0 and AL.members(v.ms, side, e.who) >= AL.MAX_PLAYERS:
                continue
            out.append([str(st), WAR._box(AL.BOXES[pos + st + 2])])
        return {"pos": pos, "opts": out}
    r = e.see(boxes)
    a = e.ask(e.who, "shift your marker on the Alliance Track", [(i, cap(b)) for i, b in r["opts"]], rule="8.4")
    if a:
        e.shift(e.who, int(a))

    def resolve():
        d = _de()
        d.ie_alliance_resolution(e.db, e.game, e.uid, e.uname, reason=reason)
        return True

    def keep():
        # "If you began this impulse in the neutral box, you cannot shift back into neutrality"
        from sqlalchemy.orm.attributes import flag_modified
        gv = dict(e.game.game_variables or {})
        gv["ie_alliance_stuck"] = e.who if r["pos"] == 0 else None
        e.game.game_variables = gv
        flag_modified(e.game, "game_variables")
        return True
    e.rec("stuck", keep)
    e.rec("resolution", resolve)
    e.hold("resolved", lambda: not (e.game.game_variables or {}).get("ie_alliance_res"))

    def count(v):
        pos = [v.pos(p) or 0 for p in v.players()]
        ta, te = sum(1 for x in pos if x < 0), sum(1 for x in pos if x > 0)
        return [ta, te, len(pos) - ta - te]
    ta, te, neutral = e.see(count)
    if ta + te > neutral or max(ta, te) >= 3:
        e.say(f"Players: {ta} in the Triple Alliance, {te} in the Triple Entente, {neutral} neutral: World Tension rises")
        e.tension(1)
    else:
        e.say(f"Players: {ta} in the Triple Alliance, {te} in the Triple Entente, {neutral} neutral: World Tension stays")


@handler("IE-015")
def shifting_alliances(e: Ev) -> None:
    alliance_event(e, "shifting_alliances")


@handler("IE-111")
def alliance_system(e: Ev) -> None:
    alliance_event(e, "alliance_system")


def reserve_losses(v: View, p: str, n: int = 2) -> List[List[str]]:
    """[[id, label]...]: the distinct ways p's reserve armies lose n steps. id: "type*steps+..."."""
    res = sorted((m for m in v.ms if m.get("space") == f"pd.{p}.reserve" and v.group(m) == "army"),
                 key=lambda m: m["type"])
    steps = [(m["type"], 1 if int(m.get("face") or 0) else 2) for m in res]
    if sum(s for _t, s in steps) <= n:
        return [["all", "Every reserve step"]]

    def kind(t):
        pc = v.b.pieces.get(t) or {}
        return "Arab " if pc.get("arab") else "Indian " if pc.get("indian") else ""
    seen: Dict[tuple, List[str]] = {}

    def go(i, left, taken):
        if left == 0:
            bits = tuple(sorted((kind(t), s, k) for t, s, k in taken))
            if bits not in seen:
                txt = " and ".join(f"{'eliminate' if s == k else 'reduce'} a {'full' if s == 2 else 'reduced'} {kd}reserve army"
                                   for kd, s, k in bits)
                seen[bits] = ["+".join(f"{t}*{k}" for t, s, k in taken), cap(txt)]
            return
        if i >= len(steps):
            return
        t, s = steps[i]
        for k in range(min(s, left), -1, -1):
            go(i + 1, left - k, taken + ([(t, s, k)] if k else []))
    go(0, n, [])
    return list(seen.values())


@handler("IE-016")
def liberal_reforms(e: Ev) -> None:
    ways = e.see(lambda v: {p: reserve_losses(v, p) for p in v.players()})
    ps = [p for p in PLAYERS if p in ways]
    ans = e.ask_all([dict(who=p, msg="your reserve armies lose 2 steps", options=[tuple(o) for o in ways[p]],
                          default=ways[p][0][0]) for p in ps])

    def f(v):
        out = []
        for p, a in zip(ps, ans):
            res = [m for m in v.ms if m.get("space") == f"pd.{p}.reserve" and v.group(m) == "army"]
            if a["pick"] == "all":
                n = sum(1 if int(m.get("face") or 0) else 2 for m in res)
                v.drop(lambda m: any(m is x for x in res))
            else:
                n = 0
                for x in str(a["pick"]).split("+"):
                    t, _, k = x.partition("*")
                    m = next((m for m in res if m["type"] == t), None)
                    for _i in range(int(k or 0)):
                        if m is not None:
                            lose_step(v, m)
                            n += 1
            out.append(f"{cap(pname(p))} loses {n} reserve army steps" if n != 1 else f"{cap(pname(p))} loses 1 reserve army step")
        return out
    e.do("reserves", f, loc=False)


@handler("IE-017")
def assassination(e: Ev) -> None:
    e.tension(1)
    p = e.player(e.who, "the player that decreases its stability or discards a card", e.players())
    if p:
        e.stability_or_card(p)


@handler("IE-028")
def sea_power(e: Ev) -> None:
    from ... import ie_tracks as IET
    from . import industrialize as IND
    r = e.see(lambda v: {p: IET.power_projection(v.ms, p)["value"] for p in v.players()})
    dom = IND.dominating(r)
    if "uk" in dom:
        nxt = max([n for p, n in r.items() if p != "uk"] or [0])
        if not (r["uk"] > nxt and r["uk"] >= 2 * nxt):
            dom.discard("uk")
            e.say(f"The UK's power projection ({r['uk']}) is not double the next one's ({nxt}): no card marker")
    for p in SEQ.order_of(dom):
        e.card_marker(p, "card_plus1")
    if not dom:
        e.say("Nobody takes a card marker")


@handler("IE-032")
def american_civil_war(e: Ev) -> None:
    def f(v):
        if not any(m.get("type") == "m_csa_control" for m in v.ms):
            v.put("m_csa_control", "the_south")
        return ("The South rebels: the UK and France may each send one diplomacy marker and one naval squadron to The "
                "South; the die is rolled at the start of the End Phase")
    e.do("south", f, loc=False)
    e.rec("lasting", lambda: set_lasting(e.db, e.game, "civil_war", True) or True)


@handler("civil_war_ends")
def civil_war_ends(e: Ev) -> None:
    def supporters(v):
        out = {}
        for p in ("uk", "france"):
            d = min(1, sum(1 for m in v.at("the_south", "diplomacy") if v.power(m) == p))
            n = min(1, sum(1 for m in v.at("the_south", "naval") if v.power(m) == p))
            if d + n:
                out[p] = d + n
        return out
    e.rec("lasting", lambda: set_lasting(e.db, e.game, "civil_war", None) or True)
    if not e.see(lambda v: INF.civil_war(v.ms)):
        return
    sup = e.see(supporters)
    d = e.die("does the CSA become independent?")
    total = d + sum(sup.values())
    won = total >= 6
    e.say(f"Die {d}" + "".join(f" +{n} {pname(p)}" for p, n in sup.items()) + f" = {total}: "
          + ("the Confederate States are independent" if won else "the Union wins"))

    def ships_home(v):
        """The squadrons leave The South for the North Atlantic Box beside it."""
        out = []
        for m in v.at("the_south", "naval"):
            m["space"] = "north_atlantic"
            out.append(f"{cap(pname(v.power(m)))}'s naval unit goes to the North Atlantic Box")
        return out
    if not won:
        def f(v):
            v.drop(lambda m: m.get("space") == "the_south" and v.group(m) in ("diplomacy", "minor_control"))
            return ships_home(v)
        e.do("union", f, loc=False)
        return
    best = [p for p in sup if sup[p] == max(sup.values())] if sup else []
    if len(best) == 2:
        a, b = e.die("the UK (tie)"), e.die("France (tie)")
        while a == b:
            a, b = e.die("the UK (tie)"), e.die("France (tie)")
        best = ["uk" if a > b else "france"]

    def f(v):
        v.drop(lambda m: m.get("space") == "the_south" and v.group(m) == "diplomacy")
        if best:
            v.put(f"{best[0]}_dipl", "the_south", 1)
            return [f"{cap(pname(best[0]))} is the permanent ally of the Confederate States (+1 colonial key)"] + ships_home(v)
        return ships_home(v)
    e.do("csa", f, loc=False)
    for p in sup:
        e.card_marker(p)


def india(e: Ev, face: int) -> bool:
    """The Indian Stability marker to its stable (0) or unstable (1) side; False when it was there already."""
    was = e.see(lambda v: int((v.one("uk_india") or {}).get("face") or 0))
    if was == face:
        return False

    def f(v):
        m = v.need("uk_india")
        m.pop("face", None)
        if face:
            m["face"] = face
        return f"India is {'unstable' if face else 'stable'}"
    e.do("india", f, loc=False)
    return True


def india_gone(e: Ev) -> bool:
    from . import national as NAT
    return e.see(lambda v: bool(NAT.india_independent(v.gv)))


@handler("IE-033")
def sepoy_mutiny(e: Ev) -> None:
    if india_gone(e):
        return no_effect(e, "India is independent")
    india(e, 1)
    e.rebels("india", army="m_sepoy_army")


@handler("IE-053")
def powder_keg(e: Ev) -> None:
    e.tension(1)

    def look(v):
        ot = v.spaces(lambda s: balkan(v, s) and s != "istanbul" and controlled(v, s) == "ottoman")
        ind = [m for m in ("bosnia",) + BALKAN_MINORS if v.independent(m)]
        return {"ot": ot, "ind": ind}
    r = e.see(look)
    a = e.ask(e.who, "what the powder keg does",
              ([("rebels", "2 rebel armies in Ottoman spaces of the Balkans")] if r["ot"] else [])
              + ([("minor", "An independent Balkan power gains an army and looks for an ally")] if r["ind"] else []))
    if a == "rebels":
        left = list(r["ot"])
        for k in range(min(2, len(left))):
            s = e.space(e.who, f"where rebel army {k + 1} rises", left)
            left.remove(s)
            e.rebels(s)
    elif a == "minor":
        m = e.ask(e.who, "the Balkan power that gains an army", [(x, cap(pname(x))) for x in r["ind"]])
        gain_army(e, m)
        seek_ally(e, m)
    else:
        no_effect(e, "no Ottoman space nor independent power in the Balkans")


def gain_army(e: Ev, minor: str) -> None:
    """"gains an army (if able)": a counter of its own left, in its own space, full strength."""
    def f(v):
        t = next((t for t in NP.standing_types(v.b, minor) if v.left(t) > 0
                  or any(m.get("type") == t and m.get("space") == NP.BOX for m in v.ms)), None)
        s = NP._home_space(v.ctl, minor)
        if t is None or s is None:
            return f"{cap(pname(minor))} gains no army ({'no counter left' if t is None else 'no space of its own'})"
        v.drop(lambda m: m.get("type") == t and m.get("space") == NP.BOX)
        v.put(t, s)
        return f"{cap(pname(minor))} gains an army in {sname(s)}"
    e.do("army", f, loc=False)


def seek_ally(e: Ev, minor: str) -> None:
    """The Minor Power Alliance table (13.4.3): each power in its order may take the alliance."""
    row = T.MINOR_ALLIANCE_TABLE["greece" if minor == "greece" else "balkan_state"]
    there = e.players()
    now = e.see(lambda v: v.allies.get(minor))
    for tier in row:
        ps = [p for p in tier or () if p in there]
        if len(ps) == 2:
            a, b = 0, 0
            while a == b:
                a, b = e.die(f"{pname(ps[0])} (Minor Power Alliance table)"), e.die(f"{pname(ps[1])} (Minor Power Alliance table)")
            if b > a:
                ps.reverse()
            e.say(f"{cap(pname(minor))} turns first to {pname(ps[0])} ({max(a, b)} against {min(a, b)})")
        for p in ps:
            if e.yes(p, f"{cap(pname(minor))} asks for your alliance", "Accept", "Decline", rule="13.4.3", default="yes"):
                if p == now:
                    e.say(f"{cap(pname(minor))} keeps its alliance with {pname(p)}")
                else:
                    e.ally(p, minor)
                return
    e.say(f"No player takes the alliance of {pname(minor)}")


@handler("IE-055")
def suez_canal(e: Ev) -> None:
    def f(v):
        m = v.need("suez")
        m["face"] = 1
        return "The Suez Canal is open: the Mediterranean and the Indian Ocean are connected; Egypt is a flashpoint"
    e.do("suez", f, loc=False)


@handler("IE-069", "IE-104")
def tension_down(e: Ev) -> None:
    e.tension(-1)


@handler("IE-072")
def meiji(e: Ev) -> None:
    def f(v):
        out = []
        for t, what in (("m_japan_army_1", "army"), ("m_japan_sq", "naval squadron")):
            if v.left(t) > 0:
                v.put(t, "japan")
                out.append(what)
        if not out:
            return "Japan is in the game: diplomacy and ally markers may be placed there"
        return f"Japan has an {' and a '.join(out)}: diplomacy and ally markers may be placed there"
    e.do("japan", f, loc=False)


@handler("IE-073")
def economic_panic(e: Ev) -> None:
    ps = e.players()
    ans = e.ask_all([dict(who=p, msg="discard a random card, or lose one stability",
                          options=[("stability", "Lose one stability"), ("card", "Discard a random card")],
                          default="stability") for p in ps])
    for p, a in zip(ps, ans):
        if a["pick"] == "stability":
            e.stability(p, -1)
    for p, a in zip(ps, ans):
        if a["pick"] == "card":
            e.db.info["ie_ev_defer"] = True          # 9.1.4: those that fire wait, and go in turn order
            try:
                done = e.discard_random(p)
            finally:
                e.db.info.pop("ie_ev_defer", None)
            if not done:
                e.card_marker(p)


@handler("IE-074")
def berlin_conference(e: Ev) -> None:
    e.do("flag", lambda v: ((v.one("berlin_conference") or {}).update(face=1), None)[1], loc=False)

    def free(v):
        return v.spaces(lambda s: v.b.spaces[s].get("map") == "africa" and v.ctl.owner(s) is None
                        and not v.at(s, "influence"))
    there = e.players()
    italy = e.see(lambda v: v.ctl.italy_unified)
    belgian = e.see(lambda v: next((p for m, p in v.allies.items() if m == "belgium"), None))
    friend = e.see(lambda v: _italian_friend(v))
    order, short = [e.who], 0
    turn = [p for p in ("uk", "france", "germany") if p in there] + (["italy"] if italy else [])
    if not turn:
        turn = [e.who]
    k = 0
    while True:
        p = order.pop(0) if order else turn[(k := k + 1) % len(turn) - 1]
        ss = e.see(free)
        if not ss:
            break
        chooser = p if p != "italy" else (friend or e.who)
        if not e.see(lambda v: v.left(f"{p}_infl" if p != "italy" else "m_italy_control") > 0):
            e.say(f"{cap(pname(p))} has no influence counter left (4.2)")
            short += 1
            if short > len(turn):
                break
            continue
        short = 0
        s = e.space(chooser, "an influence marker in Africa" + ("" if p != "italy" else " for Italy"), ss, rule="12.5.2")
        e.do("influence", lambda v, p=p, s=s: (v.put(f"{p}_infl" if p != "italy" else "m_italy_control", s),
                                               f"{cap(pname(p))} has influence in {sname(s)}")[1], loc=False)
        if p == belgian:
            ss = e.see(free)
            b = e.space(p, "the Belgian control marker, once in this conference", ss, none="Not now")
            if b:
                belgian = None
                e.control(b, "belgium")
    e.say("The Berlin Conference is over: " + ("no power has a marker left (4.2)" if e.see(free) else
                                                   "every uncontrolled space of the Africa map holds a marker"))


def _italian_friend(v: View) -> Optional[str]:
    """The player allied with a unified Italy: the only one in its alliance; none, or several, the active player."""
    if not v.ctl.italy_unified:
        return None
    ps = [p for p in v.players() if v.allied(p, "italy")]
    return ps[0] if len(ps) == 1 else None


@handler("IE-092")
def naval_arms_race(e: Ev) -> None:
    def seas(v, p):
        return {z for s in v.b.spaces if v.ctl.controller(s) == p for z in v.b.ports(s, v.ctl.suez_built)}

    def rivals(v):
        mine = seas(v, e.who)
        return [p for p in v.players() if p != e.who and not v.allied(p, e.who) and (p == "uk" or mine & seas(v, p))]
    p = e.player(e.who, "your rival in the naval race (not your ally)", e.see(rivals))
    if p:
        def f():
            gv = dict(e.game.game_variables or {})
            r = dict((gv.get("ie_effects") or {}).get("naval_arms_race") or {"turn": e.turn, "by": e.who})
            r["with"] = p
            gv["ie_effects"] = dict(gv.get("ie_effects") or {}, naval_arms_race=r)
            e.game.game_variables = gv
            from sqlalchemy.orm.attributes import flag_modified
            flag_modified(e.game, "game_variables")
            e.db.flush()
            return True
        e.rec("race", f)
        e.say(f"{cap(pname(e.who))} and {pname(p)}: squadrons and dreadnoughts at 1 CP less this turn and the next")
        a, b = e.see(lambda v: [v.pos(e.who) or 0, v.pos(p) or 0])
        low = e.who if a < b else p if b < a else (e.who if e.die("which of the two leans to the Triple Alliance (1-3 the "
                                                                "active player)") <= 3 else p)
        e.shift(low, -1)
        e.shift(p if low == e.who else e.who, 1)
    else:
        e.say("No power to race: no discount and no shift")
    e.tension(1)


@handler("IE-094")
def boxers(e: Ev) -> None:
    where = e.see(lambda v: [s for s in ("shandong", "shanghai", "guangzhou") if marker_here(v, s)
                             and v.ctl.owner(s) in PLAYERS])
    held = e.see(lambda v: SEQ.order_of({v.ctl.owner(s) for s in v.b.spaces if qing_space(v, s)} & set(PLAYERS)))
    for k, s in enumerate(where):
        e.rebels(s, army=f"m_boxer_army_{k + 1}", face=1, woi=False)
    for p in held:
        e.card_marker(p)
    if not where:
        return e.say("No player has a control marker in Shandong, Shanghai or Guangzhou: no Boxers")

    def keep():
        set_lasting(e.db, e.game, "boxers", held)
        set_lasting(e.db, e.game, "boxers_in", where)
        return True
    e.rec("lasting", keep)


@handler("boxers_eliminated")
def boxers_eliminated(e: Ev) -> None:
    for s in e.ev.get("spaces") or []:
        own = e.see(lambda v: v.ctl.owner(s))
        e.displace(s, [own] if own else [])
    if e.ev.get("last"):
        ps = e.rec("held", lambda: lasting(e.game).get("boxers") or [])
        e.rec("lasting", lambda: set_lasting(e.db, e.game, "boxers", None) or True)

        def f(v):
            out = []
            for p in ps:
                m = next((m for m in v.ms if m.get("type") == "card_minus1" and str(m.get("space")).startswith(f"pd.{p}.")), None)
                if m is not None:
                    v.drop(lambda x: x is m)
                    out.append(f"The Boxers are gone: {pname(p)} gives its -1 card marker back")
            return out
        e.do("markers", f, loc=False)


def au_nationalities(v: View) -> Dict[str, List[str]]:
    have = INF.citizenship(v.ms)
    full = [n for n in INF.NATIONALITIES if have.get(n) == 1]
    return {"rights": [n for n in INF.NATIONALITIES if n not in have],
            "citizen": [n for n in INF.NATIONALITIES if have.get(n) == 0], "full": full,
            "barred": EFF.active(v.gv, "hungarian_obstinacy", v.turn)}


def grant(e: Ev, nat: str, full: bool = False) -> None:
    def f(v):
        s = f"pd.austria.citizenship.{nat}"
        m = next((m for m in v.ms if m.get("type") == "austria_citizenship" and m.get("space") == s), None)
        if m is None:
            m = v.put("austria_citizenship", s)
        if full:
            m["face"] = 1
        return f"Austria-Hungary grants the {INF.people(nat)} {'full citizenship' if full else 'rights'}"
    e.do("grant", f, loc=False)


def pick_nat(e: Ev, msg: str, nats: List[str]) -> Optional[str]:
    return e.ask("austria", msg, [(n, cap(INF.people(n))) for n in nats], rule="33.4")


@handler("IE-095", "IE-112")
def franz(e: Ev) -> None:
    r = e.see(au_nationalities)
    if r["barred"]:
        return no_effect(e, "Austria-Hungary grants nothing this turn (Hungarian Obstinacy)")
    a = e.ask(e.who, "what Austria-Hungary grants",
              ([("full", "Full citizenship to a nationality that has rights")] if r["citizen"] else [])
              + ([("rights", "Rights to a nationality")] if r["rights"] else []))
    if a is None:
        return no_effect(e, "every nationality has full citizenship")
    n = pick_nat(e, "the nationality", r["citizen"] if a == "full" else r["rights"])
    if n:
        grant(e, n, a == "full")


@handler("IE-100")
def balkan_wars(e: Ev) -> None:
    e.tension(1)

    def look(v):
        return {"ot": v.spaces(lambda s: balkan(v, s) and s != "istanbul" and v.ctl.controller(s) == "ottoman"),
                "ind": [m for m in ("greece", "bulgaria", "serbia") if v.independent(m) and v.ctl.owner("macedonia") != m]
                + (["ottoman"] if "ottoman" in v.players() and v.ctl.owner("macedonia") != "ottoman" else [])}
    r = e.see(look)
    a = e.ask(e.who, "which Balkan war",
              ([("league", "The Balkan peoples against the Ottoman Empire")] if r["ot"] else [])
              + ([("macedonia", "Macedonia changes hands")] if r["ind"] else []))
    if a is None:
        return no_effect(e, "the Ottomans hold no other Balkan space, and nobody may take Macedonia")
    if a == "macedonia":
        to = e.ask(e.who, "who takes Macedonia", [(x, cap(pname(x))) for x in r["ind"]])
        return e.control("macedonia", to)

    def f(v):
        gone = v.drop(lambda m: m.get("type") == "ottoman_dipl" and m.get("face") and balkan(v, m.get("space")))
        return [f"The Ottoman alliance with {pname(v.ctl.owner(m['space']))} ends" for m in gone]
    e.do("allies", f, loc=False)

    def armies(v):
        non = [m for s in v.b.spaces if balkan(v, s) for m in v.at(s, "army") if v.power(m) not in PLAYERS]
        ot = [m for s in v.b.spaces if balkan(v, s) for m in v.at(s, "army") if v.power(m) == "ottoman"]
        return [len(non), len(ot)]
    n, o = e.see(armies)
    d = e.die("the Balkan peoples")
    total = d + n - o
    e.say(f"Die {d} +{n} (non-player armies) -{o} (Ottoman armies) = {total}: "
          + ("two Ottoman spaces gain independence" if total >= 5 else "the Ottomans hold"))
    if total >= 5:
        left = list(r["ot"])
        for k in range(min(2, len(left))):
            s = e.space(e.who, f"Ottoman space {k + 1} of 2 that gains independence", left)
            left.remove(s)
            e.independence(s)
        return

    def g(v):
        out = []
        for s in v.b.spaces:
            if balkan(v, s):
                for m in list(v.at(s, "army")):
                    if v.power(m) not in PLAYERS and (v.ctl.in_rebellion(s) or v.independent(v.power(m) or "")):
                        out.append(lose_step(v, m))
        return out + woi_without_rebels(v)
    e.do("losses", g)


def woi_without_rebels(v: View) -> List[str]:
    """21.1: the rebels eliminated, their War of Independence marker goes."""
    out = []
    v.fresh()
    for m in v.drop(lambda m: m.get("type") == "woi" and not any(
            v.power(x) not in PLAYERS for x in v.at(m.get("space"), "army"))):
        out.append(f"No rebels left in {sname(m['space'])}: its War of Independence marker goes (21.1)")
    v.fresh()
    return out


@handler("IE-101")
def black_hand(e: Ev) -> None:
    e.tension(1)


@handler("IE-105")
def impulsive_ruler(e: Ev) -> None:
    e.tension(1, group="impulsive_ruler")


@handler("IE-106")
def young_turks(e: Ev) -> None:
    ss = e.see(lambda v: v.spaces(lambda s: any(v.power(m) == "ottoman" for m in v.at(s, "army")))
               if any(v.left(t) > 0 for t in ("ottoman_ec", "ottoman_ec_yt")) else [])
    s = e.space("ottoman", "the army the Elite Corps joins", ss)
    if s:
        e.do("ec", lambda v: (v.put(next(t for t in ("ottoman_ec", "ottoman_ec_yt") if v.left(t) > 0), s),
                              f"An Ottoman Elite Corps in {sname(s)}")[1], loc=False)
    else:
        e.say("No Ottoman army on the map, or no Elite Corps left: none is placed")


# ── events ───────────────────────────────────────────────────────────────────

@handler("IE-018")
def socialist_musings(e: Ev) -> None:
    p = e.player(e.who, "the player that decreases its stability or discards a card", e.players())
    if p:
        e.stability_or_card(p)
    d = e.die("a 1 and it reaches you too")
    e.say(f"Die {d}: " + ("the same befalls you" if d == 1 else "it stays abroad"))
    if d == 1:
        e.stability_or_card(e.who)


@handler("IE-019")
def skilled_diplomats(e: Ev) -> None:
    e.give_cp(4, only=["mpit"], note=" on the Major Power Influence Track")


@handler("IE-020")
def diplomatic_incident(e: Ev) -> None:
    ops = e.see(lambda v: [[f"{m['type']}@{m['space']}", f"{cap(pname(v.power(m)))} in {pname(v.ctl.owner(m['space']))}"]
                           for m in v.ms if v.group(m) == "diplomacy" and m.get("face") and v.ctl.owner(m.get("space")) != "csa"])
    a = e.ask(e.who, "the alliance that ends", [tuple(o) for o in ops])
    if a is None:
        return no_effect(e, "no minor power has an ally")
    t, _, s = a.partition("@")

    def f(v):
        v.drop(lambda m: m.get("type") == t and m.get("space") == s)
        return f"{cap(pname(t.split('_')[0]))}'s ally marker leaves {pname(v.ctl.owner(s))}"
    e.do("ally_off", f)


@handler("IE-022")
def new_administration(e: Ev) -> None:
    from .events import _seat
    e.hold("ng", lambda: not (getattr(_seat(e.game, e.who), "extra_state", None) or {}).get("pending_new_admin"))


def place_ef(e: Ev, p: str, sid: str, may: Optional[str] = None, move: bool = True) -> Optional[str]:
    """An EF of p to the space: a new one, or (move) one already on the map. may: the label of declining."""
    def ops(v):
        t = f"{p}_ef"
        out = [["new", "A new Expeditionary Force"]] if t in v.b.pieces and v.left(t) > 0 else []
        if move or not out:
            for s in sorted({m["space"] for m in v.ms if v.group(m) == "ef" and v.power(m) == p and m.get("space") in v.b.spaces
                             and m.get("space") != sid}, key=sname):
                out.append([s, f"The EF in {sname(s)}"])
        return out
    o = [tuple(x) for x in e.see(ops)]
    if not o:
        e.say(f"{cap(pname(p))} has no Expeditionary Force to send")
        return None
    a = e.ask(p, f"the Expeditionary Force that goes to {sname(sid)}", o + ([("no", may)] if may else []),
              rule="12.10", auto=not may)
    if a in (None, "no"):
        return None

    def f(v):
        from .move import pacification_marks
        frm = None
        if a == "new":
            v.put(f"{p}_ef", sid)
        else:
            frm = a
            m = next(m for m in v.at(a, "ef") if v.power(m) == p)
            m["space"] = sid
        return [f"{cap(pname(p))}'s Expeditionary Force in {sname(sid)}" + (f", from {sname(frm)}" if frm else "")] \
            + [str(x) for x in pacification_marks(v.ms, frm, sid) or []]
    e.do("ef", f)
    return a


@handler("IE-025")
def divide_and_conquer(e: Ev) -> None:
    def look(v):
        pac = v.spaces(lambda s: has_pac(v, s))
        reb = v.spaces(lambda s: v.ctl.in_rebellion(s) and (v.ctl.owner(s) == e.who or v.ctl.influence(s) == e.who)
                       and any(v.power(m) not in PLAYERS for m in v.at(s, "army")))
        egypt = v.independent("egypt") and any(m.get("type") == "m_egypt_army" for m in v.ms) and \
            (v.dipl.get("egypt") == e.who or v.allies.get("egypt") == e.who)
        return {"pac": pac, "reb": reb, "egypt": bool(egypt)}
    r = e.see(look)
    a = e.ask(e.who, "divide, or conquer",
              ([("pac", "Add 2 to a space's pacification value and roll to pacify it")] if r["pac"] else [])
              + ([("rebels", "Eliminate a rebel army where you have control or influence")] if r["reb"] else [])
              + ([("egypt", "Eliminate the army of independent Egypt: it reverts to the Ottomans")] if r["egypt"] else []))
    if a is None:
        return no_effect(e, "no pacification marker, nor rebels where you have control or influence")
    if a == "pac":
        s = e.space(e.who, "the space to pacify", r["pac"])

        def f(v):
            from .move import PAC_TOP
            m = next(m for m in v.at(s) if v.group(m) == "pacification")
            return f"The pacification marker of {sname(s)} goes to {add_face(m, 2, PAC_TOP)}"
        e.do("pac", f, loc=False)
        e.pacify(e.who, s)
        return
    if a == "egypt":
        def f(v):
            v.drop(lambda m: m.get("type") == "m_egypt_army")
            for s in v.b.spaces:
                if v.b.spaces[s].get("egyptian") and v.ctl.owner(s) == "egypt":
                    v.drop(lambda m, s=s: m.get("space") == s and v.group(m) in ("imp", "minor_control", "diplomacy"))
            return "The Egyptian army is eliminated: every Egyptian space reverts to the Ottoman Empire"
        e.do("egypt", f)
        for s in e.see(lambda v: v.spaces(lambda s: bool(v.b.spaces[s].get("egyptian")))):
            e.displace(s, ["ottoman"])
        return
    s = e.space(e.who, "the rebels' space", r["reb"])
    ops = e.see(lambda v: [[m["type"], v.b.pieces[m["type"]].get("name") + (" (reduced)" if m.get("face") else "")]
                           for m in v.at(s, "army") if v.power(m) not in PLAYERS])
    t = e.ask(e.who, "the rebel army", [tuple(o) for o in ops])

    def f(v):
        v.drop(lambda m: m.get("type") == t and m.get("space") == s)
        return [f"The rebel army in {sname(s)} is eliminated"] + woi_without_rebels(v)
    e.do("army_off", f)
    place_ef(e, e.who, s, may="Send no Expeditionary Force")
    can = e.see(lambda v: not v.ctl.in_rebellion(s) and (has_pac(v, s) or v.ctl.owner(s) is None)
                and any(v.power(m) == e.who and v.group(m) in ("army", "ef") for m in v.at(s)))
    if can and e.yes(e.who, f"a pacification attempt in {sname(s)}", "Roll", "Not now", default="yes"):
        e.pacify(e.who, s)


@handler("IE-026")
def chinese_intervention(e: Ev) -> None:
    ss = e.see(lambda v: v.spaces(lambda s: qing_space(v, s) and v.ctl.controller(s) in PLAYERS + ("japan",)))
    s = e.space(e.who, "where the Qing army appears", ss)
    if not s:
        return no_effect(e, "no player nor Japan controls a space in Qing China")

    def f(v):
        t = "m_china_army" if v.left("m_china_army") > 0 else \
            next((t for t in (f"m_generic_army_{k}" for k in range(1, 5)) if v.left(t) > 0), None)
        if t is None:
            return {"t": None}
        v.put(t, s, 1, rebel=1, **({"minor": "qing"} if t != "m_china_army" else {}))
        return {"t": t}
    t = e.do("qing", f)["t"]
    if t is None:
        return no_effect(e, "no army counter left (4.2)")
    e.say(f"A reduced Qing army in {sname(s)}: still there at the end of the turn, {pname(e.see(lambda v: v.ctl.owner(s)))} loses it")
    e.rec("lasting", lambda: set_lasting(e.db, e.game, "qing", (lasting(e.game).get("qing") or []) + [[s, t]]) or True)


@handler("qing_army_ends")
def qing_army_ends(e: Ev) -> None:
    left = e.rec("held", lambda: lasting(e.game).get("qing") or [])
    e.rec("lasting", lambda: set_lasting(e.db, e.game, "qing", None) or True)
    for s, t in left:
        r = e.see(lambda v: {"there": any(m.get("type") == t and m.get("rebel") for m in v.at(s)), "own": v.ctl.owner(s)})
        if not r["there"]:
            continue
        own = r["own"]

        def f(v):
            from .events import set_control
            v.drop(lambda m: m.get("type") == t and m.get("space") == s)
            set_control(v, s, None)
            return f"The Qing army was not driven out of {sname(s)}: it takes the space back, and {pname(own)}'s control marker goes"
        e.do("back", f)
        e.displace(s, ["qing"])
        if own in PLAYERS:
            if e.ask(own, f"{sname(s)} is lost", [("stability", "Decrease stability by 1"), ("card", "Take a -1 card marker")]) == "card":
                e.card_marker(own)
            else:
                e.stability(own, -1)


@handler("IE-027")
def foreign_investment(e: Ev) -> None:
    from .events import _seat
    from . import sequence_db as DB
    done = e.rec("see", lambda: dict((DB.get(e.game) or {}).get("industrialized") or {}))
    p = e.player(e.who, "whose industry the card builds", [p for p in ("ottoman", "russia") if p in e.players() and not done.get(p)])
    if not p:
        return no_effect(e, "the Ottoman Empire and Russia have their Industrialization card already")

    def f():
        import copy
        pl = _seat(e.game, p)
        pl.extra_state = dict(pl.extra_state or {}, industrialization_card="IE-027")
        st = copy.deepcopy(DB.get(e.game))
        st.setdefault("industrialized", {})[p] = "IE-027"
        DB.save(e.db, e.game, st)
        return True
    e.rec("industrialization", f)
    e.say(f"{cap(pname(p))}'s Industrialization card: its industry rises by itself in the End Phase")


@handler("IE-029")
def economic_boom(e: Ev) -> None:
    e.stability(e.who, 1)


@handler("IE-031")
def graveyard(e: Ev) -> None:
    p = e.see(lambda v: marker_here(v, "afghanistan"))
    if not p:
        return no_effect(e, "no player has an influence or control marker in Afghanistan")
    efs = e.see(lambda v: sorted({m["type"] for m in v.at("afghanistan", "ef")}))
    t = e.ask(e.who, "the Expeditionary Force eliminated in Afghanistan", [(t, cap(pname(t.split("_")[0]))) for t in efs])

    def f(v):
        from .move import pacification_marks
        out = []
        if t:
            m = next(m for m in v.at("afghanistan", "ef") if m["type"] == t)
            v.drop(lambda x: x is m)
            out.append(f"{cap(pname(t.split('_')[0]))}'s Expeditionary Force in Afghanistan is eliminated")
        if not any(m.get("type") == "boers" for m in v.at("afghanistan")):
            v.put("boers", "afghanistan", 1)
        v.drop(lambda m: m.get("space") == "afghanistan" and m.get("type") == f"{p}_infl")
        if any(v.group(m) in ("army", "ef") for m in v.at("afghanistan")):
            pacification_marks(v.ms, None, "afghanistan")
        return out + [f"The Graveyard of Empires in Afghanistan: 12 or more to pacify it; {pname(p)}'s marker goes"]
    e.do("goe", f)
    e.card_marker(p)


def china_free(v: View) -> List[str]:
    return v.spaces(lambda s: qing_space(v, s) and v.ctl.owner(s) == "qing")


@handler("IE-034")
def decline_of_the_qing(e: Ev) -> None:
    ss = e.see(china_free) or e.see(lambda v: v.spaces(lambda s: qing_space(v, s) and v.ctl.owner(s) in PLAYERS
                                                       and v.ctl.owner(s) != e.who))
    s = e.space(e.who, "your control marker in China", ss)
    if s:
        e.control(s, e.who)
    else:
        no_effect(e, "no space in China to take")


@handler("IE-036")
def rebellions_in_china(e: Ev) -> None:
    s = e.space(e.who, "your control marker in China", e.see(china_free))
    if not s:
        return no_effect(e, "the Qing control no space in China")
    e.control(s, e.who)
    p = e.player(e.who, "the other player that takes a space in China", [p for p in e.players() if p != e.who])
    s = e.space(p, "your control marker in China", e.see(china_free)) if p else None
    if s:
        e.control(s, p)


@handler("IE-038")
def second_opium_war(e: Ev) -> None:
    for p in ("uk", "france"):
        if p in e.players():
            s = e.space(p, "your control marker in China", e.see(china_free))
            if s:
                e.control(s, p)
            else:
                e.say(f"The Qing control no space in China: nothing for {pname(p)}")


@handler("IE-035")
def sick_man(e: Ev) -> None:
    r = e.see(lambda v: {"au": len(au_nationalities(v)["full"]), "ot": v.track("ottoman_industry") or 0, "ps": v.players()})
    if "austria" in r["ps"]:
        if r["au"] >= 4:
            e.say(f"Austria-Hungary ignores it: {r['au']} nationalities have citizenship")
        else:
            e.stability("austria", -1)
    if "ottoman" in r["ps"]:
        if r["ot"] >= 4:
            e.say(f"The Ottoman Empire ignores it: industry {r['ot']}")
        else:
            e.stability("ottoman", -1)


def influence_open(v: View, p: str, sid: str, special=()) -> bool:
    """p may place influence there (12.5), or has it already."""
    from . import loc as LOC
    if v.ctl.influence(sid) == p and v.ctl.owner(sid) is None:
        return True
    if any(v.group(m) == "influence" for m in v.at(sid)) or (v.b.spaces[sid].get("outOfPlay")):
        return False
    own = v.ctl.owner(sid)
    if own is not None and not (sid in special and own not in PLAYERS and own != "usa"):
        return False
    if v.b.spaces[sid].get("map") == "africa" and not EFF.active(v.gv, "berlin_conference") and any(
            m.get("type") == f"{p}_infl" and not m.get("face") and (v.b.spaces.get(m.get("space")) or {}).get("map") == "africa"
            for m in v.ms):
        return False
    return LOC.influence_ok(dict(v.gv, ie_markers=v.ms), p, sid, markers=v.ms, board=v.b)[0]


def intervene(e: Ev, p: str, ss: List[str], msg: str, move: bool) -> None:
    """IE-037, IE-046: influence and an EF in a space, and a pacification roll there."""
    s = e.space(p, msg, ss, rule="12.5")
    if not s:
        return no_effect(e, "no space open to it")

    def f(v):
        if v.ctl.influence(s) == p:
            return None
        v.put(f"{p}_infl", s)
        return f"{cap(pname(p))} has influence in {sname(s)}"
    e.do("influence", f, loc=False)
    place_ef(e, p, s, move=move)
    e.pacify(p, s)


@handler("IE-037")
def great_game(e: Ev) -> None:
    ss = e.see(lambda v: [s for s in ("kuwait", "balochistan", "central_asia", "afghanistan") if influence_open(v, e.who, s)])
    intervene(e, e.who, ss, "where you play the Great Game", False)


@handler("IE-046")
def french_intervention(e: Ev) -> None:
    ss = e.see(lambda v: v.spaces(lambda s: influence_open(v, "france", s, ("indochina", "mexico"))))
    intervene(e, "france", ss, "where France intervenes", True)


@handler("IE-039")
def uprising_in_ireland(e: Ev) -> None:
    if "uk" in e.players():
        iid = e.ask_card("uk", "you may discard a 3 or 4 CP card to ignore the uprising", "3or4", "Discard a 3 or 4 CP card",
                         "Do not discard")
        if iid:
            c = e.discard("uk", iid, "Uprising in Ireland")
            if c:
                return e.say(f"The UK discards {c['name']}: the event is ignored")
    own = e.see(lambda v: v.ctl.owner("ireland"))
    if own not in PLAYERS:
        return no_effect(e, "no player controls Ireland")
    e.rebels("ireland", army=e.see(lambda v: "m_irish_army" if v.left("m_irish_army") > 0 else None))
    e.stability(own, -1)
    e.card_marker(own)


@handler("IE-040")
def british_trade(e: Ev) -> None:
    from ... import models as cm
    from .events import _de, _seat

    def f():
        pl = _seat(e.game, "uk")
        if pl is None:
            return None
        n = e.db.query(cm.CastleActionLog.card_instance_id).filter(
            cm.CastleActionLog.game_id == e.game.id, cm.CastleActionLog.action_type == "secret_discard_hc",
            cm.CastleActionLog.turn_number == e.turn).order_by(cm.CastleActionLog.sequence_number.desc()).all()
        for (iid,) in n:
            i = e.db.get(cm.CastleGameCardInstance, iid) if iid else None
            if i is not None and i.held_by_player_id == pl.id and i.state == "hc_discarded" and _de()._is_home(i.card):
                i.state = "in_hand"
                i.turn_entered = e.turn
                e.db.flush()
                return True
        return None
    e.say("The UK takes back the Home Card it did not choose this turn" if e.rec("home", f)
          else "The UK has no Home Card set aside this turn")


@handler("IE-042")
def the_ruhr(e: Ev) -> None:
    e.industry("germany", 1)


@handler("IE-045")
def folie_de_grandeur(e: Ev) -> None:
    ss = e.see(lambda v: v.spaces(lambda s: territories(v, s) and controlled(v, s) == "france" and not has_pac(v, s)))
    s = e.space(e.who, "the French space that needs pacifying", ss)
    if s:
        e.pacification(s, 2 if e.see(lambda v: v.b.spaces[s].get("type") == "navalbase") else 0)
    e.stability("france", -1)
    e.card_marker("france")


@handler("IE-047")
def dual_monarchy(e: Ev) -> None:
    e.stability("austria", 1)
    grant(e, "hungarian", True)


@handler("IE-048")
def multicultural(e: Ev) -> None:
    r = e.see(au_nationalities)
    dual = e.see(lambda v: bool(v.gv.get("dual_monarchy_played"))) and not r["barred"]
    a = e.ask(e.who, "one of these",
              ([("rights", "Austria grants rights to a nationality")] if dual and r["rights"] else [])
              + ([("citizen", "Austria attempts to grant citizenship (4 or more)")] if dual and r["citizen"] else [])
              + [("stability", "Decrease Austrian stability by 1")])
    if a == "stability":
        return e.stability("austria", -1) and None
    n = pick_nat(e, "the nationality", r["rights"] if a == "rights" else r["citizen"])
    if a == "rights":
        return grant(e, n)
    d = e.die(f"citizenship for the {INF.people(n)}")
    e.say(f"Die {d}: " + ("granted" if d >= 4 else "refused"))
    if d >= 4:
        grant(e, n, True)


@handler("IE-049")
def south_german_confederation(e: Ev) -> None:
    if not e.see(lambda v: v.independent("bavaria") and v.allies.get("bavaria") == "austria"):
        return no_effect(e, "Bavaria is not independent and Austria's ally")
    e.do("army", lambda v: (v.drop(lambda m: m.get("type") == "m_bavaria_army"), None)[1], loc=False)
    e.control("bavaria", "austria", home=True, why="an Austrian home space from now on")


@handler("IE-050")
def reforms_1860s(e: Ev) -> None:
    d = e.die("the reforms")
    e.say(f"Die {d}")
    if d <= 2:
        e.stability("russia", -1)
    else:
        e.stability("russia", 1)
        if d >= 5:
            e.card_marker("russia", "card_plus1")


@handler("IE-051")
def polish_revolt(e: Ev) -> None:
    r = e.see(lambda v: {p: v.spaces(lambda s: "polish" in (v.b.spaces[s].get("nat") or ()) and controlled(v, s) == p)
                         for p in v.players()})
    p = e.player(e.who, "the power whose Poles revolt", [p for p in r if r[p]])
    if not p:
        return no_effect(e, "no player controls a Polish space")
    left = list(r[p])
    for k in range(min(2, len(left))):
        s = e.space(e.who, f"where Polish army {k + 1} rises", left)
        left.remove(s)
        e.rebels(s)
    e.stability_or_card(p)


@handler("IE-052")
def eastern_orthodoxy(e: Ev) -> None:
    ms = e.see(lambda v: [m for m in BALKAN_MINORS if v.independent(m) and v.allies.get(m) != "russia"])
    m = e.ask("russia", "the Balkan power that turns to Russia", [(x, cap(pname(x))) for x in ms])
    if not m:
        return no_effect(e, "no independent Balkan power to win over")
    e.ally("russia", m)


@handler("IE-056")
def nationalism(e: Ev) -> None:
    ps = e.see(lambda v: SEQ.order_of({controlled(v, s) for s in v.b.spaces if minority(v, s)} - {None}))
    a = e.ask(e.who, "nationalism abroad, or at home",
              ([("other", "A player with a minority decreases its stability or discards a card")] if ps else [])
              + [("mine", "Gain 1 stability")])
    if a == "mine":
        e.stability(e.who, 1)
        return
    e.stability_or_card(e.player(e.who, "the player", ps))


@handler("IE-057")
def impregnable(e: Ev) -> None:
    ss = e.see(lambda v: [s for s in v.spaces(lambda s: v.b.spaces[s].get("map") == "main" and v.bd(e.who).friendly(s))
                          if not any(m.get("type") == "fort" and int(m.get("face") or 0) == 2 for m in v.at(s))])
    s = e.space(e.who, "the level 3 fort", ss, rule="12.9")

    def f(v):
        v.drop(lambda m: m.get("space") == s and m.get("type") == "fort")
        v.put("fort", s, 2)
        return f"A level 3 fort in {sname(s)}"
    if s:
        e.do("fort", f, loc=False)


@handler("IE-065")
def indian_ocean_arms(e: Ev) -> None:
    """Played as a normal event: a reduced rebel army back to full strength."""
    ops = e.see(lambda v: [[f"{m['type']}@{s}", f"{v.b.pieces[m['type']].get('name')} in {sname(s)}"]
                           for s in v.spaces(v.ctl.in_rebellion) for m in v.at(s, "army")
                           if v.power(m) not in PLAYERS and int(m.get("face") or 0) == 1])
    a = e.ask(e.who, "the rebel army that is armed", [tuple(o) for o in ops])
    if a:
        t, _, s = a.partition("@")

        def f(v):
            next(m for m in v.at(s) if m["type"] == t).pop("face", None)
            return f"The rebel army in {sname(s)} is at full strength"
        e.do("rebels_full", f, loc=False)
    else:
        e.say("No reduced rebel army on the map")
    e.draw(e.who)


@handler("IE-067")
def international_conference(e: Ev) -> None:
    e.tension(-1)


@handler("IE-068")
def the_united_states(e: Ev) -> None:
    if e.see(lambda v: INF.civil_war(v.ms)):
        return no_effect(e, "the American Civil War is in effect, or the CSA is independent")
    ss = e.see(lambda v: [s for s in ("mexico", "japan") if v.ctl.owner(s) != "usa"])
    a = e.ask(e.who, "one of these", [("trade", "American Trade: draw a card and take a +1 card marker")]
              + ([("stick", "Carry a Big Stick: American control of Mexico or Japan, then 3 CP")] if ss else []))
    if a == "trade":
        e.draw(e.who)
        e.card_marker(e.who, "card_plus1")
        return
    s = e.space(e.who, "the American control marker", ss)
    e.do("dipl", lambda v: (v.drop(lambda m: m.get("space") == s and v.group(m) == "diplomacy"), None)[1], loc=False)
    e.control(s, "usa")
    e.give_cp(3)


@handler("IE-070")
def papal_influence(e: Ev) -> None:
    it = ("papal_states", "sardinia", "tuscany", "two_sicilies")
    r = e.see(lambda v: {"unified": v.ctl.italy_unified, "mine": v.allies.get("papal_states") == e.who,
                         "ind": [m for m in it if v.independent(m) and v.allies.get(m) != e.who]})
    if r["unified"]:
        return no_effect(e, "Italy is unified")
    if r["mine"]:
        m = e.ask(e.who, "the Italian power that becomes your ally", [(x, cap(pname(x))) for x in r["ind"] if x != "papal_states"])
    else:
        m = "papal_states" if "papal_states" in r["ind"] else None
    if m:
        e.ally(e.who, m)
    else:
        e.say("No Italian power to win over")

    def both(v):
        mine = {x for x, p in v.allies.items() if p == e.who and x in it}
        return "papal_states" in mine and len(mine) >= 2 and (C.flashpoints(v.ms).get("italy") or {}).get("dominator") != e.who
    if e.see(both):
        e.card_marker(e.who, "card_plus1")


def contest(e: Ev, who: List[str], total: Dict[str, int], what: str) -> str:
    """Each rolls a die adding its total; ties are rolled again. The winner."""
    while True:
        d = {p: e.die(f"{pname(p)}, {what}") for p in who}
        t = {p: d[p] + total.get(p, 0) for p in who}
        top = [p for p in who if t[p] == max(t.values())]
        e.say(", ".join(f"{pname(p)} {d[p]}+{total.get(p, 0)} = {t[p]}" for p in who)
              + (f": {pname(top[0])} wins" if len(top) == 1 else ": a tie, rolled again"))
        if len(top) == 1:
            return top[0]


def reveal(e: Ev, played: Dict[str, Optional[int]]) -> Dict[str, int]:
    """The cards played face down: discarded, their CP."""
    cp = {}
    for p in SEQ.order_of(played):
        if played[p]:
            c = e.discard(p, played[p], e.name)
            if c:
                cp[p] = c["cp"]
                e.say(f"{cap(pname(p))} played {c['name']} ({c['cp']} CP)")
    return cp


@handler("IE-071")
def urabi_revolt(e: Ev) -> None:
    if not e.see(lambda v: v.ctl.owner("egypt") not in PLAYERS):
        return no_effect(e, "a player controls Egypt")
    e.do("army", lambda v: ["The army in Egypt is eliminated" for _m in v.drop(
        lambda m: m.get("space") == "egypt" and v.group(m) == "army" and v.power(m) not in PLAYERS)], loc=False)
    ps = [p for p in PLAYERS if p in ("uk", "france", "ottoman") and p in e.players()]
    if not ps:
        return no_effect(e, "neither the UK, France nor the Ottoman Empire is played")
    drm = e.see(lambda v: {p: 2 for p in ps if any(v.group(m) == "diplomacy" and v.power(m) == p and v.b.spaces[m["space"]].get("egyptian")
                                                   for m in v.ms if m.get("space") in v.b.spaces)})
    played = {p: e.ask_card(p, "a card face down for Egypt (not a mandatory event)", "any", "Play a card face down",
                            "Play none") for p in ps}
    cp = reveal(e, played)
    if drm:
        e.say("+2 for a diplomacy or ally marker in Egypt: " + ", ".join(pname(p) for p in drm))
    w = contest(e, ps, {p: cp.get(p, 0) + drm.get(p, 0) for p in ps}, "Egypt")
    for s in e.see(lambda v: v.spaces(lambda s: bool(v.b.spaces[s].get("egyptian")))):
        e.control(s, w, home=w != "ottoman")
    e.involved = list(cp)                       # 23.5: those that took part, should the crisis break out
    if len(cp) >= 2:
        e.tension(1)


@handler("IE-102")
def moroccan_crisis(e: Ev) -> None:
    own = e.see(lambda v: v.ctl.owner("morocco"))
    if own not in PLAYERS or own == e.who:
        return no_effect(e, "no other player controls Morocco")
    q = dict(msg="a card face down for Morocco (not a mandatory event)", card="any", auto=False, default="no",
             options=[("card", "Play a card face down"), ("no", "Play none")])
    a, b = e.ask_all([dict(q, who=e.who), dict(q, who=own)])
    played = {e.who: a.get("card") if a["pick"] == "card" else None, own: b.get("card") if b["pick"] == "card" else None}
    helped = None
    if "uk" not in (e.who, own) and "uk" in e.players():
        helped = e.ask("uk", "you may play a card to help either side in Morocco",
                       [(e.who, f"Help {pname(e.who)}"), (own, f"Help {pname(own)}"), ("no", "Stay out")], default="no")
        if helped == "no":
            helped = None
        if helped:
            played["uk"] = e.ask_card("uk", f"the card that helps {pname(helped)}", "any", "Play a card face down", "Play none")
    cp = reveal(e, played)
    tot = {e.who: cp.get(e.who, 0), own: cp.get(own, 0)}
    if helped and cp.get("uk"):
        tot[helped] += cp["uk"]
    w = contest(e, [e.who, own], tot, "Morocco")
    if w != own:
        e.control("morocco", w)
    e.involved = [e.who, own] + (["uk"] if helped else [])       # 23.5
    if len(cp) >= 2:
        e.tension(1)


@handler("IE-075")
def second_industrial_revolution(e: Ev) -> None:
    e.industry(e.who, 1)
    e.say("Every other player has +2 to its Industrialization roll this turn")


@handler("IE-076")
def zulus(e: Ev) -> None:
    own = e.see(lambda v: v.ctl.owner("south_africa"))
    e.rebels("south_africa", army="m_zulu_army", face=1, woi=False)
    if own in PLAYERS:
        e.card_marker(own)


@handler("IE-077")
def indian_nationalism(e: Ev) -> None:
    if india_gone(e):
        return no_effect(e, "India is independent")
    if not india(e, 1):
        e.independence("india")


@handler("IE-078")
def crack_troops(e: Ev) -> None:
    t = f"{e.who}_colef"
    ss = e.see(lambda v: [] if t not in v.b.pieces or v.left(t) <= 0 else v.spaces(
        lambda s: controlled(v, s) == e.who and (v.b.spaces[s].get("map") == "asia" if e.who == "russia"
                                                 else v.bd(e.who).key_class(s) == "colonial")))
    s = e.space(e.who, "the elite colonial Expeditionary Force", ss)
    if not s:
        return no_effect(e, "no elite colonial EF left, or no colonial key for it")
    e.do("colef", lambda v: (v.put(t, s), f"An elite colonial Expeditionary Force in {sname(s)}")[1], loc=False)


@handler("IE-079")
def loose_grip(e: Ev) -> None:
    r = e.see(lambda v: {s: v.ctl.owner(s) == "ottoman" for s in ("tripoli", "benghazi", "tunisia")})
    a = e.ask(e.who, "what the Ottomans lose",
              ([("libya", "Libya: Tripoli and Benghazi")] if r["tripoli"] and r["benghazi"] else [])
              + ([("tunisia", "Tunisia")] if r["tunisia"] else []))
    if a is None:
        return no_effect(e, "the Ottoman Empire controls neither Libya nor Tunisia")
    for s in (("tripoli", "benghazi") if a == "libya" else ("tunisia",)):
        e.control(s, e.who)


@handler("IE-081")
def conquest_central_asia(e: Ev) -> None:
    def f(v):
        from .events import set_control
        from . import build as B
        set_control(v, "central_asia", "russia", True)
        m = next((m for m in v.ms if m.get("space") == "pd.russia.reserve" and v.group(m) == "army"
                  and not int(m.get("face") or 0)), None)
        t = B.pick_army(v.bd("russia"), None, reserve=True)
        if t and v.left(t) > 0:
            v.put(t, "central_asia")
        elif m is not None:
            m["space"] = "central_asia"
        else:
            return "Central Asia is a Russian home space; no reserve army counter is left (4.2)"
        return "Central Asia is a Russian home space, with a reserve army that does not count for Russia's manpower"
    if not e.see(lambda v: v.ctl.owner("central_asia") == "russia"):
        return no_effect(e, "Russia does not control Central Asia")
    e.do("asia", f)


@handler("asia_army")
def asia_army(e: Ev) -> None:
    """IE-081, the demobilization over: "RU may leave one reserve army on the map" (on the Asia submap: elsewhere it is
    eliminated at once). It has gone back to the reserve box with the others (17.0); this takes it out again."""
    from . import card_rules as CR

    def places(v):
        if any(CR.in_asia(m.get("space")) for m in CR.asia_armies(v.ms)) or not v.at("pd.russia.reserve", "army"):
            return []
        return [s for s in e.ev.get("spaces") or [] if v.ctl.owner(s) == "russia"
                or (v.ctl.owner(s) is None and v.ctl.influence(s) == "russia")]
    s = e.space("russia", "a reserve army left on the Asia submap, outside the manpower", e.see(places),
                none="None: every reserve goes home")
    if s:
        def f(v):
            m = sorted(v.at("pd.russia.reserve", "army"), key=lambda m: int(m.get("face") or 0))[0]
            m["space"] = s
            return f"Russia leaves a reserve army in {sname(s)} (Conquest of Central Asia)"
        e.do("stay", f)


@handler("IE-083")
def quagmire(e: Ev) -> None:
    ops = e.see(lambda v: [[s, p] for s in v.spaces(lambda s: has_pac(v, s))
                           for p in [v.ctl.owner(s) if v.ctl.owner(s) in PLAYERS else v.ctl.influence(s)] if p in PLAYERS])
    s = e.ask(e.who, "the pacification that becomes a quagmire", [(s, f"{cap(pname(p))} in {sname(s)}") for s, p in ops])
    if not s:
        return no_effect(e, "nobody is pacifying a space")

    def f(v):
        m = next(m for m in v.at(s) if v.group(m) == "pacification")
        return f"The pacification marker of {sname(s)} goes to {add_face(m, -2, 6)}"
    e.do("pac", f, loc=False)
    e.card_marker(dict((x, p) for x, p in ops)[s])


@handler("IE-084")
def nationalist_uprising(e: Ev) -> None:
    ops = e.see(lambda v: v.spaces(lambda s: minority(v, s) and controlled(v, s)))
    s = e.space(e.who, "where the minority rises", ops)
    if not s:
        return no_effect(e, "no player controls a space with a minority")
    own = e.see(lambda v: controlled(v, s))
    e.rebels(s)
    e.stability_or_card(own)


@handler("IE-086")
def boer_wars(e: Ev) -> None:
    own = e.see(lambda v: v.ctl.owner("south_africa"))

    def f(v):
        if not any(m.get("type") == "boers" for m in v.at("south_africa")):
            v.put("boers", "south_africa")
        if not has_pac(v, "south_africa"):
            v.put("pacification", "south_africa")
        return "The Boers in South Africa: 11 or more to pacify them"
    e.do("boers", f)
    if own in PLAYERS:
        e.card_marker(own)


@handler("IE-087")
def mahdist_war(e: Ev) -> None:
    s = e.space(e.who, "where the Mahdi rises", e.see(lambda v: v.spaces(lambda s: v.cont(s) == "africa" and marker_here(v, s))))
    if not s:
        return no_effect(e, "no African space has a player's influence or control marker")
    own = e.see(lambda v: marker_here(v, s))

    def f(v):
        m = next((m for m in v.at(s) if v.group(m) == "pacification"), None)
        if m is None:
            v.put("pacification", s)
            return f"A pacification 0 marker in {sname(s)}"
        return f"The pacification marker of {sname(s)} goes to {add_face(m, -1, 6)}"
    e.do("pac", f)
    e.rebels(s, army="m_mahdi_army", face=1, woi=False)
    e.card_marker(own)


@handler("IE-088")
def place_in_the_sun(e: Ev) -> None:
    e.give_cp(5, only=["naval_move", "fleet", "ef", "pacification"],
              note=" on naval moves, fleets, Expeditionary Forces and pacification")


@handler("IE-090")
def eiffel_tower(e: Ev) -> None:
    city_of_light_point(e)


def city_of_light_point(e: Ev) -> None:
    def f(v):
        m = v.need("france_city_of_light")
        was = int(m.get("face") or 0)
        return f"The City of Light {was} → {add_face(m, 1, COL_TOP)}"
    e.do("light", f, loc=False)


@handler("IE-096")
def empire_of_the_sun(e: Ev) -> None:
    r = e.see(lambda v: {"own": v.ctl.owner("japan"), "ally": v.allies.get("japan"), "in": NP.in_game(v.ctl, "japan")})
    if not r["in"] or r["own"] != "japan" or r["ally"] not in (None, e.who):
        return no_effect(e, "it comes after the Meiji Restoration, while no other player controls Japan")

    def gain(v):
        t = next((t for t in ("m_japan_sq", "m_japan_dn") if v.left(t) > 0
                  and (t != "m_japan_dn" or EFF.active(v.gv, "dreadnought"))), None)
        if t is None:
            return "Japan has every naval unit already"
        v.put(t, "japan")
        return f"Japan gains a {'squadron' if t.endswith('sq') else 'dreadnought'}"
    e.do("fleet", gain, loc=False)
    s = e.space(e.who, "what Japan sets out to conquer", e.see(lambda v: [s for s in ("korea", "manchuria") if v.ctl.owner(s) != "japan"]))
    if s:
        p = e.see(lambda v: v.ctl.owner(s))
        if p in PLAYERS:
            def fleet(v):
                near = ["pacific"] + [x for x in v.b.spaces if "pacific" in v.b.ports(x, v.ctl.suez_built)]
                return [m for m in v.ms if v.group(m) == "naval" and v.power(m) == p and m.get("space") in near]
            n = e.see(lambda v: len(fleet(v)))
            card = 0
            if e.cards_to_discard(p) and e.yes(p, f"Japan attacks {sname(s)}: discard a random card for a -1 to its die",
                                               "Discard a random card", "Do not discard"):
                card = 1 if e.discard_random(p) else 0
            d = e.die(f"Japan against {pname(p)}")
            total = d - n - card
            won = total >= 3
            e.say(f"Die {d} -{n} (naval units) -{card} (card) = {total}: Japan {'wins' if won else 'is beaten back'}")
            if won:
                e.control(s, "japan")
                e.stability(p, -1)

                def sink(v):
                    k = fleet(v)
                    v.drop(lambda m: any(m is x for x in k))
                    return f"{cap(pname(p))} loses its {len(k)} naval units in or next to the Pacific" if k else None
                e.do("sunk", sink)
        else:
            e.control(s, "japan")
    if e.see(lambda v: v.allies.get("japan")) != e.who:
        e.ally(e.who, "japan")


@handler("IE-097")
def recognition(e: Ev) -> None:
    ops = e.see(lambda v: [[m["space"], int(m.get("face") or 0)] for m in v.ms if m.get("type") == "woi"])
    s = e.ask(e.who, "the people recognised", [(s, f"{sname(s)}: " + ("independence at once" if f else "its War of Independence marker to +1"))
                                               for s, f in ops], rule="21.0")
    if not s:
        return no_effect(e, "no War of Independence is being fought")
    if dict((x, f) for x, f in ops)[s]:
        return e.independence(s)

    def f(v):
        next(m for m in v.at(s) if m["type"] == "woi")["face"] = 1
        return f"The War of Independence of {sname(s)} is recognised: +1"
    e.do("woi", f, loc=False)


def friendly_ports(v: View, p: str) -> List[str]:
    bd = v.bd(p)
    return v.spaces(lambda s: v.cont(s) == "europe" and v.b.ports(s, v.ctl.suez_built) and bd.friendly(s))


def gain_dreadnought(e: Ev, p: str) -> None:
    def types(v):
        from . import build as B
        return [t for t in B._naval_types(v.bd(p), "dreadnought") if v.left(t) > 0
                and (not t.endswith("_nar") or p in EFF.racing(v.gv))]
    if not e.see(types):
        return e.say(f"{cap(pname(p))} has no dreadnought counter left (4.2)")
    s = e.space(p, "the dreadnought's port in Europe", e.see(lambda v: friendly_ports(v, p)), rule="12.4")
    if s:
        e.do("dreadnought", lambda v: (v.put(types(v)[0], s), f"{cap(pname(p))} gains a dreadnought in {sname(s)}")[1], loc=False)


@handler("IE-099")
def dreadnought(e: Ev) -> None:
    gain_dreadnought(e, e.who)
    if e.rec("see", lambda: after_card_first(e.game, e.who)):
        e.say("The first card of the turn: a second dreadnought")
        gain_dreadnought(e, e.who)


@handler("IE-108")
def high_seas_fleet(e: Ev) -> None:
    if not e.see(lambda v: EFF.active(v.gv, "dreadnought")):
        return no_effect(e, "Dreadnought has not been played")
    p = e.player(e.who, "the power (not the UK) that gains a dreadnought", [p for p in e.players() if p != "uk"])
    if p:
        gain_dreadnought(e, p)


@handler("IE-103")
def bosnian_crisis(e: Ev) -> None:
    if e.see(lambda v: (C.flashpoints(v.ms).get("balkans") or {}).get("dominator") == "ottoman"):
        return no_effect(e, "the Ottoman Empire dominates the Balkans")
    e.control("bosnia", "austria", home=True, why="an Austrian home space from now on")
    r = e.see(au_nationalities)
    if "bosnian" in r["rights"] and not r["barred"]:
        grant(e, "bosnian")
    d = e.die("the powers' reaction (4 or more: World Tension rises)")
    e.say(f"Die {d}")
    if d >= 4:
        e.tension(1)


@handler("IE-107")
def worlds_fair(e: Ev) -> None:
    n = 0
    for p in SEQ.order_of(e.players()):
        iid = e.ask_card(p, "you may discard a card (not a mandatory event)", "any", "Discard a card", "Do not discard")
        if iid and e.discard(p, iid, "World's Fair"):
            n += 1
    e.say(f"{n} players discarded a card" if n != 1 else "1 player discarded a card")
    if n >= 3:
        e.tension(-2 if n >= 5 else -1)


@handler("IE-110")
def extreme_militarism(e: Ev) -> None:
    def f(v):
        from . import build as B
        t = B.pick_army(v.bd(e.who), None, reserve=True)
        if not t or v.left(t) <= 0:
            return f"{cap(pname(e.who))} has no reserve army counter left (4.2)"
        v.put(t, f"pd.{e.who}.reserve")
        return f"{cap(pname(e.who))} gains a reserve army; its reserve box holds one more; -1 VP without a Great War"
    e.do("reserve", f, loc=False)


# ── home cards ───────────────────────────────────────────────────────────────

def then_war(e: Ev) -> None:
    """The rest of the card is a declaration of war: the impulse stays open for it (war.py reads the card)."""
    import copy
    from . import sequence_db as DB

    def f():
        st = copy.deepcopy(DB.get(e.game))
        o = SEQ.open_impulse(st)
        if not o or o.get("active") != e.who:
            return False
        o["stay"] = "war"
        DB.save(e.db, e.game, st)
        return True
    if e.rec("war", f):
        e.say("Now the declaration of war, with this card's CP value")


@handler("IE-001")
def bismarck(e: Ev) -> None:
    e.stability(e.who, 1)
    then_war(e)


@handler("IE-012")
def jihad(e: Ev) -> None:
    def f(v):
        n = 0
        while n < 2 and v.left("ottoman_jihad") > 0:
            v.put("ottoman_jihad", "pd.ottoman.events")
            n += 1
        return f"The Ottoman Empire takes {n} Jihad markers" if n != 1 else "The Ottoman Empire takes 1 Jihad marker"
    e.do("jihad", f, loc=False)
    then_war(e)


@handler("IE-009")
def russo_turkish(e: Ev) -> None:
    ms = e.see(lambda v: [m for m in ("bosnia",) + BALKAN_MINORS if v.independent(m) and v.dipl.get(m) == e.who
                          and v.allies.get(m) is None])
    m = e.ask(e.who, "the Balkan power that becomes your ally", [(x, cap(pname(x))) for x in ms])
    if m:
        e.ally(e.who, m)
    then_war(e)


def from_discard(e: Ev, ok, msg: str) -> bool:
    """A card of the discard pile (open to all) to the hand; not to be played this impulse (IE-002)."""
    from ... import models as cm
    from .events import _de, _seat

    def pile():
        rows = e.db.query(cm.CastleGameCardInstance).filter(
            cm.CastleGameCardInstance.game_id == e.game.id, cm.CastleGameCardInstance.state == "discarded",
            cm.CastleGameCardInstance.deck_type == "main").all()
        return [[str(i.id), f"{i.card.name} ({i.card.ops_value} CP)"]
                for i in sorted(rows, key=lambda i: i.card.name) if ok(i.card.card_natural_id)]
    a = e.ask(e.who, msg, [tuple(x) for x in e.rec("see", pile)])
    if not a:
        return False

    def take():
        i = e.db.get(cm.CastleGameCardInstance, int(a))
        if i is None or i.state != "discarded":
            return None
        _de().retrieve_from_discard(e.db, e.game, _seat(e.game, e.who), i, e.uid, e.uname)
        return i.card.name
    e.rec("take", take)
    return True


@handler("IE-002")
def general_staff(e: Ev) -> None:
    from . import cards as CARDS
    from ... import models as cm

    def is_answer(nid):
        c = CARDS.get(nid)
        return c is not None and c.kind in ("response", "combat")
    e.stability(e.who, 1)
    pile = e.rec("see", lambda: any(is_answer(i.card.card_natural_id) for i in e.db.query(cm.CastleGameCardInstance).filter(
        cm.CastleGameCardInstance.game_id == e.game.id, cm.CastleGameCardInstance.state == "discarded").all()))
    ecs = e.see(lambda v: v.left(f"{e.who}_ec") if any(v.power(m) == e.who and v.group(m) == "army" and m.get("space") in v.b.spaces
                                                       for m in v.ms) else 0)
    a = e.ask(e.who, "one of these", ([("card", "Take a response or combat card from the discard pile")] if pile else [])
              + ([("ec", "Gain two Elite Corps")] if ecs else []))
    if a == "card":
        from_discard(e, is_answer, "the response or combat card")
    elif a == "ec":
        for k in range(min(2, ecs)):
            s = e.space(e.who, f"the army Elite Corps {k + 1} joins",
                        e.see(lambda v: v.spaces(lambda s: any(v.power(m) == e.who for m in v.at(s, "army")))), rule="12.2")
            e.do("ec", lambda v, s=s: (v.put(f"{e.who}_ec", s), f"A German Elite Corps in {sname(s)}")[1], loc=False)


def fleet_ports(v: View, p: str) -> List[str]:
    from . import build as B
    bd = v.bd(p)
    return v.spaces(lambda s: not B.fleet_place_problems(bd, s) and not B.port_stack_problems(bd, s))


@handler("IE-003")
def sun_never_sets(e: Ev) -> None:
    a = e.ask(e.who, "one of these", [("sea", "Gain 1 stability, a naval unit, and 2 CP for EFs, pacification and naval moves"),
                                            ("india", "Stabilise India: its fort, and 2 CP for Indian army steps or an EF")]
              if not india_gone(e) else [("sea", "Gain 1 stability, a naval unit, and 2 CP")])
    if a == "sea":
        e.stability(e.who, 1)
        ks = e.see(lambda v: [k for k, t in (("squadron", "uk_sq"), ("dreadnought", "uk_dn")) if v.left(t) > 0
                              and (k == "squadron" or EFF.active(v.gv, "dreadnought"))])
        k = e.ask(e.who, "the naval unit", [(x, cap(x)) for x in ks])
        s = e.space(e.who, f"the {k}'s port", e.see(lambda v: fleet_ports(v, e.who)), rule="12.4") if k else None
        if s:
            e.do("ship", lambda v: (v.put("uk_sq" if k == "squadron" else "uk_dn", s), f"The UK builds a {k} in {sname(s)}")[1],
                 loc=False)
        else:
            e.say("No naval unit is built: no counter or no port for it")
        return e.give_cp(2, only=["ef", "pacification", "naval_move"], note=" on EFs, pacification and naval moves")
    india(e, 0)

    def f(v):
        m = v.one("uk_india_fort")
        if m is None:
            v.put("uk_india_fort", "india")
            return "The Indian Fort in India"
        if int(m.get("face") or 0):
            return "The Indian Fort is at level 2 already"
        m["face"] = 1
        return "The Indian Fort goes to level 2"
    e.do("fort", f, loc=False)
    e.give_cp(2, only=["recruit", "ef"], where=["india", "bengal"], what=["army", "step", "build"], indian=True,
              note=" on Indian army steps or an EF in India or Bengal")


@handler("IE-004")
def balance_of_power(e: Ev) -> None:
    e.stability(e.who, 1)
    e.draw(e.who)


@handler("IE-005")
def city_of_light(e: Ev) -> None:
    e.stability(e.who, 1)
    x = int(e.ask(e.who, "forgo CP for a lower die (the current turn or less gains a City of Light point)",
                  [("0", "Forgo none: 3 CP to spend")] + [(str(k), f"Forgo {k} CP: -{k} to the die, {3 - k} CP to spend")
                                                          for k in (1, 2, 3)], default="0"))
    d = e.die("the City of Light")
    ok = d - x <= e.turn
    e.say(f"Die {d}" + (f" -{x} = {d - x}" if x else "") + f", turn {e.turn}: " + ("a City of Light point" if ok else "no point"))
    if ok:
        city_of_light_point(e)
    e.give_cp(3 - x)


@handler("IE-006")
def aux_armes(e: Ev) -> None:
    from .sequence_db import AUX_ARMES
    from ... import models as cm
    pile = e.rec("see", lambda: any(i.card.card_natural_id in AUX_ARMES for i in e.db.query(cm.CastleGameCardInstance).filter(
        cm.CastleGameCardInstance.game_id == e.game.id, cm.CastleGameCardInstance.state == "discarded").all()))
    a = e.ask(e.who, "to arms, or to the cabinet", [("war", "Gain 2 reserve army steps, then declare war")]
              + ([("card", "Take French Intervention or Papal Influence from the discard pile")] if pile else []))
    if a == "card":
        from_discard(e, lambda nid: nid in AUX_ARMES, "the card")

        def f():
            import copy
            from . import sequence_db as DB
            st = copy.deepcopy(DB.get(e.game))
            o = SEQ.open_impulse(st)
            if o:
                o["stay"] = "card"                    # "You may play it immediately": this impulse
                DB.save(e.db, e.game, st)
            return True
        return e.rec("stay", f) and None
    for k in range(2):
        def ops(v):
            from . import build as B
            red = any(m.get("space") == "pd.france.reserve" and v.group(m) == "army" and int(m.get("face") or 0) for m in v.ms)
            t = B.pick_army(v.bd("france"), None, reserve=True)
            room = len(B.reserves(v.bd("france"))) < B.reserve_limit(v.bd("france"))[0]
            return ([["step", "A reduced reserve army back to full strength"]] if red else []) \
                + ([["new", "A new reserve army, reduced"]] if t and v.left(t) > 0 and room else [])
        o = e.ask(e.who, f"reserve army step {k + 1} of 2", [tuple(x) for x in e.see(ops)], rule="12.2")
        if not o:
            e.say("No room for another reserve army step (7.3)")
            break

        def f(v, o=o):
            from . import build as B
            if o == "new":
                v.put(B.pick_army(v.bd("france"), None, reserve=True), "pd.france.reserve", 1)
            else:
                next(m for m in v.ms if m.get("space") == "pd.france.reserve" and v.group(m) == "army" and m.get("face")).pop("face")
            return "France gains a reserve army step"
        e.do("step", f, loc=False)
    then_war(e)


@handler("IE-007")
def habsburg(e: Ev) -> None:
    def look(v):
        out = []
        for s in v.b.spaces:
            m = v.ctl.owner(s)
            if not m or m in PLAYERS or m in ("italy", "usa", "csa") or v.cont(s) != "europe" or m in out or not v.independent(m):
                continue
            a = v.allies.get(m)
            if a == e.who or (a and m not in GERMAN_MINORS):
                continue
            out.append(m)
        return sorted(out)
    m = e.ask(e.who, "the minor power that becomes your ally", [(x, cap(pname(x))) for x in e.see(look)])
    if m:
        e.ally(e.who, m)
    else:
        e.say("No independent minor power in Europe to win over")
    if e.see(lambda v: sum(1 for x, p in v.allies.items() if p == e.who and x in GERMAN_MINORS)
             + (1 if v.ctl.owner("bavaria") == e.who and EFF.active(v.gv, "south_german_confederation") else 0)) >= 2:
        e.card_marker(e.who, "card_plus1")


@handler("IE-008")
def kaiserreich(e: Ev) -> None:
    if not e.see(lambda v: bool(v.gv.get("dual_monarchy_played"))):
        return no_effect(e, "The Dual Monarchy has not been played")
    r = e.see(au_nationalities)
    ok = not r["barred"]
    a = e.ask(e.who, "one of these",
              ([("rights", "Gain 1 stability and grant rights to a nationality")] if ok and r["rights"] else [])
              + ([("citizen", "Gain 1 stability and attempt to grant citizenship"),
                  ("sure", "Attempt to grant citizenship at +2, without the stability")] if ok and r["citizen"] else [])
              + ([] if ok and (r["rights"] or r["citizen"]) else [("stability", "Gain 1 stability")]))
    if a != "sure":
        e.stability(e.who, 1)
    if a == "stability":
        return
    n = pick_nat(e, "the nationality", r["rights"] if a == "rights" else r["citizen"])
    if a == "rights":
        return grant(e, n)
    need = 3 + len(r["full"])
    d = e.die(f"citizenship for the {INF.people(n)}")
    t = d + (2 if a == "sure" else 0)
    e.say(f"Die {d}" + (" +2" if a == "sure" else "") + f" = {t}, needs {need}: " + ("granted" if t >= need else "refused"))
    if t >= need:
        grant(e, n, True)


@handler("IE-010")
def god_save_the_tsar(e: Ev) -> None:
    done = e.see(lambda v: bool((v.one("russia_tsrr") or {}).get("face")))
    if e.see(lambda v: EFF.active(v.gv, "nicholas_ii")):
        d = e.die("Nicholas II: 3 or more for the stability")
        e.say(f"Nicholas II, die {d}: " + ("the stability is gained" if d >= 3 else "no stability"))
        if d >= 3:
            e.stability(e.who, 1)
    else:
        e.stability(e.who, 1)
    a = e.ask(e.who, "the Tsar's will", [("cp", "4 CP on recruitment and forts (one Elite Corps at most)")]
              + ([] if done else [("tsrr", f"Attempt to build the Trans-Siberian Railroad ({e.turn} or less)")]))
    if a == "cp":
        return e.give_cp(4, only=["recruit", "fort"], ec=1, note=" on recruitment and forts")
    d = e.die("the Trans-Siberian Railroad")
    ok = d <= e.turn
    e.say(f"Die {d}, turn {e.turn}: the Trans-Siberian Railroad is " + ("complete" if ok else "not finished"))
    if ok:
        e.do("tsrr", lambda v: ((v.one("russia_tsrr") or {}).update(face=1), None)[1], loc=False)


@handler("IE-011")
def modernization(e: Ev) -> None:
    from .events import _de, _seat
    from . import sequence_db as DB
    e.stability(e.who, 1)
    done = e.rec("see", lambda: bool(((DB.get(e.game) or {}).get("industrialized") or {}).get(e.who)))
    ps = [] if done else [p for p in SEQ.order_of(e.players()) if p != e.who]
    if done:
        e.say("The Ottoman Empire has its Industrialization card already (12.13)")
    ans = e.ask_all([dict(who=p, msg="you may give a card for the Ottoman industry (its true CP value is told; you draw a card)",
                          card="gift", auto=False, default="no", options=[("card", "Offer a card"), ("no", "Offer none")])
                     for p in ps]) if ps else []
    offers = {p: a["card"] for p, a in zip(ps, ans) if a["pick"] == "card"}

    def values():
        from ... import models as cm
        return {p: int(e.db.get(cm.CastleGameCardInstance, i).card.ops_value or 0) for p, i in offers.items()}
    cp = e.rec("see", values)
    a = e.ask(e.who, "the card for Industrialization", [(p, f"{cap(pname(p))}'s card: {cp[p]} CP") for p in offers]
              + [("no", "No card: 3 CP to spend instead")], auto=not offers)
    if a in (None, "no"):
        return e.give_cp(3)
    c = e.discard(a, offers[a], "Modernization", as_=e.who)      # 12.13.1: a mandatory event given is the Ottoman's

    def f():
        import copy
        st = copy.deepcopy(DB.get(e.game))
        st.setdefault("industrialized", {})[e.who] = c.get("nid") or "?"
        DB.save(e.db, e.game, st)
        _de().ie_add_industrialization(e.db, e.game, _seat(e.game, e.who), c.get("cp") or 0, e.uid, e.uname)
        return True
    e.rec("industrialization", f)
    e.say(f"{cap(pname(a))} gives a card of {c.get('cp')} CP to the Ottoman Industrialization")
    e.draw(a)


# ── what the response cards do on the map (responses.py plays them at their moment) ──────────────

@handler("failed_reforms")
def failed_reforms(e: Ev) -> None:
    """IE-054: "The OT player must flip two full strength armies to reduced"."""
    for k in ("first", "second"):
        ops = e.see(lambda v: sorted({(f"{m['type']}@{m['space']}", f"{v.b.pieces[m['type']].get('name')} in {e_place(m['space'])}")
                                      for m in v.ms if v.group(m) == "army" and v.power(m) == "ottoman"
                                      and not int(m.get("face") or 0) and m.get("space")}))
        a = e.ask("ottoman", f"the {k} full strength army that is reduced", [tuple(o) for o in ops])
        if not a:
            e.say("The Ottoman Empire has no " + ("full strength army" if k == "first" else "other full strength army") + " to reduce")
            break
        t, _, s = a.partition("@")

        def f(v):
            next(m for m in v.ms if m.get("type") == t and m.get("space") == s and not int(m.get("face") or 0))["face"] = 1
            return f"{v.b.pieces[t].get('name')} in {e_place(s)} is reduced"
        e.do("failed_reforms", f, loc=False)
    e.draw(e.who)


def e_place(sid: str) -> str:
    return "the reserve box" if str(sid).startswith("pd.") else sname(sid)


@handler("paris_commune")
def paris_commune(e: Ev) -> None:
    e.stability("france", -1)
    e.draw(e.who)


@handler("cossacks")
def cossacks(e: Ev) -> None:
    e.stability("russia", 1)
    e.draw(e.who)


@handler("revolution_1905")
def revolution_1905(e: Ev) -> None:
    e.stability_or_card("russia")
    e.draw(e.who)


@handler("balance_end")
def balance_end(e: Ev) -> None:
    """IE-004: "draw a card at the end of the war. One player (your choice) that you invited (and that joined) also draws"."""
    e.draw(e.who)
    inv = [p for p in e.ev.get("invited") or [] if p in PLAYERS]
    a = e.ask(e.who, "the player you invited to the war that draws a card too", [(p, cap(pname(p))) for p in inv]) if inv else None
    if a:
        e.draw(a)
