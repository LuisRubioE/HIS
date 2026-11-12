"""Deterministic randomness for CASTLE (Phase 0, docs/CASTLE_FASE0_DISENO.md).

Every die, random card and shuffle in CASTLE comes from the game's own
generator: ``rng_for(db, game)``. Never use the stdlib ``random`` module in
game code (tests/test_no_stdlib_random.py fails the build if you do).

The generator is counter based: value n is HMAC-SHA256(seed, domain | epoch |
n). The whole stream is fixed by (seed, epoch, counter), so a game can be
replayed and every roll checked. The seed is secret while the game is played
(castle_game_rng, never in game_variables nor in any API response); its
commitment is published in the journal when an epoch opens and the seed when
the game ends (castle/commands.py), so players can check the dice afterwards.

Order matters: picking "a random card" from a query result depends on the
order of the rows, and SQL gives no order without ORDER BY. ``choice``,
``shuffled`` and ``sample`` therefore sort their input by ``key`` first, and
refuse objects without a key.
"""
import hashlib
import hmac
import secrets
from datetime import datetime, timezone
from typing import Callable, Iterable, List, Optional, TypeVar

from sqlalchemy.orm import Session

T = TypeVar("T")

_DOMAIN = b"castle-rng/v1"
_PRIMITIVE = (int, str, tuple)
SEED_BYTES = 32


def new_seed() -> bytes:
    return secrets.token_bytes(SEED_BYTES)


def commitment(seed: bytes) -> str:
    return hashlib.sha256(bytes(seed)).hexdigest()


class GameRng:
    """Deterministic, counter-based random source for one game and epoch."""

    def __init__(self, seed: bytes, epoch: int = 0, counter: int = 0, row=None):
        seed = bytes(seed)
        if len(seed) != SEED_BYTES:
            raise ValueError("seed must be 32 bytes")
        self._seed = seed
        self.epoch = int(epoch)
        self.counter = int(counter)
        self._row = row              # castle_game_rng row kept in step, if any
        self.draws: list = []        # [why, kind, value] since the last take_draws()

    def __repr__(self) -> str:       # never show the seed
        return f"GameRng(epoch={self.epoch}, counter={self.counter})"

    # ── core ────────────────────────────────────────────────────────────────
    def _next_u64(self) -> int:
        msg = _DOMAIN + self.epoch.to_bytes(4, "big") + self.counter.to_bytes(8, "big")
        self.counter += 1
        if self._row is not None:
            self._row.counter = self.counter
        return int.from_bytes(hmac.new(self._seed, msg, hashlib.sha256).digest()[:8], "big")

    def below(self, n: int) -> int:
        """Uniform integer in [0, n), without modulo bias (rejection sampling)."""
        n = int(n)
        if n <= 0:
            raise ValueError("n must be positive")
        limit = (1 << 64) - ((1 << 64) % n)
        while True:
            x = self._next_u64()
            if x < limit:
                return x % n

    def _note(self, why: str, kind: str, value) -> None:
        self.draws.append([why or "", kind, value])

    def take_draws(self) -> list:
        out, self.draws = self.draws, []
        return out

    # ── dice ────────────────────────────────────────────────────────────────
    def die(self, sides: int = 6, *, why: str = "") -> int:
        v = 1 + self.below(sides)
        self._note(why, f"d{sides}", v)
        return v

    def dice(self, count: int, sides: int = 6, *, why: str = "") -> List[int]:
        return [self.die(sides, why=why) for _ in range(max(0, int(count)))]

    def randint(self, a: int, b: int, *, why: str = "") -> int:
        """Like random.randint: an integer in [a, b], both ends included."""
        if b < a:
            raise ValueError("empty range")
        v = a + self.below(b - a + 1)
        self._note(why, f"int[{a},{b}]", v)
        return v

    # ── picking from collections ────────────────────────────────────────────
    @staticmethod
    def _canonical(items: Iterable[T], key: Optional[Callable]) -> List[T]:
        items = list(items)
        if key is not None:
            return sorted(items, key=key)
        if not all(isinstance(x, _PRIMITIVE) for x in items):
            raise TypeError("pass key= for non-primitive items (e.g. key=lambda i: i.id)")
        return items

    def choice(self, items: Iterable[T], *, key: Optional[Callable] = None, why: str = "") -> T:
        seq = self._canonical(items, key)
        if not seq:
            raise IndexError("choice from an empty sequence")
        i = self.below(len(seq))
        self._note(why, f"choice/{len(seq)}", i)
        return seq[i]

    def shuffled(self, items: Iterable[T], *, key: Optional[Callable] = None, why: str = "") -> List[T]:
        """A new list with the items in random order (Fisher-Yates)."""
        seq = self._canonical(items, key)
        for i in range(len(seq) - 1, 0, -1):
            j = self.below(i + 1)
            seq[i], seq[j] = seq[j], seq[i]
        self._note(why, f"shuffle/{len(seq)}", None)
        return seq

    def sample(self, items: Iterable[T], k: int, *, key: Optional[Callable] = None, why: str = "") -> List[T]:
        """k distinct items, in the order drawn."""
        seq = self._canonical(items, key)
        if not 0 <= k <= len(seq):
            raise ValueError("sample larger than population")
        out = []
        for _ in range(k):
            out.append(seq.pop(self.below(len(seq))))
        self._note(why, f"sample/{k}/{len(seq) + k}", None)
        return out


# ── per-game access ──────────────────────────────────────────────────────────
_CACHE_KEY = "castle_rng"


def rng_for(db: Session, game) -> GameRng:
    """The generator of ``game`` for this request (one per session and game).

    Opens epoch 0 on first use, and a new epoch when the last one has already
    been revealed (the game ended and was reopened). Opening an epoch publishes
    its commitment in the journal. The counter is written to castle_game_rng
    as values are drawn, in the request's own transaction."""
    from . import models

    cache = db.info.setdefault(_CACHE_KEY, {})
    rng = cache.get(game.id)
    if rng is not None:
        return rng

    row = (
        db.query(models.CastleGameRng)
        .filter(models.CastleGameRng.game_id == game.id)
        .order_by(models.CastleGameRng.epoch.desc())
        .first()
    )
    if row is None or row.revealed_at is not None:
        row = open_epoch(db, game, 0 if row is None else row.epoch + 1)
    rng = GameRng(row.seed, row.epoch, row.counter, row=row)
    from .commands import attach_draw_sink
    attach_draw_sink(db, game.id, rng)     # the draws are listed in the open command
    cache[game.id] = rng
    return rng


# Only the replay tool (castle/replay.py) fills this: a game being replayed
# must open its later epochs with the seeds it really had. Always empty in the
# running app.
REPLAY_SEEDS: dict = {}     # (game_id, epoch) -> seed


def open_epoch(db: Session, game, epoch: int):
    from . import models
    from . import deck_engine

    seed = REPLAY_SEEDS.get((game.id, epoch)) or new_seed()
    row = models.CastleGameRng(game_id=game.id, epoch=epoch, seed=seed,
                               commitment=commitment(seed), counter=0)
    db.add(row)
    db.flush()
    with deck_engine._suppress_push():      # bookkeeping: shown in the journal, never pushed
        deck_engine._log(db, game.id, game.current_turn or 1, None, "system", "rng_committed",
                         {"epoch": epoch, "commitment": row.commitment})
    return row


def reveal_current_epoch(db: Session, game) -> Optional[dict]:
    """Publish the seed of the game's open epoch (the game has ended). Further
    draws, if the game is ever reopened, use a new epoch."""
    from . import models
    from . import deck_engine

    row = (
        db.query(models.CastleGameRng)
        .filter(models.CastleGameRng.game_id == game.id,
                models.CastleGameRng.revealed_at.is_(None))
        .order_by(models.CastleGameRng.epoch.desc())
        .first()
    )
    if row is None:
        return None
    row.revealed_at = datetime.now(timezone.utc)
    data = {"epoch": row.epoch, "seed": bytes(row.seed).hex(),
            "commitment": row.commitment, "draws": int(row.counter)}
    db.info.get(_CACHE_KEY, {}).pop(game.id, None)
    with deck_engine._suppress_push():
        deck_engine._log(db, game.id, game.current_turn or 1, None, "system", "rng_revealed", data)
    return data


# Whether players see the dice seal: the journal lines that seal and reveal a
# game's seed, and the dice audit. Off until the owner decides to show it
# (CASTLE_DICE_SEAL_PUBLIC=1 in the environment); admins always see it. The
# seal is made and kept either way, so switching it on later loses nothing.
SEAL_LOG_TYPES = frozenset({"rng_committed", "rng_revealed"})


def seal_public() -> bool:
    import os
    return os.getenv("CASTLE_DICE_SEAL_PUBLIC", "0").strip().lower() in ("1", "true", "on", "yes")


def verify_seed(seed_hex: str, commitment_hex: str) -> bool:
    return commitment(bytes.fromhex(seed_hex)) == commitment_hex
