"""OpenSkill: the federation's rating, the only one the site shows.

(The Elo is still computed beside it, out of sight, so it could come back.)

The Bayesian method of Weng and Lin (2011) with the Plackett-Luce model of the
openskill libraries, adapted to multiplayer games where the federation's place
table is the result that counts:

* Each player has mu (estimated skill) and sigma (how uncertain it is). A new
  player starts at mu 25, sigma 25/3. What is shown is mu - 3 sigma: 0 for a
  new player, and it can be negative.
* Each seat is a team of two: the player and the power they play. The powers are
  rated too (mu 0, sigma 4 at first), so how hard each one is is learnt from the
  results. A power's difficulty does not change over time, so it is estimated
  from the whole history every time the ratings are recalculated, and the
  players are then rated game by game with those difficulties fixed.
* The result is the place table (6 players: 400, 0, -65, -100, -115, -120). The
  model gives what a seat should score before the game, from the strengths of
  everyone at the table; a seat moves by what it scored minus that. Among equal
  players with average powers, the changes keep exactly the table's proportions.
* Each game counts as WEIGHT observations (HIS games are long and few), and
  before each game sigma grows by TAU, so ratings never freeze.

Pure Python on purpose: a game of 6 has 720 finishing orders, and the
probability of each seat's place comes from a walk over the 64 subsets.
"""
from __future__ import annotations

import math
from typing import Iterable, Optional

from sqlalchemy.orm import Session

from . import models

MU0 = 25.0
SIGMA0 = 25.0 / 3.0
BETA = 25.0 / 6.0
TAU = 0.3
WEIGHT = 3.0
POWER_SIGMA0 = 4.0
SIGMA_FLOOR_SQ = 1e-3

# Points per place, by number of players. Only the proportions matter here.
PLACE_POINTS: dict[int, tuple[int, ...]] = {
    4: (250, 0, -100, -150),
    5: (325, 0, -80, -110, -135),   # for 5-player games, when there are any
    6: (400, 0, -65, -100, -115, -120),
}


def shown(mu: float, sigma: float) -> float:
    return mu - 3.0 * sigma


def place_distribution(strengths: list[float]) -> list[list[float]]:
    """P[seat][place] under Plackett-Luce with weights exp(strength)."""
    n = len(strengths)
    top = max(strengths)
    w = [math.exp(s - top) for s in strengths]
    full = (1 << n) - 1
    prob = [0.0] * (1 << n)
    prob[0] = 1.0
    dist = [[0.0] * n for _ in range(n)]
    for mask in range(full):
        p = prob[mask]
        if p == 0.0:
            continue
        place = bin(mask).count("1")
        rest = [i for i in range(n) if not mask >> i & 1]
        total = sum(w[i] for i in rest)
        for i in rest:
            q = p * w[i] / total
            dist[i][place] += q
            prob[mask | 1 << i] += q
    return dist


def _expected(strengths: list[float], points: tuple[int, ...]) -> tuple[list[float], list[float]]:
    dist = place_distribution(strengths)
    e = [sum(d * k for d, k in zip(row, points)) for row in dist]
    v = [sum(d * k * k for d, k in zip(row, points)) - e[i] ** 2 for i, row in enumerate(dist)]
    return e, v


class Engine:
    """Rates games in order. With `powers` given, the powers are fixed."""

    def __init__(self, powers: Optional[dict[str, tuple[float, float]]] = None):
        self.players: dict[int, list[float]] = {}      # uid -> [mu, sigma^2]
        self.powers: dict[str, list[float]] = {}       # power -> [mu, sigma^2]
        self.fixed = powers is not None
        for f, (mu, sigma) in (powers or {}).items():
            self.powers[f] = [mu, sigma * sigma]

    def player(self, uid: int) -> list[float]:
        return self.players.setdefault(uid, [MU0, SIGMA0 * SIGMA0])

    def power(self, faction: str) -> list[float]:
        return self.powers.setdefault(faction, [0.0, POWER_SIGMA0 * POWER_SIGMA0])

    def rate(self, seats: list[tuple[int, str, int]]) -> list[tuple[float, float]]:
        """seats: (player id, power, place). Returns each seat's shown rating
        (before, after)."""
        n = len(seats)
        points = PLACE_POINTS[n]
        before = []
        for uid, _, _ in seats:                       # sigma grows before each game
            p = self.player(uid)
            before.append(shown(p[0], math.sqrt(p[1])))
            p[1] += TAU * TAU
        ps = [self.player(uid) for uid, _, _ in seats]
        fs = [self.power(f) for _, f, _ in seats]
        c = math.sqrt(sum(p[1] + f[1] + BETA * BETA for p, f in zip(ps, fs)))
        x = [(p[0] + f[0]) / c for p, f in zip(ps, fs)]
        e, v = _expected(x, points)
        h = 1e-4
        updates = []
        for i, (_, _, place) in enumerate(seats):
            up = x[:]; up[i] += h
            dn = x[:]; dn[i] -= h
            g = (_expected(up, points)[0][i] - _expected(dn, points)[0][i]) / (2 * h) / c
            vp, vf = ps[i][1], fs[i][1]
            s = g * g * (vp + vf) + v[i] / WEIGHT
            r = points[place - 1] - e[i]
            updates.append((vp * g * r / s, -(vp * g) ** 2 / s, vf * g * r / s, -(vf * g) ** 2 / s))
        after = []
        for i, (dmu, dvar, fdmu, fdvar) in enumerate(updates):
            ps[i][0] += dmu
            ps[i][1] = max(ps[i][1] + dvar, SIGMA_FLOOR_SQ)
            if not self.fixed:
                fs[i][0] += fdmu
                fs[i][1] = max(fs[i][1] + fdvar, SIGMA_FLOOR_SQ)
            after.append(shown(ps[i][0], math.sqrt(ps[i][1])))
        return list(zip(before, after))


def valid_seats(seats: list[tuple[int, str, Optional[int]]]) -> bool:
    places = sorted(p for _, _, p in seats if p is not None)
    return len(seats) in PLACE_POINTS and places == list(range(1, len(seats) + 1))


def compute(games: Iterable[list[tuple[int, str, int]]]):
    """Both passes over games in order: the powers from the whole history, then
    the players with those powers fixed. Returns (engine, per-game changes)."""
    games = [g for g in games if valid_seats(g)]
    learn = Engine()
    for g in games:
        learn.rate(g)
    powers = {f: (v[0], math.sqrt(v[1])) for f, v in learn.powers.items()}
    final = Engine(powers)
    changes = [final.rate(g) for g in games]
    return final, games, changes


def recompute(db: Session, game_type: str, entries: list[list[tuple]]) -> None:
    """entries: one list per game in order, of (game_player, recipient id, power,
    place). Rewrites skill_ratings and skill_game_changes for this game type."""
    usable = [e for e in entries
              if valid_seats([(rid, f, pos) for _, rid, f, pos in e])]
    final, _, changes = compute([[(rid, f, pos) for _, rid, f, pos in e] for e in usable])

    gp_ids = (db.query(models.GamePlayer.id)
              .join(models.Game, models.Game.id == models.GamePlayer.game_id)
              .filter(models.Game.game_type == game_type))
    db.query(models.SkillGameChange).filter(
        models.SkillGameChange.game_player_id.in_(gp_ids.scalar_subquery())
    ).delete(synchronize_session=False)
    db.query(models.SkillRating).filter(
        models.SkillRating.game_type == game_type
    ).delete(synchronize_session=False)

    games_count: dict[int, int] = {}
    for e, ch in zip(usable, changes):
        for (gp, rid, _, _), (b, a) in zip(e, ch):
            games_count[rid] = games_count.get(rid, 0) + 1
            db.add(models.SkillGameChange(game_player_id=gp.id, user_id=rid, before=b, after=a))
    for uid, (mu, var) in final.players.items():
        db.add(models.SkillRating(user_id=uid, game_type=game_type, mu=mu,
                                  sigma=math.sqrt(var), games=games_count.get(uid, 0)))


# ---- Reading the ratings (the site shows only the OpenSkill) ----

def shown_by_user(db: Session, game_type: str) -> dict[int, float]:
    """Every rated player's OpenSkill (mu - 3 sigma) in one game type."""
    return {uid: shown(mu, sigma) for uid, mu, sigma in db.query(
        models.SkillRating.user_id, models.SkillRating.mu, models.SkillRating.sigma
    ).filter(models.SkillRating.game_type == game_type)}


def by_user_all(db: Session, user_ids: Optional[list[int]] = None) -> dict[int, dict[str, float]]:
    """{user id: {game type: OpenSkill}} for every game type a player is rated in."""
    q = db.query(models.SkillRating.user_id, models.SkillRating.game_type,
                 models.SkillRating.mu, models.SkillRating.sigma)
    if user_ids is not None:
        q = q.filter(models.SkillRating.user_id.in_(user_ids))
    out: dict[int, dict[str, float]] = {}
    for uid, gt, mu, sigma in q:
        out.setdefault(uid, {})[gt] = shown(mu, sigma)
    return out


def shown_for(db: Session, user_id: int, game_type: str) -> Optional[float]:
    """One player's OpenSkill in one game type, None while unrated."""
    sr = (db.query(models.SkillRating)
          .filter(models.SkillRating.user_id == user_id, models.SkillRating.game_type == game_type)
          .first())
    return shown(sr.mu, sr.sigma) if sr else None


def ranks_for(db: Session, user_id: int) -> dict[str, dict]:
    """{game type: {"rank", "of"}}: a player's place among the active players
    rated in each game type they are rated in (as on the profile)."""
    rows = (db.query(models.SkillRating.user_id, models.SkillRating.game_type,
                     models.SkillRating.mu, models.SkillRating.sigma)
            .join(models.User, models.User.id == models.SkillRating.user_id)
            .filter(models.User.is_active == True)  # noqa: E712
            .all())
    by_type: dict[str, dict[int, float]] = {}
    for uid, gt, mu, sigma in rows:
        by_type.setdefault(gt, {})[uid] = shown(mu, sigma)
    out = {}
    for gt, values in by_type.items():
        if user_id in values:
            mine = values[user_id]
            out[gt] = {"rank": 1 + sum(1 for v in values.values() if v > mine), "of": len(values)}
    return out
