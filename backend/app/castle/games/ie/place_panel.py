"""Imperial Elegy: the map's place panel in one answer (docs/CASTLE_IE_REGLAS_DISENO.md,
section 10, as TM's map-first panel). A click on a space, a naval box or a box of the
boards asks once, and the panel shows every action of the acting power there, grouped,
each with its cost and, when it cannot be taken, why not.

This module decides nothing: it only gathers the answers each part already gives, from its
own module and with its own validator (P1), exactly as their own routes give them:

  move       move.place_info       (GET /ie/move/place: the units, the modes, the pacification)
  build      actions.place_options (GET /ie/place-options: IE-2a, the builds)
  influence  actions.place_menu    (GET /ie/place/menu: IE-2b, influence, diplomacy, MPIT...)

Those routes stay, for the impulse menu, the tests and anything else that reads one part.
Reading only: nothing is written, nothing is rolled."""
from . import actions as IEA
from . import move as MOVE

PARTS = ("move", "build", "influence")


def panel(c, place: str) -> dict:
    out = {"on": True, "power": c.power, "place": place,
           "move": MOVE.place_info(c, place),
           "build": IEA.place_options(c, place),
           "influence": IEA.place_menu(c, place)}
    # the CP left in the power's impulse (None: not its impulse), the same in every part
    out["left"] = next((out[k].get("left") for k in PARTS if out[k].get("on") and out[k].get("left") is not None), None)
    from . import war_loose as LOOSE       # whether the free battle buttons can be used here (12.16, 15.2.6)
    out["free_battle"] = LOOSE.free_battles(c, place)
    return out
