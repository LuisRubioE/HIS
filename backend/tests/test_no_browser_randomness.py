"""No game decision may be rolled in the browser (Phase 2, PR 1).

Every die, draw or random choice that affects a game comes from the server's
verifiable generator (castle/rng.py): it is recorded, in the journal and
replayable. Math.random in the page's code is allowed only where it decides
nothing in the game (the id of a request, so the server can spot a repeat)."""
import pathlib
import re

JS = pathlib.Path(__file__).resolve().parents[2] / "frontend" / "castle" / "static" / "js"



def test_no_math_random_decides_anything_in_a_game():
    found = []
    for f in sorted(JS.glob("*.js")):
        for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if re.search(r"Math\.random|crypto\.getRandomValues", line):
                found.append((f.name, n, line.strip()))
    unexpected = [x for x in found if not (x[0] == "castle-api.js" and "toString(36)" in x[2])]
    assert not unexpected, "random in the browser:\n" + "\n".join(f"{a}:{b}: {c}" for a, b, c in unexpected)
    assert len(found) - len(unexpected) == 1     # the request id, and nothing else
