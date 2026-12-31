"""Imperial Elegy: a war's declaration, preparation and peace (war.py) against the database
(phase IE-5a and IE-5c). The actions (actions.py) call:

  declare     the action "war_declare": the attacker names the defender, the aim and the
              targets in its impulse (12.17, 13.0); the CP line of the ledger is its
              declare_war line (IE-1). A war declared in the ledger alone (IE-1's way, the
              war played by hand) can be completed by its declarer the same way, no CP again
  step        the action "war_step": the moderator carries the war on (its automatic steps)
  answer      a war choice answered (end_db hands the war's kinds here): the card played
              for the war budget, when the answer carries one, leaves the hand face up
  advance     after each of these, the war's automatic steps, ONLY where the game has
              "war" in ie_auto (sequence.AUTO; design "Partidas ya empezadas"): a game that
              had the sequence before IE-5 sees no automatic change, its moderator carries
              the war on with "war_step"
  view        GET /ie/war: the war, what the viewer must choose (with the cards it may play:
              private, P13) and what it may do, each with the POST's verdict (P1)

Every function does nothing in a game without game_variables.ie_seq.
"""
import copy
from typing import List, Optional

from sqlalchemy.orm import object_session
from sqlalchemy.orm.attributes import flag_modified

from ... import models as cm
from . import sequence as SEQ
from . import sequence_db as DB
from . import stability as STAB
from . import war as WAR

CARD_PICKS = ("fight", "defend", "aid", "join")


def _de():
    from ... import deck_engine
    return deck_engine


def _die(db, game):
    from ...rng import rng_for
    rng = rng_for(db, game)
    return lambda n, why: rng.die(int(n), why=why)


def auto_on(game) -> bool:
    return SEQ.auto(game.game_variables or {}, "war")


def war(game) -> Optional[dict]:
    return WAR.current({"ie_seq": DB.get(game)}) if game is not None else None


# ── the cards played for a war (13.7, 14.0): from the hand, face up ─────────

def _player(game, power: str):
    return next((p for p in game.players if p.status == "confirmed" and p.faction == power), None)


def cards(db, game, power: str) -> List[cm.CastleGameCardInstance]:
    """The cards power may play for a war budget: action cards of its hand, never a
    mandatory event (13.7) nor a National Goal."""
    pl = _player(game, power)
    if pl is None:
        return []
    de = _de()
    return sorted((i for i in DB._hand(db, game, pl) if i.deck_type == "main" and i.card is not None
                   and not de._is_mandatory(i.card)), key=lambda i: i.id)


def card_info(inst) -> dict:
    return {"nid": inst.card.card_natural_id, "name": inst.card.name, "cp": int(inst.card.ops_value or 0)}


def card_problem(db, game, power: str, iid) -> Optional[str]:
    try:
        iid = int(iid)
    except (TypeError, ValueError):
        return "That card is not in the hand"
    if iid not in {i.id for i in cards(db, game, power)}:
        return f"That card is not one {SEQ.label(power)} may play for the war (in the hand, not a mandatory event, 13.7)"
    return None


def _play_card(db, game, power: str, iid: int, uid, uname) -> dict:
    """The card leaves the hand face up (its CP set the budget and the initiative, 14.3)."""
    from ..common import cards as _cards
    de = _de()
    inst = db.get(cm.CastleGameCardInstance, int(iid))
    info = card_info(inst)
    home = de._is_home(inst.card)
    inst.state = _cards.discard_destination("ie", home)
    if not home:
        inst.held_by_player_id = None
    db.flush()
    pl = _player(game, power)
    de._auto_pass_if_hand_empty(db, game, pl, game.current_turn or 1, uid, uname)
    return info


# ── saving what the engine did ───────────────────────────────────────────────

def _engine(db, game) -> WAR.Engine:
    gv = game.game_variables or {}
    from . import events as EV
    from . import responses as R
    return WAR.Engine(dict(gv, ie_seq=DB.get(game), ie_events_on=EV.live(game), ie_resp_on=R.on(game)), _die(db, game), great_war=bool(gv.get("great_war")))


def _stability(ms: list, eng_stab: List[dict], great_war: bool) -> tuple:
    """Apply the stability changes (N-1), France's Third Republic (33.3). (lines, Austria's losses)."""
    lines, au = [], []
    for s in eng_stab:
        ch = STAB.change(ms, s["power"], s["delta"])
        if ch is None:
            continue
        t = f"{WAR.cap(SEQ.label(s['power']))} stability {ch['from']} → {ch['to']} ({s['why']})"
        after = STAB.after_change(ms, ch, great_war)
        if after["third_republic"]:
            t += "; France becomes the Third Republic (33.3)"
        if after["unstable"]:
            au.append(s["why"])
        lines.append(t)
    return lines, au


def _commit(db, game, eng: WAR.Engine, uid, uname, first: Optional[tuple] = None) -> None:
    was = ((DB.get(game) or {}).get("war") or {}).get("stage")
    gv = dict(game.game_variables or {})
    great = bool(gv.get("great_war"))
    stab_lines, au = _stability(eng.ms, eng.stab, great)
    gv["ie_markers"] = eng.ms
    gv.update(eng.gv_set)
    st = eng.st
    if eng.over:
        st, _done = SEQ.war_over(st, DB.for_good(game))
    gv[SEQ.KEY] = st
    game.game_variables = gv
    flag_modified(game, "game_variables")
    db.flush()
    lines = ([first] if first else []) + list(eng.lines)
    for kind, text, data in lines:
        DB.log(db, game, uid, uname, kind, dict(data or {}, text=text))
    for t in stab_lines:
        DB.log(db, game, uid, uname, "ie_war_step", {"text": t})
    if au:
        from . import end_db as END
        for why in au:
            END.unstable(db, game, uid, uname, why)          # 33.4, where the End Phase's switch is on
    if eng.draws:
        from . import responses as R
        for p in eng.draws:
            R.draw(db, game, p, uid, uname)
    if eng.over:
        DB.sync(db, game, uid, uname)                         # everyone may have passed during the war
        from . import events as EV
        from . import card_rules as CR
        from . import jihad as JIHAD
        JIHAD.war_over(db, game, eng.w, uid, uname)
        CR.asia_stays(db, game, eng.w)
        if (eng.w or {}).get("unify") in WAR.PLAYERS and (EV.live(game) or SEQ.hand(game.game_variables, "war")):      # 22.1.6
            EV.push(db, game, "unification_war", eng.w["unify"], "IE-030", "The Italian war of unification", queue=True)
        bal = (eng.w or {}).get("balance") or {}
        if bal.get("in") and EV.live(game):                   # IE-004: "draw a card at the end of the war", and one it invited
            EV.push(db, game, "balance_end", bal["by"], "IE-004", "Balance of Power", queue=True,
                    invited=[p for p, s in (eng.w.get("joined") or {}).items() if s == "defender" and p != bal["by"]])
    if was != "maneuver" and (eng.w or {}).get("stage") == "maneuver" and not eng.over:
        from . import war_moves as WM
        WM.maneuver_begins(db, game, uid, uname)              # 15.1 (H-18): IE-5b's opening naval battles


def after_war_action(c) -> None:
    """IE-5b's war actions call this after each one (actions.py): a war it ended (the stage
    "ended") goes on to its peace, where the game has "war" in ie_auto."""
    w = war(c.game)
    if w and w.get("stage") == "ended":
        advance(c.db, c.game, c.uid, c.uname)


def advance(db, game, uid, uname, force: bool = False) -> None:
    """The war's automatic steps: where the game has "war" in ie_auto, or the moderator asks."""
    if not DB.on(game) or not WAR.staged(war(game)):
        return
    if not force and not auto_on(game):
        return
    from . import responses as R
    for _ in range(8):
        eng = _engine(db, game)
        eng.run()
        if eng.lines or eng.stab or eng.over or eng.st != DB.get(game) or eng.ms != (game.game_variables or {}).get("ie_markers"):
            _commit(db, game, eng, uid, uname)
        if not eng.want or not WAR.staged(war(game)):
            return
        st = copy.deepcopy(DB.get(game))                      # a moment of the response cards: asked once a war
        st["war"].setdefault("card_windows", []).append(eng.want)
        DB.save(db, game, st)
        if R.offer(db, game, eng.want, {}, uid, uname, then={"do": "war"}):
            return


def window_closed(db, game, uid, uname) -> None:
    """The response cards of a war's moment are answered: the war goes on (whoever set it going)."""
    advance(db, game, uid, uname, force=True)


# ── declaring (the action war_declare) ───────────────────────────────────────

def _printed(db, nid: Optional[str]) -> int:
    """The CP value printed on the card (the catalogue's)."""
    from ... import models as cm
    if not nid:
        return 0
    card = db.query(cm.CastleCard).filter(cm.CastleCard.game_type_code == "ie",
                                          cm.CastleCard.card_natural_id == nid).first()
    return int((card.ops_value if card else 0) or 0)


def _impulse_card(db, st: dict, power: str, w: Optional[dict]) -> dict:
    """The card the war is declared with. Its CP value counts for the war budget and the
    initiative (14.3, 15.4) also where it was played for its event (Otto von Bismarck,
    Russo-Turkish Wars: "using this card's CP value"), which gives the impulse no CP."""
    def row(nid, name, cp, use):
        return {"nid": nid, "name": name, "cp": int(cp or 0) or (_printed(db, nid) if use == "event" else 0)}
    o = SEQ.open_impulse(st)
    if o and o.get("active") == power and o.get("card"):
        cd = o["card"]
        return row(cd.get("nid"), cd.get("name"), cd.get("cp"), cd.get("use"))
    n = (w or {}).get("n")
    e = next((e for e in reversed(st.get("log") or []) if e.get("n") == n and e.get("player") == power
              and e.get("kind") in ("cp", "mandatory", "event")), None) or {}
    return row(e.get("card"), e.get("name"), e.get("cp"), e.get("kind"))


def _legacy(st: Optional[dict], power: str) -> bool:
    """A war declared in the ledger alone (IE-1) by this power, not yet run by IE-5."""
    w = (st or {}).get("war")
    return bool(w) and not WAR.staged(w) and w.get("attacker") == power


def _by_event(st: Optional[dict]) -> bool:
    """The open impulse's card was played for an event that may declare a war (the registry's
    "war" tag): the declaration costs no CP."""
    from .cards import REGISTRY
    cd = (SEQ.open_impulse(st) or {}).get("card") or {}
    c = REGISTRY.get(cd.get("nid"))
    return cd.get("use") == "event" and c is not None and "war" in c.tags


def declare_cp(st: Optional[dict]) -> int:
    """What a declaration takes: all the CP left (12.17; 0 when none is left)."""
    return SEQ.cp_left(st)


def _declare_cost(st: Optional[dict]) -> int:
    """The CP the ledger notes: all those left, at least 1 (12.17) but for an event's war."""
    return SEQ.cp_left(st) or (0 if _by_event(st) else 1)


def declare_problems(c, args: dict) -> List[dict]:
    st = c.st()
    if st is None:
        return [SEQ.problem("12.17", "order", "The sequence is off in this game", hard=True)]
    if st.get("phase") != "action":
        return [WAR.problem("12.17", "Wars are declared in an impulse of the Action Phase (12.17)", hard=True)]
    out: List[dict] = []
    if not _legacy(st, c.power):
        if st.get("war"):
            w = st["war"]
            return [WAR.problem("12.17.2", f"{WAR.cap(SEQ.label(w.get('attacker')))}'s war is under way: one war at a time",
                                hard=True)]
        cost = _declare_cost(st)
        out += [p for p in SEQ.spend_problems(st, c.power, "declare_war", cost) if cost or p["severity"] == "hard"]
        if any(p["severity"] == "hard" for p in out):
            return out
        led = (SEQ.open_impulse(st) or {}).get("cp") or {}
        if int(led.get("spent") or 0) and not _by_event(st):
            out.append(SEQ.problem("12.17", "cp", "All the CP of the card are spent on the declaration of war (12.17): this "
                                                  "impulse has spent some already"))
    upto = args.get("_upto") or "targets"
    if upto not in ("defender", "aim", "targets"):
        upto = "targets"
    gv = dict(c.gv, ie_seq=st)
    return out + WAR.declare_problems(gv, c.power, args, upto=upto)


def declare(c, args: dict) -> dict:
    if args.get("_upto"):
        raise ValueError("A preview is not a declaration")
    st = DB.sync(c.db, c.game, c.uid, c.uname)
    legacy = _legacy(st, c.power)
    card = _impulse_card(c.db, st, c.power, st.get("war"))
    if not legacy:
        cp = _declare_cost(st)
        st, line = SEQ.spend(st, c.power, "declare_war", cp, f"war on {args.get('defender')}")
        DB.save(c.db, c.game, st)
        DB.log(c.db, c.game, c.uid, c.uname, "ie_seq_cp_spent", dict(line, faction=c.power,
                                                                     label=SEQ.ACTIONS["declare_war"][0],
                                                                     left=SEQ.cp_left(st)))
    gv = dict(c.game.game_variables or {}, ie_seq=st)
    tense = WAR.wtt((c.game.game_variables or {}).get("ie_markers") or [])
    w, ms, lines, stab = WAR.declare(gv, c.power, args, card, DB.players(c.game), len(st.get("wars_done") or []) + 1)
    from . import goals as GOALS
    from . import national as NAT       # IE-224 Napoleon's Legacy revealed: 2 stability less lost
    GOALS.reveal_napoleon(c, args)
    stab = NAT.napoleon(c.db, c.game, c.power, args.get("aim"), stab)
    st = copy.deepcopy(st)
    from . import responses as R
    if R.on(c.game):
        w["step"] = "balance"
    st["war"] = w
    eng = WAR.Engine(dict(gv, ie_markers=ms, ie_seq=st), _die(c.db, c.game), great_war=bool(gv.get("great_war")))
    eng.stab = list(stab)
    first = (lines[0][0], lines[0][1], dict(lines[0][2], faction=c.power, completed=legacy))
    eng.lines = list(lines[1:])
    _commit(c.db, c.game, eng, c.uid, c.uname, first=first)
    from . import events as EV
    rose = WAR.wtt((c.game.game_variables or {}).get("ie_markers") or []) > tense
    if not (rose and EV.live(c.game) and DB.crisis_due(c.game)):       # 23.0: else the war waits for the Crisis
        advance(c.db, c.game, c.uid, c.uname)
    if rose:
        EV.tension_rose(c.db, c.game, c.uid, c.uname)          # 9.1.5: the Impulsive Ruler answers to it
    return {"war": WAR.current({"ie_seq": DB.get(c.game)}), "text": first[1]}


# ── the moderator carries the war on (the action war_step) ────────────────────

def step_problems(c, args: dict) -> List[dict]:
    st = c.st()
    w = (st or {}).get("war")
    if not WAR.staged(w):
        return [WAR.problem("12.17.2", "No war run by the server is under way", hard=True)]
    if not c.moderator:
        return [WAR.problem("12.17.2", "The moderator carries the war on", hard=True)]
    if WAR.war_choices(st):
        return [WAR.problem("12.17.2", "A choice of the war waits: it is answered first", hard=True)]
    if w.get("stage") == "maneuver":
        return [WAR.problem("15.0", "The maneuver is played with the war actions; the moderator ends it with "
                                    "\"End the war\" (IE-5b, war_end)", hard=True)]
    if w.get("stage") == "over":
        return [WAR.problem("17.0", "The war is over", hard=True)]
    return []


def step(c, args: dict) -> dict:
    before = copy.deepcopy(DB.get(c.game).get("war"))
    advance(c.db, c.game, c.uid, c.uname, force=True)
    after = WAR.current({"ie_seq": DB.get(c.game)})
    if after == before:
        DB.log(c.db, c.game, c.uid, c.uname, "ie_war_step", {"text": "The moderator carries the war on: nothing to do"})
    return {"war": after}


# ── the choices of a war (answered with end_choice) ──────────────────────────

def is_war_choice(ch: Optional[dict]) -> bool:
    return bool(ch) and str(ch.get("kind") or "").startswith("war_")


def choice_problems(game, ch: dict, args: dict) -> List[dict]:
    rule = ch.get("rule") or "12.17.2"
    picks = (args or {}).get("picks")
    why = WAR.options_problem(ch, picks)
    if why:
        return [SEQ.problem(rule, "order", why, hard=True)]
    pick = picks[0]
    iid = (args or {}).get("card")
    if ch.get("card") and pick in CARD_PICKS:
        if iid is not None:
            bad = card_problem(object_session(game), game, ch["who"], iid)
            if bad:
                return [SEQ.problem(rule, "order", bad, hard=True)]
        elif pick == "join":
            return [SEQ.problem("14.0", "order", "Joining a war takes a card from your hand for the war budget (14.0)",
                                hard=True)]
        elif WAR.readings(game.game_variables or {})["defender_card"] == "required":
            return [WAR.problem("13.7", "The defender plays a card for the war budget (13.7)", reading=True)]
    elif iid is not None:
        return [SEQ.problem(rule, "order", "No card goes with this answer", hard=True)]
    return []


def _ships_box(db, game, ch: dict, box: str, uid, uname, by_default: bool) -> dict:
    """19.11 (war_extra.py): the owner of the displaced ships says which box they go to."""
    from . import war_extra as EX
    st = copy.deepcopy(DB.get(game))
    st["pending"] = [x for x in st.get("pending") or [] if x.get("id") != ch["id"]]
    DB.save(db, game, st)
    text = EX.ships_displaced(db, game, ch, box, uid, uname) + (" [by default]" if by_default else "")
    DB.log(db, game, uid, uname, "ie_war_choice", {"text": text, "id": ch["id"], "kind": ch["kind"], "who": ch.get("who"),
                                                   "picks": [box], "default": by_default})
    return {"text": text}


def answer(db, game, ch: dict, picks: List[str], iid, uid, uname, by_default: bool = False) -> dict:
    if ch.get("kind") == "war_j9":
        return _ships_box(db, game, ch, picks[0], uid, uname, by_default)
    eng = _engine(db, game)
    info = None
    if iid is not None and ch.get("card") and picks and picks[0] in CARD_PICKS:
        info = _play_card(db, game, ch["who"], int(iid), uid, uname)
        eng = _engine(db, game)                  # (the hand emptied may have passed the player)
    text = eng.answer(ch, list(picks), info)
    if by_default:
        text += " [by default]"
    _commit(db, game, eng, uid, uname, first=("ie_war_choice", text, {"id": ch["id"], "kind": ch.get("kind"),
                                                                      "who": ch.get("who"), "picks": list(picks),
                                                                      "card": info, "default": by_default}))
    advance(db, game, uid, uname)
    return {"text": text}


# ── the war panel (GET /ie/war) ──────────────────────────────────────────────

def _answers(c, ch: dict, option) -> List[dict]:
    """Each whole answer of a choice the viewer may send, with the POST's verdict (P1). A
    choice of several picks offers its default; the form composes the rest."""
    out = []
    if int(ch.get("pick") or 1) > 1:
        return [option(c, "end_choice", {"id": ch["id"], "picks": list(ch.get("default") or [])}, "The default picks")]
    hand = cards(c.db, c.game, ch["who"]) if ch.get("card") and (c.moderator or ch["who"] == c.power) else []
    for o in ch.get("options") or []:
        if ch.get("card") and o["id"] in CARD_PICKS:
            for inst in hand:
                i = card_info(inst)
                out.append(option(c, "end_choice", {"id": ch["id"], "picks": [o["id"]], "card": inst.id},
                                  f"{o['label']}: {i['name']} ({i['nid']}, {i['cp']} CP)"))
            if o["id"] == "join":
                continue
        out.append(option(c, "end_choice", {"id": ch["id"], "picks": [o["id"]]}, o["label"]))
    return out


def view(c) -> dict:
    from . import actions as A
    st = c.st()
    gv = c.gv
    if st is None:
        return {"on": False}
    w = (st or {}).get("war")
    out = {"on": True, "power": c.power, "moderator": c.moderator, "auto": auto_on(c.game),
           "mode": SEQ.mode(gv, WAR.GROUP), "readings": WAR.readings(gv), "phase": st.get("phase"),
           "war": copy.deepcopy(w) if w else None, "staged": WAR.staged(w), "wars_done": list(st.get("wars_done") or []),
           "labels": {"aims": WAR.AIMS, "stages": WAR.LABEL_STAGE, "victory": WAR.VICTORY_LABEL}}
    b = _board()
    out["names"] = {"powers": {p: WAR.pname(b, p) for p in list(WAR.defenders(gv, b)) + ["italy"]},
                    "spaces": {t: WAR.sname(b, t) for t in ((w or {}).get("targets") or [])}}
    mine = []
    for ch in st.get("pending") or []:
        if ch.get("what") != "choice" or not (is_war_choice(ch) or str(ch.get("id") or "").startswith("war")):
            continue
        if not (c.moderator or ch.get("who") == c.power):
            continue
        mine.append(dict(ch, answers=_answers(c, ch, A._option)))
    out["choices"] = mine
    o = SEQ.open_impulse(st)
    if (o and o.get("active") == c.power and not w) or _legacy(st, c.power):
        ds = []
        for d in WAR.defenders(gv):
            if d == c.power:
                continue
            ds.append(A._option(c, "war_declare", {"defender": d, "_upto": "defender"}, WAR.pname(_board(), d)))
        from . import goals as GOALS
        out["declare"] = {"defenders": ds, "aims": [{"id": k, "label": v} for k, v in WAR.AIMS.items()],
                          "cp": declare_cp(st), "by_event": bool(_by_event(st)),
                          "forbid": bool(WAR.TERMS.of(dict(gv, ie_seq=st)).get("forbid")), "completing": _legacy(st, c.power),
                          "reveal_ng": GOALS.napoleon_hidden(c.db, c.game, c.power)}
    if w and w.get("stage") == "maneuver":
        from . import war_loose as LOOSE
        out["negotiate"] = LOOSE.negotiate_view(c, w, A._option)      # 15.5, H-32: the terms of a negotiated peace
    if c.moderator and w:
        out["step"] = A._option(c, "war_step", {}, "Carry the war on")
        out["over"] = A._option(c, "war_over", {}, "End the war by hand, with no peace")
    return out


def _board():
    from .control import real
    return real()


def targets(c, defender: str, aim: str, beneficiary: Optional[str] = None) -> dict:
    """The candidate targets of a war on `defender` for `aim`, each judged as the POST would
    judge a declaration naming it alone (P1); and the aim's own verdict."""
    from . import actions as A
    from .relations import relations
    b = _board()
    gv = c.gv
    base = {"defender": defender, "aim": aim}
    if beneficiary:
        base["beneficiary"] = beneficiary
    aim_v = A._option(c, "war_declare", dict(base, _upto="aim"), WAR.AIMS.get(aim, aim))
    rel = relations(dict(gv, ie_seq=dict(DB.get(c.game) or {}, war=None)), board=b)
    side = WAR.defender_side(rel, defender) if defender else set()
    from . import war_terms as TERMS
    base_gv = dict(gv, ie_seq=DB.get(c.game))
    t = TERMS.of(base_gv)
    two = int(t.get("powers") or 1) > 1 and aim in (t.get("two_aims") or WAR.AIMS) and defender
    if two:                                          # IE-001, IE-006: a second power's spaces too
        mine = WAR.defender_side(rel, c.power)
        side = side | {rel.ctl.owner(s) for s in b.spaces if rel.ctl.owner(s) not in mine
                       and (aim != "unification" or not WAR.target_problems(rel, c.power, rel.ctl.owner(s) or "", aim, [s], None, base_gv))}
        side.discard(None)
    cands = sorted(s for s in b.spaces if rel.ctl.owner(s) in side
                   or (aim == "liberation" and b.spaces[s].get("home") == c.power and rel.ctl.owner(s) != c.power))
    out = [A._option(c, "war_declare", dict(base, targets=[s]), WAR.sname(b, s)) for s in cands]
    return {"aim": aim_v, "targets": out}
