"""Imperial Elegy, phase IE-7: what the Great War's sequence (gw_db.py) still left to the table
and the rules make mechanical (docs/CASTLE_IE_REGLAS_DISENO.md, IE-7, "Avance" of 22 December).
Each part is a hook gw_db or sequence_db calls; with "gw" in ie_auto the server does it, without
it the panel's checklist says it is the table's, as before.

  1. National Will (25.6, Q-6): the EC each power gains goes to its reserve box, attached to a
     reserve army (25.6); a boost of a track already at its top places a bonus reserve army
     there (it may exceed the box's limit). The UK (25.6.1): its EC goes to an army of its
     on the map (a choice, gw_ukec), and each "reserve army" it gains waits in its Events box
     under the Join Your Country's Army counter.
  2. Join Your Country's Army (33.2, Q-29): at GW turn 1's Planning Step those armies go to
     London, even if the UK is neutral.
  3. The GW combat cards (26.1, Q-9): played for their event, they are not discarded but go face
     down in front of the power they were played against (gw_combat, or the server when the
     battle names it); the Planning Step turns them face up (back into the holder's hand, never
     counted against the GW hand limit of 1: the deal ignores them) and the holder may give
     them to an ally (gw_combat_give); face up they are played only for their event (27.2).
     They are public (26.1): the GW panel lists them.
  4. A GW card's play in the Maneuver Step (27.1, 27.4; rule group "gw", warn by default): a
     belligerent plays one with its own impulse, one an impulse (combat and response cards
     apart), and its event takes place once the impulse's action is over (27.2: wait, later); a neutral plays one only for its event and after the belligerents have gone.

READINGS (questions to the table in docs/CASTLE_IE_PREGUNTAS_MESA.md, agent B):
  - the bonus reserve army is a full-strength reserve counter from the pool; the UK's a British
    army (the UK has no reserves), full strength;
  - "after all belligerent powers have gone" (27.4) is the end of the Maneuver Step (27.7);
  - a combat card played in a battle goes to the other side's main power when that is a
    player; otherwise the player who played it names the power (gw_combat).
"""
import copy
from typing import Dict, List, Optional

from sqlalchemy.orm.attributes import flag_modified

from . import cards as CARDS
from . import gw as G
from . import sequence as SEQ
from . import sequence_db as DB

GROUP = "gw"
UK_EVENTS = "pd.uk.events"
JYCA = "uk_gw_armies"            # the Join Your Country's Army counter
LONDON = "london"
KINDS = ("gw_combat",)
CHOICES = ("gw_ukec", "gw_combat_give")
LABEL = {"gw_combat": "Place a GW combat card in front of a power (26.1)"}


def combat_cards() -> List[str]:
    return sorted(n for n, c in CARDS.REGISTRY.items() if c.kind == "gw" and "gw_combat" in CARDS.timings(c))


def _soft(rule: str, msg: str, reading: bool = False) -> dict:
    return SEQ.problem(rule, GROUP, msg, reading=reading)


def _hard(rule: str, msg: str) -> dict:
    return SEQ.problem(rule, GROUP, msg, hard=True)


def _gwdb():
    from . import gw_db as GWDB
    return GWDB


def auto(game) -> bool:
    return SEQ.auto(game.game_variables or {}, "gw")


def _board():
    from ... import ie_tracks as T
    return T.board()


def _pool_left(ms: list, t: str) -> int:
    pc = _board()["pieces"].get(t) or {}
    return int(pc.get("count") or 1) - sum(1 for m in ms if isinstance(m, dict) and m.get("type") == t)


def _army(ms: list, p: str, reserve: bool) -> Optional[str]:
    """The lowest-numbered army counter of the pool (a reserve one, or a British one)."""
    pieces = _board()["pieces"]
    out = sorted((t for t, pc in pieces.items() if pc.get("group") == "army" and pc.get("power") == p
                  and not pc.get("minor") and bool(pc.get("reserveArmy")) == reserve
                  and not pc.get("indian") and t != "uk_cw" and _pool_left(ms, t) > 0),
                 key=lambda t: (pieces[t].get("army") or 99, t))
    return out[0] if out else None


def _name(t: str) -> str:
    return (_board()["pieces"].get(t) or {}).get("name") or t


# ── 1. National Will (25.6) ──────────────────────────────────────────────────

def will_ec(game, ms: list, gw: dict, p: str, n: int, new: List[dict], lines: List[str]) -> bool:
    """The National Will's EC (25.6, in place on ms), or False: the table's (as before)."""
    if not auto(game) or n <= 0:
        return False
    if p == "uk":
        from .control import control
        ctl = control(ms)
        spaces = sorted({m.get("space") for m in ms if isinstance(m, dict) and m.get("space") in ctl.board.spaces
                         and (_board()["pieces"].get(m.get("type")) or {}).get("group") == "army"
                         and ctl.unit_power(m) == "uk"})
        if not spaces:
            lines.append("The UK has no army on the map to attach its National Will EC to: none is placed (25.6.1)")
            return True
        opts = [{"id": s, "label": ctl.board.spaces[s].get("name") or s} for s in spaces]
        new.append(_gwdb()._choice(gw, "gw_ukec", "uk", "25.6.1", "The UK's National Will EC (25.6.1): attach it to "
                                   "one of its armies on the map", opts, [spaces[0]], data={"n": n}))
        return True
    placed = 0
    for _k in range(n):
        if _pool_left(ms, f"{p}_ec") <= 0:
            break
        ms.append({"kind": "piece", "type": f"{p}_ec", "space": f"pd.{p}.reserve", "ie_will": True})
        placed += 1
    if placed:
        lines.append(f"{G.cap(G.name(p))}'s National Will EC goes to its reserve box (25.6)")
    if placed < n:
        lines.append(f"{G.cap(G.name(p))} has no EC left in its pool for the National Will (25.6)")
    return True


def bonus_reserve(game, ms: list, p: str, track: str) -> Optional[str]:
    """A boost of a track at its top (25.6): a bonus reserve army (in place on ms). The text,
    or None: by hand (as before)."""
    if not auto(game):
        return None
    if p == "uk":
        t = _army(ms, "uk", False)
        if not t:
            return f"{track} already at its top: no British army left in the pool for the bonus army (25.6.1)"
        ms.append({"kind": "piece", "type": t, "space": UK_EVENTS, "ie_jyca": True})
        if not any(isinstance(m, dict) and m.get("type") == JYCA for m in ms):
            ms.append({"kind": "piece", "type": JYCA, "space": UK_EVENTS})
        return (f"{track} already at its top: {_name(t)} waits in the UK's Events box under Join Your Country's Army, "
                "for London at GW turn 1 (25.6.1)")
    t = _army(ms, p, True)
    if not t:
        return f"{track} already at its top: no reserve army left in the pool for the bonus reserve (25.6)"
    ms.append({"kind": "piece", "type": t, "space": f"pd.{p}.reserve", "ie_will": True})
    return f"{track} already at its top: a bonus reserve army, {_name(t)}, in the reserve box (25.6, over the limit)"


def uk_will_note(game) -> bool:
    """Whether the UK's special National Will rule is still the table's (25.6.1)."""
    return not auto(game)


# ── 2. Join Your Country's Army (33.2) ───────────────────────────────────────

def jyca(db, game, lines: List[str]) -> bool:
    """GW turn 1's Planning Step: the UK's armies gained at the outbreak go to London (33.2), its
    counter on them. False: the table's (as before)."""
    if not auto(game):
        return False
    gw = _gwdb()
    ms = gw._markers(game)
    moved = []
    for m in ms:
        if not isinstance(m, dict):
            continue
        pc = _board()["pieces"].get(m.get("type")) or {}
        if m.get("space") == UK_EVENTS and pc.get("group") == "army" and pc.get("power") == "uk":
            m["space"] = LONDON
            m.pop("ie_jyca", None)
            moved.append(m["type"])
    if moved:
        c = next((m for m in ms if isinstance(m, dict) and m.get("type") == JYCA), None)
        if c is None:
            ms.append({"kind": "piece", "type": JYCA, "space": LONDON})
        else:
            c["space"] = LONDON
        gw._save_markers(db, game, ms)
        lines.append("Join Your Country's Army (33.2): " + ", ".join(_name(t) for t in moved)
                     + " to London, the counter on them")
    else:
        lines.append("Join Your Country's Army (33.2): no UK army waits in its Events box")
    return True


# ── 3. the GW combat cards (26.1) ────────────────────────────────────────────

def _inst(db, game, nid: str):
    from ... import models as cm
    return (db.query(cm.CastleGameCardInstance).join(cm.CastleCard)
            .filter(cm.CastleGameCardInstance.game_id == game.id, cm.CastleGameCardInstance.deck_type == "gw",
                    cm.CastleCard.card_natural_id == nid).first())


def _player_id(game, p: str) -> Optional[int]:
    pl = next((x for x in game.players if x.faction == p and x.status == "confirmed"), None)
    return pl.id if pl else None


def combat(gw: Optional[dict]) -> Dict[str, dict]:
    return dict((gw or {}).get("combat") or {})


def deal_ignores(gw: Optional[dict]) -> set:
    """The card instances the GW deal does not count as held (26.1: never in the hand limit)."""
    return {int(r["iid"]) for r in combat(gw).values() if r.get("face_up") and r.get("iid")}


def place(db, game, gw: dict, nid: str, to: str) -> str:
    """The combat card face down in front of a power (26.1): out of the deck and the discards."""
    inst = _inst(db, game, nid)
    if inst is not None:
        inst.state = "in_play"
        inst.held_by_player_id = _player_id(game, to)
        db.flush()
    rec = combat(gw)
    rec[nid] = {"holder": to, "face_up": False, "iid": inst.id if inst is not None else None}
    gw["combat"] = rec
    gw.setdefault("combat_played", {}).pop(nid, None)
    name = (CARDS.get(nid) or CARDS.Card(nid, "gw")).name
    return f"{name} ({nid}) goes face down in front of {G.name(to)} (26.1): it is theirs from the next Planning Step"


def _allies(gw: dict, p: str) -> List[str]:
    a = G.side_of(gw.get("sides") or {}, p)
    return [q for q in (gw.get("sides") or {}).get(a) or [] if q != p and q in G.PLAYERS
            and q not in (gw.get("surrendered") or [])] if a else []


def turn_up(db, game, r: dict, nid: str) -> None:
    """A combat card in front of a player turns face up, into its holder's hand."""
    inst = _inst(db, game, nid)
    if inst is not None and r.get("holder"):
        inst.state = "in_hand"
        inst.held_by_player_id = _player_id(game, r["holder"])
        db.flush()
    r["face_up"] = True


def flip(db, game, gw: dict, new: List[dict], lines: List[str]) -> bool:
    """The Planning Step (26.1): the combat cards in front of players turn face up, into their
    holder's hand; each holder may give its to an ally. False: by hand (as before)."""
    if not auto(game):
        return False
    rec = combat(gw)
    done = []
    for nid, r in sorted(rec.items()):
        if r.get("face_up"):
            continue
        turn_up(db, game, r, nid)
        done.append(f"{(CARDS.get(nid) or CARDS.Card(nid, 'gw')).name} ({G.name(r.get('holder'))})")
        mates = _allies(gw, r.get("holder"))
        if mates and r.get("holder") in G.PLAYERS:
            new.append(_gwdb()._choice(gw, "gw_combat_give", r["holder"], "26.1",
                                       f"{G.cap(G.name(r['holder']))}: keep the face-up combat card "
                                       f"{(CARDS.get(nid) or CARDS.Card(nid, 'gw')).name} or give it to an ally (26.1)",
                                       [{"id": "keep", "label": "Keep it"}]
                                       + [{"id": q, "label": f"Give it to {G.name(q)}"} for q in mates],
                                       ["keep"], data={"nid": nid}))
            new[-1]["id"] += f".{nid}"                 # two combat cards may stand in front of one player
    db.flush()
    gw["combat"] = rec
    lines.append("The GW combat cards turn face up (26.1): " + (", ".join(done) if done else "none in front of anyone"))
    return True


def answer(db, game, gw: dict, ch: dict, picks: List[str]) -> str:
    """gw_db.answer for this module's choices."""
    kind, who, d = ch.get("kind"), ch.get("who"), ch.get("data") or {}
    if kind == "gw_ukec":
        gwm = _gwdb()
        ms = gwm._markers(game)
        sp = picks[0]
        n = int(d.get("n") or 1)
        put = 0
        for _k in range(n):
            if _pool_left(ms, "uk_ec") <= 0:
                break
            ms.append({"kind": "piece", "type": "uk_ec", "space": sp, "ie_will": True})
            put += 1
        gwm._save_markers(db, game, ms)
        nm = (_board()["by_id"].get(sp) or {}).get("name") or sp
        return (f"The UK's National Will EC goes to its army in {nm} (25.6.1)" if put else
                "The UK has no EC left in its pool for the National Will (25.6.1)")
    if kind == "gw_combat_give":
        nid = d.get("nid")
        to = picks[0]
        name = (CARDS.get(nid) or CARDS.Card(nid or "", "gw")).name
        if to == "keep":
            return f"{G.cap(G.name(who))} keeps the face-up combat card {name} (26.1)"
        rec = combat(gw)
        r = rec.get(nid) or {}
        inst = _inst(db, game, nid)
        if inst is not None:
            inst.held_by_player_id = _player_id(game, to)
            db.flush()
        rec[nid] = dict(r, holder=to)
        gw["combat"] = rec
        return f"{G.cap(G.name(who))} gives the face-up combat card {name} to {G.name(to)} (26.1)"
    return ""


def gw_combat_problems(c, args: dict) -> List[dict]:
    gw = _gwdb().state(c.game)
    if not gw or not c.gv.get("great_war"):
        return [_hard("26.1", "The Great War's sequence is not running")]
    nid, to = (args or {}).get("card"), (args or {}).get("to")
    if nid not in combat_cards():
        return [_hard("26.1", "Name one of the two GW combat cards (26.1)")]
    if to not in G.PLAYERS or not _player_id(c.game, to):
        return [_hard("26.1", "In front of which player (26.1)")]
    inst = _inst(c.db, c.game, nid)
    if inst is None:
        return [_hard("26.1", "That GW combat card is not in this game's deck")]
    rec = combat(gw).get(nid) or {}
    out: List[dict] = []
    if c.moderator:
        return out
    played = (gw.get("combat_played") or {}).get(nid)
    if played != c.power:
        out.append(_hard("26.1", "Only the power that played the combat card for its event places it (26.1)"))
        return out
    if rec and not rec.get("face_up") and inst.state == "in_play":
        out.append(_hard("26.1", "That card is already face down in front of a power (26.1)"))
    from .relations import ENEMY, relations
    if relations(c.gv).relation(c.power, to) != ENEMY:
        out.append(_soft("26.1", f"A combat card goes in front of the power it was played against (26.1): "
                                 f"{G.name(to)} is not your enemy", reading=True))
    return out


def gw_combat_apply(c, args: dict) -> dict:
    gwm = _gwdb()
    gw = copy.deepcopy(gwm.state(c.game) or {})
    text = place(c.db, c.game, gw, args["card"], args["to"])
    gwm._save(c.db, c.game, gw)
    gwm._line(c.db, c.game, c.uid, c.uname, "ie_gw_combat", text, faction=c.power, card=args["card"], to=args["to"])
    return {"text": text}


def panel(c, gw: dict, option) -> dict:
    """The GW panel's part: the combat cards (public, 26.1) and the viewer's gw_combat options."""
    rec = combat(gw)
    pub = [{"nid": n, "name": (CARDS.get(n) or CARDS.Card(n, "gw")).name, "holder": r.get("holder"),
            "face_up": bool(r.get("face_up"))} for n, r in sorted(rec.items())]
    opts = []
    for nid, who in sorted((gw.get("combat_played") or {}).items()):
        if not (c.moderator or who == c.power):
            continue
        name = (CARDS.get(nid) or CARDS.Card(nid, "gw")).name
        from .relations import ENEMY, relations
        rel = relations(c.gv)
        for q in G.PLAYERS:
            if q != who and rel.relation(who, q) == ENEMY:
                opts.append(option(c, "gw_combat", {"card": nid, "to": q},
                                   f"{name}: face down in front of {G.name(q)} (26.1)", group="gw"))
    return {"cards": pub, "options": opts}


# ── 4. a GW card's play in the Maneuver Step (27.1, 27.4) ────────────────────

def check_play(db, game, player, card, play_type: str, uid) -> Optional[dict]:
    """sequence_db.check_play in the Great War: the play's problems (group "gw") and the context
    note_play needs, or None (outside the GW's sequence or not a GW card)."""
    gw_db = _gwdb()
    gw = gw_db.state(game)
    if gw is None or getattr(card, "deck_type", None) != "gw" or player is None or player.faction not in G.PLAYERS:
        return None
    p, nid = player.faction, card.card_natural_id
    reg = CARDS.get(nid)
    tm = CARDS.timings(reg) if reg else ()
    out: List[dict] = []
    rec = combat(gw).get(nid) or {}
    if rec.get("face_up") and play_type != "event":
        out.append(_soft("27.2", "A face-up GW combat card is only played for its event, never for a bonus CP (27.2)"))
    if gw.get("stage") == "maneuver":
        war = (DB.get(game) or {}).get("war") or {}
        if p in (gw.get("neutral") or []):
            if play_type != "event":
                out.append(_soft("27.4", "A neutral plays its GW card only for its event (27.4)"))
            if not gw_db._maneuver_done(game, gw):
                out.append(_soft("27.4", "Neutrals play their GW card after every belligerent has gone (27.4)", reading=True))
        elif war.get("kind") == "gw" and tm and not set(tm) & {"gw_combat", "gw_response"}:
            from . import war_moves as WM
            from . import gw_order as ORDER
            if WM.actor_of(war, war.get("turn_of")) != p and not ORDER.may_take(war, p):     # 25.7.1
                out.append(_soft("27.1", "A GW card is played with one's own GW impulse (27.1)"))
            elif (war.get("gw_card") or {}).get(p) == int(war.get("impulse_no") or 0):
                out.append(_soft("27.1", "One GW card an impulse (27.1)"))
    from . import events as EV
    if EV.gw_live(game):
        out += EV.waiting_problems(game)
        if play_type == "event" and set(tm) & {"gw_impulse"} and gw.get("stage") != "maneuver":
            out.append(_hard("27.1", "A Great War event is played in the Maneuver Step (27.1)"))
        if nid == "IE-302" and play_type == "event" and not int(gw.get("war_turn") or 0):
            out.append(_hard("IE-302", "Major Power Entry cannot be played on GW turn 0 (the card)"))
    from . import responses as R
    out += R.moment_problems(db, game, card, p, play_type, True)
    why, warns = SEQ.judge(out, game.game_variables or {}, DB.is_moderator(game, uid))
    if why:
        raise ValueError(why)
    return {"gw": True, "warnings": warns, "nid": nid, "play_type": play_type,
            "combat": "gw_combat" in tm and play_type == "event"}


def wait(db, game, p: str, card, inst, uid, uname) -> bool:
    """27.2: "For the card's event, which will occur after the player conducts their action". The event of a card
    played in one's own GW impulse waits for the impulse to end (later()). Exhaustion's comes at once (27.3), and a
    neutral's too (27.4). False: the event goes on now."""
    st = DB.get(game) or {}
    war = st.get("war") if isinstance(st.get("war"), dict) else {}
    nid = card.card_natural_id
    reg = CARDS.get(nid)
    if war.get("kind") != "gw" or war.get("turn_of") != p or nid == "IE-310" or not reg or "gw_impulse" not in CARDS.timings(reg):
        return False
    st = copy.deepcopy(st)
    st["war"].setdefault("gw_later", []).append({"who": p, "no": int(war.get("impulse_no") or 0), "nid": nid,
                                                 "name": card.name, "inst": inst.id})
    DB.save(db, game, st)
    DB.log(db, game, uid, uname, "ie_event", {"faction": p, "nid": nid, "name": card.name,
                                              "text": "The event takes place after the action of this impulse (27.2)"})
    return True


def later(db, game, uid, uname) -> bool:
    """The impulse of a waiting GW card's event is over: the event (27.2). True: one was begun."""
    from . import events as EV
    st = DB.get(game) or {}
    war = st.get("war") if isinstance(st.get("war"), dict) else {}
    gv = game.game_variables or {}
    q = war.get("gw_later") or []
    x = next((x for x in q if war.get("turn_of") != x["who"] or int(war.get("impulse_no") or 0) != x["no"]), None)
    if x is None or gv.get("ie_battle") or gv.get("ie_naval") or war.get("opening"):
        return False
    st = copy.deepcopy(st)
    st["war"]["gw_later"] = [y for y in q if y != x]
    DB.save(db, game, st)
    from ... import models as cm
    inst = db.get(cm.CastleGameCardInstance, int(x["inst"]))
    if inst is None or inst.state == "in_hand" or not EV.gw_live(game):       # taken back by the moderator
        return True
    EV.push(db, game, x["nid"], x["who"], x["nid"], x["name"], inst=x["inst"], turn=game.current_turn or 1)
    EV.run(db, game, uid, uname)
    return True


def note_play(db, game, player, inst, ctx: dict, uid, uname) -> None:
    """After the GW card moved: the warnings in the journal, the impulse's card noted (27.1),
    and a combat card played for its event goes in front of the other side (26.1)."""
    gw_db = _gwdb()
    p = player.faction
    DB.warn(db, game, uid, uname, p, list(ctx.get("warnings") or []), "GW card")
    st = DB.get(game) or {}
    war = st.get("war") if isinstance(st.get("war"), dict) else None
    if war and war.get("kind") == "gw" and war.get("turn_of") and not ctx.get("combat"):
        st = copy.deepcopy(st)
        st["war"].setdefault("gw_card", {})[p] = int(war.get("impulse_no") or 0)
        from . import events as EV
        from . import gw_order as ORDER
        reg = CARDS.get(ctx["nid"])
        mine = ctx["play_type"] == "ops" or (reg and "gw_impulse" in CARDS.timings(reg))
        if mine and ORDER.may_take(war, p):          # 25.7.1: the card is played in the bonus impulse, taken by p
            war = st["war"]
            war["bonus"], war["turn_of"] = war["turn_of"], p
        if EV.gw_live(game) and war["turn_of"] == p and (ctx["play_type"] == "ops" or ctx["nid"] == "IE-310"):
            # 27.1 a bonus action at once; 27.3 Exhaustion's bonus CP: 1 CP and a second action in this impulse
            st["war"].setdefault("budget", {})[p] = int((war.get("budget") or {}).get(p) or 0) + 1
            st["war"]["gw_extra"] = {"power": p, "ops": ctx["play_type"] == "ops", "done": [
                war["impulse"]["kind"]] if (war.get("impulse") or {}).get("power") == p else []}
            DB.save(db, game, st)
            gw_db._wb_markers(db, game, dict(st["war"]["budget"]))
        else:
            DB.save(db, game, st)
    if not ctx.get("combat"):
        return
    gw = copy.deepcopy(gw_db.state(game) or {})
    gw.setdefault("combat_played", {})[ctx["nid"]] = p
    text = None
    bst = (game.game_variables or {}).get("ie_battle") or {}
    if auto(game) and bst:
        other = None
        if bst.get("attacker") == p:
            other = bst.get("main_defender")
        elif p in (bst.get("def_choices") or []) or bst.get("main_defender") == p:
            other = bst.get("attacker")
        if other in G.PLAYERS and _player_id(game, other):
            text = place(db, game, gw, ctx["nid"], other)
    gw_db._save(db, game, gw)
    if text is None:
        text = (f"{G.cap(G.name(p))} played the combat card {inst.card.name if inst.card else ctx['nid']} for its event: "
                "it goes face down in front of the power it was played against (26.1), from the GW panel")
    gw_db._line(db, game, uid, uname, "ie_gw_combat", text, faction=p, card=ctx["nid"])
