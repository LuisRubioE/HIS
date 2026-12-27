"""Imperial Elegy: the special terms of the Home Cards that declare a war (IE-001 Otto von Bismarck, IE-006 Aux
Armes, IE-009 Russo-Turkish Wars, IE-012 Jihad). war.py reads them where the declaration is judged and written.

  aims        the war aims the card allows
  powers      how many powers the declaration may target; keys: how many keys a conquest may target
  forbid      the attacker may keep the other players out of the war
  opens       two keys or two powers let the neutral players join against the attacker
  liberates   Balkan nationalities are liberated though they are not in rebellion
  free        a conquest raises no World Tension and costs no stability
  win         stability gained if the war is won
READINGS (docs/CASTLE_IE_PREGUNTAS_MESA.md): with "forbid" a minor power attacked finds no aid among the players
(it would join the war); a neutral player that "can join" decides by itself, and declining costs nothing."""
from typing import List, Optional, Tuple

TERMS = {
    "IE-001": {"aims": ("unification",), "powers": 2, "forbid": True},
    "IE-006": {"powers": 2, "keys": 2, "opens": True, "win": 1, "two_aims": ("conquest",)},
    "IE-009": {"liberates": True, "free": True, "win": 1},
    "IE-012": {"free": True, "win": 1},
}
HOME_CARDS = tuple(f"IE-{n:03d}" for n in range(1, 13))


def card(gv: dict) -> Optional[str]:
    """The open impulse's card, played for its event."""
    imp = ((gv.get("ie_seq") or {}).get("impulse") or {}) if isinstance(gv.get("ie_seq"), dict) else {}
    cd = imp.get("card") or {}
    return cd.get("nid") if imp.get("open") and cd.get("use") == "event" else None


def of(gv: dict) -> dict:
    return TERMS.get(card(gv)) or {}


def defender_problem(gv: dict, rel, attacker: str, d: str) -> Optional[str]:
    """IE-009: the Ottomans; IE-012: Russia, or a power that controls an Ottoman home space (or their allies)."""
    nid = card(gv)
    on = {d, rel.allies.get(d)}
    if nid == "IE-009" and "ottoman" not in on:
        return "Russo-Turkish Wars declares war on the Ottoman Empire (see the card)"
    if nid == "IE-012":
        from .control import homes
        b, given = rel.board, homes(rel.ctl.markers)
        lost = {rel.ctl.owner(s) for s in b.spaces if given.get(s, b.spaces[s].get("home")) == "ottoman"} - {"ottoman", None}
        if not on & ({"russia"} | lost):
            return "Jihad declares war on Russia or on a power that controls an Ottoman home space (see the card)"
    return None


def second(gv: dict, rel, defender: str, side: set, targets: List[str]) -> Tuple[Optional[str], List[str]]:
    """(the second power the targets are of, the owners a card does not cover)."""
    out: List[str] = []
    for t in targets:
        p = rel.ctl.owner(t)
        if p and p not in side and p not in out:
            out.append(p)
    if not out or int(of(gv).get("powers") or 1) < 2:
        return None, out
    return out[0], out[1:]


def several(gv: dict, rel, aim: str, sec: Optional[str], targets: List[str]) -> bool:
    """IE-006: two keys or two powers in a conquest."""
    t = of(gv)
    return bool(t.get("opens") and aim == "conquest" and (sec or sum(1 for s in targets if rel.board.is_key(s)) > 1))
