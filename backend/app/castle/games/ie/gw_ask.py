"""Imperial Elegy, the Great War's procedures that need several answers, dice and changes of the board
(gw_col.py: the Colonial War; gw_join.py: who joins and how; gw_out.py: who leaves). They run on the
events' engine (events.py: an Ev, its history, its questions in the sequence's pending list) without
being any card's event: `step` marks them, so that the page and the log name them by themselves.

They all are behind "gw" in ie_auto: gw_db pushes them only there. While one is under way gw_db's
machine waits (gw_db._held), and events.nudge takes it on after every answer.
"""
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from . import events as EV
from . import gw as G
from .events import Ev, View, cap, pname
from .events_gw import _change, _gw, _war, members

PLAYERS = EV.PLAYERS
OTHER = {"ta": "te", "te": "ta"}


def push(db, game, fn: str, rule: str, name: str, who: Optional[str] = None, **data) -> None:
    """One of the Great War's procedures, on top of what is under way. who: whose it is (the journal's faction)."""
    from . import sequence_db as DB
    who = who or next(iter(DB.players(game)), None) or "moderator"
    EV.push(db, game, fn, who, rule, name, step=True, **data)


def under_way(game, fn: str) -> bool:
    st = (game.game_variables or {}).get(EV.KEY) or {}
    return any(x.get("fn") == fn for x in (st.get("stack") or []) + (st.get("queue") or []))


def side(v: View, p: Optional[str]) -> Optional[str]:
    """The alliance a power fights in: its own, or its player's for an allied minor in the war."""
    sd = _gw(v).get("sides") or {}
    a = G.side_of(sd, p)
    if a or p in PLAYERS or not p:
        return a
    owner = v.allies.get(p)
    if owner and (_gw(v).get("stay_out") or {}).get(p) != owner:
        return G.side_of(sd, owner)
    return None


def answers_for(v: View, p: str) -> List[str]:
    """The players that answer for a power in the war: itself, the ally of a minor, or its whole alliance for
    Italy and the US (26.3 gives them to nobody in particular)."""
    if p in PLAYERS:
        return [p]
    owner = v.allies.get(p)
    if owner in PLAYERS:
        return [owner]
    a = side(v, p)
    return members(v, a) if a else []


def agree(e: Ev, who: Sequence[str], msg: str, options: Sequence[Tuple[str, str]], rule: str,
          default: Optional[str] = None) -> Optional[str]:
    """Several players of an alliance choose together. READING (25.2.2, 25.7, 30.1, 32.4 all break a dispute
    with a die): each says what it prefers, at once; when they differ a die takes one of the answers."""
    who = list(dict.fromkeys(who))
    if not options:
        return None
    if len(options) == 1:
        return options[0][0]
    if not who:
        who = ["moderator"]
    default = default or options[0][0]
    got = e.ask_all([dict(who=p, msg=msg, options=options, rule=rule, default=default) for p in who])
    picks = [a["pick"] for a in got]
    names = dict(options)
    if len(set(picks)) == 1:
        if len(who) > 1:
            e.say(f"{_list(who)} agree: {names[picks[0]]} ({rule})")
        return picks[0]
    said = "; ".join(f"{cap(pname(p))}: {names[x]}" for p, x in zip(who, picks))
    d = e.die("the alliance does not agree", len(who))
    e.say(f"They do not agree ({said}): the die ({d}) gives {names[picks[d - 1]]} ({rule})")
    return picks[d - 1]


def leader(ps: Sequence[str]) -> Optional[str]:
    """Who speaks for an alliance: Germany or the UK, or the first of the others in the order of 25.7."""
    return next((p for p in PLAYERS if p in ps), None)


def led(e: Ev, who: Sequence[str], msg: str, options: Sequence[Tuple[str, str]], rule: str) -> Optional[str]:
    """The Colonial War's choices (the table's ruling, 31 Dec 2026): the leader of those that may choose does it for
    the alliance; an ally that asked for a say (gw_say) answers too, and then it goes as in `agree`. Whoever
    answers is written in the history ("who"), so that a say asked for while the question is open can put it again."""
    who = list(dict.fromkeys(who))
    if len(options) < 2 or len(who) < 2:
        return agree(e, who, msg, options, rule)
    speak = e.rec("who", lambda: [p for p in who if p == leader(who) or p in (_state_gw(e.game).get("say") or [])])
    if len(speak) > 1:
        return agree(e, speak, msg, options, rule)
    pick = agree(e, speak, msg, options, rule)
    e.say(f"{cap(pname(speak[0]))} chooses for its alliance: {dict(options)[pick]} ({rule})")
    return pick


def _state_gw(game) -> dict:
    from . import sequence_db as DB
    return (DB.get(game) or {}).get("gw") or {}


def put_again(db, game) -> None:
    """A say was asked for or given back: the open question of `led`, not answered by anyone yet, is put again."""
    from . import end_db as END
    st = EV._state(game)
    ev = (st.get("stack") or [None])[-1]
    if not ev or not ev.get("open") or any(ev.get("ans") or []) or not ev["h"] or ev["h"][-1][0] != "who":
        return
    for cid in ev["open"]:
        END._close(db, game, cid)
    ev["h"].pop()
    ev.pop("open")
    ev.pop("ans", None)
    EV._put(db, game, st)


def _list(ps: Sequence[str]) -> str:
    xs = [cap(pname(ps[0]))] + [pname(p) for p in ps[1:]] if ps else ["Nobody"]
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


def change(e: Ev, name: str, fn: Callable):
    """The Great War's state changed in place by fn(gw, war) (events_gw._change)."""
    return _change(e, name, fn)


def stability(e: Ev, p: str, delta: int, why: str, rule: str = "30.0") -> None:
    """A step of stability of a power at war, Italy and the US with it."""
    from . import gw_db as GWDB

    def step():
        e._log(GWDB._stab(e.db, e.game, p, delta, why, rule))
        return True
    e.rec("stability", step)


def keys(e: Ev) -> None:
    """30.0: the stability of the keys that have changed hands, and the US armies lost (32.1)."""
    from . import gw_db as GWDB
    from . import sequence_db as DB
    import copy

    def step():
        st = copy.deepcopy(DB.get(e.game))
        lines = GWDB._key_stability(e.db, e.game, st["gw"])
        now = copy.deepcopy(DB.get(e.game))
        for k in ("keys", "keys_lost", "us_armies"):
            if k in st["gw"]:
                now["gw"][k] = st["gw"][k]
        DB.save(e.db, e.game, now)
        for t in lines:
            e._log(t)
        return True
    e.rec("keys", step)


def unit_name(v: View, m: dict) -> str:
    return (v.b.pieces.get(m.get("type")) or {}).get("name") or str(m.get("type"))


def units_on(v: View, where: Callable[[str], bool], groups=("army", "ec", "ef")) -> List[Dict]:
    """The land units of the powers at war in the spaces of `where`: {m, power, group, side}."""
    rel = v.rel()
    out = []
    for sid in v.b.spaces:
        if not where(sid):
            continue
        for u in rel.ctl.units(sid):
            if u["group"] not in groups or rel.rebel_unit(u, sid):
                continue
            a = side(v, u["power"])
            if a:
                out.append({"m": v.ms[u["i"]], "power": u["power"], "group": u["group"], "side": a, "space": sid})
    return out


__all__ = ["OTHER", "PLAYERS", "agree", "answers_for", "change", "keys", "led", "push", "side", "stability", "under_way",
           "unit_name", "units_on", "Ev", "View", "_gw", "_war", "members"]
