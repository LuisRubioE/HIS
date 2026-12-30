"""TM: the questions a game waits on, in one place, and which goes first.

11.1: an action "is then executed to completion before any remaining CP are spent"; 6.1: an
event "takes effect first". So while something is asked, nobody does anything else on the
board, and no impulse, phase or turn closes. Everything that has to know it asks here: the
routes that change the board (routers/gameplay._tm_busy), the hand (deck_engine.tm_play_problem),
the declarations of war, the Headlines and the Spring (gameplay._tm_held_guard), the end of an
impulse, the Winter's steps, the end of the turn, the bar at the top of the page
(deck_engine.tm_waiting) and the notifications (castle/waits.py).

open_questions(gv, turn) lists them in the order they are answered. Two of them never wait
for each other: a question waits only for some that come before it in the list (before), so
the first one can always be answered. What may be done meanwhile: that answer; the cards of
any moment while a battle or move is open (skip=(ENGAGEMENT,)); a dismount (5.3: "at any
time", dismount.refit re-makes the question); and the moderator's tools.

A new question: a function gv, turn -> its dict (_q) or None, put in ORDER where it is to be
answered. It holds everything from then on. If its answer need not wait for one that comes
before it, say so in APART.
"""
from typing import Iterable, List, Optional

from . import engagement as E
from . import moves as mv
from . import plague as PL
from . import windows as W

CARD, SUCCESSION, EVENT, ENGAGEMENT = "card", "succession", "event", "engagement"
SIEGE_RETREAT, PORT_RETREAT, PLAGUE = "siege_retreat", "port_retreat", "plague"

PLAGUE_TEXT = "A move out of a Plague space waits for its losses to be chosen"
CARD_TEXT = "Paused for a possible response card: no actions until it is resolved"
_NAMES = {"muslim": "The Muslim player", "portugal": "Portugal", "spain": "Spain", "france": "France"}


def _q(key: str, who: Iterable, phase: str, what: str, text: str, mine: Optional[str] = None) -> dict:
    """who: the players who answer; what: what the bar says the table waits for; text: why nothing
    else may be done. mine: who answers is not shown to the others (windows.public, "private"): what
    the bar says to that player alone."""
    return {"key": key, "who": list(dict.fromkeys(w for w in who if w)), "phase": phase, "what": what, "text": text,
            "private": mine is not None, "mine": mine or what}


def _card(gv, turn):
    p = gv.get("pending_witchcraft")
    if not isinstance(p, dict):
        return None
    if p.get("mode") == "config":           # only its holder is asked, and nobody is told who (TM-062)
        return _q(CARD, [p.get("waiting")], "Response card", "a possible response card (who is not shown)", CARD_TEXT,
                  mine="whether you cancel a card with Witchcraft")
    done = {p.get("player_faction"), *(p.get("no_responses") or [])}
    return _q(CARD, [f for f in E.IMPULSE if f not in done], "Response card", "an answer about Witchcraft", CARD_TEXT)


def _succession(gv, turn):
    p = gv.get("pending_conditional_succession")
    if not isinstance(p, dict):
        return None
    return _q(SUCCESSION, [p.get("faction")], "Event", "whether a ruler changes",
              "Game is waiting for a conditional succession answer — no actions allowed until resolved")


def _event(gv, turn):
    from . import events as EV
    p = EV.pending(gv)
    if not p:
        return None
    name = p.get("name") or p.get("nid")
    return _q(EVENT, [EV.asks(p)], "Event", f"an answer to “{name}”", f"The event “{name}” is still to be resolved")


def _engagement(gv, turn):
    st = E.state(gv)
    if not st:
        return None
    answer = "an answer in the battle panel"
    if W.is_window(st):
        return _q(ENGAGEMENT, st.get("waiting") or [], "Battle", "a possible card in the battle panel (who is not shown)",
                  E.busy_text(st), mine=answer)
    return _q(ENGAGEMENT, st.get("waiting") or [], "Battle", answer, E.busy_text(st))


def _still_there(gv, space, powers, naval: bool) -> bool:
    """Something of those powers has still to leave: an entry whose units are gone asks nothing."""
    if naval:
        from . import naval as N
        return any(N.ships(gv, space).get(q) for q in powers)
    at = E.land_at(gv, space)
    return any((at.get(q) or {}).get("units") or (at.get(q) or {}).get("leaders") for q in powers)


def _retreat(key, todo: list, text) -> Optional[dict]:
    if not todo:
        return None
    p = todo[0]
    who = _NAMES.get(p.get("player"), p.get("player"))
    return _q(key, [x.get("player") for x in todo], "Retreat", "a retreat to choose in the Sieges panel (15.3, 12.2)",
              text(who, mv.place_name(p.get("space"))))


def _siege_retreat(gv, turn):
    from .sieges import in_winter
    if in_winter(gv, turn):                       # 18.5: everybody goes home at once, no siege breaks (sieges.suspend)
        return None
    todo = [x for x in gv.get("tm_siege_retreats") or [] if _still_there(gv, x.get("space"), x.get("powers") or [], False)]
    return _retreat(SIEGE_RETREAT, todo, lambda who, where: f"{who} must first choose where the stack of the broken siege of {where} retreats (15.3)")


def _port_retreat(gv, turn):
    todo = [x for x in gv.get("tm_port_retreats") or [] if _still_there(gv, x.get("space"), [x.get("power")], True)]
    return _retreat(PORT_RETREAT, todo, lambda who, where: f"{who} must first choose where the naval units in {where} retreat (12.2)")


def _plague(gv, turn):
    p = gv.get("tm_plague")
    # one of an earlier turn (a game saved before the turn waited for it) is void: its impulse is over
    if not isinstance(p, dict) or (turn is not None and p.get("turn") not in (None, turn)) or not PL.refit(gv, p):
        return None
    return _q(PLAGUE, [p.get("player")], "Action Phase", "the units lost to the Plague (13.1)", PLAGUE_TEXT)


ORDER = ((CARD, _card), (SUCCESSION, _succession), (EVENT, _event), (ENGAGEMENT, _engagement),
         (SIEGE_RETREAT, _siege_retreat), (PORT_RETREAT, _port_retreat), (PLAGUE, _plague))
# {a question: those before it in the list that its answer need not wait for}: a retreat is made
# at once (15.3, 12.2), though a battle elsewhere is open
APART = {SIEGE_RETREAT: (ENGAGEMENT,), PORT_RETREAT: (ENGAGEMENT, SIEGE_RETREAT)}


def open_questions(gv: Optional[dict], turn: Optional[int] = None) -> List[dict]:
    """What is asked now, in the order it is answered: [{key, who, phase, what, text, private, mine}]."""
    gv = gv or {}
    out = [q for q in (fn(gv, turn) for _k, fn in ORDER) if q]
    if (E.state(gv) or {}).get("step") == "n_gather" and any(q["key"] == PLAGUE for q in out):
        # a stack of the Naval Move that is still gathering (16.1): its losses, then the sailing
        out.sort(key=lambda q: q["key"] in (ENGAGEMENT, SIEGE_RETREAT, PORT_RETREAT))
    return out


def first(gv: Optional[dict], turn: Optional[int] = None, skip: Iterable[str] = ()) -> Optional[dict]:
    """The question to answer now, if any but those of skip."""
    return next((q for q in open_questions(gv, turn) if q["key"] not in skip), None)


def problem(gv: Optional[dict], turn: Optional[int] = None, skip: Iterable[str] = ()) -> Optional[str]:
    """Why nothing else may be done now, or None."""
    q = first(gv, turn, skip)
    return q["text"] if q else None


SEA_BATTLE_TEXT = "First: the naval battle at the outbreak of war (9.4)"


def held(gv: Optional[dict], turn: Optional[int] = None) -> Optional[str]:
    """Why the next step of any phase waits, or None: a question, or the naval battle of a war that has just
    begun ("an immediate naval battle", 9.4), which opens at the end of the same write (castle/derived.py)."""
    from . import naval as N
    return problem(gv, turn) or (SEA_BATTLE_TEXT if N.outbreak_waits(gv or {}, turn or 1) else None)


def public(gv: Optional[dict], turn: Optional[int]) -> Optional[dict]:
    """The question to answer now as everybody may see it, for the page: {key, who, text}."""
    q = first(gv, turn)
    return {"key": q["key"], "who": [] if q["private"] else q["who"], "text": q["text"]} if q else None


def before(gv: Optional[dict], turn: Optional[int], key: str) -> Optional[dict]:
    """The question that has to be answered before that one, or None."""
    for q in open_questions(gv, turn):
        if q["key"] == key:
            return None
        if q["key"] not in APART.get(key, ()):
            return q
    return None


def tidy(gv: dict, turn: int) -> dict:
    """After every write (castle/derived.py): what no longer asks anything is not kept: the ships that
    have left a lost port (the stacks of the sieges: sieges.retreats_due), and the Plague's losses of
    an earlier turn. The same gv if nothing goes."""
    out = dict(gv)
    if gv.get("tm_port_retreats"):
        out["tm_port_retreats"] = [x for x in gv["tm_port_retreats"] if _still_there(gv, x.get("space"), [x.get("power")], True)]
    if gv.get("tm_plague"):
        kept = _plague(gv, turn) and PL.refit(gv, gv["tm_plague"])
        if kept:
            out["tm_plague"] = kept
        else:
            out.pop("tm_plague")
    if not E.state(gv):                               # a leader who lent his command to a fight now over (engagement.lend)
        out = E.give_back(out)
    return gv if out == gv else out
