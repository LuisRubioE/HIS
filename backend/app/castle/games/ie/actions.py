"""Imperial Elegy: the impulse menu and its actions, one validator each (design 5.3,
principle P1). The menu (GET /ie/impulse/menu) lists every action of the moment
with its arguments and, when it cannot be taken, why; the POST (/ie/action) asks
the same function again before it acts. A test walks the menu: every option it
offers is accepted, every one it refuses is refused with the same reason.

IE-1 holds the sequence's own actions:
  play            a card for its CP or its event (a mandatory card: event then CP)
  pass            for this impulse only, or for the rest of the Action Phase
  end_impulse     "End impulse": CP not spent are lost
  spend           a line of the CP ledger: what the CP paid for (declared in IE-1)
  chain           the impulse's card into the CP Chain (12.14)
  use_chain       the CP Chain's CP into this impulse, for one action (12.14)
  industrialize   the impulse's card into Industrialization (12.13)
  home_card       the Home Card kept for the turn, the other discarded face down (11.2)
  event_resolved  a discarded mandatory event resolved (9.1.4)
  war_over        a war declared in an impulse is over (IE-R19 says who follows); a war run
                  by IE-5 is ended so by the moderator only
gw_db.py (IE-7) holds gw_crisis, gw_start, gw_step, gw_action, gw_trench, gw_surrender, gw_bonus,
gw_impulse (in the Great War, where the sequence stands still, act() takes them, the war actions
of its Maneuver Step and end_choice)
war_db.py (IE-5a, 5c) holds
  war_declare     the defender, the aim and the targets (12.17, 13.0); its CP line is declare_war
  war_step        the moderator carries a war on (its automatic steps, where ie_auto lacks "war")
  (a war's choices are end_choice's: end_db hands them to war_db)
IE-2 adds the CP actions of 12.1 to the same registry. influence.py (IE-2b) holds
the influence, diplomacy, MPIT, minor alliance and Austrian actions, and the options
of one place of the boards for the map's panel (place_menu).
build.py (IE-2a) holds
  recruit, fleet, fort, ef   real actions on the map, spending from the ledger
move.py (IE-4) holds
  redeploy, naval_move, pacify   peacetime movement and pacification on the map

Every `why_not` returns problems ({rule, group, severity, msg}, sequence.py);
sequence.judge turns them into a refusal or warnings by the game's rule modes.
"""
from typing import Callable, Dict, List, NamedTuple, Optional

from ... import models as cm
from . import cards as CARDS
from . import influence as INF
from . import build as BUILD
from . import move as MOVE
from . import war_moves as WAR
from . import sequence as SEQ
from . import sequence_db as DB
from . import war as IEWAR          # IE-5a/5c (WAR is IE-5b's war_moves)
from . import war_db as WDB
from . import gw_db as GWDB         # IE-7: the Crisis and the Great War
from . import national as NAT       # national characteristics and NG abilities
from . import events as EV           # the events of the cards
from . import responses as RESP      # the response and combat cards


class Refused(Exception):
    pass


class Ctx(NamedTuple):
    db: object
    game: object
    player: object          # the CastleGamePlayer acting
    uid: Optional[int]
    uname: str
    moderator: bool

    @property
    def power(self) -> str:
        return self.player.faction

    @property
    def gv(self) -> dict:
        return self.game.game_variables or {}

    def st(self) -> Optional[dict]:
        return DB.sync_probe(self.db, self.game, DB.get(self.game))


def _de():
    from ... import deck_engine
    return deck_engine


def _hard(msg: str, rule: str = "", group: str = "order") -> dict:
    return SEQ.problem(rule, group, msg, hard=True)


def _hand(c: Ctx) -> List[cm.CastleGameCardInstance]:
    return c.db.query(cm.CastleGameCardInstance).filter(
        cm.CastleGameCardInstance.game_id == c.game.id,
        cm.CastleGameCardInstance.state == "in_hand",
        cm.CastleGameCardInstance.held_by_player_id == c.player.id).all()


# ── play ─────────────────────────────────────────────────────────────────────

def _card(c: Ctx, args: dict) -> Optional[cm.CastleGameCardInstance]:
    try:
        iid = int(args.get("instance_id"))
    except (TypeError, ValueError):
        return None
    inst = c.db.get(cm.CastleGameCardInstance, iid)
    return inst if inst is not None and inst.game_id == c.game.id else None


def play_why_not(c: Ctx, args: dict) -> List[dict]:
    de = _de()
    inst = _card(c, args)
    use = args.get("use")
    if inst is None or inst.state != "in_hand" or inst.held_by_player_id != c.player.id:
        return [_hard("That card is not in your hand")]
    if inst.deck_type == "ng":
        return [_hard("A National Goal is not played in an impulse")]
    if use not in ("cp", "event"):
        return [_hard("Play it for its CP or for its event")]
    card = inst.card
    play_type = "ops" if use == "cp" else "event"
    from ..common import cards as _cards
    from . import card_rules as CR
    why = _cards.play_type_problem(play_type, name=card.name, forced_dual=False,
                                   mandatory=de._is_mandatory(card) and not CR.ruler_for_cp(c.db, c.game, c.player, card),
                                   aligned_faction=None, card_type=card.card_type)
    if why:
        return [_hard(why, "9.1.4")]
    return DB.play_problems(c.game, c.power, card, play_type, c.st(), DB.home_pending(c.db, c.game),
                            DB.diplomacy_open(c.db, c.game))[0]


def play_apply(c: Ctx, args: dict) -> dict:
    inst = _card(c, args)
    _de().play_card(c.db, c.game, c.player, inst, "ops" if args["use"] == "cp" else "event", c.uid, c.uname,
                    args.get("notes") or "")
    return {"played": inst.id}


def play_options(c: Ctx) -> List[dict]:
    from . import card_rules as CR
    out = []
    de = _de()
    for inst in sorted(_hand(c), key=lambda i: i.id):
        if inst.deck_type == "ng" or inst.card is None:
            continue
        uses = ["event"] if de._is_mandatory(inst.card) else ["cp", "event"]
        if CR.ruler_for_cp(c.db, c.game, c.player, inst.card):
            uses = ["cp"]
        for u in uses:
            out.append({"kind": "play", "args": {"instance_id": inst.id, "use": u},
                        "label": f"{inst.card.name} ({inst.card.card_natural_id}): "
                                 f"{'event' if u == 'event' else 'CP'}"
                                 f"{' then its CP (mandatory)' if u == 'event' and de._is_mandatory(inst.card) else ''}",
                        "cp": int(inst.card.ops_value or 0),
                        # its moment is written on the card (A-12, A-13): offered, never pressed on the player
                        "moment": u == "event" and DB.classify(inst.card, c.power, c.st(), "event")["response"]})
    return out


# ── pass ─────────────────────────────────────────────────────────────────────

def pass_why_not(c: Ctx, args: dict) -> List[dict]:
    de = _de()
    out = []
    if c.player.passed_current_turn:
        return [_hard("You have passed for the rest of the Action Phase: Resume to play again")]
    if DB.diplomacy_open(c.db, c.game):
        return [_hard("The diplomacy phase is still in progress — you cannot pass until it has finished.")]
    blocking = de.validate_end_turn(c.db, c.game, c.player)
    if blocking:
        return [_hard(f"Must play before passing: {', '.join(blocking)}", "12.0")]
    out += SEQ.pass_problems(c.st(), c.power)
    return out


def pass_apply(c: Ctx, args: dict) -> dict:
    _de().end_turn(c.db, c.game, c.player, c.uid, c.uname, once=not args.get("for_good"))
    return {"passed": c.player.passed_current_turn}


# ── the impulse and its ledger ───────────────────────────────────────────────

def _save(c: Ctx, st: dict) -> None:
    DB.save(c.db, c.game, st)


def _live(c: Ctx) -> dict:
    st = DB.sync(c.db, c.game, c.uid, c.uname)
    if st is None:
        raise Refused("The sequence is off in this game")
    return st


def end_impulse_why_not(c: Ctx, args: dict) -> List[dict]:
    out = SEQ.end_impulse_problems(c.st(), c.power)
    war = (c.st() or {}).get("war")
    from . import war as WAR
    if not out and WAR.staged(war):
        out.append(SEQ.problem("12.17.2", "order", f"{WAR.cap(SEQ.label(war.get('attacker')))}'s war is under way: the "
                                                   "impulse ends when the war is over (12.17.2, 16.0)"))
    if not out and DB.crisis_due(c.game):
        out.append(SEQ.problem("23.0", "order", DB.CRISIS_DUE))
    if not out:
        out += MOVE.at_sea_problems(c)
    return out


def end_impulse_apply(c: Ctx, args: dict) -> dict:
    st = _live(c)
    o = SEQ.open_impulse(st) or {}
    left = SEQ.cp_left(st)
    card = (o.get("card") or {}).get("nid")
    st, done = SEQ.end_impulse(st, c.power, DB.for_good(c.game))
    _save(c, st)
    DB.log(c.db, c.game, c.uid, c.uname, "ie_seq_impulse_end", {"faction": c.power, "card": card, "lost": left,
                                                               "next": SEQ.active(st)})
    # an event that draws left the hand open (deck_engine.play_card): empty still, it passes now
    _de()._auto_pass_if_hand_empty(c.db, c.game, c.player, c.game.current_turn or 1, c.uid, c.uname)
    DB.sync(c.db, c.game, c.uid, c.uname)
    st = DB.get(c.game) or st
    return {"next": SEQ.active(st)}


def spend_why_not(c: Ctx, args: dict) -> List[dict]:
    return SEQ.spend_problems(c.st(), c.power, args.get("action"), args.get("cp")) + \
        INF.spend_declared_problem(c.gv, args.get("action"))


def spend_apply(c: Ctx, args: dict) -> dict:
    st, line = SEQ.spend(_live(c), c.power, args["action"], int(args["cp"]), args.get("note") or "")
    _save(c, st)
    DB.log(c.db, c.game, c.uid, c.uname, "ie_seq_cp_spent", dict(line, faction=c.power,
                                                                label=SEQ.ACTIONS[args["action"]][0],
                                                                left=SEQ.cp_left(st)))
    return {"line": line, "left": SEQ.cp_left(st)}


def chain_why_not(c: Ctx, args: dict) -> List[dict]:
    return SEQ.chain_problems(c.st(), c.power)


def chain_apply(c: Ctx, args: dict) -> dict:
    st, cp = SEQ.chain(_live(c), c.power)
    _save(c, st)
    # the players' CP Chain counters (deck_engine.ie_chain_add) follow the cards
    extra = dict(c.player.extra_state or {})
    extra["chain_cp"] = int(extra.get("chain_cp", 0)) + cp
    extra["chain_count"] = int(extra.get("chain_count", 0)) + 1
    c.player.extra_state = extra
    c.db.flush()
    DB.log(c.db, c.game, c.uid, c.uname, "ie_chain_added", {"faction": c.power, "cp": cp,
                                                            "chain_cp": extra["chain_cp"],
                                                            "chain_count": extra["chain_count"], "by_card": True})
    return {"chained": cp}


def use_chain_why_not(c: Ctx, args: dict) -> List[dict]:
    return SEQ.use_chain_problems(c.st(), c.power)


def use_chain_apply(c: Ctx, args: dict) -> dict:
    st, cp = SEQ.use_chain(_live(c), c.power)
    _save(c, st)
    _de().ie_chain_clear(c.db, c.game, c.player, c.uid, c.uname, reason="spent")
    return {"added": cp, "left": SEQ.cp_left(st)}


def industrialize_why_not(c: Ctx, args: dict) -> List[dict]:
    return SEQ.industrialize_problems(c.st(), c.power)


def industrialize_apply(c: Ctx, args: dict) -> dict:
    st, cp = SEQ.industrialize(_live(c), c.power)
    _save(c, st)
    nid = (st.get("industrialized") or {}).get(c.power)
    if CARDS.industrializes_alone(nid, c.power):
        c.player.extra_state = dict(c.player.extra_state or {}, industrialization_card=nid)
    if cp:
        _de().ie_add_industrialization(c.db, c.game, c.player, cp, c.uid, c.uname)
    return {"industrialization": cp}


def home_card_why_not(c: Ctx, args: dict) -> List[dict]:
    de = _de()
    homes = [i for i in _hand(c) if i.card is not None and de._is_home(i.card)]
    if len(homes) < 2:
        return [_hard("You hold one Home Card at most: there is nothing to choose (11.2)")]
    inst = _card(c, args)
    if inst is None or inst.id not in {h.id for h in homes}:
        return [_hard("Keep one of your Home Cards (11.2)")]
    return []


def home_card_apply(c: Ctx, args: dict) -> dict:
    de = _de()
    keep = int(args["instance_id"])
    for h in [i for i in _hand(c) if i.card is not None and de._is_home(i.card) and i.id != keep]:
        de.secret_discard_hc(c.db, c.game, c.player, h, c.uid, c.uname)
    DB.log(c.db, c.game, c.uid, c.uname, "ie_seq_home_card", {"faction": c.power})      # who, never which
    DB.sync(c.db, c.game, c.uid, c.uname)
    return {"kept": True}


def home_card_options(c: Ctx) -> List[dict]:
    de = _de()
    homes = [i for i in _hand(c) if i.card is not None and de._is_home(i.card)]
    if len(homes) < 2:
        return []
    return [{"kind": "home_card", "args": {"instance_id": h.id}, "label": f"Keep {h.card.name} ({h.card.card_natural_id}); "
             "discard the other face down"} for h in sorted(homes, key=lambda i: i.id)]


def event_resolved_why_not(c: Ctx, args: dict) -> List[dict]:
    return SEQ.event_resolved_problems(c.st(), c.power, args.get("card"))


def event_resolved_apply(c: Ctx, args: dict) -> dict:
    st = SEQ.event_resolved(_live(c), c.power, args.get("card"))
    _save(c, st)
    DB.log(c.db, c.game, c.uid, c.uname, "ie_seq_event_resolved", {"faction": c.power, "card": args.get("card")})
    DB.sync(c.db, c.game, c.uid, c.uname)
    return {"resolved": True}


def war_over_why_not(c: Ctx, args: dict) -> List[dict]:
    st = c.st()
    out = SEQ.war_over_problems(st)
    if out:
        return out
    if IEWAR.staged(st.get("war")) and not c.moderator:
        return [_hard("The war runs by its steps (IE-5): only the moderator ends it by hand")]
    if not c.moderator and (st.get("war") or {}).get("attacker") != c.power:
        return [_hard("The moderator, or the power that declared the war, says it is over")]
    return []


def war_over_apply(c: Ctx, args: dict) -> dict:
    war = (c.st() or {}).get("war")
    st, done = SEQ.war_over(_live(c), DB.for_good(c.game))
    _save(c, st)
    RESP.drop(c.db, c.game, "war_")
    DB.log(c.db, c.game, c.uid, c.uname, "ie_seq_war_over", {"faction": c.power, "next": SEQ.active(st),
                                                             "cleared": done, "ruling": "IE-R19 (proposal)"})
    from . import jihad
    jihad.war_over(c.db, c.game, war, c.uid, c.uname)
    DB.sync(c.db, c.game, c.uid, c.uname)       # everyone may have passed during the war: the phase ends
    return {"next": SEQ.active(st)}


def end_choice_why_not(c: Ctx, args: dict) -> List[dict]:
    from . import end_db as END
    return END.problems(c.game, c.power, c.moderator, args or {})


def end_choice_apply(c: Ctx, args: dict) -> dict:
    from . import end_db as END
    return END.answer(c.db, c.game, args.get("id"), list(args.get("picks") or []), c.uid, c.uname,
                      card=args.get("card"))


class Action(NamedTuple):
    why_not: Callable[[Ctx, dict], List[dict]]
    apply: Callable[[Ctx, dict], dict]
    phases: tuple
    label: str


ACTIONS: Dict[str, Action] = {
    "play": Action(play_why_not, play_apply, ("prep", "diplomacy", "action", "end"), "Play a card"),
    "pass": Action(pass_why_not, pass_apply, ("action",), "Pass"),
    "end_impulse": Action(end_impulse_why_not, end_impulse_apply, ("action",), "End impulse"),
    "spend": Action(spend_why_not, spend_apply, ("action",), "Note CP spent"),
    "chain": Action(chain_why_not, chain_apply, ("action",), "Put the card into the CP Chain (12.14)"),
    "use_chain": Action(use_chain_why_not, use_chain_apply, ("action",), "Spend the CP Chain (12.14)"),
    "industrialize": Action(industrialize_why_not, industrialize_apply, ("action",),
                            "Put the card into Industrialization (12.13)"),
    "home_card": Action(home_card_why_not, home_card_apply, ("diplomacy", "action"), "Choose your Home Card (11.2)"),
    "event_resolved": Action(event_resolved_why_not, event_resolved_apply, ("prep", "diplomacy", "action", "end"),
                             "Discarded mandatory event resolved (9.1.4)"),
    "war_over": Action(war_over_why_not, war_over_apply, ("action",), "The war is over (IE-R19)"),
    # IE-6: a choice of the End Phase, or of a stability loss (end_steps.py, end_db.py)
    "end_choice": Action(end_choice_why_not, end_choice_apply, ("prep", "diplomacy", "action", "end"),
                         "Answer a choice (IE-6)"),
    # IE-5a/5c: declaring a war and carrying it on (war.py, war_db.py); its choices are end_choice's
    "war_declare": Action(WDB.declare_problems, WDB.declare, ("action",), "Declare war (12.17)"),
    "war_step": Action(WDB.step_problems, WDB.step, ("action",), "Carry the war on (12.17.2)"),
    # IE-2a: the builds of 12.1, real actions on the map (build.py)
    **{k: Action(BUILD.why_not(k), BUILD.apply(k), ("action",), BUILD.LABEL[k]) for k in BUILD.KINDS},
}
# IE-2b: influence and diplomacy, the MPIT, minor alliances, Austria's special actions
ACTIONS.update({k: Action(w, a, ("action",), INF.KINDS[k][1]) for k, (w, a) in INF.ACTIONS.items()})
# IE-4: peacetime movement and pacification (move.py)
ACTIONS.update({k: Action(MOVE.why_not(k), MOVE.apply(k), ("action",), MOVE.LABEL[k]) for k in MOVE.KINDS})
# IE-5b: the war's maneuver (war_moves.py)
def _then_peace(fn: Callable, kind: str = "") -> Callable:
    """IE-5c: after a maneuver action, a war it ended goes on to its peace (war_db); IE-7: in the
    Great War, its own steps (gw_db)."""
    def run(c: Ctx, args: dict) -> dict:
        out = fn(c, args)
        WDB.after_war_action(c)
        GWDB.after_war_action(c, kind, args)
        NAT.city_of_light(c.db, c.game, c.uid, c.uname)        # R-3 (33.3): Paris occupied
        return out
    return run


ACTIONS.update({k: Action(WAR.why_not(k), _then_peace(WAR.apply(k), k), ("action",), WAR.LABEL[k]) for k in WAR.KINDS})
# IE-7: the crisis roll, the Great War's sequence and its own actions (gw_db.py)
ACTIONS.update({k: Action(w, a, ("action",), GWDB.LABEL[k]) for k, (w, a) in GWDB.ACTIONS.items()})
# the NG abilities a player chooses to use (national.py): Eastern Ambitions' Special
ACTIONS.update({k: Action(w, a, ("action",), lb) for k, (w, a, lb) in NAT.ACTIONS.items()})
# the moderator takes the event under way over (events.py)
ACTIONS["event_skip"] = Action(EV.skip_problems, EV.skip, ("prep", "diplomacy", "action", "end"),
                               "Resolve the rest of this event by hand")
# what is done while an event waits: answering, and what is nobody's impulse
WHILE_EVENT = ("play", "end_choice", "event_skip", "event_resolved", "home_card", "war_over", "war_step",
               "respond", "resp_mode", "resp_close")
# the response cards, asked for at their moment (responses.py)
ACTIONS["respond"] = Action(RESP.respond_problems, RESP.respond, ("prep", "diplomacy", "action", "end"), "Answer a card's moment")
ACTIONS["resp_mode"] = Action(RESP.mode_problems, RESP.set_mode, ("prep", "diplomacy", "action", "end"),
                              "When you are asked for a response card")
ACTIONS["resp_close"] = Action(RESP.close_problems, RESP.close, ("prep", "diplomacy", "action", "end"),
                               "Close the responses awaited")


def verdict(c: Ctx, kind: str, args: dict):
    """(refusal or None, warnings): the one judgement the menu shows and the POST applies."""
    a = ACTIONS.get(kind)
    if a is None:
        return "Unknown action", []
    probs = a.why_not(c, args or {})
    if kind not in WHILE_EVENT and (not kind.startswith("gw_") or kind in ("gw_action", "gw_declare")):
        probs = EV.waiting_problems(c.game) + probs
    if kind not in WHILE_EVENT:
        probs = RESP.waiting_problems(c.game) + probs
    return SEQ.judge(probs, c.gv, c.moderator)


def act(c: Ctx, kind: str, args: dict) -> dict:
    if not DB.on(c.game) and not GWDB.takes(c.game, kind) and not (kind in ("respond", "resp_mode", "resp_close")
                                                                   and RESP.on(c.game)):       # IE-7: the Great War's own sequence
        raise Refused("The sequence is off in this game")
    if c.power not in SEQ.ORDER:
        raise Refused("Only a power acts in an impulse")
    why, warnings = verdict(c, kind, args or {})
    if why:
        raise Refused(why)
    # play and pass note their own warnings (deck_engine asks the sequence again)
    if kind not in ("play", "pass"):
        DB.warn(c.db, c.game, c.uid, c.uname, c.power, warnings, ACTIONS[kind].label)
    try:
        if RESP.hold(c, kind, args or {}):          # a roll a card may answer first: done once they have
            return {"kind": kind, "warnings": warnings, "held": True}
        out = ACTIONS[kind].apply(c, args or {})
    except ValueError as e:
        raise Refused(str(e))
    EV.nudge(c.db, c.game, c.uid, c.uname)          # an event that waited for this goes on
    return dict(out or {}, kind=kind, warnings=warnings)


def place_menu(c: Ctx, place: str) -> dict:
    """The actions of one place of the boards (a map space, a cell of the MPIT, a box of a
    player display), for the map's panel: each judged as the menu and the POST judge it (P1)."""
    o = SEQ.open_impulse(c.st())
    return {"on": True, "power": c.power, "place": place,
            "left": SEQ.cp_left(c.st()) if o and o.get("active") == c.power else None,
            "options": [_option(c, x["kind"], x["args"], x["label"], cp=INF.cost_of(c, x["kind"], x["args"]),
                                group=x["kind"]) for x in INF.place_options(c, place)]
            + NAT.place_options(c, place, _option)}


def _option(c: Ctx, kind: str, args: dict, label: str, **extra) -> dict:
    why, warnings = verdict(c, kind, args)
    return dict({"kind": kind, "args": args, "label": label, "ok": why is None, "why": why, "warn": warnings}, **extra)


def menu(c: Ctx) -> dict:
    """What this power may do now, and why not (P1). Private: it lists the hand."""
    st = c.st()
    out: List[dict] = []
    for o in play_options(c):
        out.append(_option(c, "play", o["args"], o["label"], cp=o["cp"], **({"moment": True} if o["moment"] else {})))
    out.append(_option(c, "pass", {"for_good": False}, "Pass this impulse (12.0)"))
    out.append(_option(c, "pass", {"for_good": True}, "Pass for the rest of the Action Phase"))
    out.append(_option(c, "end_impulse", {}, "End impulse (CP not spent are lost)"))
    for k, (name, lo, hi) in SEQ.ACTIONS.items():
        if INF.spend_declared_problem(c.gv, k) or k in BUILD.REAL or MOVE.declared(c.gv, k) \
                or (k == "declare_war" and SEQ.auto(c.gv, "war")):      # IE-5: the war panel declares it
            continue                    # IE-2a/IE-2b/IE-4: actions of their own now, no longer declared
        out.append(_option(c, "spend", {"action": k, "cp": lo if lo else 1}, name, low=lo, high=hi))
    for o in INF.candidates(c):
        out.append(_option(c, o["kind"], o["args"], o["label"], cp=INF.cost_of(c, o["kind"], o["args"]),
                           group=o["kind"]))
    out += BUILD.menu_options(c, _option)
    out += MOVE.menu_options(c, _option)
    out += WAR.menu_options(c, _option)                 # IE-5b: pass, done, the end of the war
    out += NAT.menu_options(c, _option)                 # Eastern Ambitions' Special (IE-238)
    out.append(_option(c, "chain", {}, ACTIONS["chain"].label))
    out.append(_option(c, "use_chain", {}, ACTIONS["use_chain"].label))
    out.append(_option(c, "industrialize", {}, ACTIONS["industrialize"].label))
    for o in home_card_options(c):
        out.append(_option(c, "home_card", o["args"], o["label"]))
    for p in (st or {}).get("pending") or []:
        if p.get("what") == "event" and p.get("who") == c.power:
            out.append(_option(c, "event_resolved", {"card": p.get("card")},
                               f"I have resolved {p.get('name')} ({p.get('card')}), discarded (9.1.4)"))
    if (st or {}).get("war"):
        out.append(_option(c, "war_over", {}, ACTIONS["war_over"].label))
    for p in (st or {}).get("pending") or []:
        if p.get("what") == "choice" and (p.get("who") == c.power or (c.moderator and p.get("who") == "moderator")):
            # IE-6: the default picks; the choice itself (its options) for the form (ie-endphase.js)
            out.append(_option(c, "end_choice", {"id": p.get("id"), "picks": list(p.get("default") or [])},
                               p.get("msg") or "", choice=p))
    o = SEQ.open_impulse(st)
    return {
        "on": True, "power": c.power, "turn": (st or {}).get("turn"), "phase": (st or {}).get("phase"),
        "active": SEQ.active(st),
        "impulse": ({"card": (o.get("card") or {}).get("nid"), "name": (o.get("card") or {}).get("name"),
                     "use": (o.get("card") or {}).get("use"), "cp": int(((o.get("cp") or {}).get("total")) or 0),
                     "spent": int(((o.get("cp") or {}).get("spent")) or 0), "left": SEQ.cp_left(st)}
                    if o and o.get("active") == c.power else None),
        "chain": [dict(x) for x in ((st or {}).get("chains") or {}).get(c.power) or []],
        "rules": SEQ.rules(c.gv),
        "options": out,
        **end_phase_asks(c),
    }


def end_phase_asks(c: Ctx) -> dict:
    """What the End Phase asks of this power outside the pending choices, for the sequence panel:
    "militarism" (20.1: an army step or one of its own forts, with what it chose) and
    "national_goal" (2.4.1: the turn's is still to be chosen)."""
    from . import end_phase as EP
    de, gv = _de(), c.gv
    turn = c.game.current_turn or 1
    if c.power not in SEQ.ORDER or not de._ie_all_players_passed(c.game) or gv.get("great_war"):
        return {}
    out: dict = {}
    ms = gv.get("ie_markers")
    if gv.get("ie_board") and isinstance(ms, list) and gv.get("ie_end_steps_turn") != turn:
        mine = (c.player.extra_state or {}).get("militarism") or {}
        opts = [{"kind": "army", "space": None, "label": "Gain an army step"}]
        for m in ms:
            if m.get("type") != "fort" or EP.militarism_problem(ms, c.power, {"kind": "fort", "space": m.get("space")}):
                continue
            opts.append({"kind": "fort", "space": m["space"],
                         "label": f"Maintain the fort in {INF.name(m['space'])} (level {int(m.get('face') or 0) + 1})"})
        out["militarism"] = {"options": opts, "chosen": {k: mine.get(k) for k in ("kind", "space")}
                             if mine.get("turn") == turn and mine.get("kind") else None}
    if c.power in DB.goals_who(c.db, c.game) and c.power not in de._ie_militarism_missing(c.db, c.game):
        out["national_goal"] = True
    return out


def place_options(c: Ctx, place: str) -> dict:
    """What this power may do at one place of the map, and why not (P1): the place
    panel of ie-map.js (IE-2a: the builds)."""
    o = SEQ.open_impulse(c.st())
    return {"on": True, "power": c.power, "place": place,
            "left": SEQ.cp_left(c.st()) if o and o.get("active") == c.power else None,
            "options": BUILD.place_options(c, place, _option)}
