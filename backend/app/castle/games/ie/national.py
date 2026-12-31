"""Imperial Elegy: the peacetime leftovers of phases IE-2, IE-6 and IE-8 (docs/CASTLE_IE_REGLAS_DISENO.md):
national characteristics printed on the player displays (frontend img/ie-panels/display_<power>.webp,
"National Characteristics") and the National Goals' own abilities that are mechanical.

Behind the per-game switch SEQ.auto(gv, "nat") (sequence.AUTO; a game that already had the sequence
does not have it until its moderator ticks it, and plays as before):

  R-1  Continental Focus (33.1, German display): "Until GE unifies, their naval counter limit is two
       squadrons and two Dreadnoughts, pacification actions cost 2 CPs." Continental Power (33.4,
       Austrian display): "Pacification actions cost 2 CP." pacify_cost(), german_naval_limit().
  R-2  India after its independence (33.2.2): the UK keeps one Indian army at most, and India can
       never be controlled again (influence, diplomacy, pacification there: india_problems()). At war,
       India or Bengal occupied makes it unstable, and both, independent: india_at_war().
  R-3  City of Light (33.3, French display): "Reduce the FR player's City of Light points by 1 when
       Paris is occupied by an enemy power in wartime." city_of_light(), after every war action.
  33.3 The Third Republic (French display): "Once per turn, at the beginning of the alliance
       resolution step, gain 2 free CP that you may immediately spend on alliance track actions."
       An Alliance Resolution (8.6, the End Phase's or an event's) waits for France's choice
       (third_republic_offer, alliance_hold, answer): +2 to one MPIT marker, or +1 and then +1 more.
  30 Dec 2026, five the table still corrected by hand:
  33.2 Professional Army: "Prior to the GW, the British 1st Army has an innate +1 DRM if it is in the
       main attack/defense force." professional_army(), in every land battle's modifiers.
  33.2 Maintaining the Status Quo: the UK, primary belligerent and defender, may also ask neutral
       players to the war, who refuse at no cost. status_quo(), in the Alliance Step (war.py).
  33.4 Arbiter of Italy: until Italy unifies, Austria's war of liberation may target Italian
       spaces that are not in rebellion. arbiter(), in the targets of a declaration (war.py).
  33.5 Scorched Earth: the first key Russia loses in the GW costs no stability. 33.6: nor does the
       loss of Tunisia or Tripoli cost the Ottomans any. key_spared(), in gw_db._key_stability.
       READING: what cost nothing gives nothing when it is retaken.
  IE-224 Napoleon's Legacy (France's NG): "While this NG is revealed, decrease your stability loss
       for declaring wars of conquest by 2." napoleon(), called by war_db.declare.

Without the switch (and in every game):

  H-19 (15.2): a belligerent in its war's maneuver takes only the war's actions: no recruitment or
       refit (the "war" group, as war_loose does for moves); forts, EFs and new ships only warn
       (question 74 open). build_in_war(), panel_build(). Only where a server-run war is in its
       maneuver, as war_loose.panel_move.
  IE-238 Eastern Ambitions (Russia's NG), Special: "RU may spend 3 CP to reveal this card and take
       control of either Manchuria or Korea. RU cannot use this ability if this card is already
       revealed." A new action, ng_eastern, that a player chooses: offered only to Russia while it
       holds the card face down (the menu and the place panel are private, P13).
"""
import copy
import re
from typing import Dict, List, Optional, Tuple

from sqlalchemy.orm.attributes import flag_modified

from ... import models as cm
from . import sequence as SEQ
from . import sequence_db as DB

FEATURE = "nat"
PACIFY_COST_CONTINENTAL = 2
TR_FREE_CP = 2
NAPOLEON = "IE-224"
NAPOLEON_RELIEF = 2
EASTERN = "IE-238"
EASTERN_SPACES = ("manchuria", "korea")
EASTERN_COST = 3
INDIA = "india"
INDIA_ARMIES_AFTER = 1
FIRST_ARMY = "uk_army_1"
ITALIAN_SPACES = frozenset({"sardinian", "tuscan", "papal", "neapolitan"})      # nationalities (ie-board.json)
OT_SPARED = ("tunisia", "tripoli")


def on(gv: Optional[dict]) -> bool:
    return SEQ.auto(gv, FEATURE)


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def _who(p: str) -> str:
    return _cap(SEQ.label(p))


def _board() -> dict:
    from ... import ie_tracks as T
    return T.board()


def professional_army(gv: dict, force: List[dict]) -> List[tuple]:
    """33.2: the British 1st Army's innate +1 in the main force, before the Great War."""
    if on(gv) and not gv.get("great_war") and any(u.get("type") == FIRST_ARMY for u in force):
        return [("Professional Army (33.2)", 1)]
    return []


def status_quo(gv: dict, side: str, primary: Optional[str]) -> bool:
    """33.2, 8.1.1: the UK, defender and primary belligerent, may ask neutral players too."""
    return on(gv) and side == "defender" and primary == "uk"


def arbiter(gv: dict, attacker: str, nationalities, italy_unified: bool) -> bool:
    """33.4: Austria liberates an Italian space without rebels, until Italy unifies."""
    return on(gv) and attacker == "austria" and not italy_unified and bool(ITALIAN_SPACES & set(nationalities or ()))


def key_spared(gv: dict, gw: dict, power: str, key: str, lost: bool) -> Optional[str]:
    """33.5, 33.6: why this key lost (or retaken) in the Great War leaves the stability as it is.
    In place: remembers the first key Russia loses (gw["scorched"])."""
    if not on(gv):
        return None
    if power == "ottoman" and key in OT_SPARED:
        return "Local Autonomy, 33.6"
    if power == "russia":
        if lost and not gw.get("scorched"):
            gw["scorched"] = key
            return "Scorched Earth, 33.5"
        if not lost and gw.get("scorched") == key and not gw.get("scorched_back"):
            gw["scorched_back"] = True
            return "Scorched Earth, 33.5"
    return None


def germany_unified(markers: list) -> bool:
    from .end_phase import germany_unified as gu
    return gu(markers, _board())


# ── R-1 Continental Focus and Continental Power ──────────────────────────────

def pacify_cost(gv: dict, markers: list, power: str) -> Tuple[int, Optional[str]]:
    """(CP, why) of a pacification (12.11): 1, or 2 for Austria-Hungary (Continental Power, 33.4)
    and for Germany until it unifies (Continental Focus, 33.1)."""
    if on(gv):
        if power == "austria":
            return PACIFY_COST_CONTINENTAL, "Continental Power (33.4)"
        if power == "germany" and not germany_unified(markers):
            return PACIFY_COST_CONTINENTAL, "Continental Focus (33.1)"
    return 1, None


def german_naval_limit(gv: dict, markers: list) -> bool:
    """Whether Germany's naval limit of 4.2 (2 squadrons, 2 dreadnoughts) still holds as far as
    Continental Focus says: until Germany unifies (33.1). Without the switch it always holds
    (build.py then lifts it only with Naval Arms Race, as before)."""
    return not (on(gv) and germany_unified(markers))


# ── R-2 India after its independence (33.2.2) ────────────────────────────────

def india_independent(gv: dict) -> bool:
    return bool(gv.get("ie_india_independent"))


def india_army_problems(gv: dict, markers: list, pieces: dict) -> List[dict]:
    """A new Indian army after India's independence: one at most (33.2.2)."""
    if not (on(gv) and india_independent(gv)):
        return []
    n = sum(1 for m in markers if (pieces.get(m.get("type")) or {}).get("indian")
            and (pieces.get(m.get("type")) or {}).get("group") == "army"
            and not str(m.get("space") or "").startswith(("pd.", "gw.", "mpit.")) and m.get("space"))
    if n >= INDIA_ARMIES_AFTER:
        return [SEQ.problem("33.2.2", "build", f"After India's independence the UK has {INDIA_ARMIES_AFTER} Indian "
                                              "army at most (33.2.2)")]
    return []


def india_problems(gv: dict, sid: Optional[str], group: str) -> List[dict]:
    """Influence, diplomacy or a pacification in India after its independence: nobody may control
    India again (33.2.2). The India space only: "Bengal is treated as a separate space to India"."""
    if sid != INDIA or not (on(gv) and india_independent(gv)):
        return []
    return [SEQ.problem("33.2.2", group, "India became independent: nobody can control it again (33.2.2)")]


# ── H-19 (15.2): no building in its war's maneuver ───────────────────────────

H19_BARRED = (("recruit", None), ("fleet", "refit"))


def _barred(kind: str, what: Optional[str]) -> bool:
    return any(kind == k and (w is None or what == w) for k, w in H19_BARRED)


def _h19_msg(power: str) -> str:
    return (f"During its war's maneuver {_who(power)} takes only the war's actions: no recruitment or refit "
            "(15.2, H-19)")


def _h19_problem(power: str) -> dict:
    return SEQ.problem("15.2", "war", _h19_msg(power))


def build_in_war(c, kind: str, item: dict) -> Optional[dict]:
    """The problem of a build by a belligerent in its server-run war's maneuver (H-19), or None.
    Recruitment and refit are the "war" group's rule; a fort, an EF or a new ship only warn
    (READING, question 74: H-19 names recruitment and refit only)."""
    from . import war_loose as LOOSE
    if not LOOSE.belligerent_in_maneuver(c.gv, c.power):
        return None
    if _barred(kind, (item or {}).get("what")):
        return _h19_problem(c.power)
    if SEQ.mode(c.gv, "war") == "off":
        return None
    return SEQ.problem("15.2", "war", f"{_who(c.power)} is in its war's maneuver: whether it may build "
                                              "forts, EFs or ships then is not settled (15.2, H-19; a warning only)", reading=True)


def panel_build(c, options: List[dict]) -> List[dict]:
    """The place panel's Build group for a belligerent in its war's maneuver: recruitment and
    refit refused with the reason (the panel does not offer them even in "warn", as
    war_loose.panel_move); the moderator sees them as before."""
    from . import war_loose as LOOSE
    if c.moderator or not LOOSE.belligerent_in_maneuver(c.gv, c.power):
        return options
    out = []
    for o in options:
        if _barred(o.get("kind"), (o.get("args") or {}).get("what")):
            o = dict(o, ok=False, why=SEQ.judge([_h19_problem(c.power)], c.gv)[0] or _h19_msg(c.power), warn=[])
        out.append(o)
    return out


# ── 33.3 the Third Republic's free CP at an Alliance Resolution ──────────────

def _ms(game) -> list:
    return [copy.deepcopy(m) for m in (game.game_variables or {}).get("ie_markers") or [] if isinstance(m, dict)]


def _save_gv(db, game, **kw) -> None:
    gv = dict(game.game_variables or {})
    gv.update(kw)
    game.game_variables = gv
    flag_modified(game, "game_variables")
    db.flush()


def _gov(markers: list) -> Optional[dict]:
    return next((m for m in markers if m.get("type") == "france_government"), None)


def _france(game):
    return next((p for p in game.players if p.status == "confirmed" and p.faction == "france"), None)


def third_republic_ready(gv: dict, turn: int) -> bool:
    """France is the Third Republic and has not had its free CP this turn: the government marker on
    its Third Republic side (1), or on its "used" side (2) from an earlier turn's use."""
    g = _gov([m for m in gv.get("ie_markers") or [] if isinstance(m, dict)])
    face = int((g or {}).get("face") or 0)
    if face == 1:
        return gv.get("ie_tr_cp_turn") != turn
    return face == 2 and gv.get("ie_tr_cp_turn") is not None and gv.get("ie_tr_cp_turn") != turn


def tr_options(markers: list, cp: int) -> List[dict]:
    """The MPIT markers that may take the free CP (12.7: any power's, add only, 20 at most; Italy
    once unified, 8.5), +cp and +1 each; and not spending them."""
    from . import influence as INF
    out = [{"id": "none", "label": "Do not spend them"}]
    for target in INF.mpit_targets(markers):
        for kind in INF.MPIT_KINDS:
            cur = INF.mpit_value(markers, target, kind)
            if cur is None:
                continue
            for n in sorted({cp, 1}, reverse=True):
                if cur + n <= INF.MPIT_TOP:
                    out.append({"id": f"{target}.{kind}.{n}",
                                "label": f"+{n} {INF.power_name(target)} {INF.MPIT_NAMES[kind]} ({cur} → {cur + n})"})
    return out


def _tr_choice(markers: list, cp: int, cid: str) -> dict:
    return {"what": "choice", "id": cid, "who": "france", "kind": "nat_tr_cp", "rule": "33.3",
            "msg": f"The Third Republic (33.3): {cp} free CP to spend now on the MPIT, before the Alliance Resolution",
            "options": tr_options(markers, cp), "pick": 1, "default": ["none"], "data": {"cp": cp}}


def _open_choice(db, game, ch: dict) -> None:
    st = copy.deepcopy(DB.get(game))
    st["pending"] = list(st.get("pending") or []) + [ch]
    DB.save(db, game, st)


def _close_choice(db, game, cid: str) -> None:
    st = copy.deepcopy(DB.get(game))
    st["pending"] = [p for p in st.get("pending") or [] if not (p.get("what") == "choice" and p.get("id") == cid)]
    DB.save(db, game, st)


def _hold(game) -> Optional[dict]:
    return ((game.game_variables or {}).get("ie_alliance_res") or {}).get("hold")


def _set_hold(db, game, hold: Optional[dict]) -> None:
    gv = game.game_variables or {}
    res = copy.deepcopy(gv.get("ie_alliance_res") or {})
    if not res:
        return
    if hold:
        res["hold"] = hold
    else:
        res.pop("hold", None)
    _save_gv(db, game, ie_alliance_res=res)


def third_republic_offer(db, game, uid, uname, auto: bool = False) -> bool:
    """At the start of an Alliance Resolution (deck_engine.ie_alliance_resolution): France's choice
    of its free CP, and the resolution held until it answers. True when it waits."""
    gv = game.game_variables or {}
    turn = game.current_turn or 1
    if not on(gv) or not DB.on(game) or gv.get("great_war") or not gv.get("ie_alliance_res") \
            or not third_republic_ready(gv, turn) or _france(game) is None:
        return False
    if auto:
        _use_tr(db, game, turn)
        DB.log(db, game, uid, uname, "ie_nat_tr_cp", {"faction": "france", "text": "The Third Republic's 2 free CP "
                                                     "(33.3): not spent, the turn has moved on"})
        return False
    k = len([p for p in (DB.get(game) or {}).get("pending") or [] if p.get("kind") == "nat_tr_cp"])
    ch = _tr_choice(_ms(game), TR_FREE_CP, f"t{turn}.tr_cp.{k}")
    _open_choice(db, game, ch)
    _set_hold(db, game, {"power": "france", "choice": ch["id"], "why": "33.3"})
    DB.log(db, game, uid, uname, "ie_nat_tr_cp", {"faction": "france", "text": "The Third Republic (33.3): 2 free CP "
                                                 "for the MPIT before the Alliance Resolution, France's choice"})
    return True


def _use_tr(db, game, turn: int) -> None:
    ms = _ms(game)
    g = _gov(ms)
    if g is not None:
        g["face"] = 2
    _save_gv(db, game, ie_markers=ms, ie_tr_cp_turn=turn)


def alliance_hold(db, game, uid, uname, auto: bool = False) -> Optional[dict]:
    """deck_engine._ie_alliance_run asks first: the hold to answer with while France chooses, or
    None to go on. With auto (the turn advance) the choice is dropped, said so (P3)."""
    h = _hold(game)
    if not h:
        return None
    if not auto:
        return dict(h)
    if any(p.get("id") == h.get("choice") for p in (DB.get(game) or {}).get("pending") or []):
        _close_choice(db, game, h["choice"])
        DB.log(db, game, uid, uname, "ie_end_choice", {"id": h["choice"], "kind": "nat_tr_cp", "who": "france",
                                                       "picks": ["none"], "default": True,
                                                       "text": "The Third Republic's free CP not spent "
                                                               "[by default at the turn advance]"})
    _use_tr(db, game, game.current_turn or 1)
    _set_hold(db, game, None)
    return None


def answer(db, game, c: dict, picks: List[str], uid, uname, by_default: bool = False) -> dict:
    """end_db.answer hands over a choice "nat_*". The Third Republic's: the MPIT marker moves; with
    1 CP left, a second choice; otherwise the Alliance Resolution goes on."""
    from . import influence as INF
    cp = int((c.get("data") or {}).get("cp") or TR_FREE_CP)
    pick = (picks or ["none"])[0]
    ms = _ms(game)
    left = 0
    if pick == "none":
        text = "The Third Republic (33.3) does not spend its free CP" if cp == TR_FREE_CP \
            else "The Third Republic (33.3) does not spend its last free CP"
    else:
        target, kind, n = pick.split(".")
        n = int(n)
        cur = INF.mpit_value(ms, target, kind)
        new = cur + n
        m = next(x for x in ms if x.get("type") == f"{target}_mpit_{kind}")
        m["space"] = f"mpit.{target}.{new if new <= 10 else new - 10}"
        if new > 10:
            m["face"] = 1
        else:
            m.pop("face", None)
        left = cp - n
        text = (f"The Third Republic (33.3): {n} free CP to {INF.power_name(target)}'s {INF.MPIT_NAMES[kind]} "
                f"influence on the MPIT ({cur} → {new})")
        _save_gv(db, game, ie_markers=ms)
    _close_choice(db, game, c["id"])
    if by_default:
        text += " [by default at the turn advance]"
    DB.log(db, game, uid, uname, "ie_end_choice", {"id": c["id"], "kind": c.get("kind"), "who": c.get("who"),
                                                   "picks": list(picks or []), "text": text, "default": by_default})
    turn = game.current_turn or 1
    if left > 0 and not by_default:
        ch = _tr_choice(_ms(game), left, c["id"] + ".b")
        _open_choice(db, game, ch)
        _set_hold(db, game, {"power": "france", "choice": ch["id"], "why": "33.3"})
        return {"text": text}
    _use_tr(db, game, turn)
    _set_hold(db, game, None)
    if (game.game_variables or {}).get("ie_alliance_res"):
        from ... import deck_engine
        deck_engine._ie_alliance_run(db, game, uid, uname, auto=by_default)
    return {"text": text}


# ── R-3 City of Light (33.3) ─────────────────────────────────────────────────

def _paris_occupier(markers: list) -> Optional[str]:
    for m in markers:
        if m.get("space") == "paris":
            g = re.match(r"^(\w+)_occupied$", m.get("type") or "")
            if g and g.group(1) != "france":
                return g.group(1)
    return None


def city_of_light(db, game, uid, uname) -> None:
    """After every war action (actions._then_peace): Paris newly occupied by an enemy power, the City
    of Light marker one point down (0 at least). Once per occupation: game_variables.ie_col_paris
    holds the occupier until the occupation ends."""
    gv = game.game_variables or {}
    if game is None or game.game_type_code != "ie" or not on(gv):
        return
    ms = _ms(game)
    occ = _paris_occupier(ms)
    was = gv.get("ie_col_paris")
    if occ == was:
        return
    if not occ:
        _save_gv(db, game, ie_col_paris=None)
        return
    col = next((m for m in ms if m.get("type") == "france_city_of_light"), None)
    if col is None:
        _save_gv(db, game, ie_col_paris=occ)
        return
    before = int(col.get("face") or 0)
    after = max(0, before - 1)
    if after:
        col["face"] = after
    else:
        col.pop("face", None)
    _save_gv(db, game, ie_markers=ms, ie_col_paris=occ)
    DB.log(db, game, uid, uname, "ie_nat_city_of_light",
           {"faction": "france", "occupier": occ, "from": before, "to": after,
            "text": f"Paris occupied by {SEQ.label(occ)}: the City of Light {before} → {after} (33.3)"})


# ── 33.2.2 India at war ──────────────────────────────────────────────────────

def india_at_war(db, game, uid, uname) -> None:
    """33.2.2, after every war action, the Great War's too: India or Bengal occupied by an enemy turns the Indian
    Stability marker to its unstable side; both occupied, India gains independence at once (its units are not
    displaced in the Great War)."""
    gv = game.game_variables or {}
    if game.game_type_code != "ie" or not on(gv):
        return
    from .relations import ENEMY, relations
    ms = _ms(game)
    rel = relations(gv, ms)
    held = [s for s in (INDIA, "bengal") if rel.ctl.occupier(s) and rel.relation("uk", rel.ctl.occupier(s)) == ENEMY]
    if not held:
        return
    names = " and ".join(_space_name(s) for s in held)
    mk = next((m for m in ms if m.get("type") == "uk_india"), None)
    if mk is not None and not int(mk.get("face") or 0) and not india_independent(gv):
        mk["face"] = 1
        _save_gv(db, game, ie_markers=ms)
        DB.log(db, game, uid, uname, "ie_nat_india", {"faction": "uk", "spaces": held,
                                                      "text": f"{names} occupied by the enemy: India is unstable (33.2.2)"})
    if len(held) < 2 or india_independent(game.game_variables or {}):
        return
    from . import end_db as END
    from . import end_phase as EP
    from . import end_steps as ES
    from ... import rng as _rng
    ms = _ms(game)
    turn = int(game.current_turn or 1)
    rng = _rng.rng_for(db, game)
    owner = rel.ctl.owner(INDIA)
    ms[:] = [m for m in ms if not (m.get("space") == INDIA and m.get("type") == "woi")]
    r = ES.Run(ms, game.game_variables or {}, lambda n, why: rng.die(int(n), why=why), rel.board, turn, _board())
    r.independence({"independent": [{"space": INDIA, "loser": owner if owner in SEQ.ORDER else None,
                                     "marked": EP._mark_independent(ms, INDIA)}]}, displace=not gv.get("great_war"))
    _save_gv(db, game, ie_markers=ms, ie_india_independent=turn)
    for x in r.steps:
        DB.log(db, game, uid, uname, "ie_nat_india", {"faction": "uk", "text": f"{names} occupied by the enemy (33.2.2): {x['text']}"})
    for c in r.choices:
        c["id"] = f"india.{c['id']}"
    END._open(db, game, r.choices)
    for u in r.unstable:
        END.unstable(db, game, uid, uname, u.get("why") or "India independent")


# ── IE-224 Napoleon's Legacy ─────────────────────────────────────────────────

def _ng(db, game, power: str, nid: str):
    player = next((p for p in game.players if p.status == "confirmed" and p.faction == power), None)
    if player is None:
        return None
    return next((i for i in db.query(cm.CastleGameCardInstance).filter(
        cm.CastleGameCardInstance.game_id == game.id, cm.CastleGameCardInstance.deck_type == "ng",
        cm.CastleGameCardInstance.state == "in_hand",
        cm.CastleGameCardInstance.held_by_player_id == player.id).all()
        if i.card is not None and i.card.card_natural_id == nid), None)


def napoleon(db, game, power: str, aim: Optional[str], stab: List[dict]) -> List[dict]:
    """war_db.declare: France declares a war of conquest with Napoleon's Legacy revealed (face up in
    its hand): its stability loss 2 less (never a gain)."""
    if power != "france" or aim != "conquest" or not on(game.game_variables or {}):
        return stab
    inst = _ng(db, game, "france", NAPOLEON)
    if inst is None or inst.secret:
        return stab
    out = []
    for s in stab:
        if s.get("power") == "france" and int(s.get("delta") or 0) < 0:
            s = dict(s, delta=min(0, int(s["delta"]) + NAPOLEON_RELIEF),
                     why=f"{s.get('why')}, 2 less with Napoleon's Legacy revealed ({NAPOLEON})")
        out.append(s)
    return out


# ── IE-238 Eastern Ambitions: the Special ────────────────────────────────────

KIND_EASTERN = "ng_eastern"


def _space_name(sid: str) -> str:
    from . import influence as INF
    return INF.name(sid)


def eastern_why_not(c, args: dict) -> List[dict]:
    from . import influence as INF
    if not INF.map_on(c.gv):
        return [SEQ.problem("12.1", "influence", "The map is not in use in this game", hard=True)]
    if c.power != "russia":
        return [SEQ.problem(EASTERN, "influence", "Only Russia has this ability (Eastern Ambitions)", hard=True)]
    sid = (args or {}).get("space")
    if sid not in EASTERN_SPACES:
        return [SEQ.problem(EASTERN, "influence", "Take control of Manchuria or Korea (Eastern Ambitions)", hard=True)]
    inst = _ng(c.db, c.game, "russia", EASTERN)
    if inst is None:
        return [SEQ.problem(EASTERN, "influence", "Eastern Ambitions is not among your National Goals", hard=True)]
    if not inst.secret:
        return [SEQ.problem(EASTERN, "influence", "Eastern Ambitions is revealed already: its ability is used "
                                                  "(\"RU cannot use this ability if this card is already revealed\")",
                            hard=True)]
    ms = INF.markers_of(c.gv)
    if INF.control(ms, sid) == "russia":
        return [SEQ.problem(EASTERN, "influence", f"Russia controls {_space_name(sid)} already", hard=True)]
    return SEQ.spend_problems(c.st(), c.power, "other", EASTERN_COST)


def eastern_apply(c, args: dict) -> dict:
    """3 CP; the card revealed (its own journal line, ng_revealed); Russian control in the space.
    READING: every other influence or control marker there (a player's, a minor's, IMP) leaves the
    space; the units stay."""
    from . import influence as INF
    from ... import deck_engine
    sid = args["space"]
    inst = _ng(c.db, c.game, "russia", EASTERN)
    deck_engine.ie_ng_reveal(c.db, c.game, c.player, inst.id, c.uid, c.uname)
    st = DB.sync(c.db, c.game, c.uid, c.uname)
    text = f"Eastern Ambitions (IE-238), its Special: Russia takes control of {_space_name(sid)}"
    st, _line = SEQ.spend(st, c.power, "other", EASTERN_COST, text[:120])
    DB.save(c.db, c.game, st)
    ms = INF.markers_of(dict(c.game.game_variables or {}))
    ms = [copy.deepcopy(m) for m in ms]
    pieces = INF._pieces()
    gone = []
    keep = []
    own = None
    for m in ms:
        if m.get("space") == sid and (pieces.get(m.get("type")) or {}).get("group") in ("influence", "minor_control", "imp"):
            if m.get("type") == "russia_infl" and own is None:
                own = m
                keep.append(m)
                continue
            gone.append(m.get("type"))
            continue
        keep.append(m)
    if own is None:
        own = {"kind": "piece", "type": "russia_infl", "space": sid}
        keep.append(own)
    own["face"] = 1
    _save_gv(c.db, c.game, ie_markers=keep)
    left = SEQ.cp_left(st)
    if gone:
        text += " (" + ", ".join(sorted(set(INF._pieces().get(t, {}).get("name", t) for t in gone))) + " removed)"
    DB.log(c.db, c.game, c.uid, c.uname, "ie_nat_eastern", {"faction": c.power, "space": sid, "removed": gone,
                                                            "cp": EASTERN_COST, "left": left, "text": text})
    return {"cp": EASTERN_COST, "left": left, "text": text}


def _held_secret(c) -> bool:
    if c.power != "russia":
        return False
    inst = _ng(c.db, c.game, "russia", EASTERN)
    return inst is not None and bool(inst.secret)


def menu_options(c, option) -> List[dict]:
    """The impulse menu: Russia's Eastern Ambitions while it holds the card face down (P13: only its
    own menu, which lists its hand already)."""
    if not _held_secret(c):
        return []
    return [option(c, KIND_EASTERN, {"space": s}, f"Eastern Ambitions: reveal it and take control of "
                                                     f"{_space_name(s)}", cp=EASTERN_COST) for s in EASTERN_SPACES]


def place_options(c, place: str, option) -> List[dict]:
    if place not in EASTERN_SPACES or not _held_secret(c):
        return []
    return [option(c, KIND_EASTERN, {"space": place}, f"Eastern Ambitions (IE-238): reveal it and take control of "
                                                         f"{_space_name(place)}", cp=EASTERN_COST,
                   group=KIND_EASTERN)]


ACTIONS: Dict[str, tuple] = {
    KIND_EASTERN: (eastern_why_not, eastern_apply, "Eastern Ambitions: take Manchuria or Korea (IE-238)"),
}
