"""TM battle orders: decisions a player gives the server ahead of time, in private
(the owner's request of 22 December 2026: "voy a cargar", "no intercepto", "en la
próxima batalla juego la carta X", "sáltate mi parada de cartas de combate en la
próxima batalla"). Over email, a player used to say all of that at once; here each
question waited for a visit to the page, and the battles dragged on.

When the sequence (engagement.py, battle.py, assault.py, naval.py) comes to a
question an order covers, the server answers it for the player through the very
same answer() a click would use, with the same checks; the journal shows the
decision like any other. The other players' windows stay open to them: a Combat
card played on an order may still be cancelled (Ambush, Witchcraft).

The orders, kept per player in game_variables[PRIVATE_KEY] (hidden from the
others like the card-window settings, schemas._scrub_game_variables):

  intercept  "decline"              no interception (land, 13.2, and naval, 16.1)
  avoid      "decline"              no avoid battle (land, 13.3, and naval, 16.1)
  withdraw   "withdraw" | "stay"    into the fortification, or stay and fight (13.4)
  charge     "charge" | "no_charge" the cavalry charge, whatever the other side does
  combat     {"card": nid}          play this Combat card in my next battle (when held and
                                    legal there; then no other card in that step), or
             {"skip": True}         no Combat card in my next battle, whatever my
                                    Combat cards management says

Each of the first four is for the next time only ("next") or until changed ("always");
a Combat card order is for the next battle where it can be played: it stays while
it does not fit (Fierce Defense waits for a battle where I defend), and goes when
the card leaves the hand.
"""
from typing import Callable, Dict, Optional

PRIVATE_KEY = "tm_battle_orders"
PLAYERS = ("muslim", "portugal", "spain", "france")
CHOICES = {
    "intercept": ("decline",),
    "avoid": ("decline",),
    "withdraw": ("withdraw", "stay"),
    "charge": ("charge", "no_charge"),
}
SCOPES = ("next", "always")
COMBAT_STEPS = ("b_catt", "b_cdef", "a_catt", "a_cdef", "n_catt", "n_cdef")
# the question asked (pending.ask) -> the order that answers it
ASKS = {"intercept": "intercept", "n_intercept": "intercept", "avoid": "avoid", "n_avoid": "avoid",
        "withdraw": "withdraw", "charge": "charge"}
LABELS = {
    "intercept": "Interception (land and naval)",
    "avoid": "Avoid battle (land and naval)",
    "withdraw": "Withdraw into the fortification, with 4 units or fewer",
    "charge": "Cavalry charge",
    "combat": "Combat cards in my next battle",
}
CHOICE_LABELS = {"decline": "I do not try", "withdraw": "I withdraw inside", "stay": "I stay and fight",
                 "charge": "I charge", "no_charge": "I do not charge"}
DONE_KEY = "orders_done"        # in the sequence: who already played its ordered Combat card at which step


def of(gv: dict, player: str) -> dict:
    raw = ((gv or {}).get(PRIVATE_KEY) or {}).get(player)
    return clean(raw) if isinstance(raw, dict) else {}


def clean(raw) -> dict:
    """What may be stored for a player: the known orders only."""
    out: dict = {}
    if not isinstance(raw, dict):
        return out
    for k, ok in CHOICES.items():
        o = raw.get(k)
        if isinstance(o, dict) and o.get("v") in ok:
            out[k] = {"v": o["v"], "scope": o.get("scope") if o.get("scope") in SCOPES else "next"}
    c = raw.get("combat")
    if isinstance(c, dict):
        from .windows import COMBAT
        if c.get("card") in COMBAT:
            out["combat"] = {"card": c["card"]}
        elif c.get("skip") is True:
            out["combat"] = {"skip": True}
    return out


def save(gv: dict, player: str, orders: dict) -> dict:
    """In place: the player's orders (none: the entry goes)."""
    allo = dict(gv.get(PRIVATE_KEY) or {})
    o = clean(orders)
    if o:
        allo[player] = o
    else:
        allo.pop(player, None)
    gv[PRIVATE_KEY] = allo
    return gv


def _used(port, player: str, key: str) -> None:
    """An order for the next time only is spent."""
    gv = dict(port.gv())
    o = of(gv, player)
    if key in o and (key == "combat" or o[key].get("scope") != "always"):
        o.pop(key)
        port.save_gv(save(gv, player, o))


def _combat(port, gv: dict, st: dict, player: str, holds: Callable[[str, str], bool]) -> Optional[tuple]:
    """(action, data, spent) for a Combat step, or None to ask as usual."""
    from . import windows as W
    step = st["step"]
    if f"{player}:{step}" in (st.get(DONE_KEY) or []):
        return "done", {}, False                     # its ordered card is in: nothing more in this step
    c = of(gv, player).get("combat")
    if not c:
        return None
    if c.get("skip"):
        return "done", {}, True
    nid = c["card"]
    if not holds(player, nid):
        _used(port, player, "combat")                # no longer in the hand: the order goes
        return None
    side = "att" if step.endswith("catt") else "def"
    already = ((st.get("battle") or {}).get("cards") or {}).get(side) or []
    if step.startswith("n_"):
        fits = nid == "TM-042"
    else:
        fits = nid in W.fits(step, player) and nid in W.WINDOWS[step][1]
    if not fits or nid in already:
        return None                                  # kept for a battle where it fits
    return "card", {"nid": nid}, True


def apply(port, gv: dict, st: dict) -> Optional[dict]:
    """Answer, on a player's order, the question the sequence waits on; None when no
    order covers it (the caller then asks as usual)."""
    from . import engagement as E
    if not st or not st.get("waiting") or not gv.get(PRIVATE_KEY) and DONE_KEY not in st:
        return None
    step = st.get("step")
    pend = st.get("pending") or {}
    players = set(port.players())
    for player in list(st["waiting"]):
        if player not in players:
            continue
        if step in COMBAT_STEPS:
            got = _combat(port, gv, st, player, port.holds)
            if not got:
                continue
            action, data, spent = got
            if spent:
                _used(port, player, "combat")
            if action == "card":
                st2 = dict(port.gv().get("tm_engagement") or {})
                st2[DONE_KEY] = list(st2.get(DONE_KEY) or []) + [f"{player}:{step}"]
                port.save_gv(dict(port.gv(), tm_engagement=st2))
            try:
                return E.answer(port, player, action, data)
            except E.Refused:
                return None
        key = ASKS.get(pend.get("ask") or "")
        if not key:
            continue
        o = of(gv, player).get(key)
        if not o:
            continue
        _used(port, player, key)
        try:
            return E.answer(port, player, o["v"], {})
        except E.Refused:
            return None
    return None


def describe(gv: dict, player: str, names: Optional[Dict[str, str]] = None) -> dict:
    """The player's orders for the page."""
    return {"orders": of(gv, player), "labels": LABELS, "choices": {k: list(v) for k, v in CHOICES.items()},
            "choice_labels": CHOICE_LABELS, "scopes": list(SCOPES)}
