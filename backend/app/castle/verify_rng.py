"""Check every random value of a game against its seed.

    cd backend && python -m app.castle.verify_rng GAME_ID [GAME_ID ...]
    cd backend && python -m app.castle.verify_rng --audit AUDIT.json

The second form needs no database: it checks the public audit of a finished
game (GET /api/castle/games/{id}/dice-audit), as a player can.

Reads DATABASE_URL. For every recorded command that drew random values, the
draws are made again from (seed, epoch, rng_from) and compared with what the
command recorded; the counter must end at the command's rng_to, and each
command must start where the previous one of its epoch ended (no value drawn
outside a command). The seed's commitment is checked too.

This reads the seed straight from the database, so it can be run while a game
is still in play (by whoever runs the server); once the game has ended, the
seed is public in the journal (rng_revealed).
"""
import re
import sys
from typing import List

from sqlalchemy.orm import Session

from . import models as m
from .rng import GameRng, commitment

_INT = re.compile(r"int\[(-?\d+),(-?\d+)\]")


def replay_draws(rng: GameRng, draws: list) -> List[str]:
    """Draw again, as recorded; returns the differences found."""
    problems = []
    for why, kind, value in draws or []:
        if kind.startswith("d") and kind[1:].isdigit():
            got = 1 + rng.below(int(kind[1:]))
        elif kind.startswith("int["):
            a, b = map(int, _INT.match(kind).groups())
            got = a + rng.below(b - a + 1)
        elif kind.startswith("choice/"):
            got = rng.below(int(kind.split("/")[1]))
        elif kind.startswith("shuffle/"):
            n = int(kind.split("/")[1])
            for i in range(n - 1, 0, -1):
                rng.below(i + 1)
            got = None
        elif kind.startswith("sample/"):
            parts = kind.split("/")
            k = int(parts[1])
            n = int(parts[2]) if len(parts) > 2 else None
            if n is None:
                problems.append(f"{why!r}: sample without its population size, cannot replay")
                return problems
            for j in range(k):
                rng.below(n - j)
            got = None
        else:
            problems.append(f"{why!r}: unknown draw kind {kind!r}")
            return problems
        if value is not None and got != value:
            problems.append(f"{why!r}: recorded {value}, the seed gives {got}")
    return problems


def verify_game(db: Session, game_id: int) -> dict:
    rows = {r.epoch: r for r in db.query(m.CastleGameRng).filter(m.CastleGameRng.game_id == game_id)}
    problems: List[str] = []
    for r in rows.values():
        if commitment(bytes(r.seed)) != r.commitment:
            problems.append(f"epoch {r.epoch}: the seed does not match its commitment")
    commands = (
        db.query(m.CastleCommand)
        .filter(m.CastleCommand.game_id == game_id, m.CastleCommand.rng_epoch.isnot(None))
        .order_by(m.CastleCommand.seq)
        .all()
    )
    last_to = {}
    n_draws = 0
    for c in commands:
        row = rows.get(c.rng_epoch)
        if row is None:
            problems.append(f"command {c.seq}: epoch {c.rng_epoch} has no seed")
            continue
        prev = last_to.get(c.rng_epoch)
        if prev is not None and c.rng_from != prev:
            problems.append(f"command {c.seq}: starts at {c.rng_from}, the previous one ended at {prev}")
        last_to[c.rng_epoch] = c.rng_to
        if c.rng_from == c.rng_to:
            continue
        rng = GameRng(bytes(row.seed), c.rng_epoch, c.rng_from)
        draws = c.rng_draws or []
        n_draws += len(draws)
        for p in replay_draws(rng, draws):
            problems.append(f"command {c.seq} ({c.verb}): {p}")
        if rng.counter != c.rng_to:
            problems.append(f"command {c.seq} ({c.verb}): the draws end at {rng.counter}, "
                            f"the command recorded {c.rng_to}")
    for epoch, r in rows.items():
        if epoch in last_to and last_to[epoch] != r.counter:
            problems.append(f"epoch {epoch}: the last command ends at {last_to[epoch]}, "
                            f"the generator is at {r.counter} (values drawn outside a command)")
    return {"game_id": game_id, "commands": len(commands), "draws": n_draws, "problems": problems}


def verify_audit(audit: dict) -> dict:
    """Check a game's dice from its public audit (GET /games/{id}/dice-audit),
    with no access to the database: what a player can do on their own."""
    problems: List[str] = []
    epochs = {e["epoch"]: e for e in audit.get("epochs", [])}
    for e in epochs.values():
        if e.get("revealed") and commitment(bytes.fromhex(e["seed"])) != e["commitment"]:
            problems.append(f"epoch {e['epoch']}: the seed does not match the seal published at the start")
    last_to: dict = {}
    n = 0
    for c in audit.get("commands", []):
        e = epochs.get(c["epoch"])
        if not e or not e.get("revealed"):
            problems.append(f"command {c['seq']}: its seed has not been revealed")
            continue
        if c["epoch"] in last_to and c["from"] != last_to[c["epoch"]]:
            problems.append(f"command {c['seq']}: starts at {c['from']}, the previous one ended at {last_to[c['epoch']]}")
        last_to[c["epoch"]] = c["to"]
        rng = GameRng(bytes.fromhex(e["seed"]), c["epoch"], c["from"])
        n += len(c["draws"])
        problems += [f"command {c['seq']} ({c['verb']}): {p}" for p in replay_draws(rng, c["draws"])]
        if rng.counter != c["to"]:
            problems.append(f"command {c['seq']} ({c['verb']}): the draws end at {rng.counter}, recorded {c['to']}")
    for ep, to in last_to.items():
        if epochs[ep].get("counter") is not None and epochs[ep]["counter"] != to:
            problems.append(f"epoch {ep}: the last roll ends at {to}, the seed was used up to {epochs[ep]['counter']}")
    return {"commands": len(audit.get("commands", [])), "draws": n, "problems": problems}


def main(argv: List[str]) -> int:
    if argv[:1] == ["--audit"] and len(argv) == 2:
        import json
        with open(argv[1], encoding="utf-8") as f:
            r = verify_audit(json.load(f))
        print(f"{r['commands']} commands with random values, {r['draws']} draws: "
              + ("OK" if not r["problems"] else f"{len(r['problems'])} PROBLEM(S)"))
        for p in r["problems"]:
            print("   -", p)
        return 1 if r["problems"] else 0
    from ..database import SessionLocal
    from .. import models as _his_models  # noqa: F401 - registers User for the CASTLE mappers
    if not argv:
        print(__doc__)
        return 2
    db = SessionLocal()
    bad = 0
    try:
        for gid in argv:
            r = verify_game(db, int(gid))
            status = "OK" if not r["problems"] else f"{len(r['problems'])} PROBLEM(S)"
            print(f"game {gid}: {r['commands']} commands with random values, {r['draws']} draws: {status}")
            for p in r["problems"]:
                print("   -", p)
            bad += bool(r["problems"])
    finally:
        db.close()
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
