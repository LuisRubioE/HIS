"""TM: Kemal Reis lent to the Nasrids (Admiralty TM-047, North African Aid TM-113).

  Admiralty, second option: "If Kemal Reis is in play, he may be immediately
  loaned to the combat (add his dice) and he remains loaned to the Nasrid for
  the remainder of the turn."

  North African Aid: "The Muslim player may also immediately transfer Kemal
  Reis to the Nasrid naval unit if desired. In this case, Kemal Reis remains as
  a Nasrid naval leader until a future Card Draw Phase when he can transfer back
  (place him as if he was returning from the Turn Track)."

The loan is written on his marker: "loaned": "nasrid", "loan": "admiralty" (with
"loan_turn") or "aid" (with "back" once the Muslim player asks for him back).
While it holds he counts as a Nasrid naval leader: he moves with Nasrid naval
units, and from the Turn Track he comes back to a Nasrid home port.

In the Card Draw Phase (kemal_returns): an Admiralty loan from an earlier turn
ends; an Aid loan ends when the player asked for him back; any loan, once the Nasrid
Kingdom has surrendered and its ships leave the game (22.1, 5.1). He is then placed as
if returning from the Turn Track (a friendly North African home port), unless
North African naval units already share his space. The rules say this for the
Aid; for the Admiralty they only say the loan ends, and placing him the same way
is CASTLE's reading.
"""
from typing import List, Optional

from . import engagement as E

KEMAL = "kemal_reis"
NASRID = "nasrid"
OFF = ("turn_track", "ottoman_venetian_war")


def marker(gv) -> Optional[dict]:
    return next((m for m in E._ms(gv) if m.get("kind") == "leader" and m.get("id") == KEMAL), None)


def in_play(gv) -> bool:
    m = marker(gv)
    return bool(m) and m.get("space") not in OFF and not str(m.get("space") or "").startswith("dungeon")


def power_of(m: dict, default: Optional[str]) -> Optional[str]:
    """A leader's power, with the loan."""
    return m.get("loaned") or default


def _naval_power(m) -> Optional[str]:
    from . import naval as N
    return N._ns(m)


def nasrid_fleets(gv) -> List[str]:
    """The places with Nasrid naval units."""
    return sorted({m.get("space") for m in E._ms(gv) if _naval_power(m) == NASRID and int(m.get("v") or 0) > 0})


def _lend(m: dict, loan: str) -> None:
    m.update(loaned=NASRID, loan=loan)
    m.pop("back", None)


def lend_admiralty(gv, turn: int, loc: str) -> bool:
    """Admiralty: Kemal Reis joins the Nasrid combat in loc. False if he is not in play."""
    m = marker(gv)
    if not in_play(gv):
        return False
    m["space"] = loc
    if m.get("loan") != "aid":                  # an Aid loan already lasts longer
        _lend(m, "admiralty")
        m["loan_turn"] = turn
    return True


def lend_aid(gv, loc: str) -> None:
    if not in_play(gv):
        raise E.Refused("Kemal Reis is not in play")
    if loc not in nasrid_fleets(gv):
        raise E.Refused("Kemal Reis goes to a Nasrid naval unit")
    m = marker(gv)
    m["space"] = loc
    _lend(m, "aid")
    m.pop("loan_turn", None)


def set_back(gv, back: bool) -> dict:
    m = marker(gv)
    if not m or m.get("loan") != "aid":
        raise E.Refused("Kemal Reis is not a Nasrid naval leader by North African Aid")
    if back:
        m["back"] = True
    else:
        m.pop("back", None)
    return m


def surrendered(m: dict, board) -> bool:
    """Lent to a Nasrid Kingdom that is no more (22.1): the loan is over."""
    return m.get("loaned") == NASRID and bool((getattr(board, "gv", None) or {}).get("nasrids_surrender"))


def _end(m: dict) -> None:
    for k in ("loaned", "loan", "loan_turn", "back"):
        m.pop(k, None)


def kemal_returns(ms: list, turn: int, board, asks: Optional[list] = None) -> List[dict]:
    """The Card Draw Phase, in place on the markers: the loans that end."""
    from .winter import naval_leader_homes, _ask, _names
    m = next((x for x in ms if x.get("kind") == "leader" and x.get("id") == KEMAL), None)
    if not m or not m.get("loaned"):
        return []
    ends = (m.get("loan") == "admiralty" and int(m.get("loan_turn") or 0) < turn) or (m.get("loan") == "aid" and m.get("back")) \
        or surrendered(m, board)
    if not ends:
        return []
    why = "the Nasrid Kingdom has surrendered" if surrendered(m, board) else \
        "the Admiralty loan is over" if m.get("loan") == "admiralty" else "back from the Nasrids (North African Aid)"
    _end(m)
    lname, sname = _names()
    here = m.get("space")
    if here in OFF or str(here or "").startswith("dungeon"):
        return [{"leader": lname(KEMAL), "change": f"{why}; a North African leader again", "space": sname(here)}]
    if any(_naval_power(x) == "north_africa" and x.get("space") == here for x in ms):
        return [{"leader": lname(KEMAL), "change": f"{why}; stays with the North African fleet", "space": sname(here)}]
    homes = naval_leader_homes(board, "north_africa")
    to = next(iter(homes), None)
    if to:
        _ask(asks, KEMAL, "north_africa", to, homes)
        m["space"] = to
        return [{"leader": lname(KEMAL), "change": f"{why}; to a North African home port", "space": sname(to)}]
    m["space"] = "turn_track"
    return [{"leader": lname(KEMAL), "change": f"{why}; no North African home port, to the Turn Track", "space": sname("turn_track")}]
