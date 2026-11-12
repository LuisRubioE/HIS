"""Every random value in CASTLE comes from the game's generator (castle/rng.py).

The stdlib random module would draw values no replay can reproduce and no
player can verify. This test fails the build if it reappears in game code."""
import pathlib
import re

CASTLE = pathlib.Path(__file__).resolve().parents[1] / "app" / "castle"
_PATTERN = re.compile(r"^\s*(import random\b|from random import)|\brandom\.(randint|random|choice|choices|shuffle|sample|randrange|uniform)\(", re.M)


def test_no_stdlib_random_in_castle():
    offenders = []
    for path in sorted(CASTLE.rglob("*.py")):
        if path.name == "rng.py":
            continue
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if _PATTERN.search(line):
                offenders.append(f"{path.relative_to(CASTLE)}:{n}: {line.strip()}")
    assert not offenders, "use rng_for(db, game) instead of random:\n" + "\n".join(offenders)
