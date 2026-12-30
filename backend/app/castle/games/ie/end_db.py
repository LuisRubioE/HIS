"""Imperial Elegy: the End Phase of a game with the sequence on (end_steps.py) against
the database (phase IE-6). The engine calls:

  compute   deck_engine.ie_end_phase_steps, in place of end_phase.run;
  after     once the markers are saved: one journal line per step (ie_end_<kind>),
            Austria's Unstable Situation rolls (33.4), the choices opened (in the
            sequence's pending list: the top bar waits for whom they name);
  answer    the action "end_choice" (actions.py): one choice answered;
  defaults  the turn advance with a choice still open: its default, said so (P3);
  unstable  any stability loss of Austria-Hungary the server makes (33.4, N-3);
  metternich the end of turn 1's Diplomacy: Austria-Hungary's choice (33.4, B-7);
  zouaves   the start of a Prep Phase: the Zouaves rebuilt in Algeria (33.3, B-2).

Every function does nothing in a game without game_variables.ie_seq.
"""
import copy
from typing import List, Optional

from sqlalchemy.orm.attributes import flag_modified

from . import end_steps as ES
from . import stability as STAB
from . import sequence as SEQ
from . import sequence_db as DB


def _de():
    from ... import deck_engine
    return deck_engine


def _rng(db, game):
    from ...rng import rng_for
    return rng_for(db, game)


def _markers(game) -> list:
    gv = game.game_variables or {}
    return ES.copy_markers(gv.get("ie_markers") if isinstance(gv.get("ie_markers"), list) else [])


def _save_markers(db, game, markers: list, **more) -> None:
    gv = dict(game.game_variables or {})
    gv["ie_markers"] = markers
    gv.update(more)
    game.game_variables = gv
    flag_modified(game, "game_variables")
    db.flush()


def live(game) -> bool:
    """IE-6 runs in this game: the sequence on and its "end" switched on (SEQ.AUTO)."""
    return DB.on(game) and SEQ.auto(game.game_variables or {}, "end")


def choices(game) -> List[dict]:
    st = DB.get(game) or {}
    return [p for p in st.get("pending") or [] if p.get("what") == "choice"]


def waiting_for(game) -> List[str]:
    out = []
    for c in choices(game):
        if c.get("who") not in out:
            out.append(c.get("who"))
    return out


def _open(db, game, new: List[dict]) -> None:
    if not new:
        return
    st = copy.deepcopy(DB.get(game))
    st["pending"] = list(st.get("pending") or []) + new
    DB.save(db, game, st)


def _close(db, game, cid: str) -> None:
    st = copy.deepcopy(DB.get(game))
    st["pending"] = [p for p in st.get("pending") or [] if not (p.get("what") == "choice" and p.get("id") == cid)]
    DB.save(db, game, st)


# ── the End Phase ────────────────────────────────────────────────────────────

def compute(db, game, markers: list, board: dict, counts: dict, militarism: dict, bonus: dict, turn: int,
            extra=None) -> dict:
    rng = _rng(db, game)
    army = [p for p in SEQ.ORDER if SEQ.hand(game.game_variables, "end") and (militarism.get(p) or {}).get("kind") == "army"]
    from . import militarism as MIL
    limits = {p: MIL.limits(markers, p) for p in army}       # 20.1 comes before 20.5 and 20.6
    rep = ES.run(markers, board, counts, militarism, bonus, turn, game.game_variables or {},
                 lambda n, why: rng.die(int(n), why=why), extra=extra)
    rep["_seq"] = {k: rep.pop(k) for k in ("steps", "choices", "unstable", "flags")}
    rep["_seq"]["army"], rep["_seq"]["limits"] = army, limits
    return rep


def after(db, game, part: dict, uid, uname, turn: int) -> None:
    for s in part.get("steps") or []:
        DB.log(db, game, uid, uname, f"ie_end_{s['kind']}", s)
    if (part.get("flags") or {}).get("india_independent"):
        gv = dict(game.game_variables or {})
        gv["ie_india_independent"] = turn
        game.game_variables = gv
        flag_modified(game, "game_variables")
        db.flush()
    new = list(part.get("choices") or [])
    for u in part.get("unstable") or []:
        c = _unstable_roll(db, game, uid, uname, u.get("why") or "", turn)
        if c:
            new.append(c)
    if part.get("army"):                                     # 20.1: the army step, asked and made (militarism.py)
        from . import militarism as MIL
        new += MIL.ask(db, game, part["army"], uid, uname, turn, part.get("limits"))
    _open(db, game, new)


# ── 33.4 Unstable Situation (N-3) ────────────────────────────────────────────

def _au_player(game):
    return next((p for p in game.players if p.status == "confirmed" and p.faction == "austria"), None)


def _unstable_roll(db, game, uid, uname, why: str, turn: int) -> Optional[dict]:
    ms = _markers(game)
    die = _rng(db, game).die(why=f"IE 33.4 Unstable Situation: {why}" if why else "IE 33.4 Unstable Situation")
    r = STAB.unstable_roll(ms, die)
    text = (f"Unstable Situation (33.4): die {r['die']} + {r['drm']} (nationalities with rights) = {r['total']}: "
            + ("no effect" if r["ok"] else "Austria-Hungary discards a random card or takes a -1 card marker"))
    if r["ok"]:
        DB.log(db, game, uid, uname, "ie_end_stability", dict(r, power="austria", text=text))
        return None
    au = _au_player(game)
    cards = _discardable(db, game, au) if au else 0
    if not cards:
        STAB.take_card_marker(ms, "austria")
        _save_markers(db, game, ms)
        text += ": no card to discard, the -1 card marker"
        DB.log(db, game, uid, uname, "ie_end_stability", dict(r, power="austria", text=text, marker=True))
        return None
    DB.log(db, game, uid, uname, "ie_end_stability", dict(r, power="austria", text=text))
    return {"what": "choice", "id": f"t{turn}.unstable.{die}.{len(choices(game))}", "who": "austria",
            "kind": "unstable", "rule": "33.4",
            "msg": "Unstable Situation (33.4): discard a random card, or take a -1 card marker",
            "options": [{"id": "marker", "label": "Take a -1 card marker"},
                        {"id": "discard", "label": "Discard a random card"}],
            "pick": 1, "default": ["marker"], "data": {"power": "austria"}}


def _discardable(db, game, player) -> int:
    de = _de()
    return sum(1 for i in DB._hand(db, game, player)
               if i.deck_type == "main" and i.card is not None and not de._is_home(i.card))


def unstable(db, game, uid, uname, why: str) -> None:
    """33.4: Austria-Hungary just lost stability by a server action (not in the Great War)."""
    if not live(game) or (game.game_variables or {}).get("great_war"):
        return
    c = _unstable_roll(db, game, uid, uname, why, game.current_turn or 1)
    _open(db, game, [c] if c else [])


# ── answering ────────────────────────────────────────────────────────────────

def find(game, cid: Optional[str]) -> Optional[dict]:
    return next((c for c in choices(game) if c.get("id") == cid), None)


def problems(game, power: str, moderator: bool, args: dict) -> List[dict]:
    c = find(game, (args or {}).get("id"))
    if c is None:
        return [SEQ.problem("20.0", "order", "No such choice waits", hard=True)]
    if not moderator and c.get("who") != power:
        who = "the moderator" if c.get("who") == "moderator" else SEQ.label(c.get("who"))
        return [SEQ.problem(c.get("rule") or "", "order", f"This choice is {who}'s", hard=True)]
    if str(c.get("kind") or "").startswith("war_"):          # IE-5: a war's choice (war_db.py)
        from . import war_db as WDB
        return WDB.choice_problems(game, c, args or {})
    if str(c.get("kind") or "").startswith("gw_"):           # IE-7: a choice of the Great War (gw_db.py)
        from . import gw_db as GWDB
        return GWDB.choice_problems(game, c, args or {})
    if str(c.get("kind") or "").startswith("ev_"):           # a choice of a card's event (events.py)
        from sqlalchemy.orm import object_session
        from . import events as EV
        return EV.choice_problems(object_session(game), game, c, args or {})
    why = ES.problems(c, (args or {}).get("picks"))
    if why:
        return [SEQ.problem(c.get("rule") or "", "order", why, hard=True)]
    return []


def answer(db, game, cid: str, picks: List[str], uid, uname, by_default: bool = False, card=None) -> dict:
    out = _answer(db, game, cid, picks, uid, uname, by_default, card)
    from . import events as EV
    EV.nudge(db, game, uid, uname)          # an event that waited for this choice goes on
    return out


def _answer(db, game, cid: str, picks: List[str], uid, uname, by_default: bool = False, card=None) -> dict:
    c = find(game, cid)
    if c is None:
        raise ValueError("No such choice waits")
    if str(c.get("kind") or "").startswith("ev_"):           # a choice of a card's event (events.py)
        from . import events as EV
        return EV.answer(db, game, c, list(picks), card, uid, uname, by_default)
    if str(c.get("kind") or "").startswith("war_"):          # IE-5: a war's choice (war_db.py)
        from . import war_db as WDB
        return WDB.answer(db, game, c, list(picks), card, uid, uname, by_default)
    if str(c.get("kind") or "").startswith("gw_"):           # IE-7: a choice of the Great War (gw_db.py)
        from . import gw_db as GWDB
        return GWDB.answer(db, game, c, list(picks), uid, uname, by_default)
    if str(c.get("kind") or "").startswith("nat_"):          # a national characteristic's (national.py)
        from . import national as NAT
        return NAT.answer(db, game, c, list(picks), uid, uname, by_default)
    ms = _markers(game)
    if c.get("kind") == "army_step":                         # 20.1
        from . import militarism as MIL
        out = {"text": MIL.answer(db, game, c, picks[0])}
    else:
        out = ES.answer(ms, c, picks)
        _save_markers(db, game, ms)
    text = out["text"]
    if out.get("discard"):
        au = _au_player(game)
        try:
            _de().random_discard_from_hand(db, game, au, "main", uid, uname)       # its own journal line
        except ValueError:
            STAB.take_card_marker(ms, "austria")
            _save_markers(db, game, ms)
            text = "Austria-Hungary has no card to discard: a -1 card marker (33.4 Unstable Situation)"
    _close(db, game, cid)
    if by_default:
        text += " [by default at the turn advance]"
    DB.log(db, game, uid, uname, "ie_end_choice", {"id": cid, "kind": c.get("kind"), "who": c.get("who"),
                                                   "picks": list(picks), "text": text, "default": by_default})
    if str(cid).startswith("war"):                           # IE-5: a displacement at a war's peace
        from . import war_db as WDB
        WDB.advance(db, game, uid, uname)
    return {"text": text}


def defaults(db, game, uid, uname) -> int:
    """The turn advance with choices still open (P3): each takes its default."""
    from . import events as EV
    if not live(game) and not EV.waiting(game):
        return 0
    n = 0
    while n < 300:                      # (an event's answer may ask the next one)
        # a war's choices go with the war (cleared at the turn's boundary)
        c = next((c for c in choices(game) if not str(c.get("id") or "").startswith("war")), None)
        if c is None:
            break
        answer(db, game, c["id"], list(c.get("default") or []), uid, uname, by_default=True)
        n += 1
    EV.clear(db, game)
    from . import responses as R
    R.drop(db, game)
    return n


# ── B-7 Metternich's Legacy, B-2 the Zouaves ─────────────────────────────────

def metternich(db, game, st: dict, uid, uname) -> dict:
    """The end of turn 1's Diplomacy (33.4): Austria-Hungary allies with two minor powers
    of its choice that hold no opponent's diplomacy marker. Returns the sequence's state
    with the choice in it (sequence_db.sync saves it)."""
    gv = game.game_variables or {}
    if not SEQ.auto(gv, "end") or (game.current_turn or 1) != 1 or gv.get("ie_metternich") or not _au_player(game) \
            or not (gv.get("ie_board") and isinstance(gv.get("ie_markers"), list)):
        return st
    opts = ES.metternich_options(gv["ie_markers"])
    g = dict(gv)
    g["ie_metternich"] = 1
    game.game_variables = g
    flag_modified(game, "game_variables")
    if len(opts) < 2:
        DB.log(db, game, uid, uname, "ie_end_metternich", {"text": "Metternich's Legacy (33.4): fewer than two minor "
                                                                    "powers without an opponent's diplomacy marker"})
        if not opts:
            return st
    st = copy.deepcopy(st)
    st["pending"] = list(st.get("pending") or []) + [{
        "what": "choice", "id": "t1.metternich", "who": "austria", "kind": "metternich", "rule": "33.4",
        "msg": "Metternich's Legacy (33.4): ally with two minor powers that hold no opponent's diplomacy marker",
        "options": opts, "pick": min(2, len(opts)), "default": [o["id"] for o in opts[:2]], "data": {},
        "blocking": False}]
    return st


def zouaves(db, game, uid, uname) -> None:
    """33.3: the Zouaves rebuilt for free in Algeria at the start of any Prep Phase, while
    Algeria is French (READING: its colours or France's control marker, a pacification
    marker there or not; they are rebuilt when not on the map)."""
    gv = game.game_variables or {}
    if not SEQ.auto(gv, "end") or not (gv.get("ie_board") and isinstance(gv.get("ie_markers"), list)) \
            or gv.get("great_war"):
        return
    from .control import Control
    ms = _markers(game)
    ctl = Control(ms)
    on_map = [m for m in ms if m.get("type") == "france_zouave" and (m.get("space") in ctl.board.spaces
                                                                     or m.get("space") in ctl.board.seas)]
    if on_map or ctl.owner("algeria") != "france":
        return
    m = next((x for x in ms if x.get("type") == "france_zouave"), None)
    if m is None:
        m = {"kind": "piece", "type": "france_zouave"}
        ms.append(m)
    m["space"] = "algeria"
    m.pop("face", None)
    _save_markers(db, game, ms)
    DB.log(db, game, uid, uname, "ie_prep_zouaves", {"text": "The Zouaves rebuilt in Algeria (33.3)"})
