"""Imperial Elegy: the Ottoman Empire's Jihad markers (33.6, IE-012), official counters of its event holding box.

"When OT fights a battle in an OT home space, a Caucasus space, or a Great Game space they may discard a Jihad
marker to give their opponent a -1 modifier in that battle. Discard all Jihad markers at the end of a war." Three
come at the start of the Great War, two with the Home Card. The Ottoman player is asked with its combat cards
(responses.py, the window "battle"), as a card more. READINGS (docs/CASTLE_IE_PREGUNTAS_MESA.md): a land battle;
one marker a battle; the Ottomans fight it when they lead a side or have a unit in its force; the end of a war they
were in (the table's ruling, 31 Dec 2026)."""
import copy
from typing import List, Optional

from . import control as C
from . import sequence as SEQ
from . import sequence_db as DB

NID, IID, P = "jihad", -1, "ottoman"
TYPE, BOX = "ottoman_jihad", "pd.ottoman.events"
AT_WAR = 3


def _ms(game) -> list:
    return [m for m in (game.game_variables or {}).get("ie_markers") or [] if isinstance(m, dict)]


def held(ms: list) -> int:
    return sum(1 for m in ms if m.get("type") == TYPE and m.get("space") == BOX)


def here(ms: list, sid: str) -> bool:
    b = C.real()
    return any(sid in (b.fp.get(f) or ()) for f in ("caucasus", "great_game")) or C.Control(ms, b).is_home(P, sid)


def fights(game, side: str) -> bool:
    """The Ottomans in this side of the land battle under way: its lead, or a unit of theirs in its force."""
    from ... import deck_engine as de
    from ... import ie_tracks as T
    gv = game.game_variables or {}
    st, ms = gv.get("ie_battle") or {}, _ms(game)
    lead = st.get("attacker") if side == "att" else de._ie_battle_side_player(game, ms, st.get("main_defender"))
    return bool(st) and (lead == P or any(u.get("_power") == P for u in de._ie_force(T.board(), ms, st, side)))


def may(game, side: str) -> bool:
    st = (game.game_variables or {}).get("ie_battle") or {}
    ms = _ms(game)
    return bool(st) and held(ms) > 0 and NID not in (st.get("played") or []) and here(ms, st["dfn"]) and fights(game, side)


def entry(game, w: dict, p: str) -> List[dict]:
    """responses.entries: the marker among the combat cards."""
    if w["what"] != "battle" or p != P or not may(game, (w.get("data") or {}).get("side")):
        return []
    n = held(_ms(game))
    return [{"iid": IID, "nid": NID, "name": "Jihad", "cp": 0,
             "options": [{"id": "play", "label": f"Discard a Jihad marker (you have {n}): your opponent has -1 in this battle"}]}]


def asked(game, side: str, who: Optional[str]) -> List[str]:
    """deck_engine.ie_battle_cards: the powers asked on a side: its player, and the Ottomans with their markers."""
    from . import responses as R
    out = [who] if who else []
    if who != P and R.on(game) and may(game, side):
        out.append(P)
    return out


def play(db, game, w: dict, e: dict, uid, uname) -> None:
    from . import responses as R
    side = w["data"]["side"]
    foe = "def" if side == "att" else "att"

    def f(gv, st):
        ms = copy.deepcopy(gv.get("ie_markers") or [])
        ms.remove(next(m for m in ms if m.get("type") == TYPE and m.get("space") == BOX))
        gv["ie_markers"] = ms
        st.setdefault("played", []).append(NID)
        R._mod(st, foe, "Jihad", -1)
        return (f"The Ottoman Empire discards a Jihad marker: the {'attacker' if foe == 'att' else 'defender'} has -1 in this "
                "battle (33.6)")
    R._say(db, game, P, e, R._battle_state(db, game, "ie_battle", f), uid, uname)


def at_outbreak(v) -> List[str]:
    """events.Ev.do, the Great War's outbreak: three markers, as far as the counters go (4.2)."""
    if P not in v.players():
        return []
    n = 0
    while n < AT_WAR and v.left(TYPE) > 0:
        v.put(TYPE, BOX)
        n += 1
    return [f"The Ottoman Empire takes {n} Jihad marker{'s' if n != 1 else ''} at the start of the Great War (33.6)"] if n else []


def was_in(war: Optional[dict]) -> bool:
    """The Ottoman Empire fought this war: on a side, or a primary belligerent."""
    war = war or {}
    sides = [p for ps in (war.get("sides") or {}).values() for p in ps or []]
    return P in sides + list((war.get("primary") or {}).values()) + [war.get("attacker"), war.get("defender")]


def war_over(db, game, war: Optional[dict], uid, uname) -> None:
    """war_db: "Discard all Jihad markers at the end of a war", one the Ottomans were in (question 146)."""
    if not was_in(war) or not SEQ.auto(game.game_variables or {}, "events") or not held(_ms(game)):
        return
    from . import end_db as END
    END._save_markers(db, game, [m for m in _ms(game) if m.get("type") != TYPE])
    DB.log(db, game, uid, uname, "ie_event", {"faction": P, "nid": NID, "name": "Jihad",
                                               "text": "The war is over: the Ottoman Empire discards its Jihad markers (33.6)"})
