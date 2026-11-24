from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session, selectinload, joinedload, object_session
from datetime import datetime, timezone
from pathlib import Path
import json
import re
import unicodedata
from typing import List, Optional

from ..database import get_db
from .. import models, schemas, auth as auth_utils
from ..models import GAME_FACTIONS, GAME_ELO_ATTR
from ..audit import log_action

router = APIRouter(prefix="/api/tournaments", tags=["tournaments"])

series_router = APIRouter(prefix="/api/tournament-series", tags=["tournament-series"])


# ── Points tables ─────────────────────────────────────────────────────────────

_POINTS: dict[str, dict[int, int]] = {
    "his": {1: 10000, 2: 1000, 3: 100, 4: 10, 5: 1, 6: 0},
    "vq":  {1: 10000, 2: 1000, 3: 100, 4: 10, 5: 1, 6: 0},
    "tm":  {1: 10000, 2: 215,  3: 4,   4: 0},
}


def _parse_points(raw) -> Optional[dict[int, int]]:
    """'7,4,2,1,0,0' → {1: 7, 2: 4, …}; None or empty → None (the standard table)."""
    if not raw:
        return None
    vals = [int(x) for x in str(raw).replace(" ", "").split(",") if x != ""]
    return {i + 1: v for i, v in enumerate(vals)} or None


def _points_of(t: models.Tournament, g: models.Game) -> dict[int, int]:
    """Points per place of a game in a tournament: the tournament's own table
    (League and Cup Season 1), else the standard one of the game's title."""
    return _parse_points(getattr(t, "points", None)) or _POINTS.get(g.game_type or "his", _POINTS["his"])


# Victory types that grant 10 bonus VP to the winner in tournament rankings
_AUTO_VICTORY_BONUS_VP = 10
_AUTO_VICTORY_TYPES = {"military", "religious", "catholic_rebellion"}


# ── helpers ───────────────────────────────────────────────────────────────────

def _t_out(t: models.Tournament, player_count: Optional[int] = None) -> schemas.TournamentOut:
    cnt = player_count if player_count is not None else len(t.players)
    top = sorted(
        [p for p in t.players if p.final_position is not None and not p.disqualified],
        key=lambda p: p.final_position,
    )[:3]
    return schemas.TournamentOut(
        id=t.id,
        name=t.name,
        code=t.code,
        season=t.season,
        series_id=t.series_id,
        series_code=t.series.code if t.series else None,
        series_name=t.series.name if t.series else None,
        description=t.description,
        game_type=t.game_type or "his",
        created_by_id=t.created_by_id,
        status=t.status,
        created_at=t.created_at,
        started_at=t.started_at,
        ended_at=t.ended_at,
        player_count=cnt,
        top_players=[_tp_out(p) for p in top],
    )


def _tp_out(tp: models.TournamentPlayer) -> schemas.TournamentPlayerOut:
    return schemas.TournamentPlayerOut(
        user_id=tp.user_id,
        user_name=tp.user.display_name if tp.user else str(tp.user_id),
        country=tp.user.country if tp.user else None,
        final_position=tp.final_position,
        disqualified=tp.disqualified,
        round=tp.round if tp.round is not None else 1,
        status=tp.status or "active",
        notes=tp.notes,
        license=tp.license,
        yellow_cards=tp.yellow_cards or 0,
        replaces=_replaces(tp),
        joined_at=tp.joined_at,
    )


def _replaces(tp) -> list[int]:
    return [int(x) for x in (tp.replaces or "").split(",") if x.strip().isdigit()] if tp else []


def _compute_standings(t: models.Tournament) -> list[schemas.TournamentStandingRow]:
    """Compute live standings: points, VP, avg, Buchholtz — sub-aware."""
    completed = [g for g in t.games if g.status == models.GameStatus.completed]
    tp_map    = {tp.user_id: tp for tp in t.players}
    stages    = _ordered_stages(t)
    faults    = _faults(t)

    # Phase 1 – per-player raw data
    # Points come from each game's own game_type — correct for multigame tournaments
    pgames: dict = {}
    helped = _helped(t)     # a table only helped to finish gives that player nothing
    for g in completed:
        g_pts           = _points_of(t, g)
        finisher_ids    = [gp.user_id for gp in g.players]
        is_auto_victory = (g.victory_type or "") in _AUTO_VICTORY_TYPES
        for gp in g.players:
            uid   = gp.user_id
            if (g.id, uid) in helped:
                continue
            won   = gp.faction == g.winning_faction
            bonus = _AUTO_VICTORY_BONUS_VP if (won and is_auto_victory) else 0
            pgames.setdefault(uid, []).append({
                "position": gp.final_position or 999,
                "pts":      g_pts.get(gp.final_position or 999, 0),
                "vp":       (gp.victory_points or 0) + bonus,
                "opp_ids":  [f for f in finisher_ids if f != uid],
            })

    # Phase 2 – aggregate. Averages count EVERY appearance (substitute games a
    # player won AND lost) so the numerator and denominator always cover the same
    # set of games — otherwise a sub who won one game and lost another gets an
    # inflated average (sum of both points over a denominator of one).
    pstats: dict = {}
    for uid, games in pgames.items():
        cnt       = len(games)
        total_pts = sum(e["pts"] for e in games)
        total_vp  = sum(e["vp"] for e in games)
        pstats[uid] = {"pts": total_pts, "vp": total_vp, "denom": cnt,
                       "avg_vp": total_vp, "cnt": cnt}

    # Phase 3 – Buchholtz + build rows
    rows = []
    all_ids = {tp.user_id for tp in t.players if (tp.status or "active") != "waiting"} | set(pgames.keys())
    for uid in all_ids:
        tp   = tp_map.get(uid)
        user = tp.user if tp else None
        st   = pstats.get(uid, {"pts": 0, "vp": 0, "denom": 0, "avg_vp": 0, "cnt": 0})
        buch = sum(
            pstats.get(opp, {}).get("pts", 0)
            for e in pgames.get(uid, [])
            for opp in e["opp_ids"]
        )
        avg_pts = round(st["pts"] / st["denom"], 1) if st["denom"] else 0.0
        avg_vp  = round(st["avg_vp"] / st["denom"], 1) if st["denom"] else 0.0
        if user is None:
            user = next((gp.user for g in t.games for gp in g.players if gp.user_id == uid), None)
        rows.append(schemas.TournamentStandingRow(
            wins=sum(1 for e in pgames.get(uid, []) if e["position"] == 1),
            faults=len(faults.get(uid, [])),
            cells=_player_cells(t, uid, stages, tp, faults),
            cell_seats=_player_cell_seats(t, uid),
            notes=(tp.notes if tp and tp.notes else None) or _auto_notes(t, uid, faults),
            rating=(getattr(user, GAME_ELO_ATTR.get(t.game_type, "elo_rating"), None) if user else None)
                   if t.game_type in GAME_ELO_ATTR else (user.elo_rating if user else None),
            user_id=uid,
            user_name=user.display_name if user else str(uid),
            country=user.country if user else None,
            round=tp.round if (tp and tp.round is not None) else 1,
            games_count=st["cnt"],
            points=st["pts"],
            avg_points=avg_pts,
            buchholtz=buch,
            total_vp=st["vp"],
            avg_vp=avg_vp,
            disqualified=tp.disqualified if tp else False,
        ))

    # Sort: only apply criteria sort for unranked tournaments
    has_ranking = any(tp.final_position is not None for tp in t.players)
    series_code = (t.series.code or "").upper() if t.series else ""
    if not has_ranking:
        if series_code == "IHISC":
            rows.sort(key=lambda r: (r.disqualified, -r.avg_points, -r.round, -r.avg_vp))
        elif series_code == "IHISL":
            rows.sort(key=lambda r: (r.disqualified, -r.round, -r.points, -r.total_vp))
        elif series_code == "IHIST":
            rows.sort(key=lambda r: (r.disqualified, -r.points, -r.buchholtz, -r.total_vp))
        else:
            rows.sort(key=lambda r: (r.disqualified, -r.points, -r.buchholtz, -r.avg_points))
    else:
        rows.sort(key=lambda r: (r.disqualified, -r.points, -r.buchholtz, -r.avg_points))
    return rows


# ── Tournament structure: stages, schedule, per-format standings ───────────────
# A game's stage ("Round 1a", "Group 2", "Play-In", "Final", "Round 3"…) places
# it in the tournament. The Cup plays paired rounds to a final (average points,
# then average VP), the League groups then a play-in and a final (total points,
# then faults, VP, wins, places, fastest wins), the Trilogy a Swiss (total
# points, Buchholz, VP). Formats come from the series unless one is set.

_SERIES_FORMAT = {"IHISC": "cup", "IHISL": "league", "IHIST": "swiss"}


def _format_of(t: models.Tournament) -> Optional[str]:
    if t.format:
        return t.format
    return _SERIES_FORMAT.get((t.series.code or "").upper()) if t.series else None


def _stage_key(name: str, first_seen: int):
    """Play order of stage names: groups, rounds (1a, 1b, 2a…), play-ins,
    semifinals, the final; anything else by first appearance."""
    import re
    n = (name or "").strip().lower()
    num = re.search(r"(\d+)\s*([a-z])?\b", n)
    k = (int(num.group(1)), num.group(2) or "") if num else (0, "")
    for rank, word in enumerate(("group", "round", "play", "semi", "final")):
        if n.startswith(word):
            return (rank, k, first_seen)
    return (9, k, first_seen)


def _stage_number(name: str) -> Optional[int]:
    import re
    m = re.match(r"\s*round\s*(\d+)", (name or "").lower())
    return int(m.group(1)) if m else None


def _ordered_stages(t: models.Tournament) -> list[str]:
    seen: dict = {}
    for g in sorted(t.games, key=lambda g: g.id):
        if g.stage and g.stage not in seen:
            seen[g.stage] = len(seen)
    for pt in _open_planned(t):
        if pt.stage and pt.stage not in seen:
            seen[pt.stage] = len(seen)
    if _format_of(t) == "cup":
        # Rounds a qualified player skips (BYE) show even before their tables exist
        top = max((tp.round or 1 for tp in t.players), default=1)
        have = {_stage_number(st) for st in seen}
        for n in range(1, top):
            if n not in have:
                for half in ("a", "b"):
                    seen.setdefault(f"Round {n}{half}", len(seen))
    return sorted(seen, key=lambda st: _stage_key(st, seen[st]))


def _helped(t: models.Tournament) -> set:
    """(game id, user id) of the tables a player only helped to finish: the
    substitution says so (helped), or they came in as a substitute while they had
    a game of their own in the same stage (round, group). The result of such a
    table does not count for them in the tournament; their own game does. (The
    rating is another matter: games.py, _elo_recipient.)"""
    seated: dict = {}
    for g in t.games:
        if g.stage:
            for gp in g.players:
                seated.setdefault((gp.user_id, g.stage), []).append(g)
    out = set()
    for g in t.games:
        for sb in g.substitutions:
            uid = sb.in_user_id
            if not any(gp.user_id == uid for gp in g.players):
                continue
            if getattr(sb, "helped", False):
                out.add((g.id, uid))
                continue
            if not g.stage:
                continue
            own = [o for o in seated.get((uid, g.stage), []) if o.id != g.id
                   and not any(s2.in_user_id == uid for s2 in o.substitutions)]
            if own:
                out.add((g.id, uid))
    return out


def _game_entries(t: models.Tournament) -> dict:
    """Per player, one entry per completed game: stage, code, place, points, VP.
    A table a player only helped to finish (_helped) gives them nothing."""
    out: dict = {}
    helped = _helped(t)
    for g in t.games:
        if g.status != models.GameStatus.completed:
            continue
        g_pts = _points_of(t, g)
        auto = (g.victory_type or "") in _AUTO_VICTORY_TYPES
        ids = [gp.user_id for gp in g.players]
        for gp in g.players:
            if (g.id, gp.user_id) in helped:
                continue
            won = gp.faction == g.winning_faction
            out.setdefault(gp.user_id, []).append({
                "stage": g.stage, "code": g.external_id or f"#{g.id}", "position": gp.final_position or 999,
                "pts": g_pts.get(gp.final_position or 999, 0),
                "vp": (gp.victory_points or 0) + (_AUTO_VICTORY_BONUS_VP if won and auto else 0),
                "won": won, "turn": g.turn_ended, "opp_ids": [x for x in ids if x != gp.user_id],
            })
    return out


def _faults(t: models.Tournament) -> dict:
    """Who left which table (substituted out: a forfeit or a removal), per player."""
    out: dict = {}
    for g in t.games:
        for s in g.substitutions:
            out.setdefault(s.out_user_id, []).append((g, s))
    return out


def _auto_notes(t: models.Tournament, uid: int, faults: dict) -> Optional[str]:
    """What the sheets wrote by hand: substitutions in, forfeits out."""
    bits = []
    for g in sorted(t.games, key=lambda g: g.external_id or ""):
        for s in g.substitutions:
            when = " before it began" if s.turn == 0 else f" in Turn {s.turn}" if s.turn else ""
            code = g.external_id or f"#{g.id}"
            if s.in_user_id == uid:
                helped_only = any(gp.user_id == uid for gp in g.players) and (g.id, uid) in _helped(t)
                bits.append(f"{'Helped to finish' if helped_only else 'Substitution in'} {code}{when}"
                            + (" (does not count)" if helped_only else ""))
            if s.out_user_id == uid:
                bits.append(f"Left {code}-{s.faction.capitalize()}{when}")
    return "; ".join(bits) or None


def _hidden_helped(t: models.Tournament, uid: int) -> set:
    """Game ids of the tables uid only helped to finish that their stage's cell
    leaves out: those beside a table of their own there (the note says it). A
    helped table that is all they played in a stage stays in the cell (Cup
    Season 1: Daniel Squindo's Round 2 is C016), marked as not counting."""
    helped = {gid for gid, u in _helped(t) if u == uid}
    own = {g.stage for g in t.games if g.stage and g.id not in helped
           and any(gp.user_id == uid for gp in g.players)}
    return {g.id for g in t.games if g.id in helped and g.stage in own}


def _player_cell_seats(t: models.Tournament, uid: int) -> dict:
    """Per stage, the seats behind the table codes of _player_cells: the power
    the player had at each table (the sheets coloured the cell with it), and
    the tables they left (DISQ) with the power they left."""
    helped = {gid for gid, u in _helped(t) if u == uid}
    hidden = _hidden_helped(t, uid)
    out: dict = {}
    for g in sorted(t.games, key=lambda g: g.external_id or ""):
        if not g.stage:
            continue
        code = g.external_id or f"#{g.id}"
        gt = g.game_type or "his"
        for gp in g.players:
            if gp.user_id == uid and g.id not in hidden:   # a table only helped beside their own: just the note
                out.setdefault(g.stage, []).append({"code": code, "game_id": g.id, "faction": gp.faction, "game_type": gt,
                                                    **({"helped": True} if g.id in helped else {})})
        for sb in g.substitutions:
            if sb.out_user_id == uid:
                out.setdefault(g.stage, []).append({"code": code, "game_id": g.id, "faction": sb.faction, "game_type": gt,
                                                    "left": True})
    return out


def _player_cells(t: models.Tournament, uid: int, stages: list, tp, faults: dict) -> dict:
    """Per stage: the table code the player sits at, DISQ where they left it,
    BYE where their round says they skipped that stage (Cup)."""
    cells: dict = {}
    hidden = _hidden_helped(t, uid)
    for g in t.games:
        if not g.stage:
            continue
        if any(gp.user_id == uid for gp in g.players) and g.id not in hidden:   # helped beside their own: only the note
            cells.setdefault(g.stage, []).append(g.external_id or f"#{g.id}")
    for g, s in faults.get(uid, []):
        if g.stage:
            cells.setdefault(g.stage, []).append("DISQ")
    out = {st: " · ".join(v) for st, v in cells.items()}
    rnd = (tp.round if tp and tp.round else 1)
    for st in stages:
        n = _stage_number(st)
        if st not in out and n is not None and rnd > n:
            out[st] = "BYE"
    return out


def _stage_table(t: models.Tournament, stage: str, entries: dict, faults: dict, users: dict) -> dict:
    """Standings of one stage (a League group, the play-in, the final): points,
    then fewer faults, VP, wins, 2nd/3rd… places and the fastest wins."""
    games = [g for g in t.games if g.stage == stage]
    ids = []
    for g in games:
        for gp in g.players:
            if gp.user_id not in ids:
                ids.append(gp.user_id)
        for sub in g.substitutions:
            if sub.out_user_id not in ids:
                ids.append(sub.out_user_id)
    # A replacement takes over the slot: in this stage its row carries the record
    # of the players it replaced (and of those they had replaced), if they played here
    replaced_by: dict = {}
    for tp in t.players:
        for r in _replaces(tp):
            replaced_by.setdefault(r, tp.user_id)
    present = set(ids)

    def holder(uid):
        seen, cur = {uid}, uid
        while replaced_by.get(cur) in present and replaced_by[cur] not in seen:
            cur = replaced_by[cur]
            seen.add(cur)
        return cur

    slots: dict = {}
    for uid in ids:
        slots.setdefault(holder(uid), []).append(uid)
    rows = []
    for uid, members in slots.items():
        es = [e for m in members for e in entries.get(m, []) if e["stage"] == stage]
        places = [sum(1 for e in es if e["position"] == k) for k in range(1, 7)]
        win_turns = sorted(e["turn"] or 99 for e in es if e["won"])
        u = users.get(uid)
        rows.append({
            "user_id": uid, "user_name": u.display_name if u else str(uid), "country": u.country if u else None,
            "games": len(es), "points": sum(e["pts"] for e in es), "total_vp": sum(e["vp"] for e in es),
            "wins": places[0], "places": places,
            "faults": sum(1 for g, _ in faults.get(uid, []) if g.stage == stage),
            "carries": [users[m].display_name if m in users else str(m) for m in members if m != uid],
        })
        rows[-1]["_key"] = (-rows[-1]["points"], rows[-1]["faults"], -rows[-1]["total_vp"],
                            *[-x for x in places], *win_turns)
    rows.sort(key=lambda r: r["_key"])
    keys = [r.pop("_key") for r in rows]
    done = sum(1 for g in games if g.status == models.GameStatus.completed)
    pending = sum(1 for pt in _open_planned(t) if pt.stage == stage)
    out = {"stage": stage, "rows": rows, "games": len(games) + pending, "completed": done}
    out["_keys"] = keys
    return out


_ORD = {1: "Best", 2: "2nd", 3: "3rd", 4: "4th"}


def _league_outlook(t: models.Tournament, tables: list) -> Optional[dict]:
    """The League's way to the Final while it is being played: who goes straight
    to the Final (each group's winner, confirmed once the group is over), the
    provisional Play-In tables, and the Final's six seats with where each comes from.

    Play-In (as the League's sheet computes it): the 2nds, 3rds and 4ths of the
    groups are each ranked among themselves (points, then the group tiebreakers)
    and dealt in zigzag: table 1 takes the best and the 4th best 2nd, the 2nd and
    3rd best 3rd, the best and the 4th best 4th; table 2 the rest. If a table
    would hold three players of the same group, the 4ths are swapped."""
    groups = [tb for tb in tables if tb["stage"].lower().startswith("group")]
    if len(groups) < 2:
        return None
    dq = {tp.user_id for tp in t.players if tp.disqualified}

    def person(r, group):
        return {"user_id": r["user_id"], "user_name": r["user_name"], "country": r["country"], "group": group}

    winners, by_rank = [], {2: [], 3: [], 4: []}
    for tb in groups:
        eligible = [(r, k) for r, k in zip(tb["rows"], tb["_keys"]) if r["user_id"] not in dq]
        complete = tb["games"] > 0 and tb["completed"] >= tb["games"]
        if eligible:
            winners.append({"source": f"{tb['stage']} Winner", "confirmed": complete,
                            "player": person(eligible[0][0], tb["stage"])})
        else:
            winners.append({"source": f"{tb['stage']} Winner", "confirmed": False, "player": None})
        for rank in (2, 3, 4):
            if len(eligible) >= rank:
                r, k = eligible[rank - 1]
                by_rank[rank].append((k, person(r, tb["stage"])))

    playin_codes = sorted({g.external_id for g in t.games if (g.stage or "").lower() == "play-in" and g.external_id}
                          | {pt.code for pt in t.planned_tables if (pt.stage or "").lower() == "play-in"})
    codes = (playin_codes + ["Play-In 1", "Play-In 2"])[:2]
    playin = None
    if all(len(v) == 4 for v in by_rank.values()):
        ranked = {rank: [p for _, p in sorted(v, key=lambda x: x[0])] for rank, v in by_rank.items()}
        for rank, ps in ranked.items():
            for i, p in enumerate(ps):
                p["role"] = f"{_ORD[i + 1]} {_ORD[rank]}"     # "Best 2nd", "2nd 2nd", … "4th 4th"
                p["_order"] = (rank, i)
        deal = {2: ([0, 3], [1, 2]), 3: ([1, 2], [0, 3]), 4: ([0, 3], [1, 2])}
        tables_ = [[], []]
        for rank in (2, 3, 4):
            for ti in (0, 1):
                tables_[ti] += [ranked[rank][i] for i in deal[rank][ti]]

        def crowded(tb):
            return any(sum(1 for p in tb if p["group"] == gname) >= 3 for gname in {p["group"] for p in tb})
        if crowded(tables_[0]) or crowded(tables_[1]):
            a4 = [p for p in tables_[0] if p in ranked[4]]
            b4 = [p for p in tables_[1] if p in ranked[4]]
            for x, y in ((a4[1], b4[1]), (a4[1], b4[0]), (a4[0], b4[1]), (a4[0], b4[0])):
                t0 = [y if p is x else p for p in tables_[0]]
                t1 = [x if p is y else p for p in tables_[1]]
                if not crowded(t0) and not crowded(t1):
                    x["adjusted"] = y["adjusted"] = True
                    tables_ = [t0, t1]
                    break
        groups_done = all(w["confirmed"] for w in winners)
        # The order in which they choose their powers: the 2nds, then the 3rds,
        # then the 4ths, each by their standing (the sheet: position, then points)
        playin = []
        for i in (0, 1):
            ps = sorted(tables_[i], key=lambda p: p["_order"])
            for n, p in enumerate(ps, 1):
                p["pick"] = n
            playin.append({"code": codes[i], "provisional": not groups_done,
                           "players": [{k: v for k, v in p.items() if k != "_order"} for p in ps]})

    # The Final: the group winners, then the Play-In winners (once those games are over)
    final = list(winners)
    for code in codes:
        g = next((g for g in t.games if g.external_id == code), None)
        win = None
        if g and g.status == models.GameStatus.completed:
            gp = next((gp for gp in g.players if gp.final_position == 1), None)
            if gp and gp.user:
                win = {"user_id": gp.user_id, "user_name": gp.user.display_name, "country": gp.user.country, "group": code}
        final.append({"source": f"{code} Winner", "confirmed": bool(win), "player": win})
    return {"playin": playin, "final": final}


def _open_planned(t: models.Tournament) -> list:
    """The planned tables that are not games yet (a game with the same code replaces its plan)."""
    codes = {(g.external_id or "").upper() for g in t.games}
    return [pt for pt in (t.planned_tables or []) if pt.code.upper() not in codes]


def _planned_out(t: models.Tournament, pt: models.TournamentPlannedTable, users: dict) -> dict:
    def person(uid):
        u = users.get(uid)
        return {"user_id": uid, "name": u.display_name if u else f"#{uid}", "country": u.country if u else None}
    seats = []
    for s in pt.seats or []:
        seats.append({
            "faction": s.get("faction"),
            "player": person(s["user_id"]) if s.get("user_id") else None,
            "candidates": [person(c) for c in s.get("candidates") or []],
            "label": s.get("label") or None,
        })
    return {
        "id": None, "planned_id": pt.id, "code": pt.code, "stage": pt.stage,
        "game_type": pt.game_type or t.game_type or "his", "status": "planned",
        "moderator": pt.moderator.display_name if pt.moderator else None, "moderator_id": pt.moderator_id,
        "note": pt.note, "seats": seats, "players": [], "substitutions": [],
    }


def _schedule(t: models.Tournament, stages: list) -> list:
    """Every table of the tournament by stage, the ones still to play included,
    and the planned tables that are not games yet."""
    order = {st: i for i, st in enumerate(stages)}
    out = []
    for g in sorted(t.games, key=lambda g: (order.get(g.stage, 999), g.external_id or "", g.id)):
        seats = GAME_FACTIONS.get(g.game_type or "his", [])
        players = sorted(g.players, key=lambda gp: seats.index(gp.faction) if gp.faction in seats else 99)
        out.append({
            "id": g.id, "code": g.external_id or f"#{g.id}", "stage": g.stage, "game_type": g.game_type or "his",
            "status": g.status.value if hasattr(g.status, "value") else str(g.status),
            "turn": g.turn_ended, "victory_type": g.victory_type, "winning_faction": g.winning_faction,
            "completed_at": g.completed_at.isoformat() if g.completed_at else None,
            "moderator": g.table_moderator.display_name if g.table_moderator else None,
            "players": [{"user_id": gp.user_id, "name": gp.user.display_name if gp.user else str(gp.user_id),
                         "country": gp.user.country if gp.user else None, "faction": gp.faction,
                         "position": gp.final_position, "vp": gp.victory_points} for gp in players],
            "substitutions": [{"faction": sb.faction, "out": sb.out_user.display_name if sb.out_user else None,
                               "in": sb.in_user.display_name if sb.in_user else None, "turn": sb.turn}
                              for sb in g.substitutions],
        })
    planned = _open_planned(t)
    if planned:
        ids = {uid for pt in planned for st in (pt.seats or [])
               for uid in [st.get("user_id")] + list(st.get("candidates") or []) if uid}
        db = object_session(t)
        users = {u.id: u for u in db.query(models.User).filter(models.User.id.in_(ids)).all()} if ids and db else {}
        rows = [_planned_out(t, pt, users) for pt in planned]
        out.extend(rows)
        out.sort(key=lambda r: (order.get(r["stage"], 999), r["status"] == "planned", r["code"]))
    return out


def _sync_players_from_games(db: Session, t: models.Tournament) -> bool:
    """Auto-add any player who appeared in a tournament game but isn't registered. Returns True if rows were added."""
    registered = {tp.user_id for tp in t.players}
    added = False
    for g in t.games:
        for gp in g.players:
            if gp.user_id not in registered:
                db.add(models.TournamentPlayer(tournament_id=t.id, user_id=gp.user_id))
                registered.add(gp.user_id)
                added = True
    return added


def _t_detail(t: models.Tournament) -> schemas.TournamentDetailOut:
    fmt = _format_of(t)
    stages = _ordered_stages(t)
    league_tables = []
    entries = _game_entries(t)
    faults = _faults(t)
    users = {tp.user_id: tp.user for tp in t.players if tp.user}
    for g in t.games:
        for gp in g.players:
            if gp.user:
                users.setdefault(gp.user_id, gp.user)
        for sb in g.substitutions:
            if sb.out_user:
                users.setdefault(sb.out_user_id, sb.out_user)
    game_count = len(t.games)
    completed = sum(1 for g in t.games if g.status == models.GameStatus.completed)
    if fmt == "league":
        league_tables = [_stage_table(t, st, entries, faults, users) for st in stages]

    # Per-player games/wins counts within this tournament (a table only helped
    # to finish is not one of the player's games: _helped)
    stats: dict = {}
    helped = _helped(t)
    for g in t.games:
        if g.status != models.GameStatus.completed:
            continue
        for gp in g.players:
            if (g.id, gp.user_id) in helped:
                continue
            s = stats.setdefault(gp.user_id, {"games": 0, "wins": 0})
            s["games"] += 1
            if gp.faction == g.winning_faction:
                s["wins"] += 1

    def _tp(p: models.TournamentPlayer) -> schemas.TournamentPlayerOut:
        st = stats.get(p.user_id, {"games": 0, "wins": 0})
        return schemas.TournamentPlayerOut(
            user_id=p.user_id,
            user_name=p.user.display_name if p.user else str(p.user_id),
            country=p.user.country if p.user else None,
            final_position=p.final_position,
            disqualified=p.disqualified,
            round=p.round if p.round is not None else 1,
            status=p.status or "active",
            notes=p.notes,
            license=p.license,
            yellow_cards=p.yellow_cards or 0,
            replaces=_replaces(p),
            joined_at=p.joined_at,
            games_count=st["games"],
            wins_count=st["wins"],
            elo=(getattr(p.user, GAME_ELO_ATTR.get(t.game_type or "his", "elo_rating"), None) if p.user else None),
        )

    return schemas.TournamentDetailOut(
        id=t.id,
        name=t.name,
        code=t.code,
        season=t.season,
        series_id=t.series_id,
        series_code=t.series.code if t.series else None,
        series_name=t.series.name if t.series else None,
        description=t.description,
        game_type=t.game_type or "his",
        created_by_id=t.created_by_id,
        status=t.status,
        created_at=t.created_at,
        started_at=t.started_at,
        ended_at=t.ended_at,
        players=[_tp(p) for p in sorted(t.players, key=lambda p: (p.final_position or 9999, p.joined_at))],
        standings=_compute_standings(t),
        game_count=game_count,
        completed_game_count=completed,
        format=fmt,
        rules=t.rules,
        points=t.points,
        stages=stages,
        stage_tables=[{k: v for k, v in tb.items() if k != "_keys"} for tb in league_tables],
        league_outlook=_league_outlook(t, league_tables) if league_tables else None,
        schedule=_schedule(t, stages),
    )


# ── Tournament Series ─────────────────────────────────────────────────────────

@series_router.post("/", response_model=schemas.TournamentSeriesOut, status_code=201)
def create_series(
    data: schemas.TournamentSeriesCreate,
    db: Session = Depends(get_db),
    _: models.User = Depends(auth_utils.require_admin),
):
    code = data.code.strip().upper()
    if db.query(models.TournamentSeries).filter(models.TournamentSeries.code == code).first():
        raise HTTPException(status_code=409, detail=f"Series code '{code}' already exists")
    s = models.TournamentSeries(
        name=data.name.strip(),
        code=code,
        game_type=data.game_type,
        description=data.description,
    )
    db.add(s)
    db.commit()
    db.refresh(s)
    return s


@series_router.get("/", response_model=List[schemas.TournamentSeriesOut])
def list_series(db: Session = Depends(get_db)):
    return db.query(models.TournamentSeries).order_by(models.TournamentSeries.code).all()


# ── Seasons (Tournament editions) ─────────────────────────────────────────────

@router.post("/", response_model=schemas.TournamentOut, status_code=201)
def create_tournament(
    data: schemas.TournamentCreate,
    db: Session = Depends(get_db),
    admin: models.User = Depends(auth_utils.require_moderator_or_admin),
):
    series = db.query(models.TournamentSeries).filter(models.TournamentSeries.id == data.series_id).first()
    if not series:
        raise HTTPException(status_code=404, detail="Series not found")

    t = models.Tournament(
        series_id=series.id,
        name=data.name.strip(),
        season=data.season,
        description=data.description,
        game_type=series.game_type,
        created_by_id=admin.id,
    )
    db.add(t)
    db.flush()
    log_action(db, admin, f"Created tournament '{t.name}'", "tournament", t.id)
    db.commit()
    db.refresh(t)
    return _t_out(t, player_count=0)


@router.get("/", response_model=List[schemas.TournamentOut])
def list_tournaments(db: Session = Depends(get_db)):
    # Eager-load the relationships walked by _sync_players_from_games and _t_out
    # so listing all tournaments is a handful of queries instead of an N+1 storm
    # (tournaments × games × players) that could time out on large datasets.
    ts = (
        db.query(models.Tournament)
        .options(
            joinedload(models.Tournament.series),
            selectinload(models.Tournament.players),
            selectinload(models.Tournament.games).selectinload(models.Game.players),
        )
        .order_by(models.Tournament.created_at.desc())
        .all()
    )
    changed = any(_sync_players_from_games(db, t) for t in ts)
    if changed:
        db.commit()
        for t in ts:
            db.refresh(t)
    return [_t_out(t) for t in ts]


@router.get("/{tournament_id}", response_model=schemas.TournamentDetailOut)
def get_tournament(tournament_id: int, db: Session = Depends(get_db)):
    t = (
        db.query(models.Tournament)
        .options(
            joinedload(models.Tournament.series),
            selectinload(models.Tournament.players).joinedload(models.TournamentPlayer.user),
            selectinload(models.Tournament.games).selectinload(models.Game.players),
            selectinload(models.Tournament.games).selectinload(models.Game.substitutions),
        )
        .filter(models.Tournament.id == tournament_id)
        .first()
    )
    if not t:
        raise HTTPException(status_code=404, detail="Tournament not found")
    if _sync_players_from_games(db, t):
        db.commit()
        db.refresh(t)
    return _t_detail(t)


# ---- One-off import from the Google Sheets the tournaments used to live in ----
_BACKFILL_FILE = Path(__file__).resolve().parent.parent / "data" / "tournament_backfill.json"


def _norm_name(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[\s\-.]+", " ", s).strip().casefold()


# ── Planned tables (the ones that are not games yet) ───────────────────────────

def _clean_seats(db: Session, t: models.Tournament, seats: list) -> list:
    factions = GAME_FACTIONS.get(t.game_type or "his", GAME_FACTIONS["his"])
    known = {u.id for u in db.query(models.User.id).all()}
    out = []
    for i, s in enumerate(seats[:len(factions)]):
        uid = s.user_id if s.user_id in known else None
        cands = [c for c in dict.fromkeys(s.candidates or []) if c in known and c != uid]
        out.append({"faction": s.faction if s.faction in factions else factions[i],
                    "user_id": uid, "candidates": [] if uid else cands,
                    "label": None if uid else ((s.label or "").strip()[:80] or None)})
    return out


def _planned_or_404(db: Session, tournament_id: int, planned_id: Optional[int] = None):
    t = db.query(models.Tournament).filter(models.Tournament.id == tournament_id).first()
    if not t:
        raise HTTPException(status_code=404, detail="Tournament not found")
    if planned_id is None:
        return t, None
    pt = db.query(models.TournamentPlannedTable).filter(
        models.TournamentPlannedTable.id == planned_id,
        models.TournamentPlannedTable.tournament_id == tournament_id).first()
    if not pt:
        raise HTTPException(status_code=404, detail="Planned table not found")
    return t, pt


@router.post("/{tournament_id}/planned", status_code=201)
def create_planned_table(
    tournament_id: int,
    data: schemas.PlannedTableIn,
    db: Session = Depends(get_db),
    actor: models.User = Depends(auth_utils.require_moderator_or_admin),
):
    t, _ = _planned_or_404(db, tournament_id)
    code = data.code.strip().upper()
    if any((g.external_id or "").upper() == code for g in t.games) or any(p.code.upper() == code for p in t.planned_tables):
        raise HTTPException(status_code=409, detail=f"{code} already exists in this tournament")
    pt = models.TournamentPlannedTable(
        tournament_id=t.id, code=code, stage=(data.stage or "").strip() or None, game_type=t.game_type,
        moderator_id=data.moderator_id, note=(data.note or "").strip() or None, seats=_clean_seats(db, t, data.seats))
    db.add(pt)
    db.flush()
    log_action(db, actor, f"Planned table {code} in tournament '{t.name}'", "tournament", t.id)
    db.commit()
    return {"id": pt.id}


@router.put("/{tournament_id}/planned/{planned_id}")
def update_planned_table(
    tournament_id: int,
    planned_id: int,
    data: schemas.PlannedTableIn,
    db: Session = Depends(get_db),
    actor: models.User = Depends(auth_utils.require_moderator_or_admin),
):
    t, pt = _planned_or_404(db, tournament_id, planned_id)
    code = data.code.strip().upper()
    if code != pt.code.upper() and (any((g.external_id or "").upper() == code for g in t.games)
                                    or any(p.code.upper() == code for p in t.planned_tables if p.id != pt.id)):
        raise HTTPException(status_code=409, detail=f"{code} already exists in this tournament")
    pt.code = code
    pt.stage = (data.stage or "").strip() or None
    pt.moderator_id = data.moderator_id
    pt.note = (data.note or "").strip() or None
    pt.seats = _clean_seats(db, t, data.seats)
    log_action(db, actor, f"Edited planned table {code} in tournament '{t.name}'", "tournament", t.id)
    db.commit()
    return {"id": pt.id}


@router.delete("/{tournament_id}/planned/{planned_id}", status_code=204)
def delete_planned_table(
    tournament_id: int,
    planned_id: int,
    db: Session = Depends(get_db),
    actor: models.User = Depends(auth_utils.require_moderator_or_admin),
):
    t, pt = _planned_or_404(db, tournament_id, planned_id)
    log_action(db, actor, f"Removed planned table {pt.code} from tournament '{t.name}'", "tournament", t.id)
    db.delete(pt)
    db.commit()


@router.post("/{tournament_id}/backfill")
def backfill_from_sheets(
    tournament_id: int,
    apply: bool = False,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth_utils.require_admin),
):
    """Compare this edition with its Google Sheet (snapshot in data/tournament_backfill.json):
    game stages and moderators, player notes, round, DISQ, licenses, waiting list and
    withdrawals, substitution turns and the rules. Without ?apply=true nothing is written;
    the answer lists what would change, what could not be matched, and every result on
    the site that differs from the sheet (those are reported, never changed)."""
    t = (
        db.query(models.Tournament)
        .options(
            joinedload(models.Tournament.series),
            selectinload(models.Tournament.players).joinedload(models.TournamentPlayer.user),
            selectinload(models.Tournament.games).selectinload(models.Game.players),
            selectinload(models.Tournament.games).selectinload(models.Game.substitutions),
        )
        .filter(models.Tournament.id == tournament_id)
        .first()
    )
    if not t:
        raise HTTPException(status_code=404, detail="Tournament not found")
    key = f"{(t.series.code or '').upper() if t.series else ''}-{t.season}"
    try:
        data = json.loads(_BACKFILL_FILE.read_text(encoding="utf-8")).get(key)
    except (OSError, ValueError):
        data = None
    if not data:
        raise HTTPException(status_code=404, detail=f"No sheet data for {key}")

    users: dict = {}
    for u in db.query(models.User).all():
        users.setdefault(_norm_name(u.display_name), []).append(u)
    changes, warnings, checks = [], [], []

    def user_of(name: str, what: str):
        found = users.get(_norm_name(name)) or []
        if len(found) == 1:
            return found[0]
        warnings.append(f"{what}: {'no user' if not found else 'several users'} named “{name}”")
        return None

    def change(kind, target, field, old, new, do):
        changes.append({"kind": kind, "target": target, "field": field, "old": old, "new": new})
        if apply:
            do()

    # Tournament
    fmt = data.get("format")
    if fmt and t.format != fmt:
        change("tournament", t.name, "format", t.format, fmt, lambda: setattr(t, "format", fmt))
    pts = data.get("points")
    if pts and (t.points or "") != pts:
        change("tournament", t.name, "points per place", t.points or "standard", pts,
               lambda: setattr(t, "points", pts))
    rules = data.get("rules")
    if rules and (t.rules or "") != rules:
        change("tournament", t.name, "rules", f"{len(t.rules or '')} characters", f"{len(rules)} characters",
               lambda: setattr(t, "rules", rules))

    # Games: stage, moderator; results only checked
    games = {(g.external_id or "").upper(): g for g in t.games}
    missing = []
    for row in data.get("games", []):
        g = games.get(row["code"])
        if not g:
            missing.append(row["code"])
            continue
        if row.get("stage") and g.stage != row["stage"]:
            change("game", row["code"], "stage", g.stage, row["stage"], lambda g=g, v=row["stage"]: setattr(g, "stage", v))
        if row.get("moderator"):
            mu = user_of(row["moderator"], f"{row['code']} moderator")
            if mu and g.table_moderator_id != mu.id:
                old = g.table_moderator.display_name if g.table_moderator else None
                change("game", row["code"], "moderator", old, mu.display_name,
                       lambda g=g, v=mu.id: setattr(g, "table_moderator_id", v))
        if g.status == models.GameStatus.completed and any(s.get("position") for s in row.get("seats", [])):
            by_user = {gp.user_id: gp for gp in g.players}
            by_fac = {gp.faction: gp for gp in g.players}
            for sb in g.substitutions:          # the sheet may name the player who left the seat
                if sb.faction in by_fac:
                    by_user.setdefault(sb.out_user_id, by_fac[sb.faction])
            for seat in row["seats"]:
                found = users.get(_norm_name(seat["name"])) or []
                gp = next((by_user[u.id] for u in found if u.id in by_user), None)
                if not gp:
                    checks.append(f"{row['code']}: {seat['name']} is not among the site's players")
                    continue
                if seat.get("position") is not None and gp.final_position != seat["position"]:
                    checks.append(f"{row['code']}: {seat['name']} position site {gp.final_position} · sheet {seat['position']}")
                if seat.get("vp") is not None and gp.victory_points is not None and int(gp.victory_points) != seat["vp"]:
                    checks.append(f"{row['code']}: {seat['name']} VP site {gp.victory_points} · sheet {seat['vp']}")
            if row.get("turn") and g.turn_ended and g.turn_ended != row["turn"]:
                checks.append(f"{row['code']}: turn site {g.turn_ended} · sheet {row['turn']}")
            if row.get("victory_type") and g.victory_type and g.victory_type != row["victory_type"]:
                checks.append(f"{row['code']}: victory site {g.victory_type} · sheet {row['victory_type']}")
    # Tables not on the site yet: their plan as the sheet has it (confirmed
    # players, or texts such as "Group 3 Winner"), as planned tables
    factions = GAME_FACTIONS.get(t.game_type or "his", GAME_FACTIONS["his"])
    have_plan = {p.code.upper(): p for p in t.planned_tables}
    rows_by_code = {r["code"]: r for r in data.get("games", [])}
    played_missing = [code for code in missing
                      if any(st.get("position") for st in rows_by_code[code].get("seats", []))]
    if played_missing:
        warnings.append("Played in the sheet but not on the site (skipped): " + ", ".join(played_missing))
    for code in missing:
        if code in played_missing:
            continue    # a game already played is recorded as a game, never planned
        row = rows_by_code[code]
        seats, shown = [], []
        plan = row.get("plan") or []
        for i, fac in enumerate(factions):
            text = (plan[i] if i < len(plan) else "") or ""
            found = users.get(_norm_name(text)) or [] if text else []
            u = found[0] if len(found) == 1 else None
            seats.append({"faction": fac, "user_id": u.id if u else None, "candidates": [],
                          "label": None if u else (text or None)})
            shown.append(u.display_name if u else (text or "?"))
        shown = " · ".join(shown)
        mu = users.get(_norm_name(row.get("moderator") or "")) or [] if row.get("moderator") else []
        mod_id = mu[0].id if len(mu) == 1 else None
        pt = have_plan.get(code)
        if not pt:
            change("planned table", code, "created", None, f"{row.get('stage') or '—'}: {shown}",
                   lambda code=code, row=row, seats=seats, mod_id=mod_id: db.add(models.TournamentPlannedTable(
                       tournament_id=t.id, code=code, stage=row.get("stage"), game_type=t.game_type,
                       moderator_id=mod_id, seats=seats)))
        elif (pt.seats or []) != seats or (pt.stage or None) != (row.get("stage") or None):
            change("planned table", code, "seats", "as on the site", f"{row.get('stage') or '—'}: {shown}",
                   lambda pt=pt, row=row, seats=seats: (setattr(pt, "seats", seats), setattr(pt, "stage", row.get("stage"))))
    in_sheet = {r["code"] for r in data.get("games", [])}
    extra = sorted(c for c in games if c and c not in in_sheet)
    if extra:
        warnings.append("On the site but not in the sheet: " + ", ".join(extra))

    # Players
    tps = {tp.user_id: tp for tp in t.players}
    played = {gp.user_id for g in t.games for gp in g.players} | \
             {sb.out_user_id for g in t.games for sb in g.substitutions}
    seated_open = {gp.user_id for g in t.games if g.status != models.GameStatus.completed for gp in g.players}
    for name, p in data.get("players", {}).items():
        u = user_of(name, "Player")
        if not u:
            continue
        tp = tps.get(u.id)
        status = p.get("status")
        if status == "waiting" and u.id in played:
            status = None                     # on the waiting list, but has played since
        if status == "withdrawn" and u.id in seated_open:
            status = None                     # listed as gone, but still has a table to play
        if not tp:
            if status == "waiting":
                change("player", u.display_name, "registered", None, "waiting list",
                       lambda u=u: db.add(models.TournamentPlayer(tournament_id=t.id, user_id=u.id, status="waiting",
                                                                  notes=p.get("notes"), license=p.get("license"))))
            elif any(p.get(k) for k in ("notes", "license", "disqualified", "status")):
                warnings.append(f"{u.display_name} is in the sheet but not registered in this tournament (skipped)")
            continue
        if status and (tp.status or "active") != status:
            change("player", u.display_name, "status", tp.status or "active", status,
                   lambda tp=tp, v=status: setattr(tp, "status", v))
        for field in ("notes", "license"):
            v = p.get(field)
            if v and (getattr(tp, field) or "") != v:
                change("player", u.display_name, field, getattr(tp, field), v,
                       lambda tp=tp, f=field, v=v: setattr(tp, f, v))
        if "replaces" in p:
            want = []
            for n in p["replaces"]:
                x = user_of(n, f"{u.display_name} replaces")
                if x and (x.id in tps or x.id in played):
                    want.append(x.id)
                elif x:
                    warnings.append(f"{u.display_name} replaces {x.display_name}, who is not in this tournament (skipped)")
            if set(want) != set(_replaces(tp)):
                names = lambda ids: ", ".join(next((x.display_name for x in sum(users.values(), []) if x.id == i), str(i))
                                               for i in ids) or None
                change("player", u.display_name, "replaces", names(_replaces(tp)), names(want),
                       lambda tp=tp, v=want: setattr(tp, "replaces", ",".join(map(str, v)) or None))
        if p.get("round") and (tp.round or 1) != p["round"]:
            change("player", u.display_name, "round", tp.round, p["round"],
                   lambda tp=tp, v=p["round"]: setattr(tp, "round", v))
        if p.get("disqualified") and not tp.disqualified:
            change("player", u.display_name, "disqualified", False, True,
                   lambda tp=tp: setattr(tp, "disqualified", True))
        elif p.get("disqualified") is False and tp.disqualified:
            warnings.append(f"{u.display_name} is DQ on the site but not in the sheet (left as it is)")

    # Substitutions the site never recorded: the sheet says who left which seat and when;
    # the player in that seat now is who came in (a chain in one seat goes in turn order)
    chains: dict = {}
    open_ends: dict = {}
    planned: set = set()
    next_seq = {g.id: max((sb.seq for sb in g.substitutions), default=0) + 1 for g in t.games}
    for f in data.get("forfeits", []):
        g = games.get(f["code"])
        u = user_of(f["player"], "Forfeit")
        if g and u:
            chains.setdefault((g.id, f["faction"]), []).append((f, u, g))
    for (_, fac), items in chains.items():
        # a leaver whose turn the sheet doesn't give went first (C011 Cup S1: Brent Celmins
        # quit early, Jeff Kane took the seat and left in turn 5)
        items.sort(key=lambda x: (x[0]["turn"] is not None, x[0]["turn"] or 0))
        g = items[0][2]
        seat = next((gp for gp in g.players if gp.faction == fac), None)
        if not seat:
            warnings.append(f"{g.external_id}: no {fac} seat on the site")
            continue
        for i, (f, u, _) in enumerate(items):
            if any(sb.out_user_id == u.id for sb in g.substitutions):
                continue                      # already recorded
            nxt = items[i + 1][1] if i + 1 < len(items) else (seat.user if seat.user_id != u.id else None)
            if nxt is None or nxt.id == u.id:
                open_ends.setdefault(g.id, []).append((g, fac, f, u, seat))
                continue
            seq = next_seq[g.id]
            next_seq[g.id] += 1
            planned.add((g.id, u.id))
            change("substitution", f"{g.external_id} {fac}", "created", None,
                   f"{u.display_name} → {nxt.display_name}" + (f" (turn {f['turn']})" if f["turn"] else ""),
                   lambda g=g, fac=fac, u=u, nxt=nxt, f=f, seq=seq: db.add(models.GameSubstitution(
                       game_id=g.id, faction=fac, out_user_id=u.id, in_user_id=nxt.id,
                       substituted_by_id=current_user.id, seq=seq, turn=f["turn"])))

    # Who took a seat its player left while the site still has them in it: the one
    # who "helped ending" that table, when the sheet names exactly one for exactly
    # one such seat (Cup S1: C016 Daniel Squindo, C004 Joan Robles; C011 had two)
    helpers: dict = {}
    for h in data.get("helped", []):
        g = games.get(h["code"])
        u = user_of(h["player"], "Helped")
        if g and u:
            helpers.setdefault(g.id, []).append((h, u))
    for gid, ends in open_ends.items():
        cand = [(h, u) for h, u in helpers.get(gid, [])
                if not any(gp.user_id == u.id for gp in ends[0][0].players)
                and not any(sb.in_user_id == u.id for sb in ends[0][0].substitutions)]
        if len(ends) == 1 and len(cand) == 1 and cand[0][0].get("faction") in (None, ends[0][1]):
            g, fac, f, u, seat = ends[0]
            hu = cand[0][1]
            seq = next_seq[g.id]
            next_seq[g.id] += 1
            planned.add((g.id, u.id))
            change("substitution", f"{g.external_id} {fac}", "created", None,
                   f"{u.display_name} → {hu.display_name}" + (f" (turn {f['turn']})" if f["turn"] else "")
                   + ", only helped to finish",
                   lambda g=g, fac=fac, u=u, hu=hu, f=f, seq=seq, seat=seat: (db.add(models.GameSubstitution(
                       game_id=g.id, faction=fac, out_user_id=u.id, in_user_id=hu.id, helped=True,
                       substituted_by_id=current_user.id, seq=seq, turn=f["turn"])), setattr(seat, "user_id", hu.id)))
            continue
        for g, fac, f, u, _ in ends:
            warnings.append(f"{g.external_id} {fac}: the sheet says {u.display_name} left, "
                            f"but the site still has them in that seat"
                            + (f" (helped to finish: {', '.join(x.display_name for _, x in cand)}; record it by hand)"
                               if cand else ""))

    # Substitutions already on the site that only helped to finish a table (the sheet's notes)
    for gid, hs in helpers.items():
        g = next(x for x in t.games if x.id == gid)
        for h, u in hs:
            for sb in g.substitutions:
                if sb.in_user_id == u.id and not sb.helped:
                    change("substitution", f"{g.external_id} {sb.faction}", "only helped to finish", "no",
                           f"yes ({u.display_name})", lambda sb=sb: setattr(sb, "helped", True))

    # Substitution turns, read from the sheet notes (the incoming player's note wins a conflict)
    # A player the sheet says left a table: their turn is that of their exit, not of
    # their coming in (C011 Cup S1: Jeff Kane came in for Brent Celmins, left in turn 5)
    left = {(f["code"], _norm_name(f["player"])) for f in data.get("forfeits", [])}
    wanted: dict = {}
    for sub in data.get("subs", []):
        u = user_of(sub["player"], "Substitution")
        if not u:
            continue
        for code in sub["codes"]:
            g = games.get(code)
            if not g:
                continue
            mine = [sb for sb in g.substitutions if sb.out_user_id == u.id
                    or (sb.in_user_id == u.id and (code, _norm_name(sub["player"])) not in left)]
            if not mine and (g.id, u.id) not in planned:
                warnings.append(f"{code}: no substitution of {u.display_name} recorded on the site (turn {sub['turn']})")
            for sb in mine:
                incoming = sb.in_user_id == u.id
                prev = wanted.get(sb.id)
                if prev and prev[1] != sub["turn"]:
                    warnings.append(f"{code} {sb.faction}: the sheet gives turn {prev[1]} and turn {sub['turn']}")
                    if prev[2] or not incoming:
                        continue
                wanted[sb.id] = (sb, sub["turn"], incoming, code)
    for sb, turn, _, code in wanted.values():
        if sb.turn != turn:
            change("substitution", f"{code} {sb.faction}", "turn", sb.turn, turn,
                   lambda sb=sb, v=turn: setattr(sb, "turn", v))

    if apply and changes:
        log_action(db, current_user, f"Imported {len(changes)} change(s) to tournament '{t.name}' from its Google Sheet",
                   "tournament", t.id)
        db.commit()
    return {"tournament": t.name, "sheet": key, "applied": bool(apply and changes),
            "changes": changes, "warnings": warnings, "checks": checks}


@router.delete("/{tournament_id}", status_code=204)
def delete_tournament(
    tournament_id: int,
    db: Session = Depends(get_db),
    actor: models.User = Depends(auth_utils.require_admin),
):
    t = db.query(models.Tournament).filter(models.Tournament.id == tournament_id).first()
    if not t:
        raise HTTPException(status_code=404, detail="Tournament not found")
    if t.games:
        raise HTTPException(status_code=400, detail="Cannot delete a tournament that has games")
    db.query(models.TournamentPlayer).filter(models.TournamentPlayer.tournament_id == tournament_id).delete()
    log_action(db, actor, f"Deleted tournament '{t.name}'", "tournament", t.id)
    db.delete(t)
    db.commit()


# ── Players ───────────────────────────────────────────────────────────────────

@router.post("/{tournament_id}/players", response_model=schemas.TournamentPlayerOut, status_code=201)
def add_player(
    tournament_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth_utils.get_current_user),
    user_id: Optional[int] = None,
):
    """Admin/mod can add any player. A regular player can self-register (user_id omitted)."""
    t = db.query(models.Tournament).filter(models.Tournament.id == tournament_id).first()
    if not t:
        raise HTTPException(status_code=404, detail="Tournament not found")

    is_staff = current_user.role in (models.UserRole.admin, models.UserRole.moderator)

    if user_id is None:
        # Self-registration
        if t.status != models.TournamentStatus.upcoming:
            raise HTTPException(status_code=400, detail="Self-registration only available for upcoming tournaments")
        target_id = current_user.id
    else:
        if not is_staff:
            raise HTTPException(status_code=403, detail="Only admin/moderator can add other players")
        if t.status == models.TournamentStatus.completed:
            raise HTTPException(status_code=400, detail="Tournament is already completed")
        target_id = user_id

    user = db.query(models.User).filter(models.User.id == target_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    existing = db.query(models.TournamentPlayer).filter(
        models.TournamentPlayer.tournament_id == tournament_id,
        models.TournamentPlayer.user_id == target_id,
    ).first()
    if existing:
        raise HTTPException(status_code=409, detail="Player already registered in this tournament")

    tp = models.TournamentPlayer(tournament_id=tournament_id, user_id=target_id)
    db.add(tp)
    log_action(db, current_user,
               f"Joined tournament '{t.name}'" if target_id == current_user.id
               else f"Added {user.display_name} to tournament '{t.name}'", "tournament", t.id)
    db.commit()
    db.refresh(tp)
    return _tp_out(tp)


@router.delete("/{tournament_id}/players/{user_id}", status_code=204)
def remove_or_disqualify_player(
    tournament_id: int,
    user_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth_utils.get_current_user),
):
    t = db.query(models.Tournament).filter(models.Tournament.id == tournament_id).first()
    if not t:
        raise HTTPException(status_code=404, detail="Tournament not found")

    tp = db.query(models.TournamentPlayer).filter(
        models.TournamentPlayer.tournament_id == tournament_id,
        models.TournamentPlayer.user_id == user_id,
    ).first()
    if not tp:
        raise HTTPException(status_code=404, detail="Player not registered in this tournament")

    is_staff = current_user.role in (models.UserRole.admin, models.UserRole.moderator)
    is_self = current_user.id == user_id

    played = any(gp.user_id == user_id for g in t.games for gp in g.players) or any(
        user_id in (sb.out_user_id, sb.in_user_id) for g in t.games for sb in g.substitutions)
    if t.status == models.TournamentStatus.upcoming or (
            (tp.status or "active") == "waiting" and not played and t.status != models.TournamentStatus.completed):
        # Before the start, or someone on the waiting list who never played:
        # the registration goes (a disqualification would be wrong for them)
        if not is_staff and not is_self:
            raise HTTPException(status_code=403, detail="Not authorized")
        db.delete(tp)
        verb = "Left" if is_self else "Removed {name} from"
    elif t.status == models.TournamentStatus.in_progress:
        if not is_staff:
            raise HTTPException(status_code=403, detail="Only admin/moderator can disqualify players")
        tp.disqualified = True
        verb = "Disqualified {name} in"
    else:
        raise HTTPException(status_code=400, detail="Cannot modify players of a completed tournament")
    who = db.query(models.User).filter(models.User.id == user_id).first()
    log_action(db, current_user, verb.format(name=who.display_name if who else f"player #{user_id}")
               + f" tournament '{t.name}'", "tournament", t.id)
    db.commit()


# ── Lifecycle ─────────────────────────────────────────────────────────────────

@router.patch("/{tournament_id}/start", response_model=schemas.TournamentOut)
def start_tournament(
    tournament_id: int,
    db: Session = Depends(get_db),
    actor: models.User = Depends(auth_utils.require_moderator_or_admin),
):
    t = db.query(models.Tournament).filter(models.Tournament.id == tournament_id).first()
    if not t:
        raise HTTPException(status_code=404, detail="Tournament not found")
    if t.status != models.TournamentStatus.upcoming:
        raise HTTPException(status_code=400, detail="Tournament has already started or finished")
    t.status = models.TournamentStatus.in_progress
    t.started_at = datetime.now(timezone.utc)
    log_action(db, actor, f"Started tournament '{t.name}'", "tournament", t.id)
    db.commit()
    db.refresh(t)
    return _t_out(t)


@router.post("/{tournament_id}/close", response_model=schemas.TournamentDetailOut)
def close_tournament(
    tournament_id: int,
    data: schemas.TournamentClose,
    db: Session = Depends(get_db),
    actor: models.User = Depends(auth_utils.require_moderator_or_admin),
):
    t = db.query(models.Tournament).filter(models.Tournament.id == tournament_id).first()
    if not t:
        raise HTTPException(status_code=404, detail="Tournament not found")
    if t.status != models.TournamentStatus.in_progress:
        raise HTTPException(status_code=400, detail="Tournament is not in progress")

    # All tournament games must be completed
    incomplete = [g for g in t.games if g.status != models.GameStatus.completed]
    if incomplete:
        raise HTTPException(
            status_code=400,
            detail=f"{len(incomplete)} game(s) are not yet completed",
        )

    # Apply rankings
    player_map = {tp.user_id: tp for tp in t.players if not tp.disqualified}
    for r in data.rankings:
        tp = player_map.get(r.user_id)
        if tp:
            tp.final_position = r.final_position

    t.status = models.TournamentStatus.completed
    t.ended_at = datetime.now(timezone.utc)
    log_action(db, actor, f"Closed tournament '{t.name}' with its final standings", "tournament", t.id)
    db.commit()
    db.refresh(t)
    return _t_detail(t)


@router.patch("/{tournament_id}", response_model=schemas.TournamentOut)
def patch_tournament(
    tournament_id: int,
    data: schemas.TournamentPatch,
    db: Session = Depends(get_db),
    actor: models.User = Depends(auth_utils.require_moderator_or_admin),
):
    """Admin or moderator can update tournament description (any status)."""
    t = db.query(models.Tournament).filter(models.Tournament.id == tournament_id).first()
    if not t:
        raise HTTPException(status_code=404, detail="Tournament not found")
    if "description" in data.model_fields_set:
        t.description = data.description or None
    if "rules" in data.model_fields_set:
        t.rules = data.rules or None
    if "format" in data.model_fields_set:
        t.format = data.format or None
    if "points" in data.model_fields_set:
        t.points = data.points or None
    changed = [f for f in ("description", "rules", "format", "points") if f in data.model_fields_set]
    if changed:
        log_action(db, actor, f"Edited the {', '.join(changed)} of tournament '{t.name}'", "tournament", t.id)
    db.commit()
    db.refresh(t)
    return _t_out(t)


@router.patch("/{tournament_id}/players/{user_id}", response_model=schemas.TournamentPlayerOut)
def patch_tournament_player(
    tournament_id: int,
    user_id: int,
    data: schemas.TournamentPlayerPatch,
    db: Session = Depends(get_db),
    actor: models.User = Depends(auth_utils.require_moderator_or_admin),
):
    """Staff update per-player tournament attributes: round, status (active /
    waiting list / withdrawn), notes, license and yellow cards."""
    tp = db.query(models.TournamentPlayer).filter(
        models.TournamentPlayer.tournament_id == tournament_id,
        models.TournamentPlayer.user_id == user_id,
    ).first()
    if not tp:
        raise HTTPException(status_code=404, detail="Player not in tournament")
    if data.round is not None:
        if data.round < 1:
            raise HTTPException(status_code=400, detail="Round must be ≥ 1")
        tp.round = data.round
    if data.status is not None:
        tp.status = data.status
    if "notes" in data.model_fields_set:
        tp.notes = (data.notes or "").strip() or None
    if "license" in data.model_fields_set:
        tp.license = (data.license or "").strip() or None
    if data.yellow_cards is not None:
        tp.yellow_cards = data.yellow_cards
    if data.replaces is not None:
        ids = [i for i in dict.fromkeys(data.replaces) if i != user_id]
        tp.replaces = ",".join(map(str, ids)) or None
    t = db.query(models.Tournament).filter(models.Tournament.id == tournament_id).first()
    fields = [f for f in ("round", "status", "notes", "license", "yellow_cards", "replaces") if f in data.model_fields_set]
    who = tp.user.display_name if getattr(tp, "user", None) else f"player #{user_id}"
    log_action(db, actor, f"Edited {who} in tournament '{t.name if t else tournament_id}' ({', '.join(fields) or 'no change'})",
               "tournament", tournament_id)
    db.commit()
    db.refresh(tp)
    return _tp_out(tp)


@router.post("/{tournament_id}/players/{user_id}/undisqualify", status_code=204)
def undisqualify_player(
    tournament_id: int,
    user_id: int,
    db: Session = Depends(get_db),
    actor: models.User = Depends(auth_utils.require_moderator_or_admin),
):
    """Admin or moderator can reverse a disqualification."""
    t = db.query(models.Tournament).filter(models.Tournament.id == tournament_id).first()
    if not t:
        raise HTTPException(status_code=404, detail="Tournament not found")
    tp = db.query(models.TournamentPlayer).filter(
        models.TournamentPlayer.tournament_id == tournament_id,
        models.TournamentPlayer.user_id == user_id,
    ).first()
    if not tp:
        raise HTTPException(status_code=404, detail="Player not found in tournament")
    if not tp.disqualified:
        raise HTTPException(status_code=400, detail="Player is not disqualified")
    tp.disqualified = False
    who = db.query(models.User).filter(models.User.id == user_id).first()
    log_action(db, actor, f"Lifted the disqualification of {who.display_name if who else f'player #{user_id}'} "
               f"in tournament '{t.name}'", "tournament", t.id)
    db.commit()


@router.post("/{tournament_id}/reopen", response_model=schemas.TournamentDetailOut)
def reopen_tournament(
    tournament_id: int,
    db: Session = Depends(get_db),
    actor: models.User = Depends(auth_utils.require_admin),
):
    t = db.query(models.Tournament).filter(models.Tournament.id == tournament_id).first()
    if not t:
        raise HTTPException(status_code=404, detail="Tournament not found")
    if t.status != models.TournamentStatus.completed:
        raise HTTPException(status_code=400, detail="Tournament is not completed")

    # Clear rankings
    for tp in t.players:
        tp.final_position = None
    t.status = models.TournamentStatus.in_progress
    t.ended_at = None
    log_action(db, actor, f"Reopened tournament '{t.name}'", "tournament", t.id)
    db.commit()
    db.refresh(t)
    return _t_detail(t)
