"""castle/rng.py: the deterministic generator (docs/CASTLE_FASE0_DISENO.md, 4)."""
from collections import Counter

import pytest

from app.castle.rng import GameRng, commitment, verify_seed

SEED = bytes(range(32))


def test_known_vectors():
    # Fixed forever: changing these means old games can no longer be replayed.
    assert GameRng(SEED).dice(10) == [3, 1, 4, 2, 6, 3, 1, 5, 2, 1]
    assert GameRng(SEED, epoch=1).dice(10) == [3, 5, 2, 2, 3, 6, 2, 5, 3, 2]
    assert GameRng(SEED, counter=1000).dice(5) == [5, 2, 2, 5, 1]
    assert GameRng(SEED).shuffled(list(range(10))) == [0, 3, 1, 9, 4, 7, 8, 5, 6, 2]
    assert GameRng(SEED).sample(["a", "b", "c", "d", "e"], 3) == ["c", "a", "b"]
    assert GameRng(SEED).randint(1, 20) == 13


def test_same_seed_same_stream_and_resume():
    a, b = GameRng(SEED), GameRng(SEED)
    assert a.dice(50) == b.dice(50)
    first = GameRng(SEED)
    first.dice(7)
    resumed = GameRng(SEED, counter=first.counter)
    assert resumed.dice(5) == first.dice(5)


def test_epochs_differ():
    assert GameRng(SEED, epoch=0).dice(20) != GameRng(SEED, epoch=1).dice(20)


def test_die_is_uniform():
    r = GameRng(SEED)
    n = 60000
    counts = Counter(r.die() for _ in range(n))
    assert set(counts) == {1, 2, 3, 4, 5, 6}
    for v in counts.values():
        assert abs(v / n - 1 / 6) < 0.01


def test_shuffle_permutations_are_uniform():
    r = GameRng(SEED)
    n = 24000
    perms = Counter(tuple(r.shuffled([1, 2, 3])) for _ in range(n))
    assert len(perms) == 6
    for v in perms.values():
        assert abs(v / n - 1 / 6) < 0.015


def test_objects_need_a_key():
    class Card:
        def __init__(self, i):
            self.id = i
    with pytest.raises(TypeError):
        GameRng(SEED).choice([Card(1), Card(2)])
    # With a key the input order does not matter.
    a = GameRng(SEED).choice([Card(1), Card(2), Card(3)], key=lambda c: c.id)
    b = GameRng(SEED).choice([Card(3), Card(1), Card(2)], key=lambda c: c.id)
    assert a.id == b.id


def test_shuffled_does_not_modify_input():
    items = [1, 2, 3, 4]
    GameRng(SEED).shuffled(items)
    assert items == [1, 2, 3, 4]


def test_errors():
    with pytest.raises(ValueError):
        GameRng(b"short")
    with pytest.raises(IndexError):
        GameRng(SEED).choice([])
    with pytest.raises(ValueError):
        GameRng(SEED).below(0)
    with pytest.raises(ValueError):
        GameRng(SEED).sample([1, 2], 3)


def test_draws_are_recorded_and_seed_hidden():
    r = GameRng(SEED)
    r.die(why="18.5 plague")
    r.choice(["x", "y"], why="pick")
    draws = r.take_draws()
    assert [d[0] for d in draws] == ["18.5 plague", "pick"]
    assert r.take_draws() == []
    assert SEED.hex() not in repr(r)


def test_commitment():
    c = commitment(SEED)
    assert verify_seed(SEED.hex(), c)
    assert not verify_seed(bytes(32).hex(), c)
