"""Imperial Elegy: the response and combat cards (9.1.2, 9.1.3), asked for at their moment.

A WINDOW opens where the rules let a card answer something (a stability loss, a pacification roll, the crisis,
a war declared, its alliance step, its maneuver, a battle, another power's impulse) and only the powers that may
answer are asked, one form each, in private. What waits behind it goes on by itself once all have answered:

  - an event of events.py (Ev.window): its next run finds the window closed;
  - an action held back (hold): the pacification or the crisis roll the player ordered is done then;
  - the war's next step (war_db.advance), or the battle's (deck_engine, naval_db).

PRIVATE: gv["ie_resp"] never leaves the server (game_types.private_gv_keys). The table reads that possible
responses are awaited, never from whom nor for what. Each player sets how it is asked: "ask" (when it holds a
card for the moment; the default), "always" (at every such moment, so a pause says nothing about its hand) and
"never" (only the cards it plays by itself).

  {"n": last id, "set": {power: {"mode", "never": [nid], "turn": {nid: turn}}},
   "win": [{"id", "what", "data", "left": [powers still to answer], "then": what goes on}],
   "done": {id: {"played": [...], ...}}, "start": the impulse already asked about, "seen": {power: stability}}

One combat card a side and battle (18.1). The combat cards are played after both sides have declared support and their elite units, the attacker first
(18.1, step 2d); a side with no player plays none. READINGS: docs/CASTLE_IE_PREGUNTAS_MESA.md."""
import copy
from typing import Dict, List, Optional, Tuple

from sqlalchemy.orm.attributes import flag_modified

from ... import models as cm
from . import cards as CARDS
from . import control as C
from . import effects as EFF
from . import sequence as SEQ
from . import sequence_db as DB
from .control import PLAYERS

KEY = "ie_resp"
FEATURE = "responses"
MODES = ("ask", "always", "never")
WATCHED = ("france", "russia")          # whose stability losses a card answers
AT_START = {"germany": ("IE-041",), "ottoman": ("IE-054",), "france": ("IE-098",)}
GO = "ie_resp_go"                       # db.info: the action held back is being done
PLAYING = "ie_resp_play"                # db.info: the card is played as a response (sequence_db.classify, events.played)

# the moments: {what: the cards that answer it}
CARDS_AT = {
    "stability": ("IE-044", "IE-089", "IE-109"),
    "crisis": ("IE-067",),
    "pacify": ("IE-065",),
    "impulse": ("IE-041", "IE-054", "IE-098"),         # the start of a power's impulse, a war's included
    "war_declared": ("IE-004",),
    "war_alliance": ("IE-064",),
    "war_maneuver": ("IE-023", "IE-024", "IE-063"),
    "war_victory": ("IE-044",),
    "naval": ("IE-061", "IE-066"),
    "battle": ("IE-043", "IE-058", "IE-059", "IE-060", "IE-062", "IE-303", "IE-304"),
    "reroll": ("IE-305",),
    "retreat": ("IE-306",),
}
GW_CARDS = ("IE-303", "IE-304", "IE-305", "IE-306")
GW_MOMENTS = ("reroll", "retreat")                     # and "battle": the Great War's cards, never the main deck's
NOT_A_NORMAL_EVENT = ("IE-023", "IE-024", "IE-043", "IE-044", "IE-054", "IE-058", "IE-059", "IE-060", "IE-061", "IE-062",
                      "IE-063", "IE-064", "IE-066", "IE-089", "IE-098", "IE-109", "IE-303", "IE-304", "IE-306")


def _de():
    from ... import deck_engine
    return deck_engine


def on(game) -> bool:
    """The windows open in this game: its switch, and the events' engine (or the Great War's own sequence)."""
    from . import events as EV
    from . import gw_db as GW
    gv = (game.game_variables or {}) if game is not None else {}
    return SEQ.auto(gv, FEATURE) and (EV.live(game) or (bool(gv.get("great_war")) and GW.on(game)))


# ── the state ────────────────────────────────────────────────────────────────

def _state(game) -> dict:
    st = (game.game_variables or {}).get(KEY)
    out = copy.deepcopy(st) if isinstance(st, dict) else {}
    for k, v in (("n", 0), ("set", {}), ("win", []), ("done", {})):
        out.setdefault(k, v)
    return out


def _put(db, game, st: dict) -> None:
    gv = dict(game.game_variables or {})
    gv[KEY] = st
    game.game_variables = gv
    flag_modified(game, "game_variables")
    db.flush()


def windows(game) -> List[dict]:
    return list(((game.game_variables or {}).get(KEY) or {}).get("win") or []) if game is not None else []


def settings(game, p: str) -> dict:
    s = ((((game.game_variables or {}).get(KEY) or {}).get("set") or {}).get(p) or {})
    return {"mode": s.get("mode") if s.get("mode") in MODES else "ask", "never": list(s.get("never") or []),
            "turn": dict(s.get("turn") or {})}


def _seats(game) -> List[str]:
    seated = {x.faction for x in game.players if x.status == "confirmed"}
    return [p for p in PLAYERS if p in seated]


def _seat(game, p: str):
    return next((x for x in game.players if x.status == "confirmed" and x.faction == p), None)


def _hand(db, game, p: str) -> list:
    pl = _seat(game, p)
    if pl is None:
        return []
    return [i for i in db.query(cm.CastleGameCardInstance).filter(
        cm.CastleGameCardInstance.game_id == game.id, cm.CastleGameCardInstance.held_by_player_id == pl.id,
        cm.CastleGameCardInstance.state == "in_hand").order_by(cm.CastleGameCardInstance.id) if i.card is not None]


# ── who holds what for the moment ────────────────────────────────────────────

def _board(game):
    ms = [m for m in (game.game_variables or {}).get("ie_markers") or [] if isinstance(m, dict)]
    return C.Control(ms, C.real())


def _gw(game) -> bool:
    return bool((game.game_variables or {}).get("great_war"))


def _sname(sid) -> str:
    b = C.real()
    return (b.spaces.get(sid) or b.seas.get(sid) or {}).get("name") or str(sid or "?")


def _one(v: str, label: str) -> List[dict]:
    return [{"id": v, "label": label}]


def _battle(game) -> dict:
    return (game.game_variables or {}).get("ie_battle") or {}


def options(db, game, w: dict, p: str, nid: str) -> List[dict]:
    """The ways the card may be played at this moment by p: [{"id", "label"}]; none, it may not."""
    d, gv, what = w.get("data") or {}, game.game_variables or {}, w["what"]
    turn = game.current_turn or 1
    if nid == "IE-044":
        lost = d.get("power") == "france" if what == "stability" else True
        return _one("play", "France loses 1 stability; draw a replacement card") if lost else []
    if nid == "IE-089":
        return _one("play", "Russia gains 1 stability; draw a card") if d.get("power") == "russia" else []
    if nid == "IE-109":
        return _one("play", "Russia loses 1 stability or discards a random card; draw a card") if d.get("power") == "russia" else []
    if nid == "IE-067":
        return _one("play", "+2 to the crisis roll") if d.get("group") != "impulsive_ruler" else []
    if nid == "IE-065":
        v = _pacification(game, d.get("space"))
        return _one("play", f"The pacification marker in {_sname(d.get('space'))} goes from {v} to {v - 1}; draw a card") if v else []
    if nid in ("IE-041", "IE-054", "IE-098"):
        who = d.get("power")
        if nid not in AT_START.get(who, ()) or _gw(game) or (who == p and nid != "IE-041"):
            return []
        if nid == "IE-054" and _played(db, game, YOUNG_TURKS):
            return []
        return _one("play", {"IE-041": "Germany: +1 in every land battle it attacks in, for the rest of the turn",
                             "IE-054": "The Ottoman Empire flips two full-strength armies to reduced; draw a card",
                             "IE-098": "France: -1 in land battles for the rest of the turn; draw a card"}[nid])
    war = (DB.get(game) or {}).get("war") or {}
    if nid == "IE-004":
        return _one("play", "+1 stability; if the defender agrees, you become its primary belligerent with this card's CP") \
            if (war.get("cards") or {}).get(war.get("attacker"), {}).get("nid") != "IE-001" else []
    if nid == "IE-064":
        return [{"id": m, "label": f"{_power(m)} leaves {_power(q)} and becomes your ally"} for m, q in _turncoats(game, war, p)]
    if nid in ("IE-023", "IE-024"):
        return _one("play", "+1 in every land battle of this war with your armies in the main force") if not _gw(game) else []
    if nid == "IE-063":
        return _one("play", "You move first in this war's Maneuver Step, with a free deployment and one more reserve army "
                            "in each") if not _gw(game) else []
    if nid == "IE-061":
        return _one("play", "+2 in this naval battle and no mines; draw a card at its end") \
            if p in d.get("sides", ()) and not EFF.active(gv, "dreadnought") else []
    if nid == "IE-066":
        return [{"id": "mines", "label": "The defender rolls for no mines in this battle; draw a card at its end"},
                {"id": "att", "label": "The attacker has +1 in this battle; draw a card at its end"},
                {"id": "def", "label": "The defender has +1 in this battle; draw a card at its end"}]
    if what in ("battle", "reroll", "retreat"):
        return _battle_options(db, game, w, p, nid, turn)
    return []


YOUNG_TURKS = "IE-106"


def _power(p) -> str:
    from .war import pname
    return pname(C.real(), p)


def _played(db, game, nid: str) -> bool:
    """The card left the hands for its event earlier in the game: it is out of the game, or its line is in the journal."""
    return db.query(cm.CastleActionLog.id).join(
        cm.CastleGameCardInstance, cm.CastleGameCardInstance.id == cm.CastleActionLog.card_instance_id).join(
        cm.CastleCard, cm.CastleCard.id == cm.CastleGameCardInstance.card_id).filter(
        cm.CastleActionLog.game_id == game.id, cm.CastleCard.card_natural_id == nid,
        cm.CastleActionLog.action_type.in_(("play_event", "forced_card_played", "ie_seq_mandatory_discarded"))).first() is not None


def _pacification(game, sid) -> int:
    from . import move as MOVE
    b = C.real()
    m = next((m for m in (game.game_variables or {}).get("ie_markers") or [] if isinstance(m, dict)
              and m.get("space") == sid and b.group(m) == "pacification"), None)
    return MOVE._pac_value(m) if m is not None else 0


def _turncoats(game, war: dict, p: str) -> List[Tuple[str, str]]:
    """IE-064: the minor powers allied with an enemy player of the war (the one attacked is no target)."""
    from . import war as WAR
    from .relations import relations
    mine = WAR.side_of(war, p)
    if mine is None:
        return []
    rel = relations(dict(game.game_variables or {}))
    enemy = set((war.get("sides") or {}).get(WAR.other(mine)) or [])
    fighting = enemy | set((war.get("sides") or {}).get(mine) or [])
    return sorted((m, q) for m, q in rel.allies.items() if q in enemy and q in PLAYERS and m not in fighting and m != "csa"
                  and m != war.get("second"))


def _battle_options(db, game, w: dict, p: str, nid: str, turn: int) -> List[dict]:
    from . import battle as B
    from ... import ie_tracks as T
    st, gv = _battle(game), game.game_variables or {}
    if w["what"] == "reroll":
        if (gv.get("ie_naval") or {}).get("roll"):
            st = gv["ie_naval"]
        ds = (st.get("roll") or {}).get("dice") or {}
        return [{"id": s, "label": f"The {'attacker' if s == 'att' else 'defender'} rolls its die again (it was a {ds[s]})"}
                for s in ("att", "def") if ds.get(s) is not None]
    if w["what"] == "retreat":
        return _one("play", "The losing units do not retreat and remain in the space")
    side = (w.get("data") or {}).get("side")
    if not st or side is None:
        return []
    ms, board = [m for m in gv.get("ie_markers") or [] if isinstance(m, dict)], T.board()
    if nid == "IE-043":
        e = ((st.get("decl") or {}).get("att") or {}).get("elite")
        if p != "germany" or side != "att" or (board["pieces"].get(e) or {}).get("group") != "ec":
            return []
        return _one("play", "Your Elite Corps gives 1 more in this battle; draw a card at its end")
    if nid == "IE-058":
        lv = B.fort_level(ms, st["dfn"]) if side == "att" and (st["att"] != st["dfn"] or st.get("inside")) else 0
        return _one("play", f"The fort in {_sname(st['dfn'])} loses two levels (it is level {lv}); draw a card at its end") if lv else []
    if nid == "IE-059":
        if side != "att":
            return []
        out, seen = [], set()
        for u in _de()._ie_force(board, ms, st, "def"):
            k = f"{u['type']}:{int(u.get('face') or 0)}"
            if u["_group"] == "army" and k not in seen:
                seen.add(k)
                name = (board["pieces"].get(u["type"]) or {}).get("name") or u["type"]
                out.append({"id": k, "label": f"A step loss on {name} ({'eliminated' if int(u.get('face') or 0) else 'reduced'}); "
                                              "draw a card at the end"})
        return out
    if nid == "IE-060":
        return _one("play", "Your opponent has -1 in this battle; draw a card at its end")
    if nid == "IE-062":
        return [{"id": x["space"], "label": f"{_sname(x['space'])} gives no support in this battle; draw a card at its end"}
                for s in ("att", "def") for x in ((st.get("decl") or {}).get(s) or {}).get("support") or []]
    if nid in ("IE-303", "IE-304"):
        if not _gw(game):
            return []
        out = _one("two", "+2 in this battle; the card goes face down in front of your opponent")
        if side == "att" and _gw_turn(gv) >= 3:
            out.append({"id": "trench", "label": "+2 and the trenches have no effect in this battle; the card goes face down in "
                                                 "front of your opponent"})
        return out
    return []


def _gw_turn(gv: dict) -> int:
    from . import war_left as WL
    return int(WL._war_turn(gv) or 0)


def entries(db, game, w: dict, p: str) -> List[dict]:
    """The cards p may play in this window: [{"iid", "nid", "name", "cp", "options", "from"?}]. Private."""
    from . import jihad as JIHAD
    d = w.get("data") or {}
    out = []
    if w["what"] == "battle" and (_battle(game).get("combat") or {}).get(d.get("side")):
        return JIHAD.entry(game, w, p)                   # 18.1: "Each side may play one combat card"
    for i in _hand(db, game, p) if p == d.get("lead", p) else []:       # a co-belligerent has its Jihad markers only
        nid = i.card.card_natural_id
        if nid not in CARDS_AT.get(w["what"], ()) or not (nid in GW_CARDS or CARDS.may_play(CARDS.get(nid), p)):
            continue
        ops = options(db, game, w, p, nid)
        if ops:
            out.append({"iid": i.id, "nid": nid, "name": i.card.name, "cp": int(i.card.ops_value or 0), "options": ops})
    if w["what"] == "battle" and p == "germany" and "IE-043" not in [x["nid"] for x in out] + (_battle(game).get("played") or []):
        i = _in_discard(db, game, "IE-043")             # "may play this card from the discard pile by discarding a card"
        if i is not None and options(db, game, w, p, "IE-043"):
            de = _de()
            pay = [x for x in _hand(db, game, p) if (x.card.deck_type or "main") == "main" and not de._is_home(x.card)
                   and not de._is_mandatory(x.card)]
            if pay:
                out.append({"iid": i.id, "nid": "IE-043", "name": i.card.name, "cp": int(i.card.ops_value or 0), "from": "discard",
                            "options": [{"id": f"pay:{x.id}", "label": f"From the discard pile, discarding {x.card.name}: your Elite "
                                                                       "Corps gives 1 more in this battle"} for x in pay]})
    return out + JIHAD.entry(game, w, p)


def _in_discard(db, game, nid: str):
    return db.query(cm.CastleGameCardInstance).join(cm.CastleCard).filter(
        cm.CastleGameCardInstance.game_id == game.id, cm.CastleGameCardInstance.state == "discarded",
        cm.CastleCard.card_natural_id == nid).first()


# ── opening ──────────────────────────────────────────────────────────────────

def _eligible(game, what: str, data: dict) -> List[str]:
    """Who may answer this moment at all, whatever it holds (what "always" goes by)."""
    seats = _seats(game)
    war = (DB.get(game) or {}).get("war") or {}
    if data.get("only"):
        return [p for p in seats if p in data["only"]]
    if what == "war_declared":
        return ["uk"] if "uk" in seats and "uk" not in sum((war.get("sides") or {}).values(), []) else []
    if what in ("war_alliance", "war_maneuver"):
        return [p for p in seats if p in sum((war.get("sides") or {}).values(), [])]
    return seats


def offer(db, game, what: str, data: dict, uid, uname, then: Optional[dict] = None) -> Optional[int]:
    """Opens the window, if anybody is to be asked: its id, or None. The moments no card answers (a stability loss of
    another power) open none."""
    if not on(game) or what not in CARDS_AT:
        return None
    if _gw(game) != (what in GW_MOMENTS or (what == "battle" and _gw(game))):
        return None
    if what == "stability":
        _look(db, game)
        if data.get("power") not in WATCHED or int(data.get("lost") or 0) <= 0:
            return None
    st = _state(game)
    turn = game.current_turn or 1
    w = {"id": int(st["n"]) + 1, "what": what, "data": dict(data), "left": [], "then": then, "turn": turn}
    for p in _eligible(game, what, data):
        s = settings(game, p)
        if s["mode"] == "never":
            continue
        quiet = set(s["never"]) | {n for n, t in s["turn"].items() if t == turn}
        if s["mode"] == "always" or any(e["nid"] not in quiet for e in entries(db, game, w, p)):
            w["left"].append(p)
    if not w["left"]:
        return None
    st["n"] = w["id"]
    st["win"].append(w)
    _put(db, game, st)
    return w["id"]


def result(game, wid: int) -> Optional[dict]:
    """What came of a window: None while it is open."""
    if any(w["id"] == wid for w in windows(game)):
        return None
    return dict((((game.game_variables or {}).get(KEY) or {}).get("done") or {}).get(str(wid)) or {})


def _look(db, game) -> None:
    """The stability the windows have been told of (tick asks for what fell since)."""
    st = _state(game)
    now = _stability(game)
    if st.get("seen") != now:
        st["seen"] = now
        _put(db, game, st)


def _stability(game) -> Dict[str, int]:
    from . import stability as STAB
    ms = [m for m in (game.game_variables or {}).get("ie_markers") or [] if isinstance(m, dict)]
    return {p: v for p in WATCHED for v in [STAB.value(ms, p)] if v is not None}


def tick(db, game, uid, uname) -> None:
    """After any action: a stability loss no window has asked about yet, and the impulse that begins now."""
    from . import events as EV
    if not on(game) or windows(game) or EV.waiting(game):
        return
    st = _state(game)
    now = _stability(game)
    was = st.get("seen")
    if was != now:
        st["seen"] = now
        _put(db, game, st)
        for p in WATCHED:
            if isinstance(was, dict) and p in was and p in now and now[p] < was[p] \
                    and offer(db, game, "stability", {"power": p, "lost": was[p] - now[p]}, uid, uname):
                return
    key, power = _begins(game)
    if key and key != st.get("start"):
        st = _state(game)
        st["start"] = key
        _put(db, game, st)
        if power in AT_START:
            offer(db, game, "impulse", {"power": power}, uid, uname)


def _begins(game) -> Tuple[Optional[str], Optional[str]]:
    """The impulse about to begin (nothing done in it yet), a war's included: (its name, whose)."""
    st = DB.get(game) or {}
    if st.get("phase") != "action" or _gw(game) or DB.crisis_due(game):
        return None, None
    war = st.get("war")
    t = st.get("turn") or game.current_turn or 1
    if isinstance(war, dict):
        if war.get("stage") == "maneuver" and war.get("turn_of") and not war.get("impulse"):
            return f"{t}.w{war.get('id')}.{war.get('impulse_no') or 0}", war["turn_of"]
        return None, None
    imp = st.get("impulse") or {}
    if imp.get("open") or not imp.get("active"):
        return None, None
    return f"{t}.{imp.get('n') or 0}.{imp['active']}", imp["active"]


# ── an action held back ──────────────────────────────────────────────────────

def hold(c, kind: str, args: dict) -> bool:
    """actions.act, before it does it: a roll that a card may answer first. True: it waits, and is done by itself."""
    if c.db.info.get(GO) or kind not in ("pacify", "gw_crisis") or not on(c.game):
        return False
    what, data = ("pacify", {"power": c.power, "space": args.get("space")}) if kind == "pacify" else \
        ("crisis", {"group": args.get("row")})
    if kind == "gw_crisis" and args.get("conference"):
        return False
    return offer(c.db, c.game, what, data, c.uid, c.uname,
                 then={"do": "act", "power": c.power, "kind": kind, "args": dict(args), "mod": bool(c.moderator)}) is not None


# ── waiting ──────────────────────────────────────────────────────────────────

WAITING = "Possible responses are awaited"
MINE = {
    "stability": "{Power} has lost stability",
    "crisis": "World Tension has reached 5: the Crisis is about to be rolled (23.0)",
    "pacify": "{Power} is about to roll the pacification of {space} (12.11)",
    "impulse": "{Power}'s impulse begins",
    "war_declared": "{Attacker} has declared war on {defender} (12.17)",
    "war_alliance": "The Alliance Step of the war (14.0)",
    "war_maneuver": "The Maneuver Step of the war is about to begin (15.0)",
    "war_victory": "France has lost the war (16.0)",
    "naval": "A naval battle is about to be fought in {space} (19.0)",
    "battle": "Your combat cards for the battle of {space} (18.1)",
    "reroll": "The dice of the battle of {space} have been rolled (18.4)",
    "retreat": "The losers of the battle of {space} are about to retreat (18.7)",
}


def text_of(game, w: dict) -> str:
    d = w.get("data") or {}
    war = (DB.get(game) or {}).get("war") or {}
    cap = lambda s: s[:1].upper() + s[1:]
    return MINE[w["what"]].format(Power=cap(_power(d.get("power"))) if d.get("power") else "", space=_sname(d.get("space")),
                                  Attacker=cap(_power(war.get("attacker"))), defender=_power(war.get("defender")))


def private_now(game) -> List[dict]:
    """castle/waits.py: whom a window waits for (their own page, their push and the moderator's clocks)."""
    return [{"faction": p, "phase": "Response", "what": text_of(game, w)} for w in windows(game)[-1:] for p in w["left"]]


def waiting_problems(game) -> List[dict]:
    return [SEQ.problem("9.1.3", "order", WAITING + ": the game goes on once they are answered")] if windows(game) else []


def mine(db, game, p: str) -> Optional[dict]:
    """The form of this power, if a window waits for it."""
    for w in reversed(windows(game)):
        if p in w["left"]:
            return {"id": w["id"], "what": w["what"], "text": text_of(game, w), "cards": entries(db, game, w, p),
                    "quiet": w["what"] in ("impulse", "stability", "pacify", "naval")}
        return None
    return None


def for_menu(db, game, p: str, moderator: bool) -> dict:
    """GET /ie/impulse/menu: what the viewer is asked and how it is asked. The moderator also sees whom the
    window waits for, never the cards."""
    if not on(game):
        return {"on": False}
    out = {"on": True, "ask": mine(db, game, p), "mode": settings(game, p), "awaited": bool(windows(game))}
    if moderator and windows(game):
        w = windows(game)[-1]
        out["window"] = {"id": w["id"], "text": text_of(game, w), "left": list(w["left"])}
    return out


# ── the actions: respond, resp_mode ──────────────────────────────────────────

def respond_problems(c, args: dict) -> List[dict]:
    w = next((w for w in windows(c.game) if w["id"] == (args or {}).get("window")), None)
    if w is None:
        return [SEQ.problem("9.1.3", "order", "That moment has passed", hard=True)]
    if c.power not in w["left"]:
        return [SEQ.problem("9.1.3", "order", "Nothing is asked of you now", hard=True)]
    if args.get("card") is None:
        return []
    e = next((e for e in entries(c.db, c.game, w, c.power) if e["iid"] == args["card"]), None)
    if e is None:
        return [SEQ.problem("9.1.3", "order", "That card does not answer this moment", hard=True)]
    if args.get("option") not in [o["id"] for o in e["options"]]:
        return [SEQ.problem("9.1.3", "order", "Choose how the card is played", hard=True)]
    return []


def respond(c, args: dict) -> dict:
    db, game, p = c.db, c.game, c.power
    st = _state(game)
    w = next(w for w in st["win"] if w["id"] == args["window"])
    if args.get("card") is None:
        w["left"] = [x for x in w["left"] if x != p]
        q = args.get("quiet")
        if q in ("turn", "game"):
            s = st["set"].setdefault(p, {})
            held = [e["nid"] for e in entries(db, game, w, p)]
            if q == "game":
                s["never"] = sorted(set(s.get("never") or []) | set(held))
            else:
                s["turn"] = dict(s.get("turn") or {}, **{n: game.current_turn or 1 for n in held})
        _put(db, game, st)
        _close(db, game, w["id"], c.uid, c.uname)
        return {"responded": False}
    e = next(e for e in entries(db, game, w, p) if e["iid"] == args["card"])
    from . import jihad as JIHAD
    if e["nid"] == JIHAD.NID:                                            # 33.6: a counter, not a card
        JIHAD.play(db, game, w, e, c.uid, c.uname)
    else:
        _play(db, game, w, p, e, args["option"], c.uid, c.uname)
    st = _state(game)                     # it may have another card for the same moment
    w2 = next((x for x in st["win"] if x["id"] == w["id"]), None)
    if w2 is not None and (w2["what"] == "battle" or settings(game, p)["mode"] != "always") and not entries(db, game, w2, p):
        w2["left"] = [x for x in w2["left"] if x != p]
        _put(db, game, st)
    _close(db, game, w["id"], c.uid, c.uname)
    return {"responded": True, "card": e["nid"]}


def mode_problems(c, args: dict) -> List[dict]:
    if (args or {}).get("mode") not in MODES:
        return [SEQ.problem("9.1.3", "order", "Choose when you are asked: ask, always or never", hard=True)]
    return []


def set_mode(c, args: dict) -> dict:
    st = _state(c.game)
    st["set"][c.power] = {"mode": args["mode"], "never": [], "turn": {}}
    _put(c.db, c.game, st)
    return {"mode": args["mode"]}


# ── the card played ──────────────────────────────────────────────────────────

def _note(db, game, wid: int, **kw) -> None:
    st = _state(game)
    w = next((x for x in st["win"] if x["id"] == wid), None)
    if w is not None:
        w.setdefault("result", {}).update(kw)
        _put(db, game, st)


def _say(db, game, p: str, e: dict, text: str, uid, uname) -> None:
    DB.log(db, game, uid, uname, "ie_event", {"faction": p, "nid": e["nid"], "name": e["name"], "text": text, "response": True})


def _play(db, game, w: dict, p: str, e: dict, opt: str, uid, uname) -> None:
    de, pl = _de(), _seat(game, p)
    inst = db.get(cm.CastleGameCardInstance, e["iid"])
    if e.get("from") == "discard":
        pay = db.get(cm.CastleGameCardInstance, int(opt.partition(":")[2]))
        de.discard_from_hand(db, game, pl, pay, uid, uname, f"to play {e['name']} from the discard pile")
        inst.state, inst.held_by_player_id = "in_hand", pl.id
        db.flush()
    db.info[PLAYING] = True
    try:
        de.play_card(db, game, pl, inst, "event", uid, uname, "")
    finally:
        db.info.pop(PLAYING, None)
    APPLY[e["nid"]](db, game, w, p, e, opt, uid, uname)


def _event(db, game, fn: str, p: str, e: dict, uid, uname, **data) -> None:
    from . import events as EV
    EV.push(db, game, fn, p, e["nid"], e["name"], **data)
    EV.run(db, game, uid, uname)


def _by_event(fn: str):
    def f(db, game, w, p, e, opt, uid, uname):
        _event(db, game, fn, p, e, uid, uname)
    return f


def _conference(db, game, w, p, e, opt, uid, uname):
    _note(db, game, w["id"], conference=True)
    _say(db, game, p, e, "International Conference: +2 to the crisis roll", uid, uname)


def _arms(db, game, w, p, e, opt, uid, uname):
    b, sid = C.real(), w["data"].get("space")
    ms = copy.deepcopy((game.game_variables or {}).get("ie_markers") or [])
    m = next((m for m in ms if m.get("space") == sid and b.group(m) == "pacification"), None)
    from . import move as MOVE
    v = MOVE._pac_value(m) if m is not None else 0
    if v:
        m["face"] = v - 1
    _markers(db, game, ms)
    _say(db, game, p, e, f"The pacification marker in {_sname(sid)} goes from {v} to {max(0, v - 1)}", uid, uname)
    draw(db, game, p, uid, uname)


def _in_force(db, game, w, p, e, opt, uid, uname):
    """IE-041, IE-098: the effect is noted by the play itself (effects.py); Dreyfus Affair draws."""
    _say(db, game, p, e, {"IE-041": "Germany has +1 in every land battle it attacks in, for the rest of the turn",
                          "IE-098": "France has -1 in land battles for the rest of the turn"}[e["nid"]], uid, uname)
    if e["nid"] == "IE-098":
        draw(db, game, p, uid, uname)


def _war(fn):
    """A change of the war under way: fn(war, power, option) -> the journal's text."""
    def f(db, game, w, p, e, opt, uid, uname):
        st = copy.deepcopy(DB.get(game))
        text = fn(game, st["war"], p, opt, e)
        DB.save(db, game, st)
        _say(db, game, p, e, text, uid, uname)
    return f


def _balance(game, war, p, opt, e):
    war["balance"] = {"by": p, "nid": e["nid"], "cp": e["cp"]}
    return f"{_cap(_power(p))} offers to fight for {_power(war.get('defender'))} as the primary belligerent"


def _rifles(game, war, p, opt, e):
    r = war.setdefault("rifles", {})
    r.setdefault(p, []).append(e["name"])
    return f"{_cap(_power(p))}'s armies have +1 in every land battle of this war (in the main force)"


def _rapid(game, war, p, opt, e):
    war.setdefault("rapid", []).append(p)
    war.setdefault("rapid_free", {})[p] = {"used": 0}
    return (f"{_cap(_power(p))} moves first in the Maneuver Step, with a free deployment in its first impulse and one more "
            "reserve army in each (three at most)")


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def _secret_treaty(db, game, w, p, e, opt, uid, uname):
    b = C.real()
    ms = copy.deepcopy((game.game_variables or {}).get("ie_markers") or [])
    ctl = C.Control(ms, b)
    from .relations import relations
    was = relations(dict(game.game_variables or {})).allies.get(opt)
    m = next((m for m in ms if m.get("type") == f"{was}_dipl" and int(m.get("face") or 0) == 1 and ctl.owner(m.get("space")) == opt), None)
    if m is not None:
        sid = m["space"]
        ms = [x for x in ms if not (x is m or (x.get("type") == f"{p}_dipl" and x.get("space") == sid))]
        if sum(1 for x in ms if x.get("type") == f"{p}_dipl") < int((b.pieces.get(f"{p}_dipl") or {}).get("count") or 5):
            ms.append({"kind": "piece", "type": f"{p}_dipl", "space": sid, "face": 1})
    _markers(db, game, ms)
    _say(db, game, p, e, f"{_cap(_power(opt))} leaves {_power(was)} and becomes {_power(p)}'s ally", uid, uname)


def _markers(db, game, ms: list) -> None:
    from . import end_db as END
    END._save_markers(db, game, ms)
    for k in ("ie_move_world", "ie_build_board", "ie_war_world"):
        db.info.pop(k, None)


def draw(db, game, p: str, uid, uname) -> None:
    """A card of the main deck for p, where there is one."""
    pl = _seat(game, p)
    if pl is None:
        return
    try:
        _de().draw_card(db, game, pl, uid, uname, deck_type="main")
    except ValueError as x:
        DB.log(db, game, uid, uname, "ie_event", {"faction": p, "text": f"{_cap(_power(p))} draws no card ({x})"})


def land_modifiers(gv: dict, st: dict, af: List[dict], df: List[dict]) -> Dict[str, list]:
    """What the cards played give each side of a land battle: the combat cards of this one, and New Rifles
    and New Artillery, whose armies count only in the main force, +1 in all."""
    out = {s: [tuple(x) for x in (st.get("card_mods") or {}).get(s) or []] for s in ("att", "def")}
    war = (SEQ.state(gv) or {}).get("war") or {}
    for p, names in (war.get("rifles") or {}).items():
        for side, f in (("att", af), ("def", df)):
            if any(u.get("_group") == "army" and u.get("_power") == p for u in f):
                out[side] += [(n, 1) for n in names]
    return out


def whole_support(st: dict, view: dict) -> dict:
    """The declared support counted again with no trench effects (IE-303, IE-304)."""
    from . import battle as B
    decl = dict(st["decl"])
    for side, main in (("att", st["attacker"]), ("def", st["main_defender"])):
        d = decl.get(side) or {}
        if d.get("support"):
            fp, detail = B.check_support(view["support"][side], {x["space"]: x["armies"] for x in d["support"]}, main)
            decl[side] = dict(d, support=detail, support_fp=fp)
    return decl


# the battles: their state is deck_engine's (ie_battle) and naval_db's (ie_naval)

def _battle_state(db, game, key: str, fn) -> str:
    gv = dict(game.game_variables or {})
    st = copy.deepcopy(gv.get(key) or {})
    text = fn(gv, st)
    gv[key] = st
    game.game_variables = gv
    flag_modified(game, "game_variables")
    db.flush()
    return text


def _mod(st: dict, side: str, label: str, n: int) -> None:
    st.setdefault("card_mods", {}).setdefault(side, []).append([label, n])


def _later(st: dict, p: str) -> None:
    """ "Draw an additional card at the end of this battle"."""
    st.setdefault("card_draws", []).append(p)


def _combat(db, game, w, p, e, opt, uid, uname):
    side, nid = w["data"]["side"], e["nid"]
    foe = "def" if side == "att" else "att"

    def f(gv, st):
        st.setdefault("played", []).append(nid)
        st.setdefault("combat", {})[side] = nid
        if nid == "IE-043":
            _mod(st, side, e["name"], 1)
            if e.get("from") != "discard":
                _later(st, p)
            return f"{_cap(_power(p))}'s Elite Corps gives 1 more in this battle"
        if nid == "IE-060":
            _mod(st, foe, e["name"], -1)
            _later(st, p)
            return f"The {'defender' if foe == 'def' else 'attacker'} has -1 in this battle"
        if nid == "IE-062":
            for s in ("att", "def"):
                d = dict((st.get("decl") or {}).get(s) or {})
                kept = [x for x in d.get("support") or [] if x["space"] != opt]
                if len(kept) != len(d.get("support") or []):
                    d["support"], d["support_fp"] = kept, sum(x["fp"] for x in kept)
                    st["decl"] = dict(st["decl"], **{s: d})
            st["no_support"] = list(st.get("no_support") or []) + [opt]
            _later(st, p)
            return f"{_sname(opt)} gives no support in this battle"
        if nid in ("IE-303", "IE-304"):
            _mod(st, side, e["name"], 2)
            if opt == "trench":
                st["no_trench"] = True
            return f"{_cap(_power(p))} has +2 in this battle" + (", and the trenches have no effect in it" if opt == "trench" else "")
        if nid == "IE-058":
            ms = copy.deepcopy(gv.get("ie_markers") or [])
            m = next(m for m in ms if m.get("type") == "fort" and m.get("space") == st["dfn"])
            lv = int(m.get("face") or 0) + 1
            if lv > 2:
                m["face"] = lv - 3
            else:
                ms.remove(m)
            gv["ie_markers"] = ms
            _later(st, p)
            return f"The fort in {_sname(st['dfn'])} goes from level {lv} to " + (str(lv - 2) if lv > 2 else "0: it falls")
        if nid == "IE-059":
            from ... import ie_tracks as T
            t, _, face = opt.partition(":")
            ms = copy.deepcopy(gv.get("ie_markers") or [])
            m = next(m for m in ms if m.get("type") == t and m.get("space") == st["dfn"] and int(m.get("face") or 0) == int(face))
            name = (T.board()["pieces"].get(t) or {}).get("name") or t
            gone = int(face) == 1
            if gone:
                ms.remove(m)
            else:
                m["face"] = 1
            gv["ie_markers"] = ms
            _later(st, p)
            left = [u for u in _de()._ie_force(T.board(), ms, st, "def") if u["_group"] in ("army", "ef")]
            if gone and not left:
                st["flanked"] = True
            return f"{name} takes a step loss before the dice" + (": eliminated" if gone else "") + \
                (", the last step in the space: a decisive victory" if st.get("flanked") else "")
        raise ValueError(nid)
    _say(db, game, p, e, _battle_state(db, game, "ie_battle", f), uid, uname)


def _naval_card(db, game, w, p, e, opt, uid, uname):
    def f(gv, st):
        _later(st, p)
        if e["nid"] == "IE-061":
            side = "att" if p in w["data"].get("att", ()) else "def"
            _mod(st, side, e["name"], 2)
            st["no_mines"] = True
            return f"{_cap(_power(p))} has +2 in this naval battle, and no mines are rolled"
        if opt == "mines":
            st["no_mines"] = True
            return "The defender rolls for no mines in this naval battle"
        _mod(st, opt, e["name"], 1)
        return f"The {'attacker' if opt == 'att' else 'defender'} has +1 in this naval battle"
    _say(db, game, p, e, _battle_state(db, game, "ie_naval", f), uid, uname)


def _again(db, game, w, p, e, opt, uid, uname):
    key = "ie_naval" if w["data"].get("naval") else "ie_battle"

    def f(gv, st):
        st["reroll"] = opt
        return f"The {'attacker' if opt == 'att' else 'defender'} rolls its battle die again"
    _say(db, game, p, e, _battle_state(db, game, key, f), uid, uname)


def _stand(db, game, w, p, e, opt, uid, uname):
    def f(gv, st):
        st["stand"] = True
        return "The losing units do not retreat: they remain in the space"
    _say(db, game, p, e, _battle_state(db, game, "ie_battle", f), uid, uname)


APPLY = {
    "IE-004": _war(_balance), "IE-023": _war(_rifles), "IE-024": _war(_rifles), "IE-063": _war(_rapid),
    "IE-041": _in_force, "IE-098": _in_force, "IE-054": _by_event("failed_reforms"),
    "IE-044": _by_event("paris_commune"), "IE-089": _by_event("cossacks"), "IE-109": _by_event("revolution_1905"),
    "IE-064": _secret_treaty, "IE-065": _arms, "IE-067": _conference,
    "IE-061": _naval_card, "IE-066": _naval_card, "IE-305": _again, "IE-306": _stand,
    **{n: _combat for n in CARDS_AT["battle"]},
}


# ── closing, and what goes on ────────────────────────────────────────────────

def _close(db, game, wid: int, uid, uname) -> None:
    """Everybody has answered: what waited goes on."""
    from . import events as EV
    st = _state(game)
    w = next((x for x in st["win"] if x["id"] == wid), None)
    if w is None or w["left"]:
        return
    st["win"] = [x for x in st["win"] if x["id"] != wid]
    st["done"] = dict(list(st["done"].items())[-20:], **{str(wid): w.get("result") or {}})
    _put(db, game, st)
    if EV.waiting(game) and w.get("then"):         # the card played asks something first (IE-109's choice): then it goes on
        st = _state(game)
        st.setdefault("after", []).append(dict(w["then"], result=w.get("result") or {}))
        _put(db, game, st)
        return
    goes_on(db, game, w.get("then"), w.get("result") or {}, uid, uname)


def goes_on(db, game, then: Optional[dict], res: dict, uid, uname) -> None:
    if not then:
        return
    do = then["do"]
    if do == "act":
        from . import actions as A
        from . import events as EV
        c = EV._ctx(db, game, then["power"], uid, uname)._replace(moderator=bool(then.get("mod")))
        args = dict(then["args"], **({"conference": True} if res.get("conference") else {}))
        db.info[GO] = True
        try:
            A.act(c, then["kind"], args)
        except A.Refused as x:
            DB.log(db, game, uid, uname, "ie_event", {"faction": then["power"], "text": f"{A.ACTIONS[then['kind']].label}: not done "
                                                                                       f"after the responses ({x})"})
        finally:
            db.info.pop(GO, None)
    elif do == "war":
        from . import war_db as WDB
        WDB.window_closed(db, game, uid, uname)
    elif do == "battle":
        _de().ie_battle_cards(db, game, then["step"], uid, uname)
    elif do == "naval":
        from . import naval_db as ND
        ND.cards_answered(db, game, uid, uname)


def pending_after(db, game, uid, uname) -> None:
    """events.nudge: what waited for a response card that asked something of its own."""
    from . import events as EV
    st = _state(game)
    if not st.get("after") or EV.waiting(game) or st["win"]:
        return
    a = st["after"].pop(0)
    _put(db, game, st)
    goes_on(db, game, a, a.get("result") or {}, uid, uname)


def drop(db, game, prefix: str = "") -> None:
    """Windows whose moment is gone (the battle called off, the war ended by hand, the turn over): nothing goes on."""
    st = _state(game)
    left = [w for w in st["win"] if not w["what"].startswith(prefix)]
    if len(left) != len(st["win"]) or (not prefix and st.get("after")):
        st["win"] = left
        if not prefix:
            st.pop("after", None)
        _put(db, game, st)


def resync(db, game) -> None:
    """The map changed by hand: a stability moved there is no loss a card answers."""
    if on(game) and not windows(game):
        _look(db, game)


def close_all(db, game, uid, uname) -> None:
    """The moderator closes them: nobody else answers."""
    for _ in range(20):
        st = _state(game)
        if not st["win"]:
            return
        w = st["win"][-1]
        w["left"] = []
        _put(db, game, st)
        _close(db, game, w["id"], uid, uname)


def close_problems(c, args: dict) -> List[dict]:
    if not c.moderator:
        return [SEQ.problem("9.1.3", "order", "Only the moderator closes the responses", hard=True)]
    return [] if windows(c.game) else [SEQ.problem("9.1.3", "order", "No responses are awaited", hard=True)]


def close(c, args: dict) -> dict:
    DB.log(c.db, c.game, c.uid, c.uname, "ie_event", {"faction": None, "text": "The moderator closes the responses awaited"})
    close_all(c.db, c.game, c.uid, c.uname)
    return {}


def handled(nid: Optional[str]) -> bool:
    return nid in APPLY


def moment_only(game, card) -> bool:
    """A card whose event has no other use than its moment, in a game where CASTLE asks for it."""
    return on(game) and card.card_natural_id in NOT_A_NORMAL_EVENT


def moment_problems(db, game, card, power: str, play_type: str, own: bool) -> List[dict]:
    """sequence_db, gw_left: a response card played from the hand by itself, where CASTLE asks for it. own: it would
    be the power's impulse (IE-041, 065, 067 and 004 are events of an impulse too)."""
    if play_type != "event" or db.info.get(PLAYING) or not on(game):
        return []
    nid = card.card_natural_id
    if nid in NOT_A_NORMAL_EVENT or (nid in APPLY and nid != "IE-305" and not own):
        return [SEQ.problem("9.1.3", "order", f"{card.name} is played when its moment comes: CASTLE asks you then, in private")]
    return []


assert set(sum(CARDS_AT.values(), ())) == set(APPLY) and all(CARDS.get(n) for n in APPLY)
