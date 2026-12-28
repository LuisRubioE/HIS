"""TM: decisions taken ahead of one's turn (the owner's request, 26 Dec 2026).

Like the pass decided ahead (deck_engine.tm_pass), a player may say beforehand what he
will do in the segments played one player after another, so that the table does not stop
at him: his declarations of war or, most often, that he makes none ("war", 9.4), his
Naval Escort ("naval", 10), his Troop Deployment ("troops", 10); and, while the others
finish the turn, where his new units of the Winter go ("winter", 18.6).

Only within the phase itself (the owner, 27 Dec 2026): the wars once the declarations have
begun, the Spring once its Headline Events are resolved, the Winter's units during that Winter.
Before, nothing is offered and the server refuses it; a plan a saved game still holds from
before (without "own") is never carried out: its player is asked, and told.

Kept in game_variables.tm_plans {faction: {what: {"turn", ...}}}: private to its player
(no journal line, not in the public API, not undone), who may cancel it until then. After
every write (castle/derived.py) CASTLE carries out those whose moment has come, through the
same rules as if he had done it himself. One that is no longer possible, or whose ground
has changed (a new war of his, a different price, the Plague where his troops leave),
is dropped and he is asked: he sees why, nobody else.

Here too: a player with nothing to choose in 18.6 (one place for each new unit) is not asked.
"""
import logging
from typing import Optional

from . import deck_engine as de
from . import tm_diplomacy, tm_spring

logger = logging.getLogger(__name__)

KEY = "tm_plans"
WHATS = ("war", "naval", "troops", "winter")
PLAYERS = ("muslim", "portugal", "spain", "france")


def _turn(game) -> int:
    return game.current_turn or 1


_EARLY = "it was decided before its phase began, and a decision ahead is now made only within its own phase"


def of(game, faction: str) -> dict:
    """The player's own plans of this turn, and those dropped: {what: {...}}."""
    mine = ((game.game_variables or {}).get(KEY) or {}).get(faction) or {}
    return {w: p if p.get("own") or p.get("dropped") is not None else {"turn": p["turn"], "dropped": _EARLY}
            for w, p in mine.items() if isinstance(p, dict) and p.get("turn") == _turn(game)}


def _put(db, game, faction: str, what: str, plan: Optional[dict]) -> None:
    gv = dict(game.game_variables or {})
    turn = _turn(game)
    out = {f: {w: p for w, p in (ps or {}).items() if isinstance(p, dict) and p.get("turn") == turn}
           for f, ps in (gv.get(KEY) or {}).items()}
    mine = dict(out.get(faction) or {})
    mine.pop(what, None)
    if plan is not None:
        mine[what] = dict(plan, turn=turn, own=True)
    out[faction] = mine
    gv[KEY] = {f: ps for f, ps in out.items() if ps}
    de._tm_save_gv(db, game, gv)


def drop(db, game, faction: str, what: str, why: str) -> None:
    """The notice, to its player alone, that what he had decided could not be done ("pass": deck_engine.tm_run_pass_plans)."""
    _put(db, game, faction, what, {"dropped": why})


def cancel(db, game, faction: str, what: str) -> bool:
    """Take back a plan (or the notice of one dropped)."""
    if what not in of(game, faction):
        return False
    _put(db, game, faction, what, None)
    return True


# ── deciding ─────────────────────────────────────────────────────────────────

def _wars(game, faction: str) -> list:
    """The powers at war with one of the player's powers now ("a|b")."""
    from .games.tm import diplomacy as D
    gv = game.game_variables or {}
    return sorted(f"{a}|{b}" for a in D.powers_of(gv, faction) for b in D.MAJORS + D.MINORS
                  if a != b and D.relation(gv, a, b) == "war")


def _plagued(game) -> set:
    return {m.get("space") for m in (game.game_variables or {}).get("tm_markers") or []
            if isinstance(m, dict) and m.get("kind") == "status" and m.get("type") == "plague"}


def decide(db, game, faction: str, what: str, data: dict, uid=None, uname="") -> dict:
    """Keep a player's decision for when its moment comes; ValueError if it could not be made
    as things stand. {"result": "planned" | "done" | "dropped"} ("done": its moment was now)."""
    if faction not in PLAYERS or what not in WHATS:
        raise ValueError("Nothing of that kind can be decided ahead")
    none = bool(data.get("none"))
    if what == "war":
        if not tm_diplomacy.ahead(db, game, faction):
            raise ValueError("Wars are decided ahead only while the others declare theirs, and once (9.4)")
        plan = {"none": True, "wars": _wars(game, faction)}
        if not none:
            total = tm_diplomacy.check(db, game, faction, data.get("decls") or [], data.get("pay_ids") or [])
            plan = {"decls": data["decls"], "pay": list(data.get("pay_ids") or []), "total": total, "wars": plan["wars"]}
    elif what in ("naval", "troops"):
        if what not in tm_spring.ahead_parts(db, game, faction):
            raise ValueError("That part of your Spring Phase is not to be decided now: only once the Headline Events are resolved, before your turn (10)")
        if none:
            plan = {"none": True}
        elif what == "naval":
            plan = {"frm": data.get("frm"), "to": data.get("to")}
            tm_spring.check_naval(db, game, faction, plan["frm"], plan["to"])
        else:
            plans = data.get("plans") or []
            tm_spring.check_troops(db, game, faction, plans)
            if all(p.get("skip") for p in plans):
                plan = {"none": True}
            else:
                plan = {"plans": plans, "plague": sorted(_plagued(game))}
    else:
        if not winter_open(db, game, faction):
            raise ValueError("The new units of the Winter (18.6) are decided during that Winter, once")
        # every power with a place now, and no other: one that has a place later is asked for then (_winter)
        picks = de.tm_replacements_check(game, faction, data.get("picks") or {})
        plan = {"picks": {pw: x or {"space": None} for pw, x in picks.items()}}
    _put(db, game, faction, what, plan)
    run(db, game)
    left = of(game, faction).get(what)
    return {"result": "done" if not left else "dropped" if left.get("dropped") is not None else "planned"}


def offered(db, game, faction: str) -> list:
    """What the player may decide ahead now and has not: the top of his page offers it."""
    out = (["war"] if tm_diplomacy.ahead(db, game, faction) else []) + tm_spring.ahead_parts(db, game, faction)
    return [w for w in out if not _live(game, faction, w)]


def winter_open(db, game, faction: str) -> bool:
    """May the player say now where his new units go (18.6)? During this turn's Winter."""
    return (game.game_variables or {}).get("tm_winter_started_turn") == _turn(game) and faction in de.tm_replacements_pending(game)


# ── carrying out ─────────────────────────────────────────────────────────────

def _seat(game, faction: str):
    return next((p for p in game.players if p.faction == faction and p.status == "confirmed"), None)


def _live(game, faction: str, what: str) -> Optional[dict]:
    p = of(game, faction).get(what)
    return None if not p or p.get("dropped") is not None else p


def _take(db, game, faction: str, what: str, act) -> bool:
    """Carry one out; False (and the player is told why) when it is not possible any more."""
    plan = _live(game, faction, what)
    seat = _seat(game, faction)
    _put(db, game, faction, what, None)
    try:
        with db.begin_nested():
            act(plan, seat.user_id if seat else None, f"{faction} (planned)")
        return True
    except ValueError as exc:
        db.expire(game)
        _put(db, game, faction, what, {"dropped": str(exc)})
        return False


def _war(db, game) -> bool:
    if not any(_live(game, f, "war") for f in PLAYERS):
        return False
    st = tm_diplomacy.state(db, game)
    w = (st or {}).get("war") or {}
    if not st or st.get("stage") != "war" or w.get("step") != "declare" or w.get("idx", 0) >= len(w.get("order") or []):
        return False
    f = w["order"][w["idx"]]
    if not _live(game, f, "war"):
        return False

    def act(plan, uid, uname):
        new = [x for x in _wars(game, f) if x not in (plan.get("wars") or [])]
        if new:
            raise ValueError("a war of yours has begun since then")
        if not plan.get("none") and tm_diplomacy.check(db, game, f, plan["decls"], plan["pay"]) != plan["total"]:
            raise ValueError("the declarations cost a different number of CP now")
        tm_diplomacy.declare(db, game, f, plan.get("decls") or [], plan.get("pay") or [], uid, uname)
    return _take(db, game, f, "war", act)


def _spring(db, game) -> bool:
    if not tm_spring.active(game):
        return False
    st = tm_spring.state(game)
    f, what = tm_spring.current(st), st.get("stage")
    if not f or st.get("plague") or not _live(game, f, what):
        return False

    def act(plan, uid, uname):
        if what == "naval":
            return tm_spring.naval_move(db, game, f, plan.get("frm"), plan.get("to"), uid, uname)
        todo = tm_spring.powers_to_deploy(game, f)
        if plan.get("none"):
            plans = [{"power": p, "skip": True} for p in todo]
        else:
            # a power that has left the game needs no answer; one that was to move does
            plans = [p for p in plan["plans"] if p.get("power") in todo or not p.get("skip")]
            if any(not p.get("skip") and p.get("origin") in _plagued(game) - set(plan.get("plague") or []) for p in plans):
                raise ValueError("the Plague has reached the key your troops were to leave (13.1)")
        tm_spring.deploy_all(db, game, f, plans, uid, uname)
    return _take(db, game, f, what, act)


def _units(db, game, faction: str, picks: dict, uid, uname) -> None:
    """The new units decided ahead (18.6); not when a power of his that had no place then has one now:
    each power adds its unit, so the player is asked."""
    late = [pw for pw in de.tm_replacement_options(game).get(faction, {}) if pw not in picks]
    if late:
        names = de._tm_board_def()["powers"]
        raise ValueError(f"there is a place now for the new unit of {', '.join((names.get(p) or {}).get('name', p) for p in late)} (18.6)")
    de.tm_replacements_submit(db, game, faction, picks, uid, uname)


def _winter(db, game) -> bool:
    gv = game.game_variables or {}
    if gv.get("tm_winter_started_turn") != _turn(game) or de._tm_winter_event_open(gv):
        return False
    enforced = (gv.get("tm_rules") or {}).get("enforce", True) is not False
    for f in de.tm_replacements_pending(game):
        planned = _live(game, f, "winter")
        only = de.tm_replacements_forced(game, f) if enforced else None
        if (not planned and only is None) or de.tm_replacements_too_soon(game, f):
            continue
        if not planned:
            seat = _seat(game, f)
            de.tm_replacements_submit(db, game, f, only, seat.user_id if seat else None, "CASTLE")
            return True
        if _take(db, game, f, "winter", lambda plan, uid, uname: _units(db, game, f, plan["picks"], uid, uname)):
            return True
    return False


def run(db, game) -> int:
    """After every write: what was decided ahead and whose moment has come, one after
    the other. How many were carried out. Never blocks the game."""
    if game.game_type_code != "tm" or game.status != "active":
        return 0
    from .games.tm.events import surrender_hold
    from .games.tm.open_questions import held
    n = 0
    try:
        for _ in range(16):
            if surrender_hold(game.game_variables or {}):
                break
            wait = held(game.game_variables or {}, _turn(game))       # a battle at sea, an answer: first (9.4)
            if not (not wait and (_war(db, game) or _spring(db, game)) or _winter(db, game)):
                break
            n += 1
    except Exception:   # noqa: BLE001
        logger.exception("CASTLE: decisions taken ahead not carried out (game %s)", game.id)
    return n
