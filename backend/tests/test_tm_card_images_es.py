"""The Spanish cards: a picture for each one tm-board.js promises, every word of the made ones in the dictionary, and the author's own names."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "frontend" / "castle" / "static"


def test_a_spanish_picture_for_each_card_promised():
    n = int(re.search(r"const TM_CARDS_ES = (\d+);", (STATIC / "js" / "tm-board.js").read_text()).group(1))
    have = {p.stem for p in (STATIC / "img" / "tm-cards" / "es").glob("*.webp")}
    assert have == {f"TM-{i:03d}" for i in range(1, n + 1)}


def test_the_generator_has_a_spanish_line_for_every_card():
    """Cards 13 to 130 take their words from the dictionary: a card text changed without its Spanish would leave an old picture."""
    es = {}
    for f in ("castle", "tm", "cards-tm"):
        es.update(json.loads((ROOT / "frontend" / "static" / "i18n" / "es" / f"{f}.json").read_text()))
    marks = json.loads((ROOT / "scripts" / "tm" / "cards_es" / "marks.json").read_text())
    said = lambda s: es.get(s) or es.get(re.sub(r"\s+", " ", s).strip())    # noqa: E731
    for c in json.loads((ROOT / "backend" / "app" / "castle" / "games" / "tm" / "catalog.json").read_text()):
        n = int(c["card_natural_id"][3:])
        if not 13 <= n <= 130:
            continue
        assert said(c["name"]), c["name"]
        if str(n) in marks["text"]:
            continue
        for p in re.split(r"\n\s*\n", c["description"]):
            p = p.strip()
            assert not p or said(p) or re.match(r"\*\d ?CP", p) or all(said(q) or re.match(r"\s*\*\d ?CP", q) for q in p.split("\n")), (n, p)


def test_every_card_picture_goes_through_the_one_function():
    for p in (STATIC / "js").glob("*.js"):
        assert not re.search(r"static/img/tm-cards/\$\{(?!window)", p.read_text()), p.name


def test_the_author_s_names():
    es = json.loads((ROOT / "frontend" / "static" / "i18n" / "es" / "cards-tm.json").read_text())
    assert es["The Rise of France"] == "El auge de Francia" and es["Joanna la Beltraneja"] == "Juana la Beltraneja, reina"
    assert "(controlados y no asediados)" in es["Add any combination of 4 units – either cavalry or regulars - to Nasrid home spaces."]
