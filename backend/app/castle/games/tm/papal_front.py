"""The Papacy addendum (the game's author, Declaration of War), where the Papal home
spaces (Rome, Ravenna, Ancona) have rules of their own. The addendum is the
source for the Papacy; the printed 21.7 where it is silent.

  4. Nobody controls a Papal home space without being at war with the Papacy
     itself, whoever holds it (may_control).
  6. The Papacy's ally, there and only there, attacks and defends with its own
     units and the Papal ones against the units of powers at war with the
     Papacy, even with no war between the two majors (front).
  7. A power at war with the Papacy and not with its ally attacks, controls and
     moves through those spaces as if the two were at war there only (front).
  8. A power at war with the ally and not with the Papacy attacks and moves
     through them, the Papal units defending as the ally's allies (defends),
     but never controls them (may_control).
  9. It may besiege and assault Rome to eliminate the units inside, without
     taking it unless at war with the Papacy before the assault (assault._take).
 10. The ally's naval squadrons are joint squadrons of the Papacy and itself (as
     Castile's and Aragon's) in the Tyrrhenian Sea and the Central Mediterranean
     (joint_navy).

While the Muslim holds the Papacy through Borgia none of this applies: 21.7's
own rules for that regime do.
"""
from typing import Optional

HOMES = ("rome", "ravenna", "ancona")
JOINT_SEAS = ("tyrrhenian", "central_med")
CHRISTIAN = ("spain", "france", "portugal")


def _ally(gv) -> Optional[str]:
    from . import borgia as BG
    from . import minors as MN
    if BG.active(gv):
        return None
    a = MN.papacy_ally(gv)
    return a if a in CHRISTIAN else None


def at_war_with_papacy(gv, player: Optional[str]) -> bool:
    """The Muslim always is ("start all scenarios at war against the Papacy and those wars can never
    be ended", 21.7), and the chart has no box to say so."""
    from . import diplomacy as DIP
    return player == "muslim" or bool(player) and DIP.relation(gv, player, "papacy") == "war"


def _player(gv, q: Optional[str]) -> Optional[str]:
    from . import engagement as E
    return E.player_of(E.major_of(gv, q))              # an active minor's units are its ally's (21.3)


def front(gv, a: Optional[str], b: Optional[str], sid: Optional[str]) -> bool:
    """6 and 7: in a Papal home space, the Papacy's ally (its powers, and the Papal units)
    and a power at war with the Papacy fight as if at war, whatever stands between them."""
    if sid not in HOMES or not a or not b:
        return False
    ally = _ally(gv)
    if not ally:
        return False
    side = lambda q: q == "papacy" or _player(gv, q) == ally
    foe = lambda q: q != "papacy" and _player(gv, q) not in (None, ally) and at_war_with_papacy(gv, _player(gv, q))
    return (side(a) and foe(b)) or (side(b) and foe(a))


def defends(gv, powers, sid: str, ctrl: Optional[str]) -> bool:
    """8: the Papal units in a Papal home space defend it as allies of the Papacy's ally,
    against a power at war with that ally."""
    from . import engagement as E
    ally = _ally(gv)
    return bool(sid in HOMES and ally and ctrl and _player(gv, ctrl) == ally
                and any(E.at_war(gv, p, ctrl) for p in powers))


def may_control(gv, player: Optional[str], sid: str) -> bool:
    """4 (and 8, 9): a Papal home space changes hands only to a power at war with the Papacy."""
    from . import borgia as BG
    if sid not in HOMES or BG.active(gv):
        return True
    return at_war_with_papacy(gv, player)


def joint_navy(gv, power: str, where: str) -> set:
    """10: the navies a power's squadrons count for in a Sea Zone: the Papacy's ally's
    and the Papacy's are one in the Tyrrhenian Sea and the Central Mediterranean."""
    ally = _ally(gv)
    if where not in JOINT_SEAS or not ally:
        return {power}
    if power == "papacy" or _player(gv, power) == ally:
        from . import minors as MN
        return {power, "papacy", MN.MAIN_POWER.get(ally, ally)}
    return {power}
