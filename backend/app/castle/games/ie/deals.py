"""IE 11.1 Giving Action Cards: the one binding announcement of IE's Diplomacy phase.

"Players can give other players a number of cards in the diplomacy phase. This
must be a formal agreement between both players ... Players cannot give other
players specific cards, all card draws must be random and home cards can never
be drawn from a player's hand. Once all negotiations have been concluded players
announce the card draws they will be giving and/or receiving in turn order. An
announced card draw must be confirmed by the other player in order for it to
take place. The random card draw is done in full view of all players."

On the common Diplomacy panel an announcement carries terms
  cards  {from, to, n}   n cards drawn at random from `from`'s hand for `to`
one each way at most (a player gives, receives, or both). The rule names no
limit: each is checked against the cards that can be drawn when it is announced,
and again when it is confirmed. A confirmed draw is binding but waits: "it is
done at the end of the diplomacy phase", so when the phase closes every
confirmed draw is made, in the order announced (turn order), with the game's
dice. A hand that has run out by then gives what it holds, and the journal says so.

Pure: game_variables in, game_variables out; the draws go through a port with
eligible(faction) -> int, draw(frm, to, n) -> cards and give(cards, to) (deals_db.py).
"""
from typing import Callable, Dict, List

KEY = "ie_card_deals"           # {"turn": t, "terms": {proposal id: [terms]}}


class Refused(Exception):
    pass


def clean(frm: str, to: str, terms: list) -> List[dict]:
    """The terms of an announcement between frm and to, in a fixed form."""
    if frm == to:
        raise Refused("A card draw is between two players")
    out: Dict[tuple, int] = {}
    for t in terms or []:
        if not isinstance(t, dict) or t.get("kind") != "cards":
            raise Refused("In IE only card draws can be announced (11.1)")
        a, b = str(t.get("from") or "").lower(), str(t.get("to") or "").lower()
        if {a, b} != {frm, to}:
            raise Refused("A card draw goes between the two players of the announcement")
        try:
            n = int(t.get("n"))
        except (TypeError, ValueError):
            raise Refused("How many cards?")
        if n < 0:
            raise Refused("How many cards?")
        if n:
            out[(a, b)] = out.get((a, b), 0) + n
    if not out:
        raise Refused("Give or receive at least one card")
    order = [(frm, to), (to, frm)]
    return [{"kind": "cards", "from": a, "to": b, "n": out[(a, b)]} for a, b in order if (a, b) in out]


def _name(f: str) -> str:
    return "UK" if f == "uk" else f.capitalize()


def describe(t: dict, label: Callable[[str], str] = _name) -> str:
    n = t["n"]
    return f"{label(t['from'])} gives {n} card{'s' if n != 1 else ''} drawn at random to {label(t['to'])}"


def check(eligible: Callable[[str], int], terms: list, why: str = "") -> None:
    for t in terms:
        have = eligible(t["from"])
        if t["n"] > have:
            raise Refused(f"{why}{_name(t['from'])} holds only {have} card{'s' if have != 1 else ''} "
                          "that can be drawn (Home cards never, 11.1)")


def _book(gv: dict, turn: int) -> dict:
    b = (gv or {}).get(KEY) or {}
    return b if b.get("turn") == turn else {"turn": turn, "terms": {}}


def store(gv: dict, turn: int, pid, terms: list) -> dict:
    gv = dict(gv or {})
    b = _book(gv, turn)
    gv[KEY] = dict(b, terms=dict(b["terms"], **{str(pid): terms}))
    return gv


def due(gv: dict, turn: int, accepted: list) -> list:
    """The draws to make as the phase closes: [(proposal id, terms)] of the
    confirmed announcements, in the order announced; none once settled."""
    b = _book(gv, turn)
    if b.get("settled"):
        return []
    return [(pid, list(b["terms"][str(pid)])) for pid in sorted(accepted) if b["terms"].get(str(pid))]


def settled(gv: dict, turn: int) -> dict:
    gv = dict(gv or {})
    gv[KEY] = dict(_book(gv, turn), settled=True)
    return gv


def terms_of(gv: dict, turn: int, pid) -> list:
    return list(_book(gv, turn)["terms"].get(str(pid)) or [])


def apply(port, terms: list) -> dict:
    """The draws of a confirmed announcement. Every card is drawn from the hands
    as they were before it: in an exchange a card just received never goes back.
    A hand short of cards gives what it holds (drawn < n)."""
    picks = [(t, port.draw(t["from"], t["to"], t["n"])) for t in terms]
    for t, cards in picks:
        port.give(cards, t["to"])
    return {"draws": [dict(t, drawn=len(cards)) for t, cards in picks]}
