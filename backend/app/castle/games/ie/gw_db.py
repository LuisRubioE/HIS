"""Imperial Elegy, phase IE-7: the Crisis and the Great War (gw.py) against the database, in the
reduced form the design recommends (docs/CASTLE_IE_REGLAS_DISENO.md, IE-7): the server keeps the
books and, since, does what the table did by hand (gw_left.py, gw_build.py, gw_col.py, gw_join.py, gw_out.py,
gw_order.py, gw_trench.py), asking where a player chooses (gw_ask.py); the panel says what else to remember.

The Great War's own sequence is a small state machine in ie_seq["gw"] (relations.py reads its
"sides"; the sequence of play itself stands still once great_war is set, sequence.is_on):

  v, stage      outbreak -> planning -> maneuver -> winter -> planning ... -> over
  war_turn      the GW turn it is for (game_variables.war_turn, deck_engine's track)
  done          the steps of the stage already made
  sides         {"ta": [...], "te": [...]} the powers at war; neutral: the neutral players
  order         the GW turn order (25.7): the players alternating by alliance, then the US, Italy
  chosen        {alliance: True} the alliances that gave their order (held secretly until both
                have: CastleGameState.extra_state["ie_gw_orders"], never in the public variables)
  budget        the Planning Step's budgets (26.2); bonus_cp: what the next planning adds
  given         who gave 1 CP to an ally this planning (26.2)
  surrendered   the powers out of the war (30.1)
  crisis        the crisis roll that started it (23.0), if one did
  notes         the stage's reminders (without "gw" in ie_auto, what the table does by hand): [{id, rule, text}]
  slots         the GW turn order with the bonus impulses in their places (25.7.1, gw_order.py)
  maneuver_over the Maneuver Step ended (27.7): the winter comes next

During the Maneuver Step the GW is played with IE-5b's war actions (war_moves.py): ie_seq["war"]
holds a war {"kind": "gw", "stage": "maneuver", sides, initiative (the GW order), budget...}, so
march, rail, deploy, naval moves, land battles, JNO, pass and done are the same actions, with the
map's panel and its verdicts; this module adds the GW's own checks (gw_problems) and its own
actions (27.5: refit, draft, elite corps, refit a fleet: gw_build.py; without "gw" in ie_auto they are
declared and the units are changed by hand).

What the server does BY ITSELF (the outbreak's steps, the deal of GW cards, the budgets, the
order, the move to the winter and to the next GW turn, surrenders) is behind SEQ.auto(gv, "gw").
A game without it sees nothing new: the moderator starts the GW's sequence from the panel
(gw_start) and carries each step on (gw_step). A game without the sequence: nothing at all.

Actions (actions.py; one validator each, P1): gw_crisis (23.0, before the GW), gw_start, gw_step,
gw_action, gw_trench (28.1.1), gw_surrender (30.1), gw_bonus (29.2.1), gw_impulse (whose GW
impulse it is: the bonus impulses of 25.7.1, a correction). Choices (end_choice): gw_side (23.5),
gw_will (25.6), gw_order (25.7), gw_give (26.2), gw_neutral (29.3).
"""
import copy
from typing import Dict, List, Optional, Tuple

from sqlalchemy.orm.attributes import flag_modified

from ... import models as cm
from . import gw as G
from . import gw_order as ORDER
from . import sequence as SEQ
from . import sequence_db as DB
from . import tables as T

GROUP = "gw"
AUTO = "gw"
SECRET = "ie_gw_orders"
CRISIS = "ie_crisis"            # game_variables: the last crisis roll (P-1 to P-4)
IC_USED = "ie_crisis_ic"        # an International Conference happened (once per game)
KINDS = ("gw_crisis", "gw_start", "gw_step", "gw_action", "gw_declare", "gw_trench", "gw_surrender", "gw_bonus", "gw_say", "gw_impulse",
         "gw_combat")
LABEL = {"gw_crisis": "Roll on the Crisis table (23.0)", "gw_start": "Start the Great War's sequence (IE-7)",
         "gw_step": "Carry the Great War on", "gw_action": "A Great War action (27.5)",
         "gw_declare": "Declare war on a neutral power (32.4)", "gw_trench": "Set a trench battle marker (28.1.1)", "gw_surrender": "A power surrenders (30.1)",
         "gw_bonus": "Bonus CP for the next Planning Step (29.2.1)", "gw_impulse": "Whose GW impulse it is (25.7.1)",
         "gw_say": "A say in your alliance's choices in the Colonial War (29.2)",
         "gw_combat": "Place a GW combat card in front of a power (26.1)"}
CHOICES = ("gw_card", "gw_minor", "gw_side", "gw_will", "gw_order", "gw_give", "gw_neutral", "gw_ukec", "gw_combat_give")
T_DRM = int(T.CRISIS_DRM.get("IE-067") or 0)         # International Conference (23.0)


def _de():
    from ... import deck_engine
    return deck_engine


def _left():
    from . import gw_left        # the GW's leftovers (25.6, 26.1, 27.1, 27.4, 33.2)
    return gw_left


def _die(db, game):
    from ...rng import rng_for
    rng = rng_for(db, game)
    return lambda n, why: rng.die(int(n), why=why)


def _soft(rule: str, msg: str, reading: bool = False) -> dict:
    return SEQ.problem(rule, GROUP, msg, reading=reading)


def _hard(rule: str, msg: str) -> dict:
    return SEQ.problem(rule, GROUP, msg, hard=True)


def map_on(gv: dict) -> bool:
    return bool(gv.get("ie_board")) and isinstance(gv.get("ie_markers"), list)


def seq_game(game) -> bool:
    """A game with the sequence of play (ie_seq), whether or not it stands still."""
    return game is not None and game.game_type_code == "ie" and SEQ.state(game.game_variables or {}) is not None


def state(game) -> Optional[dict]:
    """The GW's sequence, when it runs: the Great War begun, the sequence and its ie_seq["gw"]."""
    if not seq_game(game) or game.status != "active" or not (game.game_variables or {}).get("great_war"):
        return None
    gw = (DB.get(game) or {}).get("gw")
    return gw if isinstance(gw, dict) and gw.get("v") == G.VERSION else None


def on(game) -> bool:
    return state(game) is not None


def auto_on(game) -> bool:
    return SEQ.auto(game.game_variables or {}, AUTO)


def maneuver_on(game) -> bool:
    """The GW's Maneuver Step: IE-5b's war actions and routes work on its war."""
    gw = state(game)
    w = (DB.get(game) or {}).get("war") if gw else None
    return bool(gw) and gw.get("stage") == "maneuver" and isinstance(w, dict) and w.get("kind") == "gw" \
        and w.get("stage") == "maneuver"


def takes(game, kind: str) -> bool:
    """actions.act: the kinds a game in the Great War accepts while the sequence stands still."""
    if game is None or not (game.game_variables or {}).get("great_war") or not seq_game(game):
        return False
    if kind == "gw_start":
        return True
    if not on(game):
        return False
    from . import war_moves as WM
    if kind in WM.KINDS:
        return maneuver_on(game)
    return kind in KINDS or kind == "end_choice"


def war_state(game) -> Optional[dict]:
    """war_moves._fresh in the GW (the sequence stands still: no sync)."""
    return DB.get(game) if maneuver_on(game) else None


def _save(db, game, gw: dict, war=False) -> None:
    """war: also the GW's war in ie_seq["war"] (None: take it away)."""
    st = copy.deepcopy(DB.get(game))
    st["gw"] = gw
    if war is not False:
        if war is None:
            st.pop("war", None)
        else:
            st["war"] = war
    DB.save(db, game, st)


def _markers(game) -> list:
    return copy.deepcopy((game.game_variables or {}).get("ie_markers") or [])


def _save_markers(db, game, ms: list, **more) -> None:
    gv = dict(game.game_variables or {})
    gv["ie_markers"] = ms
    gv.update(more)
    game.game_variables = gv
    flag_modified(game, "game_variables")
    db.flush()
    for k in ("ie_war_world", "ie_move_world", "ie_build_board"):
        db.info.pop(k, None)


def _set_gv(db, game, **kw) -> None:
    gv = dict(game.game_variables or {})
    gv.update(kw)
    game.game_variables = gv
    flag_modified(game, "game_variables")
    db.flush()


def _line(db, game, uid, uname, action: str, text: str, **data) -> None:
    DB.log(db, game, uid, uname, action, dict(data, text=text))


def _warn(db, game, uid, uname, text: str, **data) -> None:
    DB.log(db, game, uid, uname, "ie_gw_warning", dict(data, text=text))


def _players(game) -> List[str]:
    return [p for p in DB.players(game)]


def _player(game, power: str):
    return next((p for p in game.players if p.status == "confirmed" and p.faction == power), None)


def _rel(game):
    from .relations import relations
    return relations(game.game_variables or {})


def _ctl(game):
    from .control import Control
    return Control((game.game_variables or {}).get("ie_markers") or [])


def _secret(db, game) -> dict:
    s = _de()._get_state(db, game.id)
    return dict(((s.extra_state or {}) if s else {}).get(SECRET) or {})


def _set_secret(db, game, val: Optional[dict]) -> None:
    s = _de()._get_state(db, game.id)
    if s is None:
        return
    es = dict(s.extra_state or {})
    if val is None:
        es.pop(SECRET, None)
    else:
        es[SECRET] = val
    s.extra_state = es
    flag_modified(s, "extra_state")
    db.flush()


def _hand(db, game, power: str, deck: str) -> List[cm.CastleGameCardInstance]:
    pl = _player(game, power)
    if pl is None:
        return []
    return [i for i in DB._hand(db, game, pl) if i.deck_type == deck]


def _note(gw: dict, nid: str, rule: str, text: str) -> None:
    gw.setdefault("notes", [])
    if not any(n.get("id") == nid for n in gw["notes"]):
        gw["notes"].append({"id": nid, "rule": rule, "text": text})


# ── the choices (in the sequence's pending list, answered with end_choice) ──

def _choices(game) -> List[dict]:
    return [p for p in (DB.get(game) or {}).get("pending") or []
            if p.get("what") == "choice" and str(p.get("kind") or "").startswith("gw_")]


def _open_choices(db, game, new: List[dict]) -> None:
    if not new:
        return
    st = copy.deepcopy(DB.get(game))
    st["pending"] = list(st.get("pending") or []) + new
    DB.save(db, game, st)


def _close_choice(db, game, cid: str) -> None:
    st = copy.deepcopy(DB.get(game))
    st["pending"] = [p for p in st.get("pending") or [] if not (p.get("what") == "choice" and p.get("id") == cid)]
    DB.save(db, game, st)


def _choice(gw: dict, kind: str, who: str, rule: str, msg: str, options: List[dict], default: List[str],
            pick: int = 1, data: Optional[dict] = None) -> dict:
    return {"what": "choice", "id": f"gw{gw.get('war_turn', 0)}.{kind}.{who}", "who": who, "kind": kind,
            "rule": rule, "msg": msg, "options": options, "pick": pick, "default": default, "data": data or {}}


def choice_problems(game, ch: dict, args: dict) -> List[dict]:
    picks = list((args or {}).get("picks") or [])
    ids = [o["id"] for o in ch.get("options") or []]
    n = int(ch.get("pick") or 1)
    if len(picks) != n or len(set(picks)) != len(picks):
        return [_hard(ch.get("rule") or "", f"Choose {n} of the options ({ch.get('rule')})")]
    bad = [x for x in picks if x not in ids]
    if bad:
        return [_hard(ch.get("rule") or "", f"Not an option: {', '.join(map(str, bad))}")]
    if ch.get("kind") == "gw_card" and picks == ["play"]:
        from sqlalchemy.orm import object_session
        inst = next(iter(_hand(object_session(game), game, ch["who"], "gw")), None)
        if inst is None or inst.card.card_natural_id not in NEUTRAL_EVENTS:
            return [_hard("27.4", "Your GW card has no event to play now (27.4): keep it")]
    return []


def answer(db, game, ch: dict, picks: List[str], uid, uname, by_default: bool = False) -> dict:
    """A GW choice answered (end_db hands the "gw_" kinds here)."""
    gw = copy.deepcopy(state(game) or {})
    kind, who, d = ch.get("kind"), ch.get("who"), ch.get("data") or {}
    _close_choice(db, game, ch["id"])
    text, after = "", None
    if kind == "gw_side":
        a = picks[0]
        gw["sides"][a] = list(gw["sides"].get(a) or []) + [who]
        gw["neutral"] = [p for p in gw.get("neutral") or [] if p != who]
        text = f"{G.cap(G.name(who))}, drawn in by the crisis, joins {G.ALLIANCE_LABEL[a]} (23.5)"
    elif kind == "gw_will":
        ms = _markers(game)
        for t in picks if auto_on(game) else ():             # a marker off its track counts as at 0 (READING, 25.6)
            if G.at(G._one(ms, f"{who}_{t}")) is None:
                ms[:] = [m for m in ms if m.get("type") != f"{who}_{t}"] + [
                    {"kind": "piece", "type": f"{who}_{t}", "space": f"pd.{who}.{t}.0"}]
        done = [G.boost(ms, who, t) for t in picks]
        from . import gw_left as LEFT           # 25.6: the bonus reserve placed by the server ("gw" in ie_auto)
        for r in done:
            if r.get("maxed"):
                r["placed"] = LEFT.bonus_reserve(game, ms, who, r["track"])
        _save_markers(db, game, ms)
        bits = []
        for r in done:
            if r.get("maxed") and r.get("placed"):
                bits.append(r["placed"])
            elif r.get("maxed"):
                bits.append(f"{r['track']} already at its top: a bonus reserve instead, placed by hand (25.6)")
            elif r.get("missing"):
                bits.append(f"{r['track']}: no marker on the track, moved by hand")
            else:
                bits.append(f"{r['track']} {r['from']} → {r['to']}")
        text = f"{G.cap(G.name(who))}'s National Will (25.6): " + "; ".join(bits)
    elif kind == "gw_minor":
        text = _minor_joins(db, game, gw, d["minor"], picks[0])
    elif kind == "gw_card":
        gw["neutral_q"] = [p for p in gw.get("neutral_q") or [] if p != who]
        text = f"{G.cap(G.name(who))}, neutral, " + ("plays its GW card (27.4)" if picks[0] == "play" else "keeps its GW card (27.4)")
    elif kind == "gw_order":
        a = d.get("alliance")
        sec = _secret(db, game)
        sec[a] = list(next(o["order"] for o in ch["options"] if o["id"] == picks[0]))
        _set_secret(db, game, sec)
        gw.setdefault("chosen", {})[a] = True
        text = f"{G.cap(G.ALLIANCE_LABEL[a])} has set the order of its players (25.7: secret until both alliances have)"
    elif kind == "gw_give":
        to = picks[0]
        if to != "keep":
            b = gw.setdefault("budget", {})
            b[who] = int(b.get(who) or 0) - 1
            b[to] = int(b.get(to) or 0) + 1
            gw.setdefault("given", {})[who] = to
            _wb_markers(db, game, b)
            text = f"{G.cap(G.name(who))} gives 1 CP of its budget to {G.name(to)} (26.2): {b[who]} and {b[to]} now"
        else:
            text = f"{G.cap(G.name(who))} keeps its budget ({(gw.get('budget') or {}).get(who)} CP, 26.2)"
    elif kind in ("gw_ukec", "gw_combat_give"):
        from . import gw_left as LEFT           # 25.6.1, 26.1
        text = LEFT.answer(db, game, gw, ch, picks)
    elif kind == "gw_neutral":
        p = picks[0]
        if p in ("join_ta", "join_te") and auto_on(game):
            from . import gw_join as JOIN
            a = p[-2:]
            JOIN.enters(gw, None, _markers(game), who, a)
            text = f"{G.cap(G.name(who))} joins {G.ALLIANCE_LABEL[a]} (29.3)"
            after = ("gw_joined", {"side": a})
        elif p in ("join_ta", "join_te"):
            a = p[-2:]
            gw["sides"][a] = list(gw["sides"].get(a) or []) + [who]
            gw["neutral"] = [x for x in gw.get("neutral") or [] if x != who]
            players = [x for x in gw.get("order") or [] if x in G.PLAYERS]
            rest = [x for x in gw.get("order") or [] if x not in G.PLAYERS]
            gw["order"] = players + [who] + rest      # READING: the last place of the players' order
            text = (f"{G.cap(G.name(who))} joins {G.ALLIANCE_LABEL[a]} (29.3): the last place of the players' order; "
                    "its free redeploy and deployment, its alliance marker and the bonus impulses are the table's")
        elif p.startswith("give:"):
            to = p[5:]
            gw.setdefault("bonus_cp", {})[to] = int((gw.get("bonus_cp") or {}).get(to) or 0) + 1
            text = (f"{G.cap(G.name(who))} stays neutral and gives 1 CP to {G.name(to)} for the next Planning Step "
                    "(29.3); its free redeploy is the table's")
        else:
            text = f"{G.cap(G.name(who))} stays neutral (29.3)"
            after = ("gw_stays", {}) if auto_on(game) else None
        q = list((gw.get("winter") or {}).get("queue") or [])
        if who in q:
            q.remove(who)
        gw.setdefault("winter", {})["queue"] = q
    if by_default:
        text += " [by default]"
    _save(db, game, gw)
    _line(db, game, uid, uname, "ie_gw_choice", text, id=ch["id"], choice=kind, who=who,
          picks=(["(secret)"] if kind == "gw_order" else list(picks)), default=by_default)
    if after:
        from . import gw_ask as ASK
        ASK.push(db, game, after[0], "29.3", f"{G.cap(G.name(who))} {'joins the Great War' if after[1] else 'stays neutral'}",
                 who=who, power=who, **after[1])
        ASK.EV.run(db, game, uid, uname)
    elif kind == "gw_neutral" and not auto_on(game):
        _next_neutral(db, game)
    if kind == "gw_card" and picks[0] == "play":
        inst = next(iter(_hand(db, game, who, "gw")), None)
        _de().play_card(db, game, _player(game, who), inst, "event", uid, uname, "A neutral power's card (27.4)")
    run(db, game, uid, uname)
    return {"text": text}


def _minor_joins(db, game, gw: dict, minor: str, p: str) -> str:
    """A minor power enters the war as p's ally (23.3, 32.4)."""
    from . import events as EV
    v = EV.View(db, game)
    out = EV.set_ally(v, p, minor)
    _save_markers(db, game, v.ms)
    (gw.get("stay_out") or {}).pop(minor, None)
    return f"{EV.cap(EV.pname(minor))} joins the war on the side of {G.name(p)}: " + "; ".join(out)


def resync(db, game) -> None:
    """The moderator has moved markers: a minor kept out of the war (25.2.1) is so only as the ally it had
    when the war broke out; its ally marker taken off and placed again brings it in (32.4)."""
    gw = state(game)
    out = (gw or {}).get("stay_out")
    if not out:
        return
    now = _rel(game).allies
    keep = {mi: p for mi, p in out.items() if now.get(mi) == p}
    if keep != out:
        _save(db, game, dict(copy.deepcopy(gw), stay_out=keep))


# ── 27.4: the neutral players' cards, after the belligerents ─────────────────

NEUTRAL_EVENTS = ("IE-301", "IE-302", "IE-305", "IE-307", "IE-308", "IE-309")


def _neutral_cards(db, game, gw: dict) -> bool:
    """Asks the next neutral player with a GW card for its event. False: nobody is left (or by hand)."""
    from . import events as EV
    if not EV.gw_live(game):
        return False
    if gw.get("neutral_q") is None:
        gw["neutral_q"] = [p for p in G.PLAYERS if p in (gw.get("neutral") or []) and _hand(db, game, p, "gw")]
        _save(db, game, gw)
    q = gw["neutral_q"]
    if not q:
        return False
    _open_choices(db, game, [_choice(gw, "gw_card", q[0], "27.4", f"{G.cap(G.name(q[0]))}, neutral: play your GW card for "
                                     "its event, now that the powers at war have gone? (27.4)",
                                     [{"id": "keep", "label": "Keep it"}, {"id": "play", "label": "Play it for its event"}],
                                     ["keep"])])
    return True


# ── the crisis (23.0 to 23.5, P-1 to P-4): before the Great War ──────────────

def wtt(gv: dict) -> int:
    return G.at(G._one(gv.get("ie_markers") or [], "wtt")) or 0


def _last_event(st: Optional[dict]) -> Optional[str]:
    """The card of the impulse under way or the last impulse, for the Crisis row by default."""
    o = (st or {}).get("impulse") or {}
    nid = ((o.get("card") or {}).get("nid")) if isinstance(o, dict) else None
    if nid:
        return nid
    for x in reversed((st or {}).get("log") or []):
        if x.get("card"):
            return x["card"]
    return None


def crisis_problems(c, args: dict) -> List[dict]:
    gv = c.gv
    if gv.get("great_war"):
        return [_hard("23.0", "The Great War has begun: no more crisis rolls")]
    if not map_on(gv):
        return [_hard("—", "The map is not in use in this game")]
    if not DB.on(c.game):
        return [_hard("—", "The sequence is off in this game")]
    group = (args or {}).get("row")
    if group not in G.crisis_groups():
        return [_hard("23.0", "Which row of the Crisis table: the event that took World Tension to 5 (23.0)")]
    out = []
    w = wtt(gv)
    if w < 5:
        out.append(_soft("23.0", f"World Tension is {w}: the Crisis roll comes when it reaches 5 (3.7, 23.0)"))
    last = gv.get(CRISIS) or {}
    if last.get("gw") and not gv.get("great_war"):
        out.append(_soft("23.0", "The crisis already rolled the Great War: detonate it from the Great War box"))
    st = c.st()
    a = SEQ.active(st)
    if a and a != c.power and not c.moderator:
        out.append(SEQ.problem("23.0", "order", f"The active player rolls the crisis (4.9.3): it is {SEQ.label(a)}'s "
                                                "impulse"))
    if (args or {}).get("conference") and group == "impulsive_ruler":
        out.append(_soft("23.0", "International Conference (IE-067) cannot be played against Impulsive Ruler"))
    return out


def crisis_apply(c, args: dict) -> dict:
    db, game = c.db, c.game
    gv = game.game_variables or {}
    group = args["row"]
    drm = T_DRM if args.get("conference") and group != "impulsive_ruler" else 0
    rel = _rel(game)
    r = G.roll_crisis(group, _die(db, game), gv.get("ie_markers") or [], rel.allies,
                      ic_used=bool(gv.get(IC_USED)), drm=drm, balkan=SEQ.auto(gv, "gw"))
    if args.get("involved") is not None:             # 23.5: the powers of the Moroccan Crisis and the 'Urabi Revolt
        r["involved"] = [p for p in args["involved"] if p in G.PLAYERS]
    r["turn"] = game.current_turn or 1
    r["by"] = c.power
    text = r["text"]
    more = {CRISIS: r}
    if r["ic"]:
        ms = _markers(game)
        m = G._one(ms, "wtt")
        if m is not None:
            m["space"] = f"wtt.{T.IC_WTT_RESET}"
        more[IC_USED] = True
        _save_markers(db, game, ms, **more)
    else:
        _set_gv(db, game, **more)
    detonate = r["gw"] and SEQ.auto(gv, AUTO)
    if r["gw"] and not detonate:
        text += ". Detonate the Great War from the Great War box"
    _line(db, game, c.uid, c.uname, "ie_gw_crisis", text, faction=c.power, crisis=r)
    if detonate:
        _de().ie_detonate_great_war(db, game, c.uid, c.uname)
    return {"crisis": r, "text": text, "great_war": bool((game.game_variables or {}).get("great_war"))}


def crisis_view(c) -> Optional[dict]:
    from . import responses as R                 # "asked": International Conference is asked for in private
    gv = c.gv
    if gv.get("great_war") or not map_on(gv):
        return None
    w = wtt(gv)
    last = gv.get(CRISIS)
    if w < 5 and not (last and last.get("turn") == (c.game.current_turn or 1)):
        return None
    st = c.st()
    default = G.crisis_group_of(_last_event(st))
    rows = []
    for g in G.crisis_groups():
        args = {"row": g}
        why, warns = SEQ.judge(crisis_problems(c, args), gv, c.moderator)
        rows.append({"row": g, "label": G.crisis_label(g), "cards": list(G.crisis_groups()[g][0]["cards"]),
                     "ok": why is None, "why": why, "warn": warns, "default": g == default})
    return {"wtt": w, "rows": rows, "default": default, "last": last, "ic_used": bool(gv.get(IC_USED)),
            "conference_drm": T_DRM, "asked": R.on(c.game)}


# ── starting the GW's sequence (the outbreak, 25.0) ──────────────────────────

def _fresh(game) -> dict:
    gv = game.game_variables or {}
    return {"v": G.VERSION, "stage": "outbreak", "war_turn": int(gv.get("war_turn") or 0), "done": [],
            "sides": {"ta": [], "te": []}, "neutral": [], "order": [], "chosen": {}, "budget": {},
            "bonus_cp": {}, "given": {}, "surrendered": [], "crisis": gv.get(CRISIS), "notes": [],
            "maneuver_over": False}


def on_outbreak(db, game, uid, uname) -> None:
    """deck_engine.ie_detonate_great_war: with "gw" in ie_auto the GW's sequence starts by
    itself. Nothing in any other game."""
    if not seq_game(game) or not auto_on(game) or not (game.game_variables or {}).get("great_war"):
        return
    if on(game):
        return
    _begin(db, game, uid, uname)
    run(db, game, uid, uname)


def _begin(db, game, uid, uname) -> None:
    st = copy.deepcopy(DB.get(game))
    if st.pop("war", None):                          # a peacetime war under way ends in the Great War (23.0)
        st["pending"] = [c for c in st.get("pending") or [] if not str(c.get("kind") or "").startswith("war_")]
        DB.save(db, game, st)
    _save(db, game, _fresh(game))
    _line(db, game, uid, uname, "ie_gw_step", "The Great War's sequence begins: the Outbreak (25.0)", stage="outbreak")


def start_problems(c, args: dict) -> List[dict]:
    gv = c.gv
    if not gv.get("great_war"):
        return [_hard("24.1", "The Great War has not begun")]
    if not map_on(gv):
        return [_hard("—", "The map is not in use in this game")]
    if on(c.game):
        return [_hard("—", "The Great War's sequence is running already")]
    if not c.moderator:
        return [_hard("—", "The moderator starts the Great War's sequence")]
    return []


def start_apply(c, args: dict) -> dict:
    _begin(c.db, c.game, c.uid, c.uname)
    run(c.db, c.game, c.uid, c.uname, force=True)
    return {"stage": (state(c.game) or {}).get("stage")}


def step_problems(c, args: dict) -> List[dict]:
    if not on(c.game):
        return [_hard("—", "The Great War's sequence is not running")]
    if not c.moderator:
        return [_hard("—", "The moderator carries the Great War on")]
    gw = state(c.game)
    if gw.get("stage") == "over":
        return [_hard("31.0", "The Great War is over")]
    if _choices(c.game):
        who = ", ".join(sorted({SEQ.label(x.get("who")) for x in _choices(c.game)}))
        return [_hard("—", f"A choice of the Great War waits for {who}")]
    if gw.get("stage") == "maneuver" and not _maneuver_done(c.game, gw):
        return [_hard("27.7", "The Maneuver Step goes on: it ends when every power has passed in a row or has no "
                              "budget left (27.7)")]
    return []


def step_apply(c, args: dict) -> dict:
    run(c.db, c.game, c.uid, c.uname, force=True)
    return {"stage": (state(c.game) or {}).get("stage")}


# ── the machine ──────────────────────────────────────────────────────────────

def run(db, game, uid, uname, force: bool = False) -> None:
    """The GW's automatic steps, until a player must act or choose: where the game has "gw" in
    ie_auto, or the moderator asks (gw_step)."""
    if not on(game) or (not force and not auto_on(game)):
        return
    for _ in range(60):
        gw = state(game)
        if gw is None or gw.get("stage") == "over" or _choices(game) or _held(game):
            return
        fn = {"outbreak": _outbreak, "planning": _planning, "maneuver": _maneuver, "winter": _winter}[gw["stage"]]
        if not fn(db, game, copy.deepcopy(gw), uid, uname):
            return


def _held(game) -> bool:
    """A card's event or a response is under way: nothing else moves."""
    from . import events as EV
    from . import responses as R
    return EV.waiting(game) or bool(R.windows(game))


def _next_of(gw: dict, steps: Tuple[str, ...]) -> Optional[str]:
    return next((s for s in steps if s not in (gw.get("done") or [])), None)


def _mark(gw: dict, s: str) -> None:
    gw["done"] = list(gw.get("done") or []) + [s]


def _stage(db, game, gw: dict, stage: str, uid, uname, text: str, war=False) -> None:
    gw.update(stage=stage, done=[], notes=[])
    _save(db, game, gw, war=war)
    _line(db, game, uid, uname, "ie_gw_step", text, stage=stage, war_turn=gw.get("war_turn"))


def _ask(db, game, gw: dict, s: str, fn: str, rule: str, name: str, uid, uname, **data) -> bool:
    """A step that is one of gw_ask.py's procedures: marked done, then begun (the machine waits for it)."""
    from . import gw_ask as ASK
    _mark(gw, s)
    _save(db, game, gw)
    ASK.push(db, game, fn, rule, name, **data)
    ASK.EV.run(db, game, uid, uname)
    return True


# empty, crisis, rebels and rapid: with "gw" in ie_auto
OUTBREAK = ("discard", "empty", "sides", "crisis", "italy", "stability", "ng", "will", "pacification", "rebels", "order", "rapid", "close")


def _outbreak(db, game, gw: dict, uid, uname) -> bool:
    s = _next_of(gw, OUTBREAK)
    ms = _markers(game)
    ctl = _ctl(game)
    lines: List[str] = []
    new: List[dict] = []
    if s == "discard":
        lines.append("Every action card discarded, the Home Cards too (25.1): done when the Great War began")
    elif s == "empty":                               # 25.2.2
        sd = G.sides(ms, ctl.italy_unified)
        if auto_on(game) and "sides" not in (gw.get("done") or []) and not all(G.players_of(sd, a) for a in G.ALLIANCES):
            return _ask(db, game, gw, s, "gw_empty", "25.2.2", "An alliance without a player", uid, uname)
    elif s == "crisis":                              # 23.3, 23.5
        from . import gw_join as JOIN
        if auto_on(game) and "italy" not in (gw.get("done") or []) and JOIN.crisis_asks(gw):
            return _ask(db, game, gw, s, "gw_crisis_sides", "23.3", "The crisis draws them in", uid, uname,
                        who=(gw.get("crisis") or {}).get("by"))
    elif s == "rapid":                               # 33.2: the UK enters the war
        if auto_on(game) and "uk" in gw["sides"]["ta"] + gw["sides"]["te"]:
            return _ask(db, game, gw, s, "gw_rapid", "33.2", "Rapid Deployment", uid, uname, who="uk")
    elif s == "rebels":                              # 32.5
        rel = _rel(game)
        if auto_on(game) and any(rel.rebel_unit(u, x) for x in ctl.board.spaces for u in rel.ctl.units(x)):
            return _ask(db, game, gw, s, "gw_rebels", "32.5", "Rebels in the Great War", uid, uname)
    elif s == "sides":
        sd = G.sides(ms, ctl.italy_unified)
        gw["sides"] = {"ta": [p for p in sd["ta"]], "te": [p for p in sd["te"]]}
        gw["neutral"] = [p for p in sd["neutral"] if p in _players(game)]
        lines.append(f"The alliances join (25.2): {G.cap(G.ALLIANCE_LABEL['ta'])} "
                     f"{', '.join(map(G.name, gw['sides']['ta'])) or 'nobody'}; {G.ALLIANCE_LABEL['te']} "
                     f"{', '.join(map(G.name, gw['sides']['te'])) or 'nobody'}; neutral "
                     f"{', '.join(map(G.name, gw['neutral'])) or 'nobody'}")
        rel = _rel(game)
        us = G._one(ms, "usa_alliance")
        if rel.acw and auto_on(game):
            lines.append("The American Civil War goes on: the US chit stays off the Alliance Track (25.2)")
        elif rel.acw:
            _note(gw, "usa", "25.2", "The American Civil War: the US chit goes in the neutral box only if the CSA "
                                     "has not won and the war is over (25.2): placed by hand")
        elif us is None or us.get("space") != "alliance.neutral":
            if us is None:
                ms.append({"kind": "piece", "type": "usa_alliance", "space": "alliance.neutral"})
            else:
                us["space"] = "alliance.neutral"
            _save_markers(db, game, ms)
            lines.append("The US chit goes in the neutral box (25.2)")
        for a in G.ALLIANCES if not auto_on(game) else ():
            if not G.players_of(gw["sides"], a):
                _note(gw, f"empty_{a}", "25.2.2", f"{G.cap(G.ALLIANCE_LABEL[a])} has no player: the empty-alliance "
                                                  "procedure (25.2.2) is the table's")
        cr = gw.get("crisis") or {}
        bk = cr.get("balkan") or {}
        from . import events as EV
        by_card = EV.gw_live(game)
        if by_card:
            # 25.2.1: a minor allied before the war stays out of it, but for those the crisis draws in
            gw["stay_out"] = {mi: p for mi, p in rel.allies.items() if mi not in ("italy", "usa")}
            if gw["stay_out"]:
                lines.append("The minor allies do not join the war yet (25.2.1): "
                             + ", ".join(m.replace("_", " ").title() for m in sorted(gw["stay_out"])))
        from . import gw_join as JOIN
        asks = auto_on(game) and JOIN.crisis_asks(gw)      # the step after this one does it
        if asks:
            pass
        elif by_card and bk.get("join"):
            for mi, a in bk["join"].items():
                mem = G.players_of(gw["sides"], a) if a else []
                ally = gw["stay_out"].get(mi)
                if not mem and auto_on(game):
                    lines.append(f"{mi.title()} finds no alliance to join: it stays out (23.4)")
                elif not mem:
                    _note(gw, f"minor_{mi}", "23.3", f"{mi.title()}: the crisis draws it in and its side is the table's (23.3)")
                elif ally in mem or len(mem) == 1:
                    lines.append(_minor_joins(db, game, gw, mi, ally if ally in mem else mem[0]))
                else:
                    ch = _choice(gw, "gw_minor", mem[0], "23.3", f"{mi.title()} joins {G.ALLIANCE_LABEL[a]} (23.3): the "
                                 "player that places its ally marker there", [{"id": p, "label": G.cap(G.name(p))} for p in mem],
                                 [mem[0]], data={"minor": mi})
                    ch["id"] += f".{mi}"
                    new.append(ch)
            ms = _markers(game)
        elif bk.get("join"):
            # 23.3.2, 23.3.3 (gw.balkan_sides): the alliance each Balkan state joins, from the roll
            js = "; ".join(f"{st.title()} joins {G.ALLIANCE_LABEL[a]}" if a else f"{st.title()}: the table decides"
                           for st, a in bk["join"].items())
            _note(gw, "minors", "25.2.1", f"The Balkan states drawn in by the crisis (23.3): {js}"
                  + (f"; a player of its alliance places an ally marker in {', '.join(s.title() for s in bk['markers'])}"
                     if bk.get("markers") else "") + " — the ally markers are placed by hand")
        elif cr.get("minors") or cr.get("by_hand"):
            _note(gw, "minors", "25.2.1", "Minors join only through the crisis' special results (**) or Minor Power "
                                          f"Entry (25.2.1): {', '.join(m.replace('_', ' ').title() for m in cr.get('minors') or []) or 'as the crisis named'}"
                                          " — their sides are the table's")
        b = cr.get("blamed")
        if b in gw["neutral"] and not asks:
            opts = G.allowed_alliances(gw["sides"])
            if len(opts) == 1:
                gw["sides"][opts[0]].append(b)
                gw["neutral"].remove(b)
                lines.append(f"{G.cap(G.name(b))}, blamed by the crisis, joins {G.ALLIANCE_LABEL[opts[0]]} (23.5)")
            elif opts:
                new.append(_choice(gw, "gw_side", b, "23.5", f"{G.cap(G.name(b))} is drawn in by the crisis: choose "
                                   "its alliance (23.5: not the one with more players, not one with 3)",
                                   [{"id": a, "label": G.cap(G.ALLIANCE_LABEL[a])} for a in opts], [opts[0]]))
            else:
                _note(gw, "drawn_in", "23.5", f"{G.cap(G.name(b))} is drawn in by the crisis and no alliance may take "
                                              "it (23.5): the table decides")
    elif s == "italy":
        if not ctl.italy_unified:
            lines.append("Italy is not unified: no Italian joining roll (25.3)")
        else:
            box = G.italy_box(ms)
            a = G.side_of(gw["sides"], "italy")
            cr = gw.get("crisis") or {}
            if a is None:
                lines.append("Italy is neutral: it stays out (25.3)")
            elif box == "committed" or cr.get("blamed") == "italy":
                lines.append(f"Italy joins {G.ALLIANCE_LABEL[a]} (25.3: "
                             f"{'committed' if box == 'committed' else 'blamed by the crisis'})")
            else:
                d = _die(db, game)(6, "IE 25.3 Italy joins the Great War")
                if d >= G.ITALY_JOINS_AT:
                    lines.append(f"Italy, aligned, rolls {d}: it joins {G.ALLIANCE_LABEL[a]} (25.3)")
                else:
                    gw["sides"][a] = [p for p in gw["sides"][a] if p != "italy"]
                    m = G._one(ms, "italy_alliance")
                    if m is not None:
                        m["space"] = "alliance.neutral"
                        _save_markers(db, game, ms)
                    lines.append(f"Italy, aligned, rolls {d}: it goes neutral (25.3)")
    elif s == "stability":
        from .stability import change, value
        low = [p for p in G.PLAYERS if value(ms, p) == 0]
        for p in low:
            change(ms, p, +1)
        if low:
            _save_markers(db, game, ms)
            lines.append("Stability 0 goes to 1 (25.4): " + ", ".join(map(G.name, low)))
    elif s == "ng":
        from . import goals as GOALS
        if (game.game_variables or {}).get(GOALS.DUE):        # drawn, revealed and scored by their own event
            _mark(gw, s)
            _save(db, game, gw)
            return GOALS.outbreak(db, game, uid, uname)
        short = {p: len(_hand(db, game, p, "ng")) for p in _players(game)}
        short = {p: n for p, n in short.items() if n < 3}
        lines.append("The National Goals are revealed and scored (25.5): done when the Great War began (the VP tab)")
        if short:
            _note(gw, "ng", "25.5", "Fewer than 3 National Goals: " + ", ".join(f"{G.name(p)} ({n})" for p, n in short.items())
                  + ". Draw 3 and keep 1 until 3 are held, before the scoring: by hand, then the VP tab")
    elif s == "will":
        from .victory import track
        from . import gw_left as LEFT           # 25.6: the EC placed by the server ("gw" in ie_auto)
        for p in _players(game):
            ec, boosts = G.national_will(track(ms, f"{p}_vp") or 0)
            if ec and LEFT.will_ec(game, ms, gw, p, ec, new, lines):
                pass
            elif ec:
                _note(gw, f"ec_{p}", "25.6", f"{G.cap(G.name(p))}: {ec} elite corps from its National Will, placed by "
                                             "hand")
            if boosts:
                n = min(boosts, len(G.NW_TRACKS))
                new.append(_choice(gw, "gw_will", p, "25.6",
                                   f"{G.cap(G.name(p))}'s National Will (25.6): boost {n} different track"
                                   f"{'s' if n > 1 else ''} of its display by 1 (a track at its top: a bonus reserve)",
                                   [{"id": t, "label": t.title()} for t in G.NW_TRACKS], list(G.NW_TRACKS[:n]), pick=n))
        if LEFT.uk_will_note(game):
            _note(gw, "uk_will", "25.6", "The UK's National Will special rule is the table's")
        else:
            _save_markers(db, game, ms)
        lines.append("National Will (25.6): ECs and track boosts by VP")
    elif s == "pacification":
        pac = [m for m in ms if ctl.board.group(m) == "pacification" and m.get("space") in ctl.board.spaces]
        if pac:
            ms = [m for m in ms if m not in pac]
            _save_markers(db, game, ms)
        lines.append(f"Every pacification marker comes off (25.6): {len(pac)}")
    elif s == "order":
        for a in G.ALLIANCES:
            mem = G.players_of(gw["sides"], a)
            if len(mem) < 2:
                gw.setdefault("chosen", {})[a] = True
                sec = _secret(db, game)
                sec[a] = mem
                _set_secret(db, game, sec)
                continue
            opts = G.order_options(mem)
            new.append(_choice(gw, "gw_order", mem[0], "25.7",
                               f"{G.cap(G.ALLIANCE_LABEL[a])}: the order of its players in the GW turn (25.7, secret "
                               "and simultaneous; answered for the alliance)",
                               [{"id": str(i), "label": " → ".join(map(G.name, o)), "order": o}
                                for i, o in enumerate(opts)], ["0"], data={"alliance": a}))
    elif s == "close":
        sec = _secret(db, game)
        gw["order"] = G.turn_order(gw["sides"], sec)
        _set_secret(db, game, None)
        if auto_on(game):                             # 25.7.1: with the bonus impulses in their places
            gw["slots"] = ORDER.slots(gw["sides"], gw["order"], G.first_alliance(gw["sides"]))
            order_markers(db, game, gw)
        lines.append("The GW turn order (25.7): " + ", ".join(map(G.name, gw.get("slots") or gw["order"])))
        small = sorted(G.ALLIANCES, key=lambda a: len(G.players_of(gw["sides"], a)))
        if not gw.get("slots") and len(G.players_of(gw["sides"], small[0])) < len(G.players_of(gw["sides"], small[1])):
            _note(gw, "bonus", "25.7.1", f"{G.cap(G.ALLIANCE_LABEL[small[0]])} has fewer players: its bonus impulses "
                                         "(25.7.1) are the table's (the moderator gives one from the panel)")
        _mark(gw, s)
        notes = list(gw.get("notes") or [])
        _stage(db, game, gw, "planning", uid, uname, "; ".join(lines) + f". GW turn {gw['war_turn']}: the Planning "
               "Step (26.0)")
        g2 = state(game)
        g2["notes"] = [n for n in notes if n["id"] in ("bonus",)]
        _save(db, game, g2)
        return True
    else:
        return False
    _mark(gw, s)
    _save(db, game, gw)
    if lines:
        _line(db, game, uid, uname, "ie_gw_step", "; ".join(lines), stage="outbreak", step=s)
    _open_choices(db, game, new)
    return True


PLANNING = ("deal", "combat", "budgets", "jyca", "give", "close")


def _belligerents(gw: dict) -> List[str]:
    out = []
    for a in G.ALLIANCES:
        out += [p for p in gw["sides"].get(a) or [] if p not in (gw.get("surrendered") or [])]
    return out


def _wb_markers(db, game, budget: Dict[str, int]) -> None:
    """The budgets on the GW display's war budget track (gw.war_budget.0 to 7)."""
    ms = _markers(game)
    changed = False
    for p, cp in budget.items():
        if p not in G.PLAYERS:
            continue
        want = f"gw.war_budget.{max(0, min(G.WB_TOP, int(cp)))}"
        m = G._one(ms, f"{p}_wb")
        if m is None:
            ms.append({"kind": "piece", "type": f"{p}_wb", "space": want})
            changed = True
        elif m.get("space") != want:
            m["space"] = want
            changed = True
    if changed:
        _save_markers(db, game, ms)


def _planning(db, game, gw: dict, uid, uname) -> bool:
    s = _next_of(gw, PLANNING)
    lines: List[str] = []
    new: List[dict] = []
    t = int(gw.get("war_turn") or 0)
    if s == "deal":
        dealt, held = [], []
        from . import gw_left as LEFT           # 26.1: a face-up combat card is no card held
        skip = LEFT.deal_ignores(gw)
        out = set(gw.get("surrendered") or [])  # 30.1: a power that surrendered is out of the game
        for p in [x for x in _players(game) if x not in out]:
            if [i for i in _hand(db, game, p, "gw") if i.id not in skip]:
                held.append(p)
                continue
            try:
                _de().draw_card(db, game, _player(game, p), uid, uname, deck_type="gw")
                dealt.append(p)
            except ValueError as e:
                _note(gw, f"deal_{p}", "26.0", f"{G.cap(G.name(p))} drew no GW card: {e}")
        lines.append("One GW card each, neutrals too (26.0): " + (", ".join(map(G.name, dealt)) or "nobody")
                     + (f"; holding one, no draw: {', '.join(map(G.name, held))}" if held else ""))
    elif s == "combat":
        from . import gw_left as LEFT           # 26.1, by the server with "gw" in ie_auto
        if not LEFT.flip(db, game, gw, new, lines):
            _note(gw, "combat", "26.1", "Face-down GW combat cards are turned face up and may be given to an ally "
                                        "(26.1): by hand")
    elif s == "budgets":
        b = G.budgets(_markers(game), {a: [p for p in gw["sides"][a] if p not in (gw.get("surrendered") or [])]
                                       for a in G.ALLIANCES}, gw.get("bonus_cp"))
        gw["budget"] = {p: r["cp"] for p, r in b.items()}
        gw["bonus_cp"] = {}
        gw["given"] = {}
        _wb_markers(db, game, gw["budget"])
        lines.append("The budgets (26.2): " + "; ".join(f"{G.name(p)} {r['cp']} ({r['why']})" for p, r in b.items()))
        over = [p for p, v in gw["budget"].items() if v > G.WB_TOP and p in G.PLAYERS]
        if over:
            _note(gw, "wb_top", "26.2", "A budget above the track's 7: " + ", ".join(map(G.name, over))
                  + " (the marker stays at 7, the panel holds the number)")
    elif s == "jyca":
        from . import gw_left as LEFT           # 33.2, by the server with "gw" in ie_auto
        if t == 1 and not LEFT.jyca(db, game, lines):
            _note(gw, "jyca", "33.2", "Join Your Country's Army: the UK's armies go to London now, even if the UK is "
                                      "neutral (33.2): by hand")
        if t >= T.GW_TRENCHES_FROM:
            n = len(G.trench_spaces(_ctl(game), t))
            lines.append(f"Trenches in every key from GW turn 1 (28.1): {n} spaces")
    elif s == "give":
        from .loc import Loc
        rel = _rel(game)
        for p in [x for x in _belligerents(gw) if x in G.PLAYERS]:
            a = G.side_of(gw["sides"], p)
            mates = [q for q in gw["sides"][a] if q != p and q not in (gw.get("surrendered") or [])]
            if not mates or int(gw["budget"].get(p) or 0) < 1:
                continue
            net = Loc(rel, p).network
            opts = [{"id": "keep", "label": "Keep it"}]
            for q in mates:
                if any(rel.ctl.holder(s) == q for s in net if s in rel.board.spaces):
                    opts.append({"id": q, "label": f"Give 1 CP to {G.name(q)}"})
            if len(opts) > 1:
                new.append(_choice(gw, "gw_give", p, "26.2", f"{G.cap(G.name(p))}: give 1 CP of its budget to an ally "
                                   "it traces a LoC to? (26.2)", opts, ["keep"]))
    elif s == "close":
        if auto_on(game) and not gw.get("slots") and gw.get("order"):     # a war begun before the bonus impulses were kept
            gw["slots"] = ORDER.slots(_standing(gw), [p for p in gw["order"] if p not in (gw.get("surrendered") or [])],
                                      G.first_alliance(gw["sides"]))
            order_markers(db, game, gw)
        war = _new_war(gw)
        first = not isinstance(gw.get("keys"), dict)
        gw["keys"] = _stab_keys(game, gw)            # 30.0: the keys whose loss costs stability
        if first:
            gw["keys_lost"] = _keys_lost(game, gw["keys"])
        _mark(gw, s)
        gw["maneuver_over"] = False
        _stage(db, game, gw, "maneuver", uid, uname,
               f"GW turn {t}: the Maneuver Step (27.0): " + ", ".join(f"{G.name(p)} ({war['budget'].get(p, 0)})"
                                                                     for p in war["initiative"]), war=war)
        _note_maneuver(db, game)
        from . import war_extra as EXTRA
        EXTRA.gw_opening(db, game, uid, uname)       # 15.1: opposing ships in a naval box fight first
        return True
    else:
        return False
    _mark(gw, s)
    _save(db, game, gw)
    if lines:
        _line(db, game, uid, uname, "ie_gw_step", "; ".join(lines), stage="planning", step=s)
    _open_choices(db, game, new)
    return True


def _new_war(gw: dict) -> dict:
    out = list(gw.get("surrendered") or [])
    init = [p for p in gw.get("order") or [] if p not in out and int((gw.get("budget") or {}).get(p) or 0) > 0]
    # 33.1 Superior Staff Work: a free deployment in Germany's first impulse of the GW (GW turn 0's)
    ge = {"ge_free": {"used": 0}} if "germany" in init and not int(gw.get("war_turn") or 0) else {}
    ge.update({"fresh": gw.pop("fresh")} if gw.get("fresh") else {})
    war = {"kind": "gw", "stage": "maneuver", "attacker": None, "defender": None, **ge,
            "sides": {"attacker": list(gw["sides"]["ta"]), "defender": list(gw["sides"]["te"])},
            "initiative": init, "turn_of": init[0] if init else None,
            "budget": {p: int((gw.get("budget") or {}).get(p) or 0) for p in init}, "passed": [], "impulse": None,
            "knocked_out": out, "war_turn": gw.get("war_turn")}
    if gw.get("slots"):                              # 25.7.1 (gw_order.py)
        war["slots"] = list(gw["slots"])
        war["turn_of"] = ORDER.first(war)
    return war


def order_markers(db, game, gw: dict) -> None:
    """25.7, 25.7.1: the initiative counters on the Initiative Track, and the bonus impulse counter of the
    alliance that has one (one counter an alliance: the panel shows them all)."""
    ms = _markers(game)
    want = {}
    for i, x in enumerate(gw.get("slots") or []):
        t = f"bonus_impulse_{ORDER.alliance(x)}" if ORDER.is_bonus(x) else f"{x}_initiative"
        if i < 7 and (ORDER.is_bonus(x) or x in G.PLAYERS):
            want.setdefault(t, f"initiative.{i + 1}")
    mine = {f"{p}_initiative" for p in G.PLAYERS} | {"bonus_impulse_ta", "bonus_impulse_te"}
    ms = [m for m in ms if m.get("type") not in mine]
    ms += [{"kind": "piece", "type": t, "space": s} for t, s in want.items()]
    _save_markers(db, game, ms)


def _note_maneuver(db, game) -> None:
    gw = state(game)
    from . import events as EV
    if EV.gw_live(game):                         # 27.1, 27.4: the server asks and resolves
        _note(gw, "exhaustion", "27.3", "Exhaustion must be played in the turn, before the budget reaches 0 (27.3)")
        _save(db, game, gw)
        return
    _note(gw, "neutral_events", "27.4", "Neutral players play GW card events after the belligerents, in turn order "
                                        "(27.4): from the hand, by hand")
    _note(gw, "cards", "27.1", "A GW card with the impulse (a bonus action before it, or its event after; IE-R38 "
                               "open) is played from the hand: its effect is the table's")
    _note(gw, "exhaustion", "27.3", "Exhaustion must be played in the turn, with an action, before the budget reaches "
                                    "0 (27.3)")
    _save(db, game, gw)


def _maneuver_done(game, gw: dict) -> bool:
    """27.7: every power has passed in a row or has no budget left (nobody at war: at once)."""
    if gw.get("maneuver_over"):
        return True
    from . import war_moves as WM
    war = (DB.get(game) or {}).get("war") or {}
    if war.get("opening") or (game.game_variables or {}).get("ie_naval"):
        return False
    return war.get("kind") == "gw" and not (war.get("impulse") or {}).get("power") \
        and (not WM.initiative(war) or WM.all_passed(war))


def _maneuver(db, game, gw: dict, uid, uname) -> bool:
    if ((DB.get(game) or {}).get("war") or {}).get("opening"):
        from . import war_extra as EXTRA
        EXTRA.pump(db, game, uid, uname)
        if (game.game_variables or {}).get("ie_naval"):
            return False
    if _left().later(db, game, uid, uname):           # 27.2: a GW card's event, after its player's action
        return True
    if not _maneuver_done(game, gw):
        return False
    if _neutral_cards(db, game, gw):
        return False
    gw = copy.deepcopy(state(game))
    war = copy.deepcopy((DB.get(game) or {}).get("war") or {})
    if war.get("pressure"):                      # IE-308, IE-309: whoever did not attack
        from . import events_gw as EVGW
        lines = EVGW.pressure_due(db, game, war)
        for p, why in _surrenders(game, gw) if auto_on(game) else []:
            _surrender(gw, war, p)
            lines.append(f"{G.cap(G.name(p))} surrenders (30.1): {why}")
        if lines:
            _line(db, game, uid, uname, "ie_gw_stability", "; ".join(lines))
    gw.pop("neutral_q", None)
    if war.get("fresh"):                         # IE-301, IE-302: it lasts until its player's next impulse
        gw["fresh"] = {q: dict(f, no=None) for q, f in war["fresh"].items()}
    gw["last"] = {"budget": dict(war.get("budget") or {}), "war_turn": gw.get("war_turn")}
    left = {p: v for p, v in (war.get("budget") or {}).items() if v}
    _stage(db, game, gw, "winter", uid, uname,
           f"GW turn {gw.get('war_turn')}: the Maneuver Step is over (27.7)"
           + (f"; budgets left are lost: {', '.join(f'{G.name(p)} {v}' for p, v in left.items())}" if left else "")
           + ". The Winter Step (29.0)", war=None)
    return True


WINTER = ("blockade", "colonial", "neutrals", "advance")


def _winter(db, game, gw: dict, uid, uname) -> bool:
    s = _next_of(gw, WINTER)
    lines: List[str] = []
    t = int(gw.get("war_turn") or 0)
    if s == "blockade":
        from . import events as EV
        from . import events_gw as EVGW
        from . import gw_col as COL             # 29.1, 29.1.1, 29.2 by the server ("gw" in ie_auto)
        auto = auto_on(game)
        if EV.gw_live(game):                    # IE-307 asks who was blockaded last turn
            gw["blockaded"] = EVGW.blockaded(_rel(game), [p for p in _belligerents(gw) if p in G.PLAYERS])
        if t == 0:
            lines.append("No blockade on GW turn 0 (29.1)")
        elif auto:
            lines += COL.blockade(ms := _markers(game), gw, _rel(game), [p for p in _belligerents(gw) if p in G.PLAYERS])
            _save_markers(db, game, ms)
        else:
            _note(gw, "blockade", "29.1", "Blockade: −1 to the blockaded powers' maximum industry, never below 3 "
                                          "(29.1; IE-R7 open: the track's top or the industry): by hand")
        if auto and "usa" in _belligerents(gw):
            t1 = COL.us_blockade(ms := _markers(game), _rel(game))
            if t1:
                _save_markers(db, game, ms)
                lines.append(t1)
        elif "usa" in _belligerents(gw):
            rel = _rel(game)
            enemy = [u for u in rel.enemy_units("usa", G.NORTH_ATLANTIC) if u["group"] == "naval"]
            if enemy:
                ms = _markers(game)
                m = G._one(ms, "usa_stability")
                v = G.at(m)
                if m is not None and v is not None and str(m.get("space", "")).startswith("gw.stability."):
                    m["space"] = f"gw.stability.{max(0, v - 1)}"
                    _save_markers(db, game, ms)
                    lines.append(f"Enemy ships in the North Atlantic: the US stability {v} → {max(0, v - 1)} (29.1.1)")
                else:
                    _note(gw, "usa_na", "29.1.1", "Enemy ships in the North Atlantic: the US loses 1 stability "
                                                  "(29.1.1): by hand")
    elif s == "colonial" and auto_on(game):
        from . import gw_ask as ASK             # the rolls, the losses, the spaces, the CP: its own procedure
        _mark(gw, s)
        _save(db, game, gw)
        ASK.push(db, game, "gw_colonial", "29.2", "The Colonial War", led=True)
        ASK.EV.run(db, game, uid, uname)
        return True
    elif s == "colonial":
        _note(gw, "colonial", "29.2", "Colonial War rolls for Africa and Asia (29.2): the table and its modifiers are "
                                      "not in CASTLE's data; the stability effects by hand, the bonus CP with the "
                                      "panel's Bonus CP (they count in the next Planning Step)")
    elif s == "neutrals":
        q = [p for p in gw.get("neutral") or [] if p in _players(game)]
        if len(q) > 1:
            die = _die(db, game)
            rolls = {p: die(6, f"IE 29.3 Who chooses first: {G.name(p)}") for p in q}
            if auto_on(game):                        # 29.3: "reroll ties"
                q, text = _roll_off(die, q, rolls)
                lines.append("The neutral players choose in this order (29.3): " + text)
            q = q if auto_on(game) else sorted(q, key=lambda p: (-rolls[p], G.PLAYERS.index(p)))
            if not auto_on(game):
                lines.append("The neutral players choose in this order (29.3): "
                             + ", ".join(f"{G.name(p)} ({rolls[p]})" for p in q))
        gw["winter"] = {"queue": q}
        if q and not auto_on(game):
            _note(gw, "neutral_limits", "29.3", "A neutral that joins: its free redeploy and deployment, the bonus "
                                                "impulses' adjustments and the limits of 29.3 are the table's")
    elif s == "advance" and auto_on(game) and (gw.get("winter") or {}).get("queue"):
        _next_neutral(db, game)                      # one after another: each one's procedure first (gw_join.py)
        return True
    elif s == "advance":
        _mark(gw, s)
        _save(db, game, gw)
        _end_of_turn(db, game, uid, uname)
        return False                       # the war turn's hook (on_war_turn) takes it on
    else:
        return False
    _mark(gw, s)
    _save(db, game, gw)
    if lines:
        _line(db, game, uid, uname, "ie_gw_step", "; ".join(lines), stage="winter", step=s)
    if s == "neutrals" and not auto_on(game):
        _next_neutral(db, game)
    return True


def _roll_off(die, q: List[str], rolls: Dict[str, int]) -> Tuple[List[str], str]:
    """29.3: the highest first, ties rolled again among those tied. (the order, the text)."""
    out, said = [], []
    for d in sorted(set(rolls.values()), reverse=True):
        tied = [p for p in q if rolls[p] == d]
        if len(tied) == 1:
            out += tied
            said.append(f"{G.name(tied[0])} ({d})")
        else:
            again = {p: die(6, f"IE 29.3 Who chooses first, the tie rolled again: {G.name(p)}") for p in tied}
            sub, text = _roll_off(die, tied, again)
            out += sub
            said.append(f"tied at {d}, rolled again: {text}")
    return out, ", ".join(said)


def _standing(gw: dict) -> Dict[str, List[str]]:
    """The alliances without the powers that surrendered (30.1: they are out of the game)."""
    gone = set(gw.get("surrendered") or [])
    return {a: [p for p in gw["sides"].get(a) or [] if p not in gone] for a in G.ALLIANCES}


def _next_neutral(db, game) -> None:
    gw = state(game)
    q = list((gw.get("winter") or {}).get("queue") or [])
    if not q or any(c.get("kind") == "gw_neutral" for c in _choices(game)):
        return
    p = q[0]
    rel = _rel(game)
    from .loc import Loc
    net = Loc(rel, p).network
    opts = [{"id": "stay", "label": "Stay neutral"}]
    opts += [{"id": f"join_{a}", "label": f"Join {G.ALLIANCE_LABEL[a]}"}
             for a in G.allowed_alliances(_standing(gw))]      # 29.3: never the one with more players, nor with 3
    for q2 in [x for x in _belligerents(gw) if x in G.PLAYERS] if not auto_on(game) else []:
        if any(rel.ctl.holder(s) == q2 for s in net if s in rel.board.spaces):
            opts.append({"id": f"give:{q2}", "label": f"Stay neutral and give 1 CP to {G.name(q2)}"})
    msg = "join an alliance, or give 1 CP to a belligerent it traces a LoC to (29.3)"
    if auto_on(game):
        msg = ("join an alliance (a free redeployment and a free deployment with it), or stay neutral (a free redeployment, "
               "and 1 CP you may give) (29.3)")
    _open_choices(db, game, [_choice(gw, "gw_neutral", p, "29.3", f"{G.cap(G.name(p))}, neutral: {msg}", opts, ["stay"])])


def _end_of_turn(db, game, uid, uname) -> None:
    """The Winter Step done: the next GW turn (deck_engine's track; after GW turn 5 the game ends)."""
    for p in game.players:
        if p.status == "confirmed" and p.faction != "moderator":
            p.passed_current_turn = True
    db.flush()
    de = _de()
    de._advance_turn(db, game, uid, uname, de._current_turn(db, game.id))


def on_war_turn(db, game, uid, uname) -> None:
    """deck_engine._advance_war_turn: a new GW turn (by the winter, or by the moderator's
    advance): its Planning Step. Nothing in a game without the GW's sequence."""
    gw = state(game)
    if gw is None:
        return
    gw = copy.deepcopy(gw)
    gw["war_turn"] = int((game.game_variables or {}).get("war_turn") or 0)
    gw["maneuver_over"] = False
    gw.pop("winter", None)
    w = (DB.get(game) or {}).get("war")
    _stage(db, game, gw, "planning", uid, uname, f"GW turn {gw['war_turn']}: the Planning Step (26.0)",
           war=None if isinstance(w, dict) and w.get("kind") == "gw" else False)
    run(db, game, uid, uname)


def before_end(db, game, uid, uname, both: bool = False) -> None:
    """deck_engine: the end of GW turn 5 (31.0, O-6): the winner as victory.py reads it."""
    gw = state(game)
    if gw is None:
        return
    from . import victory as V
    ms = (game.game_variables or {}).get("ie_markers") or []
    track = {p: V.track(ms, f"{p}_vp") or 0 for p in G.PLAYERS}
    sides = {p: G.side_of(gw["sides"], p) for p in G.PLAYERS}
    from .stability import value
    r = V.gw_turn5_winner(track, sides, {p: value(ms, p) or 0 for p in G.PLAYERS})
    gw = copy.deepcopy(gw)
    gw["stage"] = "over"
    gw["result"] = dict(r, how="both" if both else "turn5")
    _save(db, game, gw, war=None)
    _line(db, game, uid, uname, "ie_gw_over", ("Both alliances are down to one power: neither has won (31.0): " if both else
           "The Great War ends after GW turn 5 (31.0, 2.2.3): ")
          + ("the most VP among the neutrals" if r["by"] == "vp_among_neutrals" else "the highest stability")
          + ": " + ", ".join(map(G.name, r["winners"])) + " (the VP track as it stands; the moderator confirms the end)",
          result=r)


def _alliance_defeated(db, game, gw: dict, a: str, uid, uname) -> None:
    """31.0 (O-5): every player of an alliance has surrendered: the other wins the GW."""
    from . import victory as V
    win = "te" if a == "ta" else "ta"
    ms = (game.game_variables or {}).get("ie_markers") or []
    track = {p: V.track(ms, f"{p}_vp") or 0 for p in G.PLAYERS}
    sides = {p: G.side_of(gw["sides"], p) for p in G.PLAYERS}
    r = V.gw_alliance_winner(track, sides, win, int(gw.get("war_turn") or 0), gw.get("surrendered") or [])
    gw["stage"] = "over"
    gw["result"] = dict(r, how="alliance", winner=win)
    _save(db, game, gw, war=None)
    text = (f"{G.cap(G.ALLIANCE_LABEL[a])} is defeated: {G.ALLIANCE_LABEL[win]} wins the Great War (31.0, 2.2.2): "
            + ("no neutral player: its members win as a team, whatever their VP" if r["by"] == "team" else
               f"{r['bonus']:+d} VP to its members (4 minus the GW turn); "
               + ", ".join(f"{G.name(p)} {v}" for p, v in r["scores"].items()))
            + " → " + ", ".join(map(G.name, r["winners"])))
    _line(db, game, uid, uname, "ie_gw_over", text, result=r)
    from ... import game_end
    game_end.finish(db, game, game.current_turn or 1, uid, uname,
                    {"reason": "great_war_won", "winner": win, "war_turns_played": gw.get("war_turn"),
                     "winners": r["winners"]}, why="great_war_won")


# ── the maneuver (IE-5b's actions in the GW) ─────────────────────────────────

def gw_problems(c, w, war: dict, who: str, kind: str, args: dict) -> List[dict]:
    """war_moves.problems: the Great War's own rules on IE-5b's war actions."""
    out: List[dict] = []
    if kind == "war_end":
        return [_hard("31.0", "The Great War does not end by 15.5: it ends when an alliance is defeated or after GW "
                              "turn 5 (31.0)")]
    if kind == "war_pass" and not c.moderator and who in G.PLAYERS:
        # hard, not soft: in "warn" the warning would go to the public journal and tell the hand (P13)
        if any(i.card is not None and i.card.card_natural_id == "IE-310" for i in _hand(c.db, c.game, who, "gw")):
            out.append(_hard("27.1", "A power with Exhaustion in its hand does not pass (27.1, 27.3): play it with an "
                                     "action first"))
    x = war.get("gw_extra") or {}
    if x.get("power") == who and x.get("ops") and not (war.get("impulse") or {}).get("power"):
        if kind == "war_battle":
            out.append(_soft("27.1", "No land battle in an impulse with a GW card's bonus action (27.1)"))
        elif kind in (x.get("done") or []) and kind != "war_pass" and not (kind == "war_deploy" and who == "germany"):
            out.append(_soft("27.1", "The GW card's bonus action is not the same as the impulse's action (27.1)"))
    if war.get("fresh") and w is not None and kind in ("war_march", "war_rail", "war_deploy", "war_naval", "war_battle"):
        frm = (args or {}).get("from")
        here = [m for m in w.markers if m.get("space") == frm and w.group(m.get("type")) in ("army", "ef", "naval", "ec")]
        from . import war_moves as WM
        picks = {str(x).split("|")[0] for x in WM._picks(args) or []}
        new = {w.ctl.unit_power(m) for m in here if not picks or m.get("type") in picks} & set(war["fresh"])
        old = {w.ctl.unit_power(m) for m in here if w.ctl.unit_power(m) in w.ours} - set(war["fresh"])
        if new and (picks or not old):
            from . import events as EV
            by = war["fresh"][sorted(new)[0]].get("by")
            out.append(_soft("IE-301", f"{EV.cap(EV.pname(sorted(new)[0]))} has just entered the war: its units neither move "
                                       f"nor attack until {G.name(by)}'s next impulse is over"))
    from . import gw_trench as TRENCH
    if w is not None and kind in ("war_march", "war_rail", "war_deploy", "war_naval", "war_battle"):
        why = TRENCH.us_problem(w, who, kind, args)
        if why:
            out.append(_soft("32.1", why))
    if kind == "war_battle" and w is not None:
        frm, to = (args or {}).get("from"), (args or {}).get("to")
        t = int((state(c.game) or {}).get("war_turn") or 0)
        inside = frm == to and TRENCH.inside(w, to)
        if to in TRENCH.marked(w.gv, w.markers) and frm != to:
            out.append(_soft("28.1.2", f"{w.name(to)} is in a trench battle: only the units in it start a battle there "
                                       "(28.1.2)"))
        elif to in set(G.trench_spaces(w.ctl, t)) and frm in w.b.spaces and (frm != to or inside):
            if not G.full_strength_army(w.markers, w.ctl, frm, w.ours):
                out.append(_soft("28.1", f"{w.name(to)} has trenches: attacking it needs a full-strength army (28.1)"))
            if frm != to and any(x["space"] == to for x in G.trench_battles(w.markers)):
                # the server fights no battle within one space but against rebels: the attack from next door stays open
                out.append(_soft("28.1.2", f"{w.name(to)} is in a trench battle: only the units in it start a battle "
                                           "there (28.1.2); CASTLE does not fight it within the space yet, so an "
                                           "attack from next door stands for it if the table agrees", reading=True))
    return out


# ── 30.0: stability in the Great War ─────────────────────────────────────────

STAB_TOP = 6


def _stab(db, game, p: str, delta: int, why: str, rule: str = "30.0") -> str:
    """One change of 30.0: applied with "gw" in ie_auto, else a line that says it is due."""
    who, sign = G.cap(G.name(p)), f"{delta:+d}".replace("-", "−")
    if auto_on(game):
        ms = _markers(game)
        m = G._one(ms, f"{p}_stability")
        v = G.at(m)
        if v is None:                                # no counter on its track: it comes back (32.1, 32.2: at 3)
            v = 3
            if m is None:
                m = {"kind": "piece", "type": f"{p}_stability"}
                ms.append(m)
            m["space"] = f"gw.stability.{v}" if p in G.NONPLAYERS_LAST else f"pd.{p}.stability.{v}"
        if v is not None:
            new = max(0, min(STAB_TOP, v + delta))
            m["space"] = m["space"].rsplit(".", 1)[0] + f".{new}"
            _save_markers(db, game, ms)
            return f"{who}'s stability {v} → {new}: {why} ({rule})"
    return f"{who}: {sign} stability, {why} ({rule}): by hand"


def _stab_keys(game, gw: dict) -> Dict[str, List[str]]:
    """{power: its keys whose loss costs stability}: the territorial keys it controls on the main
    map and its home keys on the Asia and Africa submaps (Italy: its home keys, 32.2)."""
    from . import victory as V
    ms = (game.game_variables or {}).get("ie_markers") or []
    scene = V.Scene(ms, great_war=True)
    ctl = scene.ctl
    where = lambda s: (ctl.board.spaces.get(s) or {}).get("map") or "main"  # noqa: E731
    old = gw.get("keys") or {}
    out = {}
    for p in [x for x in _belligerents(gw) if x in G.PLAYERS or x == "italy"]:
        ks = {k for k in ctl.home_keys(p) if p == "italy" or where(k) in ("asia", "africa")}
        if p in G.PLAYERS:
            ks |= {k for k, kind in scene.key_kinds(p).items() if kind == "t" and where(k) == "main"}
        out[p] = sorted(ks | set(old.get(p) or []))
    return out


def _keys_lost(game, keys: Dict[str, List[str]]) -> Dict[str, List[str]]:
    rel = _rel(game)
    out = {}
    for p, ks in keys.items():
        lost = []
        for k in ks:
            occ, own = rel.ctl.occupier(k), rel.ctl.controller(k)
            if (occ and rel.relation(p, occ) == "enemy") or (own and own != p and rel.relation(p, own) == "enemy"):
                lost.append(k)
        out[p] = lost
    return out


def _key_stability(db, game, gw: dict) -> List[str]:
    """30.0: −1 for each key lost since the last action, +1 for each recaptured. A Great War
    whose keys were not followed yet (a game under way) starts from what it finds: no change."""
    from . import national as NAT
    gv = game.game_variables or {}
    us = _us_armies(db, game, gw)
    if not isinstance(gw.get("keys"), dict):
        gw["keys"] = _stab_keys(game, gw)
        gw["keys_lost"] = _keys_lost(game, gw["keys"])
        return us
    gone = set(gw.get("surrendered") or [])
    was, now = gw.get("keys_lost") or {}, _keys_lost(game, gw["keys"])
    gw["keys_lost"] = now
    names = _ctl(game).board.spaces
    out = us
    for p in now:
        if p in gone:
            continue
        for k in [k for k in now[p] if k not in (was.get(p) or [])]:
            spared = NAT.key_spared(gv, gw, p, k, True)
            if spared:
                out.append(f"{G.cap(G.name(p))} loses {(names.get(k) or {}).get('name') or k}: no stability lost ({spared})")
                continue
            out.append(_stab(db, game, p, -1, f"{(names.get(k) or {}).get('name') or k} lost"))
        for k in [k for k in was.get(p) or [] if k not in now[p]]:
            spared = NAT.key_spared(gv, gw, p, k, False)
            if spared:
                out.append(f"{G.cap(G.name(p))} retakes {(names.get(k) or {}).get('name') or k}: its loss had cost no stability ({spared})")
                continue
            out.append(_stab(db, game, p, 1, f"{(names.get(k) or {}).get('name') or k} recaptured"))
    return out


def _us_armies(db, game, gw: dict) -> List[str]:
    """32.1: each US army eliminated since the last action costs the US 1 stability."""
    if not auto_on(game) or "usa" not in _belligerents(gw):
        gw.pop("us_armies", None)
        return []
    now = sorted(m["type"] for m in _markers(game) if str(m.get("type")).startswith("m_usa_army") and m.get("space"))
    was = gw.get("us_armies")
    gw["us_armies"] = now
    lost = [t for t in was or [] if t not in now]
    return [_stab(db, game, "usa", -1, "a US army eliminated", "32.1") for _t in lost]


def battle_stability(db, game, bst: dict, naval: bool = False) -> List[str]:
    """30.0: a decisive defeat of a force of two armies (support included) or two naval units
    costs its lead attacker or defender 1 stability; each dreadnought lost costs its power 1."""
    out = []
    res = bst.get("result") or {}
    if res.get("decisive") and res.get("victor") in ("att", "def"):
        side = "def" if res["victor"] == "att" else "att"
        p = bst.get("main_defender") if side == "def" else bst.get("attacker")
        if int((bst.get("strength") or {}).get(side) or 0) >= 2 and p in G.PLAYERS + ("italy", "usa"):
            war = (DB.get(game) or {}).get("war") or {}
            x = war.get("exhaustion")            # IE-310: from the end of the impulse it was played in
            two = bool(x) and int(x.get("no") or 0) != int(war.get("impulse_no") or 0)
            out.append(_stab(db, game, p, -2 if two else -1,
                             "a defeat in a decisive battle" + (" (Exhaustion)" if two else "")))
    if naval and isinstance(bst.get("dn"), dict):
        from ... import ie_tracks as T
        from . import naval as N
        now = N.dreadnoughts(T.board(), _markers(game))
        for p, n in sorted(bst["dn"].items()):
            lost = n - now.get(p, 0)
            if lost > 0 and p in G.PLAYERS + ("italy", "usa"):
                out.append(_stab(db, game, p, -lost, "a dreadnought lost" if lost == 1 else f"{lost} dreadnoughts lost"))
    return out


def after_naval_battle(db, game, nst: dict, uid, uname) -> None:
    """naval_db's battle is over in the Great War: 30.0, and what follows it (30.1, 31.0)."""
    if not maneuver_on(game):
        return
    lines = battle_stability(db, game, nst, naval=True)
    if not lines:
        return
    from .actions import Ctx
    from . import war_moves as WM
    c = Ctx(db, game, _player(game, nst.get("attacker")), uid, uname, False)
    war = copy.deepcopy(DB.get(game)["war"])
    after_action(c, war, lines)
    st = copy.deepcopy(DB.get(game))
    st["war"] = war
    DB.save(db, game, st)
    _line(db, game, uid, uname, "ie_gw_stability", "; ".join(lines), faction=nst.get("attacker"), space=nst.get("space"))
    _after_any(db, game, uid, uname)


def after_action(c, war: dict, notes: List[str]) -> None:
    """war_moves._after in the GW: the budgets on their track, the surrenders (30.1), the end of
    the Maneuver Step (27.7). The move to the winter comes after the action is stored
    (after_war_action)."""
    db, game = c.db, c.game
    if not state(game):
        return
    swept = _trench_sweep(db, game)                  # before the copy: it may write the state (trench_hand)
    gw = copy.deepcopy(state(game))
    _wb_markers(db, game, {p: v for p, v in (war.get("budget") or {}).items()})
    from . import war_moves as WM
    auto = auto_on(game)
    notes += swept
    if "usa" in gw["sides"]["ta"] + gw["sides"]["te"]:     # 32.1, 15.3: Mexico and Canada stay occupied
        from . import gw_trench as TRENCH
        held = TRENCH.us_occupied(WM.WarWorld(game.game_variables or {}, "usa", game.current_turn or 1, None, war))
        ctl = _ctl(game)
        notes += [f"{ctl.board.spaces[s].get('name', s)} occupied by the US and its allies (15.3, 32.1)"
                  for s in held if s not in (gw.get("us_held") or [])]
        gw["us_held"] = held
    notes += _key_stability(db, game, gw)            # 30.0, before the surrenders it may bring
    for p, why in _surrenders(game, gw):
        if auto:
            _surrender(gw, war, p)
            notes.append(f"{G.cap(G.name(p))} surrenders ({'30.1' if p in G.PLAYERS else '30.2'}): {why}")
        elif p not in (gw.get("suggested") or []):
            gw.setdefault("suggested", []).append(p)
            notes.append(f"{G.cap(G.name(p))} should surrender (30.1): {why}; the moderator marks it from the GW panel")
    if war.get("turn_of") is None and WM.all_passed(war):
        gw["maneuver_over"] = True
        notes.append("every power has passed or has no budget left: the Maneuver Step is over (27.7)")
    st = copy.deepcopy(DB.get(game))
    st["gw"] = gw
    DB.save(db, game, st)


def _trench_sweep(db, game) -> List[str]:
    """28.1.5: a trench battle that a side has vacated is over ("gw" in ie_auto)."""
    if not auto_on(game):
        return []
    from . import gw_trench as TRENCH
    ms = _markers(game)
    _trench_hand(db, game)
    over = TRENCH.sweep(game.game_variables or {}, ms)
    if over:
        _save_markers(db, game, ms)
    return over


def _trench_hand(db, game, sid: str = None) -> None:
    """The markers set from the panel that the sweep leaves alone (gw_trench.by_hand)."""
    from . import gw_trench as TRENCH
    was = (state(game) or {}).get("trench_hand") or []
    if not was and not sid:
        return
    now = TRENCH.by_hand(game.game_variables or {}, _markers(game), sid)
    if now != was:
        gw = copy.deepcopy(state(game))
        gw["trench_hand"] = now
        _save(db, game, gw)


def _surrenders(game, gw: dict) -> List[Tuple[str, str]]:
    rel = _rel(game)
    ms = (game.game_variables or {}).get("ie_markers") or []
    out = []
    for p in _belligerents(gw):
        if p not in G.PLAYERS:
            why = G.nonplayer_surrender(ms, rel, p) if auto_on(game) else None      # 30.2
        else:
            why = G.surrender_reason(ms, rel, p)
        if why:
            out.append((p, why))
    return out


def _surrender(gw: dict, war: Optional[dict], p: str) -> None:
    gw["surrendered"] = list(dict.fromkeys(list(gw.get("surrendered") or []) + [p]))
    gw["out_todo"] = list(gw.get("out_todo") or []) + [p]             # read only with "gw" in ie_auto (_go_out)
    gw["suggested"] = [x for x in gw.get("suggested") or [] if x != p]
    was = list(gw.get("slots") or [])
    if was:                                          # 30.1: its place in the order (gw_order.py)
        gw["slots"] = ORDER.out(was, p, G.side_of(gw["sides"], p))
        gw["order"] = ORDER.order_of(gw["slots"])
    if war is not None:
        war["knocked_out"] = list(dict.fromkeys(list(war.get("knocked_out") or []) + [p]))
        now = war.get("bonus") or war.get("turn_of")
        if was and war.get("slots"):
            war["slots"] = list(gw["slots"])
            if now is not None and now not in war["slots"]:
                # the order goes on from the place before it (or from its own, now a bonus impulse)
                new = [x for x in war["slots"] if x not in was]
                k = was.index(now) if now in was else 0
                before = new or [x for x in was[:k][::-1] if x in war["slots"]] or war["slots"][-1:]
                if before:
                    war["bonus"] = before[0]
        if war.get("turn_of") == p or (now == war.get("turn_of") and now not in (war.get("slots") or [now])):
            from . import war_moves as WM
            WM.advance(war)


def _check_surrenders(db, game, uid, uname) -> None:
    """30.1, 30.2, "immediately": whoever has to surrender now does ("gw" in ie_auto), whatever brought it."""
    gw = copy.deepcopy(state(game))
    if gw.get("stage") not in ("maneuver", "winter", "planning"):
        return
    st = DB.get(game) or {}
    war = copy.deepcopy(st.get("war")) if (st.get("war") or {}).get("kind") == "gw" else None
    lines = []
    for p, why in _surrenders(game, gw):
        _surrender(gw, war, p)
        lines.append(f"{G.cap(G.name(p))} surrenders ({'30.1' if p in G.PLAYERS else '30.2'}): {why}")
    if lines:
        _save(db, game, gw, war=war if war is not None else False)
        _line(db, game, uid, uname, "ie_gw_surrender", "; ".join(lines))


def _go_out(db, game, uid, uname) -> bool:
    """30.1: what leaves the war with each power that surrendered (gw_out.py)."""
    from . import gw_ask as ASK
    gw = copy.deepcopy(state(game))
    todo = gw.pop("out_todo", None) or []
    if not todo:
        return False
    _save(db, game, gw)
    for p in todo[::-1]:                             # the last one pushed is done first
        ASK.push(db, game, "gw_out", "30.1" if p in G.PLAYERS else "30.2", f"The end of {G.name(p)}'s war",
                 who=p if p in _players(game) else None, power=p)
    ASK.EV.run(db, game, uid, uname)
    return True


def _defeated(gw: dict) -> Optional[str]:
    """31.0: the alliance defeated: all its players surrendered, or one power (Italy and the
    US counted) left in it after a surrender and no neutral player."""
    gone = set(gw.get("surrendered") or [])
    for a in G.ALLIANCES:
        mem = G.players_of(gw["sides"], a)
        if mem and all(p in gone for p in mem):
            return a
    if [p for p in gw.get("neutral") or [] if p not in gone]:
        return None
    last = [a for a in G.ALLIANCES if any(p in gone for p in G.players_of(gw["sides"], a))
            and len([p for p in gw["sides"].get(a) or [] if p not in gone]) == 1]
    return last[0] if len(last) == 1 else None             # both at once: _both_down


def _both_down(gw: dict) -> bool:
    """31.0: both alliances down to one power at once, with no neutral player left."""
    gone = set(gw.get("surrendered") or [])
    if [p for p in gw.get("neutral") or [] if p not in gone]:
        return False
    return all(any(p in gone for p in G.players_of(gw["sides"], a)) and
               len([p for p in gw["sides"].get(a) or [] if p not in gone]) <= 1 for a in G.ALLIANCES)


def after_war_action(c, kind: str, args: dict) -> None:
    """actions.py, after each of IE-5b's war actions in the GW: a battle in a trench space's
    reminder (28.1), an alliance defeated (31.0), the winter (with "gw" in ie_auto)."""
    if not on(c.game):
        return
    gw = state(c.game)
    auto = auto_on(c.game)
    if kind == "war_battle" and (args or {}).get("to") in set(G.trench_spaces(_ctl(c.game), gw.get("war_turn") or 0)):
        sp = _ctl(c.game).board.spaces.get(args["to"], {}).get("name", args["to"])
        _line(c.db, c.game, c.uid, c.uname, "ie_gw_trench",
              (f"A battle on {sp}, a trench space (28.1): CASTLE adds the attacker's extra loss, halves the support from "
               "a trench battle (28.1.3), and if the attacker wins leaves the defender in the space with a trench "
               "battle marker (28.1.1)" if auto else
               f"A battle on {sp}, a trench space (28.1): +1 loss to the attacker, the supporters in a trench battle "
               "halved (28.1.3), the defender does not retreat and its fort stands (28.1.1), a decisive result costs "
               "only stability (28.1.4): applied by hand; set its trench battle marker from the GW panel (28.1.1)"),
              faction=c.power, space=args["to"])
    _after_any(c.db, c.game, c.uid, c.uname)


def after_land_battle(db, game, uid, uname) -> None:
    """war_moves.after_land_battle in the GW (a land battle ends outside actions.py)."""
    if on(game):
        _after_any(db, game, uid, uname)


def _after_any(db, game, uid, uname) -> None:
    gw = state(game)
    if gw is None:
        return
    if auto_on(game):
        if not _held(game) and not (game.game_variables or {}).get("ie_battle") and not (game.game_variables or {}).get("ie_naval"):
            _check_surrenders(db, game, uid, uname)
            gw = state(game)
        a = _defeated(gw) if gw.get("stage") != "over" else None
        if a:
            _alliance_defeated(db, game, copy.deepcopy(gw), a, uid, uname)
            return
        if gw.get("stage") != "over" and _both_down(gw):   # READING (31.0): neither has won, the highest stability does
            before_end(db, game, uid, uname, both=True)
            from ... import game_end
            r = state(game).get("result") or {}
            game_end.finish(db, game, game.current_turn or 1, uid, uname,
                            {"reason": "great_war_won", "winner": None, "war_turns_played": gw.get("war_turn"),
                             "winners": r.get("winners")}, why="great_war_won")
            return
        _go_out(db, game, uid, uname)
        over = [] if (game.game_variables or {}).get("ie_battle") else _trench_sweep(db, game)
        if over:                                     # units gone with a surrender or an event
            _line(db, game, uid, uname, "ie_gw_trench", "; ".join(over))
    run(db, game, uid, uname)


# ── the GW's own actions ─────────────────────────────────────────────────────

def _war_frame(c, args: dict):
    from . import war_moves as WM
    st = DB.get(c.game)
    if not maneuver_on(c.game):
        return None, None, [_hard("27.0", "The Great War is not in its Maneuver Step")]
    if (c.gv.get("ie_battle") or c.gv.get("ie_naval")):
        return None, None, [_hard("18.1", "A battle is being resolved: it is finished first (18.1, 19.0)")]
    war, who, out = WM._frame(c, args, st)
    return war, who, out


def action_problems(c, args: dict) -> List[dict]:
    from . import war_moves as WM
    what = (args or {}).get("what")
    if what not in G.GW_ACTIONS:
        return [_hard("27.5", "Which GW action: refit, draft, ec or refit_fleet (27.5)")]
    war, who, out = _war_frame(c, args)
    if who is None:
        return out
    out += WM._impulse(war, who, 1)
    if auto_on(c.game):                              # which unit and where (gw_build.py)
        from . import events as EV
        from . import gw_build as BLD
        out += BLD.problems(EV.View(c.db, c.game), who, args)
    elif what == "draft":
        mp = G.at(G._one(c.gv.get("ie_markers") or [], f"{who}_manpower"))
        if mp is not None and mp < G.DRAFT_MANPOWER:
            out.append(_soft("27.6", f"{G.cap(G.name(who))}'s manpower is exhausted (0): no builds, no draft (27.6)"))
    x = war.get("gw_extra") or {}
    if x.get("power") == who and x.get("ops") and f"gw_action:{what}" in (x.get("done") or []):
        out.append(_soft("27.1", "The GW card's bonus action is not the same as the impulse's action (27.1)"))
    return sorted(out, key=lambda p: p["rule"] not in ("15.0", "15.5"))


def action_apply(c, args: dict) -> dict:
    from . import war_moves as WM
    st = copy.deepcopy(DB.get(c.game))
    war = st["war"]
    what = args["what"]
    _war, who, probs = _war_frame(c, args)
    if auto_on(c.game):
        return _build_apply(c, st, war, who, args)
    label, rule, effect = G.GW_ACTIONS[what]
    item = {"kind": "gw_action", "what": what, "power": who, "cost": 1, "text": f"{label.lower()} ({rule}): {effect}, by hand"}
    WM._open(war, item, "gw_action")
    notes: List[str] = []
    if what == "draft":
        ms = _markers(c.game)
        m = G._one(ms, f"{who}_manpower")
        v = G.at(m)
        if m is not None and v is not None and v > 0:
            import re
            m["space"] = re.sub(r"\.\d+$", f".{v - G.DRAFT_MANPOWER}", m["space"])
            _save_markers(c.db, c.game, ms)
            notes.append(f"manpower {v} → {v - G.DRAFT_MANPOWER}")
    WM.advance(war)
    WM._after(c, st, war, notes)
    WM._store(c, st, war)
    text = WM._log(c, "ie_gw_action", item, war, notes, what=what)
    _after_any(c.db, c.game, c.uid, c.uname)
    return {"budget": WM.budget(war, who), "next": war.get("turn_of"), "text": text}


def _build_apply(c, st: dict, war: dict, who: str, args: dict) -> dict:
    """27.5 with "gw" in ie_auto: the counters change; what the player has not said is asked for (gw_build.py)."""
    from . import events as EV
    from . import gw_ask as ASK
    from . import gw_build as BLD
    from . import war_moves as WM
    what = args["what"]
    full = BLD.complete(EV.View(c.db, c.game), who, args)
    if full is None:
        ASK.push(c.db, c.game, "gw_build", G.GW_ACTIONS[what][1], G.GW_ACTIONS[what][0], who=c.power, power=who,
                 args={k: v for k, v in args.items() if k in ("what", "for")})
        EV.run(c.db, c.game, c.uid, c.uname)
        return {"asked": True}
    v = EV.View(c.db, c.game)
    text, notes = BLD.apply(v, who, full)
    _save_markers(c.db, c.game, v.ms)
    item = {"kind": "gw_action", "what": what, "power": who, "cost": 1, "text": text}
    WM._open(war, item, "gw_action")
    WM.advance(war)
    WM._after(c, st, war, notes)
    WM._store(c, st, war)
    text = WM._log(c, "ie_gw_action", item, war, notes, what=what)
    WM._loose(c.db, c.game, c.uid, c.uname)          # K-3: the next war impulse begins
    _after_any(c.db, c.game, c.uid, c.uname)
    return {"budget": WM.budget(war, who), "next": war.get("turn_of"), "text": text}


def declare_problems(c, args: dict) -> List[dict]:
    """32.4: "at any point during their impulse", free, with "gw" in ie_auto; 32.3: never on a player."""
    from . import events as EV
    from . import gw_join as JOIN
    if not auto_on(c.game):
        return [_hard("32.4", "The declaration is the table's in this game: the moderator places the ally marker")]
    war, who, out = _war_frame(c, args)
    if who is None:
        return out
    if who not in G.PLAYERS:
        return [_hard("32.4", "A player declares war on a neutral power")]
    m = (args or {}).get("target")
    if m in G.PLAYERS:
        return [_hard("32.3", "Players cannot attack neutral players (32.3)")]
    can = JOIN.attackable(EV.View(c.db, c.game), who)
    if m is not None and m not in can:
        return [_hard("32.4", f"{EV.cap(EV.pname(m))} is not a neutral power it can declare war on (at war already, strictly "
                              "neutral, or tied to its own alliance)")]
    if not can:
        return [_hard("32.4", "No neutral power is left to declare war on")]
    if war.get("turn_of") != who and not ORDER.may_take(war, who):
        out.append(_soft("32.4", "A power declares war during its own impulse (32.4)"))
    return out


def declare_apply(c, args: dict) -> dict:
    from . import gw_ask as ASK
    _war, who, _out = _war_frame(c, args)
    ASK.push(c.db, c.game, "gw_declare", "32.4", "War on a neutral power", who=who, target=(args or {}).get("target"))
    ASK.EV.run(c.db, c.game, c.uid, c.uname)
    _after_any(c.db, c.game, c.uid, c.uname)
    return {"declared": (args or {}).get("target")}


def trench_problems(c, args: dict) -> List[dict]:
    gw = state(c.game)
    if gw is None:
        return [_hard("—", "The Great War's sequence is not running")]
    if not c.moderator and SEQ.closed(c.gv):
        return [_hard("28.1.1", "The battles set the trench battle markers; only the moderator corrects one by hand")]
    sp, s = (args or {}).get("space"), (args or {}).get("state")
    if s not in G.TRENCH_STATES + ("remove",):
        return [_hard("28.1.1", "Which state: deadlock, defender, attacker, or remove (28.1.1)")]
    ctl = _ctl(c.game)
    if sp not in ctl.board.spaces:
        return [_hard("28.1.1", "Choose a space of the map")]
    on_map = G.trench_battles(c.gv.get("ie_markers") or [])
    here = next((x for x in on_map if x["space"] == sp), None)
    if s == "remove":
        return [] if here else [_hard("28.1.1", "There is no trench battle marker there")]
    out = []
    if sp not in set(G.trench_spaces(ctl, gw.get("war_turn") or 0)):
        out.append(_soft("28.1", f"{ctl.board.spaces[sp].get('name', sp)} has no trenches now (28.1: the keys, from GW "
                                 "turn 1, never in rebellion)"))
    if not c.moderator and not any(u["power"] == c.power for u in ctl.units(sp)):
        out.append(_soft("28.1.1", "A trench battle marker is set by a power fighting there", reading=True))
    return out


def trench_apply(c, args: dict) -> dict:
    sp, s = args["space"], args["state"]
    ms = _markers(c.game)
    m = next((x for x in ms if x.get("type") == "trench_battle" and x.get("space") == sp), None)
    ctl = _ctl(c.game)
    nm = ctl.board.spaces.get(sp, {}).get("name", sp)
    if s == "remove":
        ms = [x for x in ms if x is not m]
        text = f"the trench battle marker in {nm} comes off (28.1.1)"
    else:
        f = G.TRENCH_STATES.index(s)
        if m is None:
            ms.append({"kind": "piece", "type": "trench_battle", "space": sp, "face": f})
            text = f"a trench battle marker in {nm}: {G.TRENCH_LABEL[s]} (28.1.1)"
        else:
            was = G.TRENCH_STATES[int(m.get("face") or 0)] if int(m.get("face") or 0) < 3 else "deadlock"
            m["face"] = f
            text = f"the trench battle in {nm}: {G.TRENCH_LABEL[was]} → {G.TRENCH_LABEL[s]} (28.1.1)"
    _save_markers(c.db, c.game, ms)
    if auto_on(c.game):
        _trench_hand(c.db, c.game, sp)
    _line(c.db, c.game, c.uid, c.uname, "ie_gw_trench", f"{G.cap(G.name(c.power)) if not c.moderator else 'The moderator'}: "
          + text + ("" if auto_on(c.game) else " (IE-R40: the states' rules are the table's)"), faction=c.power, space=sp, state=s)
    return {"text": text}


def surrender_problems(c, args: dict) -> List[dict]:
    gw = state(c.game)
    if gw is None:
        return [_hard("—", "The Great War's sequence is not running")]
    if not c.moderator:
        return [_hard("30.1", "The moderator marks a surrender")]
    p = (args or {}).get("power")
    if p not in _belligerents(gw) or p not in G.PLAYERS:
        return [_hard("30.1", "Not a power at war")]
    if not any(x == p for x, _w in _surrenders(c.game, gw)):
        return [_soft("30.1", f"{G.cap(G.name(p))} has stability above 0 and its capital"
                              f"{' and subcapital' if p in G.SUBCAPITAL else ''} free (30.1)", reading=p == "ottoman")]
    return []


def surrender_apply(c, args: dict) -> dict:
    p = args["power"]
    gw = copy.deepcopy(state(c.game))
    st = DB.get(c.game) or {}
    war = copy.deepcopy(st.get("war")) if isinstance(st.get("war"), dict) and st["war"].get("kind") == "gw" else None
    _surrender(gw, war, p)
    _save(c.db, c.game, gw, war=war if war is not None else False)
    _line(c.db, c.game, c.uid, c.uname, "ie_gw_surrender", f"{G.cap(G.name(p))} surrenders (30.1): out of the Great "
          "War" + ("" if auto_on(c.game) else "; its minors, markers and the bonus impulses are the table's"), faction=p)
    a = _defeated(gw)
    if a:
        _alliance_defeated(c.db, c.game, copy.deepcopy(state(c.game)), a, c.uid, c.uname)
    elif auto_on(c.game):
        _after_any(c.db, c.game, c.uid, c.uname)
    return {"surrendered": p}


def bonus_problems(c, args: dict) -> List[dict]:
    gw = state(c.game)
    if gw is None:
        return [_hard("—", "The Great War's sequence is not running")]
    if not c.moderator:
        return [_hard("29.2.1", "The moderator notes the colonial war's bonus CP")]
    try:
        cp = int((args or {}).get("cp"))
    except (TypeError, ValueError):
        return [_hard("29.2.1", "How many CP")]
    if not -3 <= cp <= 3 or cp == 0:
        return [_hard("29.2.1", "From -3 to 3 CP, not 0")]
    if (args or {}).get("power") not in _belligerents(gw):
        return [_hard("29.2.1", "Not a power at war")]
    return []


def bonus_apply(c, args: dict) -> dict:
    gw = copy.deepcopy(state(c.game))
    p, cp = args["power"], int(args["cp"])
    gw.setdefault("bonus_cp", {})[p] = int((gw.get("bonus_cp") or {}).get(p) or 0) + cp
    _save(c.db, c.game, gw)
    _line(c.db, c.game, c.uid, c.uname, "ie_gw_step", f"{G.cap(G.name(p))}: {cp:+d} CP for the next Planning Step "
          f"(29.2.1, the colonial war's bonus): {gw['bonus_cp'][p]:+d} in all", stage=gw.get("stage"), step="bonus")
    return {"bonus_cp": gw["bonus_cp"]}


def say_problems(c, args: dict) -> List[dict]:
    """29.2: the leader chooses for its alliance; an ally may ask to choose with it, for good or for now."""
    gw = state(c.game)
    if gw is None or not auto_on(c.game):
        return [_hard("—", "The Great War's sequence is not running")]
    a = G.side_of(gw.get("sides") or {}, c.power)
    if c.power not in G.PLAYERS or a is None or c.power in (gw.get("surrendered") or []):
        return [_hard("29.2", "Not a power at war")]
    if bool((args or {}).get("on")) == (c.power in (gw.get("say") or [])):
        return [_hard("29.2", "It is so already")]
    return []


def say_apply(c, args: dict) -> dict:
    from . import gw_ask as ASK
    gw = copy.deepcopy(state(c.game))
    on_ = bool((args or {}).get("on"))
    gw["say"] = [p for p in gw.get("say") or [] if p != c.power] + ([c.power] if on_ else [])
    _save(c.db, c.game, gw)
    _line(c.db, c.game, c.uid, c.uname, "ie_gw_step", f"{G.cap(G.name(c.power))} " + (
        "asks for a say in its alliance's choices in the Colonial War (29.2)" if on_ else
        "leaves its alliance's choices in the Colonial War to its leader (29.2)"), stage=gw.get("stage"), step="say")
    ASK.put_again(c.db, c.game)
    return {"say": gw["say"]}


def impulse_problems(c, args: dict) -> List[dict]:
    if not c.moderator:
        return [_hard("25.7.1", "The moderator gives a GW impulse")]
    if not maneuver_on(c.game):
        return [_hard("27.0", "The Great War is not in its Maneuver Step")]
    war = (DB.get(c.game) or {}).get("war") or {}
    from . import war_moves as WM
    p = (args or {}).get("power")
    if p not in WM.initiative(war):
        return [_hard("25.7.1", "Not a power of the GW turn order")]
    if (war.get("impulse") or {}).get("power"):
        return [_hard("15.0", "A war action is under way: it ends first")]
    return []


def impulse_apply(c, args: dict) -> dict:
    st = copy.deepcopy(DB.get(c.game))
    war = st["war"]
    was = war.get("turn_of")
    war["turn_of"] = args["power"]
    war["passed"] = []
    DB.save(c.db, c.game, st)
    _line(c.db, c.game, c.uid, c.uname, "ie_gw_step", f"The moderator gives the GW impulse to {G.name(args['power'])} "
          f"(a bonus impulse of 25.7.1, or a correction; it was {G.name(was)}'s)", stage="maneuver", step="impulse")
    return {"turn_of": args["power"]}


ACTIONS = {
    "gw_crisis": (crisis_problems, crisis_apply),
    "gw_start": (start_problems, start_apply),
    "gw_step": (step_problems, step_apply),
    "gw_action": (action_problems, action_apply),
    "gw_declare": (declare_problems, declare_apply),
    "gw_trench": (trench_problems, trench_apply),
    "gw_surrender": (surrender_problems, surrender_apply),
    "gw_bonus": (bonus_problems, bonus_apply),
    "gw_say": (say_problems, say_apply),
    "gw_combat": (lambda c, a: _left().gw_combat_problems(c, a), lambda c, a: _left().gw_combat_apply(c, a)),
    "gw_impulse": (impulse_problems, impulse_apply),
}


# ── reading: whom the table waits for, the panel ─────────────────────────────

def waiting(db, game) -> Optional[dict]:
    gw = state(game)
    if gw is None:
        return None
    phase = f"The Great War, GW turn {gw.get('war_turn', 0)}: {G.STAGE_LABEL.get(gw.get('stage'), gw.get('stage'))}"
    ch = _choices(game)
    if ch:
        who = list(dict.fromkeys(c.get("who") for c in ch))
        return {"phase": phase, "who": who, "what": ch[0].get("msg") or "A choice of the Great War"}
    from . import events as EV
    if EV.waiting(game):
        from . import end_db as END
        who = list(dict.fromkeys(c.get("who") for c in END.choices(game) if str(c.get("kind") or "").startswith("ev_")))
        ev = EV.top(game) or {}
        return {"phase": phase, "who": who or ["moderator"], "what": EV.cap(ev["name"]) if ev.get("step") else f"The event of {ev.get('name') or 'a card'}"}
    if gw.get("stage") == "over":
        return {"phase": phase, "who": ["moderator"], "what": "The Great War is over: the moderator confirms the end"} \
            if auto_on(game) else None
    if gw.get("stage") == "maneuver" and not _maneuver_done(game, gw):
        from . import war_moves as WM
        w = WM.waiting(DB.get(game))
        if w:
            return dict(w, phase=phase)
    return {"phase": phase, "who": ["moderator"], "what": "The moderator carries the Great War on"}


def _option(c, kind: str, args: dict, label: str, **extra) -> dict:
    from .actions import _option as opt
    return opt(c, kind, args, label, **extra)


def view(c) -> dict:
    """The GW panel (GET /ie/gw/panel): the crisis before the GW; during it the stage, the sides,
    the order, the budgets, the trenches, what the table does by hand, and this viewer's options
    with the POST's verdict (P1). The viewer's own GW card (P13: only its own)."""
    gv = c.gv
    out = {"on": True, "great_war": bool(gv.get("great_war")), "auto": auto_on(c.game), "mode": SEQ.mode(gv, GROUP),
           "names": G.NAME, "alliances": G.ALLIANCE_LABEL}
    if not gv.get("great_war"):
        out["crisis"] = crisis_view(c)
        return out
    gw = state(c.game)
    out["started"] = gw is not None
    out["crisis_last"] = gv.get(CRISIS)
    opts: List[dict] = []
    if gw is None:
        if c.moderator:
            opts.append(_option(c, "gw_start", {}, LABEL["gw_start"]))
        out["options"] = opts
        return out
    from . import war_moves as WM
    st = DB.get(c.game) or {}
    war = st.get("war") if isinstance(st.get("war"), dict) and st["war"].get("kind") == "gw" else None
    ctl = _ctl(c.game)
    t = int(gw.get("war_turn") or 0)
    out.update({"stage": gw.get("stage"), "stage_label": G.STAGE_LABEL.get(gw.get("stage")), "war_turn": t,
                "sides": gw.get("sides"), "neutral": gw.get("neutral") or [], "order": gw.get("order") or [],
                "chosen": gw.get("chosen") or {}, "budget": gw.get("budget") or {}, "bonus_cp": gw.get("bonus_cp") or {},
                "surrendered": gw.get("surrendered") or [], "suggested": gw.get("suggested") or [],
                "slots": [{"id": x, "label": ORDER.label(x) if ORDER.is_bonus(x) else G.name(x),
                           "bonus": ORDER.alliance(x) if ORDER.is_bonus(x) else None} for x in gw.get("slots") or []] or None,
                "names": dict(G.NAME, **{x: ORDER.label(x) for x in gw.get("slots") or [] if ORDER.is_bonus(x)}),
                "ind_max": gw.get("ind_max") or {},
                "notes": gw.get("notes") or [], "result": gw.get("result"), "crisis": gw.get("crisis"),
                "war": WM.public(gv) if war else None,
                # 27.1: the power that has a second action in this impulse, given by its GW card
                "second": (war.get("gw_extra") or {}).get("power") if war else None,
                # 27.2: the event of the card played in this impulse, that comes after the action
                "later": [{"who": x["who"], "name": x["name"]} for x in war.get("gw_later") or []] if war else [],
                "trenches": {"spaces": len(G.trench_spaces(ctl, t)), "from": T.GW_TRENCHES_FROM,
                             "battles": [dict(x, name=ctl.board.spaces.get(x["space"], {}).get("name", x["space"]))
                                         for x in G.trench_battles(gv.get("ie_markers") or [])]},
                "waiting": waiting(c.db, c.game)})
    if c.power in G.PLAYERS:
        cards = _hand(c.db, c.game, c.power, "gw")
        out["mine"] = {"power": c.power, "gw_cards": [{"nid": i.card.card_natural_id, "name": i.card.name}
                                                     for i in cards if i.card is not None],
                       "exhaustion": any(i.card is not None and i.card.card_natural_id == "IE-310" for i in cards)}
    if war:
        opts += WM.menu_options(c, _option)
        if c.power in WM.initiative(war):
            now = war.get("turn_of")               # and for the non-player whose impulses it takes (26.3)
            by = {"for": now} if now and now not in G.PLAYERS and WM.actor_of(war, now) == c.power else {}
            for k, (lbl, rule, _e) in G.GW_ACTIONS.items():
                opts.append(_option(c, "gw_action", dict(by, what=k), f"{lbl} ({rule}) · 1 war CP", group="gw"))
            if auto_on(c.game) and c.power in G.PLAYERS:
                opts.append(_option(c, "gw_declare", {}, "Declare war on a neutral power (32.4) · free", group="gw"))
    if c.moderator:
        opts.append(_option(c, "gw_step", {}, LABEL["gw_step"]))
        for p in [x for x in _belligerents(gw) if x in G.PLAYERS]:
            o = _option(c, "gw_surrender", {"power": p}, f"{G.cap(G.name(p))} surrenders (30.1)")
            if o["ok"] or p in (gw.get("suggested") or []):
                opts.append(o)
        if gw.get("stage") == "winter":
            for p in _belligerents(gw):
                opts.append(_option(c, "gw_bonus", {"power": p, "cp": 1}, f"{G.cap(G.name(p))} +1 CP next turn (29.2.1)"))
        if war and not (war.get("impulse") or {}).get("power"):
            for p in WM.initiative(war):
                if p != war.get("turn_of"):
                    opts.append(_option(c, "gw_impulse", {"power": p}, f"Give the GW impulse to {G.name(p)} (25.7.1)"))
    mates = [p for p in G.players_of(gw.get("sides") or {}, G.side_of(gw.get("sides") or {}, c.power) or "")
             if p not in (gw.get("surrendered") or [])]
    if auto_on(c.game) and c.power in mates and c.power != next(p for p in G.PLAYERS if p in mates):      # 29.2
        have = c.power in (gw.get("say") or [])
        opts.append(_option(c, "gw_say", {"on": not have}, "Colonial War: leave the choices to your alliance's leader (29.2)" if have
                            else "Colonial War: choose together with your alliance's leader (29.2)"))
    left = _left().panel(c, gw, _option)          # 26.1: the combat cards (public) and their options
    out["combat"] = left["cards"]
    opts += left["options"]
    out["choices"] = [dict(ch, answer=_option(c, "end_choice", {"id": ch["id"], "picks": list(ch.get("default") or [])},
                                              "Answer with the default"))
                      for ch in _choices(c.game) if c.moderator or ch.get("who") == c.power]
    out["options"] = opts
    return out
