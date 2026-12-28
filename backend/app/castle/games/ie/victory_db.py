"""Imperial Elegy, phase IE-8: the VP (victory.py) against the database.

  report()   GET /ie/vp: each power's VP worked out from the map and its National Goals,
             against the VP track; a viewer sees the NGs of the powers he plays and the
             revealed ones, never another's secret NG (P13: their VP are left out and
             counted as hidden). The moderator sees them all.
  score()    the moments the rules score (25.5 at the Great War's outbreak, 2.2.1 at the
             end of turn 7, once the NGs are revealed): rule group "vp" in "warn" writes
             the computed VP and the gap with the track in the journal; in "enforce" it
             also moves the VP markers; "off", nothing. With "events" in ie_auto (goals.py) the
             markers always move, and the end of turn 7 names the winner.
  apply()    the moderator moves the VP markers to the computed VP, once no NG is secret
             (before that the public track would tell the secret goals).

Only games with game_variables.ie_seq: every hook returns at once in any other game,
so the games that were going on before play exactly as before (design section 6).
"""
import copy
from typing import Dict, Iterable, List, Optional

from sqlalchemy.orm.attributes import flag_modified

from ... import models as cm
from . import sequence as SEQ
from . import victory as V

SCORED_KEY = "ie_vp_scored"
GROUP = "vp"
VP_TOP = 15
MOMENT_LABEL = {"end": "the end of turn 7 (2.2.1)", "gw_outbreak": "the outbreak of the Great War (25.5)"}
NAME = {"germany": "Germany", "uk": "the UK", "france": "France", "austria": "Austria-Hungary",
        "russia": "Russia", "ottoman": "the Ottoman Empire"}


def has_seq(game) -> bool:
    gv = (game.game_variables or {}) if game is not None else {}
    return game is not None and game.game_type_code == "ie" and SEQ.state(gv) is not None


def has_map(game) -> bool:
    gv = game.game_variables or {}
    return bool(gv.get("ie_board")) and isinstance(gv.get("ie_markers"), list)


def automatic(game) -> bool:
    """The rules score by themselves, the VP track included, whatever the group "vp" says (goals.py)."""
    from . import goals
    return goals.on(game)


def held(db, game) -> Dict[str, List[dict]]:
    """{power: [{nid, secret, id}]} the National Goals in each power's hand."""
    rows = (db.query(cm.CastleGameCardInstance)
            .filter(cm.CastleGameCardInstance.game_id == game.id, cm.CastleGameCardInstance.deck_type == "ng",
                    cm.CastleGameCardInstance.state == "in_hand")
            .order_by(cm.CastleGameCardInstance.id).all())
    out: Dict[str, List[dict]] = {}
    for inst in rows:
        p = inst.held_by_player.faction if inst.held_by_player else None
        if p in V.PLAYERS:
            out.setdefault(p, []).append({"nid": inst.card.card_natural_id, "secret": bool(inst.secret), "id": inst.id})
    return out


def moment_of(game) -> str:
    return "gw_outbreak" if (game.game_variables or {}).get("great_war") else "end"


def scene(game, moment: Optional[str] = None, turn: Optional[int] = None) -> V.Scene:
    gv = game.game_variables or {}
    m = moment or moment_of(game)
    more = {"readings": {"militarism_marker": "once"}} if automatic(game) else {}
    return V.Scene(gv.get("ie_markers") or [], turn=int(turn or game.current_turn or 1), moment=m,
                   great_war=bool(gv.get("great_war")), effects=gv.get("ie_effects") or {},
                   manpower_bonus=gv.get("ie_manpower_bonus") or {}, **more)


def _totals(counted: Dict[str, dict]) -> Dict[str, int]:
    return {p: r["total"] for p, r in counted.items()}


def report(db, game, see: Optional[Iterable[str]] = None) -> dict:
    """The VP view. see: the powers whose secret NGs the viewer may see (None: all, the
    moderator)."""
    gv = game.game_variables or {}
    if not has_seq(game):
        return {"on": False, "seq": False}
    if not has_map(game):
        return {"on": False, "seq": True}
    s = scene(game)
    hands = held(db, game)
    visible = set(V.PLAYERS) if see is None else set(see)
    shown = {p: [h["nid"] for h in hands.get(p, []) if p in visible or not h["secret"]] for p in V.PLAYERS}
    hidden = {p: sum(1 for h in hands.get(p, []) if h["secret"] and p not in visible) for p in V.PLAYERS}
    counted = V.count(s, shown)
    powers = {}
    for p, r in counted.items():
        r = dict(r, hidden_ng=hidden[p], complete=hidden[p] == 0)
        if hidden[p]:
            r["diff"] = None                    # not to be read against the track: part is secret
        powers[p] = r
    complete = all(r["complete"] for r in powers.values())
    out = {"on": True, "seq": True, "mode": SEQ.mode(gv, GROUP), "auto": automatic(game), "moment": s.moment,
           "moment_label": MOMENT_LABEL[s.moment], "turn": s.turn, "great_war": s.great_war,
           "powers": powers, "auto_victory": V.auto_victory(s),
           "leaders": V.tied_top(_totals(counted)) if complete else None,
           "scored": gv.get(SCORED_KEY), "readings": V.READINGS}
    if gv.get("great_war"):
        track = {p: (r["track"] or 0) for p, r in counted.items()}
        sides = {p: V.side(s.markers, p) for p in V.PLAYERS}
        out["gw"] = {"sides": sides, "war_turn": int(gv.get("war_turn") or 0),
                     "turn5": V.gw_turn5_winner(track, sides, {p: s.stability(p) for p in V.PLAYERS}),
                     "if_won": {a: V.gw_alliance_winner(track, sides, a, int(gv.get("war_turn") or 0))
                                for a in ("ta", "te")}}
    return out


def _set_track(markers: list, totals: Dict[str, int], missing: bool = False) -> List[str]:
    """In place: each power's VP marker to vp.N (the track runs 0 to 15). The changes. missing: a power whose
    counter is off the board has it back, and a second one of it goes."""
    out = []
    for p, v in totals.items():
        mine = [x for x in markers if isinstance(x, dict) and x.get("type") == f"{p}_vp"]
        if missing and len(mine) > 1:
            markers[:] = [x for x in markers if not any(x is y for y in mine[1:])]
        m = mine[0] if mine else None
        if m is None and missing:
            m = {"kind": "piece", "type": f"{p}_vp", "space": None}
            markers.append(m)
        if not m:
            continue
        want = f"vp.{max(0, min(VP_TOP, int(v)))}"
        if m.get("space") != want:
            was = V.track([m], f"{p}_vp")
            m["space"] = want
            out.append(f"{NAME[p]} {was if was is not None else '?'} → {want[3:]}"
                       + (f" (computed {v})" if str(v) != want[3:] else ""))
    return out


def _write_markers(db, game, markers: list, extra: Optional[dict] = None) -> None:
    gv = dict(game.game_variables or {})
    gv["ie_markers"] = markers
    gv.update(extra or {})
    game.game_variables = gv
    flag_modified(game, "game_variables")
    db.flush()


def _text(counted: Dict[str, dict]) -> str:
    return " · ".join(f"{NAME[p]} {r['total']}" + (f" (track {r['track']})" if r["track"] != r["total"] else "")
                      for p, r in counted.items())


def score(db, game, turn: int, moment: str, uid: Optional[int], uname: str) -> Optional[dict]:
    """A scoring moment of the rules (the NGs are revealed by then). Games without
    ie_seq or the map, or with the group "vp" off: nothing."""
    if not has_seq(game) or not has_map(game):
        return None
    gv = game.game_variables or {}
    mode = "enforce" if automatic(game) else SEQ.mode(gv, GROUP)
    if mode == "off":
        return None
    s = scene(game, moment, turn)
    counted = V.count(s, {p: [h["nid"] for h in hs] for p, hs in held(db, game).items()})
    totals = _totals(counted)
    track = {p: r["track"] for p, r in counted.items()}
    rec = {"moment": moment, "turn": int(turn), "totals": totals, "track": track, "applied": mode == "enforce",
           **({"winners": V.tied_top(totals)} if automatic(game) and moment == "end" else {}),
           "ng": {p: [{"nid": x["nid"], "vp": x["vp"]} for x in r["ng"]] for p, r in counted.items()}}
    markers = copy.deepcopy(gv.get("ie_markers") or [])
    moved = _set_track(markers, totals, automatic(game)) if mode == "enforce" else []
    _write_markers(db, game, markers, {SCORED_KEY: rec})
    gaps = {p: totals[p] - (track[p] or 0) for p in totals if totals[p] != (track[p] or 0)}
    text = (f"VP scored at {MOMENT_LABEL[moment]}: {_text(counted)}"
            + (f". VP track moved: {'; '.join(moved)}" if moved
               else ". The VP track differs: the moderator applies the computed VP from the VP tab" if gaps and mode == "warn"
               else ""))
    if rec.get("winners"):                  # 2.2.1, 2.3
        who = " and ".join(NAME[p] for p in rec["winners"])
        text += f". {who[:1].upper()}{who[1:]} {'win' if len(rec['winners']) > 1 else 'wins'} the game"
    from .sequence_db import log
    log(db, game, uid, uname, "ie_vp_scored", {"moment": moment, "totals": totals, "track": track, "gaps": gaps,
                                                "mode": mode, "moved": moved, "text": text})
    return rec


def apply(db, game, uid: Optional[int], uname: str) -> dict:
    """The moderator: the VP markers to the computed VP (every NG counted: he sees them)."""
    if not has_seq(game):
        raise ValueError("This game plays without the sequence of play")
    if not has_map(game):
        raise ValueError("The map is off")
    gv = game.game_variables or {}
    hands = held(db, game)
    secret = sum(1 for hs in hands.values() for h in hs if h["secret"])
    if secret:
        # P13: the track is public; the VP of a secret NG on it would tell its holder's goal
        raise ValueError(f"{secret} National Goal{'s are' if secret != 1 else ' is'} still secret (2.4.1): the VP track "
                         f"would show {'them' if secret != 1 else 'it'}. It is moved when the National Goals are revealed")
    s = scene(game)
    counted = V.count(s, {p: [h["nid"] for h in hs] for p, hs in hands.items()})
    markers = copy.deepcopy(gv.get("ie_markers") or [])
    moved = _set_track(markers, _totals(counted), automatic(game))
    if not moved:
        return {"moved": [], "totals": _totals(counted)}
    _write_markers(db, game, markers)
    from .sequence_db import log
    log(db, game, uid, uname, "ie_vp_applied", {"moved": moved, "totals": _totals(counted),
                                                 "text": "The moderator set the VP track to the computed VP: " + "; ".join(moved)})
    return {"moved": moved, "totals": _totals(counted)}
