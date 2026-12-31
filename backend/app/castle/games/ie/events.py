"""Imperial Elegy: the events of the cards, resolved by the server (docs/CASTLE_IE_REGLAS_DISENO.md,
"Los eventos").

A card's event is a plain function of `Ev` (events_cards.py, events_italy.py): it reads the map,
rolls, asks and changes the board through Ev's primitives. A question stops it until somebody
answers, perhaps hours later in another request, so each primitive's result is kept in the
event's history (`h`) and the function is run again from the top: what the history already holds
is given back without doing it twice, and the first thing not in it is done now. For that to work
everything an event's course depends on (a die, an answer, a reading of the map) goes through a
primitive: `see` for the readings.

  state   game_variables["ie_event"] = {"n": last id, "stack": [event...], "queue": [event...]}
          event = {id, fn, nid, name, who, h: [[primitive, result]...], open?: {choice id: k}, ans?}
          The top of the stack runs first: a mandatory event discarded by another card's event, or
          the Impulsive Ruler answering to World Tension, is resolved before the one below goes on.
          "queue": the events that wait for the whole stack (discards made at once, 9.1.4: in turn
          order). It is private (it may name a card played face down): games never send it out.
  choices the sequence's pending list (end_db.py), kind "ev_...": the page's form, the top bar's
          "waiting for", the moderator answering for a player and the defaults at the turn advance
          are those of every other choice.
  switch  "events" in game_variables.ie_auto (sequence.AUTO): a game without it goes on as before.
"""
import copy
import json
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from sqlalchemy.orm.attributes import flag_modified

from ... import models as cm
from . import control as C
from . import end_db as END
from . import end_steps as ES
from . import loc as LOC
from . import sequence as SEQ
from . import sequence_db as DB
from . import stability as STAB

KEY = "ie_event"
RULER = "ie_ruler"                      # db.info: the Impulsive Ruler answers to World Tension now (9.1.5)
FEATURE = "events"
PLAYERS = SEQ.ORDER
Opt = Tuple[str, str]

HANDLERS: Dict[str, Callable] = {}


def handler(*names: str):
    def deco(fn):
        for n in names:
            HANDLERS[n] = fn
        return fn
    return deco


def _load() -> None:
    from . import events_cards, events_gw, events_italy, goals        # noqa: F401 - they fill HANDLERS
    from . import gw_build, gw_col, gw_join, gw_out                      # noqa: F401 - the Great War's own procedures


def has_handler(nid: Optional[str]) -> bool:
    _load()
    return nid in HANDLERS


class Pause(Exception):
    """The event waits: for an answer, or for something else to end."""


class Again(Exception):
    """Another event came on top of this one: it is resolved first."""


class Stop(Exception):
    """The event ends here (23.1: the Great War breaks out, the rest is ignored)."""


class Drift(Exception):
    """The history does not fit the function (the code changed under an event still open)."""


def _de():
    from ... import deck_engine
    return deck_engine


def live(game) -> bool:
    """The events resolve themselves in this game: its switch, the sequence on, the map in use, no Great War."""
    gv = (game.game_variables or {}) if game is not None else {}
    return bool(game is not None and SEQ.auto(gv, FEATURE) and DB.on(game) and not gv.get("great_war")
                and gv.get("ie_board") and isinstance(gv.get("ie_markers"), list))


def gw_live(game) -> bool:
    """The Great War's cards resolve themselves: the same switch, with the Great War's own sequence ("gw")."""
    from . import gw_db as GWDB
    gv = (game.game_variables or {}) if game is not None else {}
    return bool(game is not None and SEQ.auto(gv, FEATURE) and GWDB.on(game) and GWDB.auto_on(game)
                and gv.get("ie_board") and isinstance(gv.get("ie_markers"), list))


# ── the state ────────────────────────────────────────────────────────────────

def _state(game) -> dict:
    st = (game.game_variables or {}).get(KEY)
    return copy.deepcopy(st) if isinstance(st, dict) else {"n": 0, "stack": [], "queue": []}


def _put(db, game, st: dict) -> None:
    gv = dict(game.game_variables or {})
    if st["stack"] or st["queue"]:
        gv[KEY] = st
    else:
        gv[KEY] = {"n": st["n"], "stack": [], "queue": []}
    game.game_variables = gv
    flag_modified(game, "game_variables")
    db.flush()


def top(game) -> Optional[dict]:
    st = (game.game_variables or {}).get(KEY) or {}
    return (st.get("stack") or [None])[-1]


def waiting(game) -> bool:
    """An event is not over (the impulse does not end, no other card is played)."""
    st = (game.game_variables or {}).get(KEY) or {}
    return bool(st.get("stack") or st.get("queue"))


def push(db, game, fn: str, who: str, nid: str = "", name: str = "", queue: bool = False, **data) -> None:
    st = _state(game)
    st["n"] = int(st.get("n") or 0) + 1
    ev = {"id": st["n"], "fn": fn, "nid": nid or fn, "name": name or fn, "who": who, "h": []}
    ev.update(data)
    st["queue" if queue else "stack"].append(ev)
    _put(db, game, st)


def played(db, game, player, inst, uid, uname, **data) -> None:
    """deck_engine.play_card: a card played for its event (after the sequence noted the play)."""
    card = inst.card
    from . import responses as R
    if card is None or not has_handler(card.card_natural_id) or db.info.get(R.PLAYING) \
            or not (gw_live(game) if card.deck_type == "gw" else live(game)):
        return
    from . import gw_left as LEFT
    if card.deck_type == "gw" and LEFT.wait(db, game, player.faction, card, inst, uid, uname):
        return
    push(db, game, card.card_natural_id, player.faction, card.card_natural_id, card.name, inst=inst.id,
         turn=game.current_turn or 1, **data)
    run(db, game, uid, uname)
    if card.deck_type == "gw":
        _great_war_on(db, game, uid, uname)


def _great_war_on(db, game, uid, uname) -> None:
    """A Great War card's event is over: the surrenders, the end of the step it may have brought (27.7)."""
    from . import gw_db as GWDB
    if GWDB.on(game) and not waiting(game) and not db.info.get("ie_ev_running"):
        GWDB._after_any(db, game, uid, uname)


def discarded(db, game, player, inst, uid, uname) -> bool:
    """9.1.4: a mandatory event discarded from a hand fires, the discarder the active player. False: not this game's."""
    card = inst.card
    if not live(game) or card is None or not has_handler(card.card_natural_id):
        return False
    push(db, game, card.card_natural_id, player.faction, card.card_natural_id, card.name, inst=inst.id,
         turn=game.current_turn or 1, how="discarded", queue=bool(db.info.get("ie_ev_defer")))
    run(db, game, uid, uname)
    return True


def useless_out(db, game, insts: list, n: int, uid, uname) -> list:
    """IE-061 Ironclads: "If you draw this card after Dreadnought has been played remove this card from the game and
    draw another card". The cards about to be drawn (the first n of insts), without it."""
    from . import effects as EFF
    if not live(game) or not EFF.active(game.game_variables or {}, "dreadnought", game.current_turn or 1):
        return insts
    out = [i for i in insts if i.card is None or i.card.card_natural_id != "IE-061"]
    for i in insts[:n]:
        if i not in out:
            i.state, i.held_by_player_id = "removed", None
            db.flush()
            DB.log(db, game, uid, uname, "ie_card_removed", {
                "card_name": i.card.name, "nid": "IE-061", "text": "Ironclads, drawn after Dreadnought: it leaves the game and another card is drawn"})
    return out


# ── what an event reads ──────────────────────────────────────────────────────

class View:
    """The board as it stands now. `ms` is a copy the event may change (Ev.do saves it)."""

    def __init__(self, db, game):
        self.db, self.game = db, game
        self.gv = dict(game.game_variables or {})
        self.ms = END._markers(game)
        self.turn = game.current_turn or 1
        self.b = C.real()
        self._ctl = None

    @property
    def ctl(self) -> C.Control:
        if self._ctl is None:
            self._ctl = C.Control(self.ms, self.b)
            self._ctl.markers = self.ms
        return self._ctl

    def fresh(self) -> "View":
        """The map read again after a change made in this same step."""
        self._ctl = None
        return self

    def rel(self):
        from .relations import relations
        return relations(dict(self.gv, ie_markers=self.ms), markers=self.ms, board=self.b)

    def bd(self, p: str):
        from . import build as B
        return B.Board(self.ms, p, dict(self.gv, ie_markers=self.ms), self.turn)

    @property
    def allies(self) -> Dict[str, str]:
        return C.minor_allies(self.ctl)

    @property
    def dipl(self) -> Dict[str, str]:
        return C.diplomacy(self.ctl)

    def players(self) -> List[str]:
        return DB.players(self.game)

    def group(self, m: dict) -> str:
        return self.b.group(m)

    def power(self, m: dict) -> Optional[str]:
        return (self.b.pieces.get(m.get("type")) or {}).get("power")

    def at(self, sid: str, group: Optional[str] = None) -> List[dict]:
        return [m for m in self.ms if m.get("space") == sid and (group is None or self.group(m) == group)]

    def left(self, t: str) -> int:
        """Counters of a type still off the board (4.2)."""
        n = (self.b.pieces.get(t) or {}).get("count")
        return int(n or 1) - sum(1 for m in self.ms if m.get("type") == t)

    def put(self, t: str, sid: str, face: int = 0, **kw) -> dict:
        m = {"kind": "piece", "type": t, "space": sid, **kw}
        if face:
            m["face"] = face
        self.ms.append(m)
        return m

    def drop(self, pred: Callable[[dict], bool]) -> List[dict]:
        out = [m for m in self.ms if pred(m)]
        self.ms[:] = [m for m in self.ms if not any(m is x for x in out)]
        return out

    def one(self, t: str) -> Optional[dict]:
        return next((m for m in self.ms if m.get("type") == t), None)

    def need(self, t: str) -> dict:
        """The official counter t, back on the place the set-up gives it when it is off the board."""
        m = self.one(t)
        if m is None:
            s = next((x for x in self.b.raw.get("initialMarkers") or [] if x.get("type") == t), {})
            m = self.put(t, s.get("space"), int(s.get("face") or 0))
            self.fresh()
        return m

    def track(self, t: str) -> Optional[int]:
        m = self.one(t)
        s = str((m or {}).get("space") or "")
        return int(s.rsplit(".", 1)[1]) if "." in s and s.rsplit(".", 1)[1].isdigit() else None

    def cont(self, sid: str) -> Optional[str]:
        return (self.b.spaces.get(sid) or {}).get("cont")

    def spaces(self, pred: Callable[[str], bool]) -> List[str]:
        return sorted((s for s in self.b.spaces if pred(s)), key=lambda s: sname(s))

    def independent(self, minor: str) -> bool:
        from . import nonplayer as NP
        return NP.independent(self.ctl, minor)

    def named(self, minor: str) -> Optional[str]:
        from . import influence as INF
        return INF.named_space(self.ms, minor)

    def pos(self, p: str) -> Optional[int]:
        from . import war as WAR
        return WAR.alliance_pos(self.ms, p)

    def allied(self, a: str, b: str) -> bool:
        """8.1: two powers in the same alliance (its aligned or committed box)."""
        x, y = self.pos(a) or 0, self.pos(b) or 0
        return x * y > 0


def sname(sid: Optional[str]) -> str:
    return ES.sname(C.real(), sid)


def pname(p: Optional[str]) -> str:
    return SEQ.label(p) if p in SEQ.LABEL else ES.pname(C.real(), p)


def cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def _plain(x):
    return json.loads(json.dumps(x))


# ── the control of a space changes hands ─────────────────────────────────────

def note_home(v: View, sid: str, p: str) -> None:
    """The space is a home space of p from now on (control.homes)."""
    m = v.one("wtt")
    if m is not None:
        m["homes"] = dict(C.homes(v.ms), **{sid: p})
    v.fresh()


def set_control(v: View, sid: str, p: Optional[str], home: bool = False) -> None:
    """In place (4.7): the control markers and the influence of the space go, p's control marker
    comes (none where the board's own colours say it). A minor's diplomacy or ally marker follows
    it to another space of its own, or goes with it when it has none left. home: the space counts
    as a home space of p from now on (a card says so)."""
    from . import influence as INF
    was = v.ctl.owner(sid)
    v.drop(lambda m: m.get("space") == sid and v.group(m) in ("minor_control", "imp", "influence"))
    sp = v.b.spaces.get(sid) or {}
    natural = sp.get("home") if sp.get("home") != "minor" else sp.get("owner")
    if p and p != natural:
        t = f"{p}_infl" if p in PLAYERS else f"m_{p}_control"
        if t in v.b.pieces:
            face = 1 if v.b.pieces[t].get("group") == "influence" else 0
            v.put(t, sid, face)
    v.fresh()
    if home and p:
        note_home(v, sid, p)
    if was and was not in PLAYERS and was != p:
        for m in v.at(sid, "diplomacy"):
            to = INF.named_space(v.ms, was) or next(iter(INF.minor_spaces(v.ms, was)), None)
            if to:
                m["space"] = to
            else:
                v.drop(lambda x, m=m: x is m)
    v.fresh()


def set_ally(v: View, p: str, minor: str, gone: Optional[str] = None) -> List[str]:
    """In place: p's marker in the minor's space, ally side up, the others' off (12.8). gone: the space of the
    counter it takes when none is left (4.2)."""
    out = []
    for m in v.drop(lambda m: v.group(m) == "diplomacy" and v.power(m) != p and v.ctl.owner(m.get("space")) == minor):
        out.append(f"{cap(pname(v.power(m)))}'s {'ally' if m.get('face') else 'diplomacy'} marker leaves {pname(minor)}")
    mine = next((m for m in v.ms if m.get("type") == f"{p}_dipl" and v.ctl.owner(m.get("space")) == minor), None)
    if mine is None and gone:
        mine = next((m for m in v.ms if m.get("type") == f"{p}_dipl" and m.get("space") == gone), None)
        if mine is not None:
            mine["space"] = v.named(minor)
    if mine is None:
        where = v.named(minor) or next(iter(v.spaces(lambda s: v.ctl.owner(s) == minor)), None)
        if where is None:
            return out + [f"{cap(pname(minor))} holds no space: no alliance"]
        mine = v.put(f"{p}_dipl", where)
    mine["face"] = 1
    return out + [f"{cap(pname(p))} is allied with {pname(minor)}"]


# ── the event at work ────────────────────────────────────────────────────────

class Ev:
    def __init__(self, db, game, ev: dict, uid, uname):
        self.db, self.game, self.uid, self.uname = db, game, uid, uname
        self.ev = ev
        self.who: str = ev["who"]
        self.nid: str = ev.get("nid") or ""
        self.name: str = ev.get("name") or ""
        self.turn = game.current_turn or 1
        self._i = 0

    # the history
    def _append(self, name: str, r) -> None:
        self.ev["h"].append([name, _plain(r)])
        st = _state(self.game)
        for k, x in enumerate(st["stack"]):
            if x["id"] == self.ev["id"]:
                st["stack"][k] = copy.deepcopy(self.ev)
        _put(self.db, self.game, st)

    def rec(self, name: str, fn: Callable):
        """The primitive every other is made of: its result from the history, or done now."""
        h = self.ev["h"]
        if self._i < len(h):
            if h[self._i][0] != name:
                raise Drift(f"{name} where the history has {h[self._i][0]}")
            r = h[self._i][1]
            self._i += 1
            return copy.deepcopy(r)
        r = _plain(fn())
        self._append(name, r)
        self._i += 1
        t = top(self.game)
        if t is None or t["id"] != self.ev["id"]:
            raise Again()
        return copy.deepcopy(r)

    def see(self, fn: Callable[[View], object]):
        """A reading of the board the event's course depends on."""
        return self.rec("see", lambda: fn(View(self.db, self.game)))

    def die(self, why: str, sides: int = 6) -> int:
        return self.rec("die", lambda: END._rng(self.db, self.game).die(int(sides), why=f"IE {self.nid} {self.name}: {why}"))

    def say(self, text: str, **data) -> None:
        self.rec("say", lambda: self._log(text, **data))

    def _log(self, text: str, **data) -> None:
        if text:
            DB.log(self.db, self.game, self.uid, self.uname, "ie_event",
                   dict(data, faction=data.get("faction") or self.who, nid=self.nid, name=self.name, text=text))

    # the board
    def do(self, name: str, fn: Callable[[View], object], loc: bool = True):
        """fn changes View.ms in place; saved. loc: the armies whose line of communication the change
        breaks are displaced at once (5.6.3, 21.1). fn's result may be a text (or a list of texts)
        for the journal: `do` writes it."""
        def step():
            v = View(self.db, self.game)
            before = _broken(v) if loc else set()
            r = fn(v)
            v.fresh()
            ids: List[str] = []
            lines = [r] if isinstance(r, str) else list(r) if isinstance(r, list) else []
            if loc:
                more, chs = _displace_broken(self, v, before)
                lines += more
                ids = [c["id"] for c in chs]
            else:
                chs = []
            END._save_markers(self.db, self.game, v.ms)
            for k in ("ie_war_world", "ie_move_world", "ie_build_board"):
                self.db.info.pop(k, None)
            END._open(self.db, self.game, chs)
            for t in lines:
                self._log(t)
            return {"r": None if isinstance(r, (str, list)) else r, "ids": ids}
        out = self.rec(name, step)
        self.wait(out["ids"])
        return out["r"]

    def wait(self, ids: Sequence[str]) -> None:
        """The table's other choices this event opened (a displacement, 5.7) are answered first."""
        if ids:
            self.hold("wait", lambda: not {c["id"] for c in END.choices(self.game)} & set(ids))

    def hold(self, name: str, done: Callable[[], bool]) -> None:
        def step():
            if not done():
                raise Pause()
            return True
        self.rec(name, step)

    # questions
    def ask(self, who: str, msg: str, options: Sequence[Opt], rule: str = "", default: Optional[str] = None,
            auto: bool = True, card: Optional[str] = None) -> Optional[str]:
        """One of the options, or None when there is none. auto: a single option is taken without asking."""
        a = self.ask_all([dict(who=who, msg=msg, options=options, rule=rule, default=default, auto=auto, card=card)])[0]
        return a["pick"]

    def ask_card(self, who: str, msg: str, cards: str, yes: str, no: Optional[str], rule: str = "") -> Optional[int]:
        """A card of who's hand (its instance), or None. cards: which (CARD_RULES). Always asked, whatever the
        hand holds: that a power is not asked would tell the table it has no such card."""
        a = self.ask_all([dict(who=who, msg=msg, rule=rule, card=cards, auto=False,
                               options=[("card", yes)] + ([("no", no)] if no else []), default="no")])[0]
        return a.get("card") if a["pick"] == "card" else None

    def ask_all(self, qs: List[dict]) -> List[dict]:
        """Several questions at once (each to its own power); the event goes on when all are answered:
        [{"pick": option id or None, "card": instance or None}]."""
        h = self.ev["h"]
        if self._i < len(h):
            return self.rec("ask", lambda: None)
        if self.ev.get("open"):
            raise Pause()
        ans: List[Optional[dict]] = []
        new, open_ = [], {}
        there = DB.players(self.game)
        for k, q in enumerate(qs):
            opts = [{"id": str(i), "label": lb} for i, lb in q["options"]]
            if not opts:
                ans.append({"pick": None})
                continue
            if len(opts) == 1 and q.get("auto", True):
                ans.append({"pick": opts[0]["id"]})
                continue
            cid = f"ev{self.ev['id']}.{len(h)}.{k}"
            ids = [o["id"] for o in opts]
            dflt = q.get("default") if q.get("default") in ids else ids[-1]
            c = {"what": "choice", "id": cid, "who": q["who"] if q["who"] in there else "moderator",
                 "kind": "ev_card" if q.get("card") else "ev_pick", "rule": q.get("rule") or self.nid,
                 "msg": f"{self.name}: {q['msg']}", "options": opts, "pick": 1, "default": [dflt],
                 "data": {"nid": self.nid, "for": q["who"], **({"cards": q["card"]} if q.get("card") else {})}}
            if q.get("card"):
                c["card"] = True
            new.append(c)
            open_[cid] = k
            ans.append(None)
        if not open_:
            return self.rec("ask", lambda: ans)
        self.ev["open"], self.ev["ans"] = open_, ans
        st = _state(self.game)
        st["stack"][-1] = copy.deepcopy(self.ev)
        _put(self.db, self.game, st)
        END._open(self.db, self.game, new)
        raise Pause()

    def yes(self, who: str, msg: str, yes: str, no: str, rule: str = "", default: str = "no") -> bool:
        return self.ask(who, msg, [("yes", yes), ("no", no)], rule=rule, default=default) == "yes"

    def space(self, who: str, msg: str, spaces: Sequence[str], rule: str = "", none: Optional[str] = None) -> Optional[str]:
        """One space of the map; none: the label of "no space" when it may be declined."""
        opts = [(s, sname(s)) for s in spaces] + ([("no", none)] if none and spaces else [])
        s = self.ask(who, msg, opts, rule=rule)
        return None if s == "no" else s

    def player(self, who: str, msg: str, powers: Sequence[str], rule: str = "") -> Optional[str]:
        return self.ask(who, msg, [(p, cap(SEQ.label(p))) for p in SEQ.order_of(powers)], rule=rule)

    def players(self) -> List[str]:
        return self.rec("see", lambda: DB.players(self.game))

    # stability, cards
    def stability(self, p: str, delta: int, why: str = "") -> int:
        """7.1, 33.3, 33.4. Returns the steps lost."""
        def step():
            v = View(self.db, self.game)
            ch = STAB.change(v.ms, p, delta)
            if ch is None:
                return 0
            after = STAB.after_change(v.ms, ch, bool(v.gv.get("great_war")))
            END._save_markers(self.db, self.game, v.ms)
            t = f"{cap(pname(p))} stability {ch['from']} → {ch['to']}" + (f" ({why})" if why else "")
            if after["third_republic"]:
                t += "; France becomes the Third Republic (33.3)"
            self._log(t)
            if after["unstable"]:
                END.unstable(self.db, self.game, self.uid, self.uname, self.name)
            return ch["lost"]
        lost = self.rec("stability", step)
        if lost:
            self.window("stability", power=p, lost=lost)
        return lost

    def cards_to_discard(self, p: str) -> int:
        def n():
            pl = _seat(self.game, p)
            return END._discardable(self.db, self.game, pl) if pl is not None else 0
        return self.rec("see", n)

    def discard_random(self, p: str) -> bool:
        def step():
            pl = _seat(self.game, p)
            try:
                _de().random_discard_from_hand(self.db, self.game, pl, "main", self.uid, self.uname)
            except (ValueError, AttributeError):
                return False
            return True
        return self.rec("discard", step)

    def stability_or_card(self, p: str) -> None:
        """"must either decrease their stability by 1 or discard a random card (they must decrease
        their stability if they cannot discard a card)"."""
        n = self.cards_to_discard(p)
        a = self.ask(p, "decrease your stability by 1, or discard a random card",
                     [("stability", "Decrease stability by 1")] + ([("card", "Discard a random card")] if n else []))
        if a == "card" and self.discard_random(p):
            return
        self.stability(p, -1)

    def discard(self, p: str, iid: int, text: str = "", quiet: bool = False, as_: Optional[str] = None) -> dict:
        """A chosen card of a hand, discarded: {"nid", "name", "cp"} ({} when it is no longer there). as_: who conducts
        it if it is a mandatory event (12.13.1), once this event is over."""
        def step():
            inst = self.db.get(cm.CastleGameCardInstance, int(iid))
            pl = _seat(self.game, p)
            if inst is None or pl is None or inst.state != "in_hand" or inst.held_by_player_id != pl.id:
                return {}
            info = {"nid": inst.card.card_natural_id, "name": inst.card.name, "cp": int(inst.card.ops_value or 0)}
            if as_:
                self.db.info["ie_ev_as"] = as_
                self.db.info["ie_ev_defer"] = True
            try:
                _de().discard_from_hand(self.db, self.game, pl, inst, self.uid, self.uname, text or self.name)
            finally:
                if as_:
                    self.db.info.pop("ie_ev_as", None)
                    self.db.info.pop("ie_ev_defer", None)
            return info
        return self.rec("discard", step)

    def draw(self, p: str, n: int = 1) -> None:
        def step():
            pl = _seat(self.game, p)
            for _ in range(n):
                if pl is None:
                    break
                try:
                    _de().draw_card(self.db, self.game, pl, self.uid, self.uname, deck_type="main")
                except ValueError as e:
                    self._log(f"{cap(pname(p))} draws no card ({e})")
            return True
        self.rec("draw", step)

    def card_marker(self, p: str, kind: str = "card_minus1") -> None:
        def f(v):
            STAB.take_card_marker(v.ms, p, kind)
            return f"{cap(pname(p))} takes a {'-1' if kind == 'card_minus1' else '+1'} card marker"
        self.do("marker", f, loc=False)

    # World Tension (23.0)
    def tension(self, delta: int, group: Optional[str] = None) -> None:
        """The WTT moves; when it goes up the Impulsive Ruler is played by whoever holds it (9.1.5), and at 5
        the Crisis is rolled at that point (23.1): with the Great War the rest of the event is ignored."""
        from . import tables as T
        from . import war as WAR

        def f(v):
            m = v.one("wtt")
            was = WAR.wtt(v.ms)
            new = max(0, min(T.WTT_TOP, was + int(delta)))
            if m is not None:
                m["space"] = f"wtt.{new}"
            return {"was": was, "new": new}
        r = self.do("wtt", f, loc=False)
        self.say(f"World Tension {r['was']} → {r['new']}" if r["was"] != r["new"] else f"World Tension stays at {r['new']}")
        if delta <= 0:
            return
        self.crisis(group)
        if r["new"] > r["was"]:
            self.rec("ruler", lambda: impulsive_ruler(self.db, self.game, self.uid, self.uname))

    def crisis(self, group: Optional[str] = None) -> None:
        from . import gw as G
        from . import gw_db as GWDB
        if not self.rec("see", lambda: DB.crisis_due(self.game)):
            return
        group = group or G.crisis_group_of(self.nid) or "impulsive_ruler"
        conf = bool(self.window("crisis", group=group).get("conference"))

        def roll():
            c = _ctx(self.db, self.game, self.who, self.uid, self.uname)
            GWDB.crisis_apply(c, {"row": group, "conference": conf, "involved": getattr(self, "involved", None)})
            gv = self.game.game_variables or {}
            return bool(gv.get("great_war") or (gv.get(GWDB.CRISIS) or {}).get("gw"))
        if self.rec("crisis", roll):
            raise Stop("The Great War: the rest of the event is ignored (23.1)")

    # the CP an event gives
    def give_cp(self, n: int, only: Optional[Sequence[str]] = None, note: str = "", **limits) -> None:
        """The event's CP on the open impulse. only: the ledger's kinds they pay; limits: ec (Elite Corps at
        most), where (the spaces of the builds), what (the builds)."""
        def step():
            st = copy.deepcopy(DB.get(self.game))
            o = SEQ.open_impulse(st)
            if not n:
                return False
            if not o or o.get("active") != self.who:
                self._log(f"{cap(pname(self.who))}'s impulse is over: the {n} CP of the event{note} are lost")
                return False
            led = o["cp"]
            led["total"] = int(led.get("total") or 0) + int(n)
            led.setdefault("lines", []).append({"kind": "event_cp", "cp": int(n), "note": self.name[:120]})
            if only:
                led["only"] = list(only)
            if limits:
                led["limits"] = dict(limits)
            DB.save(self.db, self.game, st)
            self._log(f"{cap(pname(self.who))} has {n} CP to spend{note}")
            return True
        self.rec("cp", step)

    # responses (responses.py): a window for whoever may hold a card that answers to this moment
    def window(self, what: str, **data) -> dict:
        from . import responses as R

        def step():
            return R.offer(self.db, self.game, what, dict(data, nid=self.nid, who=self.who), self.uid, self.uname)
        wid = self.rec("window", step)
        if wid is None:
            return {}

        def closed():
            r = R.result(self.game, wid)
            if r is None:
                raise Pause()
            return r
        return self.rec("window_closed", closed)

    # land units, rebels, control
    def displace(self, sid: str, stay: Sequence[str]) -> None:
        """5.7: every unit in the space but those of `stay` (and the rebels)."""
        def step():
            v = View(self.db, self.game)
            r = _run(self, v)
            lines = r._displace(sid, set(stay))
            chs = _own_ids(self, r.choices)
            END._save_markers(self.db, self.game, v.ms)
            END._open(self.db, self.game, chs)
            for t in lines:
                self._log(t)
            return [c["id"] for c in chs]
        self.wait(self.rec("displace", step))

    def control(self, sid: str, p: str, home: bool = False, why: str = "") -> None:
        """p takes control of the space; the units that may not stay are displaced (5.7)."""
        def f(v):
            set_control(v, sid, p, home)
            return f"{cap(pname(p))} takes control of {sname(sid)}" + (f" ({why})" if why else "")
        self.do("control", f)
        stay = self.see(lambda v: [p] + [m for m, a in v.allies.items() if a == p]
                        + ([v.allies[p]] if p in v.allies else []))
        self.displace(sid, stay)

    def rebels(self, sid: str, army: Optional[str] = None, face: int = 0, woi: bool = True) -> None:
        """A rebel army (and a 0 WoI marker) in a space (21.0). army: its counter; None: the one of the
        space's people, or a generic one."""
        def f(v):
            t = army or rebel_counter(v, sid)
            out = []
            if t is None or v.left(t) <= 0:
                out.append(f"No army counter left for the rebels in {sname(sid)} (4.2)")
            else:
                v.put(t, sid, face)
                own = t in NAMED_REBELS
                out.append(f"{'A reduced' if face else 'A'} {NAMED_REBELS[t] if own else 'rebel'} army in {sname(sid)}")
            if woi and not any(m.get("type") == "woi" for m in v.at(sid)):
                v.put("woi", sid)
                out[-1] += ", under a 0 War of Independence marker"
            return out
        self.do("rebels", f)

    def pacification(self, sid: str, value: int) -> None:
        def f(v):
            if any(v.group(m) == "pacification" for m in v.at(sid)):
                return []
            v.put("pacification", sid, value)
            return f"A pacification {value} marker in {sname(sid)}"
        self.do("pacification", f)

    def independence(self, sid: str) -> None:
        """4.7.1, 20.8: the space gains independence at once."""
        from . import end_phase as EP

        def step():
            v = View(self.db, self.game)
            who = v.ctl.owner(sid)
            v.drop(lambda m: m.get("space") == sid and m.get("type") == "woi")
            r = _run(self, v)
            r.independence({"independent": [{"space": sid, "loser": who if who in PLAYERS else None,
                                             "marked": EP._mark_independent(v.ms, sid)}]})
            more = {"ie_india_independent": self.turn} if r.flags.get("india_independent") else {}
            chs = _own_ids(self, r.choices)
            END._save_markers(self.db, self.game, v.ms, **more)
            END._open(self.db, self.game, chs)
            for x in r.steps:
                self._log(x["text"])
            for u in r.unstable:
                END.unstable(self.db, self.game, self.uid, self.uname, u.get("why") or self.name)
            return {"ids": [c["id"] for c in chs], "loser": who if who in PLAYERS else None}
        r = self.rec("independence", step)
        self.wait(r["ids"])
        if r["loser"]:
            self.window("stability", power=r["loser"], lost=1)

    def ally(self, p: str, minor: str) -> None:
        """p gains an alliance with a minor power: the other players' markers there go (12.8)."""
        need = self.see(lambda v: not any(v.group(m) == "diplomacy" and v.power(m) == p and v.ctl.owner(m.get("space")) == minor
                                          for m in v.ms) and v.left(f"{p}_dipl") <= 0)
        gone = None
        if need:
            gone = self.ask(p, f"no diplomacy counter is left for {pname(minor)}: take one from the board (4.2)",
                            self.see(lambda v: [(m["space"], f"{sname(m['space'])}"
                                                 + (" (alliance)" if m.get("face") else " (diplomacy)"))
                                                for m in v.ms if m.get("type") == f"{p}_dipl"]))

        self.do("ally", lambda v: set_ally(v, p, minor, gone))

    def shift(self, p: str, step: int, why: str = "") -> bool:
        """One box on the Alliance Track (step -1 towards the TA, +1 towards the TE), 8.4's limit kept."""
        from . import alliances as AL
        from . import war as WAR

        def f(v):
            v.need(f"{p}_alliance")
            pos = WAR.alliance_pos(v.ms, p)
            if pos is None:
                return [f"{cap(pname(p))} has no alliance marker on the track"]
            if pos == 0 and p in PLAYERS and AL.members(v.ms, "ta" if step < 0 else "te", p) >= AL.MAX_PLAYERS:
                return [f"{cap(pname(p))} stays: that alliance has three players (8.4)"]
            mv = WAR.shift(v.ms, p, step)
            return [f"{cap(pname(p))} shifts {WAR._box(mv[0])} → {WAR._box(mv[1])}" + (f" ({why})" if why else "")
                    if mv else f"{cap(pname(p))} cannot shift further"]
        self.do("shift", f, loc=False)

    def industry(self, p: str, delta: int = 1) -> None:
        from . import tables as T

        def f(v):
            m, was = v.need(f"{p}_industry"), v.track(f"{p}_industry")
            if m is None or was is None:
                return f"{cap(pname(p))} has no industry marker on its track"
            new = max(0, min(T.INDUSTRY_TOP[p], was + delta))
            m["space"] = f"pd.{p}.industry.{new}"
            return f"{cap(pname(p))} industry {was} → {new}"
        self.do("industry", f, loc=False)

    def pacify(self, p: str, sid: str) -> Optional[bool]:
        """A pacification roll the event gives (12.11), at no CP. None: no land unit of p there."""
        from . import move as MOVE
        if not self.see(lambda v: any(v.power(m) == p and v.group(m) in ("army", "ef") for m in v.at(sid))):
            self.say(f"{cap(pname(p))} has no army or EF in {sname(sid)}: no pacification roll")
            return None
        self.window("pacify", power=p, space=sid)

        def step():
            c = _ctx(self.db, self.game, p, self.uid, self.uname)
            for k in ("ie_move_world", "ie_build_board"):
                self.db.info.pop(k, None)
            r = MOVE.free_pacify(c, sid)
            return r["success"]
        ok = self.rec("pacify", step)
        if ok:
            self.displace(sid, [p])
        return ok


# ── behind the primitives ────────────────────────────────────────────────────

def _seat(game, p: str):
    return next((x for x in game.players if x.status == "confirmed" and x.faction == p), None)


def _ctx(db, game, p: str, uid, uname):
    from . import actions as A
    pl = _seat(game, p) or next((x for x in game.players if x.status == "confirmed" and x.faction in PLAYERS), None)
    return A.Ctx(db, game, pl, uid, uname, True)


def _run(e: Ev, v: View) -> ES.Run:
    rng = END._rng(e.db, e.game)
    r = ES.Run(v.ms, v.gv, lambda n, why: rng.die(int(n), why=why), turn=e.turn)
    return r


def _own_ids(e: Ev, chs: List[dict]) -> List[dict]:
    for k, c in enumerate(chs):
        c["id"] = f"evx{e.ev['id']}.{len(e.ev['h'])}.{c['kind']}.{k}"
    return chs


def _plans(v: View) -> List[dict]:
    return LOC.peace_displacements(dict(v.gv, ie_markers=v.ms), markers=v.ms, board=v.b)


def _broken(v: View) -> set:
    return {(x["power"], x["space"]) for x in _plans(v)}


def _displace_broken(e: Ev, v: View, before: set) -> Tuple[List[str], List[dict]]:
    """21.1, 5.6.3: the armies whose LoC this change broke go to the nearest controlled space with one."""
    lines, chs = [], []
    for x in _plans(v):
        p, sid = x["power"], x["space"]
        if (p, sid) in before:
            continue
        units, to = [v.ms[i] for i in x["land"]["units"]], x["land"]["to"]
        who = cap(ES.pname(v.b, p))
        if not to:
            # READING (5.7: "the closest friendly controlled space with a LoC"): with none, they leave the map
            v.drop(lambda m, units=units: any(m is u for u in units))
            lines.append(f"{who}'s armies in {sname(sid)} have no line of communication and no space to go to: eliminated "
                         "(5.6.3, 5.7)")
            continue
        if len(to) > 1 and p in PLAYERS:
            chs.append({"what": "choice", "id": "", "who": p, "kind": "displace", "rule": "5.6.3",
                        "msg": f"{who}'s armies in {sname(sid)} lose their line of communication (5.6.3): "
                               f"{len(to)} places at the same distance",
                        "options": [{"id": s, "label": sname(s)} for s in to], "pick": 1, "default": [to[0]],
                        "data": {"power": p, "where": sid, "units": [m["type"] for m in units]}})
            lines.append(f"{who} chooses where its armies in {sname(sid)} go (broken line of communication, 5.6.3)")
            continue
        dest = to[0] if len(to) == 1 else to[END._rng(e.db, e.game).die(len(to), why=f"IE 5.7 {who} displaced from {sname(sid)}") - 1]
        for m in units:
            m["space"] = dest
        lines.append(f"{who}'s armies in {sname(sid)} lose their line of communication: displaced to {sname(dest)} (5.6.3)")
    return lines, _own_ids(e, chs)


NAMED_REBELS = {"m_zulu_army": "Zulu", "m_mahdi_army": "Mahdist", "m_boxer_army_1": "Boxer", "m_boxer_army_2": "Boxer",
                "m_boxer_army_3": "Boxer", "m_sepoy_army": "Sepoy", "m_irish_army": "rebel Irish"}
REBEL_ARMY = {"irish": "m_irish_army", "indian": "m_sepoy_army"}


def rebel_counter(v: View, sid: str) -> Optional[str]:
    """The counter of a rebellion's army (21.0): the people's own, when it is not an independent power
    already using it; otherwise a generic one."""
    from . import nonplayer as NP
    sp = v.b.spaces.get(sid) or {}
    for n in sp.get("nat") or ():
        t = REBEL_ARMY.get(n)
        if t and v.left(t) > 0:
            return t
        minor = C.NAT_POWER.get(n)
        if minor and not v.independent(minor):
            t = next((t for t in NP.standing_types(v.b, minor) if v.left(t) > 0), None)
            if t:
                return t
    return next((t for t in ("m_generic_army_1", "m_generic_army_2", "m_generic_army_3", "m_generic_army_4")
                 if v.left(t) > 0), None)


def after_card_first(game, p: str) -> bool:
    """Whether the card of the open impulse is the first p has played this turn (its responses apart: a
    response is no impulse, but it is a card played)."""
    log = [x for x in (DB.get(game) or {}).get("log") or [] if x.get("player") == p and x.get("card")]
    return len(log) <= 1


def impulsive_ruler(db, game, uid, uname) -> bool:
    """9.1.5, IE-105: "MUST be played as a response card if the WTT increases": whoever holds it plays it."""
    inst = db.query(cm.CastleGameCardInstance).join(cm.CastleCard, cm.CastleGameCardInstance.card_id == cm.CastleCard.id).filter(
        cm.CastleGameCardInstance.game_id == game.id, cm.CastleGameCardInstance.state == "in_hand",
        cm.CastleCard.card_natural_id == "IE-105").first()
    pl = next((p for p in game.players if inst is not None and p.id == inst.held_by_player_id), None)
    if inst is None or pl is None or pl.faction not in PLAYERS:
        return False
    db.info[RULER] = True
    try:
        _de().play_card(db, game, pl, inst, "event", uid, uname, "World Tension increased (9.1.5)")
    finally:
        db.info.pop(RULER, None)
    return True


# ── running ──────────────────────────────────────────────────────────────────

def run(db, game, uid, uname) -> None:
    """Every event as far as it goes: the top of the stack first, then what waited for it."""
    if db.info.get("ie_ev_running") or not waiting(game):
        return
    _load()
    db.info["ie_ev_running"] = True
    try:
        for _ in range(500):
            st = _state(game)
            if not st["stack"]:
                if not st["queue"]:
                    return
                st["stack"].append(st["queue"].pop(0))
                _put(db, game, st)
                continue
            ev = st["stack"][-1]
            e = Ev(db, game, ev, uid, uname)
            fn = HANDLERS.get(ev["fn"])
            try:
                if fn is not None:
                    fn(e)
            except Pause:
                return
            except Again:
                continue
            except Stop as s:
                e._log(str(s))
            except Drift:
                e._log("CASTLE changed while this event was open: it stops here, and the moderator completes what is missing")
            _finish(db, game, ev, uid, uname)
        raise RuntimeError("An event does not end")
    finally:
        db.info.pop("ie_ev_running", None)


def _finish(db, game, ev: dict, uid, uname) -> None:
    st = _state(game)
    st["stack"] = [x for x in st["stack"] if x["id"] != ev["id"]]
    _put(db, game, st)
    if not waiting(game):
        _end_impulse(db, game, uid, uname)


def _end_impulse(db, game, uid, uname) -> None:
    """An impulse whose card was played for its event and gave no CP, no war and no other card to play has
    nothing left to do: it ends by itself (12.0)."""
    if not live(game):
        return
    st = DB.get(game) or {}
    o = SEQ.open_impulse(st)
    card = (o or {}).get("card") or {}
    if not o or card.get("use") != "event" or st.get("war") or o.get("war") or o.get("stay"):
        return
    if int((o.get("cp") or {}).get("total") or 0) or DB.crisis_due(game) or not has_handler(card.get("nid")):
        return
    from . import actions as A
    c = _ctx(db, game, o["active"], uid, uname)
    if c.player is not None and c.player.faction == o["active"]:
        A.end_impulse_apply(c, {})


def tension_rose(db, game, uid, uname) -> None:
    """World Tension went up by something that is no card's event (a war of conquest, 13.3): at 5 the
    active player rolls the Crisis first (23.0; the table prints no row for a war: the player names it), and
    the war waits for it. Without a Great War the Impulsive Ruler answers."""
    if live(game):
        push(db, game, "ruler_answers", next(iter(DB.players(game)), None), "IE-105", "Impulsive Ruler", queue=True)
        run(db, game, uid, uname)


@handler("ruler_answers")
def ruler_answers(e: "Ev") -> None:
    due = e.rec("see", lambda: DB.crisis_due(e.game))
    e.hold("crisis", lambda: not DB.crisis_due(e.game))
    e.rec("ruler", lambda: impulsive_ruler(e.db, e.game, e.uid, e.uname))
    if due:
        def war():
            from . import war_db
            war_db.advance(e.db, e.game, e.uid, e.uname)
            return True
        e.rec("war", war)


def nudge(db, game, uid, uname) -> None:
    """After any action or answer: an event that waited for something else may go on."""
    if game.game_type_code != "ie":
        return
    boxers_gone(db, game, uid, uname)
    from . import card_rules
    card_rules.asia_gone(db, game, uid, uname)
    if waiting(game):
        run(db, game, uid, uname)
    from . import gw_db as GWDB
    if gw_live(game) or (GWDB.on(game) and GWDB.auto_on(game)):      # the Great War's own procedures too (gw_ask.py)
        _great_war_on(db, game, uid, uname)
    from . import responses as R
    R.pending_after(db, game, uid, uname)
    R.tick(db, game, uid, uname)
    from . import goals
    goals.auto_victory(db, game, uid, uname)


# ── the answers (end_db hands the "ev_" kinds here) ──────────────────────────

CARD_RULES = {
    "any": lambda i, de: not de._is_mandatory(i.card),
    "gift": lambda i, de: not de._is_home(i.card),       # 12.13.1: a mandatory event may be given
    "ng": lambda i, de: True,                # the National Goals just drawn (goals.py)
    "3or4": lambda i, de: not de._is_mandatory(i.card) and int(i.card.ops_value or 0) in (3, 4),
}


def hand_cards(db, game, c: dict) -> list:
    """The cards of the asked power that answer the question (private: only for that power)."""
    pl = _seat(game, (c.get("data") or {}).get("for") or c.get("who"))
    ok = CARD_RULES.get((c.get("data") or {}).get("cards") or "any")
    if pl is None or ok is None:
        return []
    de = _de()
    if (c.get("data") or {}).get("cards") == "ng":
        from . import goals
        return goals.cards(db, game, pl.faction, "ng_selecting")
    return sorted((i for i in DB._hand(db, game, pl) if i.deck_type == "main" and i.card is not None and ok(i, de)),
                  key=lambda i: i.id)


def my_cards(db, game, power: str, moderator: bool) -> Dict[str, list]:
    """{choice id: [{id, name, nid, cp}]} for the card choices the viewer may answer."""
    out = {}
    for c in END.choices(game):
        if c.get("kind") == "ev_card" and (moderator or c.get("who") == power):
            out[c["id"]] = [{"id": i.id, "name": i.card.name, "nid": i.card.card_natural_id,
                             "cp": int(i.card.ops_value or 0)} for i in hand_cards(db, game, c)]
    return out


def public(game) -> Optional[dict]:
    """The event under way, as anybody may see it."""
    ev = top(game)
    return {k: ev.get(k) for k in ("nid", "name", "who", "step") if k != "step" or ev.get(k)} if ev else None


def choice_problems(db, game, c: dict, args: dict) -> List[dict]:
    why = ES.problems(c, (args or {}).get("picks"))
    if not why and c.get("card") and (args.get("picks") or [None])[0] == "card":
        try:
            iid = int(args.get("card"))
        except (TypeError, ValueError):
            iid = None
        if iid not in {i.id for i in hand_cards(db, game, c)}:
            why = "Choose a card of the hand this event takes"
    return [SEQ.problem(c.get("rule") or "", "order", why, hard=True)] if why else []


def answer(db, game, c: dict, picks: List[str], card, uid, uname, by_default: bool = False) -> dict:
    END._close(db, game, c["id"])
    pick = picks[0] if picks else None
    label = next((o["label"] for o in c.get("options") or [] if o["id"] == pick), pick)
    st = _state(game)
    ev = (st["stack"] or [None])[-1]
    if ev is None or c["id"] not in (ev.get("open") or {}):
        return {"text": ""}
    k = ev["open"].pop(c["id"])
    ev["ans"][k] = {"pick": pick, **({"card": int(card)} if card is not None and pick == "card" else {})}
    who = (c.get("data") or {}).get("for") or c.get("who")
    secret = c.get("card") or len(ev["ans"]) > 1
    text = f"{cap(pname(who))} has answered" if secret else f"{cap(pname(who))}: {label}"
    if not secret and pick in C.real().spaces and not by_default:
        text = ""                       # the next line says what happened there
    if by_default:
        text += " [by default at the turn advance]"
    if not ev["open"]:
        ev["h"].append(["ask", ev.pop("ans")])
        ev.pop("open")
    _put(db, game, st)
    if text:
        DB.log(db, game, uid, uname, "ie_event", {"faction": who if who in PLAYERS else None, "nid": ev.get("nid"),
                                                  "name": ev.get("name"), "text": text, "answer": True})
    run(db, game, uid, uname)
    return {"text": text}


# ── the moderator takes an event over ────────────────────────────────────────

def skip_problems(c, args: dict) -> List[dict]:
    if not c.moderator:
        return [SEQ.problem("—", "order", "Only the game's moderator resolves an event by hand", hard=True)]
    if not waiting(c.game):
        return [SEQ.problem("—", "order", "No event is under way", hard=True)]
    return []


def skip(c, args: dict) -> dict:
    """The event under way stops where it is: the moderator does the rest by hand."""
    db, game = c.db, c.game
    st = _state(game)
    ev = st["stack"].pop() if st["stack"] else st["queue"].pop(0)
    for cid in list((ev.get("open") or {})):
        END._close(db, game, cid)
    _put(db, game, st)
    DB.log(db, game, c.uid, c.uname, "ie_event", {"faction": ev.get("who"), "nid": ev.get("nid"), "name": ev.get("name"),
                                                  "text": "The moderator resolves the rest of this event by hand"})
    run(db, game, c.uid, c.uname)
    return {"skipped": ev.get("nid")}


def clear(db, game) -> None:
    """The turn's end: nothing of it goes on into the next (sequence.cleanup drops the choices)."""
    if waiting(game):
        st = _state(game)
        st["stack"], st["queue"] = [], []
        _put(db, game, st)


# ── what lasts after the card is gone ────────────────────────────────────────

LAST = "ie_lasting"


def lasting(game) -> dict:
    return copy.deepcopy((game.game_variables or {}).get(LAST) or {})


def set_lasting(db, game, key: str, value) -> None:
    gv = dict(game.game_variables or {})
    d = dict(gv.get(LAST) or {})
    if value is None:
        d.pop(key, None)
    else:
        d[key] = value
    gv[LAST] = d
    game.game_variables = gv
    flag_modified(game, "game_variables")
    db.flush()


def end_phase_begins(db, game, uid, uname) -> None:
    """"At the start of the end phase" (IE-032) and "by the end of the turn" (IE-026). Called while the End
    Phase lasts: each is pushed once."""
    d = (game.game_variables or {}).get(LAST) or {}
    if not (d.get("civil_war") or d.get("qing")) or not live(game):
        return
    st = _state(game)
    there = {x["fn"] for x in st["stack"] + st["queue"]}
    d = {k: v for k, v in d.items() if {"civil_war": "civil_war_ends", "qing": "qing_army_ends"}.get(k) not in there}
    first = next(iter(DB.players(game)), None)
    if d.get("civil_war"):
        push(db, game, "civil_war_ends", first, "IE-032", "American Civil War", queue=True)
    if d.get("qing"):
        push(db, game, "qing_army_ends", first, "IE-026", "Chinese Intervention", queue=True)
    run(db, game, uid, uname)


def after_deal(db, game, uid, uname) -> None:
    """IE-094: "players do not lose this -1 card marker until all the Boxers are eliminated"."""
    d = lasting(game)
    ps = d.get("boxers")
    if not ps:
        return
    v = View(db, game)
    if not any(str(m.get("type")).startswith("m_boxer_army") and m.get("space") in v.b.spaces for m in v.ms):
        set_lasting(db, game, "boxers", None)
        return
    for p in ps:
        STAB.take_card_marker(v.ms, p)
    END._save_markers(db, game, v.ms)


def held(game) -> List[dict]:
    """What the map's menus say while an event or a response card waits (actions.verdict refuses the same)."""
    from . import responses as R
    return R.waiting_problems(game) + waiting_problems(game)


def waiting_problems(game) -> List[dict]:
    """Nothing else is done while an event waits for an answer or for another step."""
    if not waiting(game):
        return []
    ev = top(game) or {}
    whom = [SEQ.label(c["who"]) if c.get("who") in PLAYERS else "the moderator" for c in END.choices(game)
            if str(c.get("kind") or "").startswith("ev_")]
    what = cap(ev["name"]) if ev.get("step") else f"The event of {ev.get('name') or 'a card'}"      # step: gw_ask.py
    return [SEQ.problem("9.0", "order", f"{what} is still being resolved"
                                        + (f" (waiting for {', '.join(dict.fromkeys(whom))})" if whom else ""))]


def boxers_gone(db, game, uid, uname) -> None:
    """IE-094: a Boxer army eliminated, the units of the players who do not control the space displace;
    the last one, and the -1 card markers it kept go."""
    d = lasting(game)
    if not d.get("boxers_in") or not live(game):
        return
    v = View(db, game)
    now = [m["space"] for m in v.ms if str(m.get("type")).startswith("m_boxer_army") and m.get("space") in v.b.spaces]
    gone = [s for s in d["boxers_in"] if s not in now]
    if not gone:
        return
    set_lasting(db, game, "boxers_in", now or None)
    push(db, game, "boxers_eliminated", next(iter(DB.players(game)), None), "IE-094", "The Boxer Rebellion", queue=True,
         spaces=gone, last=not now)
    run(db, game, uid, uname)
